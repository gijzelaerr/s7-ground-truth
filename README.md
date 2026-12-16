# S7 ground truth

A small TIA Portal project for testing S7 client libraries
([python-snap7](https://github.com/gijzelaerr/python-snap7),
[s7commplus](https://github.com/gijzelaerr/s7commplus-python) and others) against real
PLCs, plus the values those PLCs should return.

Contributors test against different PLCs. If everyone downloads the same blocks,
results can be compared: a failure on one CPU and firmware is a fact about that
CPU or about the library, not about someone's test DB. The project has three parts:

- `sources/`: TIA Portal external source files (`.udt`, `.db`, `.scl`), one DB
  per data-type category, each in an optimized and a non-optimized (standard)
  variant;
- `expected_values.json`: for every leaf of every DB, its symbolic path,
  datatype, start value, raw memory image and, in the non-optimized DBs, its
  byte and bit offset. `expected_values.schema.json` describes the format;
- `check.py`: reads a PLC with s7commplus (and, for the non-optimized DBs, with
  python-snap7) and prints a pass/fail table.

> **Status:** the S7-1500 set has been imported into TIA Portal V21 and read from
> one S7-1500 (2026-12-03). With the DTL start values corrected in TIA, every
> value and offset matches. The sources now set them the same way, but have not
> been imported again since. `--write` passed on the same CPU with both libraries.
> On 2026-12-05 the S7-1200 (FW V4.1+ and V4.0), S7-1500 FW V1.8 and S7-300 sets
> were read from test PLCs as well, and `--write` passed on all of them. Every value
> and offset matched except `GT_String_*.StrEscapes` on the S7-1200 and S7-1500
> (`$5` read as the character 0x05), which is still being looked into.
> [What may need fixing in TIA](#what-may-need-fixing-in-tia)
> lists the constructs most likely to need fixes. Please fix the model in
> `groundtruth/blocks.py` or the generator, not only the generated sources, so
> `expected_values.json` stays in step.

## Safety

Use these blocks **only on a dedicated test PLC**, never on a machine or a
production system.

- Downloading replaces the PLC's program blocks. The Main OB has to call two
  FCs, and you may need to reinitialize DBs.
- `check.py` is read-only unless you pass `--write`. With `--write` it writes
  only to the DBs whose role is `scratch` (`GT_Scratch_Opt`, `GT_Scratch_Std`)
  and then writes back what it found. It never writes `AlarmTrigger`.
  `GT_Timer_Ctrl` is a scratch DB too: `--write` sets and clears its `Start`,
  which runs the timer briefly. `GT_Timer_Opt` is read-only: it holds its
  start values while `Start` is false, and a read taken while `Start` is set
  shows its ET, IN and Q as `FAIL`, and `GT_Timer_Ctrl`'s `Elapsed` and
  `Done` too, since the OB copies ET and Q there.
- Enabling PUT/GET (needed for python-snap7) lets anyone on the network read
  and write the PLC without a password. Do that only on an isolated test
  network.
- Keep PLC passwords, certificates and addresses out of reports and issues.
  `check.py` reads the password from an environment variable, never from the
  command line.

## Repository layout

```
sources/                      TIA Portal sources (generated; CRLF line endings)
  00_udts.udt                 GT_UDT_Point, GT_UDT_Sample (import first)
  01_e2e_dbs.db               Read_only (DB1), Data_block_2 (DB2): the s7commplus e2e DBs
  10_elementary.db            GT_Elementary_Opt/_Std
  11_elementary_s7-1500.db    GT_Elementary1500_Opt/_Std          (S7-1500 only)
  12_system_types_s7-1500.db  GT_SysTypeArrays_Opt, GT_SysTypes_Std (S7-1500 only)
  20_strings.db               GT_String_Opt/_Std
  21_chars.db                 GT_Char_Opt/_Std
  22_unicode.db               GT_Unicode_Opt/_Std                 (UTF-8 with BOM)
  30_time.db                  GT_Time_Opt/_Std
  31_time_s7-1500.db          GT_Time1500_Opt/_Std                (S7-1500 only)
  32_iec_timer.scl            GT_Timer_Ctrl, GT_Timer_Opt (a DB of type IEC_TIMER) and OB GT_Timer_Cycle, which runs it
  40_arrays.db                GT_Array_Opt/_Std
  50_structs.db               GT_Struct_Opt/_Std
  51_udt_db.db                GT_UdtDb_Opt/_Std (DBs of type GT_UDT_Sample)
  60_fb_counter.scl           FB GT_FB_Counter, its instance DB, FC GT_Cyclic
  70_program_alarm_s7-1500.scl FB GT_FB_Alarm (Program_Alarm), its instance DB, FC GT_Cyclic_1500 (S7-1500 only)
  90_scratch.db               GT_Scratch_Opt/_Std (writable)
  s7-1200-v4.0/               S7-1200 FW V4.0: the five files above that use WCHAR or WSTRING, without them
  s7-300/                     S7-300: classic STL sources of every block it can hold (standard access only)
  s7-1500-v1.8/               S7-1500 FW V1.8: 12_system_types_s7-1500.db without the two OPC UA system types
expected_values.json          expected start values (generated)
expected_values.schema.json   JSON Schema of expected_values.json
check.py                      the checker
groundtruth/
  blocks.py                   the one definition of every block and start value
  model.py                    types, non-optimized layout, SCL literals
  codec.py                    library-neutral encoder/decoder of S7 memory images
  generate.py                 writes sources/ and expected_values.json
tests/                        offline tests (no PLC needed)
```

To change a value or add a member, edit `groundtruth/blocks.py`, then run

```
uv run python -m groundtruth.generate
```

`uv run pytest` fails if the committed sources or JSON are out of date.

## The blocks

| Block (`_Opt` / `_Std`) | Numbers | CPU | Contents |
| --- | --- | --- | --- |
| `Read_only` | 1 | both | s7commplus e2e read DB, 37 bytes, non-optimized. The layout must not change |
| `Data_block_2` | 2 | both | s7commplus e2e scratch DB, same layout. The s7commplus acceptance suite writes it |
| `GT_Elementary` | 10 / 11 | both | BOOL (10, across a byte boundary), BYTE, WORD, DWORD, SINT, INT, DINT, USINT, UINT, UDINT, REAL, LREAL: min, max, negative, fractional |
| `GT_Elementary1500` | 12 / 13 | S7-1500 | LWORD, LINT, ULINT (min, max, large), an array of LINT |
| `GT_SysTypeArrays_Opt` | 14 | S7-1500 | arrays of the system types HW_IO, DB_ANY, OB_ANY, CONN_R_ID, EVENT_ANY, OPC_UA_LocalizedTextEncodingMask and OPC_UA_ByteStringActualLength (optimized only). FW V1.8: `GT_SysTypeArrays_V18_Opt`, without the OPC UA types |
| `GT_SysTypes_Std` | 15 | S7-1500 | the same system types with standard access, with BOOL and BYTE members between them (non-optimized only). FW V1.8: `GT_SysTypes_V18_Std`, without the OPC UA types |
| `GT_String` | 20 / 21 | both | STRING[1], [10], [20], [254] and WSTRING[1], [10], [254]: empty, partial, full; escapes `$'`, `$$`, `$T` |
| `GT_Char` | 22 / 23 | both | CHAR and WCHAR, ASCII, including `'` and `$` |
| `GT_Unicode` | 24 / 25 | both | non-ASCII CHAR (`ä`), WCHAR (`€`, `Ω`), STRING (Latin-1), WSTRING (Latin-1, `€`, Greek, CJK) |
| `GT_Time` | 30 / 31 | both | TIME (min, max, negative), DATE (min, max), TIME_OF_DAY, DTL (1970, 2262, a normal date) |
| `GT_Time1500` | 32 / 33 | S7-1500 | S5TIME (all time bases), LTIME (min, max), LTOD, DATE_AND_TIME (1990, 2089), LDT (1970, 2262) |
| `GT_Timer_Opt` | 34 | both | a DB of the system type IEC_TIMER (optimized only): PT, ET, IN and Q, with PT = `T#3S_250MS`. Its own program cycle OB, `GT_Timer_Cycle`, runs it as a TON with IN := `GT_Timer_Ctrl.Start`, so that its IN, ET and Q change. Set `GT_Timer_Ctrl.Start` to see IN and ET change, and Q after 3.25 s |
| `GT_Timer_Ctrl` | 35 | both | drives `GT_Timer_Opt` (optimized only): `Start` is its IN, `Done` and `Elapsed` get its Q and ET |
| `GT_Array` | 40 / 41 | both | 1-D, 2-D and 3-D arrays, lower bounds 5 and -2, arrays of BOOL (1-D and 2-D), BYTE, CHAR, STRING, WSTRING, TIME, an inline struct and a UDT (1-D and 2-D) |
| `GT_Struct` | 50 / 51 | both | three nesting levels of STRUCT, UDTs with partly overridden defaults, a UDT nested in a UDT, a struct holding a UDT and an array, a struct of ten BOOLs |
| `GT_UdtDb` | 52 / 53 | both | a DB declared of the UDT `GT_UDT_Sample` |
| `GT_FB_Counter_DB` | 60 | both | instance DB of `GT_FB_Counter` (optimized only): inputs, outputs and statics, FB defaults and instance overrides |
| `GT_FB_Alarm_DB` | 61 | S7-1500 | instance DB of `GT_FB_Alarm`, which holds the Program_Alarm |
| `GT_Scratch` | 90 / 91 | both | writable: BOOL, INT, DINT, REAL, LREAL, CHAR, STRING, WSTRING, TIME, plus `AlarmTrigger` and `AlarmValue` |

The numbers are recommendations. s7commplus reads by name and does not need
them. python-snap7 addresses DBs by number: `check.py` asks s7commplus for the
numbers and otherwise falls back to the recommended ones, or to
`--db-number NAME=N`. `Read_only` and `Data_block_2` must be DB1 and DB2,
because the s7commplus acceptance suite reads DB1 and writes DB2 by default.

Every block is `NON_RETAIN`. A STOP to RUN transition or a reinitialization
restores the start values, which undoes anything a test wrote.

### Comments

Every declared member carries a comment made of its own name and the language
tag: `Bool0 [en-US]` and `Bool0 [de-DE]`. A tool that maps comments to members
can then check each comment exactly. Array elements share their array's
comment; DTL members have none.

## Importing into TIA Portal (V17 or later)

The sources were written with V21 in mind and use the syntax of TIA's own
source export. The steps apply to V17 and later; menu names may differ
slightly between versions.

1. **Create a project and a CPU.** Set the firmware version to the one on the
   real CPU.
2. **Set the editing language to English (United States).** Go to *Languages &
   resources > Project languages*. The comments in the sources go into the
   editing language that is active during the import, and the sources carry
   the `[en-US]` texts. If your editing language must be German, generate German
   sources instead: `uv run python -m groundtruth.generate --comment-language de-DE --out build/de`,
   and import from `build/de/sources/`.
3. **Add the sources.** In the project tree, open *PLC > External source files
   > Add new external file* and add the files you need, in this order:
   - all CPUs: `00_udts.udt`, `01_e2e_dbs.db`, `10_elementary.db`,
     `20_strings.db`, `21_chars.db`, `22_unicode.db`, `30_time.db`, `32_iec_timer.scl`,
     `40_arrays.db`, `50_structs.db`, `51_udt_db.db`, `60_fb_counter.scl`,
     `90_scratch.db`;
   - S7-1500 only: `11_elementary_s7-1500.db`, `12_system_types_s7-1500.db`, `31_time_s7-1500.db`,
     `70_program_alarm_s7-1500.scl` (after `90_scratch.db`).

   For an S7-1200 on FW V4.0, an S7-1500 on FW V1.8 or an S7-300, see
   [Older CPUs](#older-cpus-s7-1200-fw-v40-s7-1500-fw-v18-and-s7-300) for the files to use instead.
4. **Generate the blocks.** Right-click each source, in the same order, and
   choose *Generate blocks from source*. The UDTs have to exist before the DBs
   that use them, and the scratch DB before the alarm FB.
5. **Set the DB numbers.** Under *Properties > General*, switch numbering to
   manual and use the numbers in the table above (on an S7-300, the first
   number of each row). At minimum, `Read_only` must be DB1 and `Data_block_2`
   DB2.
6. **Call the FCs.** In the Main OB (OB1), call `"GT_Cyclic"` and, on an
   S7-1500, `"GT_Cyclic_1500"`. The sources deliberately contain no OB1, so
   your OB1 stays as it is. `32_iec_timer.scl` brings its own program cycle OB,
   `GT_Timer_Cycle`; give it a free number (123 or higher) if TIA asks.
7. **Alarm texts (S7-1500).** Open `GT_FB_Alarm`. In the alarm editor (*PLC
   alarms > Program alarms*), give `TestAlarm` the alarm text
   `GT test alarm, value @1%d@ [en-US]`, with the associated value 1
   (`GT_Scratch_Std.AlarmValue`) as a decimal. An alarm class without
   acknowledgement is enough. Then add the German text (step 8):
   `GT Testalarm, Wert @1%d@ [de-DE]`.
8. **The second comment language.** Enable German (Germany) as a further
   project language under *Languages & resources > Project languages*. Then
   either:
   - **Export and import:** right-click *Languages & resources > Project texts*,
     choose *Export project texts*, with English (United States) as source
     and German (Germany) as target. In the Excel file, fill the German column
     with the English text, `[en-US]` replaced by `[de-DE]` (for example
     `=SUBSTITUTE(B2;"[en-US]";"[de-DE]")`, then paste as values). Import the
     file again with *Import project texts*. This covers member comments and
     the alarm text in one pass.
   - **By hand:** switch the editing language to German, open each block and
     type the German comments. With a few hundred members this is slow, and typing
     errors are the reason the comment convention exists.
9. **Connection settings.**
   - For python-snap7: *Protection & Security > Connection mechanisms >
     Permit access with PUT/GET communication from remote partner*. PUT/GET can
     reach only the non-optimized (`_Std`) DBs.
   - For s7commplus with a password or TLS, set the access level (or the UMAC
     users) and *Secure PG/HMI communication* as you want to test them; see the
     support matrix below.
10. **Compile and download.** Use *Compile > Software (rebuild all)* and
    download to the CPU. When TIA offers to reinitialize DBs whose layout
    changed, accept: that loads the start values. Go to RUN.

The finished project can be archived (`.zap21`) and shared with other lab
owners. That spreads the same blocks faster than repeating the import.

## Running the checker

Requires [uv](https://docs.astral.sh/uv/). `uv sync` installs pytest, s7commplus
and python-snap7.

```
uv sync
uv run check.py --host PLC_ADDRESS                               # s7commplus, read-only, S7-1500
uv run check.py --host PLC_ADDRESS --cpu s7-1200                 # skip the S7-1500-only DBs
uv run check.py --host PLC_ADDRESS --cpu s7-1200-v4.0            # the FW V4.0 variants instead of the wide-string DBs
uv run check.py --host PLC_ADDRESS --cpu s7-1500-v1.8            # the FW V1.8 variants of the system-type DBs
uv run check.py --host PLC_ADDRESS --cpu s7-300 --protocol snap7 # the S7-300 set, rack 0 slot 2
uv run check.py --host PLC_ADDRESS --protocol both               # also python-snap7 over PUT/GET
uv run check.py --host PLC_ADDRESS --protocol snap7 --db-number GT_Array_Std=141
uv run check.py --host PLC_ADDRESS --cpu s7-1500-v1.8 --db-name GT_SysTypes_V18_Std=GT_SysTypes_Std  # a DB under another name
uv run check.py --host PLC_ADDRESS --block GT_String --all       # one category, every row
uv run check.py --host PLC_ADDRESS --write                       # also write and restore GT_Scratch_*
uv run check.py --host PLC_ADDRESS --comments --comment-language en-US --comment-language de-DE
uv run check.py --host PLC_ADDRESS --report result.json          # results as JSON too
```

`--db-name EXPECTED=ACTUAL` reads a DB under the name it has on the PLC, for
example a FW V1.8 variant made by editing the original block in TIA, which keeps
the original name. The results then show the PLC's name.

Password and user name come from environment variables (`S7_PASSWORD`,
`S7_USERNAME`; rename them with `--password-env` and `--username-env`). Pass
`--tls` for a TLS connection. With a user name, the checker connects and then
calls `authenticate(password, username)`, as a CPU with local user management
(UMAC) needs.

What it checks:

- **Values.** Every leaf is read and decoded by `groundtruth/codec.py`, the
  checker's own codec, and compared with `value`, not with what a library
  decodes. A DTL is read through its eight members.
- **Offsets (s7commplus).** For the non-optimized DBs, the offsets the PLC
  reports in a browse are compared with `byte_offset`/`bit`. This is how the
  layout in `expected_values.json` gets verified on real hardware. Skip it with
  `--no-offsets`. Caveat: the PLC reports the offset of each declared member,
  but s7commplus works out the offsets of array elements itself (array base
  plus its own element size), so a mismatch on an element may be an
  s7commplus bug. python-snap7 reads the values at the expected offsets
  independently, so a value check with `--protocol snap7` settles it.
- **Writes (`--write`).** Each scratch leaf that has a `write_test` gets that
  value written, read back and compared; the original is written back in a
  `finally`, also after an error, and read once more. A restore that fails or
  does not bring the original value back is an `ERROR` row.
- **Comments (`--comments`, s7commplus).** The comments `get_comments()`
  reads are compared with `{member} [{language}]` for every declared member
  of the `GT_` DBs (`GT_Timer_Opt` declares none), in each `--comment-language` (default `en-US`, the
  generator's default). Array elements are checked through their array's
  comment, so a project that also comments single elements still passes.

Statuses: `PASS`; `FAIL` (wrong value or offset); `WARN` (a scratch DB differs
from its start value, which a test may have caused, or a DT/DTL stores a
different weekday); `ERROR` (the read failed or the bytes do not decode). The
exit code is 1 if anything failed or errored. Without `--all`, only rows that
are not `PASS` are printed.

The offline tests need no PLC:

```
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

They cover the codec (also against `s7commplus.values` and `snap7.util`), the
layout rules (against the known 37-byte e2e layout), the generator (outputs up
to date, ASCII, one comment per declaration) and `check.py` against fake
clients: comparison, table, DB-number handling, the write guard and the
restore after a failure.

## expected_values.json

```json
{
  "format_version": 1,
  "comments": {"languages": ["en-US", "de-DE"], "format": "{member} [{language}]"},
  "alarm": {"block": "GT_FB_Alarm", "signal": "GT_Scratch_Std.AlarmTrigger", "associated_value_1": "GT_Scratch_Std.AlarmValue", "texts": {...}},
  "blocks": [
    {
      "name": "GT_Scratch_Std", "family": "GT_Scratch", "kind": "global DB",
      "variant": "standard", "optimized": false, "role": "scratch",
      "recommended_number": 91, "requires": ["S7-1200", "S7-1500"],
      "source": "sources/90_scratch.db", "size": 78,
      "leaves": [
        {
          "path": "GT_Scratch_Std.Counter", "member": "Counter", "datatype": "INT",
          "literal": "0", "value": 0, "raw_hex": "0000", "start_value_from": "DB",
          "byte_offset": 2, "bit": null, "size": 2,
          "write_test": {"value": 12345, "raw_hex": "3039"}
        }
      ]
    }
  ]
}
```

- `path`: the symbolic name as s7commplus browses it: `DB.member.sub`, arrays
  as `[i]` or `[i,j]` with the declared indices (negative ones too).
- `member`: the declared member name, which is also the comment text.
- `datatype`: `BOOL`, `BYTE`, ..., `TIME_OF_DAY`, `LTOD`, `DATE_AND_TIME`,
  `LDT`, `DTL`, `STRING[n]`, `WSTRING[n]`.
- `value`: the canonical value:

  | Datatype | JSON value |
  | --- | --- |
  | BOOL | `true` / `false` |
  | integers, bit strings | integer (LWORD and ULINT may exceed 2^53; read them with a 64-bit-safe parser or use `raw_hex`) |
  | REAL, LREAL | number; REAL compares after rounding to float32 |
  | CHAR, WCHAR, STRING, WSTRING | string |
  | TIME, S5TIME | integer milliseconds |
  | LTIME | integer nanoseconds |
  | TIME_OF_DAY | integer milliseconds since midnight |
  | LTOD | integer nanoseconds since midnight |
  | DATE | `"YYYY-MM-DD"` |
  | DATE_AND_TIME | `"YYYY-MM-DDTHH:MM:SS.mmm"` |
  | LDT, DTL | `"YYYY-MM-DDTHH:MM:SS.nnnnnnnnn"` |

- `literal`: the start value as written in the SCL source.
- `raw_hex`: the big-endian memory image. STRING and WSTRING images include
  the header and are zero-padded to the declared length. Compare a symbolic
  read only up to the current length, because the padding the PLC holds is not
  specified. DATE_AND_TIME and DTL images include the weekday (1 = Sunday).
- `start_value_from`: `DB` (set in the DB), `UDT default`, `FB default` or
  `type default`. A wrong `UDT default` value points at the UDT, not at the DB.
- `byte_offset`, `bit`, `size`: non-optimized DBs only. `bit` is set for BOOLs.
- `write_test`: scratch DBs only; the value `check.py --write` writes.

## Support matrix

What each CPU family can hold, and which blocks need what. **Firmware minimums
come from Siemens documentation as remembered, not from tests on all
versions. Where a row says "unsure", please report what your CPU does.**

### Data types and blocks

| Type or feature | S7-1200 (FW V4.x) | S7-1500 | Blocks |
| --- | --- | --- | --- |
| BOOL, BYTE, WORD, DWORD, SINT, INT, DINT, USINT, UINT, UDINT, REAL | yes | yes | `GT_Elementary` |
| LREAL | yes (seen on an S7-1200 with FW V4.x) | yes | `GT_Elementary` |
| LWORD, LINT, ULINT | **no** | yes | `GT_Elementary1500` |
| CHAR, STRING | yes | yes | `GT_Char`, `GT_String` |
| WCHAR, WSTRING | FW V4.1+ (V4.0 lacks them) | yes | `GT_Char`, `GT_String`, `GT_Unicode`, `GT_Array`, `GT_Scratch` |
| TIME, DATE, TIME_OF_DAY, DTL | yes | yes | `GT_Time` |
| S5TIME, DATE_AND_TIME | **no** | yes | `GT_Time1500` |
| LTIME, LTOD, LDT | **no** | yes | `GT_Time1500` |
| System types (HW_IO, DB_ANY, OB_ANY, CONN_R_ID, EVENT_ANY, two OPC UA types) | **treated as unsupported** (some exist on the S7-1200; untested) | yes (a test S7-1500 on FW V1.8 lacks the two OPC UA types) | `GT_SysTypeArrays`, `GT_SysTypes` |
| Arrays (up to 6 dimensions, negative bounds), structs, UDTs | yes | yes | `GT_Array`, `GT_Struct`, `GT_UdtDb` |
| Optimized and non-optimized DBs | yes | yes | all `_Opt` / `_Std` |
| L-types (LTIME, LTOD, LDT) in a **non-optimized** DB | n/a | unsure | `GT_Time1500_Std`, `GT_Elementary1500_Std` |
| Program_Alarm | **treated as unsupported** (some Siemens documents list it for S7-1200 from FW V4.2; unsure) | yes | `GT_FB_Alarm` |

The S7-1200 rows match a lab owner's S7-1200 test DB, which leaves out exactly
LWORD, LINT, ULINT, S5TIME, LTIME, LTOD, DATE_AND_TIME and LDT and keeps LREAL,
WCHAR, WSTRING and DTL.

On an S7-1200, skip `11_elementary_s7-1500.db`, `12_system_types_s7-1500.db`, `31_time_s7-1500.db` and
`70_program_alarm_s7-1500.scl`, and run `check.py --cpu s7-1200`.
`expected_values.json` lists the CPUs a block is meant for in its `requires`:
`S7-300`, `S7-1200 V4.0`, `S7-1200` (FW V4.1 and later), `S7-1500 V1.8` (an
S7-1500 without the two OPC UA system types) and `S7-1500`. No block
needs a different value per CPU: blocks with the S7-1500-only types are left
out on an S7-1200 rather than edited.

### Older CPUs: S7-1200 FW V4.0, S7-1500 FW V1.8 and S7-300

For these, `generate.py` derives variants from the blocks in `blocks.py`: the
same blocks without the members the CPU lacks. Every value a variant keeps is
the same as in its block. Removing a member moves the members after it, so a
`_Std` variant has offsets of its own; `expected_values.json` lists each variant
as a block of its own, with the CPU alone in its `requires`. A variant is named
after its block with `_V40`, `_V18` or `_300` before `_Opt`/`_Std` (`GT_String_V40_Opt`,
`GT_Scratch_300_Std`, `Read_only_300`), and keeps its block's recommended number,
since a PLC holds only one of the two. The S7-300 variants are the exception:
the S7-300 holds only one block per row of the table, so each takes the first
number of its row (`GT_Elementary_300_Std` is DB10, not DB11), as the first
S7-300 import did.

- **S7-1200 FW V4.0** has no WCHAR or WSTRING. Import the S7-1200 files as above,
  but take `20_strings.db`, `21_chars.db`, `22_unicode.db`, `40_arrays.db` and
  `90_scratch.db` from `sources/s7-1200-v4.0/` instead of `sources/`. Run
  `check.py --cpu s7-1200-v4.0`.
- **S7-1500 FW V1.8**: a test S7-1500 on FW V1.8 has no
  OPC_UA_LocalizedTextEncodingMask and no OPC_UA_ByteStringActualLength, so
  `GT_SysTypeArrays_Opt` and `GT_SysTypes_Std` do not import there; every other
  S7-1500 block does. Import the S7-1500 files as above, but take
  `12_system_types_s7-1500.db` from `sources/s7-1500-v1.8/` instead of
  `sources/`. It holds `GT_SysTypeArrays_V18_Opt` and `GT_SysTypes_V18_Std`:
  the same members and start values without those two types. In
  `GT_SysTypes_V18_Std` the one-byte mask after `c0` took a byte that alignment
  pads anyway, so the other members keep their offsets and the DB shrinks from
  50 to 42 bytes. Run `check.py --cpu s7-1500-v1.8`. Which firmware version
  added the two types is not known.
- **S7-300** has only the classic STEP 7 types: BOOL, BYTE, WORD, DWORD, INT,
  DINT, REAL, CHAR, STRING, TIME, S5TIME, DATE, TIME_OF_DAY and DATE_AND_TIME,
  and only standard access. `sources/s7-300/` is a complete set: import its files
  only, `00_udts.udt` first. It holds the `_Std` variant of each family the
  S7-1200 has, plus S5TIME and DATE_AND_TIME from `GT_Time1500` (in
  `31_s5time_dt.db`). It has no UDT DB, no FB and no alarm, and `GT_UDT_Sample`
  (which holds a DTL) is left out, so the `Sample` member of `GT_Struct` is too.
  Give the DBs the first number of each row of the table: `Read_only` DB1,
  `Data_block_2` DB2, then 10, 20, 22, 24, 30, 32 (`GT_Time1500_300_Std`), 40,
  50 and 90.
  The S7-300 speaks only the classic protocol: run `check.py --cpu s7-300
  --protocol snap7`, which uses rack 0, slot 2 unless `--slot` says otherwise.

### Communication and security

| Feature | S7-1200 | S7-1500 | Notes |
| --- | --- | --- | --- |
| S7CommPlus (s7commplus), symbolic access to optimized DBs | FW V4.0+ | all | |
| Secure PG/HMI communication (TLS) | FW V4.5+ (TIA V17+) | FW V2.9+ (TIA V17+) | older firmware runs S7CommPlus without TLS, with the legacy session key |
| Local user management (UMAC: user name + password) | FW V4.7+ (TIA V19+) | FW V3.1+ (TIA V19+) | unsure of the exact minimums; older firmware has only the access-level password |
| PUT/GET (python-snap7, classic S7 protocol) | FW V4.0+, off by default | off by default | non-optimized DBs only |
| Program_Alarm notifications | see above | all | alarm texts must be entered by hand |

Firmware older than these supports the types above but not the security
features. Results from such CPUs are still useful; note the firmware in the
report.

## What may need fixing in TIA

These are the constructs least certain to import cleanly. Fix them in
`groundtruth/blocks.py`, `model.py` or `generate.py` and regenerate.

- **Member names that are keywords:** TIA V21 refuses `Name`, `Limits` and
  `Counter` unquoted, so the generator quotes them (`_QUOTED_NAMES`).
- **Typed literals for range limits:** `INT#-32768`, `DINT#-2147483648`,
  `LINT#-9223372036854775808`, `ULINT#18446744073709551615`, `UDINT#4294967295`,
  `USINT#255`.
- **Floating-point extremes:** `3.402823e+38`, `1.175495e-38`,
  `1.7976931348623157e+308`, `2.2250738585072014e-308`. TIA may round or
  reformat them; `expected_values.json` assumes round-to-nearest of the
  literal.
- **Duration literals in TIA's display form:** `T#-24D_20H_31M_23S_648MS`,
  `LT#-106751D_23H_47M_16S_854MS_775US_808NS`, `S5T#0MS`, `S5T#1S_230MS`. The
  S5TIME time base TIA picks is assumed to be the smallest that holds the value
  exactly.
- **Date limits:** `D#2168-12-31`, `DT#2089-12-31-23:59:59.999`,
  `LDT#2262-04-11-23:47:16.854775807`, DTL 2262-04-11 (also on the S7-1200).
- **DTL start values** are one literal (`DtlMax :=
  DTL#2262-04-11-23:47:16.854775807;`). Set member by member (`DtlMax.YEAR :=
  2262;`), they read back as the 1970 default on the first S7-1500.
- **The attribute on DTL members**, `{InstructionName := 'DTL'; LibVersion := '1.0'}`
  (copied from a TIA export).
- **String escapes and lengths:** `'It$'s $$5, A$TB'`, empty `''` and
  `WSTRING#''`, a 254-character literal on one line.
- **System-type start values in the `BEGIN` section:** s7commplus #192's
  blocks, which TIA compiled, set them in the declaration (`vHwIo : HW_IO :=
  301;`). The generator assigns them after `BEGIN`, like every other start
  value here, and writes them untyped (`301`, `16#05`).
- **Non-ASCII:** `22_unicode.db` is UTF-8 with a BOM, as TIA exports. Whether
  `'ä'` and `'Grüße ÄÖÜ'` end up as Latin-1 bytes in a STRING/CHAR depends on
  TIA; `expected_values.json` assumes Latin-1 (0xE4 for `ä`).
- **Inline `Array[0..1] of Struct`** with member comments, multi-dimensional
  start values (`DIntMatrix[1,2] := 12;`) and a negative index
  (`RealArr[-2] := -2.5;`).
- **UDT defaults** in the `TYPE` declaration (`Y : Real := 2.5;`), and DBs
  overriding members of nested UDTs.
- **A DB of a UDT** (`51_udt_db.db`) with `S7_Optimized_Access := 'FALSE'`:
  TIA may tie the access mode to something else.
- **Instance DB from source**, with start values for FB members, and
  `VAR_OUTPUT` defaults.
- **A DB of a system type** (`32_iec_timer.scl`): the type line is `IEC_TIMER`
  unquoted, as SCL writes system types in declarations, and `PT := T#3S_250MS;`
  is set after `BEGIN`. No TIA export of such a DB was at hand to copy. TIA V21
  imported it into the system blocks, and left it out of the download while
  nothing called it. If the import refuses it, create the DB by hand (*Add new
  block > Data block*, type `IEC_TIMER`, optimized, number 34) and set PT's
  start value.
- **The timer OB** in `32_iec_timer.scl`: a second program cycle OB from source (a
  test project imported one the same way on an S7-1500 FW V2.9), and the call
  `"GT_Timer_Opt".TON(IN := "GT_Timer_Ctrl".Start, PT := "GT_Timer_Opt".PT, Q => ..., ET => ...);`.
  A first version fed the timer its own IN: TIA V21 compiled it, but the timer
  never started, because a TON starts on a rising edge of IN against the IN it
  stored. A second one left Q and ET unconnected: the timer started (RU, IN,
  ST), but its ET and Q never moved on an S7-1500 FW V2.9.
- **Program_Alarm** declared as a multi-instance with
  `{InstructionName := 'Program_Alarm'; LibVersion := '1.0'}`. The library
  version may differ in V21. `SD_1` reads a member of a non-optimized DB.
- **The title comment line before each block** (`// GT_Elementary_Opt: ...`).
  If TIA imports it as the block comment, a comment check sees one text that
  does not follow the member-name convention; delete the line then.
- **The 1500-only types in non-optimized DBs** (`GT_Elementary1500_Std`,
  `GT_Time1500_Std`). If TIA refuses them, remove the `_Std` variant of those
  families.

- **The S7-300 sources** (`sources/s7-300/`) have been imported once and read
  back as expected (with the DB numbers now recommended). They follow the classic STL source form: no `S7_Optimized_Access`
  attribute, no `NON_RETAIN`, members in `STRUCT ... END_STRUCT;`, and the
  classic literals `B#16#0F`, `W#16#ABCD`, `DW#16#12345678` and `L#42` for
  BYTE, WORD, DWORD and DINT. TIA's own export for an S7-300 may differ; a
  *Generate source from blocks* export of any DB on an S7-300 shows what to
  copy.
- **The S7-1200 FW V4.0 variants** use the same syntax as the other sources and
  have been imported once and read back as expected.

### Layout assumptions

The offsets in the non-optimized DBs follow STEP 7's standard-access rules:

- BOOLs pack into bits;
- BYTE, CHAR, SINT and USINT can start on any byte;
- every other type starts on an even byte;
- structs, UDTs and arrays start on an even byte and take an even number of
  bytes;
- array elements are contiguous.

Two layouts have been confirmed on real PLCs: the 37-byte e2e layout, and
`GT_SysTypes_Std`, whose members and start values are those of
`DB_SysTypes_Std` in s7commplus #192. There a raw `db_read` on an S7-1500
(FW V2.9) matched every offset browse() reported, including the one-byte
OPC_UA_LocalizedTextEncodingMask starting on an odd byte. These cases are
educated guesses, and the s7commplus offset check will confirm or refute them:

- arrays of BOOL, and especially the 2-D `BoolMatrix` (assumed packed bit by
  bit across rows); they sit at the end of `GT_Array_Std`, followed only by
  `UdtMatrix`, so a wrong guess can shift only that;
- `Array of String[8]` and `Array of WString[4]` (element sizes 10 and 12;
  the model refuses odd-sized string elements);
- padding after structs and UDTs (`GT_UDT_Point` takes 10 bytes, not 9);
- WSTRING in a non-optimized DB (header of two UINTs, then UTF-16BE).

If the browse disagrees, fix `groundtruth/model.py`, regenerate, and
`test_layout.py` records the rule.

## Relation to the s7commplus test suite

`Read_only` and `Data_block_2` are the DBs in s7commplus's
`tests/plc_setup/e2e_test_dbs.scl`, with the same members, types, order and
start values (37 bytes, bools at 36.0 to 36.7). This project only adds
comments and writes some literals in typed form. Run the acceptance suite
against DB1/DB2 as before:

```
uv run python tools/run_real_plc_acceptance.py --plc-db-read 1 --plc-db-write 2 ...
```

## Related projects

This project is one of a family of open-source Siemens S7 libraries and tools:

**Classic S7 (S7-300/400, and PUT/GET on S7-1200/1500)**

- [python-snap7](https://github.com/gijzelaerr/python-snap7): Python client, server emulator and tools (`pip install python-snap7`).
- [s7-lean](https://github.com/gijzelaerr/s7-lean): Lean 4 implementation with machine-checked codec properties; its conformance corpus checks python-snap7.

**S7CommPlus (S7-1200/1500)**

- [s7commplus-python](https://github.com/gijzelaerr/s7commplus-python): Python client and server emulator (`pip install s7commplus`); the behavioural reference for the other implementations.
- [s7commplus-lean](https://github.com/gijzelaerr/s7commplus-lean): Lean 4 implementation with machine-checked codec properties; its conformance corpus checks the other implementations.
- [s7commplus-c](https://github.com/gijzelaerr/s7commplus-c): C11 client with a header-only C++17 wrapper.
- [s7commplus-go](https://github.com/gijzelaerr/s7commplus-go): Go client.
- [s7commplus-rust](https://github.com/gijzelaerr/s7commplus-rust): Rust client.
- [s7commplus-java](https://github.com/gijzelaerr/s7commplus-java): Java client.

**Applications, research and test material**

- [ha-s7](https://github.com/gijzelaerr/ha-s7): Home Assistant integration built on python-snap7 and s7commplus-python.
- [s7commplus-research](https://github.com/gijzelaerr/s7commplus-research): Research behind the V1 SessionKey implementation of s7commplus-python.

## License

MIT; see [LICENSE](LICENSE). Siemens, S7, SIMATIC and TIA Portal are trademarks of Siemens AG.
This project is not affiliated with or endorsed by Siemens.
