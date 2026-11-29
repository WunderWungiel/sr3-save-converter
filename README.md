# srtt-converter

Converts a **Saints Row: The Third Remastered** (PC, Steam) campaign save into a save that the **original PC Saints Row: The Third** can load and keep playing, with its three story DLCs installed.

The save formats were worked out by reverse engineering both games' executables. Notes are in [`docs/re/`](docs/re/).

## Status

The converter is experimental, and so far it has been tested on one real campaign. Converted saves load in SRTT (GOG build, changelist 985785, `dlc1`–`dlc3`). The wardrobe, weapons, homies, garage (including DLC vehicles) and phone missions came through. Saving to a new slot, quitting, relaunching and loading also works. The "Still open" list in [`docs/evidence/2026-11-29-qualification.md`](docs/evidence/2026-11-29-qualification.md) has what is still open.

Content that exists only in Remastered (for example, one hat and one exhaust part) can't be carried over. The converter reports each such item by name and stops, unless you pass `--allow-partial`.

## Usage

You need Python 3.8 or newer. There are no other dependencies.

```bash
# Look at a save folder: edition, checksums, sections and directory entries
python3 tools/sr3.py inspect <save-folder>

# Convert a Remastered save folder into a new, empty folder
python3 tools/sr3.py convert <remastered-folder> <output-folder> [--allow-partial] [--slot N ...]

# Add one Remastered slot to a copy of an existing SRTT save set
python3 tools/sr3.py import <remastered-folder> <srtt-folder> <output-folder> --slot N [--as M] [--replace] [--allow-partial]

# List the game-state differences between two slots (either edition)
python3 tools/sr3.py compare <slot-a> <slot-b>
```

The convert command reads `sr3save_NN.sr3s_pc`, `savedir.sr3d_pc` and `sr3def_profile` from the source folder. It writes every output file only after all of them have been checked.
- **Exit 0:** everything converted.
- **Exit 2:** some data had no SRTT equivalent. Each problem is printed. With `--allow-partial` the output is still written.

`import` copies every other file of the SRTT set unchanged, including its profile, and adds the converted slot and its load-menu entry. It refuses to overwrite a slot the set already has unless you pass `--replace`, and it never changes the SRTT folder you name. The source slot can also be a single file, in which case the load menu's per-slot counts start at 0.

`compare` decodes both slots into what the player has: cash, missions, activity progress and discovery, shops, unlockables, items, outfits, garage and cheats. It prints the entries that differ. Exit 0 means no differences, 1 means some, and 2 means a file couldn't be read.

The converter never writes into a live game save folder. Copy the output there yourself, after backing up what is already there:

| Edition | Typical save folder |
|---|---|
| SRTT (GOG / Proton) | `…/AppData/Local/Saints Row The Third/` |
| SRTTR (Steam) | `~/.local/share/Steam/userdata/<id>/978300/remote/` |

Turn Steam Cloud off for a game while you swap its saves.

Only the Remastered → original direction is supported.

## Development

```bash
python3 -B -m unittest discover -s tests -v
```

Tests that need the local save corpus under `examples/` (git-ignored) are skipped without it.

- `sr3save/`: format codecs (slot, records, directory, profile, vehicle customisation), the content-ID crosswalk and the converter.
- `tools/`: CLI (`sr3.py`), capture and diff helpers for in-game sessions, and the Ghidra scripts.
- `docs/`: reverse-engineering notes, evidence and plans.

## License and disclaimer

MIT, see [`LICENSE`](LICENSE).

This is an unofficial fan project. It is not affiliated with or endorsed by Volition, Deep Silver, Koch Media/Plaion or Sperasoft. Saints Row is a trademark of its owners. No game files are included. You need your own copies of the games. Back up your saves before you use the converter.
