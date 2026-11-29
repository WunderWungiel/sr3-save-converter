# Slot layout crosswalk: SRTT ↔ SRTTR

Data: [`sr3save/layouts/srtt.json`](../../sr3save/layouts/srtt.json), [`srttr.json`](../../sr3save/layouts/srttr.json), [`crosswalk.json`](../../sr3save/layouts/crosswalk.json). Tests: [`tests/test_layout.py`](../../tests/test_layout.py).

## How the two serializers line up

Both games build a slot by walking a 32-entry section handler table: SRTT `0x118f268` (20-byte entries), SRTTR `0x140dd1aa0` (40-byte entries). The two tables have **the same order and the same minimum load versions** entry for entry, so handler *N* in one edition is handler *N* in the other. Each handler writes at fixed offsets into a zeroed 0x1aa00-byte buffer. Sections are matched by handler index and by the routines they call (for example both wardrobes call the same owned-item list routine with capacity 0x800).

Each loader accepts only its own version word: SRTT `0xb96270` requires 94, SRTTR `0x1402a9e80` requires 101. That's why neither game lists or loads the other's slots unchanged.

## Relations

All 46 sections exist in both editions. None are `srtt_only` or `srttr_only` at section level.

- **identical, `0x0`–`0x8f70`**: header through wardrobe (26 sections). Every handler offset in this range is the same in both builds. Where the decompiler output differs, the x64 build inlines a copy as separate stores, e.g. the timers at `0x3ff0` and the h13 arrays at `0x49a0`. h09's records are at `0x4e68` with stride `0x18` in both.
- **reformatted**:

| Section | SRTT | SRTTR | Difference (from the writers) |
|---|---|---|---|
| `outfit` | `0x8f70` +`0x12c` | `0x8f70` +`0x158` | A list of u32 IDs and a u8 count after it. Capacity 74 in SRTT (`0x821bc0`) and 84 in SRTTR (`0x1403d06c0`). Padding is 3 or 7 bytes. |
| `saved_outfits` | `0x909c` +`0x2284` | `0x90c8` +`0x2504` | 32 saved outfits, then a u32 count. The stride is `0x114` (SRTT `0x823110`) or `0x128` (SRTTR `0x1403d04b0`). Only the header block inside each record differs. |
| `garage` | `0xb760` +`0x4288` | `0xba0c` +`0x428c` | The 152 × `0x70` records are byte-identical. After them both write a u32 counter (SRTT `0xf9e4`, SRTTR `0xfc90`), always at least the record count. SRTT passes its address in a register that Ghidra hides. SRTTR adds 4 bytes of padding, zero in all 52 slots. |
| `wardrobe_alt` | `0x11d88` +`0x4008` | `0x12038` +`0x400c` | The same owned-item list, with flag 1. It starts with the h28 sub-version u32 (9 in both, written by h29). SRTTR inserts a u32 before the count (`0x1203c`, zero in all 52 slots, and no writer found in h28 or h29). |
| `h28_state` | `0x15d90` +`0x2e40` | `0x16044` +`0x30f4` | The flag-1 copies of `outfit` and `saved_outfits`, with the same capacity and stride differences as the h01 ones. Everything else matches the SRTT layout shifted by `0x2b4`. That includes the 16 × 8-byte status records with their count after them (SRTT `0xb96ab0`, count `0x16714`; SRTTR count `0x169c8`), which Task 5 wrongly listed as SRTTR-only. SRTTR adds 4 bytes of padding before the saved outfits and 8 after the 7-pair table. |
| `h29_b96190` | `0x19ac8` +`0xe20` | `0x1a030` +`0x8b8` | SRTTR copies the same `0xe20` bytes, but from `0x1a030`, which overruns the buffer. Only `0x8b8` bytes reach the file. All zero in every fixture of both editions. |

- **shifted**: the 14 other sections after `outfit` keep their size and handler. They move by `+0x2ac` (`h18`, `h17`, between the outfit growth and the garage), `+0x2b0` (after the garage's extra u32), and `+0x568` (`dlc_packs`, `h28_flags`, `garage_alt`, after `h28_state`). Inside each, the field offsets relative to the section start are the same in both builds.

## Base and other lists (resolved in Task 7)

h01 and h28 call the same wardrobe, outfit-ID, saved-outfit and garage routines with flag 0 and flag 1. The flag does not mean "player" versus "alternate". It sorts entries by where the game's definition lives:

- **Owned items** (`0x822c30` / `0x1403ce060`): flag 0 takes items whose definition pointer lies inside the static item table (SRTT `0x56e2f48`, stride `0x7c`). Flag 1 takes the rest: items with no definition, or with one loaded later, such as DLC.
- **Outfit IDs** and **saved outfits**: the same test, against the same table. When the flag-0 list is full, later entries spill into the flag-1 list.
- **Garage**: flag 1 takes vehicles whose u16 at record `+0x0c` is above `0x67`. In all 72 slots, every `garage` record is ≤ `0x67` and every `garage_alt` record is above it.

On load, the two halves are combined. h01's loader (`0xb96bf0`) clears the owned-item collection and adds the flag-0 list. h28's loader (`0xb99dc0`) then appends the flag-1 list when its sub-version is not 0. **The split therefore doesn't matter to the game, only the union does.** The editions draw the line in different places: SRTTR's purchase went to flag 1, and SRTTR's flag-1 owned list holds 20–183 items against SRTT's 0–54. So a converter should combine each pair, remap the IDs, and split again by the SRTT rule. For owned items and outfits, putting everything in the flag-0 list is safe up to its capacity. The garage needs the `0x67` test.

## Record formats

All are little-endian. The 8-byte records are written by a bit writer that is LSB first and copies whole bytes in memory order (`0x8800f0`). So the first u32 is the ID as a little-endian integer. The evidence doc's `ff02b6bc` is the byte sequence, and the ID is `0xbcb602ff`.

- **Owned item**, 8 bytes, the same in both builds (`0x822810` / `0x1403d23d0`). Bits 0–31: item ID. Bits 32–55: three 8-bit variant indices, `0xff` for none. Bits 56–59: a 4-bit field, always 0 in the fixtures. Bit 60: a flag, from item byte `+9` in SRTT or `+0x11` in SRTTR. Bits 61–63: zero.
- **Outfit piece**, 8 bytes, the same in both (`0x822d30` / `0x1403d2180`). The ID and three variant indices, then a zero byte.
- **Saved outfit**:

| Field | SRTT `+` | SRTTR `+` |
|---|---|---|
| Name, UTF-16, 16 units, NUL-padded | `0x00` | `0x00` |
| 19 outfit pieces | `0x20` | `0x20` |
| Piece count u32 | `0xb8` | `0xb8` |
| `unk` u32 | `0xbc` | `0xc0` |
| Self-pointer | `0xc0` (4 bytes) | `0xc8` (8 bytes, 8-aligned) |
| Flag | `0xc4` u16, followed by 2 bytes of struct padding that keep stale bytes | `0xd0` u32, followed by a zero u32 |
| 19 dye u32, one per piece | `0xc8` | `0xd8` |
| Padding | none (ends at `0x114`) | `0xbc`, `0xc4`, `0x124` |

The loader (`0x8232a0` → `0x820a40`) sets `unk` to 0 and overwrites the self-pointer with a pointer into the new outfit. Neither field carries anything between sessions. A converter writes 0 for both. Writer residue: when an outfit fails the flag test partway through, the pieces already written stay in the next free record. Thirteen SRTTR slots have such bytes after a count of 0.

- **Garage vehicle**, `0x70` bytes, the same in both. `+0x00` u32 object ID. `+0x04` u32 customisation length. `+0x08` u32. `+0x0c` u16 vehicle index (the `0x67` split). `+0x0e` u16. `+0x10` u16. `+0x12` u8. `+0x13` 32 appearance bytes. `+0x33` customisation blob, up to 57 bytes (54 is the largest seen), zero after its length. `+0x6c` u8 flags, where bit `0x10` is set after a matte respray. `+0x6d` 3 zero bytes. The respray colours fall in the blob: `+0x49` = blob `+0x16`.

Codecs: [`sr3save/records.py`](../../sr3save/records.py). Tests: [`tests/test_records.py`](../../tests/test_records.py).

## Content IDs

Data: [`sr3save/layouts/ids.json`](../../sr3save/layouts/ids.json), built by [`tools/build_ids.py`](../../tools/build_ids.py) from both installs through [`sr3save/tables.py`](../../sr3save/tables.py) and [`sr3save/vpp.py`](../../sr3save/vpp.py). It holds numeric `[srtt_id, srttr_id]` pairs only, with `null` where one edition lacks the content.

**Name hashes.** SRTT `0xda2a90` runs the slot CRC primitive (seed 0, no final inversion) over a string, passing each byte through `tolower`. The item-table loader (`0x8285f0`) stores that hash of each `<Name>` at item definition `+0x0c` (table `0x56e2f48`, stride `0x7c`). The owned-item writer (`0x822810`) and the saved-outfit writer (`0x823110`) write that word. Matching against the tables confirms the same derivation for:

| Slot field | Hashed table key | Coverage in the fixtures |
|---|---|---|
| Owned items (`wardrobe`, `wardrobe_alt`) and saved-outfit pieces | `<Name>` of `customization_items.xtbl` and `dlcN_customization_items.xtbl` | All 208 SRTT IDs and 312 of 313 SRTTR IDs |
| Outfit IDs (`outfit`, `h28_state`) | `<Name>` of `customization_outfits.xtbl` and `dlcN_customization_outfits.xtbl` | All 24 and all 39 |
| Cheats, header `0xcc` count, IDs from `0xd0` (h14, SRTT `0xb95af0`) | `<UnlockString>` of `cheats.xtbl`, capacity 200 (`0x6fa890`) | All 13 and all 96 |

So a name that exists in both games has the same ID in both. The two editions define the same 97 cheats, the same 84 outfits, and the same items except `hat_m_dallas`. That hat exists only in SRTTR's `dlc4.vpp_pc`. SRTTR's `misc_tables.vpp_pc` also carries a `dlc4_customization_items.xtbl` that differs from the one in `dlc4.vpp_pc`, so `tables.py` reads names from every copy of a table.

The SRTT writers file content by where it's defined. Owned items and outfit IDs whose names are in the base `misc_tables` table go in the flag-0 list. Names from a DLC table go in flag 1. This held for every SRTT fixture: 1,674 base items in `wardrobe`, 836 DLC items in `wardrobe_alt`, and the same for outfit IDs. A saved outfit goes to flag 1 when any of its pieces lies past the base-table boundary `0x56e2f0c` (`0x823110`). `ids.json` therefore splits items and outfits into `item`/`item_dlc` and `outfit`/`outfit_dlc` by SRTT's definition.

**Only `<Table>` records count.** Every xtbl also carries `<TableTemplates>` and `<TableDescription>` blocks, which hold sample records the games never load. Until 2026-11-29, `tables.py` read those as well. That added 54 cheat strings such as `#1200`, 13 SRTT items and 22 SRTTR items that neither game defines. It now reads only the `<Table>` blocks. Of the IDs the converter used, only these phantom entries left `ids.json`. The owner's holding set converts to the same bytes as before.

**Unlockables.** The base half of the unlockables table is a list at slot `0x4428`, the start of `player_stats`. The DLC half is at `0x15d90`, the start of `h28_state`. Each half holds 350 u32 name hashes of the unlockable `<Name>`, ends at the first zero, and is followed by three bitsets of `0x2c` bytes with the same indexing. SRTT `0x71c980` writes them, as does SRTTR's writer with the same layout. Bit 0 is set when the entry's `+0xf0` or `+0x10d` byte is set, bit 1 for `+0xf1` or `+0x10d`, and bit 2 for `+0xf2`. The writer saves every entry of the live table, in table order. Base entries come from `unlockables.xtbl` (`0x71e870` → `0x71dba0`), and the DLC half from the `patch_unlockables.xtbl` and `dlcN_unlockables.xtbl` tables (`0x71dcf0`). The live table is therefore exactly the `<Table>` records. The `Clothing_STAG`, `Clothing_NG` and `Clothing_Police` entries in SRTT's `unlockables.xtbl` sit in its templates, so SRTT has no such unlockables. `ids.json` `unlockable` lists both editions' sets. Each one equals the list in every native slot from that install: 24 SRTT slots with `dlc1`–`dlc3` (374 entries) and the owner's 4 SRTTR slots (356 entries). SRTT matches entries by hash across both halves on load. It moves SRTTR's dlc4 copies of base unlockables, such as `M16_Clothing_Avatar`, to the base half with their flags, and drops any hash it lacks. So the converter carries both lists over unchanged. It reports each entry with any flag set that SRTT has no unlockable for as `srttr_only`. In the owner's campaign, those are `DLC_dallas` and the three `Clothing_*` entries, all from dlc4.

**Vehicles.** The garage record's u16 at `+0x0c` is the vehicle info-slot index, which the loader passes to the garage list unchanged (`0xb95990` → `0x5f6760`). The base table's vehicles whose `<Framework>` is absent or `main` take 0, 1, 2, … in file order (`0xacd730` → `0xacd530`). For each DLC pack, `0xacd980` reads `<Info_Slot_Index>` from the first vehicle of `dlcN_vehicles.xtbl` whose `<Framework>` is that pack. It then numbers that pack's vehicles consecutively from there. SRTTR `0x14071db10` → `0x140727490` does the same. SRTTR's `vehicles.xtbl` also lists the 17 DLC vehicles with their frameworks and interleaves dlc3 with dlc2, but the framework filter puts them back in pack order. Both editions give 0–103 for the base vehicles, 104–110 for dlc1, 111–118 for dlc2 and 119–120 for dlc3. That matches the fixtures, where both editions own the same DLC indices. All 121 pairs are identities.

**Paint and customisation.** `vehicle_cust_color_pool.xtbl` has the same 694 paints in the same order in both editions. Only their shader values differ. `custvehiclecolors`, `custvehiclecolorslots`, `custvehiclecomponents`, `custvehiclepaints`, `custvehicleslots`, `custvehicleother`, `vehicle_cust_color_sets`, `vehicle_cust_slots` and `vehicle_cust_template` are identical apart from whitespace. So the garage customisation blob is copied byte for byte. **Superseded 2026-11-29:** copying crashed SRTT's garage (CRIMINAL, then SOLAR). The blob is a bit stream read against the vehicle's compiled `<vehicle>.cvtf_pc` table, and 19 vehicles' tables differ between editions. The converter now decodes and re-encodes each blob. See [vehicle-customisation.md](vehicle-customisation.md). `convert.content_ids()` refuses an `ids.json` whose paint indices differ.

## Packfiles

Both games read packfile version 6 (magic `0x51890ace`), laid out for each build's word size. See the docstring of [`sr3save/vpp.py`](../../sr3save/vpp.py). SRTT: 0x800-byte blocks, 32-bit header fields and 24-byte entries, and one zlib stream per file that ends at a flush point with no final block. SRTTR: 0x1000-byte blocks, 64-bit fields and 48-byte entries, and LZ4 blocks behind a 16-byte `0x0feedbee`/`0x00badbee` chunk header. Every entry of both `misc_tables.vpp_pc` files unpacks to its directory size.

## Slot conversion

[`sr3save/convert.py`](../../sr3save/convert.py) copies the `identical` and `shifted` sections and converts the others through the codecs. It merges each flag-0/flag-1 pair, remaps the IDs and splits the result again by the SRTT rules above, with flag-0 overflow spilling into flag 1. In the header it:

- Writes version 94, 1 and build `0xf0f6e` at `0x08`–`0x13`, as `0xb992e0` does.
- Remaps the cheat list.
- Masks the 32-byte package bitset at `0xa4`. That bitset is written from the loaded packages (`0x481e30`), and the loader only stores it for a package check (`0xbbfc00`, `0xbc0320`). So the converter keeps only bits the GOG build writes: the union over all GOG captures and GOG-loaded fixtures.

SRTTR-only header fields of the codecs must be zero. Self-pointers and writer slack are not data. A copied section is also scanned for aligned words that are IDs only SRTTR defines.

`dlc_packs` is copied unchanged. Both editions list the same 21 package records, in a different order, and with a flags byte that differs in bit `0x10` (`0x55` against `0x45`). Task 11 checks that SRTT accepts the copied form.

**Remaining diagnostics on the owner's holding slots.** Each of the four slots gives exactly one: `unmapped_id` in `wardrobe_alt` at `0x12044`, owned item `0xc1dec751` (`hat_m_dallas`). That item exists only in Remastered's `dlc4.vpp_pc`, and SRTT has no definition for it. The same diagnostic comes up in 18 of the 52 SRTTR fixtures, and nothing else does.
