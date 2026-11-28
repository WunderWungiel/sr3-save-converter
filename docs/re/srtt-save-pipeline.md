# SRTT save pipeline (original PC, GOG build)

Build: GOG "Full Package", changelist 985785, `SaintsRowTheThird_DX11.exe` (x86, image base `0x400000`, PE timestamp 1337972105). All addresses are virtual addresses in that image, as Ghidra 12.2 shows them after default auto-analysis. Function names are ours. To reproduce, run `tools/re.sh srtt Decompile.java <out_dir> <addr>`.

The GOG build reads and writes saves through the Steam Remote Storage interface (`SteamUser()` / `SteamRemoteStorage()` vtable calls), the same as the Steam build. The GOG package supplies that interface. File access goes through vtable slots: `+0x00` write(name, buf, len), `+0x04` size(name), `+0x08` read(name, buf, len), `+0x0c` exists(name), `+0x18` quota(total, available).

## Functions

| Item | Address | Behaviour |
|---|---|---|
| Slot filename | `0xb94e20` (size query), `0xb94ea0` (write) | `"%s_%.2i.%s"` with `"sr3save"`, slot number and `"sr3s_pc"`. |
| Slot writer entry | `0xb93980` | Allocates a `0x1aa00` (109,056) byte buffer and zeroes it. Calls the slot builder, then `0xb98bb0`, `0xb95180`, and `0xb93430` for the checksum and the queued write. |
| Slot builder | `0xb97b10` | Walks the section handler table at `0x118f268` (32 entries × 20 bytes) and calls each entry's save handler, or its co-op variant when a co-op session is active. |
| Slot integrity | `0xb97c30` | Computes `crc(buf + 4, 0x1aa00 − 4, seed 0)` and stores the result at `buf[0]`. Called only from `0xb93430`. |
| Queued write | `0xb95640` → task `0xb954b0` ("gamesave_platform_write_begin") | Picks a slot number (the first free one if none is given), writes the file via `0xb94ea0` with length **`0x1a8e8` (108,776)**, marks the directory entry used and rewrites the directory. The 280 trailing buffer bytes are covered by the CRC but never written, so they are zero. |
| Slot reader | `0xb94fc0` (file read), `0xb94180` (load entry), `0xb93b00` → `0xb96270`, `0xb97b60` | `0xb96270` rejects any slot whose u32 at `+0x08` is not **`0x5e` (94)**. The loader `0xb97b60` then walks the same table and calls each entry's load handler when the slot version is at least the entry's minimum version. The load path never verifies the slot CRC. |
| Directory writer | `0xb95360` | Builds 24 entries × `0x19` (25) bytes at file offset 8 (600 bytes), sets the used-entry count at offset 4, stores `crc(entries, 600, seed 0)` at offset 0, and writes `savedir.sr3d_pc` with length **`0x260` (608)**. |
| Directory reader | `0xb952b0` | Reads 608 bytes. Fails on a short read, a CRC mismatch (code 4) or a count mismatch (code 5). |
| Directory reset | `0xb95250` | Clears all entries and recomputes the CRC. |
| Directory entry | `0xb942f0` from the summary built by `0xb98bb0` | 24-byte bit stream per used slot. Fields in [companions.md](companions.md). |
| CRC primitive | `0xda2970` | Table-driven reflected CRC-32 with a caller-supplied seed and no final inversion. With table `0x4729010` (polynomial `0xEDB88320`) and seed 0 this is `zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF`. Details are in [integrity.md](integrity.md). |
| Profile writer | `0x704d30` → `0x7048d0` ("save_profile") → task `0x704890` | `0x704cc0` copies the in-memory profile struct (`0x4248` = 16,968 bytes) and fixes up embedded pointers. The result is written as `"sr3%s"` with `"DEF_PROFILE"`, i.e. `sr3DEF_PROFILE`, length `0x4248`. **No integrity word is computed.** |
| Profile reader | `0x7052b0` (references `"DEF_PROFILE"`) | Starts the load task. `0x705410` copies the file over a default struct (`0x7051b0`). Layout: [companions.md](companions.md#profile-sr3def_profile). |
| Save version constant | `0xb96270` | `0x5e` = 94. |

## Section handler table (`0x118f268`)

Each entry has five fields: save handler, load handler, co-op save handler, co-op load handler, and minimum slot version for loading. The builder calls each save handler with the buffer base, and the handler writes at fixed offsets from that base. The "offsets" column lists the base-relative offsets the handler writes to directly, as Ghidra shows them as `param_1 + N`. Writes that go through callees are not included, so an offset only places a section. It does not give the section's extent. Task 4 derives the extents.

| # | Save | Load | Min ver | Direct offsets (hex) | Evidence anchor |
|---|---|---|---|---|---|
| 0 | `b992e0` | `b9a490` | 1 | 0c, 10, 58, 5c, a4 | Header. UTF-16 save time at `0x60`. |
| 1 | `b98120` | `b96bf0` | 45 | 3f0–400, **900**, 2b54, 2b64, 4418–4424 | Player appearance at `0x900` (editor: 2304, 8788 bytes) |
| 2 | `b98eb0` | `b99860` | 1 | 10ff0, 11000 | |
| 3 | `b95c10` | `b95c90` | 1 | 2b68 | |
| 4 | `b96a00` | `b994e0` | 26 | 4338, 4414, 4416 | |
| 5 | `b95960` | `b95990` | 1 | **b760**, b764 (0x98 records) | Garage (editor 46944). Respray record at `0xca0d`. |
| 6 | `b98f60` | `b96db0` | 1 | 2e98, 37e8, **37f0** | Mission completion (editor 14320) |
| 7 | `b95a40` | `b95a60` | 1 | 84, 88 | Header fields |
| 8 | `b982d0` | `b99920` | 1 | fc60 | |
| 9 | `b990e0` | `b99a00` | 1 | 4e60, 4e62, 4e70 | Near the clothing record at `0x51d0` |
| 10 | `b95b30` | `b95b50` | 52 | 4040 | |
| 11 | `b95b70` | `b95b90` | 1 | 3ff0 | Timers at `0x4008`–`0x403c` |
| 12 | `b96f50` | `b97000` | 1 | faec | |
| 13 | `b97210` | `b974d0` | 1 | 4428, 49a0–**4a70**… | Cash u32 cents at `0x4a70` (editor 19056) |
| 14 | `b95af0` | `b95b10` | 1 | cc, d0 | Header fields |
| 15 | `b959e0` | `b95a10` | 46 | 2ea0, 2ea4, 2f14 | |
| 16 | `b95cc0` | `b95cf0` | 53 | fbe0, fc40 | |
| 17 | `b95d20` | `b95d40` | 1 | b360 | |
| 18 | `b95d60` | `b95d80` | 1 | b320 | |
| 19 | `b98670` | `b99c60` | 1 | 10cfc, 10d9c–10db0 | |
| 20 | `b986b0` | `b99cb0` | 1 | 3238, 3338 | Stats counters `0x3368`–`0x37d0` |
| 21 | `b95da0` | `b95dc0` | 39 | 3098 | |
| 22 | `b95e60` | `b95e80` | 1 | 113b8, 113c0 | |
| 23 | `b95eb0` | `b95f10` | 1 | f9e8, f9ec | |
| 24 | `b97960` | `b97a50` | 6 | 4bc8, 4c90 | |
| 25 | `b95f40` | `b96050` | 18 | 11d80 | |
| 26 | `b95de0` | `b95e00` | 25 | 2f50 | |
| 27 | `b95e20` | `b95e40` | 58 | 3340 | |
| 28 | `b98770` | `b99dc0` | 92 | 10, 11d8c, 11d90, 15d90, 16308–16360, 18bd0 | DLC content. Editor DLC homies at 91796 (`0x16694`). |
| 29 | `b96190` | `b961c0` | 1 | 11d88, 19ac8 | |
| 30 | `b970b0` | `b97160` | 68 | fbd9 | |
| 31 | — | `b95cb0` | 92 | — | Load-only. Resets NPC references to defaults. |

Write order is table order. Because every handler writes at absolute offsets, the order doesn't change the layout.

## Consequences for conversion

- A converted slot must carry version 94 at `+0x08`, or the original game refuses to load it.
- The slot CRC is not checked on load, but the converter still writes a correct one, to match what the game writes.
- The directory CRC **is** checked. A wrong CRC makes the directory read fail, so the directory must be regenerated with a correct CRC.
- The profile has no integrity word to maintain.

## Section layout

[`sr3save/layouts/srtt.json`](../../sr3save/layouts/srtt.json) tiles the 108,776 file bytes into 46 sections. A section begins where ownership passes from one handler's offsets to another's, using both the save handler and the load handler for each table entry. Each section keeps its handler index, save handler address and minimum version. Every section is `opaque` until its fields are written up. None are marked `unused`, because the handlers' extents into callees aren't proven.

These extents are proved by a capacity in code and checked against slots:

- `wardrobe`: count `0x4f6c`, capacity `0x800` × 8 bytes from `0x4f70` (`0x822c30`), ending at `0x8f70` where the outfit section begins. A count of 76 puts the next record at `0x51d0`, which is where the 2026-11-28 purchase was written.
- `garage`: count `0xb760`, capacity `0x98` (152) from `0xb764` (`0xb95870`). The next field written by h05 is at `0xf9e4`, so a record is `0x4280 / 152 = 0x70` bytes. In the fixtures, the bytes after `count × 0x70` are zero.
- `player_appearance`: the `0x2254`-byte memcpy at `0x900`.
- `h28` is split into `wardrobe_alt`, `h28_state`, `dlc_packs`, `h28_flags` and `garage_alt` at bounds its own calls fix: owned-item list `0x800` × 8, 64 × 16 DLC package entries, and 20 garage records.
- `h29_b96190`: `0x388` u32 from `0x19ac8`, ending exactly at the 108,776-byte file length.

The other boundaries are where the next handler's first field sits. A section may end in capacity its owner leaves zero.
