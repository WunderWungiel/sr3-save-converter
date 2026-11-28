# Single-change pairs: cash and vehicle colour

Plan step 2, second part. Done on 2026-11-28, on the builds and inputs listed in the [baseline](2026-11-28-save-baseline.md). Captures are under `examples/captures/<edition>/` (git-ignored). The manual saves went to slot 01.

## Slot 00 is an autosave

From `07-cash-before` onward, slot 00 was rewritten a few seconds before each manual save: on load, on a shop purchase and at Rim Jobs. Its header time is the autosave time, and its contents track slot 01. Slot 00 did not change at `03-fresh`, so it is not written on every load. What triggers it is unresolved.

## Cash: SRTT

`07-cash-before` → `08-cash-after`. One clothing item was bought. The player also took a tank from the garage to drive to the shop, so this pair is not clean outside the cash fields.

| Field | Before | After |
|---|---|---|
| In-game display | 7,703,784 | 7,703,749 |
| slot `0x4a70` u32 (cents) | 770,378,422 | 770,374,897 (−$35.25) |
| directory `0x17` and `0x30` u32 (whole dollars, cents truncated, one per slot entry) | 7,703,784 | 7,703,748 |

`0x4a70` (decimal 19056) matches the editor's money offset for the original game. The display rounds the cents value, while the directory truncates it. A writer must keep the directory entries consistent with the slot.

Directory: `0x00` is the integrity word and `0x04` u32 is the entry count (3). Entries start at `0x08` with a 25-byte stride, and the cash sits at entry offset `+0x0f`. The full record layout is still undecoded.

These changes were not caused by the purchase. They reverted at the next capture, after the player switched from the tank to a car:

- `0x0e54`–`0x0ec4`: two 20-byte records swap order. One carries the ID that also appears at the new `0x51d0` record. Candidate: current/previous vehicle.
- `0x4a9c`/`0x4aa0`: 14/364 → 28/350. `0x4ab8`/`0x4abc`: 60/1580 → 120/1520. Each pair keeps a constant sum. Tied to the tank.
- `0x43b0`, `0x43d0`: 6 → 1.

The clothing item's storage is not yet located.

Between `08` and `09`, the player drove to Rim Jobs and cash rose by $85.05 (770,374,897 → 770,383,402). The directory followed.

## Vehicle colour: SRTT

`09-colour-before` → `10-colour-after`. Same garage car at Rim Jobs. Colors → Body Color → Paint All → "Bay Yellow", Matte, from a dark green.

| Slot offset | Before | After | Candidate |
|---|---|---|---|
| `0xca0d` | `7d` | `ec` | Colour ID |
| `0xca0e` | `4c` | `4c` | Unchanged. Possibly a third colour slot not covered by Paint All. |
| `0xca0f` | `7d` | `ec` | Colour ID |
| `0xca30` | `60` | `70` | Bit `0x10` set. Candidate: matte finish. |

The record lies in the garage region that the editor anchors at `0xb760`. Field widths and the record boundaries are unresolved. Also changed: cash −$0.95, and a stats counter at `0x3390` went 12 → 13. Both slots 00 and 01 show identical record changes.

## Cash: SRTTR

`06-cash-before` → `07-cash-after`. One clothing item bought on foot, no vehicle change. The game saved to slot 02. Slot 00 is also an autosave in SRTTR: it was rewritten just before the manual save, overwriting the working copy only.

| Field | Before | After |
|---|---|---|
| In-game display | 422,199 | 422,190 |
| slot `0x4a70` u32 (cents) | 42,219,978 | 42,219,058 (−$9.20) |
| directory `0x17` and `0x49` u32 (whole dollars, cents truncated) | 422,199 | 422,190 |

The cash encoding and slot offset are the same as in SRTT. The SRTTR directory entries are 50 bytes apart (`0x32`), against 25 in SRTT.

Clothing, from this clean pair:

- `0x12040`: 56 → 57. A new 8-byte record at `0x12204` starts with item ID `ff02b6bc`. Candidate: an owned-clothing count and list. SRTT's purchase added an 8-byte record with the ID in the same position at `0x51d0`. **This is the first evidence that the slot layouts diverge.** A converter cannot copy whole slots.
- `0x0ec4`–`0x0f34` (SRTT `0x0e54`–`0x0ec4`, +0x70 in SRTTR): two 20-byte records swap, and one contains the new item ID. The `0x4a9c`/`0x4ab8` paired counters move 14→28 and 60→120. In **both** editions these changes revert after the player next takes a garage car. Candidate: a transient outfit or store state, not ownership. This corrects the vehicle reading above.

## Vehicle colour: SRTTR

`08-colour-before` → `09-colour-after`. Garage Status Quo (limo), white. Colors → Body Color → Paint All → Polish "brudna żółć", which is in the same menu position as "Bay Yellow". Finish: Matte.

- The record at `0xc7d0` has the same opening bytes as the SRTT record (`0b b0 55 0a …02 …02 00 b0`).
- The 16-byte colour area at `0xc7e9`–`0xc7f8` changed in 10 bytes. Two of them became `ec` (`0xc7ea`, `0xc7eb`), the same value SRTT wrote for Bay Yellow. This supports a shared colour ID, but does not prove it. The other changed bytes took different values.
- The finish byte `0xc80c` went `60` → `70`, identical to SRTT's `0xca30`.
- Also changed: a stats counter at `0x3390` went 18 → 19, matching the SRTT respray counter, and cash went −$0.86.

The cars differ (SRTT car model unrecorded, SRTTR Status Quo), so the per-byte colour-slot mapping is unresolved. Repeat with the same model in both editions, and paint one colour slot at a time.

## Still open

Repeat the colour pair with the same car model in both editions. Separate the primary and secondary colours and the finish (paint one slot at a time, then change only the finish). Confirm the owned-clothing list (count and record layout) and explain the transient outfit block. Mission choice. Second-slot shared state.
