# Save integrity values

Implementation: [`sr3save/integrity.py`](../../sr3save/integrity.py). Tests: [`tests/test_integrity.py`](../../tests/test_integrity.py). The tests check every native slot and directory in the captures and fixture archives: 72 slots and 19 directories across both editions.

## Algorithm

The CRC primitive in SRTT (`0xda2970`, plus a variant without the output pointer at `0xda28a0`) is a byte-wise table-driven CRC-32:

```
for each byte b: crc = (crc >> 8) ^ table[(crc ^ b) & 0xff]
```

The caller supplies the seed. Every save caller passes **0**, and no final inversion is applied. The table lives in `.data` at `0x4729010` and is filled at run time. Its contents are the standard reflected table for polynomial `0xEDB88320`. That's established by every native file matching. In terms of zlib: `crc(data, seed) = zlib.crc32(data, seed ^ 0xFFFFFFFF) ^ 0xFFFFFFFF`.

This explains why the earlier attempt failed. Standard CRC-32 uses seed `0xFFFFFFFF` and a final inversion, and it covered the wrong range.

## Coverage and placement

| File | Integrity word | Covered bytes | Notes |
|---|---|---|---|
| Slot `sr3save_NN.sr3s_pc` | u32 at `0x00` | `[0x04, 0x1aa00)` of the zeroed 109,056-byte build buffer, i.e. the 108,772 file bytes after the word **followed by 280 zero bytes** | The game writes only the first 108,776 bytes (`0xb94ea0`), so the tail is implicit. SRTT computes this in `0xb97c30`. The load path doesn't verify it (`0xb93b00` checks only the version word). |
| Directory `savedir.sr3d_pc` | u32 at `0x00` | `[0x08, end)`: SRTT 600 bytes = 24 entries × 25 bytes. SRTTR 1,000 bytes = 40 entries × 25 bytes. | The count u32 at `0x04` is **not** covered. SRTT computes it in `0xb95360` and verifies it on read in `0xb952b0`; a mismatch fails the directory read. |
| Profile `sr3DEF_PROFILE` | none | — | The writer `0x704cc0` copies a 16,968-byte struct, and `0x704d30` writes it without computing a checksum. The first bytes are ordinary profile fields. |

## SRTTR

`SRTTR.exe` build 7026541 (x64) uses the same algorithm with the same coverage. Addresses are in [srttr-save-pipeline.md](srttr-save-pipeline.md).

- CRC primitive `0x14083cb80` has the same loop and seed handling. Its table at `0x1411abc70` is static in the image and starts `00000000 77073096 ee0e612c 990951ba`, which is the reflected `0xEDB88320` table.
- Slot: `0x1402a9ec0` computes `crc(buf + 4, 0x1a9fc, 0)`. `0x1a9fc` + 4 = `0x1aa00`, so the 280-byte zero tail is the same. Called from the two save paths `0x1402a2a50` and `0x1402a36e0`, just before the queued write `0x1402aa940`. The written length is `0x1a8e8` (`0x1402ab410`).
- Directory: `0x1402aaf70` builds **40** entries × 25 bytes (the loop runs to `0x28`), stores `crc(entries, 1000, 0)` at offset 0 and writes `0x3f0` = 1,008 bytes. `0x1402a9f50` resets it the same way.

The earlier evidence put SRTTR directory entries 50 bytes apart. That was two 25-byte entries apart, with the slot between them unused. The entry format has the same width in both editions.
