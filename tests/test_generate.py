"""The generated sources and expected_values.json: up to date, consistent and well-formed."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from groundtruth import generate, model
from groundtruth.model import literal

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted(path for path in (ROOT / "sources").rglob("*") if path.is_file())


def test_committed_outputs_are_up_to_date() -> None:
    texts, expected = generate.build("en-US")
    assert generate.check_outputs(ROOT, texts, expected) == [], "run: uv run python -m groundtruth.generate"


def test_schema_accepts_expected_values() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((ROOT / "expected_values.schema.json").read_text(encoding="utf-8"))
    data = json.loads((ROOT / "expected_values.json").read_text(encoding="utf-8"))
    jsonschema.validate(data, schema)


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT / "sources").as_posix())
def test_sources_are_ascii_except_the_unicode_db(path: Path) -> None:
    data = path.read_bytes()
    if path.name in generate.BOM_SOURCES:
        assert data.startswith(b"\xef\xbb\xbf")
        data.decode("utf-8")
    else:
        data.decode("ascii")
    assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT / "sources").as_posix())
def test_every_declaration_has_its_own_comment(path: Path) -> None:
    text = path.read_text(encoding="utf-8-sig")
    declarations = [line for line in text.splitlines() if re.match(r"^\s+\w+(\s*\{.*\})?\s*:\s*(?!=)", line)]
    assert declarations or "51_udt_db" in path.name  # DBs of a UDT declare nothing themselves
    for line in declarations:
        name = line.split()[0].split("{")[0]
        assert line.rstrip().endswith(f"// {name} [en-US]"), line


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.relative_to(ROOT / "sources").as_posix())
def test_blocks_are_balanced(path: Path) -> None:
    text = path.read_text(encoding="utf-8-sig")
    for opening, closing in (
        ("DATA_BLOCK", "END_DATA_BLOCK"),
        ("TYPE", "END_TYPE"),
        ("FUNCTION_BLOCK", "END_FUNCTION_BLOCK"),
        ("FUNCTION", "END_FUNCTION"),
    ):
        opens = len(re.findall(rf"^{opening} ", text, re.M))
        assert opens == len(re.findall(rf"^{closing}$", text, re.M)), opening
    structs = text.count(": Struct") + text.count("of Struct") + len(re.findall(r"^\s+STRUCT$", text, re.M))
    assert structs == text.count("END_STRUCT;")


def test_second_language_build_differs_only_in_comments() -> None:
    en, _ = generate.build("en-US")
    de, _ = generate.build("de-DE")
    for name in en:
        # The alarm source quotes both alarm texts in its header; leave that line out.
        en_lines = [line for line in en[name].splitlines() if "@1%d@" not in line]
        de_lines = [line for line in de[name].splitlines() if "@1%d@" not in line]
        assert [line.replace("[en-US]", "[de-DE]") for line in en_lines] == de_lines


def test_expected_values_cover_every_start_value_assignment() -> None:
    texts, expected = generate.build("en-US")
    # ^DATA_BLOCK, not DATA_BLOCK: the latter also matches inside END_DATA_BLOCK
    bodies = [b for t in texts.values() for b in re.findall(r"^DATA_BLOCK .*?^END_DATA_BLOCK", t, re.M | re.S)]
    assigned = sum(len(re.findall(r"^   \S.* := .*;$", b, re.M)) for b in bodies)
    leaves = [leaf for block in expected["blocks"] for leaf in block["leaves"] if leaf["start_value_from"] == "DB"]
    assert assigned == len(leaves)


def test_dtl_start_values_are_one_literal() -> None:
    """TIA drops a DTL start value that is set member by member."""
    texts, _ = generate.build("en-US")
    assert "   DtlMax := DTL#2262-04-11-23:47:16.854775807;" in texts["30_time.db"]
    assert "   Stamp := DTL#2026-11-30-12:34:56.123456789;" in texts["51_udt_db.db"]
    assert not any(re.search(r"\.(YEAR|NANOSECOND) :=", text) for text in texts.values())


def test_requirements_follow_the_types() -> None:
    _, expected = generate.build("en-US")
    by_family = {block["name"]: block["requires"] for block in expected["blocks"]}
    assert by_family["GT_Elementary_Std"] == ["S7-1200 V4.0", "S7-1200", "S7-1500 V1.8", "S7-1500"]
    assert by_family["GT_String_Std"] == ["S7-1200", "S7-1500 V1.8", "S7-1500"]
    assert by_family["GT_Elementary1500_Std"] == ["S7-1500 V1.8", "S7-1500"]
    assert by_family["GT_Time1500_Opt"] == ["S7-1500 V1.8", "S7-1500"]
    assert by_family["GT_FB_Alarm_DB"] == ["S7-1500 V1.8", "S7-1500"]
    assert by_family["GT_SysTypes_Std"] == ["S7-1500"]
    assert by_family["GT_SysTypes_V18_Std"] == ["S7-1500 V1.8"]
    assert by_family["GT_SysTypeArrays_V18_Opt"] == ["S7-1500 V1.8"]
    assert by_family["GT_String_V40_Opt"] == ["S7-1200 V4.0"]
    assert by_family["GT_Time1500_300_Std"] == ["S7-300"]
    assert by_family["Read_only_300"] == ["S7-300"]


@pytest.mark.parametrize("target", model.TARGETS)
def test_every_target_has_one_block_per_number(target: str) -> None:
    _, expected = generate.build("en-US")
    numbers = [b["recommended_number"] for b in expected["blocks"] if target in b["requires"]]
    assert len(numbers) == len(set(numbers))


def test_s7_300_takes_the_first_number_of_each_pair() -> None:
    """The S7-300 holds only _Std blocks; the first S7-300 import numbered them 10, 20, ..., not 11, 21, ..."""
    _, expected = generate.build("en-US")
    numbers = {b["name"]: b["recommended_number"] for b in expected["blocks"] if b["requires"] == ["S7-300"]}
    assert numbers == {
        "Read_only_300": 1,
        "Data_block_2_300": 2,
        "GT_Elementary_300_Std": 10,
        "GT_String_300_Std": 20,
        "GT_Char_300_Std": 22,
        "GT_Unicode_300_Std": 24,
        "GT_Time_300_Std": 30,
        "GT_Time1500_300_Std": 32,
        "GT_Array_300_Std": 40,
        "GT_Struct_300_Std": 50,
        "GT_Scratch_300_Std": 90,
    }


def test_other_variants_keep_their_blocks_number() -> None:
    _, expected = generate.build("en-US")
    by_name = {b["name"]: b["recommended_number"] for b in expected["blocks"]}
    for variant, original in [
        ("GT_String_V40_Std", "GT_String_Std"),
        ("GT_Scratch_V40_Opt", "GT_Scratch_Opt"),
        ("GT_SysTypes_V18_Std", "GT_SysTypes_Std"),
        ("GT_SysTypeArrays_V18_Opt", "GT_SysTypeArrays_Opt"),
    ]:
        assert by_name[variant] == by_name[original], variant


def test_variants_hold_only_the_types_of_their_cpu() -> None:
    _, expected = generate.build("en-US")
    for block in expected["blocks"]:
        datatypes = {leaf["datatype"].split("[")[0] for leaf in block["leaves"]}
        if block["requires"] == ["S7-300"]:
            assert not block["optimized"]
            assert datatypes <= model.CLASSIC_TYPES, block["name"]
        if "S7-1200 V4.0" in block["requires"]:
            assert not datatypes & {"WCHAR", "WSTRING"}, block["name"]
        if "S7-1500 V1.8" in block["requires"]:
            assert not datatypes & model.UNSUPPORTED["S7-1500 V1.8"], block["name"]


def test_variants_keep_their_start_values() -> None:
    _, expected = generate.build("en-US")
    by_name = {block["name"]: block for block in expected["blocks"]}
    for variant, original in [
        ("GT_Array_V40_Std", "GT_Array_Std"),
        ("GT_Struct_300_Std", "GT_Struct_Std"),
        ("GT_Time1500_300_Std", "GT_Time1500_Std"),
        ("GT_SysTypes_V18_Std", "GT_SysTypes_Std"),
        ("GT_SysTypeArrays_V18_Opt", "GT_SysTypeArrays_Opt"),
    ]:
        values = {leaf["path"].split(".", 1)[1]: leaf["value"] for leaf in by_name[original]["leaves"]}
        for leaf in by_name[variant]["leaves"]:
            assert leaf["value"] == values[leaf["path"].split(".", 1)[1]], leaf["path"]


@pytest.mark.parametrize(
    ("datatype", "value", "text"),
    [
        ("TIME", -(2**31), "T#-24D_20H_31M_23S_648MS"),
        ("TIME", 0, "T#0MS"),
        ("LTIME", 2**63 - 1, "LT#106751D_23H_47M_16S_854MS_775US_807NS"),
        ("S5TIME", 9_990_000, "S5T#2H_46M_30S"),
        ("TIME_OF_DAY", 45_296_789, "TOD#12:34:56.789"),
        ("LTOD", 45_296_123_456_789, "LTOD#12:34:56.123456789"),
        ("DATE_AND_TIME", "2026-11-30T12:34:56.789", "DT#2026-11-30-12:34:56.789"),
        ("STRING[20]", "It's $5, A\tB", "'It$'s $$5, A$TB'"),
        ("WCHAR", "'", "WCHAR#'$''"),
        ("DINT", -(2**31), "DINT#-2147483648"),
        ("INT", -1234, "-1234"),
        ("LWORD", 0x0123456789ABCDEF, "LWORD#16#0123456789ABCDEF"),
    ],
)
def test_literals(datatype: str, value: object, text: str) -> None:
    assert literal(datatype, value) == text


def test_names_that_tia_takes_for_keywords_are_quoted() -> None:
    assert generate.scl_name("Counter") == '"Counter"'
    assert generate.scl_name("Outer.Name") == 'Outer."Name"'
    assert generate.scl_name("Limits[0]") == '"Limits"[0]'
    assert generate.scl_name("Count") == "Count"
    unquoted = re.compile(r"^[ .A-Za-z0-9_]*(?<![A-Za-z0-9_])(Counter|Limits|Name)(\[[0-9]+])? *:", re.MULTILINE)
    for path in SOURCES:
        assert not unquoted.search(path.read_text(encoding="utf-8-sig")), path.name
