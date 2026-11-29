# Activity discovery flags (`mission_flags`, `h28_flags`)

Investigated 2026-11-29 from the SRTT exe and the save corpus. Item 3 of the qualification record's open list ([2026-11-29-qualification.md](../evidence/2026-11-29-qualification.md)).

## What the game stores

SRTT keeps two lists of activity instances. List 0 at `0x48ba208` (count `0x48ba100`) holds base activities. List 1 at `0x48ba108` (count `0x48ba064`) holds DLC activities. Each list holds at most 64. `0x613900` registers an activity when its world trigger object is created (`0x6cd2e3` → `0x61b700`). It loads `<name>.xtbl` and appends the instance to list 1 when the name starts with `dlc`, otherwise to list 0. So an index is a position in **registration order**.

An activity's trigger object has flag `+0x7b` bit 0. `0x93a590` sets it, and `0x8073f0` calls that when the player comes within radius of the activity's map icon, while also setting the icon's `+0x3c |= 4`. The flag means **discovered on the map**. The activity's progress (levels done) is stored separately in `mission_state` (`0x2b90`), keyed by name hash (`0x61ae60`), so progress is safe across editions.

| Section | Writer | Loader | Format |
|---|---|---|---|
| `mission_flags` (`0x2e98`, 8 bytes) | `0xb98f60` | `0xb96db0` | Bit *i* = discovered flag of list-0 activity *i* |
| `h28_flags` (`0x18fd8`, SRTT) | `0xb98770` | `0xb99dc0` | Up to 64 `(u32, u32)` world-object handles of list-1 triggers that have the flag, ending at a zero pair |

Both loaders only **set** flags, through `0x93a590`. `h28_flags` looks each handle up and skips any handle the world doesn't resolve.

## The base order differs between editions

The record order in `mission_state` is the same in every native save of an edition. SRTT has one order across 20 native slots, from the owner's captures `03`–`11` and the Storage fixtures, including three without DLC. SRTTR has one order across all 53 native slots, from the owner's campaign, the captures and the fixture archives. The two orders are different permutations of the same 60 activity name hashes. (These names are activity areas such as `_a_tm_ne_01` and `steel_mill_area`, the names of their `str2_pc` packs.)

That record order is the registration order, which three things in the corpus show:

- In a completed game, exactly 4 activities are never discovered: `steel_mill_area`, `daedelus_area` and two others, none of which ever has progress in either edition. They sit at record positions 15, 21, 34 and 37 in SRTT and 0, 3, 28 and 47 in SRTTR. Those are exactly the clear bits of every completed native save in each edition: 18 in SRTT and 23 in SRTTR.
- "Progress > 0 ⇒ discovered bit set at the same record position" holds in 1,043 of 1,044 SRTT checks and 1,390 of 1,474 SRTTR checks. Every SRTTR exception is in the `100 Savegame` fixture archive, at 5 fixed positions. Those are probably activities that gain progress without the map discovery.
- After SRTT loaded the owner's converted slot (copied verbatim) and saved it again, the changes matched a mismatch exactly. Bits 0 and 47, which are ordinary SRTT activities left clear by SRTTR's order, became set. Bit 37, one of SRTT's never-discoverable four, was cleared.

How the progress table is filled at registration hasn't been traced. The evidence above is empirical.

**Converter:** `convert._mission_flags` moves each bit to the SRTT index of the same activity name. The orders are in [`sr3save/layouts/activities.json`](../../sr3save/layouts/activities.json), written by [`tools/build_activities.py`](../../tools/build_activities.py) from native slots (name hashes only). Before this change, a converted campaign marked 4 wrong activities discovered and lost the discovery of 4 others, until the player passed near them again. The owner's converted slots now carry the same bits as a completed native SRTT save.

## The DLC key SRTT drops

`h28_flags` stores handles, not positions, so order doesn't matter there. Both editions use the same 9 handles. Key `(0x0833758e, 0x03231001)` appears in all 53 SRTTR slots, including new-game saves with no activity progress. It appears in none of the 20 native SRTT slots, which hold at most 8 keys. (The 19 test-corpus slots that do have it are converter output, captures 12–22.) SRTT never flags an object with that handle as a discoverable activity, so on load it skips the key and doesn't write it again. SRTTR sets the key unconditionally, so it carries no campaign state, and dropping it loses nothing. The converter copies it unchanged and makes no report.

## Note for tests

`tests.fixtures.native_files("slot", "srtt")` includes captures `12`–`25`, which hold converter output or SRTT re-saves of it. Tests that need SRTT-written data must leave them out (`CONVERTED_CAPTURE` in `tests/test_convert.py`).
