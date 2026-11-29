# SRTTR to SRTT full-fidelity PC save conversion

The first release should take a Remastered PC campaign into original PC SRTT with the corresponding DLC installed. The player should be able to resume the same playthrough, make another choice, save, quit, and continue. Preserve partial progress, locked items, and mutually exclusive outcomes as carefully as completed content. The reverse direction is a future consumer of the format research. PC is the initial target because the supplied files are PC saves.

## Starting evidence

| Corpus under examples/ | Contents observed | Consequence |
|---|---|---|
| Original 100 Percent ZIP | Three loose slots | Support standalone slots. |
| Original Saints Row 3.zip | Slots, directory, profile under Saints Row 3/55230/remote, plus Steam cache and location note | Discover sets under wrappers and distinguish game files from distribution metadata. |
| 100 Savegame RAR under `examples/srtt` | 32 slots with header word 101, plus a 1,008-byte directory and a 16,920-byte profile | These match the Remastered fixtures. Use format evidence when the containing folder suggests a different edition. |
| Original saints-row-the-third.rar | 55230/Storage with slots, directory and lowercase sr3def_profile | Match known names case-insensitively. |
| Remastered 100 Percent ZIP | Four loose slots | Full campaign conversion needs a path for missing companions. |
| Remastered 100-2 7z | Two slots plus directory and profile in a nested Remastered folder, plus readme | Test whole-set conversion separately. |

Both editions have 108,776-byte sample slots. Across the inspected ZIP slots, the little-endian word at 0x08 is 94 in original and 101 in Remastered. Both contain sr3_city at 0x14. The leading four bytes vary. Determine their meaning experimentally. The observed savedir.sr3d_pc sizes are 608 and 1,008 bytes respectively, and sr3DEF_PROFILE sizes are 16,968 and 16,920. Similar archive names or slot numbers do not establish paired playthroughs.

Corrodias’s editor is Java. At revision 8c2e0bd6abe8ddfa2c68760ae465109be7e0ebe5, Sr3SaveFile.java retains the original byte array and interprets selected little-endian fields. Useful original-game anchors in decimal are appearance at 2304 (8788 bytes), mission completion at 14320, money at 19056, garage at 46944 and DLC homies at 91796. The author marks the 99-slot garage limit as experimental. DirectoryRecord.java contains seconds played and leaves the mission name unresolved. Use the editor as an independent decoder for covered original fields. Verify reuse permissions before importing code or tables. [Pinned editor source](https://bitbucket.org/Corrodias/sr3-save-editor-c/src/8c2e0bd6abe8ddfa2c68760ae465109be7e0ebe5/)

## Implementation sequence and acceptance gates

From 2026-11-28, the remaining work follows the [RE-driven implementation plan](2026-11-28-re-driven-conversion.md). It derives the formats from the two executables, and keeps in-game sessions for final qualification.

- [x] **1. Inventory the corpus.** Implement a read-only fixture scanner for ZIP, RAR and 7z. Record archive, full member path, logical set, slot number, file role, byte length, SHA-256 and header signature. Keep separate roots separate when basenames collide. Produce one reproducible manifest for all six archives and flag duplicates by hash. Archive handling can remain a research tool while the initial converter accepts extracted files and folders.

  With the six fixture archives in your local `examples/` directory, run `python3 tools/inventory.py examples > docs/fixture-manifest.json` from the repository root. This requires Python 3.8 or later and libarchive's `bsdtar` on PATH. The manifest uses the archive path and the member's parent directory together to identify a save set. A parent of `.` denotes the archive root. The header signature is the first 32 bytes in hexadecimal, or the entire file for shorter members.

- [ ] **2. Build controlled evidence.** Capture a fresh save in each game, then two saves with no deliberate change to identify volatile bytes. Capture before/after pairs changing one observable thing at a time, starting with cash, a vehicle colour and a mission choice. Record build, DLC set, slot, in-game values and changes in all companion files. Repeat with a second slot on the same profile to distinguish shared state. Use early, mid-campaign, divergent endings and DLC-in-progress cases alongside the supplied late-game examples.
- [ ] **3. Establish the minimum transformation.** In a disposable original-game profile with cloud sync isolated, establish a native load/save baseline. Try an untouched copy of a Remastered slot in a known visible slot, then vary only evidenced header or directory fields, one experiment at a time. Record slot visibility, load result, observed state and subsequent native save. Verify header versions, lengths, integrity fields and their coverage, if present, across multiple slots. Even a successful direct load must pass the field checks below. This experiment decides how much translation is needed.
- [ ] **4. Map both layouts.** Build read-only decoders and a range ledger with source/target offsets, widths, array capacities, bit order, sentinels, identifiers, dependencies and supporting fixtures. Use editor offsets as SRTT anchors and controlled diffs to locate their Remastered equivalents. Account for every byte in slots, profiles and directories, including tails, unused records and alignment. Mark ranges as proved identical, translated, target-generated, verified unused or unresolved. Byte-identical no-edit read/write on each native fixture is the first codec test. Cross-edition equivalence needs separate evidence.
- [ ] **5. Implement the slot writer.** Copy verified compatible ranges verbatim, including opaque records where compatibility is independently established. Translate changed structures and IDs with explicit per-edition mappings, preserving flags, counts, ordering and references. Generate target metadata by verified rules. If a native shell is needed, prove every retained byte is target metadata or a validated default. Reparse the result and compare values to the source. A populated unknown ID, unproved state-bearing range or exceeded target capacity blocks full-fidelity export and yields a field/range-specific diagnostic.
- [ ] **6. Resolve directory and profile behavior.** Create, rename where supported, overwrite and delete slots in isolated native saves to identify directory entries, autosave rules, slot limits and regeneration behavior. Map persistent profile progress separately from controls, local account identifiers and machine settings. Support a clean destination and a single-slot import into a copy of an existing set. Preserve unrelated slots and destination identity. Expose shared-profile conflicts before merging. Test whether a loose slot can be registered using a native directory or game regeneration. Report shared data as unavailable when the input lacks a profile. Treat storefront achievements and cloud records as external unless evidence locates relevant state in the save.
- [ ] **7. Deliver a staged CLI.** Proposed commands are inspect for format and companions, compare for decoded state, and convert for a new output folder. Accept one slot or a discovered save set. Require explicit selection for ambiguous sets. Report per-domain coverage, missing companions, required DLC and unmappable values. Validate every staged file and reference before publishing the output together. Test interrupted writes, duplicate slot numbers, occupied destinations, truncated files, unknown versions and retries with unchanged inputs.
- [ ] **8. Qualify the release in the original game.** Run the matrix below on both standalone and whole-set imports. Check the load menu, play, save to another slot, quit fully, relaunch and compare the game-written save against expected state. Include a second save cycle to catch deferred resets. Compare against a native control for timers and derived values. Keep an evidence record per supported build and DLC configuration. A partial experimental result must identify the particular outstanding fields.

**Status 2026-11-29** (see the [qualification record](../../evidence/2026-11-29-qualification.md)): gates 3–7 are met for whole-set conversion of the owner's campaign. The direct load was refused and full translation was needed. Both layouts are mapped by RE. The slot writer, directory and profile, and the `inspect`/`convert` CLI are done. Gate 8 has passed its first cycle: load, play, save to another slot, full quit, relaunch, and a game-written save compared against the converter output.

Still open:
- Gate 2's remaining controlled cases (superseded by RE, except the gameplay cases below).
- Gate 6: single-slot import into an existing set, and rename or delete behaviour.
- Gate 7: no `compare` command; interrupted-write and retry tests.
- Gate 8: a second save cycle, a native-control timer comparison, a standalone-slot import, and the matrix rows marked outstanding in the record.

## State coverage matrix

| Domain to inventory | Discriminating test |
|---|---|
| Story, mission checkpoints where persisted, choices, world changes, ending, all three DLC campaigns | Resume before a branch, take each path on separate saves, verify phone missions, world state and exclusive rewards. Continue a partially completed DLC campaign. |
| Activities, diversions, challenges, collectibles, assassinations, vehicle thefts, gang operations, map discovery and city takeover | Preserve a partial counter, individual completion flags and an undiscovered location. Complete the next objective and check its reward. |
| Player, appearance morphs, voice, colours, tattoos, wardrobe, layered clothing and saved outfits | Compare a distinctive custom Boss and switch between stored outfits after reload. Check component IDs and slider values as well as appearance in game. |
| Cash, respect, upgrades, income, properties, cribs and territory | Compare exact balances, purchased versus available upgrades, ownership and income collection. Check a locked upgrade remains locked. |
| Weapons, ammo, equipped slots, weapon levels, homies and gang customization | Verify inventory, equip and fire a partially upgraded weapon, call an unlocked homie and check an unavailable one. |
| Garage and vehicle customization | Preserve occupied and empty entries, order, variants, colours, parts and upgrades. Retrieve and store vehicles including a DLC vehicle. Exercise the highest evidenced occupied index. |
| Statistics, play time, difficulty, cheats and activation flags, co-op flags, tutorials and other persistent settings | Locate each value in slot or profile, test active and inactive states, and distinguish persisted values from account services. |
| DLC items and edition-specific records | Build a per-build content-ID crosswalk from actual tables and saves. Explicitly investigate Bloodsucker, Unlockable Pack and platform extras. Verify shared DLC equipment and branch rewards without granting original-only bonuses during conversion. Test missing destination DLC and record the exact dependency. |

Extend the matrix whenever file analysis reveals another state-bearing region. Marketing describes the remaster as including the original DLC, which supports investigating parity but does not establish identical item IDs, availability or representation. [Official Remastered description](https://www.youtube.com/watch?v=374Yny37oYY)

## Completion criterion

Ship full-fidelity support for a named source/target configuration when every persisted source domain has a verified target representation or an evidenced classification as external or non-gameplay metadata, every source range has a disposition, and converted saves survive the gameplay and reload matrix. If actual gameplay state lacks a target representation, document the exact value, affected builds and observed consequence. Retaining its bytes in a report does not count as transferring it into the game.
