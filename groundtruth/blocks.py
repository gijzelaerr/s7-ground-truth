"""Every block of the ground-truth project, with its start values.

This is the single source of truth: ``generate.py`` writes the TIA sources and
``expected_values.json`` from it. Change values here, then regenerate.
"""

from __future__ import annotations

from .model import Arr, Block, Elem, F, Member, Struct, Udt, UdtRef

E = Elem


def _seq(*members: Member) -> tuple[Member, ...]:
    return members


# --------------------------------------------------------------------------- UDTs

UDTS: dict[str, Udt] = {
    udt.name: udt
    for udt in (
        Udt(
            "GT_UDT_Point",
            _seq(
                Member("X", E("REAL"), F("0.0")),
                Member("Y", E("REAL"), F("2.5")),
                Member("Valid", E("BOOL"), True),
            ),
            title="A point; its defaults are start values wherever a DB leaves them alone.",
        ),
        Udt(
            "GT_UDT_Sample",
            _seq(
                Member("Enabled", E("BOOL"), True),
                Member("Count", E("INT"), 5),
                Member("Factor", E("REAL"), F("1.5")),
                Member("Label", E("STRING[10]"), "udt"),
                Member("Origin", UdtRef("GT_UDT_Point")),
                Member("History", Arr(((0, 2),), E("INT"))),
                Member("Stamp", E("DTL")),
            ),
            title="A UDT with a nested UDT, an array and a DTL.",
        ),
    )
}

# --------------------------------------------------------------------------- e2e DBs (s7commplus)

_E2E = _seq(
    Member("int1", E("INT"), 10),
    Member("int2", E("INT"), 255),
    Member("float1", E("REAL"), F("123.45")),
    Member("float2", E("REAL"), F("543.21")),
    Member("byte1", E("BYTE"), 0x0F),
    Member("byte2", E("BYTE"), 0xF0),
    Member("word1", E("WORD"), 0xABCD),
    Member("word2", E("WORD"), 0x1234),
    Member("dword1", E("DWORD"), 0x12345678),
    Member("dword2", E("DWORD"), 0x89ABCDEF),
    Member("dint1", E("DINT"), 2147483647),
    Member("dint2", E("DINT"), 42),
    Member("char1", E("CHAR"), "F"),
    Member("char2", E("CHAR"), "-"),
    *(Member(f"bool{i}", E("BOOL"), i == 0) for i in range(8)),
)

# --------------------------------------------------------------------------- categories

_ELEMENTARY = _seq(
    *(
        Member(f"Bool{i}", E("BOOL"), v)
        for i, v in enumerate([True, False, True, True, False, False, False, True, True, False])
    ),
    Member("ByteA5", E("BYTE"), 0xA5),
    Member("SIntMin", E("SINT"), -128),
    Member("IntMin", E("INT"), -32768),
    Member("SIntMax", E("SINT"), 127),
    Member("USIntMax", E("USINT"), 255),
    Member("IntMax", E("INT"), 32767),
    Member("IntNeg", E("INT"), -1234),
    Member("WordBeef", E("WORD"), 0xBEEF),
    Member("UIntMax", E("UINT"), 65535),
    Member("DWordDeadBeef", E("DWORD"), 0xDEADBEEF),
    Member("DIntMin", E("DINT"), -2147483648),
    Member("DIntMax", E("DINT"), 2147483647),
    Member("DIntNeg", E("DINT"), -123456789),
    Member("UDIntMax", E("UDINT"), 4294967295),
    Member("RealFrac", E("REAL"), F("123.45")),
    Member("RealNeg", E("REAL"), F("-273.15")),
    Member("RealMax", E("REAL"), F("3.402823e+38")),
    Member("RealMinNormal", E("REAL"), F("1.175495e-38")),
    Member("LRealFrac", E("LREAL"), F("123.456789012345")),
    Member("LRealNeg", E("LREAL"), F("-2.71828182845905")),
    Member("LRealMax", E("LREAL"), F("1.7976931348623157e+308")),
    Member("LRealMinNormal", E("LREAL"), F("2.2250738585072014e-308")),
    Member("ByteZero", E("BYTE"), 0x00),
    Member("ByteFF", E("BYTE"), 0xFF),
    Member("BoolLast", E("BOOL"), True),
)

_ELEMENTARY_1500 = _seq(
    Member("Flag", E("BOOL"), True),
    Member("LWordPattern", E("LWORD"), 0x0123456789ABCDEF),
    Member("LIntMin", E("LINT"), -(2**63)),
    Member("LIntMax", E("LINT"), 2**63 - 1),
    Member("LIntNeg", E("LINT"), -1234567890123),
    Member("ULIntMax", E("ULINT"), 2**64 - 1),
    Member("ULIntBig", E("ULINT"), 12345678901234567890),
    Member("LIntArr", Arr(((0, 1),), E("LINT")), [-1, 1]),
)

_FULL_254 = ("0123456789" * 26)[:254]

_STRINGS = _seq(
    Member("StrDefaultLen", E("STRING[254]"), "Hello, S7"),
    Member("StrFull254", E("STRING[254]"), _FULL_254),
    Member("StrEmpty", E("STRING[10]"), ""),
    Member("StrOneEmpty", E("STRING[1]"), ""),
    Member("StrOneFull", E("STRING[1]"), "X"),
    Member("StrPartial", E("STRING[10]"), "abc"),
    Member("StrFull", E("STRING[10]"), "0123456789"),
    Member("StrEscapes", E("STRING[20]"), "It's $5, A\tB"),
    Member("WStrEmpty", E("WSTRING[10]"), ""),
    Member("WStrOneFull", E("WSTRING[1]"), "W"),
    Member("WStrPartial", E("WSTRING[10]"), "abc"),
    Member("WStrFull", E("WSTRING[10]"), "ABCDEFGHIJ"),
    Member("WStrDefaultLen", E("WSTRING[254]"), "Hello, wide S7"),
)

_CHARS = _seq(
    Member("CharA", E("CHAR"), "A"),
    Member("CharSpace", E("CHAR"), " "),
    Member("CharQuote", E("CHAR"), "'"),
    Member("CharDollar", E("CHAR"), "$"),
    Member("CharTilde", E("CHAR"), "~"),
    Member("WCharW", E("WCHAR"), "W"),
    Member("WCharQuote", E("WCHAR"), "'"),
    Member("CharLast", E("CHAR"), "z"),
)

_UNICODE = _seq(
    Member("CharLatin1", E("CHAR"), "ä"),  # a-umlaut, 0xE4 in Latin-1 and Windows-1252
    Member("WCharEuro", E("WCHAR"), "€"),
    Member("WCharOmega", E("WCHAR"), "Ω"),
    Member("StrLatin1", E("STRING[16]"), "Grüße ÄÖÜ"),
    Member("WStrMixed", E("WSTRING[16]"), "Grüße € 5"),
    Member("WStrGreek", E("WSTRING[8]"), "Ωμέγα"),
    Member("WStrCjk", E("WSTRING[8]"), "日本語"),
)

_TIME = _seq(
    Member("TimeMin", E("TIME"), -(2**31)),
    Member("TimeMax", E("TIME"), 2**31 - 1),
    Member("TimeNeg", E("TIME"), -1500),
    Member("TimeMixed", E("TIME"), 93_784_005),  # 1d 2h 3m 4s 5ms
    Member("DateMin", E("DATE"), "1990-01-01"),
    Member("DateMax", E("DATE"), "2168-12-31"),
    Member("DateDay", E("DATE"), "2026-11-30"),
    Member("TodMin", E("TIME_OF_DAY"), 0),
    Member("TodMax", E("TIME_OF_DAY"), 86_399_999),
    Member("TodNoon", E("TIME_OF_DAY"), 45_296_789),  # 12:34:56.789
    Member("DtlMin", E("DTL"), "1970-01-01T00:00:00.000000000"),
    Member("DtlMax", E("DTL"), "2262-04-11T23:47:16.854775807"),
    Member("DtlDay", E("DTL"), "2026-11-30T12:34:56.123456789"),
)

_TIME_1500 = _seq(
    Member("S5TimeZero", E("S5TIME"), 0),
    Member("S5TimeSmall", E("S5TIME"), 1230),  # base 10 ms
    Member("S5TimeMid", E("S5TIME"), 45_000),  # base 100 ms
    Member("S5TimeMax", E("S5TIME"), 9_990_000),  # base 10 s
    Member("LTimeMin", E("LTIME"), -(2**63)),
    Member("LTimeMax", E("LTIME"), 2**63 - 1),
    Member("LTimeMixed", E("LTIME"), 93_784_005_006_007),  # 1d 2h 3m 4s 5ms 6us 7ns
    Member("LTodMax", E("LTOD"), 86_399_999_999_999),
    Member("LTodNoon", E("LTOD"), 45_296_123_456_789),  # 12:34:56.123456789
    Member("DtMin", E("DATE_AND_TIME"), "1990-01-01T00:00:00.000"),
    Member("DtMax", E("DATE_AND_TIME"), "2089-12-31T23:59:59.999"),
    Member("DtDay", E("DATE_AND_TIME"), "2026-11-30T12:34:56.789"),
    Member("LdtMin", E("LDT"), "1970-01-01T00:00:00.000000000"),
    Member("LdtMax", E("LDT"), "2262-04-11T23:47:16.854775807"),
    Member("LdtDay", E("LDT"), "2026-11-30T12:34:56.123456789"),
)

_ARRAY_STRUCT = Struct(
    _seq(
        Member("Id", E("INT")),
        Member("Flag", E("BOOL")),
        Member("Value", E("REAL")),
    )
)

_ARRAYS = _seq(
    Member("IntArr", Arr(((0, 4),), E("INT")), [100, -200, 300, -400, 500]),
    Member("WordArr", Arr(((5, 7),), E("WORD")), [0x1111, 0x2222, 0x3333]),
    Member("RealArr", Arr(((-2, 2),), E("REAL")), [F("-2.5"), F("-1.25"), F("0.0"), F("1.25"), F("2.5")]),
    Member("DIntMatrix", Arr(((1, 2), (1, 3)), E("DINT")), [[11, 12, 13], [21, 22, 23]]),
    Member("USInt3D", Arr(((0, 1), (0, 1), (0, 1)), E("USINT")), [[[1, 2], [3, 4]], [[5, 6], [7, 8]]]),
    Member("ByteArr", Arr(((0, 3),), E("BYTE")), [0x01, 0x23, 0x45, 0x67]),
    Member("CharArr", Arr(((0, 3),), E("CHAR")), list("S7GT")),
    Member("StrArr", Arr(((1, 3),), E("STRING[8]")), ["one", "two", "three"]),
    Member("WStrArr", Arr(((0, 1),), E("WSTRING[4]")), ["ab", "wxyz"]),
    Member("TimeArr", Arr(((0, 1),), E("TIME")), [1000, -1000]),
    Member(
        "StructArr",
        Arr(((0, 1),), _ARRAY_STRUCT),
        [{"Id": 1, "Flag": True, "Value": F("0.5")}, {"Id": 2, "Flag": False, "Value": F("-0.5")}],
    ),
    Member("UdtArr", Arr(((1, 2),), UdtRef("GT_UDT_Point")), [{"X": F("1.0"), "Y": F("-2.0")}, {}]),
    Member("BoolArr", Arr(((0, 9),), E("BOOL")), [True, False, False, True, True, False, True, False, False, True]),
    Member("BoolMatrix", Arr(((0, 1), (0, 2)), E("BOOL")), [[True, False, True], [False, True, False]]),
    Member(
        "UdtMatrix",
        Arr(((0, 1), (0, 2)), UdtRef("GT_UDT_Point")),
        [
            [{"X": F("11.0")}, {"X": F("12.0")}, {"X": F("13.0")}],
            [{"X": F("21.0")}, {"X": F("22.0")}, {"X": F("23.0")}],
        ],
    ),
)

_STRUCTS = _seq(
    Member(
        "Outer",
        Struct(
            _seq(
                Member("A", E("INT")),
                Member("B", E("BOOL")),
                Member(
                    "Inner",
                    Struct(
                        _seq(
                            Member("X", E("REAL")),
                            Member("Deep", Struct(_seq(Member("Flag", E("BOOL")), Member("Code", E("WORD"))))),
                        )
                    ),
                ),
                Member("Name", E("STRING[8]")),
            )
        ),
        {"A": 1, "B": True, "Inner": {"X": F("3.25"), "Deep": {"Flag": True, "Code": 0xC0DE}}, "Name": "outer"},
    ),
    Member("Point", UdtRef("GT_UDT_Point"), {"X": F("10.5")}),
    Member(
        "Sample",
        UdtRef("GT_UDT_Sample"),
        {"Count": 42, "Label": "sample", "Origin": {"X": F("-1.0")}, "History": [7, 8, 9]},
    ),
    Member(
        "Mixed",
        Struct(
            _seq(
                Member("Tag", E("CHAR")),
                Member("P", UdtRef("GT_UDT_Point")),
                Member("Values", Arr(((0, 2),), E("INT"))),
            )
        ),
        {"Tag": "M", "P": {"Valid": False}, "Values": [-1, 0, 1]},
    ),
    Member("LastFlag", E("BOOL"), True),
    # Ten BOOLs in a struct, so in the standard DBs struct members span bits 0..7 and a second byte.
    Member(
        "Flags",
        Struct(_seq(*(Member(f"F{i}", E("BOOL")) for i in range(10)))),
        {f"F{i}": v for i, v in enumerate([True, False, False, True, True, True, False, True, False, True])},
    ),
)

_UDT_DB = _seq(
    Member("Enabled", E("BOOL"), False),
    Member("Count", E("INT"), 77),
    Member("Label", E("STRING[10]"), "typed DB"),
    Member("Stamp", E("DTL"), "2026-11-30T12:34:56.123456789"),
)

# The FB interface; start values are the FB defaults, the instance DB overrides some.
FB_COUNTER = _seq(
    Member("Enable", E("BOOL"), False, section="Input"),
    Member("Step", E("INT"), 1, section="Input"),
    Member("Count", E("DINT"), 1000, section="Output"),
    Member("Busy", E("BOOL"), False, section="Output"),
    Member("Total", E("DINT"), 1000, section="Static"),
    Member("Name", E("STRING[16]"), "counter", section="Static"),
    Member("Limits", Arr(((0, 2),), E("INT")), section="Static"),
)

_FB_COUNTER_DB = _seq(
    Member("Step", E("INT"), 7),
    Member("Name", E("STRING[16]"), "instance"),
    Member("Limits", Arr(((0, 2),), E("INT")), [-10, 0, 10]),
)

_SCRATCH = _seq(
    Member("Flag0", E("BOOL"), False, write=True),
    Member("Flag1", E("BOOL"), True, write=False),
    Member("Counter", E("INT"), 0, write=12345),
    Member("Total", E("DINT"), -1, write=987654321),
    Member("Ratio", E("REAL"), F("0.5"), write=-2.25),
    Member("Precise", E("LREAL"), F("1.0"), write=-1.0e10),
    Member("Letter", E("CHAR"), "a", write="b"),
    Member("Label", E("STRING[20]"), "scratch", write="written by check.py"),
    Member("WLabel", E("WSTRING[10]"), "scratch", write="w-test"),
    Member("Duration", E("TIME"), 0, write=1234),
    Member("AlarmTrigger", E("BOOL"), False),
    Member("AlarmValue", E("DINT"), 0, write=424242),
)


# S7-1500 system types. Members, types and start values are those of the two test DBs in
# s7commplus #192 (DB_SysTypeArrays and DB_SysTypes_Std), which TIA compiled and a CPU 1512SP-1 PN
# FW V2.9 browsed; only the DB names differ.
_SYSTYPE_ARRAYS = _seq(
    Member("aHwIo", Arr(((0, 2),), E("HW_IO")), [201, 202, 203]),
    Member("aDbAny", Arr(((0, 1),), E("DB_ANY")), [211, 212]),
    Member("aObAny", Arr(((0, 1),), E("OB_ANY")), [-221, 222]),
    Member("aConnRId", Arr(((0, 1),), E("CONN_R_ID")), [231, 232]),
    Member("aEventAny", Arr(((1, 2),), E("EVENT_ANY")), [241, 242]),
    Member("aUaMask", Arr(((0, 2),), E("OPC_UA_LOCALIZEDTEXTENCODINGMASK")), [0x05, 0x06, 0x07]),
    Member("aUaLen", Arr(((0, 1),), E("OPC_UA_BYTESTRINGACTUALLENGTH")), [3000000251, 3000000252]),
)

# A BOOL or BYTE between members, so the padding before the 2- and 4-byte types shows.
_SYSTYPES_STD = _seq(
    Member("b0", E("BOOL"), True),
    Member("vHwIo", E("HW_IO"), 301),
    Member("c0", E("BYTE"), 0xC0),
    Member("vUaMask", E("OPC_UA_LOCALIZEDTEXTENCODINGMASK"), 0x05),
    Member("vObAny", E("OB_ANY"), -302),
    Member("vConnRId", E("CONN_R_ID"), 303),
    Member("c1", E("BYTE"), 0xC1),
    Member("vEventAny", E("EVENT_ANY"), 304),
    Member("vDbAny", E("DB_ANY"), 305),
    Member("c2", E("BYTE"), 0xC2),
    Member("aHwIo", Arr(((0, 2),), E("HW_IO")), [311, 312, 313]),
    Member("c3", E("BYTE"), 0xC3),
    Member("aConnRId", Arr(((0, 1),), E("CONN_R_ID")), [321, 322]),
    Member("aObAny", Arr(((0, 1),), E("OB_ANY")), [-331, 332]),
    Member("aUaMask", Arr(((0, 2),), E("OPC_UA_LOCALIZEDTEXTENCODINGMASK")), [0x06, 0x07, 0x08]),
    Member("vUaLen", E("OPC_UA_BYTESTRINGACTUALLENGTH"), 3000000341),
)


# The members of IEC_TIMER that TIA shows in a DB of that type. The PLC also has ST (TIME) and RU (BOOL),
# which TIA hides; they are left out.
_IEC_TIMER = _seq(
    Member("PT", E("TIME"), 3250),
    Member("ET", E("TIME")),
    Member("IN", E("BOOL")),
    Member("Q", E("BOOL")),
)


def _pair(
    family: str,
    members: tuple[Member, ...],
    numbers: tuple[int, int],
    source: str,
    title: str,
    role: str = "read-only",
    kind: str = "global DB",
    type_name: str | None = None,
    version: str = "0.1",
) -> list[Block]:
    return [
        Block(
            f"{family}_Opt", family, members, True, numbers[0], source, role, kind, type_name, title, version=version
        ),
        Block(
            f"{family}_Std", family, members, False, numbers[1], source, role, kind, type_name, title, version=version
        ),
    ]


BLOCKS: list[Block] = [
    Block(
        "Read_only",
        "e2e",
        _E2E,
        False,
        1,
        "01_e2e_dbs.db",
        title="s7commplus e2e read DB (DB1); its 37-byte layout is fixed by the s7commplus acceptance suite.",
    ),
    Block(
        "Data_block_2",
        "e2e",
        _E2E,
        False,
        2,
        "01_e2e_dbs.db",
        role="scratch",
        title="s7commplus e2e scratch DB (DB2); same layout as Read_only. The acceptance suite writes it.",
    ),
    *_pair(
        "GT_Elementary",
        _ELEMENTARY,
        (10, 11),
        "10_elementary.db",
        "Every elementary type the S7-1200 and S7-1500 share: min, max, negative and fractional values.",
    ),
    *_pair(
        "GT_Elementary1500",
        _ELEMENTARY_1500,
        (12, 13),
        "11_elementary_s7-1500.db",
        "The 64-bit integer and bit-string types (S7-1500 only).",
    ),
    Block(
        "GT_SysTypeArrays_Opt",
        "GT_SysTypeArrays",
        _SYSTYPE_ARRAYS,
        True,
        14,
        "12_system_types_s7-1500.db",
        title="Arrays of S7-1500 system types, one per wire type (1, 2 and 4 bytes, and the signed OB_ANY). "
        "DB_SysTypeArrays of s7commplus #192.",
    ),
    Block(
        "GT_SysTypes_Std",
        "GT_SysTypes",
        _SYSTYPES_STD,
        False,
        15,
        "12_system_types_s7-1500.db",
        title="S7-1500 system types with standard access, BOOL and BYTE members between them. "
        "DB_SysTypes_Std of s7commplus #192; its offsets were checked on a real PLC.",
    ),
    *_pair(
        "GT_String",
        _STRINGS,
        (20, 21),
        "20_strings.db",
        "STRING and WSTRING of several declared lengths: empty, partial and full.",
    ),
    *_pair("GT_Char", _CHARS, (22, 23), "21_chars.db", "CHAR and WCHAR, ASCII only."),
    *_pair(
        "GT_Unicode",
        _UNICODE,
        (24, 25),
        "22_unicode.db",
        "Non-ASCII CHAR, WCHAR, STRING and WSTRING. The source is UTF-8 with a byte-order mark.",
    ),
    *_pair("GT_Time", _TIME, (30, 31), "30_time.db", "TIME, DATE, TIME_OF_DAY and DTL."),
    *_pair(
        "GT_Time1500",
        _TIME_1500,
        (32, 33),
        "31_time_s7-1500.db",
        "S5TIME, DATE_AND_TIME, LTIME, LTOD and LDT (S7-1500 only).",
    ),
    Block(
        "GT_Timer_Ctrl",
        "GT_Timer",
        _seq(
            Member("Start", E("BOOL"), False, write=True),
            Member("Done", E("BOOL"), False),
            Member("Elapsed", E("TIME"), 0),
        ),
        True,
        35,
        "32_iec_timer.scl",
        role="scratch",
        title="Start starts GT_Timer_Opt: IN while it times, Q after PT. Done and Elapsed get its Q and ET.",
    ),
    Block(
        "GT_Timer_Opt",
        "GT_Timer",
        _IEC_TIMER,
        True,
        34,
        "32_iec_timer.scl",
        kind="system type DB",
        type_name="IEC_TIMER",
        title="A DB of the system type IEC_TIMER. GT_Timer_Cycle runs it as a TON with IN := GT_Timer_Ctrl.Start "
        "and its own PT.",
    ),
    *_pair(
        "GT_Array",
        _ARRAYS,
        (40, 41),
        "40_arrays.db",
        "1-D, 2-D and 3-D arrays, non-zero and negative lower bounds, arrays of BOOL, STRING, structs and UDTs.",
        version="0.2",
    ),
    *_pair(
        "GT_Struct",
        _STRUCTS,
        (50, 51),
        "50_structs.db",
        "Nested structs and UDTs; UDT defaults as start values.",
        version="0.2",
    ),
    *_pair(
        "GT_UdtDb",
        _UDT_DB,
        (52, 53),
        "51_udt_db.db",
        "A DB declared of the UDT GT_UDT_Sample.",
        kind="UDT DB",
        type_name="GT_UDT_Sample",
    ),
    Block(
        "GT_FB_Counter_DB",
        "GT_FB_Counter",
        _FB_COUNTER_DB,
        True,
        60,
        "60_fb_counter.scl",
        kind="instance DB",
        type_name="GT_FB_Counter",
        title="Instance DB of GT_FB_Counter. The FB changes nothing while Enable is FALSE.",
    ),
    *_pair(
        "GT_Scratch",
        _SCRATCH,
        (90, 91),
        "90_scratch.db",
        "Scratch DB: tests may write it; check.py --write restores what it wrote. AlarmTrigger raises the "
        "Program_Alarm.",
        role="scratch",
    ),
]

# Blocks without checkable leaves, listed in expected_values.json for completeness.
OTHER_BLOCKS = [
    {
        "name": "GT_FB_Alarm_DB",
        "kind": "instance DB",
        "type_name": "GT_FB_Alarm",
        "optimized": True,
        "recommended_number": 61,
        "source": "70_program_alarm_s7-1500.scl",
        "requires": ["S7-1500 V1.8", "S7-1500"],
        "role": "alarm",
        "title": "Instance DB of GT_FB_Alarm, which holds the Program_Alarm multi-instance. Nothing to compare.",
    },
]

ALARM = {
    "block": "GT_FB_Alarm",
    "instance": "TestAlarm",
    "signal": "GT_Scratch_Std.AlarmTrigger",
    "associated_value_1": "GT_Scratch_Std.AlarmValue",
    "texts": {
        "en-US": "GT test alarm, value @1%d@ [en-US]",
        "de-DE": "GT Testalarm, Wert @1%d@ [de-DE]",
    },
    "requires": ["S7-1500 V1.8", "S7-1500"],
}

# Variants for CPUs that lack types these blocks use. generate.py derives each one from a block above by
# dropping the members the CPU lacks, so every start value stays defined once. A variant keeps its block's
# recommended number (a PLC holds one of the two) unless first_of_pair says otherwise, and goes in a folder of
# its own under sources/.
#   from: derive from the blocks that CPU family can hold; also: and from these families as well.
#   own_sources: the CPU needs its own copy of every block, even one that has only types it knows.
#   files: a variant's source file name, where it differs from its block's.
#   first_of_pair: a _Std variant takes the number of its family's _Opt block, the first of the pair
#     (GT_Elementary_300_Std is DB10, not DB11), as the first S7-300 import did. For a CPU that holds only
#     _Std blocks.
VARIANTS: dict[str, dict] = {
    "S7-1200 V4.0": {
        "suffix": "V40",
        "folder": "s7-1200-v4.0",
        "from": "S7-1200",
        "also": set(),
        "own_sources": False,
        "files": {},
        "first_of_pair": False,
        "note": "FW V4.0 variant: without WCHAR and WSTRING, which the S7-1200 has from FW V4.1.",
        "header": "S7-1200 FW V4.0: import instead of the file of the same name in sources/.",
    },
    "S7-300": {
        "suffix": "300",
        "folder": "s7-300",
        "from": "S7-1200",
        "also": {"GT_Time1500"},  # S5TIME and DATE_AND_TIME are classic types
        "own_sources": True,  # its sources have another header and literals
        "files": {"31_time_s7-1500.db": "31_s5time_dt.db"},
        "first_of_pair": True,
        "note": "S7-300 variant: standard access and the classic STEP 7 types only.",
        "header": "S7-300 (classic STL source): import the files of sources/s7-300/ only, 00_udts.udt first.",
    },
    "S7-1500 V1.8": {
        "suffix": "V18",
        "folder": "s7-1500-v1.8",
        "from": "S7-1500",
        "also": set(),
        "own_sources": False,
        "files": {},
        "first_of_pair": False,
        "note": "FW V1.8 variant: without OPC_UA_LocalizedTextEncodingMask and OPC_UA_ByteStringActualLength, "
        "which a test S7-1500 on FW V1.8 lacks.",
        "header": "S7-1500 FW V1.8: import instead of the file of the same name in sources/.",
    },
}
