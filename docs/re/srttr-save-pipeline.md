# SRTTR save pipeline (Remastered PC, Steam)

Build: Steam app 978300, build 7026541, `SRTTR.exe` (x64, image base `0x140000000`, PE timestamp 1626244596). Addresses are as Ghidra 12.2 shows them after auto-analysis (`tools/re.sh srttr …`, which needs a heap of about 8 GB or more). The `.bind` section is a Steam DRM stub; `.text` is not encrypted. The build leaves source paths in assert strings, e.g. `c:\sources\kmsrtttfp\sr3\src\game\gamesave\gamesave_steam.cpp`.

Steam Remote Storage is reached through `SteamInternal_ContextInit(&PTR_FUN_141170b80)` vtable calls: `+0x08` read, `+0x68` exists, `+0x78` size. The write slot is used with (name, buffer, length).

## Functions

| Item | Address | Behaviour |
|---|---|---|
| Slot filename and read | `0x1402aa700` | `"%s_%.2i.%s"`, `"sr3save"`, `"sr3s_pc"`. Reads the whole file. The assert on a short read cites `gamesave_steam.cpp` line `0x26c`. |
| Slot size and quota | `0x1402aaaf0` | Returns `0x1a8e8` minus the existing file size. |
| Slot save paths | `0x1402a2a50`, `0x1402a36e0` | Build the slot, call the integrity function, then queue the write. |
| Slot integrity | `0x1402a9ec0` | `crc(buf + 4, 0x1a9fc, 0)` → `buf[0]` |
| Queued write | `0x1402aa940` ("gamesave_platform_write_begin") → `0x1402ab410` | Writes `0x1a8e8` (108,776) bytes, then updates the directory. |
| Directory writer | `0x1402aaf70` | 40 entries × 25 bytes, count at offset 4, `crc(entries, 1000, 0)` at offset 0, written as `0x3f0` (1,008) bytes |
| Directory reader | `0x1402aab90` | References `savedir.sr3d_pc`. |
| Directory entry | `0x1402a3920` from the summary built by `0x1402a87a0` | The same fields as SRTT. See [companions.md](companions.md). |
| Directory reset | `0x1402a9f50` | Clears 40 entries and recomputes the CRC. |
| CRC primitive | `0x14083cb80` | Same as SRTT `0xda2970`. See [integrity.md](integrity.md). |
| Profile | `0x1402dfdf0`, `0x1402dff70` ("save_profile", "DEF_PROFILE") | Reader `0x1402dfdf0` → task `0x1402e08d0` (accepts up to `0x4228` bytes) → `0x1402df2e0`. Writer copies the struct with `0x1402df160`. Layout: [companions.md](companions.md#profile-sr3def_profile). |

| Slot builder | `0x1402a9ba0` | Walks the 32-entry section handler table at `0x140dd1aa0` (40-byte entries: save, load, co-op save, co-op load, minimum version). Same order and versions as SRTT. |
| Slot buffer | `0x1402a36e0` | Allocates and zeroes `0x1aa00` bytes, then builds, checksums and queues. |
| Version | `0x1402a8120` writes `0x65` (101) at `+0x08`. | |
| Slot loader | `0x1402a3420` → `0x1402a9e80`, `0x1402a96c0` | `0x1402a9e80` rejects any slot whose version is not `0x65`. `0x1402a96c0` walks the table's load handlers. |

## Section layout

[`sr3save/layouts/srttr.json`](../../sr3save/layouts/srttr.json). For how it relates to SRTT, see [layout-crosswalk.md](layout-crosswalk.md). The same capacity checks as SRTT hold on all 52 SRTTR slots (`tests/test_layout.py`).
