"""Compare a test PLC with expected_values.json.

Reads every leaf of the ground-truth DBs and compares it with its expected
start value. s7commplus reads all DBs by name (and checks the browsed offsets
of the non-optimized ones); python-snap7 reads the non-optimized DBs by
absolute address over PUT/GET.

    uv run check.py --host PLC_ADDRESS                       # s7commplus, read-only
    uv run check.py --host PLC_ADDRESS --protocol both --cpu s7-1200
    uv run check.py --host PLC_ADDRESS --protocol snap7 --cpu s7-300    # rack 0, slot 2
    uv run check.py --host PLC_ADDRESS --cpu s7-1500-v1.8    # an S7-1500 without the OPC UA system types
    uv run check.py --host PLC_ADDRESS --tls --password-env S7_PASSWORD
    uv run check.py --host PLC_ADDRESS --write               # also write and restore the scratch DBs
    uv run check.py --host PLC_ADDRESS --comments            # also compare the TIA comments (s7commplus)

Read-only by default. ``--write`` touches only DBs whose role is "scratch" in
expected_values.json, and writes back what it found there afterwards. Use it on
a test PLC only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

from groundtruth import codec

HERE = Path(__file__).resolve().parent
DEFAULT_EXPECTED = HERE / "expected_values.json"
# --cpu choices, and the expected_values.json target each one reads. s7-1200 is FW V4.1 or later;
# s7-1500-v1.8 is an S7-1500 without the two OPC UA system types, as seen on FW V1.8.
TARGET_OF = {
    "s7-300": "S7-300",
    "s7-1200-v4.0": "S7-1200 V4.0",
    "s7-1200": "S7-1200",
    "s7-1500-v1.8": "S7-1500 V1.8",
    "s7-1500": "S7-1500",
}
CPUS = tuple(TARGET_OF)
DTL_PARTS = (
    ("YEAR", 2),
    ("MONTH", 1),
    ("DAY", 1),
    ("WEEKDAY", 1),
    ("HOUR", 1),
    ("MINUTE", 1),
    ("SECOND", 1),
    ("NANOSECOND", 4),
)
BLOCK_KEYS = ("name", "kind", "optimized", "role", "recommended_number", "requires", "leaves")
LEAF_KEYS = ("path", "member", "datatype", "value", "raw_hex")

_INDEX = re.compile(r"\[[^\]]*\]")

PASS, FAIL, WARN, ERROR, SKIP = "PASS", "FAIL", "WARN", "ERROR", "SKIP"


class ExpectedError(ValueError):
    """expected_values.json is malformed or inconsistent."""


class WriteRefused(RuntimeError):
    """A write outside a scratch DB was attempted."""


# --------------------------------------------------------------------------- expected values


def validate_expected(data: Any) -> list[dict[str, Any]]:
    """Check the structure and internal consistency; return the blocks."""
    if not isinstance(data, dict) or data.get("format_version") != 1:
        raise ExpectedError("not an expected_values.json of format_version 1")
    blocks = data.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise ExpectedError("no blocks")
    names: set[str] = set()
    for block in blocks:
        missing = [key for key in BLOCK_KEYS if key not in block]
        if missing:
            raise ExpectedError(f"block {block.get('name', '?')}: missing {missing}")
        if block["name"] in names:
            raise ExpectedError(f"block {block['name']} listed twice")
        names.add(block["name"])
        paths: set[str] = set()
        for leaf in block["leaves"]:
            missing = [key for key in LEAF_KEYS if key not in leaf]
            if missing:
                raise ExpectedError(f"{leaf.get('path', block['name'])}: missing {missing}")
            if not leaf["path"].startswith(block["name"] + "."):
                raise ExpectedError(f"{leaf['path']}: path does not start with {block['name']}.")
            if leaf["path"] in paths:
                raise ExpectedError(f"{leaf['path']} listed twice")
            paths.add(leaf["path"])
            try:
                raw = codec.encode(leaf["datatype"], leaf["value"])
            except codec.CodecError as exc:
                raise ExpectedError(f"{leaf['path']}: {exc}") from None
            if raw.hex() != leaf["raw_hex"]:
                raise ExpectedError(
                    f"{leaf['path']}: raw_hex {leaf['raw_hex']} does not encode value {leaf['value']!r}"
                )
            if not block["optimized"] and not isinstance(leaf.get("byte_offset"), int):
                raise ExpectedError(f"{leaf['path']}: a non-optimized leaf needs byte_offset")
            if "write_test" in leaf and block["role"] != "scratch":
                raise ExpectedError(f"{leaf['path']}: write_test outside a scratch DB")
    return blocks


def load_expected(path: Path = DEFAULT_EXPECTED) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as handle:
        return validate_expected(json.load(handle))


def select_blocks(
    blocks: Iterable[dict[str, Any]],
    cpu: str,
    names: Sequence[str] = (),
    standard_only: bool = False,
) -> list[dict[str, Any]]:
    """The blocks worth reading on ``cpu``: with leaves, supported, and (for snap7) non-optimized."""
    target = TARGET_OF[cpu]
    chosen = []
    for block in blocks:
        if not block["leaves"] or target not in block["requires"]:
            continue
        if names and block["name"] not in names and block.get("family") not in names:
            continue
        if standard_only and block["optimized"]:
            continue
        chosen.append(block)
    return chosen


# --------------------------------------------------------------------------- comparison


@dataclass
class Result:
    protocol: str
    path: str
    datatype: str
    status: str
    expected: Any
    got: Any = None
    detail: str = ""


def compare_leaf(leaf: dict[str, Any], raw: bytes | Exception, protocol: str, scratch: bool = False) -> Result:
    """Compare one read with the leaf's expected value."""
    expected = leaf["value"]
    result = Result(protocol, leaf["path"], leaf["datatype"], PASS, expected)
    if isinstance(raw, Exception):
        result.status, result.detail = ERROR, f"read failed: {type(raw).__name__}: {raw}"
        return result
    try:
        got = codec.decode(leaf["datatype"], bytes(raw))
    except codec.CodecError as exc:
        result.status, result.got, result.detail = ERROR, bytes(raw).hex(), f"undecodable: {exc}"
        return result
    result.got = got
    if not codec.values_equal(leaf["datatype"], got, expected):
        result.status = WARN if scratch else FAIL
        result.detail = "scratch DB: may have been written" if scratch else "value differs"
        return result
    weekday = codec.stored_weekday(leaf["datatype"], bytes(raw))
    want_weekday = codec.stored_weekday(leaf["datatype"], bytes.fromhex(leaf["raw_hex"]))
    if weekday is not None and weekday != want_weekday:
        result.status, result.detail = WARN, f"stored weekday {weekday}, expected {want_weekday}"
    return result


def compare_offset(leaf: dict[str, Any], browsed: tuple[int, int] | None) -> Result:
    """Compare a browsed non-optimized offset (byte, bit) with the expected one."""
    want = (leaf["byte_offset"], leaf.get("bit") or 0)
    result = Result("s7commplus browse", leaf["path"], leaf["datatype"], PASS, f"{want[0]}.{want[1]}")
    if browsed is None:
        result.status, result.detail = ERROR, "not in the browse result"
    else:
        result.got = f"{browsed[0]}.{browsed[1]}"
        if tuple(browsed) != want:
            result.status, result.detail = FAIL, "offset differs"
    return result


def slice_leaf(leaf: dict[str, Any], image: bytes) -> bytes:
    """A leaf's bytes, as a symbolic read returns them, from a whole-DB image."""
    offset = leaf["byte_offset"]
    if leaf["datatype"] == "BOOL":
        return bytes([(image[offset] >> (leaf.get("bit") or 0)) & 1])
    size = leaf.get("size") or codec.size_of(leaf["datatype"])
    if offset + size > len(image):
        raise ValueError(f"{leaf['path']}: {offset}+{size} lies beyond the {len(image)}-byte image")
    return image[offset : offset + size]


def dtl_names(path: str) -> list[str]:
    return [f"{path}.{part}" for part, _ in DTL_PARTS]


def join_dtl(parts: Sequence[bytes]) -> bytes:
    """A DTL image from its eight members, as s7commplus reads them."""
    out = b""
    for (name, size), raw in zip(DTL_PARTS, parts, strict=True):
        if len(raw) != size:
            raise ValueError(f"DTL member {name} has {len(raw)} bytes, expected {size}")
        out += raw
    return out


def expected_comments(blocks: Sequence[dict[str, Any]], languages: Sequence[str]) -> dict[str, dict[str, str]]:
    """Member path -> {language: comment} for every declared member that holds a leaf of a ground-truth DB.

    The sources comment each declared member with its own name and the language
    tag. Array elements carry their array's comment, so the paths have no
    indices (``GT_Array_Std.StructArr.Id``), the names comments are keyed by.
    The e2e DBs (``Read_only``, ``Data_block_2``) have no comments, and the members
    of a DB of a system type carry whatever comment the system type has.
    """
    out: dict[str, dict[str, str]] = {}
    for block in blocks:
        if not block["name"].startswith("GT_") or block["kind"] == "system type DB":
            continue
        for leaf in block["leaves"]:
            parts = _INDEX.sub("", leaf["path"]).split(".")
            for depth in range(2, len(parts) + 1):
                out[".".join(parts[:depth])] = {language: f"{parts[depth - 1]} [{language}]" for language in languages}
    return out


def comment_check(comments: Any, expected: dict[str, dict[str, str]]) -> list[Result]:
    """Compare s7commplus ``get_comments()`` with :func:`expected_comments`, one row per member and language."""
    results = []
    for path, want in expected.items():
        try:
            got = dict(comments.languages(path))
        except KeyError:
            got = {}
        for language, text in want.items():
            result = Result("s7commplus comments", path, language, PASS, text, got.get(language))
            if result.got is None:
                result.status, result.detail = FAIL, "no comment"
            elif result.got != text:
                result.status, result.detail = FAIL, "comment differs"
            results.append(result)
    return results


def summarize(results: Sequence[Result]) -> dict[str, int]:
    counts = {status: 0 for status in (PASS, FAIL, WARN, ERROR, SKIP)}
    for result in results:
        counts[result.status] += 1
    return counts


def _short(value: Any, width: int = 34) -> str:
    text = repr(value) if isinstance(value, str) else str(value)
    return text if len(text) <= width else text[: width - 3] + "..."


def format_table(results: Sequence[Result], failures_only: bool = False) -> str:
    rows = [r for r in results if not failures_only or r.status != PASS]
    header = ("STATUS", "PROTOCOL", "PATH", "TYPE", "EXPECTED", "GOT", "DETAIL")
    table = [header] + [
        (
            r.status,
            r.protocol,
            r.path,
            r.datatype,
            _short(r.expected),
            _short(r.got) if r.got is not None else "",
            r.detail,
        )
        for r in rows
    ]
    widths = [max(len(str(row[i])) for row in table) for i in range(len(header) - 1)]
    lines = [
        "  ".join(str(cell).ljust(width) for cell, width in zip(row, widths, strict=False)) + "  " + str(row[-1])
        for row in table
    ]
    counts = summarize(results)
    lines.append("")
    lines.append("  ".join(f"{status} {count}" for status, count in counts.items()))
    return "\n".join(line.rstrip() for line in lines)


# --------------------------------------------------------------------------- backends


class Backend(Protocol):
    name: str

    def read(self, block: dict[str, Any], leaves: Sequence[dict[str, Any]]) -> dict[str, bytes | Exception]: ...

    def write(self, block: dict[str, Any], leaf: dict[str, Any], raw: bytes) -> None: ...


@dataclass
class _Failed:
    """A per-name read failure, shaped like s7commplus's TagResult."""

    error: Exception
    value: None = None


class S7CommPlusBackend:
    name = "s7commplus"

    def __init__(self, client: Any, chunk: int = 40) -> None:
        self.client = client
        self.chunk = chunk

    def numbers(self) -> dict[str, int]:
        return {db.name: db.number for db in self.client.list_datablocks() if db.name}

    def browsed_offsets(self) -> dict[str, tuple[int, int]]:
        return {
            entry["name"]: (entry["nonopt_address"], entry.get("nonopt_bitoffset") or 0)
            for entry in self.client.browse()
            if entry.get("nonopt_address") is not None
        }

    def read(self, block: dict[str, Any], leaves: Sequence[dict[str, Any]]) -> dict[str, bytes | Exception]:
        names: list[str] = []
        for leaf in leaves:
            names += dtl_names(leaf["path"]) if leaf["datatype"] == "DTL" else [leaf["path"]]
        raw: dict[str, bytes | Exception] = {}
        for start in range(0, len(names), self.chunk):
            batch = names[start : start + self.chunk]
            try:
                results = self.client.read_tags(batch)
            except Exception:  # noqa: BLE001 - e.g. KeyError for one unknown name: retry one by one
                results = []
                for name in batch:
                    try:
                        results += self.client.read_tags([name])
                    except Exception as exc:  # noqa: BLE001 - reported per leaf
                        results.append(_Failed(exc))
            for name, result in zip(batch, results, strict=True):
                raw[name] = result.error if result.error is not None else bytes(result.value)
        out: dict[str, bytes | Exception] = {}
        for leaf in leaves:
            if leaf["datatype"] != "DTL":
                out[leaf["path"]] = raw[leaf["path"]]
                continue
            parts = [raw[name] for name in dtl_names(leaf["path"])]
            error = next((part for part in parts if isinstance(part, Exception)), None)
            if error is not None:
                out[leaf["path"]] = error
            else:
                try:
                    out[leaf["path"]] = join_dtl(parts)  # type: ignore[arg-type]
                except ValueError as exc:
                    out[leaf["path"]] = exc
        return out

    def write(self, block: dict[str, Any], leaf: dict[str, Any], raw: bytes) -> None:
        self.client.write_tag(leaf["path"], raw)


class Snap7Backend:
    name = "python-snap7"

    def __init__(self, client: Any, numbers: dict[str, int], chunk: int = 200) -> None:
        self.client = client
        self.numbers = numbers
        self.chunk = chunk

    def image(self, block: dict[str, Any]) -> bytes:
        number, size = self.numbers[block["name"]], block["size"]
        data = b""
        for start in range(0, size, self.chunk):
            data += bytes(self.client.db_read(number, start, min(self.chunk, size - start)))
        return data

    def read(self, block: dict[str, Any], leaves: Sequence[dict[str, Any]]) -> dict[str, bytes | Exception]:
        try:
            image = self.image(block)
        except Exception as exc:  # noqa: BLE001 - reported per leaf
            return {leaf["path"]: exc for leaf in leaves}
        out: dict[str, bytes | Exception] = {}
        for leaf in leaves:
            try:
                out[leaf["path"]] = slice_leaf(leaf, image)
            except ValueError as exc:
                out[leaf["path"]] = exc
        return out

    def write(self, block: dict[str, Any], leaf: dict[str, Any], raw: bytes) -> None:
        number, offset = self.numbers[block["name"]], leaf["byte_offset"]
        if leaf["datatype"] == "BOOL":
            current = bytearray(self.client.db_read(number, offset, 1))
            mask = 1 << (leaf.get("bit") or 0)
            current[0] = (current[0] | mask) if raw[0] else (current[0] & ~mask)
            self.client.db_write(number, offset, current)
        else:
            self.client.db_write(number, offset, bytearray(raw))


# --------------------------------------------------------------------------- checks


def read_check(backend: Backend, blocks: Sequence[dict[str, Any]]) -> list[Result]:
    results = []
    for block in blocks:
        raw = backend.read(block, block["leaves"])
        scratch = block["role"] == "scratch"
        results += [compare_leaf(leaf, raw[leaf["path"]], backend.name, scratch) for leaf in block["leaves"]]
    return results


def offset_check(browsed: dict[str, tuple[int, int]], blocks: Sequence[dict[str, Any]]) -> list[Result]:
    results = []
    for block in blocks:
        if block["optimized"]:
            continue
        for leaf in block["leaves"]:
            name = f"{leaf['path']}.YEAR" if leaf["datatype"] == "DTL" else leaf["path"]
            results.append(compare_offset(leaf, browsed.get(name)))
    return results


class ScratchWriter:
    """Writes test values into scratch leaves and restores what was there.

    Every write goes through :meth:`write`, which refuses any block whose role
    is not "scratch". :meth:`restore` writes the saved originals back; use the
    writer as a context manager so that happens even when a check fails.
    """

    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self.saved: list[tuple[dict[str, Any], dict[str, Any], bytes]] = []
        self.originals: dict[str, Any] = {}  # path -> decoded original value
        self.restore_failures: dict[str, str] = {}  # path -> error

    def write(self, block: dict[str, Any], leaf: dict[str, Any], raw: bytes) -> None:
        if block.get("role") != "scratch":
            raise WriteRefused(f"{block.get('name')} is not a scratch DB; refusing to write {leaf['path']}")
        if not leaf["path"].startswith(block["name"] + "."):
            raise WriteRefused(f"{leaf['path']} is not in {block['name']}")
        self.backend.write(block, leaf, raw)

    def save(self, block: dict[str, Any], leaf: dict[str, Any], original: bytes) -> None:
        # Re-encode so a short STRING read becomes the full image the write needs.
        value = codec.decode(leaf["datatype"], original)
        self.saved.append((block, leaf, codec.encode(leaf["datatype"], value)))
        self.originals[leaf["path"]] = value

    def restore(self) -> dict[str, str]:
        """Write back every saved original; return {path: error} for those that failed."""
        while self.saved:
            block, leaf, raw = self.saved.pop()
            try:
                self.write(block, leaf, raw)
            except Exception as exc:  # noqa: BLE001 - keep restoring the others
                self.restore_failures[leaf["path"]] = f"{type(exc).__name__}: {exc}"
        return self.restore_failures

    def __enter__(self) -> ScratchWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        failed = self.restore()
        if failed:
            print(f"WARNING: could not restore {', '.join(failed)}", file=sys.stderr)


def write_check(backend: Backend, blocks: Sequence[dict[str, Any]]) -> list[Result]:
    """Write each scratch leaf's write_test value, read it back, then restore the original."""
    results = []
    for block in blocks:
        if block["role"] != "scratch":
            continue
        leaves = [leaf for leaf in block["leaves"] if "write_test" in leaf]
        with ScratchWriter(backend) as writer:
            for leaf in leaves:
                result = Result(
                    f"{backend.name} write", leaf["path"], leaf["datatype"], PASS, leaf["write_test"]["value"]
                )
                results.append(result)
                try:
                    original = backend.read(block, [leaf])[leaf["path"]]
                    if isinstance(original, Exception):
                        raise original
                    writer.save(block, leaf, original)
                    writer.write(block, leaf, bytes.fromhex(leaf["write_test"]["raw_hex"]))
                    back = backend.read(block, [leaf])[leaf["path"]]
                    if isinstance(back, Exception):
                        raise back
                    result.got = codec.decode(leaf["datatype"], back)
                    if not codec.values_equal(leaf["datatype"], result.got, result.expected):
                        result.status, result.detail = FAIL, "read-back differs"
                except WriteRefused:
                    raise
                except Exception as exc:  # noqa: BLE001 - reported per leaf
                    result.status, result.detail = ERROR, f"{type(exc).__name__}: {exc}"
        results += _restore_results(backend, block, writer)
    return results


def _restore_results(backend: Backend, block: dict[str, Any], writer: ScratchWriter) -> list[Result]:
    """One row per written leaf: is its original value back?"""
    results = []
    for path, original in writer.originals.items():
        leaf = next(leaf for leaf in block["leaves"] if leaf["path"] == path)
        result = Result(f"{backend.name} restore", path, leaf["datatype"], PASS, original)
        results.append(result)
        if path in writer.restore_failures:
            result.status, result.detail = ERROR, f"restore write failed: {writer.restore_failures[path]}"
            continue
        restored = backend.read(block, [leaf])[path]
        if isinstance(restored, Exception):
            result.status, result.detail = ERROR, f"read after restore failed: {restored}"
            continue
        try:
            result.got = codec.decode(leaf["datatype"], restored)
        except codec.CodecError as exc:
            result.status, result.detail = ERROR, f"undecodable after restore: {exc}"
            continue
        if not codec.values_equal(leaf["datatype"], result.got, original):
            result.status, result.detail = ERROR, "original value not restored"
    return results


# --------------------------------------------------------------------------- command line


def parse_numbers(pairs: Sequence[str]) -> dict[str, int]:
    numbers = {}
    for pair in pairs:
        name, sep, number = pair.partition("=")
        if not sep or not number.isdigit():
            raise argparse.ArgumentTypeError(f"--db-number takes NAME=NUMBER, got {pair!r}")
        numbers[name] = int(number)
    return numbers


def parse_names(pairs: Sequence[str]) -> dict[str, str]:
    names = {}
    for pair in pairs:
        expected, sep, actual = pair.partition("=")
        if not sep or not expected or not actual:
            raise argparse.ArgumentTypeError(f"--db-name takes EXPECTED=ACTUAL, got {pair!r}")
        names[expected] = actual
    return names


def rename_blocks(blocks: Sequence[dict[str, Any]], names: dict[str, str]) -> list[dict[str, Any]]:
    """The blocks, with each block in ``names`` given the name the PLC holds it under.

    For a PLC whose DB has another name than expected_values.json gives it, e.g. a
    variant made by editing the original block in TIA: ``GT_SysTypes_V18_Std`` kept as
    ``GT_SysTypes_Std``. The leaf paths change with the block name.
    """
    unknown = set(names) - {block["name"] for block in blocks}
    if unknown:
        raise argparse.ArgumentTypeError(f"--db-name: no block named {', '.join(sorted(unknown))}")
    out = []
    for block in blocks:
        actual = names.get(block["name"])
        if actual is None:
            out.append(block)
            continue
        prefix = len(block["name"])
        leaves = [{**leaf, "path": actual + leaf["path"][prefix:]} for leaf in block["leaves"]]
        out.append({**block, "name": actual, "leaves": leaves})
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", required=True, help="PLC address")
    parser.add_argument("--protocol", choices=("s7commplus", "snap7", "both"), default="s7commplus")
    parser.add_argument("--cpu", choices=CPUS, default="s7-1500", help="skip DBs this CPU family cannot hold")
    parser.add_argument("--block", action="append", default=[], help="only this block or family (repeatable)")
    parser.add_argument("--expected", type=Path, default=DEFAULT_EXPECTED)
    parser.add_argument("--tls", action="store_true", help="s7commplus: use TLS")
    parser.add_argument("--password-env", default="S7_PASSWORD", help="environment variable holding the PLC password")
    parser.add_argument("--username-env", default="S7_USERNAME", help="environment variable holding a UMAC user name")
    parser.add_argument("--rack", type=int, default=0, help="python-snap7 rack")
    parser.add_argument("--slot", type=int, help="python-snap7 slot (default: 2 on an S7-300, else 1)")
    parser.add_argument(
        "--db-number",
        action="append",
        default=[],
        metavar="NAME=N",
        help="DB number for python-snap7 when s7commplus cannot list the DBs (default: recommended_number)",
    )
    parser.add_argument(
        "--db-name",
        action="append",
        default=[],
        metavar="EXPECTED=ACTUAL",
        help="the name a DB has on the PLC, where it differs from expected_values.json (repeatable)",
    )
    parser.add_argument("--no-offsets", action="store_true", help="skip comparing browsed offsets (s7commplus)")
    parser.add_argument("--write", action="store_true", help="also write and restore the scratch DBs")
    parser.add_argument("--comments", action="store_true", help="also compare the TIA comments (s7commplus)")
    parser.add_argument(
        "--comment-language",
        action="append",
        default=[],
        metavar="LANG",
        help="language the comments are expected in (repeatable; default en-US, the generator's default)",
    )
    parser.add_argument("--all", action="store_true", help="print passing rows too")
    parser.add_argument("--report", type=Path, help="also write the results as JSON to this file")
    return parser


def connect_s7commplus(args: argparse.Namespace) -> Any:
    from s7commplus import Client

    password = os.environ.get(args.password_env) or None
    username = os.environ.get(args.username_env) or None
    client = Client()
    if username and password:
        client.connect(args.host, use_tls=args.tls)
        client.authenticate(password, username)
    else:
        client.connect(args.host, use_tls=args.tls, password=password)
    return client


def connect_snap7(args: argparse.Namespace) -> Any:
    import snap7

    client = snap7.Client()
    client.connect(args.host, args.rack, args.slot)
    return client


def run(
    args: argparse.Namespace, connectors: dict[str, Callable[[argparse.Namespace], Any]] | None = None
) -> list[Result]:
    connectors = connectors or {"s7commplus": connect_s7commplus, "snap7": connect_snap7}
    if args.cpu == "s7-300" and args.protocol != "snap7":
        raise SystemExit("an S7-300 speaks only the classic protocol: use --protocol snap7")
    if getattr(args, "slot", None) is None:
        args.slot = 2 if args.cpu == "s7-300" else 1
    blocks = rename_blocks(load_expected(args.expected), parse_names(getattr(args, "db_name", [])))
    names = {block["name"]: block["recommended_number"] for block in blocks}
    results: list[Result] = []
    if args.protocol in ("s7commplus", "both"):
        client = connectors["s7commplus"](args)
        try:
            backend = S7CommPlusBackend(client)
            chosen = select_blocks(blocks, args.cpu, args.block)
            try:
                names.update(backend.numbers())
            except Exception as exc:  # noqa: BLE001 - numbers are only needed by snap7
                print(f"note: could not list the DBs ({exc}); python-snap7 uses recommended numbers", file=sys.stderr)
            results += read_check(backend, chosen)
            if not args.no_offsets:
                try:
                    browsed = backend.browsed_offsets()
                except Exception as exc:  # noqa: BLE001 - keep the value results
                    print(f"note: browse failed ({exc}); offsets not checked", file=sys.stderr)
                else:
                    results += offset_check(browsed, chosen)
            if args.write:
                results += write_check(backend, chosen)
            if getattr(args, "comments", False):
                expected = expected_comments(chosen, args.comment_language or ["en-US"])
                try:
                    comments = client.get_comments()
                except Exception as exc:  # noqa: BLE001 - keep the value results
                    results.append(
                        Result("s7commplus comments", "*", "", ERROR, "", detail=f"get_comments failed: {exc}")
                    )
                else:
                    results += comment_check(comments, expected)
        finally:
            client.disconnect()
    elif getattr(args, "comments", False):
        print("note: --comments needs s7commplus; comments not checked", file=sys.stderr)
    if args.protocol in ("snap7", "both"):
        names.update(parse_numbers(args.db_number))
        client = connectors["snap7"](args)
        try:
            backend7 = Snap7Backend(client, names)
            chosen = select_blocks(blocks, args.cpu, args.block, standard_only=True)
            results += read_check(backend7, chosen)
            if args.write:
                results += write_check(backend7, chosen)
        finally:
            client.disconnect()
    return results


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    results = run(args)
    print(format_table(results, failures_only=not args.all))
    if args.report:
        args.report.write_text(json.dumps([asdict(r) for r in results], indent=1, default=str) + "\n", encoding="utf-8")
    counts = summarize(results)
    return 1 if counts[FAIL] or counts[ERROR] else 0


if __name__ == "__main__":
    sys.exit(main())
