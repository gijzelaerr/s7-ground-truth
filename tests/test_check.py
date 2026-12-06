"""check.py offline: JSON handling, comparison, the backends against fake clients, and the write guard.

The fake clients keep each non-optimized DB as a byte image built from
expected_values.json (python-snap7 side) or a name -> bytes map (s7commplus
side). No PLC protocol is involved: these tests cover check.py's own logic.
"""

from __future__ import annotations

import argparse
import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

import check
from groundtruth import codec

BLOCKS = check.load_expected()
BY_NAME = {block["name"]: block for block in BLOCKS}


def image_of(block: dict[str, Any]) -> bytearray:
    """The memory image of a non-optimized DB holding its start values."""
    image = bytearray(block["size"])
    for leaf in block["leaves"]:
        raw = bytes.fromhex(leaf["raw_hex"])
        if leaf["datatype"] == "BOOL":
            if raw[0]:
                image[leaf["byte_offset"]] |= 1 << leaf["bit"]
        else:
            image[leaf["byte_offset"] : leaf["byte_offset"] + len(raw)] = raw
    return image


class FakeSnap7:
    def __init__(self, blocks: list[dict[str, Any]], target: str = "S7-1500") -> None:
        # one CPU's DBs: the variants for other CPUs reuse their block's number
        self.dbs = {
            block["recommended_number"]: image_of(block)
            for block in blocks
            if not block["optimized"] and block["leaves"] and target in block["requires"]
        }
        self.writes: list[tuple[int, int, bytes]] = []
        self.disconnected = False

    def db_read(self, number: int, start: int, size: int) -> bytearray:
        data = self.dbs[number]
        if start + size > len(data):
            raise RuntimeError("address out of range")
        return bytearray(data[start : start + size])

    def db_write(self, number: int, start: int, data: bytearray) -> int:
        self.writes.append((number, start, bytes(data)))
        self.dbs[number][start : start + len(data)] = data
        return 0

    def disconnect(self) -> None:
        self.disconnected = True


@dataclass
class FakeResult:
    value: bytes | None = None
    error: Exception | None = None


@dataclass
class FakeDb:
    name: str
    number: int


class FakeS7CommPlus:
    """Name -> raw bytes, like symbolic reads: STRINGs cut after their characters, DTLs split into members."""

    def __init__(self, blocks: list[dict[str, Any]]) -> None:
        self.tags: dict[str, bytes] = {}
        self.blocks = blocks
        for block in blocks:
            for leaf in block["leaves"]:
                raw = bytes.fromhex(leaf["raw_hex"])
                if leaf["datatype"] == "DTL":
                    position = 0
                    for part, size in check.DTL_PARTS:
                        self.tags[f"{leaf['path']}.{part}"] = raw[position : position + size]
                        position += size
                elif leaf["datatype"].startswith("STRING"):
                    self.tags[leaf["path"]] = raw[: 2 + raw[1]]
                else:
                    self.tags[leaf["path"]] = raw
        self.writes: list[tuple[str, bytes]] = []
        self.batches: list[int] = []
        self.disconnected = False

    def read_tags(self, names: list[str]) -> list[FakeResult]:
        self.batches.append(len(names))
        unknown = [n for n in names if n not in self.tags]
        if unknown:  # like s7commplus: a name missing from the catalog fails the whole call
            raise KeyError(unknown[0])
        return [FakeResult(self.tags[n]) for n in names]

    def write_tag(self, name: str, data: bytes) -> None:
        self.writes.append((name, data))
        self.tags[name] = data

    def list_datablocks(self) -> list[FakeDb]:
        return [FakeDb(block["name"], block["recommended_number"]) for block in self.blocks]

    def browse(self) -> list[dict[str, Any]]:
        entries = []
        for block in self.blocks:
            for leaf in block["leaves"]:
                name = f"{leaf['path']}.YEAR" if leaf["datatype"] == "DTL" else leaf["path"]
                entry = {"name": name, "nonopt_address": None, "nonopt_bitoffset": None}
                if not block["optimized"]:
                    entry["nonopt_address"], entry["nonopt_bitoffset"] = leaf["byte_offset"], leaf.get("bit") or 0
                entries.append(entry)
        return entries

    def get_comments(self) -> FakeComments:
        return FakeComments(check.expected_comments(self.blocks, ["en-US", "de-DE"]))

    def disconnect(self) -> None:
        self.disconnected = True


class FakeComments(dict[str, dict[str, str]]):
    """Like s7commplus.Comments: exact names, ``languages(name)`` returns every language."""

    def languages(self, name: str) -> dict[str, str]:
        return dict(self.get(name, {}))


def args_for(tmp_expected: Path | None = None, **overrides: Any) -> argparse.Namespace:
    argv = ["--host", "plc.test"]
    args = check.build_parser().parse_args(argv)
    if tmp_expected is not None:
        args.expected = tmp_expected
    for key, value in overrides.items():
        setattr(args, key, value)
    return args


# --------------------------------------------------------------------------- JSON handling


def test_load_expected_returns_every_block() -> None:
    assert "Read_only" in BY_NAME and "GT_Scratch_Std" in BY_NAME
    assert sum(len(block["leaves"]) for block in BLOCKS) > 400


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.update(format_version=2), "format_version"),
        (lambda d: d["blocks"][0]["leaves"][0].update(raw_hex="ffff"), "does not encode"),
        (lambda d: d["blocks"][0]["leaves"][0].update(path="Other.int1"), "does not start"),
        (lambda d: d["blocks"][0]["leaves"].append(dict(d["blocks"][0]["leaves"][0])), "twice"),
        (lambda d: d["blocks"][0]["leaves"][0].pop("byte_offset"), "byte_offset"),
        (lambda d: d["blocks"][0]["leaves"][0].update(value=99999), "INT"),
        (lambda d: d["blocks"][0].pop("role"), "missing"),
        (lambda d: d["blocks"][0]["leaves"][0].update(write_test={"value": 1, "raw_hex": "0001"}), "write_test"),
    ],
)
def test_validate_rejects_broken_files(mutate: Any, message: str) -> None:
    data = json.loads(check.DEFAULT_EXPECTED.read_text(encoding="utf-8"))
    mutate(data)
    with pytest.raises(check.ExpectedError, match=message):
        check.validate_expected(data)


def test_select_blocks_by_cpu_and_protocol() -> None:
    s1200 = {b["name"] for b in check.select_blocks(BLOCKS, "s7-1200")}
    s1500 = {b["name"] for b in check.select_blocks(BLOCKS, "s7-1500")}
    assert "GT_Time1500_Opt" in s1500 and "GT_Time1500_Opt" not in s1200
    assert "GT_FB_Alarm_DB" not in s1500  # nothing to compare
    std = check.select_blocks(BLOCKS, "s7-1500", standard_only=True)
    assert std and all(not b["optimized"] for b in std)
    only = check.select_blocks(BLOCKS, "s7-1500", names=["GT_String"])
    assert {b["name"] for b in only} == {"GT_String_Opt", "GT_String_Std"}


# --------------------------------------------------------------------------- comparison


def _leaf(block: str, member: str) -> dict[str, Any]:
    return next(leaf for leaf in BY_NAME[block]["leaves"] if leaf["path"] == f"{block}.{member}")


def test_compare_pass_fail_warn_error() -> None:
    leaf = _leaf("GT_Elementary_Std", "IntNeg")
    assert check.compare_leaf(leaf, bytes.fromhex(leaf["raw_hex"]), "x").status == check.PASS
    fail = check.compare_leaf(leaf, b"\x00\x01", "x")
    assert (fail.status, fail.got) == (check.FAIL, 1)
    scratch = _leaf("GT_Scratch_Std", "Counter")
    assert check.compare_leaf(scratch, b"\x00\x07", "x", scratch=True).status == check.WARN
    assert check.compare_leaf(leaf, OSError("timeout"), "x").status == check.ERROR
    assert check.compare_leaf(leaf, b"\x00", "x").status == check.ERROR  # wrong length


def test_compare_real_uses_float32() -> None:
    leaf = _leaf("GT_Elementary_Std", "RealFrac")
    assert check.compare_leaf(leaf, bytes.fromhex(leaf["raw_hex"]), "x").status == check.PASS


def test_compare_flags_a_wrong_weekday() -> None:
    leaf = _leaf("GT_Time_Std", "DtlDay")
    raw = bytearray.fromhex(leaf["raw_hex"])
    raw[4] = 7
    result = check.compare_leaf(leaf, bytes(raw), "x")
    assert result.status == check.WARN and "weekday" in result.detail


def test_compare_accepts_a_short_string_read() -> None:
    leaf = _leaf("GT_String_Std", "StrPartial")
    raw = bytes.fromhex(leaf["raw_hex"])
    assert check.compare_leaf(leaf, raw[:5], "x").status == check.PASS


def test_slice_leaf_reads_bits_and_bytes() -> None:
    block = BY_NAME["GT_Elementary_Std"]
    image = image_of(block)
    for leaf in block["leaves"]:
        assert check.compare_leaf(leaf, check.slice_leaf(leaf, bytes(image)), "x").status == check.PASS
    with pytest.raises(ValueError, match="beyond"):
        check.slice_leaf(_leaf("GT_Elementary_Std", "BoolLast") | {"datatype": "INT", "size": 2}, bytes(image))


def test_join_dtl_checks_sizes() -> None:
    with pytest.raises(ValueError, match="YEAR"):
        check.join_dtl([b"\x00"] * 8)


def test_compare_offset() -> None:
    leaf = _leaf("Read_only", "bool3")
    assert check.compare_offset(leaf, (36, 3)).status == check.PASS
    assert check.compare_offset(leaf, (36, 4)).status == check.FAIL
    assert check.compare_offset(leaf, None).status == check.ERROR


def test_format_table() -> None:
    results = [
        check.Result("s7commplus", "DB.a", "INT", check.PASS, 1, 1),
        check.Result("s7commplus", "DB.b", "STRING[10]", check.FAIL, "abc", "abd", "value differs"),
    ]
    text = check.format_table(results, failures_only=True)
    assert "DB.b" in text and "DB.a" not in text
    assert text.splitlines()[-1].startswith("PASS 1  FAIL 1")


# --------------------------------------------------------------------------- backends against fakes


def test_snap7_backend_passes_on_start_values() -> None:
    fake = FakeSnap7(BLOCKS)
    backend = check.Snap7Backend(fake, {b["name"]: b["recommended_number"] for b in BLOCKS}, chunk=16)
    results = check.read_check(backend, check.select_blocks(BLOCKS, "s7-1500", standard_only=True))
    assert results and all(r.status == check.PASS for r in results), [r for r in results if r.status != check.PASS]


def test_snap7_backend_reports_a_changed_value() -> None:
    fake = FakeSnap7(BLOCKS)
    leaf = _leaf("GT_Elementary_Std", "DIntNeg")
    fake.dbs[11][leaf["byte_offset"]] ^= 0xFF
    backend = check.Snap7Backend(fake, {"GT_Elementary_Std": 11})
    results = check.read_check(backend, [BY_NAME["GT_Elementary_Std"]])
    assert [r.path for r in results if r.status == check.FAIL] == [leaf["path"]]


def test_snap7_backend_reports_a_read_error_per_leaf() -> None:
    backend = check.Snap7Backend(FakeSnap7(BLOCKS), {"GT_Elementary_Std": 999})
    results = check.read_check(backend, [BY_NAME["GT_Elementary_Std"]])
    assert {r.status for r in results} == {check.ERROR}


def test_s7commplus_backend_passes_on_start_values_and_offsets() -> None:
    fake = FakeS7CommPlus(BLOCKS)
    backend = check.S7CommPlusBackend(fake, chunk=7)
    chosen = check.select_blocks(BLOCKS, "s7-1500")
    results = check.read_check(backend, chosen) + check.offset_check(backend.browsed_offsets(), chosen)
    assert results and all(r.status == check.PASS for r in results), [r for r in results if r.status != check.PASS][:3]
    assert backend.numbers()["GT_Array_Std"] == 41


def test_s7commplus_backend_reports_a_missing_tag() -> None:
    fake = FakeS7CommPlus(BLOCKS)
    del fake.tags["GT_Time_Opt.DtlDay.SECOND"]
    results = check.read_check(check.S7CommPlusBackend(fake), [BY_NAME["GT_Time_Opt"]])
    assert [r.path for r in results if r.status == check.ERROR] == ["GT_Time_Opt.DtlDay"]


# --------------------------------------------------------------------------- writes


def test_writer_refuses_non_scratch_blocks() -> None:
    fake = FakeSnap7(BLOCKS)
    writer = check.ScratchWriter(check.Snap7Backend(fake, {"Read_only": 1}))
    with pytest.raises(check.WriteRefused):
        writer.write(BY_NAME["Read_only"], BY_NAME["Read_only"]["leaves"][0], b"\x00\x00")
    with pytest.raises(check.WriteRefused):
        writer.write(BY_NAME["GT_Scratch_Std"], BY_NAME["Read_only"]["leaves"][0], b"\x00\x00")
    assert fake.writes == []


def test_write_check_writes_only_scratch_blocks() -> None:
    fake = FakeSnap7(BLOCKS)
    backend = check.Snap7Backend(fake, {b["name"]: b["recommended_number"] for b in BLOCKS})
    check.write_check(backend, check.select_blocks(BLOCKS, "s7-1500", standard_only=True))
    scratch_numbers = {b["recommended_number"] for b in BLOCKS if b["role"] == "scratch"}
    assert fake.writes and {number for number, _, _ in fake.writes} <= scratch_numbers


@pytest.mark.parametrize("backend_kind", ["snap7", "s7commplus"])
def test_write_check_writes_reads_back_and_restores(backend_kind: str) -> None:
    if backend_kind == "snap7":
        fake: Any = FakeSnap7(BLOCKS)
        before = copy.deepcopy(fake.dbs)
        backend: Any = check.Snap7Backend(fake, {"GT_Scratch_Std": 91})
        block = BY_NAME["GT_Scratch_Std"]
    else:
        fake = FakeS7CommPlus(BLOCKS)
        before = copy.deepcopy(fake.tags)
        backend = check.S7CommPlusBackend(fake)
        block = BY_NAME["GT_Scratch_Opt"]
    results = check.write_check(backend, [block])
    assert results and all(r.status == check.PASS for r in results), [r for r in results if r.status != check.PASS]
    written = [leaf for leaf in block["leaves"] if "write_test" in leaf]
    assert len([r for r in results if r.protocol.endswith("write")]) == len(written)
    after = fake.dbs if backend_kind == "snap7" else fake.tags
    for leaf in block["leaves"]:
        if backend_kind == "snap7":
            got = check.slice_leaf(leaf, bytes(after[91]))
            assert codec.decode(leaf["datatype"], got) == codec.decode(leaf["datatype"], bytes.fromhex(leaf["raw_hex"]))
        else:
            assert codec.decode(leaf["datatype"], after[leaf["path"]]) == codec.decode(
                leaf["datatype"], before[leaf["path"]]
            )
    assert "AlarmTrigger" not in {
        name.rsplit(".", 1)[-1] for name, *_ in getattr(fake, "writes", []) if isinstance(name, str)
    }


def test_one_unknown_name_fails_only_its_own_leaf() -> None:
    fake = FakeS7CommPlus(BLOCKS)
    del fake.tags["GT_Elementary_Opt.IntNeg"]
    results = check.read_check(check.S7CommPlusBackend(fake, chunk=40), [BY_NAME["GT_Elementary_Opt"]])
    assert [r.path for r in results if r.status != check.PASS] == ["GT_Elementary_Opt.IntNeg"]
    assert fake.batches[0] > 1 and set(fake.batches[1:]) == {1}  # the batch was retried name by name


class FailingRestore(check.Snap7Backend):
    """Lets the test write through, then fails every write that puts an original back."""

    def __init__(self, client: Any, numbers: dict[str, int], mode: str) -> None:
        super().__init__(client, numbers)
        self.mode = mode
        self.test_values = {
            leaf["path"]: leaf["write_test"]["raw_hex"]
            for leaf in BY_NAME["GT_Scratch_Std"]["leaves"]
            if "write_test" in leaf
        }

    def write(self, block: dict[str, Any], leaf: dict[str, Any], raw: bytes) -> None:
        if raw.hex() == self.test_values[leaf["path"]]:
            super().write(block, leaf, raw)
        elif self.mode == "raise":
            raise OSError("connection lost")
        # mode "ignore": the PLC acknowledges but keeps the test value


@pytest.mark.parametrize("mode", ["raise", "ignore"])
def test_a_failed_restore_is_an_error(mode: str) -> None:
    fake = FakeSnap7(BLOCKS)
    backend = FailingRestore(fake, {"GT_Scratch_Std": 91}, mode)
    results = check.write_check(backend, [BY_NAME["GT_Scratch_Std"]])
    restore_rows = [r for r in results if r.protocol.endswith("restore")]
    assert restore_rows and all(r.status == check.ERROR for r in restore_rows)
    assert all(r.status == check.PASS for r in results if r.protocol.endswith("write"))


def test_browse_failure_keeps_the_value_results(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeS7CommPlus(BLOCKS)

    def broken() -> list[dict[str, Any]]:
        raise TimeoutError("explore timed out")

    monkeypatch.setattr(fake, "browse", broken)
    results = check.run(args_for(block=["GT_Char"]), {"s7commplus": lambda _args: fake})
    assert results and all(r.status == check.PASS for r in results)
    assert not any(r.protocol == "s7commplus browse" for r in results)


def test_write_check_restores_after_a_failing_read_back() -> None:
    fake = FakeSnap7(BLOCKS)
    backend = check.Snap7Backend(fake, {"GT_Scratch_Std": 91})
    original_read = backend.read
    calls = {"n": 0}

    def flaky(block: dict[str, Any], leaves: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:  # the read-back of the first leaf
            return {leaf["path"]: OSError("connection lost") for leaf in leaves}
        return original_read(block, leaves)

    backend.read = flaky  # type: ignore[method-assign]
    image = bytes(fake.dbs[91])
    results = check.write_check(backend, [BY_NAME["GT_Scratch_Std"]])
    assert results[0].status == check.ERROR
    assert bytes(fake.dbs[91]) == image


def test_bool_write_keeps_the_other_bits() -> None:
    fake = FakeSnap7(BLOCKS)
    block = BY_NAME["GT_Scratch_Std"]
    flag0, flag1 = _leaf("GT_Scratch_Std", "Flag0"), _leaf("GT_Scratch_Std", "Flag1")
    backend = check.Snap7Backend(fake, {"GT_Scratch_Std": 91})
    check.ScratchWriter(backend).write(block, flag0, b"\x01")
    image = bytes(fake.dbs[91])
    assert check.slice_leaf(flag0, image) == b"\x01" and check.slice_leaf(flag1, image) == b"\x01"


# --------------------------------------------------------------------------- run() and main()


def test_run_both_protocols_with_fake_clients(tmp_path: Path) -> None:
    fakes = {"s7commplus": FakeS7CommPlus(BLOCKS), "snap7": FakeSnap7(BLOCKS)}
    args = args_for(protocol="both", cpu="s7-1200", write=True)
    results = check.run(args, {name: (lambda _args, fake=fake: fake) for name, fake in fakes.items()})
    counts = check.summarize(results)
    assert counts[check.FAIL] == counts[check.ERROR] == 0
    assert {r.protocol for r in results} >= {"s7commplus", "python-snap7", "s7commplus browse", "python-snap7 write"}
    assert not any("1500" in r.path for r in results)
    assert all(fake.disconnected for fake in fakes.values())


def test_main_exit_code_and_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(check.DEFAULT_EXPECTED.read_text(encoding="utf-8"))
    expected = tmp_path / "expected.json"
    expected.write_text(json.dumps(data), encoding="utf-8")
    fake = FakeS7CommPlus(BLOCKS)
    fake.tags["Read_only.int1"] = b"\x00\x0b"
    monkeypatch.setattr(check, "connect_s7commplus", lambda _args: fake)
    report = tmp_path / "report.json"
    code = check.main(["--host", "plc.test", "--expected", str(expected), "--block", "e2e", "--report", str(report)])
    assert code == 1
    assert "Read_only.int1" in capsys.readouterr().out
    rows = json.loads(report.read_text(encoding="utf-8"))
    assert [row["path"] for row in rows if row["status"] == "FAIL"] == ["Read_only.int1"]


def test_expected_comments_follow_the_declared_members() -> None:
    comments = check.expected_comments([BY_NAME["GT_Array_Std"], BY_NAME["Read_only"]], ["en-US", "de-DE"])
    assert comments["GT_Array_Std.StructArr"] == {"en-US": "StructArr [en-US]", "de-DE": "StructArr [de-DE]"}
    assert comments["GT_Array_Std.StructArr.Id"]["en-US"] == "Id [en-US]"
    assert comments["GT_Array_Std.UdtArr.X"]["de-DE"] == "X [de-DE]"
    assert not any("[" in path or path.startswith("Read_only") for path in comments)


def test_comment_check_reports_missing_and_wrong_comments() -> None:
    expected = check.expected_comments([BY_NAME["GT_Char_Std"]], ["en-US"])
    fake = FakeComments({path: dict(texts) for path, texts in expected.items()})
    first, second = list(expected)[:2]
    del fake[first]
    fake[second] = {"en-US": "something else"}
    results = check.comment_check(fake, expected)
    assert [(r.path, r.detail) for r in results if r.status == check.FAIL] == [
        (first, "no comment"),
        (second, "comment differs"),
    ]
    assert check.summarize(results)[check.PASS] == len(expected) - 2


def test_run_checks_comments_in_the_languages_asked() -> None:
    fake = FakeS7CommPlus(BLOCKS)
    args = args_for(comments=True, comment_language=["en-US", "de-DE"], no_offsets=True)
    results = [r for r in check.run(args, {"s7commplus": lambda _args: fake}) if r.protocol == "s7commplus comments"]
    assert results and {r.datatype for r in results} == {"en-US", "de-DE"}
    assert check.summarize(results)[check.PASS] == len(results)


def test_db_number_override() -> None:
    assert check.parse_numbers(["GT_Array_Std=141"]) == {"GT_Array_Std": 141}
    with pytest.raises(argparse.ArgumentTypeError):
        check.parse_numbers(["GT_Array_Std"])


def test_password_comes_only_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    options = {action.dest for action in check.build_parser()._actions}
    assert "password" not in options and "password_env" in options


def test_s7_1500_v18_reads_the_variants_without_the_opc_ua_types() -> None:
    v18 = {b["name"] for b in check.select_blocks(BLOCKS, "s7-1500-v1.8")}
    s1500 = {b["name"] for b in check.select_blocks(BLOCKS, "s7-1500")}
    assert {"GT_SysTypeArrays_V18_Opt", "GT_SysTypes_V18_Std"} <= v18
    assert not {"GT_SysTypeArrays_Opt", "GT_SysTypes_Std"} & v18
    assert v18 - {"GT_SysTypeArrays_V18_Opt", "GT_SysTypes_V18_Std"} == s1500 - {
        "GT_SysTypeArrays_Opt",
        "GT_SysTypes_Std",
    }
    fake = FakeSnap7(BLOCKS, target="S7-1500 V1.8")
    results = check.run(args_for(protocol="snap7", cpu="s7-1500-v1.8"), {"snap7": lambda args: fake})
    assert results and all(r.status == check.PASS for r in results)


def test_s7_300_reads_only_its_own_blocks_over_snap7() -> None:
    chosen = check.select_blocks(BLOCKS, "s7-300", standard_only=True)
    assert chosen and all(block["requires"] == ["S7-300"] for block in chosen)
    assert {block["name"] for block in chosen} >= {"Read_only_300", "GT_Scratch_300_Std"}
    fake = FakeSnap7(BLOCKS, target="S7-300")
    results = check.run(args_for(protocol="snap7", cpu="s7-300"), {"snap7": lambda args: fake})
    assert results and all(r.status == check.PASS for r in results)


def test_s7_300_defaults_to_slot_2_and_refuses_s7commplus() -> None:
    args = args_for(protocol="snap7", cpu="s7-300", slot=None)
    check.run(args, {"snap7": lambda _args: FakeSnap7(BLOCKS, target="S7-300")})
    assert args.slot == 2
    with pytest.raises(SystemExit, match="snap7"):
        check.run(args_for(protocol="both", cpu="s7-300"), {})


def test_s7_1200_v40_skips_the_wide_strings() -> None:
    names = {block["name"] for block in check.select_blocks(BLOCKS, "s7-1200-v4.0")}
    assert "GT_String_V40_Opt" in names and "GT_String_Opt" not in names
    assert "GT_Elementary_Opt" in names and "GT_Elementary1500_Opt" not in names


def test_db_name_override() -> None:
    blocks = check.load_expected(check.DEFAULT_EXPECTED)
    renamed = check.rename_blocks(blocks, check.parse_names(["GT_SysTypes_V18_Std=GT_SysTypes_Std"]))
    block = next(b for b in renamed if b["name"] == "GT_SysTypes_Std" and "S7-1500 V1.8" in b["requires"])
    assert block["leaves"] and all(leaf["path"].startswith("GT_SysTypes_Std.") for leaf in block["leaves"])
    # the original S7-1500 block keeps its name, and the input is not changed
    assert any(b["name"] == "GT_SysTypes_V18_Std" for b in blocks)
    with pytest.raises(argparse.ArgumentTypeError):
        check.parse_names(["GT_SysTypes_V18_Std"])
    with pytest.raises(argparse.ArgumentTypeError):
        check.rename_blocks(blocks, {"No_Such_Block": "X"})
