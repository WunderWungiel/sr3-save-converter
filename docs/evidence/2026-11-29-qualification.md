# SRTT in-game qualification of converted saves

This is Task 11 of the [RE-driven plan](../superpowers/plans/2026-11-28-re-driven-conversion.md#task-11-in-game-qualification-in-srtt-owner-session), run on 2026-11-28/29. Converted saves were loaded and played in the original game. The game's own saves were then compared against the converter output.

## Configuration

| | |
|---|---|
| Source | The owner's real SRTTR campaign: Steam build 7026541, `examples/local-backup/srttr-real-holding-2026-11-28/`, 4 slots, with directory and profile |
| Target | SRTT GOG "Full Package", changelist 985785, `dlc1`–`dlc3`, Proton-GE via Faugus |
| Converter | Commit `84e1680` (vehicle customisation codec), `python3 tools/sr3.py convert … --allow-partial` |
| Conversion result | Exit 2 with 9 diagnostics. `hat_m_dallas` is dropped in each of the 4 slots (SRTTR `dlc4` only). The dlc1 SOLAR (`car_4dr_compact01_yrn`) loses its exhaust in each of the 4 slots (SRTT's cvtf has no `Exhaust` slot). The owner's real directory has no entry for slot 03, so it is rebuilt. |
| Captures | `examples/captures/srtt/11`–`25` (git-ignored). `22` is the installed converter output, `24` comes after the owner's native save into a new slot (`sr3save_04`), and `25` after relaunching and loading it |

## Owner sessions

| Check | Result |
|---|---|
| Load each converted slot | Loads. `Team Fortress 2 masks` and `Bloodsucker` reward popups appear on first load. SRTT grants these itself (see below). |
| Wardrobe, weapon cache | Match SRTTR |
| Phone book (homies) | Every SRTTR homie, plus `Zombie horde`. SRTT sets `Homie_Zombie_Backup` unlocked on its own (see the unlockables row below), and a native SRTT save lists it too. Accepted as game behaviour. |
| Garage | Before Task 10a, browsing crashed on CRIMINAL and SOLAR. With the vehicle customisation codec, scrolling through the whole garage and retrieving a CRIMINAL and the dlc1 SOLAR worked, with the right variants (Morningstar, Genki). |
| Phone missions | Match SRTTR: Three Way (final mission, not done) plus the looping DLC missions "Faster, More intense!" and "Weird science" |
| Save to a new slot, quit fully, relaunch, load | Saved as `sr3save_04`. After a full quit and relaunch it loads with no profile warning, and the menu text and cash are right. |

## Game-written slot against the converted slot

`sr3save_04` (capture 24) was written by SRTT after the owner loaded the converted autosave `sr3save_00` (capture 22) and played briefly. They differ in 4,376 bytes in 21 sections. Every change falls into one of the classes below. The method was to decode by section, then key each list by its name hash or handle, using the SRTT save handlers (`docs/re/srtt-save-pipeline.md`).

| Section | Bytes | Explanation | Class |
|---|---|---|---|
| `missions` | 771 | The same 113 records (by name hash, contents identical), re-sorted from SRTTR's table order into SRTT's (writer `b98f60` walks the mission table) | Reorder |
| `h08_b982d0`, `h02_b98eb0`, `h22_b95e60`, `dlc_packs` | 635, 61, 337, 104 | Pure permutations of 16-byte records. `dlc_packs` is the DLC-mission half of the same table walk. | Reorder |
| `h21_b95da0`, `h20_b986b0` | 118, 145 | Pure permutations of 16- and 8-byte records | Reorder |
| `h09_b990e0` | 70 | The same 0x18-byte payloads, in different index slots | Reorder |
| `h19_b98670` | 348 | The handle list at `0x10da8` is a permutation, except one 8-byte mask at `0x10da8`. The float at `0x10d04` goes 0 → 0.25. Native load/save also touches this section (`0x10d1b`). | Reorder + live world state |
| `player_stats` | 1,298 | The unlockables table: a name-hash list at `0x4428` with three parallel bitsets at `0x49a0`/`0x49cc`/`0x49f8`, filled by `0x71c980` from the live unlockables table. See the next table. | Recomputed by the game |
| `h28_state` | 304 | The DLC half of the same unlockables table (list `0x15d90`, bitsets `0x16308`…) | Recomputed by the game |
| `wardrobe_alt` | 72 | 9 new flag-1 owned items: `cm_valve_demo`, `engineer`, `heavy`, `medic`, `pyro`, `scout`, `sniper`, `soldier`, `spy` (`dlc3`). These are the TF2 masks from the popup. | Granted by SRTT |
| header | 23 | CRC, save time, play counters (baseline doc). The package bitset at `0xa4` goes `9fff0720` → `ffff0730`, because SRTT sets the bits for the packages it has installed (the converter masks this field). | Volatile + recomputed |
| `mission_flags` | 3 | Activity discovered bits by registration order (`b98f60`). Bits 0 and 47 set, bit 37 cleared. This is SRTT correcting a copy made in SRTTR's order, since fixed in the converter ([activities.md](../re/activities.md)). | Converter bug, fixed |
| `h28_flags` | 57 | Handles of discovered DLC activity triggers. A permutation, except key `(0x0833758e, 0x03231001)`, an always-set SRTTR key that SRTT has no object for ([activities.md](../re/activities.md)). | Reorder + SRTTR-only key |
| `timers`, `player_floats`, `player_stats_tail`, `h13_tail`, `h04_b96a00` (`0x43c8`) | 16, 3, 2, 1, 1 | The same fields that change in a native load and save (baseline doc and capture `02 → 03`) | Volatile |
| `cash_and_stats` | 7 | Cash $422,199 → $450,949 (income during the session), plus counters at `0x4a9c`–`0x4abc` | Session |

`garage` didn't change. SRTT re-wrote every vehicle record and customisation blob byte for byte.

### Unlockables that SRTT changed

All 283 converted base entries and their flags are kept. These are the changes:

| Unlockables | Change | Reason |
|---|---|---|
| `M12_Clothing_Cardinal_Outfit`, `M16_Clothing_Avatar`, `M16_Clothing_Blowup`, `M16_Clothing_Toilet`, `M19_Clothing_Gas_Mask`, `M21_Clothing_Killbanes_Mask`, `M21_Weapon_Killbanes_Gloves`, `M23_Clothing_STAG_Outfit`, `M24_Clothing_Space_Costume` | Moved from the DLC list to the base list, with the same flags, except Killbane's gloves (0 → 1) | SRTTR keeps them in `dlc4_unlockables.xtbl`, while SRTT has them in base `unlockables.xtbl`. The gloves are a mission reward that SRTT re-grants. |
| `Weekly_Payment_1`–`4`, `Cash_Bonus_1`–`4`, `Respect_Bonus_Purchase1`–`4`, `Money_Drop_Multiplier`, `Money_Drop_Multiplier_2`, `DLC_gameplay02_alert`, `DLC_gameplay03_alert01`–`04` | Added, unlocked | SRTT-only entries (`respect_levels.xtbl` / `unlockables.xtbl`), which SRTT derives from respect level and installed DLC |
| `Lump_Sum_of_Money`, `Respect_Bonus_Modifier`, `Auto_Complete_City_Takeover_District`, `Homie_Zombie_Backup`, `Weapon_Customization_Price` | 0 → unlocked | DLC unlock-pack rewards and a homie that SRTT grants itself |
| `DLC_valve_alert`, `DLC_valve_clothing` | Added, unlocked | The TF2 masks |
| `DLC_dallas` | Dropped | SRTTR `dlc4` only (same pack as `hat_m_dallas`) |
| `Clothing_STAG`, `Clothing_NG`, `Clothing_Police` | Dropped | In SRTT these names appear only in the `<TableTemplates>` sample records of `unlockables.xtbl` (a pink-bra item), which the game never loads. In SRTTR they are `dlc4` unlocks. The clothing itself is carried by the wardrobe, which matched. |

The converter didn't grant any original-only bonuses. Everything SRTT added came from the game on load.

## Directory and profile

- **Directory:** the new `sr3save_04` entry was added, and the CRC was rewritten. The converted entries are unchanged.
- **Profile:** besides the volatile bytes, SRTT wrote its default game options (`0x2004`–`0x2065`) and settings at `0x3008`–`0x301a`, which the converter leaves for SRTT to default (Task 10). After the relaunch it loaded without a "damaged profile" message. The key and pad bindings are still stored with count 0, so SRTT keeps using its built-in defaults.

## State coverage matrix (plan of 2026-11-20)

| Domain | Status |
|---|---|
| Story, missions, choices, DLC campaigns | **Verified:** mission records carry over exactly (SRTT re-sorts them), and the phone missions match. **Outstanding:** resume before a branch and take each path; a partially completed DLC campaign (the source has all three complete). |
| Activities, diversions, collectibles, takeover | **Resolved 2026-11-29:** `mission_flags` holds activity discovered bits in registration order, which differs between editions. The converter now remaps them by activity name ([activities.md](../re/activities.md)). `h28_flags` is keyed by handle. **Outstanding:** no partial counter was exercised in game. |
| Player, appearance, wardrobe, outfits | **Verified:** the wardrobe matches. **Outstanding:** switch between saved outfits after reload, and compare slider values. |
| Cash, respect, upgrades, properties | **Verified:** cash is exact, and the directory matches. **Outstanding:** a locked upgrade stays locked; property income collection. |
| Weapons, homies | **Verified:** the weapon cache and the phone book (plus `Zombie horde`, which is game behaviour). **Outstanding:** fire a partially upgraded weapon. |
| Garage and vehicle customisation | **Verified:** browsing the whole garage, retrieving vehicles (including a DLC vehicle), and SRTT re-writing every record byte for byte. **Not applicable:** Remastered-only parts are reported and dropped. |
| Statistics, play time, cheats, settings | **Verified:** play time and level in the directory, and the profile loads. **Outstanding:** active cheats; whether the controls work and rebinding persists, with bindings stored at count 0. |
| DLC items, edition-specific records | **Verified:** the crosswalk drops only `hat_m_dallas`, the SOLAR exhaust and (through the game) `DLC_dallas`, and SRTT's own grants are explained. Since 2026-11-29 the converter reports set SRTTR-only unlockables (`DLC_dallas`, `Clothing_STAG`/`NG`/`Police`) as `srttr_only` diagnostics ([layout-crosswalk.md](../re/layout-crosswalk.md#content-ids)). |

## Re-check after the activity fix (2026-11-29, session 10)

The fresh converter output at commit `c73ae20` was installed (capture `27`). The owner then loaded `sr3save_00`, and SRTT autosaved it (capture `28`).

- **Activity discovery:** SRTT wrote `mission_flags` back unchanged, matching a completed native SRTT save. Before the fix it set bits 0 and 47 and cleared bit 37. The owner reports that the activities look right.
- **Buildings:** the owner saw about three buildings shown as unvisited. Shop discovery is in `h19_b98670`: up to 72 world-object handles at `0x10db0`, with a discovered bitset at `0x10da5` and a second bitset at `0x10d9c`. The loader is `0xb99ae0`, which calls `0x9ff540` to set store flag `+0x92 |= 0x40`. Because it's keyed by handle, it's edition-safe. Both editions use the same 64 handles. The converted slot equals the source, and SRTT re-saved the same 29 undiscovered handles. Those buildings were never visited in the SRTTR campaign either: 15 completed SRTTR saves in the corpus also have 29 undiscovered handles. No converter change is needed.

## Verdict

The converted campaign loads, plays, saves into a new slot, and reloads after a full relaunch in SRTT. Every byte SRTT changed when re-saving it is explained as reordering, volatile data, live world state, the session's own actions, or SRTT's own grants. No converted value was lost, except the reported Remastered-only content and the one DLC world-object key below.

**Still open:**
1. A second save cycle, and a native-control comparison of timers.
2. The matrix rows marked outstanding.
3. ~~The `h28_flags` key `(0x0833758e, 0x03231001)` that SRTT no longer writes, and the index order of the `mission_flags` bitset.~~ Resolved 2026-11-29 ([activities.md](../re/activities.md)). The order differs between editions, and the converter now remaps the bits. The key is an always-set SRTTR flag that SRTT has no object for, so nothing is lost.
4. ~~Diagnostics for the dropped SRTTR-only unlockables.~~ Done 2026-11-29.
5. The unexplained `sr3save_05` (capture 25): a slot file with no directory entry, written after the relaunch.
