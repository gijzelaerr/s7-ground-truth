"""Library-neutral codec for S7 memory images.

Both PLC libraries hand back raw bytes (python-snap7 a slice of a DB read,
s7commplus the value of one symbolic read), so the checker compares those
bytes, decoded here, with the canonical JSON value in ``expected_values.json``.
Neither library is imported, so the comparison does not depend on how a
library maps a PLC type to a Python type.

Canonical JSON values, per datatype:

* BOOL: ``true``/``false``
* BYTE, WORD, DWORD, LWORD, SINT ... ULINT: integer
* REAL, LREAL: number (a REAL compares after rounding to float32)
* CHAR, WCHAR, STRING[n], WSTRING[n]: string
* TIME, S5TIME: integer milliseconds; LTIME: integer nanoseconds
* TIME_OF_DAY: integer milliseconds since midnight; LTOD: integer nanoseconds
* DATE: ``"YYYY-MM-DD"``
* DATE_AND_TIME: ``"YYYY-MM-DDTHH:MM:SS.mmm"``
* LDT, DTL: ``"YYYY-MM-DDTHH:MM:SS.nnnnnnnnn"`` (nanoseconds)
* the S7-1500 system types (HW_IO, DB_ANY, OB_ANY, CONN_R_ID, EVENT_ANY and the
  two OPC UA types): integer, stored as their elementary wire type (see
  :data:`SYSTEM_TYPES`)

The weekday that DATE_AND_TIME and DTL store is not part of the value; it is
in ``raw_hex`` and checked separately (see :func:`weekday_of`).
"""

from __future__ import annotations

import datetime
import math
import re
import struct
from typing import Any

EPOCH_1990 = datetime.date(1990, 1, 1)
EPOCH_1970 = datetime.date(1970, 1, 1)
NS_PER_S = 1_000_000_000
S5_BASES_MS = (10, 100, 1000, 10000)

_FIXED: dict[str, str] = {
    "BYTE": ">B",
    "WORD": ">H",
    "DWORD": ">I",
    "LWORD": ">Q",
    "SINT": ">b",
    "INT": ">h",
    "DINT": ">i",
    "LINT": ">q",
    "USINT": ">B",
    "UINT": ">H",
    "UDINT": ">I",
    "ULINT": ">Q",
    "REAL": ">f",
    "LREAL": ">d",
    "TIME": ">i",
    "LTIME": ">q",
    "TIME_OF_DAY": ">I",
    "LTOD": ">Q",
    "LDT": ">q",
    "DATE": ">H",
}

# S7-1500 system types: each is stored as an elementary integer type. OB_ANY is a signed INT,
# the others are unsigned (s7commplus #192, measured on a CPU 1512SP-1 PN FW V2.9).
SYSTEM_TYPES: dict[str, str] = {
    "HW_IO": ">H",
    "DB_ANY": ">H",
    "OB_ANY": ">h",
    "CONN_R_ID": ">I",
    "EVENT_ANY": ">I",
    "OPC_UA_LOCALIZEDTEXTENCODINGMASK": ">B",
    "OPC_UA_BYTESTRINGACTUALLENGTH": ">I",
}
_FIXED.update(SYSTEM_TYPES)

# Byte size of every fixed-size type (BOOL is one byte when read on its own).
SIZES: dict[str, int] = {
    "BOOL": 1,
    "CHAR": 1,
    "WCHAR": 2,
    "S5TIME": 2,
    "DATE_AND_TIME": 8,
    "DTL": 12,
    **{name: struct.calcsize(fmt) for name, fmt in _FIXED.items()},
}

_STRING_RE = re.compile(r"^(STRING|WSTRING)\[(\d+)\]$")
_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?$")


class CodecError(ValueError):
    """Bytes or a value that do not fit the datatype."""


def string_type(datatype: str) -> tuple[str, int] | None:
    """``("STRING", 10)`` for ``"STRING[10]"``, None for other types."""
    match = _STRING_RE.match(datatype)
    return (match.group(1), int(match.group(2))) if match else None


def size_of(datatype: str) -> int:
    """Bytes a leaf of ``datatype`` takes in a non-optimized DB."""
    st = string_type(datatype)
    if st is not None:
        kind, length = st
        return 2 + length if kind == "STRING" else 4 + 2 * length
    try:
        return SIZES[datatype]
    except KeyError:
        raise CodecError(f"unknown datatype {datatype!r}") from None


def _bcd(value: int) -> int:
    if value >> 4 > 9 or value & 0x0F > 9:
        raise CodecError(f"0x{value:02X} is not BCD")
    return (value >> 4) * 10 + (value & 0x0F)


def _to_bcd(value: int) -> int:
    return ((value // 10) << 4) | (value % 10)


def parse_iso(text: str) -> tuple[datetime.datetime, int]:
    """``(datetime to the second, nanoseconds)`` from ``YYYY-MM-DDTHH:MM:SS[.f]``."""
    match = _ISO_RE.match(text)
    if match is None:
        raise CodecError(f"not an ISO date and time: {text!r}")
    year, month, day, hour, minute, second = (int(part) for part in match.groups()[:6])
    fraction = match.group(7) or ""
    ns = int(fraction.ljust(9, "0")) if fraction else 0
    return datetime.datetime(year, month, day, hour, minute, second), ns


def format_iso(moment: datetime.datetime, ns: int, digits: int = 9) -> str:
    """Inverse of :func:`parse_iso`, with ``digits`` fractional digits (0 for none)."""
    base = moment.strftime("%Y-%m-%dT%H:%M:%S")
    if digits == 0:
        return base
    return f"{base}.{str(ns).rjust(9, '0')[:digits]}"


def weekday_of(moment: datetime.date) -> int:
    """The S7 weekday of a date: 1 = Sunday ... 7 = Saturday."""
    return moment.isoweekday() % 7 + 1


def _s5time_encode(ms: int) -> int:
    for code, base in enumerate(S5_BASES_MS):
        if ms % base == 0 and ms // base <= 999:
            count = ms // base
            return (code << 12) | (_to_bcd(count // 100) << 8) | _to_bcd(count % 100)
    raise CodecError(f"S5TIME cannot hold {ms} ms exactly")


def _encode_text(value: Any, encoding: str) -> bytes:
    if not isinstance(value, str):
        raise CodecError(f"expected a string, got {value!r}")
    try:
        return value.encode(encoding)
    except UnicodeEncodeError as exc:
        raise CodecError(f"{value!r} does not fit {encoding}: {exc}") from None


def encode(datatype: str, value: Any) -> bytes:
    """The memory image of ``value`` (canonical JSON form) as a non-optimized DB holds it.

    STRING and WSTRING images are the full declared size: header, characters,
    then zero padding up to the declared length.
    """
    if datatype == "BOOL":
        if not isinstance(value, bool):
            raise CodecError(f"BOOL takes true/false, got {value!r}")
        return b"\x01" if value else b"\x00"
    if datatype == "TIME_OF_DAY" and not 0 <= value < 86_400_000:
        raise CodecError(f"TIME_OF_DAY out of range: {value}")
    if datatype == "LTOD" and not 0 <= value < 86_400 * NS_PER_S:
        raise CodecError(f"LTOD out of range: {value}")
    if datatype == "DATE":
        days = (datetime.date.fromisoformat(value) - EPOCH_1990).days
        return struct.pack(">H", days)
    if datatype == "LDT":
        moment, ns = parse_iso(value)
        seconds = (moment - datetime.datetime(1970, 1, 1)) // datetime.timedelta(seconds=1)
        return struct.pack(">q", seconds * NS_PER_S + ns)
    fmt = _FIXED.get(datatype)
    if fmt is not None:
        try:
            return struct.pack(fmt, value)
        except struct.error as exc:
            raise CodecError(f"{datatype} cannot hold {value!r}: {exc}") from None
    if datatype == "CHAR":
        data = _encode_text(value, "latin-1")
        if len(data) != 1:
            raise CodecError(f"CHAR takes one Latin-1 character, got {value!r}")
        return data
    if datatype == "WCHAR":
        data = _encode_text(value, "utf-16-be")
        if len(data) != 2:
            raise CodecError(f"WCHAR takes one BMP character, got {value!r}")
        return data
    if datatype == "S5TIME":
        return struct.pack(">H", _s5time_encode(value))
    if datatype == "DATE_AND_TIME":
        moment, ns = parse_iso(value)
        if not 1990 <= moment.year <= 2089:
            raise CodecError(f"DATE_AND_TIME holds 1990 to 2089, got {value}")
        ms = ns // 1_000_000
        head = bytes(
            _to_bcd(part)
            for part in (moment.year % 100, moment.month, moment.day, moment.hour, moment.minute, moment.second)
        )
        return head + bytes([_to_bcd(ms // 10), ((ms % 10) << 4) | weekday_of(moment)])
    if datatype == "DTL":
        moment, ns = parse_iso(value)
        return struct.pack(
            ">HBBBBBBI",
            moment.year,
            moment.month,
            moment.day,
            weekday_of(moment),
            moment.hour,
            moment.minute,
            moment.second,
            ns,
        )
    st = string_type(datatype)
    if st is not None:
        kind, length = st
        if kind == "STRING":
            chars = _encode_text(value, "latin-1")
            if len(chars) > length:
                raise CodecError(f"{datatype} cannot hold {len(chars)} characters")
            return bytes([length, len(chars)]) + chars.ljust(length, b"\x00")
        chars = _encode_text(value, "utf-16-be")
        if len(chars) // 2 > length:
            raise CodecError(f"{datatype} cannot hold {len(chars) // 2} characters")
        return struct.pack(">HH", length, len(chars) // 2) + chars.ljust(2 * length, b"\x00")
    raise CodecError(f"unknown datatype {datatype!r}")


def decode(datatype: str, raw: bytes) -> Any:
    """The canonical JSON value of ``raw``; raises :class:`CodecError` when it does not fit.

    STRING and WSTRING accept either the full declared image or one cut after
    the current characters, since a symbolic read may return either.
    """
    if datatype == "BOOL":
        if len(raw) != 1:
            raise CodecError(f"BOOL needs 1 byte, got {len(raw)}")
        return raw[0] != 0
    st = string_type(datatype)
    if st is not None:
        kind, length = st
        if kind == "STRING":
            if len(raw) < 2:
                raise CodecError("STRING image shorter than its header")
            maximum, current = raw[0], raw[1]
            if maximum != length or current > maximum or len(raw) < 2 + current:
                raise CodecError(
                    f"STRING header max={maximum} len={current} does not fit {datatype} ({len(raw)} bytes)"
                )
            return raw[2 : 2 + current].decode("latin-1")
        if len(raw) < 4:
            raise CodecError("WSTRING image shorter than its header")
        maximum, current = struct.unpack_from(">HH", raw)
        if maximum != length or current > maximum or len(raw) < 4 + 2 * current:
            raise CodecError(f"WSTRING header max={maximum} len={current} does not fit {datatype} ({len(raw)} bytes)")
        try:
            return raw[4 : 4 + 2 * current].decode("utf-16-be")
        except UnicodeDecodeError as exc:
            raise CodecError(f"WSTRING is not UTF-16: {exc}") from None
    expected = size_of(datatype)
    if len(raw) != expected:
        raise CodecError(f"{datatype} needs {expected} bytes, got {len(raw)}")
    if datatype == "DATE":
        return (EPOCH_1990 + datetime.timedelta(days=struct.unpack(">H", raw)[0])).isoformat()
    if datatype == "LDT":
        total = struct.unpack(">q", raw)[0]
        if total < 0:
            raise CodecError(f"negative LDT {total}")
        moment = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=total // NS_PER_S)
        return format_iso(moment, total % NS_PER_S)
    fmt = _FIXED.get(datatype)
    if fmt is not None:
        return struct.unpack(fmt, raw)[0]
    if datatype == "CHAR":
        return raw.decode("latin-1")
    if datatype == "WCHAR":
        try:
            return raw.decode("utf-16-be")
        except UnicodeDecodeError as exc:
            raise CodecError(f"WCHAR is not UTF-16: {exc}") from None
    if datatype == "S5TIME":
        word = struct.unpack(">H", raw)[0]
        count = _bcd((word >> 8) & 0x0F) * 100 + _bcd(word & 0xFF)
        return count * S5_BASES_MS[(word >> 12) & 0x3]
    if datatype == "DATE_AND_TIME":
        year, month, day, hour, minute, second = (_bcd(byte) for byte in raw[:6])
        if raw[7] >> 4 > 9:
            raise CodecError("DATE_AND_TIME milliseconds are not BCD")
        ms = _bcd(raw[6]) * 10 + (raw[7] >> 4)
        year += 1900 if year >= 90 else 2000
        try:
            moment = datetime.datetime(year, month, day, hour, minute, second)
        except ValueError as exc:
            raise CodecError(f"DATE_AND_TIME is not a date: {exc}") from None
        return format_iso(moment, ms * 1_000_000, digits=3)
    if datatype == "DTL":
        year, month, day, _weekday, hour, minute, second, ns = struct.unpack(">HBBBBBBI", raw)
        try:
            moment = datetime.datetime(year, month, day, hour, minute, second)
        except ValueError as exc:
            raise CodecError(f"DTL is not a date: {exc}") from None
        if ns >= NS_PER_S:
            raise CodecError(f"DTL nanoseconds out of range: {ns}")
        return format_iso(moment, ns)
    raise CodecError(f"unknown datatype {datatype!r}")


def stored_weekday(datatype: str, raw: bytes) -> int | None:
    """The weekday a DATE_AND_TIME or DTL image stores, None for other types."""
    if datatype == "DATE_AND_TIME" and len(raw) == 8:
        return raw[7] & 0x0F
    if datatype == "DTL" and len(raw) == 12:
        return raw[4]
    return None


def values_equal(datatype: str, got: Any, want: Any) -> bool:
    """Whether a decoded value matches the expected canonical value."""
    if datatype == "REAL":
        if not isinstance(got, float) or isinstance(want, bool):
            return False
        want32 = struct.unpack(">f", struct.pack(">f", float(want)))[0]
        return got == want32 or (math.isnan(got) and math.isnan(want32))
    if datatype == "LREAL":
        if not isinstance(got, float) or isinstance(want, bool):
            return False
        return got == float(want) or (math.isnan(got) and math.isnan(float(want)))
    if isinstance(want, bool) != isinstance(got, bool):
        return False
    return bool(got == want)
