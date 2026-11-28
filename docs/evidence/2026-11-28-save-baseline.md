# Save baseline: ordinary saves with no gameplay change

Plan step 2, first part. Done on 2026-11-28. For each edition, the captures are: load a save and save it straight back (`fresh`), return to gameplay briefly without moving and save again (`repeat1`), save again from the save menu without unpausing (`repeat2`), then quit fully (`after-quit`). Captures live under `examples/captures/<edition>/` (git-ignored) and were made with `tools/capture.py`. The diffs come from `tools/savediff.py`.

## Builds and inputs

| Edition | Build | DLC | Save folder | Input set |
|---|---|---|---|---|
| SRTT original | GOG "Full Package", `changelist.txt` 985785, `SaintsRowTheThird_DX11.exe` run under Proton-GE via Faugus | `dlc1`–`dlc3` packfiles present | `%LOCALAPPDATA%\Saints Row The Third\` | `examples/srtt/Saints Row 3.zip` → `Saints Row 3/55230/remote` (Steam-made, header word 94). Profile renamed from `sr3DEF_PROFILE` to `sr3def_profile`. Slot 01 was loaded and saved. |
| SRTT Remastered | Steam app 978300, build 7026541, Steam Cloud off | as installed | Steam Remote Storage `userdata/<id>/978300/remote/` | Working copy of the owner's own campaign. Originals are held aside unchanged. Slot 02 was loaded and saved. |

Profile sizes: the GOG profile is 16,968 bytes, the same as the original fixtures. This Remastered build's profile is **16,936 bytes**, while the Remastered fixtures' profiles are 16,920 bytes.

## Cross-storefront load

The GOG build listed and loaded a Steam-made original slot and saved it back. Reward dialogs appeared after the load, so `installed → fresh` mixes reward effects with save effects. Those include stat counters around `0x3368`–`0x37d0` and scattered changes at `0x4008`, `0x49a3`–`0x4a73`, `0x4f58`, `0xb760`, `0xca34`–`0xcaa0`, `0xf9e4` and `0x10d1b`.

## Bytes that change on an ordinary save

Offsets are in hex. "Gameplay" means the change occurred only when the game ran unpaused between saves. In both editions, quitting wrote nothing.

| File | Offset | SRTT | SRTTR | Interpretation (candidate) |
|---|---|---|---|---|
| slot | `0x00` u32 | every save | every save | Integrity value. Not CRC32 or Adler-32 over `[4:]` or over the file with `[0:4]` zeroed. RE the exe. |
| slot | `0x60`–`0x7b` | every save | every save | UTF-16LE save time `HH:MM:SS` and date `MM.DD.YY`, local time |
| slot | `0x91`–`0x93`, `0x98`–`0xa1` | gameplay | gameplay | Small header counters that advance while unpaused |
| slot | `0x4008` u32 | gameplay (+456) | gameplay (+1,744) | Advances only unpaused. Possibly the in-game clock. |
| slot | `0x4014` u32 | +ms | +ms; was 593,329 → 6,713 at `fresh` | Milliseconds since load |
| slot | `0x401c` u32 | unchanged | +ms | Running ms timer. Zero or idle in the original sample. |
| slot | `0x4024` u32 | +ms | +ms | Running ms total, candidate play time |
| slot | `0x4028` u32 | +ms | +ms; 1,196,782 → 18,304 (wrap ≈1,200,006) | ms timer that wraps about every 20 minutes |
| slot | `0x403c` u32 | unchanged | +ms | Running ms timer |
| directory | `0x00` u32 | every save | every save | Integrity value |
| directory | `0x2b`–`0x31` | every save | — | Timestamp-like (608-byte layout) |
| directory | `0x44`–`0x48` | — | every save | Timestamp-like (1,008-byte layout) |
| profile | `0x01`–`0x02` | gameplay | gameplay | Changes with `0x8e`; identical values in SRTTR |
| profile | `0x8e`–`0x8f` | gameplay | gameplay | See above |
| profile | `0x70` | — | +1 at `fresh` only | Counter, possibly loads |

The ms timers rose together by the same amount in each pair: SRTT +97,848 and +39,104, SRTTR +34,793 and +21,528. The amounts track the wall-clock time between saves.

## Capture hashes (first 12 hex of SHA-256)

| Capture | Files |
|---|---|
| srtt/01-launch-no-save | profile 547c3f0dd74a |
| srtt/02-installed | dir 3b84f6df3139; profile 9700234af4b1; s00 1d840e0e1065; s01 fa1c9acaad7d; s02 72bad5acd7ba |
| srtt/03-fresh | dir ee59dd723e7c; profile c17c5137af34; s01 b6dfb51895c5 |
| srtt/04-repeat1 | dir 3123fc1811ce; profile 14847c1c49c6; s01 193acc64bfc6 |
| srtt/05-repeat2 | dir d85096e81929; profile 14847c1c49c6; s01 d8aaafc3109f |
| srtt/06-after-quit | identical to 05 |
| srttr/01-installed | dir 2df6cfc35831; profile f52cb620db51; s00 9248305a082b; s01 bd98330a0ac8; s02 f8126c90ed0a; s03 eed8b5582792 |
| srttr/02-fresh | dir c73220e41be6; profile ab16e14988c6; s02 58bad1686eb4 |
| srttr/03-repeat1 | dir 2ae82a2eb936; profile 3ca89c5202d8; s02 df2e90b678a9 |
| srttr/04-repeat2 | dir ba0ce35761e5; profile 3ca89c5202d8; s02 2a24a286a837 |
| srttr/05-after-quit | identical to 04 |

Files not listed for a capture are identical to the previous capture.

## Still open in step 2

Before/after pairs for cash, a vehicle colour and a mission choice. A second slot on the same profile. Early-campaign, divergent-ending and DLC-in-progress cases.
