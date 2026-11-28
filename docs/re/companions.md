# Companion files: save directory and profile

Builds: SRTT GOG changelist 985785 (`SaintsRowTheThird_DX11.exe`), SRTTR Steam build 7026541 (`SRTTR.exe`). Code: [`sr3save/directory.py`](../../sr3save/directory.py). Tests: [`tests/test_companions.py`](../../tests/test_companions.py).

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

Not yet decoded. What's known:

- Both writers (SRTT `0x704d30` → `0x704cc0`; SRTTR `0x1402dff70`) copy an in-memory struct as it is: SRTT `0x4248` = 16,968 bytes, SRTTR `0x4228` = 16,936 bytes. There is no field serializer to read the layout from, so the layout has to come from the code that uses the struct.
- Before the copy, each writer refreshes a block at a pointer the struct holds. It stores a version (SRTT `0x10`, SRTTR `0x11`), 25 u32 from one source (`0x840190` / `0x1404025a0`) and two values taken from the live session or a fallback. The file's own first word is not that version.
- SRTTR fixtures from older Remastered builds are 16,920 bytes, and build 7026541 loads and writes 16,936 (`0x1402dfdf0` reads `0x4228`). Whether it accepts the shorter file, and how it extends it, is still open.
