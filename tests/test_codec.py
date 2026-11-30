"""The codec: known images, round trips, and agreement with both PLC libraries."""

from __future__ import annotations

import datetime
import struct

import pytest

from check import load_expected
from groundtruth import codec

LEAVES = [leaf for block in load_expected() for leaf in block["leaves"]]


@pytest.mark.parametrize(
    ("datatype", "value", "raw_hex"),
    [
        ("BOOL", True, "01"),
        ("INT", -32768, "8000"),
        ("DWORD", 0xDEADBEEF, "deadbeef"),
        ("REAL", 123.45, "42f6e666"),
        ("TIME", -1500, "fffffa24"),
        ("S5TIME", 1230, "0123"),
        ("S5TIME", 45_000, "1450"),
        ("S5TIME", 9_990_000, "3999"),
        ("DATE", "1990-01-01", "0000"),
        ("DATE", "2026-11-30", "34aa"),
        ("TIME_OF_DAY", 45_296_789, "02b32c95"),
        ("DATE_AND_TIME", "2026-11-30T12:34:56.789", "2611301234567892"),
        ("DATE_AND_TIME", "1990-01-01T00:00:00.000", "9001010000000002"),
        ("DTL", "2026-11-30T12:34:56.123456789", "07ea0b1e020c2238075bcd15"),
        ("DTL", "1970-01-01T00:00:00.000000000", "07b2010105000000" + "00000000"),
        ("LDT", "1970-01-01T00:00:00.000000000", "0000000000000000"),
        ("LDT", "2262-04-11T23:47:16.854775807", "7fffffffffffffff"),
        ("STRING[4]", "ab", "04026162" + "0000"),
        ("WSTRING[2]", "€", "00020001" + "20ac" + "0000"),
        ("CHAR", "ä", "e4"),
        ("OB_ANY", -221, "ff23"),
        ("HW_IO", 65535, "ffff"),
        ("OPC_UA_LOCALIZEDTEXTENCODINGMASK", 5, "05"),
        ("OPC_UA_BYTESTRINGACTUALLENGTH", 3000000251, "b2d05efb"),
    ],
)
def test_known_images(datatype: str, value: object, raw_hex: str) -> None:
    assert codec.encode(datatype, value).hex() == raw_hex
    assert codec.values_equal(datatype, codec.decode(datatype, bytes.fromhex(raw_hex)), value)


@pytest.mark.parametrize("leaf", LEAVES, ids=lambda leaf: leaf["path"])
def test_every_expected_value_round_trips(leaf: dict) -> None:
    raw = bytes.fromhex(leaf["raw_hex"])
    assert len(raw) == codec.size_of(leaf["datatype"])
    assert codec.values_equal(leaf["datatype"], codec.decode(leaf["datatype"], raw), leaf["value"])


def test_short_string_reads_decode() -> None:
    # A symbolic read may stop after the current characters.
    assert codec.decode("STRING[10]", bytes([10, 3]) + b"abc") == "abc"
    assert codec.decode("WSTRING[10]", struct.pack(">HH", 10, 1) + "x".encode("utf-16-be")) == "x"


@pytest.mark.parametrize(
    ("datatype", "raw_hex"),
    [
        ("STRING[10]", "0a0b" + "00" * 10),  # current length beyond the maximum
        ("STRING[10]", "0503616263"),  # maximum differs from the declaration
        ("INT", "01"),
        ("S5TIME", "00af"),  # not BCD
        ("DTL", "07ea0d1e020c22380000000000"),  # 13 bytes
        ("DTL", "07ea0d1e020c223800000000"),  # month 13
    ],
)
def test_bad_images_are_rejected(datatype: str, raw_hex: str) -> None:
    with pytest.raises(codec.CodecError):
        codec.decode(datatype, bytes.fromhex(raw_hex))


@pytest.mark.parametrize(
    ("datatype", "value"),
    [
        ("STRING[2]", "abc"),
        ("CHAR", "€"),
        ("S5TIME", 12_345),
        ("DATE_AND_TIME", "2090-01-01T00:00:00.000"),
        ("INT", 40000),
    ],
)
def test_values_that_do_not_fit_are_rejected(datatype: str, value: object) -> None:
    with pytest.raises(codec.CodecError):
        codec.encode(datatype, value)


def test_real_compares_as_float32() -> None:
    raw = struct.pack(">f", 0.1)
    assert codec.values_equal("REAL", codec.decode("REAL", raw), 0.1)
    assert not codec.values_equal("REAL", codec.decode("REAL", raw), 0.2)
    assert not codec.values_equal("LREAL", 0.10000000149011612, 0.1)


def test_bool_and_int_are_not_confused() -> None:
    assert not codec.values_equal("USINT", True, 1)
    assert not codec.values_equal("BOOL", 1, True)


def test_weekday() -> None:
    assert codec.weekday_of(datetime.date(2026, 11, 29)) == 1  # Sunday
    assert codec.weekday_of(datetime.date(2026, 11, 30)) == 2  # Monday
    assert codec.stored_weekday("DTL", codec.encode("DTL", "1970-01-01T00:00:00.000000000")) == 5  # Thursday


# --------------------------------------------------------------------------- cross-checks with the libraries

_SOFT = {
    "TIME_OF_DAY": "TIMEOFDAY",
    "DATE_AND_TIME": "DATEANDTIME",
}


def _s7commplus_python(datatype: str, value: object) -> object:
    """The Python value s7commplus.values.decode gives for a canonical value."""
    if datatype in ("TIME", "S5TIME"):
        return datetime.timedelta(milliseconds=value)  # type: ignore[arg-type]
    if datatype == "LTIME":
        return (
            datetime.timedelta(microseconds=int(value) // 1000)
            if int(value) >= 0
            else -datetime.timedelta(  # type: ignore[call-overload]
                microseconds=-int(value) // 1000  # type: ignore[call-overload]
            )
        )
    if datatype == "TIME_OF_DAY":
        return (datetime.datetime.min + datetime.timedelta(milliseconds=value)).time()  # type: ignore[arg-type]
    if datatype == "LTOD":
        return (datetime.datetime.min + datetime.timedelta(microseconds=int(value) // 1000)).time()  # type: ignore[call-overload]
    if datatype == "DATE":
        return datetime.date.fromisoformat(value)  # type: ignore[arg-type]
    if datatype in ("DATE_AND_TIME", "LDT"):
        moment, ns = codec.parse_iso(value)  # type: ignore[arg-type]
        return moment + datetime.timedelta(microseconds=ns // 1000)
    return value


@pytest.mark.parametrize("leaf", [leaf for leaf in LEAVES if leaf["datatype"] != "DTL"], ids=lambda leaf: leaf["path"])
def test_s7commplus_decodes_the_same(leaf: dict) -> None:
    values = pytest.importorskip("s7commplus.values")
    typeinfo = pytest.importorskip("s7commplus.typeinfo")
    datatype = leaf["datatype"]
    name = codec.string_type(datatype)[0] if codec.string_type(datatype) else _SOFT.get(datatype, datatype)
    soft = typeinfo.Softdatatype[name]
    got = values.decode(soft, bytes.fromhex(leaf["raw_hex"]))
    want = _s7commplus_python(datatype, leaf["value"])
    if datatype == "LTIME":
        # s7commplus truncates nanoseconds towards zero via its own helper; compare whole microseconds.
        assert abs(got - want) < datetime.timedelta(microseconds=1)
    elif datatype in ("REAL",):
        assert got == struct.unpack(">f", struct.pack(">f", want))[0]
    else:
        assert got == want


@pytest.mark.parametrize(
    "leaf",
    [leaf for leaf in LEAVES if leaf["datatype"] not in ("DTL",) and not codec.string_type(leaf["datatype"])],
    ids=lambda leaf: leaf["path"],
)
def test_s7commplus_encodes_the_same(leaf: dict) -> None:
    values = pytest.importorskip("s7commplus.values")
    typeinfo = pytest.importorskip("s7commplus.typeinfo")
    datatype = leaf["datatype"]
    soft = typeinfo.Softdatatype[_SOFT.get(datatype, datatype)]
    if datatype in ("LTIME", "LTOD", "LDT"):
        pytest.skip("s7commplus takes nanoseconds as int for these; covered by decode")
    raw = values.encode(soft, _s7commplus_python(datatype, leaf["value"]))
    assert raw.hex() == leaf["raw_hex"]


@pytest.mark.parametrize(
    "leaf", [leaf for leaf in LEAVES if codec.string_type(leaf["datatype"])], ids=lambda leaf: leaf["path"]
)
def test_s7commplus_encodes_strings_the_same(leaf: dict) -> None:
    values = pytest.importorskip("s7commplus.values")
    typeinfo = pytest.importorskip("s7commplus.typeinfo")
    kind, length = codec.string_type(leaf["datatype"])  # type: ignore[misc]
    raw = values.encode(typeinfo.Softdatatype[kind], leaf["value"], string_length=length)
    assert raw.hex() == leaf["raw_hex"]


_SNAP7_GETTERS = {
    "BOOL": lambda u, b: u.get_bool(b, 0, 0),
    "BYTE": lambda u, b: u.get_byte(b, 0),
    "WORD": lambda u, b: u.get_word(b, 0),
    "DWORD": lambda u, b: u.get_dword(b, 0),
    "LWORD": lambda u, b: u.get_lword(b, 0),
    "SINT": lambda u, b: u.get_sint(b, 0),
    "INT": lambda u, b: u.get_int(b, 0),
    "DINT": lambda u, b: u.get_dint(b, 0),
    "LINT": lambda u, b: u.get_lint(b, 0),
    "USINT": lambda u, b: u.get_usint(b, 0),
    "UINT": lambda u, b: u.get_uint(b, 0),
    "UDINT": lambda u, b: u.get_udint(b, 0),
    "ULINT": lambda u, b: u.get_ulint(b, 0),
    "REAL": lambda u, b: u.get_real(b, 0),
    "LREAL": lambda u, b: u.get_lreal(b, 0),
    "CHAR": lambda u, b: u.get_char(b, 0),
    "WCHAR": lambda u, b: u.get_wchar(b, 0),
    "DATE": lambda u, b: u.get_date(b, 0).isoformat(),
}


@pytest.mark.parametrize(
    "leaf",
    [leaf for leaf in LEAVES if leaf["datatype"] in _SNAP7_GETTERS or codec.string_type(leaf["datatype"])],
    ids=lambda leaf: leaf["path"],
)
def test_snap7_util_reads_the_same(leaf: dict) -> None:
    util = pytest.importorskip("snap7.util")
    raw = bytearray.fromhex(leaf["raw_hex"])
    datatype = leaf["datatype"]
    st = codec.string_type(datatype)
    if st:
        got = util.get_string(raw, 0) if st[0] == "STRING" else util.get_wstring(raw, 0)
    else:
        got = _SNAP7_GETTERS[datatype](util, raw)
    assert codec.values_equal(datatype, got, leaf["value"]) or (
        datatype == "REAL" and got == pytest.approx(leaf["value"])
    )
