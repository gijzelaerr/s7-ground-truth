"""Non-optimized offsets: the known e2e layout and the alignment rules."""

from __future__ import annotations

import pytest

from groundtruth.blocks import BLOCKS, UDTS
from groundtruth.model import Arr, Block, Elem, Member, Struct, UdtRef, flatten

E = Elem


def _offsets(*members: Member) -> tuple[dict[str, tuple[int, int | None]], int]:
    block = Block("T", "T", members, optimized=False, number=1, source="x")
    leaves, size = flatten(block, UDTS)
    return {leaf.path[2:]: (leaf.byte_offset, leaf.bit) for leaf in leaves}, size  # type: ignore[misc]


def test_system_type_layout_matches_the_real_plc() -> None:
    # s7commplus tests/test_typeinfo.py (TestCapturedSystemTypes): the offsets browse() derived
    # for DB_SysTypes_Std on a CPU 1512SP-1 PN FW V2.9, which a raw db_read of the DB confirmed.
    known = {
        "b0": (0, 0),
        "vHwIo": (2, None),
        "c0": (4, None),
        "vUaMask": (5, None),
        "vObAny": (6, None),
        "vConnRId": (8, None),
        "c1": (12, None),
        "vEventAny": (14, None),
        "vDbAny": (18, None),
        "c2": (20, None),
        "aHwIo[0]": (22, None),
        "aHwIo[1]": (24, None),
        "aHwIo[2]": (26, None),
        "c3": (28, None),
        "aConnRId[0]": (30, None),
        "aConnRId[1]": (34, None),
        "aObAny[0]": (38, None),
        "aObAny[1]": (40, None),
        "aUaMask[0]": (42, None),
        "aUaMask[1]": (43, None),
        "aUaMask[2]": (44, None),
        "vUaLen": (46, None),
    }
    block = next(b for b in BLOCKS if b.name == "GT_SysTypes_Std")
    leaves, size = flatten(block, UDTS)
    prefix = len(block.name) + 1
    assert {leaf.path[prefix:]: (leaf.byte_offset, leaf.bit) for leaf in leaves} == known
    assert size == 50


def test_e2e_layout_matches_the_s7commplus_suite() -> None:
    # tests/real_plc/support.py in s7commplus: the only layout here measured on real PLCs.
    known = {
        "int1": 0,
        "int2": 2,
        "float1": 4,
        "float2": 8,
        "byte1": 12,
        "byte2": 13,
        "word1": 14,
        "word2": 16,
        "dword1": 18,
        "dword2": 22,
        "dint1": 26,
        "dint2": 30,
        "char1": 34,
        "char2": 35,
    }
    for name in ("Read_only", "Data_block_2"):
        block = next(b for b in BLOCKS if b.name == name)
        leaves, size = flatten(block, UDTS)
        assert size == 37
        offsets = {leaf.member: (leaf.byte_offset, leaf.bit) for leaf in leaves}
        for member, offset in known.items():
            assert offsets[member] == (offset, None)
        assert [offsets[f"bool{i}"] for i in range(8)] == [(36, i) for i in range(8)]


def test_bools_pack_and_other_types_close_the_byte() -> None:
    offsets, size = _offsets(
        *(Member(f"b{i}", E("BOOL"), False) for i in range(9)),
        Member("by", E("BYTE"), 0),
        Member("i", E("INT"), 0),
        Member("c", E("CHAR"), "a"),
        Member("last", E("BOOL"), True),
    )
    assert offsets["b7"] == (0, 7)
    assert offsets["b8"] == (1, 0)
    assert offsets["by"] == (2, None)
    assert offsets["i"] == (4, None)  # INT rounds up to an even byte
    assert offsets["c"] == (6, None)
    assert offsets["last"] == (7, 0)
    assert size == 8


def test_struct_starts_even_and_takes_even_bytes() -> None:
    offsets, size = _offsets(
        Member("c", E("CHAR"), "a"),
        Member("s", Struct((Member("x", E("BYTE")),)), {"x": 1}),
        Member("d", E("BYTE"), 0),
    )
    assert offsets["c"] == (0, None)
    assert offsets["s.x"] == (2, None)
    assert offsets["d"] == (4, None)  # the struct takes 2 bytes, not 1
    assert size == 5


def test_array_of_bool_packs_bits_and_rounds_to_even() -> None:
    offsets, size = _offsets(
        Member("a", Arr(((0, 9),), E("BOOL")), [False] * 10),
        Member("b", E("BYTE"), 0),
    )
    assert offsets["a[8]"] == (1, 0)
    assert offsets["b"] == (2, None)
    assert size == 3


def test_each_row_of_a_bool_matrix_starts_on_a_new_byte() -> None:
    # As a CPU 1512SP F-1 PN holds it: GT_Array_Std.BoolMatrix reads back as 05 02.
    offsets, size = _offsets(Member("m", Arr(((0, 1), (0, 2)), E("BOOL")), [[True, False, True], [False, True, False]]))
    assert offsets["m[0,2]"] == (0, 2)
    assert offsets["m[1,0]"] == (1, 0)
    assert offsets["m[1,2]"] == (1, 2)
    assert size == 2


def test_negative_lower_bound_and_matrix_order() -> None:
    offsets, _ = _offsets(
        Member("r", Arr(((-2, 2),), E("REAL")), None),
        Member("m", Arr(((1, 2), (1, 3)), E("DINT")), None),
    )
    assert offsets["r[-2]"] == (0, None)
    assert offsets["r[2]"] == (16, None)
    assert offsets["m[1,3]"] == (28, None)  # row-major: the last index varies fastest
    assert offsets["m[2,1]"] == (32, None)


def test_array_of_udt_elements_start_even() -> None:
    offsets, _ = _offsets(Member("p", Arr(((1, 2),), UdtRef("GT_UDT_Point")), None))
    # GT_UDT_Point: REAL, REAL, BOOL = 9 bytes, rounded to 10.
    assert offsets["p[1].Valid"] == (8, 0)
    assert offsets["p[2].X"] == (10, None)


def test_odd_sized_array_elements_are_refused() -> None:
    with pytest.raises(ValueError, match="odd-sized"):
        _offsets(Member("s", Arr(((0, 1),), E("STRING[5]")), None))


def test_udt_defaults_fill_what_the_db_leaves_out() -> None:
    block = Block("T", "T", (Member("p", UdtRef("GT_UDT_Point"), {"X": 1}),), optimized=True, number=1, source="x")
    leaves, _ = flatten(block, UDTS)
    by_path = {leaf.path: leaf for leaf in leaves}
    assert by_path["T.p.X"].start_value_from == "DB"
    assert by_path["T.p.Y"].start_value_from == "UDT default"
    assert by_path["T.p.Y"].value == 2.5
    assert by_path["T.p.X"].byte_offset is None  # optimized: no offsets


def test_unknown_struct_member_is_an_error() -> None:
    with pytest.raises(ValueError, match="no members"):
        _offsets(Member("s", Struct((Member("x", E("BYTE")),)), {"y": 1}))


def test_out_of_range_value_is_an_error() -> None:
    with pytest.raises(ValueError):
        _offsets(Member("i", E("INT"), 40000))


def _variant_offsets(name: str) -> tuple[dict[str, tuple[int, int | None]], int]:
    from groundtruth.generate import _all_blocks

    block = next(block for block, _requires, _header in _all_blocks() if block.name == name)
    leaves, size = flatten(block, UDTS)
    return {leaf.path[len(name) + 1 :]: (leaf.byte_offset, leaf.bit) for leaf in leaves}, size  # type: ignore[misc]


def test_s7_1200_v40_scratch_closes_the_gap_of_the_wstring() -> None:
    # GT_Scratch_Std without WLabel (WSTRING[10]): Duration moves up to where WLabel was.
    offsets, size = _variant_offsets("GT_Scratch_V40_Std")
    assert offsets == {
        "Flag0": (0, 0),
        "Flag1": (0, 1),
        "Counter": (2, None),
        "Total": (4, None),
        "Ratio": (8, None),
        "Precise": (12, None),
        "Letter": (20, None),
        "Label": (22, None),  # STRING[20]: 22 bytes
        "Duration": (44, None),
        "AlarmTrigger": (48, 0),
        "AlarmValue": (50, None),
    }
    assert size == 54


def test_s7_1500_v18_systypes_close_the_gaps_of_the_opc_ua_types() -> None:
    # GT_SysTypes_Std without vUaMask (byte 5), aUaMask and vUaLen (bytes 42-49): vObAny stays at 6
    # (WORD alignment), and the block ends after aObAny.
    offsets, size = _variant_offsets("GT_SysTypes_V18_Std")
    assert offsets == {
        "b0": (0, 0),
        "vHwIo": (2, None),
        "c0": (4, None),
        "vObAny": (6, None),
        "vConnRId": (8, None),
        "c1": (12, None),
        "vEventAny": (14, None),
        "vDbAny": (18, None),
        "c2": (20, None),
        "aHwIo[0]": (22, None),
        "aHwIo[1]": (24, None),
        "aHwIo[2]": (26, None),
        "c3": (28, None),
        "aConnRId[0]": (30, None),
        "aConnRId[1]": (34, None),
        "aObAny[0]": (38, None),
        "aObAny[1]": (40, None),
    }
    assert size == 42


def test_s7_300_scratch_has_neither_lreal_nor_wstring() -> None:
    offsets, size = _variant_offsets("GT_Scratch_300_Std")
    assert offsets == {
        "Flag0": (0, 0),
        "Flag1": (0, 1),
        "Counter": (2, None),
        "Total": (4, None),
        "Ratio": (8, None),
        "Letter": (12, None),
        "Label": (14, None),
        "Duration": (36, None),
        "AlarmTrigger": (40, 0),
        "AlarmValue": (42, None),
    }
    assert size == 46


def test_s7_300_e2e_db_keeps_the_known_layout() -> None:
    variant, size = _variant_offsets("Read_only_300")
    original = {leaf.path[len("Read_only.") :]: (leaf.byte_offset, leaf.bit) for leaf in flatten(BLOCKS[0], UDTS)[0]}
    assert variant == original
    assert size == 37
