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
| `outfit` | `0x8f70` +`0x12c` | `0x8f70` +`0x158` | Different outfit serializer (SRTT `0x821bc0`, SRTTR `0x1403d06c0`). Count byte at `+0x128` versus `+0x150`. |
| `saved_outfits` | `0x909c` +`0x2284` | `0x90c8` +`0x2504` | SRTT `0x823110`, SRTTR `0x1403d04b0`. Count u32 at the last 4 bytes in both (`0xb31c` / `0xb5c8`). The record format is to be decoded in Task 7. |
| `garage` | `0xb760` +`0x4288` | `0xba0c` +`0x428c` | Same 152 × `0x70` records after a u32 count. The respray changed record bytes `+0x49` and `+0x6c` identically in both editions. SRTTR has one extra u32 after the array (`0xfc90`), which its garage routine `0x1402a9d70` takes as an extra first argument. |
| `wardrobe_alt` | `0x11d88` +`0x4008` | `0x12038` +`0x400c` | The same owned-item list with flag 1. SRTTR inserts a u32 at `+0x4` (`0x1203c`, zero in all 52 SRTTR slots) before the count. |
| `h28_state` | `0x15d90` +`0x2e40` | `0x16044` +`0x30f4` | Second outfit and saved-outfit set (flag 1). SRTTR adds 8-byte records with a count at `0x169c8`. |
| `h29_b96190` | `0x19ac8` +`0xe20` | `0x1a030` +`0x8b8` | SRTTR copies the same `0xe20` bytes, but from `0x1a030`, which overruns the buffer. Only `0x8b8` bytes reach the file. All zero in every fixture of both editions. |

- **shifted**: the 14 other sections after `outfit` keep their size and handler. They move by `+0x2ac` (`h18`, `h17`, between the outfit growth and the garage), `+0x2b0` (after the garage's extra u32), and `+0x568` (`dlc_packs`, `h28_flags`, `garage_alt`, after `h28_state`). Inside each, the field offsets relative to the section start are the same in both builds.

## Wardrobe semantics, open question

h01 and h28 call the same wardrobe, outfit and saved-outfit routines, with flag 0 and flag 1 respectively. The 2026-11-28 purchases went to the flag-0 list in SRTT (`wardrobe`, record at `0x51d0`), but to the flag-1 list in SRTTR (`wardrobe_alt`, count 56 → 57, record at `0x12204`). Counts in the fixtures:

| | `wardrobe` | `wardrobe_alt` | `garage` | `garage_alt` |
|---|---|---|---|---|
| SRTT (20 slots) | 57–125 | 0–54 | 14–47 | 0–12 |
| SRTTR (52 slots) | 7–72 | 20–183 | 7–54 | 4–12 |

Task 7 has to establish what the flag selects, for example the player's own data versus a co-op or alternate set, and which SRTTR list maps to which SRTT list. It must not assume they map by name. Reading the flag inside `0x822c30` / `0x1403ce060` should settle it.

## Content IDs (for Task 9)

The CRC primitive also has a pointer-free form, SRTT `0xda28a0`. Item IDs such as `0xff02b6bc` may be name hashes. Task 9 checks that against the table loaders.
