"""The data model behind the TIA sources and ``expected_values.json``.

A block is a tree of :class:`Member` objects. Each member has a type
(:class:`Elem`, :class:`Arr`, :class:`Struct` or :class:`UdtRef`) and a start
value. :func:`flatten` walks the tree into leaves: one per elementary value,
every array element and struct member on its own, with the leaf's symbolic
path, canonical value, SCL literal and, for a non-optimized block, its byte
and bit offset.

Offsets follow the standard (non-optimized) access layout of STEP 7:

* BOOLs are packed into bits, eight to a byte; any other type closes the byte;
* BYTE, CHAR, SINT and USINT start on any byte;
* everything else starts on an even byte (WORD alignment);
* a STRUCT, UDT or ARRAY starts on an even byte and takes an even number of
  bytes, so the next member starts on an even byte too;
* the elements of an ARRAY OF BOOL are packed bits; the elements of an array of
  structs or UDTs each start on an even byte.

The only part of this checked against a real PLC is the layout of the e2e
``Read_only`` DB; the README lists the cases that are educated guesses.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from . import codec

ONE_BYTE = {"BYTE", "CHAR", "SINT", "USINT", "OPC_UA_LOCALIZEDTEXTENCODINGMASK"}

SCL_NAMES = {
    "BOOL": "Bool",
    "BYTE": "Byte",
    "WORD": "Word",
    "DWORD": "DWord",
    "LWORD": "LWord",
    "SINT": "SInt",
    "INT": "Int",
    "DINT": "DInt",
    "LINT": "LInt",
    "USINT": "USInt",
    "UINT": "UInt",
    "UDINT": "UDInt",
    "ULINT": "ULInt",
    "REAL": "Real",
    "LREAL": "LReal",
    "CHAR": "Char",
    "WCHAR": "WChar",
    "TIME": "Time",
    "LTIME": "LTime",
    "S5TIME": "S5Time",
    "DATE": "Date",
    "TIME_OF_DAY": "Time_Of_Day",
    "LTOD": "LTime_Of_Day",
    "DATE_AND_TIME": "Date_And_Time",
    "LDT": "LDT",
    "DTL": "DTL",
    "HW_IO": "HW_IO",
    "DB_ANY": "DB_ANY",
    "OB_ANY": "OB_ANY",
    "CONN_R_ID": "CONN_R_ID",
    "EVENT_ANY": "EVENT_ANY",
    "OPC_UA_LOCALIZEDTEXTENCODINGMASK": "OPC_UA_LocalizedTextEncodingMask",
    "OPC_UA_BYTESTRINGACTUALLENGTH": "OPC_UA_ByteStringActualLength",
}

# Types the S7-1200 does not have (FW V4.x): DBs using any of them are S7-1500 only.
S7_1500_ONLY = {"LWORD", "LINT", "ULINT", "LTIME", "LTOD", "LDT", "S5TIME", "DATE_AND_TIME"}
# The system types have only been seen on an S7-1500 (the S7-1200 has some of them, untested).
S7_1500_ONLY |= set(codec.SYSTEM_TYPES)

# The CPUs a block can be meant for. "S7-1200" is FW V4.1 and later; FW V4.0 lacks WCHAR and WSTRING.
# The S7-300 has only the classic STEP 7 types and standard (non-optimized) access.
TARGETS = ("S7-300", "S7-1200 V4.0", "S7-1200", "S7-1500")
CLASSIC_TYPES = frozenset(
    {"BOOL", "BYTE", "WORD", "DWORD", "INT", "DINT", "REAL", "CHAR", "STRING"}
    | {"TIME", "S5TIME", "DATE", "TIME_OF_DAY", "DATE_AND_TIME"}
)
UNSUPPORTED: dict[str, frozenset[str]] = {
    "S7-1500": frozenset(),
    "S7-1200": frozenset(S7_1500_ONLY),
    "S7-1200 V4.0": frozenset(S7_1500_ONLY | {"WCHAR", "WSTRING"}),
    "S7-300": frozenset(set(SCL_NAMES) | {"STRING", "WSTRING"}) - CLASSIC_TYPES,
}

_INT_RANGES = {
    "SINT": (-(2**7), 2**7 - 1),
    "INT": (-(2**15), 2**15 - 1),
    "DINT": (-(2**31), 2**31 - 1),
    "LINT": (-(2**63), 2**63 - 1),
    "USINT": (0, 2**8 - 1),
    "UINT": (0, 2**16 - 1),
    "UDINT": (0, 2**32 - 1),
    "ULINT": (0, 2**64 - 1),
    "HW_IO": (0, 2**16 - 1),
    "DB_ANY": (0, 2**16 - 1),
    "OB_ANY": (-(2**15), 2**15 - 1),
    "CONN_R_ID": (0, 2**32 - 1),
    "EVENT_ANY": (0, 2**32 - 1),
    "OPC_UA_LOCALIZEDTEXTENCODINGMASK": (0, 2**8 - 1),
    "OPC_UA_BYTESTRINGACTUALLENGTH": (0, 2**32 - 1),
}


@dataclass(frozen=True)
class F:
    """A REAL or LREAL start value, kept as the decimal literal written in the source."""

    literal: str

    @property
    def value(self) -> float:
        return float(self.literal)


@dataclass(frozen=True)
class Elem:
    """An elementary type, named as in ``expected_values.json`` (``INT``, ``STRING[10]``, ``DTL``)."""

    datatype: str


@dataclass(frozen=True)
class Arr:
    """``Array[lo..hi, ...] of elem``."""

    dims: tuple[tuple[int, int], ...]
    elem: Type


@dataclass(frozen=True)
class Struct:
    members: tuple[Member, ...]


@dataclass(frozen=True)
class UdtRef:
    name: str


Type = Elem | Arr | Struct | UdtRef


@dataclass(frozen=True)
class Member:
    """A declared member. ``value`` is its start value (a UDT member: its default).

    Array values are nested lists in index order, struct and UDT values dicts
    (for a UDT instance only the members that differ from the UDT's defaults).
    ``write`` is the value ``check.py --write`` writes to a scratch leaf.
    ``section`` is the FB interface section (Input, Output, InOut, Static).
    """

    name: str
    type: Type
    value: Any = None
    write: Any = None
    section: str = "Static"


@dataclass(frozen=True)
class Udt:
    name: str
    members: tuple[Member, ...]
    title: str = ""


@dataclass
class Leaf:
    path: str
    member: str
    datatype: str
    value: Any
    literal: str
    start_value_from: str
    byte_offset: int | None = None
    bit: int | None = None
    write: Any = None

    @property
    def raw(self) -> bytes:
        return codec.encode(self.datatype, self.value)


@dataclass
class Block:
    """A DB as the sources declare it; ``family`` groups the optimized and standard variant."""

    name: str
    family: str
    members: tuple[Member, ...]
    optimized: bool
    number: int
    source: str
    role: str = "read-only"
    kind: str = "global DB"
    type_name: str | None = None  # the UDT or FB a typed DB is declared of
    title: str = ""
    notes: list[str] = field(default_factory=list)
    classic: bool = False  # an S7-300 block: classic STL source and literals

    @property
    def variant(self) -> str:
        return "optimized" if self.optimized else "standard"


# --------------------------------------------------------------------------- literals


def scl_escape(text: str) -> str:
    out = []
    for ch in text:
        if ch == "$":
            out.append("$$")
        elif ch == "'":
            out.append("$'")
        elif ch == "\t":
            out.append("$T")
        elif ch == "\r":
            out.append("$R")
        elif ch == "\n":
            out.append("$L")
        else:
            out.append(ch)
    return "".join(out)


def _duration(prefix: str, amount: int, units: list[tuple[str, int]]) -> str:
    sign = "-" if amount < 0 else ""
    rest = abs(amount)
    parts = []
    for name, size in units:
        count, rest = divmod(rest, size)
        if count:
            parts.append(f"{count}{name}")
    smallest = units[-1][0]
    return f"{prefix}#{sign}{'_'.join(parts) or '0' + smallest}"


_MS_UNITS = [("D", 86_400_000), ("H", 3_600_000), ("M", 60_000), ("S", 1000), ("MS", 1)]
_NS_UNITS = [
    ("D", 86_400 * codec.NS_PER_S),
    ("H", 3_600 * codec.NS_PER_S),
    ("M", 60 * codec.NS_PER_S),
    ("S", codec.NS_PER_S),
    ("MS", 1_000_000),
    ("US", 1000),
    ("NS", 1),
]


def _clock(ms_or_ns: int, digits: int) -> str:
    per_s = 10**digits
    seconds, fraction = divmod(ms_or_ns, per_s)
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{fraction:0{digits}d}"


def literal(datatype: str, value: Any, classic: bool = False) -> str:
    """The SCL start-value literal for a canonical value; ``classic`` writes the S7-300 (STL) form."""
    if classic:
        if datatype in ("BYTE", "WORD", "DWORD"):
            prefix = {"BYTE": "B", "WORD": "W", "DWORD": "DW"}[datatype]
            return f"{prefix}#16#{value:0{codec.SIZES[datatype] * 2}X}"
        if datatype == "INT":
            return str(value)
        if datatype == "DINT":
            return f"L#{value}"
    st = codec.string_type(datatype)
    if st is not None:
        return f"'{scl_escape(value)}'" if st[0] == "STRING" else f"WSTRING#'{scl_escape(value)}'"
    if datatype == "BOOL":
        return "TRUE" if value else "FALSE"
    if datatype in ("BYTE", "WORD", "DWORD", "LWORD"):
        width = codec.SIZES[datatype] * 2
        return f"{datatype}#16#{value:0{width}X}"
    if datatype == "OPC_UA_LOCALIZEDTEXTENCODINGMASK":
        return f"16#{value:02X}"
    if datatype in codec.SYSTEM_TYPES:
        return str(value)  # untyped, as in the blocks of s7commplus #192 that TIA accepted
    if datatype in _INT_RANGES:
        # Typed literals for the 64-bit types and the range limits, so no limit is read as a wider type.
        if datatype in ("LINT", "ULINT", "UDINT") or value in _INT_RANGES[datatype]:
            return f"{datatype}#{value}"
        return str(value)
    if datatype in ("REAL", "LREAL"):
        return repr(float(value))  # model values normally come as F(), which keeps the written literal
    if datatype == "CHAR":
        return f"'{scl_escape(value)}'"
    if datatype == "WCHAR":
        return f"WCHAR#'{scl_escape(value)}'"
    if datatype == "TIME":
        return _duration("T", value, _MS_UNITS)
    if datatype == "LTIME":
        return _duration("LT", value, _NS_UNITS)
    if datatype == "S5TIME":
        return _duration("S5T", value, _MS_UNITS[1:])
    if datatype == "DATE":
        return f"D#{value}"
    if datatype == "TIME_OF_DAY":
        return f"TOD#{_clock(value, 3)}"
    if datatype == "LTOD":
        return f"LTOD#{_clock(value, 9)}"
    if datatype in ("DATE_AND_TIME", "LDT", "DTL"):
        prefix = {"DATE_AND_TIME": "DT", "LDT": "LDT", "DTL": "DTL"}[datatype]
        return f"{prefix}#{value.replace('T', '-')}"
    raise ValueError(f"no literal for {datatype}")


def default_value(datatype: str) -> Any:
    """The value TIA gives a member that has no start value."""
    st = codec.string_type(datatype)
    if st is not None or datatype in ("CHAR", "WCHAR"):
        return "" if st is not None else "\x00"
    if datatype == "BOOL":
        return False
    if datatype in ("REAL", "LREAL"):
        return 0.0
    if datatype == "DATE":
        return "1990-01-01"
    if datatype == "DATE_AND_TIME":
        return "1990-01-01T00:00:00.000"
    if datatype in ("LDT", "DTL"):
        return "1970-01-01T00:00:00.000000000"
    return 0


# --------------------------------------------------------------------------- validation


def check_value(datatype: str, value: Any) -> None:
    """Raise ValueError when ``value`` is outside the datatype's range."""
    if datatype in _INT_RANGES:
        lo, hi = _INT_RANGES[datatype]
        if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
            raise ValueError(f"{datatype} cannot hold {value!r}")
    codec.encode(datatype, value)  # raises for anything else that does not fit


# --------------------------------------------------------------------------- layout


class _Cursor:
    def __init__(self) -> None:
        self.byte = 0
        self.bit: int | None = None

    def close_bits(self) -> None:
        if self.bit is not None:
            self.byte += 1
            self.bit = None

    def align(self, n: int) -> int:
        self.close_bits()
        self.byte += (-self.byte) % n
        return self.byte

    def bool(self) -> tuple[int, int]:
        if self.bit is None:
            self.bit = 0
        position = (self.byte, self.bit)
        self.bit += 1
        if self.bit == 8:
            self.byte += 1
            self.bit = None
        return position

    def end(self) -> int:
        self.close_bits()
        return self.byte


def _even(n: int) -> int:
    return n + n % 2


def _indices(dims: tuple[tuple[int, int], ...]) -> list[tuple[int, ...]]:
    return list(itertools.product(*(range(lo, hi + 1) for lo, hi in dims)))


def _nested(value: Any, index: tuple[int, ...], dims: tuple[tuple[int, int], ...]) -> Any:
    for i, (lo, _hi) in zip(index, dims, strict=False):
        value = value[i - lo]
    return value


class Flattener:
    def __init__(self, udts: dict[str, Udt], with_offsets: bool, classic: bool = False) -> None:
        self.udts = udts
        self.with_offsets = with_offsets
        self.classic = classic
        self.leaves: list[Leaf] = []

    def members(self, members: tuple[Member, ...], prefix: str, base: int, source: str) -> int:
        """Flatten ``members`` (each with its own start value); return the bytes they take."""
        cursor = _Cursor()
        for member in members:
            self._member(
                member.name, member.type, member.value, prefix, base, cursor, source, member.name, member.write
            )
        return cursor.end()

    def _member(
        self,
        name: str,
        typ: Type,
        value: Any,
        prefix: str,
        base: int,
        cursor: _Cursor,
        source: str,
        comment: str,
        write: Any,
    ) -> None:
        path = f"{prefix}.{name}" if prefix else name
        if isinstance(typ, Elem):
            self._elem(path, typ.datatype, value, base, cursor, source, comment, write)
        elif isinstance(typ, (Struct, UdtRef)):
            start = cursor.align(2)
            used = self._composite(typ, value, path, base + start, source)
            cursor.byte = start + _even(used)
        elif isinstance(typ, Arr):
            start = cursor.align(2)
            used = self._array(typ, value, path, base + start, source, comment, write)
            cursor.byte = start + _even(used)
        else:  # pragma: no cover
            raise TypeError(typ)

    def _elem(
        self,
        path: str,
        datatype: str,
        value: Any,
        base: int,
        cursor: _Cursor,
        source: str,
        comment: str,
        write: Any,
    ) -> None:
        if value is None:
            value = default_value(datatype)
            source = "type default"
        if isinstance(value, F):
            lit, value = value.literal, value.value
        else:
            lit = literal(datatype, value, self.classic)
        check_value(datatype, value)
        if write is not None:
            check_value(datatype, write)
        bit = None
        if datatype == "BOOL":
            offset, bit = cursor.bool()
        else:
            offset = cursor.align(1 if datatype in ONE_BYTE else 2)
            cursor.byte += codec.size_of(datatype)
        leaf = Leaf(path, comment, datatype, value, lit, source, write=write)
        if self.with_offsets:
            leaf.byte_offset, leaf.bit = base + offset, bit
        self.leaves.append(leaf)

    def _composite(self, typ: Struct | UdtRef, value: Any, path: str, base: int, source: str) -> int:
        values = dict(value or {})
        cursor = _Cursor()
        if isinstance(typ, Struct):
            for member in typ.members:
                self._member(
                    member.name,
                    member.type,
                    values.pop(member.name, member.value),
                    path,
                    base,
                    cursor,
                    source,
                    member.name,
                    member.write,
                )
        else:
            udt = self.udts[typ.name]
            for member in udt.members:
                if member.name in values:
                    sub_value, sub_source = values.pop(member.name), source
                    if isinstance(member.type, (Struct, UdtRef)) and isinstance(member.value, dict):
                        sub_value = {**member.value, **sub_value}
                else:
                    sub_value, sub_source = member.value, "UDT default"
                self._member(member.name, member.type, sub_value, path, base, cursor, sub_source, member.name, None)
        if values:
            raise ValueError(f"{path}: no members {sorted(values)}")
        return cursor.end()

    def _array(self, typ: Arr, value: Any, path: str, base: int, source: str, comment: str, write: Any) -> int:
        indices = _indices(typ.dims)
        elem = typ.elem
        if isinstance(elem, Elem) and elem.datatype == "BOOL":
            cursor = _Cursor()
            for index in indices:
                if index[-1] == typ.dims[-1][0]:
                    cursor.close_bits()  # each row starts on a new byte (seen on an S7-1500)
                self._elem(
                    _index_path(path, index),
                    "BOOL",
                    _nested(value, index, typ.dims),
                    base,
                    cursor,
                    source,
                    comment,
                    None,
                )
            return cursor.end()
        position = 0
        for index in indices:
            element_value = None if value is None else _nested(value, index, typ.dims)
            element_path = _index_path(path, index)
            if isinstance(elem, Elem):
                cursor = _Cursor()
                self._elem(element_path, elem.datatype, element_value, base + position, cursor, source, comment, None)
                width = cursor.end()
                if elem.datatype not in ONE_BYTE and width % 2:
                    raise ValueError(f"{path}: odd-sized array elements ({elem.datatype}) have an unknown layout")
            else:
                width = _even(self._composite(elem, element_value, element_path, base + position, source))  # type: ignore[arg-type]
            position += width
        return position


def _index_path(path: str, index: tuple[int, ...]) -> str:
    return f"{path}[{','.join(str(i) for i in index)}]"


def flatten(block: Block, udts: dict[str, Udt], fb_members: tuple[Member, ...] | None = None) -> tuple[list[Leaf], int]:
    """The leaves of ``block`` (paths prefixed with the block name) and its size in bytes."""
    flat = Flattener(udts, with_offsets=not block.optimized, classic=block.classic)
    if block.kind == "UDT DB":
        assert block.type_name is not None
        udt_value = {m.name: m.value for m in block.members}
        size = flat._composite(UdtRef(block.type_name), udt_value, block.name, 0, "DB")
    elif block.kind == "instance DB":
        assert fb_members is not None
        overrides = {m.name: m.value for m in block.members}
        cursor = _Cursor()
        for member in fb_members:
            if member.name in overrides:
                value, source = overrides.pop(member.name), "DB"
            else:
                value, source = member.value, "FB default"
            flat._member(member.name, member.type, value, block.name, 0, cursor, source, member.name, None)
        if overrides:
            raise ValueError(f"{block.name}: no members {sorted(overrides)}")
        size = cursor.end()
    else:
        size = flat.members(block.members, block.name, 0, "DB")
    return flat.leaves, size


def base_type(datatype: str) -> str:
    """``STRING`` or ``WSTRING`` for a string of any length, else ``datatype``."""
    st = codec.string_type(datatype)
    return st[0] if st is not None else datatype


def supports(target: str, typ: Type, udts: dict[str, Udt]) -> bool:
    """Whether ``target`` has every type in ``typ``."""
    if isinstance(typ, Elem):
        return base_type(typ.datatype) not in UNSUPPORTED[target]
    if isinstance(typ, Arr):
        return supports(target, typ.elem, udts)
    members = typ.members if isinstance(typ, Struct) else udts[typ.name].members
    return all(supports(target, m.type, udts) for m in members)


def fits(target: str, members: tuple[Member, ...], udts: dict[str, Udt], optimized: bool) -> bool:
    """Whether a block of ``members`` compiles on ``target``."""
    if optimized and target == "S7-300":
        return False
    return all(supports(target, m.type, udts) for m in members)


def requires_s7_1500(members: tuple[Member, ...], udts: dict[str, Udt]) -> bool:
    return not all(supports("S7-1200", m.type, udts) for m in members)


def _map_elements(value: Any, depth: int, fn: Any) -> Any:
    """Apply ``fn`` to each element of a nested-list array value ``depth`` levels deep."""
    if value is None:
        return None
    if depth == 0:
        return fn(value)
    return [_map_elements(v, depth - 1, fn) for v in value]


def _strip_type(target: str, typ: Type, value: Any, udts: dict[str, Udt]) -> tuple[Type, Any] | None:
    """``typ`` and ``value`` without what ``target`` lacks; None when nothing is left.

    A UDT is kept whole or dropped: variants never redefine a UDT.
    """
    if isinstance(typ, (Elem, UdtRef)):
        return (typ, value) if supports(target, typ, udts) else None
    if isinstance(typ, Arr):
        stripped = _strip_type(target, typ.elem, None, udts)
        if stripped is None:
            return None
        if isinstance(typ.elem, Struct):
            value = _map_elements(value, len(typ.dims), lambda v: _strip_value(target, typ.elem, v, udts))
        return Arr(typ.dims, stripped[0]), value
    kept = strip_members(target, typ.members, udts)
    if not kept:
        return None
    return Struct(kept), _strip_value(target, typ, value, udts)


def _strip_value(target: str, typ: Struct, value: Any, udts: dict[str, Udt]) -> Any:
    """A struct's start value without the members ``target`` lacks."""
    if not isinstance(value, dict):
        return value
    declared = {m.name: m.type for m in typ.members}
    out = {}
    for name, sub in value.items():
        stripped = _strip_type(target, declared[name], sub, udts)
        if stripped is not None:
            out[name] = stripped[1]
    return out


def strip_members(target: str, members: tuple[Member, ...], udts: dict[str, Udt]) -> tuple[Member, ...]:
    """``members`` without the ones, or the parts of them, that ``target`` lacks."""
    kept = []
    for member in members:
        stripped = _strip_type(target, member.type, member.value, udts)
        if stripped is not None:
            kept.append(Member(member.name, stripped[0], stripped[1], member.write, member.section))
    return tuple(kept)


def variant_name(name: str, suffix: str) -> str:
    """``GT_String_Std`` -> ``GT_String_V40_Std``; a name without _Opt/_Std gets the suffix at the end."""
    for tail in ("_Opt", "_Std"):
        if name.endswith(tail):
            return f"{name[: -len(tail)]}_{suffix}{tail}"
    return f"{name}_{suffix}"


def scl_type(typ: Type) -> str:
    if isinstance(typ, Elem):
        st = codec.string_type(typ.datatype)
        if st is not None:
            return f"{'String' if st[0] == 'STRING' else 'WString'}[{st[1]}]"
        return SCL_NAMES[typ.datatype]
    if isinstance(typ, Arr):
        dims = ", ".join(f"{lo}..{hi}" for lo, hi in typ.dims)
        return f"Array[{dims}] of {scl_type(typ.elem)}"
    if isinstance(typ, UdtRef):
        return f'"{typ.name}"'
    return "Struct"


def dtl_members(value: str) -> list[tuple[str, int]]:
    moment, ns = codec.parse_iso(value)
    return [
        ("YEAR", moment.year),
        ("MONTH", moment.month),
        ("DAY", moment.day),
        ("WEEKDAY", codec.weekday_of(moment)),
        ("HOUR", moment.hour),
        ("MINUTE", moment.minute),
        ("SECOND", moment.second),
        ("NANOSECOND", ns),
    ]


__all__ = [
    "Arr",
    "Block",
    "Elem",
    "F",
    "Leaf",
    "Member",
    "Struct",
    "Udt",
    "UdtRef",
    "flatten",
    "literal",
    "requires_s7_1500",
    "fits",
    "strip_members",
    "supports",
    "variant_name",
    "scl_type",
]
