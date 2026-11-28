# Companion files: save directory and profile

Builds: SRTT GOG changelist 985785 (`SaintsRowTheThird_DX11.exe`), SRTTR Steam build 7026541 (`SRTTR.exe`). Code: [`sr3save/directory.py`](../../sr3save/directory.py), [`sr3save/profile.py`](../../sr3save/profile.py). Tests: [`tests/test_companions.py`](../../tests/test_companions.py).

## Directory `savedir.sr3d_pc`

| Offset | Field |
|---|---|
| `0x00` | CRC-32 of `[0x08, end)` ([integrity.md](integrity.md)) |
| `0x04` | Number of used entries. SRTT's reader `0xb952b0` rejects a directory whose count disagrees. |
| `0x08` | One 25-byte entry per slot: 24 in SRTT (608 bytes), 40 in SRTTR (1,008 bytes) |

The writers (SRTT `0xb95360`, SRTTR `0x1402aaf70`) zero every unused entry. An SRTT directory can't list slots 24–39, so a converter must renumber or drop SRTTR slots above 23.

### Entry

Byte 0 is the used flag. Bytes 1–24 are a bit stream written by SRTT `0xb942f0` and SRTTR `0x1402a3920`, which write the same fields in the same order.

The stream (SRTT `0x8800f0`, `0x880020`, `0x4d3360`) has two cursors. The whole bytes of a value are copied to the next fresh byte. The leftover bits go LSB first into the current partial byte, and a new partial byte is taken from the fresh-byte cursor only when the current one is full. So a field of 8 or more bits can land after bits written later. Read as a plain LSB-first stream, the cash comes out 16 times too large.

Fields in write order, with widths in bits and where the summary builder takes them from (SRTT `0xb98bb0`, SRTTR `0x1402a87a0`, called just after the slot is built):

| Field | Bits | Source |
|---|---|---|
| `reserved` | 6 | Always 0 |
| `missions_completed` | 7 | Live: missions of type 0 or 3 whose state has bit `0x4` or `0x8` (`0x6cf900`) |
| `progress_done` | 9 | Records with bit 0 set among the 16-byte records at h22 `+0x10` |
| `live_0c` | 5 | Live: entries of a global table without flag `0x40` that fail `0x84c370` |
| `minutes_played` | 17 | `slot[0xa0]` seconds, as float32 / 60, truncated. Both builds truncate: SRTT through MSVC's x87 `(int)` cast, SRTTR through `cvttss2si`. |
| `difficulty` | 2 | `slot[0x2b64]` |
| `flag_c8` | 1 | `slot[0xc8]` byte |
| `autosave` | 1 | Caller argument. Set in every slot 00 entry. |
| `percent` | 7 | `slot[0x88]` |
| `version` | 8 | `slot[0x08]`: 94 or 101 |
| `mission` | 7 | The global the header writer also stores at `slot[0x84]` |
| `unk_3c` | 5 | Always 0 |
| `month`, `day`, `year` | 4, 5, 7 | `"%02d.%02d.%02d"` from the UTF-16 text at `slot[0x72]` |
| `hour`, `minute`, `second` | 5, 6, 6 | `"%02d:%02d:%02d"` from the UTF-16 text at `slot[0x60]` |
| `cash_dollars` | 32 | `slot[0x4a70] / 100`, signed integer division |
| `level` | 6 | `slot[0x4420]` |
| `progress_total` | 9 | `u32` at h22 `+0x00` (SRTT `0x113b8`, SRTTR `0x11668`) |
| `stat_441c` | 32, whole bytes | `slot[0x441c]` |

`entry_for_slot` rebuilds every field from the slot except the two live ones. Those come from another entry, `base`. When converting, that's the source edition's entry for the same campaign state. Given the native entry as `base`, it reproduces all 61 native entries that have their slot alongside them in the fixtures, including the time fields.

## Profile `sr3DEF_PROFILE`

Both writers copy the in-memory profile struct as it is (SRTT `0x704d30` → `0x704cc0`, struct at `0x4906e48`; SRTTR `0x1402dff70` → `0x1402df160`, struct at `0x1415af3f0`). The file has no integrity word ([integrity.md](integrity.md)). Its layout comes from the code that uses the struct. The two editions agree up to `0x3008`, where 64-bit pointers move SRTTR's later fields by 8 bytes.

| SRTT | SRTTR | Field | Users |
|---|---|---|---|
| `0x0000` | `0x0000` | Two 4 KB pages of tracked stats | Writer `0x70fef0`, reader `0x710aa0` |
| `0x2000` | `0x2000` | Stats block, `stats_block_size` bytes of a `0x1000` region | Below |
| `0x3000` | `0x3000` | Used length of each stats page, u32 ×2 | Stats writer and reader |
| `0x3008` | `0x3008` | `stats_block_size`: `0x400` (SRTT) or `0x148` (SRTTR). SRTTR pads it to 8 bytes. | `0x704d30`, `0x1402dff70` |
| `0x300c` | `0x3010` | `stats_block_ptr`: the writer's buffer address + `0x2000` | Runtime value, see below |
| `0x3010` | `0x3018` | `saved_time`, u64. Zero in every fixture. | SRTT `0x704860`, SRTTR `_time64` |
| `0x3018` | `0x3020` | `loaded`, `save_pending`, `refresh_stats` and one pad byte | Overwritten on load |
| `0x301c` | `0x3024` | Bindings version 5, key-binding count, pad-binding count | SRTT `0x7cd5b0`, `0x705360`; SRTTR `0x1402df510` |
| `0x3028` | `0x3030` | Key bindings, 20 bytes each: 164 (SRTT), 162 (SRTTR 7026541) or 161 (older SRTTR) | Same |
| `0x3cf8` | `0x3cd8` (`0x3cc8`) | Pad bindings, 40 bytes each, 34 | Same |

### Tracked stats: the profile's progress

The stats pages hold one length-prefixed record (a u8 length, then the bytes) for each tracked stat that `0x7129d0` loads from `stats.xtbl`, with types such as `integer`, `money`, `time`, `distance`, `percent` and `complex`. `0x712660` builds the achievements from `achievements.xtbl` on top of these stats. The writer starts a new page when a record would end past `0xfff`. The reader checks that it read exactly as many records as the table has. If it didn't, it resets the stats to their defaults (`0x710090`) and flags the profile.

In every fixture from both editions, the 179 records have the same length sequence and fit in page 0 (891 bytes). `progress_fields` is `{"tracked_stats"}`: these records are profile-wide counters, such as money earned and distance driven, that achievements are measured against. The names of the stats are in `stats.xtbl` inside the game's packfiles. They aren't needed to copy the records by index, because the counts and shapes match.

### Stats block

The loaders (SRTT `0x705090`, SRTTR `0x1402e0300`) reset the block with a "DAMAGED GAMER PROFILE STATS" message when its version is wrong. SRTTR also migrates versions `0xf` and `0x10`. Fields:

| Field | SRTT (v`0x10`) | SRTTR (v`0x11`) | Source |
|---|---|---|---|
| `game_options` | `+0x04`, 100 bytes | `+0xc0`, 132 bytes | Options object, version 5 (SRTT `0x840190`, applied by `0x840380`: flags, camera, audio and similar settings) |
| `coop_a`, `coop_b` | `+0x68`, `+0x6c` | `+0x10`, `+0x14` | Two co-op settings (SRTT `0x7017b0`/`0x7017a0`, also used by `0x703080` with `friendly_fire` and similar). The editions are paired by setter order. |
| `unidentified_a8` | `+0x124`, `0xa8` | `+0x18`, `0xa8` | SRTT `0x6e33f0` from `0x48fb220`, SRTTR `0x140262920` |
| `srtt_online` | `+0x70`, `0xb4` | — | `0xbd9e90` from `0x5e51d48`, the original's online-service block. Zero in every fixture, and not carried over. |
| `srtt_flag_1cc` | `+0x1cc` | — | Cleared by `0x704c60` |
| `srttr_word_08` | — | `+0x08`, u64 | Always `0x141` (`0x1402df220`) |
| `<edition>_block_tail` | `+0x1cd..0x400` | `+0x144..0x148` | Zero in every fixture |

### Runtime values

`stats_block_ptr` is not a file offset. The writer copies the struct into a pool buffer, and `0x704c60`/`0x1402df220` point it at that buffer plus `0x2000`. On load, SRTT `0x705410` and SRTTR `0x1402df2e0` first build a default struct on the stack and copy the file over it. Then they overwrite the pointer with the stack buffer's own `+0x2000` and set the three flags (1, 0, 0). So a writer can store any value there. The codec keeps it for a byte-identical round trip.

### Key bindings and the 16-byte difference

A key binding is five i32: `action` (its index, 0 to capacity − 1, normally in order), two inputs below `0x100`, and two modifiers that are −1 or below 7 (SRTT `0x5bb7b0`). A pad binding is 40 bytes (`0x5bb8b0`). The codec keeps pad bindings raw. SRTT applies the table only when the version is 5 and the counts are exactly 164 and 34 (`0x705360`). SRTTR requires 162 and 34 (`0x1402df510`). Otherwise the game's default bindings stay.

The 16,920-byte profiles from older Remastered builds have room for 161 key bindings instead of 162. That's 20 bytes less. SRTTR then pads 4 bytes to reach the 8-byte alignment of the pad-binding table (`0x3cc4` → `0x3cc8`), so the net difference is 16 bytes. Everything before `0x3028` is at the same offset in both sizes.

Build 7026541 accepts the shorter file. Its load task `0x1402e08d0` reads any file of at most `0x4228` bytes, and `0x1402df2e0` copies `0x4228` bytes over the default struct. The stats pages, the stats block and the header load normally. The binding counts (161) fail the check, so default bindings apply, and the next save writes the 16,936-byte layout.

For conversion, the tracked stats carry over by index. The options and bindings are per-edition settings. SRTT ignores bindings with other counts, and SRTT and SRTTR action numbers aren't mapped, so a converted profile should take its settings from SRTT defaults or a native SRTT profile (Task 10).

## Converting a set (`convert_set`, Task 10)

- **Directory.** Each converted slot gets the entry `entry_for_slot` builds from the converted bytes, with the source SRTTR entry as `base` for the two live fields. If the source has no directory, or no entry for a slot (the owner's real directory lists slots 0–2 but not the existing slot 03), the live fields are 0 and a `missing_companion` diagnostic says so. A used source entry whose slot file is missing gives `dangling_entry`. SRTTR slots 24–39 don't fit the 24-entry SRTT directory. They are reported as `capacity` and not converted, so pick them with `--slot` after renumbering if you need them.
- **Profile.** Only `progress_fields` (the 179 tracked stats) and the saved time come from the source. The two co-op settings are copied too, since they pair by setter order. The game options keep version 0, and SRTT applies options only at version 5 (`0x8401b0`, called from `0x705090`), so its defaults stay. The binding tables are empty, so SRTT's default bindings apply (`0x705360`). `unidentified_a8` is written as zero. A nonzero source value gives an `unresolved_section` diagnostic, because SRTT copies it raw into `0x48fb220` (`0x6e33d0`) and its meaning isn't known.
- Input names are matched ignoring case. Output names are `sr3save_NN.sr3s_pc`, `savedir.sr3d_pc` and lowercase `sr3def_profile`.
