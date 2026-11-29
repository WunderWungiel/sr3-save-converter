# Reverse-engineering-driven SRTTR → SRTT conversion: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert a PC Remastered (SRTTR) campaign save set into a playable original PC SRTT save set, with the format derived from the two executables rather than from save-and-diff rounds.

**Architecture:** Ghidra headless analysis of `SaintsRowTheThird_DX11.exe` (x86) and `SRTTR.exe` (x64) locates each game's save serializer. The serializer's write order becomes a machine-readable section layout per edition. A stdlib-only Python package `sr3save/` parses slots, directories and profiles into sections, recomputes integrity values, and converts section by section using a crosswalk between the two layouts and between the two games' content IDs. In-game tests by the owner happen only at the end, to confirm the result, not to discover the format.

**Tech Stack:** Python 3.8+ stdlib, `unittest`, Ghidra 12.2 headless with PyGhidra scripts (`/opt/ghidra/support/analyzeHeadless`), libarchive `bsdtar` for fixtures.

**Spec:** [docs/superpowers/plans/2026-11-20-srttr-to-srtt.md](2026-11-20-srttr-to-srtt.md). This plan replaces the remaining manual work in its step 2 and the method of its step 4. Its steps 3 and 5–8 and its state coverage matrix and completion criterion still apply, and the tasks below implement them. The current facts are in [HANDOFF.md](../../../HANDOFF.md) and `docs/evidence/`.

## Global Constraints

- The owner's real SRTTR campaign in `examples/local-backup/srttr-real-holding-2026-11-28/` must never be modified or deleted. Steam Cloud for app 978300 stays off until Task 12 restores the originals.
- Never commit anything under `examples/`. That includes captures, backups, Ghidra projects, extracted tables and decompiler output.
- Never commit game binaries, decompiled or disassembled listings, or extracted game files. `docs/re/` notes describe each algorithm or layout in our own words, with function addresses for the named build.
- Ghidra projects go in `examples/re/ghidra/` (the scratchpad copy started on 2026-11-28 may be cleared). Script output goes in `examples/re/out/`.
- Target builds: SRTT GOG changelist 985785 (`SaintsRowTheThird_DX11.exe`, image timestamp 1337972105). SRTTR Steam build 7026541 (`SRTTR.exe`, image timestamp 1626244596). Every address in `docs/re/` names one of these.
- Detect the edition from slot header word `0x08` (94 = `srtt`, 101 = `srttr`), never from folder or archive names. Raise `UnknownVersion` for any other value.
- `sr3save/` uses the Python stdlib only. Tests run with `python3 -B -m unittest discover -s tests -v`. Tests that need `examples/` skip when it is absent.
- The converter writes only to a new, empty output folder. It never writes into a game's save folder.
- A value the converter cannot carry over blocks full-fidelity output and produces a `Diagnostic`. It is never silently dropped or zeroed.
- Commit after each task with a message ending in the attribution line from the session.
- The owner is asked for game sessions only in Tasks 11 and 12, plus a single save in a task when a disassembly reading needs a check. Each request names exactly one action and one slot.

## Review Focus

1. **Remastered saves inside an "original" archive.** `examples/srtt/Saints Row The Third 100 Savegame.rar` holds header-101 slots. They must parse as `srttr` (Task 1 test `test_edition_from_header_not_path`).
2. **Content with no SRTT equivalent.** A Remastered-only item, vehicle or colour must give a `Diagnostic` with section and offset, and `convert_slot` returns `data=None` unless `allow_partial=True` (Task 9 test `test_unmapped_id_blocks`).
3. **Both SRTTR profile sizes.** 16,920-byte fixtures and the 16,936-byte build-7026541 profile must both parse and round-trip (Task 8 test `test_profile_roundtrip_both_srttr_sizes`).
4. **Incomplete sets.** A loose slot with no directory or profile converts and reports the missing companions. A directory that lists a missing slot is reported, and the conversion does not crash (Task 10 test `test_loose_slot_and_dangling_entry`).
5. **Occupied output folder.** `convert` into a non-empty folder or a live save folder refuses, leaving every file untouched (Task 10 test `test_refuses_nonempty_output`).

## File Structure

| Path | Responsibility |
|---|---|
| `tools/ghidra/find_refs.py` | PyGhidra script that lists functions referencing given strings or imports, writing JSON to `examples/re/out/`. |
| `tools/ghidra/decompile.py` | PyGhidra script that decompiles the named addresses into `examples/re/out/` for local reading only. |
| `tools/re.sh` | Wrapper that imports/analyzes an edition's exe into `examples/re/ghidra/` and runs a script against it. |
| `docs/re/srtt-save-pipeline.md`, `docs/re/srttr-save-pipeline.md` | Save, load and integrity function addresses and call graph for each build. |
| `docs/re/integrity.md` | Integrity algorithm, coverage and placement for slot, directory and profile. |
| `docs/re/layout-crosswalk.md` | Human-readable comparison of the two slot layouts. |
| `sr3save/__init__.py` | Public names only. |
| `sr3save/edition.py` | `detect_edition`, `UnknownVersion`. |
| `sr3save/integrity.py` | Checksum compute/verify/apply. |
| `sr3save/layout.py` | Loads `sr3save/layouts/*.json`; `Layout`, `Section`. |
| `sr3save/layouts/srtt.json`, `srttr.json`, `crosswalk.json`, `ids.json` | Machine-readable layouts, section relations and numeric content-ID pairs. |
| `sr3save/slot.py` | `Slot`, `parse_slot`, `serialize_slot`. |
| `sr3save/records.py` | Record-level codecs for sections whose schema differs. |
| `sr3save/directory.py`, `sr3save/profile.py` | Companion-file codecs. |
| `sr3save/vpp.py`, `sr3save/tables.py` | Packfile reader and table extraction used to build `ids.json`. |
| `sr3save/convert.py` | `convert_slot`, `convert_set`, `Diagnostic`, `ConversionResult`. |
| `tools/sr3.py` | CLI: `inspect`, `convert`. |
| `tests/fixtures.py` | Loads native files from captures and fixture archives, and skips when absent. |

---

### Task 1: Fixture loader and edition detection

**Files:**
- Create: `tests/fixtures.py`, `sr3save/__init__.py`, `sr3save/edition.py`
- Test: `tests/test_edition.py`

**Interfaces:**
- Produces: `tests.fixtures.native_files(role: str, edition: str | None = None) -> list[tuple[str, bytes]]`. `role` ∈ `{"slot", "directory", "profile"}`. Labels are `"<capture-or-archive>/<member>"`. Files come from every `examples/captures/*/*/` file and from every manifest member (`docs/fixture-manifest.json`, extracted with `bsdtar -xOf`). Duplicates by SHA-256 are dropped. If `examples/` is missing it calls `unittest.SkipTest`. For directory and profile files, the edition is taken from a slot in the same set.
- Produces: `sr3save.edition.detect_edition(slot: bytes) -> str` returns `"srtt"` or `"srttr"`. `class UnknownVersion(ValueError)`.

- [ ] **Step 1: Write failing tests.** `test_known_headers`: a 108,776-byte buffer with u32 94 at `0x08` gives `"srtt"`, and 101 gives `"srttr"`. `test_unknown_header`: 95 raises `UnknownVersion`, and a buffer shorter than 12 bytes raises `UnknownVersion`. `test_edition_from_header_not_path`: every slot from the RAR `srtt/Saints Row The Third 100 Savegame.rar` gives `"srttr"`. `test_fixture_counts`: `native_files("slot")` has at least 50 entries, and every one has length 108,776.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_edition -v`. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement `detect_edition` and `native_files`. The loader reads the manifest's `role` and `archive` fields.
- [ ] **Step 4:** Run the same command. Expected: all PASS.
- [ ] **Step 5:** Commit `Add fixture loader and header-based edition detection`.

### Task 2: Reproducible Ghidra workflow and the SRTT save pipeline

**Files:**
- Create: `tools/re.sh`, `tools/ghidra/find_refs.py`, `tools/ghidra/decompile.py`, `docs/re/srtt-save-pipeline.md`
- Modify: `.gitignore` (no change needed, because `examples/` is already ignored; confirm it)

**Interfaces:**
- Produces: `tools/re.sh <srtt|srttr> <script.py> [args...]`. It imports and analyzes the edition's exe into `examples/re/ghidra/<edition>` if absent, then runs the script headless with `-process -noanalysis`.
- Produces: `find_refs.py <out.json> <needle>...`. A needle is a string literal or an import name (`CreateFileW`, `WriteFile`, `ReadFile`). The output is `[{"needle", "ref_addr", "function", "function_addr"}]`.
- Produces: `decompile.py <out_dir> <addr>...`. It writes `<addr>.c` per function.
- Produces: `docs/re/srtt-save-pipeline.md`, which lists addresses for: the slot writer entry, the slot reader entry, the directory writer and reader, the profile writer and reader, the integrity function(s), the per-section write calls in order, and the save version constant 94.

- [ ] **Step 1:** Run `tools/re.sh srtt tools/ghidra/find_refs.py examples/re/out/srtt-refs.json sr3save_ savedir sr3def_profile save_profile CreateFileW WriteFile ReadFile`. Expected: JSON lists at least one function for `savedir` and for `WriteFile`.
- [ ] **Step 2:** Follow callers from those functions with `decompile.py` until reaching the function that writes the 108,776-byte buffer and the one that stores the u32 at offset 0. Record both addresses in the pipeline doc.
- [ ] **Step 3:** In the same doc, list the slot builder's sub-writer calls in write order, each with the offset it writes to or its size, as far as the decompiler shows. Use the evidence anchors to name them: cash u32 at `0x4a70`, garage near `0xb760`, clothing record at `0x51d0`, timers at `0x4008`–`0x403c`, and UTF-16 time at `0x60`.
- [ ] **Step 4:** Check: the doc names a function for each of the seven items in the Produces block, or marks it `not found` with what was searched.
- [ ] **Step 5:** Commit `Add Ghidra headless workflow and map SRTT save pipeline`.

### Task 3: Integrity algorithm for both editions

**Files:**
- Create: `sr3save/integrity.py`, `docs/re/integrity.md`, `docs/re/srttr-save-pipeline.md` (integrity and writer entries only; Task 5 completes it)
- Test: `tests/test_integrity.py`

**Interfaces:**
- Consumes: `native_files`, `detect_edition` (Task 1); the integrity function addresses (Task 2).
- Produces: `compute(data: bytes, role: str, edition: str) -> int`, `verify(data: bytes, role: str, edition: str) -> bool`, `apply(data: bytes, role: str, edition: str) -> bytes` (returns a copy with the integrity word rewritten). Offset 0 is the integrity word for slots and directories. Whether profiles have one is decided from the disassembly. If they don't, `compute` raises `ValueError` for `"profile"`, and `docs/re/integrity.md` says so.

- [ ] **Step 1:** Read the integrity function from Task 2 and write `docs/re/integrity.md`: the algorithm and its constants, the covered byte range, the seed, and whether the word is zeroed or skipped during computation.
- [ ] **Step 2:** Locate the SRTTR equivalent with `find_refs.py` on the same needles, plus the leftover source path `gamesave_steam.cpp`. Add the SRTTR algorithm, or say that it is identical, to `docs/re/integrity.md`.
- [ ] **Step 3: Write failing tests.** `test_all_native_files_verify`: for every role and every native file, `verify` is True. `test_single_bit_flip_fails`: flip bit 0 of byte `0x4a70` in one slot per edition, then `verify` is False. `test_apply_restores`: `apply(flipped)` verifies and differs from the original only in `[0:4]` and `0x4a70`.
- [ ] **Step 4:** Run `python3 -B -m unittest tests.test_integrity -v`. Expected: FAIL.
- [ ] **Step 5:** Implement the three functions as documented.
- [ ] **Step 6:** Run the same command. Expected: PASS on every fixture. A fixture that fails is investigated. It is never skipped.
- [ ] **Step 7:** Update the HANDOFF next step 1 as done. Commit `Identify and implement save integrity algorithm`.

### Task 4: SRTT slot layout from the serializer

**Files:**
- Create: `sr3save/layout.py`, `sr3save/layouts/srtt.json`
- Modify: `docs/re/srtt-save-pipeline.md` (section table)
- Test: `tests/test_layout.py`

**Interfaces:**
- Produces: layout JSON `{"edition": str, "file_size": 108776, "sections": [{"name": str, "offset": int, "size": int, "writer": "0x…", "version": int | null, "status": str, "notes": str}]}`. `status` ∈ `{"decoded", "opaque", "unused", "unresolved"}`. Names are snake_case and reused across editions for the same game data, e.g. `header`, `player_appearance`, `missions`, `cash_and_stats`, `garage`, `wardrobe`, `dlc_homies`.
- Produces: `layout.load(edition: str) -> Layout`. `Layout.sections: list[Section]`, `Layout.section_at(offset: int) -> Section`. `Section` is a frozen dataclass with the JSON fields.

- [ ] **Step 1: Write failing tests.** `test_srtt_tiles_file`: sections sorted by offset are contiguous from 0 to 108,776, with no gaps and no overlaps (use `unused` sections for padding). `test_srtt_anchors`: `section_at(0x4a70).name == "cash_and_stats"`, `section_at(0xb760).name == "garage"`, `section_at(0x900)` is `player_appearance` (editor offset 2304, size 8788), and `section_at(0x37f0)` is `missions` (editor 14320). Record the names actually used in the JSON, and keep the test and the JSON consistent. `test_unused_is_zero`: every `unused` range is all zeros in every SRTT native slot.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_layout -v`. Expected: FAIL.
- [ ] **Step 3:** Fill `srtt.json` from the write order in Task 2, with sizes from the sub-writers. For a sub-writer of variable length, give the fixed capacity it reserves. Mark a section `decoded` only when its field layout is written up in the pipeline doc.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `Map SRTT slot sections from the serializer`.

### Task 5: SRTTR slot layout and crosswalk

**Files:**
- Create: `sr3save/layouts/srttr.json`, `sr3save/layouts/crosswalk.json`, `docs/re/layout-crosswalk.md`
- Modify: `docs/re/srttr-save-pipeline.md`, `tests/test_layout.py`

**Interfaces:**
- Consumes: `Layout` (Task 4).
- Produces: `crosswalk.json` as `[{"section": str, "srtt": str | null, "srttr": str | null, "relation": str}]`. `relation` ∈ `{"identical", "shifted", "reformatted", "srtt_only", "srttr_only"}`. `"identical"` means the same size and schema. `"shifted"` means the same bytes at a different offset. `"reformatted"` means the schema differs and needs a record codec in Task 7.
- Produces: `layout.crosswalk() -> list[CrosswalkEntry]`.

- [ ] **Step 1: Write failing tests.** `test_srttr_tiles_file` (as for SRTT). `test_srttr_anchors`: `section_at(0x4a70).name == "cash_and_stats"`, the clothing list at `0x12204` lies in `wardrobe`, and the garage record at `0xc7d0` lies in `garage`. `test_crosswalk_covers_both`: every section of each layout appears exactly once. `test_identical_sections_compare`: for each `identical` pair, the size is equal in both JSONs.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Repeat Task 2 Steps 1–3 for SRTTR with `tools/re.sh srttr`. Match each sub-writer to its SRTT counterpart by call order, by string and table references, and by the anchors above. Fill `srttr.json`, `crosswalk.json` and the crosswalk doc. For every `reformatted` relation, the doc gives the field-level difference read from both writers.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** Commit `Map SRTTR slot sections and cross-edition relations`.

### Task 6: Slot codec with byte-identical round trip

**Files:**
- Create: `sr3save/slot.py`
- Test: `tests/test_slot.py`

**Interfaces:**
- Consumes: `detect_edition`, `integrity.apply`, `layout.load`.
- Produces: `@dataclass class Slot: edition: str; sections: dict[str, bytes]`. `parse_slot(data: bytes) -> Slot` raises `UnknownVersion` and `ValueError("slot length …")` for a length other than 108,776. `serialize_slot(slot: Slot) -> bytes` concatenates sections in layout order and applies integrity.

- [ ] **Step 1: Write failing tests.** `test_roundtrip_all_native`: `serialize_slot(parse_slot(d)) == d` for every native slot. `test_truncated_rejected`: `d[:-1]` raises `ValueError`. `test_section_edit_recomputes`: replace the 4 bytes at cash offset inside `cash_and_stats`, serialize, and `integrity.verify` is True.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_slot -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `Add section-level slot codec`.

### Task 7: Record codecs for reformatted sections

**Files:**
- Create: `sr3save/records.py`
- Test: `tests/test_records.py`

**Interfaces:**
- Consumes: the `reformatted` entries in `crosswalk.json` and their field descriptions in `docs/re/layout-crosswalk.md`.
- Produces: `CODECS: dict[str, SectionCodec]`, keyed by crosswalk `section`. `SectionCodec` has `decode(edition: str, raw: bytes) -> list[dict]` and `encode(edition: str, records: list[dict], capacity: int) -> bytes`. A record dict uses the same field names in both editions. A field only one edition has is named with an `srttr_` or `srtt_` prefix. `encode` raises `CapacityExceeded(section, count, capacity)` when records don't fit.

- [ ] **Step 1: Write failing tests.** For each reformatted section: `test_<section>_roundtrip`: `encode(decode(raw)) == raw` for every native slot of each edition. Also these value tests from evidence: wardrobe count `57` and last item ID `0xff02b6bc` in `srttr/07-cash-after` slot 02. Garage record in `srtt/10-colour-after` slot 01 has the colour bytes `0xec, 0x4c, 0xec` and finish flag `0x10` set. `srttr/09-colour-after` has finish flag `0x10` set. `test_capacity_exceeded` encodes `capacity + 1` records.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_records -v`. Expected: FAIL.
- [ ] **Step 3:** Implement one codec per reformatted section from the documented field layout.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `Add record codecs for sections that differ between editions`.

### Task 8: Directory and profile codecs

**Files:**
- Create: `sr3save/directory.py`, `sr3save/profile.py`, `docs/re/companions.md`
- Test: `tests/test_companions.py`

**Interfaces:**
- Consumes: directory and profile reader/writer addresses (Tasks 2 and 5), `integrity`.
- Produces: `@dataclass DirectoryEntry` with fields decoded from the writer (at least `slot: int`, `cash_dollars: int`, `seconds_played: int`, `mission: int | str`, `timestamp`). `parse_directory(data, edition) -> Directory`. `serialize_directory(d) -> bytes`. `entry_for_slot(slot: Slot, number: int) -> DirectoryEntry`. Known layout: count u32 at `0x04`, entries from `0x08`, stride 25 (`srtt`) or 50 (`srttr`), cash at entry `+0x0f`, truncated whole dollars.
- Produces: `parse_profile(data, edition) -> Profile` with `fields: dict[str, object]` and a `progress_fields: set[str]` taken from the writer. `serialize_profile(p) -> bytes`. Accepted lengths are 16,968 (`srtt`), and 16,920 and 16,936 (`srttr`). For the 16-byte difference, `docs/re/companions.md` explains which section it is.

- [ ] **Step 1: Write failing tests.** `test_directory_roundtrip_all_native`. `test_directory_cash_matches_slot`: for `srtt/08-cash-after`, `entry.cash_dollars == 7703748` and equals `slot_cash // 100`. `test_profile_roundtrip_both_srttr_sizes`. `test_entry_for_slot_matches_native`: for every capture where the game wrote a slot and the directory together, `entry_for_slot` reproduces the native entry except for timestamp fields.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_companions -v`. Expected: FAIL.
- [ ] **Step 3:** Read both editions' directory and profile writers, document them in `companions.md`, and implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `Add directory and profile codecs`.

### Task 9: Content-ID crosswalk and slot conversion

**Files:**
- Create: `sr3save/vpp.py`, `sr3save/tables.py`, `tools/build_ids.py`, `sr3save/layouts/ids.json`, `sr3save/convert.py`
- Test: `tests/test_vpp.py`, `tests/test_convert.py`

**Interfaces:**
- Consumes: `Slot`, `CODECS`, `crosswalk`.
- Produces: `vpp.entries(path: Path) -> list[VppEntry(name: str, offset: int, size: int, compressed_size: int)]` and `vpp.read(path, entry) -> bytes`. The format version is read from the header. SRTT and SRTTR versions are both supported, from the exe's packfile loader when community docs disagree.
- Produces: `tools/build_ids.py --srtt <install> --srttr <install>`. It reads `misc_tables.vpp_pc` and the other packfiles that hold item, vehicle, colour and DLC tables, and writes `ids.json` as `{"<kind>": [[srtt_id, srttr_id], ...]}`, numeric pairs only, no names. Pairs are matched by the table key the save IDs are derived from. Check from the exe whether save IDs such as `0xff02b6bc` are name hashes, and write the derivation into `docs/re/layout-crosswalk.md`.
- Produces: `@dataclass Diagnostic(section: str, offset: int | None, kind: str, message: str)`. `kind` ∈ `{"unmapped_id", "capacity", "srttr_only", "unresolved_section"}`. `@dataclass ConversionResult(data: bytes | None, diagnostics: list[Diagnostic])`. `convert_slot(src: bytes, allow_partial: bool = False) -> ConversionResult` requires `detect_edition(src) == "srttr"`. It copies `identical` and `shifted` sections, runs `reformatted` sections through `CODECS` with ID remapping, rebuilds header fields as the SRTT writer does (version 94), and applies integrity. Any diagnostic makes `data=None` unless `allow_partial`.

- [ ] **Step 1: Write failing tests.** `test_vpp_lists_misc_tables` (skips without installs): both editions' `misc_tables.vpp_pc` list more than 10 entries, and every `read` returns `size` bytes. `test_convert_all_srttr_native`: for every SRTTR native slot, the result's `data` (with `allow_partial=True`) parses as `srtt`, verifies, round-trips, and keeps cash at `0x4a70` equal to the source. `test_wardrobe_preserved`: the decoded wardrobe IDs of the output equal the source IDs mapped through `ids.json`. `test_unmapped_id_blocks`: insert an ID absent from `ids.json` into a source wardrobe, and the result has `data is None` and one `unmapped_id` diagnostic with section `wardrobe`. `test_no_unresolved_sections`: `convert_slot` on the owner's holding slots gives zero `unresolved_section` diagnostics.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_vpp tests.test_convert -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `vpp`, `tables` and `build_ids`. Run `python3 tools/build_ids.py --srtt ~/Downloads/"Saints Row 3" --srttr ~/.local/share/Steam/steamapps/common/"Saints Row The Third Remastered"`. Then implement `convert`.
- [ ] **Step 4:** Run. Expected: PASS. Any remaining diagnostic on the holding slots is listed in `docs/re/layout-crosswalk.md` with its cause.
- [ ] **Step 5:** Commit `Add content-ID crosswalk and slot conversion`.

### Task 10: Set conversion and CLI

**Files:**
- Create: `tools/sr3.py`
- Modify: `sr3save/convert.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `convert_slot`, the directory and profile codecs.
- Produces: `convert_set(src_dir: Path, out_dir: Path, slots: list[int] | None = None, allow_partial: bool = False) -> list[Diagnostic]`. The input is matched case-insensitively (`sr3save_NN.sr3s_pc`, `savedir.sr3d_pc`, `sr3def_profile`). Files are staged in `out_dir/.staging` and renamed into place only when all files validate. The output names are `sr3save_NN.sr3s_pc`, `savedir.sr3d_pc` and lowercase `sr3def_profile`, as the GOG build loaded them. The profile is converted per `progress_fields`. When there's no source profile, no profile is written, and a `missing_companion` diagnostic is reported.
- Produces: CLI `python3 tools/sr3.py inspect <file-or-dir>`, which prints edition, integrity status, per-section status and directory entries. Also `python3 tools/sr3.py convert <src> <out> [--slot N ...] [--allow-partial]`, which exits 0 on full fidelity, 2 on a partial output, and 1 on refusal.

- [ ] **Step 1: Write failing tests.** `test_convert_holding_set`: convert a temp copy of the owner's holding set. Every output slot parses as `srtt`, the directory has one entry per slot, and its cash matches each slot. `test_refuses_nonempty_output`: an output folder with one file gives exit 1, and its contents are unchanged. It also refuses either game's save folder from `tools/capture.py SOURCES`. `test_loose_slot_and_dangling_entry`: a single slot converts with `missing_companion` for directory and profile, and a directory naming a missing slot produces a `dangling_entry` diagnostic, not an exception. `test_interrupted_leaves_no_partial`: make serialization raise on the second slot, and `out_dir` holds no save files.
- [ ] **Step 2:** Run `python3 -B -m unittest tests.test_cli -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the full suite `python3 -B -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Commit `Add set conversion and sr3 CLI`.

### Task 10a: Vehicle customisation blob codec (added 2026-11-29)

Added after the first Task 11 sessions. The converter copied each garage record's customisation blob (record `+0x33`, length at `+0x04`) byte for byte, on the evidence that the shared paint and customisation tables match. In SRTT the garage then crashed when browsing reached a converted vehicle:
- CRIMINAL (`truck_4dr_pickup07`, index 61) crashed. SRTTR's `truck_4dr_pickup07_cust.xtbl` has an extra `Junk/Clutter` slot (`speaker`, `park_engine`) and an extra `Jimmy` variant. After a shared prefix, the converted blobs look like the native ones shifted by one bit. Replacing the three blobs with native SRTT blobs of the same look variant (`+0x10`) stopped that crash.
- SOLAR (`car_4dr_compact01`, index 66) then crashed. Its cust table, variants and blob header (`+4..+8`) match in both editions. The owner's native SRTT save has a Solar whose blob differs from the converted one only in bits at blob `+0x13` and near the end. So per-vehicle table differences alone don't explain the crash.
- Clearing a blob to length 0 on a `Fully_Customizable` record (`+0x0e`) is not a valid fallback. It still crashed, and native saves have empty blobs only on non-customisable vehicles.

Record fields learned on the way: `+0x0e` u16 is the base variant index, and `+0x10` u16 is the look variant index, both into the vehicle's `<Variants>` list in file order.

**Result (2026-11-29, Steps 1–4):** see [`docs/re/vehicle-customisation.md`](../../re/vehicle-customisation.md). The per-vehicle table is the compiled `<vehicle>.cvtf_pc`, not the XML. The crashing SOLAR is `car_4dr_compact01_yrn` (dlc1), whose SRTTR table adds an `Exhaust` slot, not `car_4dr_compact01`. The interface takes the vehicle info-slot index instead of a name, because `vehcust.json` holds numbers only.

**Files:**
- Create: `sr3save/vehcust.py`, `docs/re/vehicle-customisation.md`
- Modify: `sr3save/convert.py` (`_garage`), `sr3save/tables.py` (per-vehicle cust and variant tables, from `misc_tables` and the DLC packfiles), `tools/build_ids.py` and `sr3save/layouts/ids.json` if the codec needs name tables
- Test: `tests/test_vehcust.py`, `tests/test_convert.py`

**Interfaces:**
- Produces: `vehcust.decode(edition: str, vehicle: str, blob: bytes) -> list[Field]` and `vehcust.encode(edition, vehicle, fields) -> bytes`, with `decode` then `encode` exact for every blob in every fixture slot of both editions. Each `Field` names what it selects (slot and component, paint, finish, other) by table name, not by index.
- Produces: `_garage` translates each blob SRTTR → SRTT through the codec. A component, paint or variant that SRTT lacks becomes an `unmapped_id` diagnostic, and the field gets the SRTT default. The blob is never copied raw.

- [x] **Step 1:** Reverse engineer the blob reader and writer in both exes. Start from the SRTT garage loader (`0xb95990` → `0x5f6760`) and the matching SRTTR routines. Find the bit order, the field list, how each field width is derived (constant, table count, or count in the blob header), and what the header bytes `+0..+8` mean (`0bb0550a`, then two repeated pairs such as `0a02 0a02`). Write `docs/re/vehicle-customisation.md`.
- [x] **Step 2: Write failing tests.** `test_blob_roundtrip_all_fixtures`: decode/encode is exact for every garage blob in every fixture and capture slot of both editions. `test_criminal_translation`: the owner's three SRTTR CRIMINAL blobs translate to blobs that decode under SRTT's table, with every component name in `truck_4dr_pickup07_cust.xtbl` (SRTT). `test_solar_translation`: the same for SOLAR, explaining the bits that differ from the native blob. `test_garage_never_copies_raw`: for each converted vehicle, the output blob equals `encode("srtt", …)` of the translated fields.
- [x] **Step 3:** Run `python3 -B -m unittest tests.test_vehcust tests.test_convert -v`. Expected: FAIL.
- [x] **Step 4:** Implement. Run the full suite. Expected: all PASS. Decode every converted blob of the holding set with the SRTT tables, and every index must be in range.
- [x] **Step 5:** Commit `Add vehicle customisation codec and translate garage blobs`. Then resume Task 11 from the garage check with one owner session that scrolls through the whole garage and retrieves one CRIMINAL and one SOLAR.

**Result (2026-11-29, Step 5):** commit `84e1680`. A fresh convert of the holding set was installed in the GOG folder (capture `srtt/22-converted-vehcust-installed`, with `21` holding the previous test set 20). In SRTT the owner scrolled through the whole garage and retrieved a CRIMINAL and the dlc1 SOLAR (`car_4dr_compact01_yrn`). Nothing crashed, and both came out as the right variants (Morningstar, Genki). The owner didn't save, and capture `23-after-garage-test` matches `22` byte for byte.

### Task 11: In-game qualification in SRTT (owner session)

Partly done on 2026-11-28/29. The converted slots load. Wardrobe and weapon cache match SRTTR. The phone book has every SRTTR homie, plus Zombie horde. The garage crash led to Task 10a. Results so far are in `HANDOFF.md`. Captures `srtt/11`–`20` hold every state.

**Files:**
- Create: `docs/evidence/2026-MM-DD-qualification.md`
- Modify: `docs/superpowers/plans/2026-11-20-srttr-to-srtt.md` (tick steps 2–8 as satisfied, or list what's outstanding)

- [x] **Step 1:** Back up the GOG save folder with `python3 tools/capture.py srtt pre-qualification`. Then convert the owner's holding set into a scratch folder and copy it into the GOG save folder.
- [x] **Step 2:** Owner session, one request at a time: load each converted slot, and report the load menu text, cash, the mission shown and any error. Then for the latest slot: check the wardrobe, retrieve one garage vehicle, check phone missions, save to a new slot, quit fully, relaunch and load that new save.
- [x] **Step 3:** Capture after the native save, and run `tools/sr3.py inspect` and `tools/savediff.py` between the converted slot and the game-rewritten one. Every changed section must be explained as volatile (the baseline doc) or caused by the session's actions.
- [x] **Step 4:** Write the qualification doc with the spec's state coverage matrix rows marked verified, not applicable, or outstanding with the exact field. Commit `Record SRTT in-game qualification of converted saves`.

**Result (2026-11-29):** [`docs/evidence/2026-11-29-qualification.md`](../../evidence/2026-11-29-qualification.md). Load, garage, phone missions, saving to a new slot and reloading after a relaunch all pass. Every byte SRTT changed on re-save is explained. Outstanding items are listed at the end of that doc.

### Task 12: Restore the owner's SRTTR campaign

- [x] **Step 1:** With both games closed, delete the test files in `~/.local/share/Steam/userdata/<steam-id>/978300/remote/`, then copy in the files from `examples/local-backup/srttr-real-holding-2026-11-28/`.
- [x] **Step 2:** Check: the SHA-256 of every restored file matches `srttr/01-installed` in `docs/evidence/2026-11-28-save-baseline.md`.
- [x] **Step 3:** Tell the owner they may turn Steam Cloud back on. Update `HANDOFF.md` and the `local-game-installs` memory. Commit `Restore SRTTR campaign and update handoff`.

**Result (2026-11-29):** `remote/` was captured as `srttr/11-before-restore`, then replaced with the holding files. All six files are byte-identical to the holding folder, and their SHA-256 values match `srttr/01-installed`.
