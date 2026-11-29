#!/usr/bin/env python3
"""Inspect Saints Row: The Third PC saves, or convert a Remastered save folder for the original game.

    python3 tools/sr3.py inspect <file-or-dir>
    python3 tools/sr3.py compare <slot A> <slot B>
    python3 tools/sr3.py convert <src> <out> [--slot N ...] [--allow-partial]
    python3 tools/sr3.py import <src slot or folder> <srtt set> <out> [--slot N] [--as M]
                                [--replace] [--allow-partial]

``convert`` and ``import`` exit 0 when everything carried over, 2 when they wrote a partial set
(see the diagnostics they print), and 1 when they refused and wrote nothing. ``import`` writes a
copy of the SRTT set with the converted slot added; the set itself is never changed. ``compare``
decodes two slots of either edition into game state and lists what differs; it exits 0 when
nothing does, 1 when something does, and 2 when a file can't be read.
"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sr3save import integrity, layout  # noqa: E402
from sr3save.compare import compare as compare_slots, describe  # noqa: E402
from sr3save.convert import (DIRECTORY_FILE, PROFILE_FILE, SLOT_FILE, Refused, blocking,  # noqa: E402
                             convert_set, import_slot)
from sr3save.directory import SIZES as DIRECTORY_SIZES, parse_directory  # noqa: E402
from sr3save.edition import detect_edition  # noqa: E402
from sr3save.profile import SIZES as PROFILE_SIZES, parse_profile  # noqa: E402
from sr3save.slot import parse_slot  # noqa: E402


def _edition_by_size(data, sizes):
    found = [e for e, s in sizes.items() if len(data) in ({s} if isinstance(s, int) else s)]
    if not found:
        raise ValueError(f"unexpected length {len(data)}")
    return found[0]


def inspect_slot(name, data):
    edition = detect_edition(data)
    ok = integrity.verify(data, "slot", edition)
    print(f"{name}: slot, {edition}, integrity {'ok' if ok else 'BAD'}")
    slot = parse_slot(data)
    for s in layout.load(edition).sections:
        raw = slot.sections[s.name]
        state = "empty" if not any(raw) else "data"
        print(f"  {s.offset:#07x} {s.size:#07x} {s.name:<24} {s.status:<12} {state}")


def inspect_directory(name, data):
    edition = _edition_by_size(data, DIRECTORY_SIZES)
    directory = parse_directory(data, edition)
    print(f"{name}: directory, {edition}, integrity {'ok' if directory.crc_ok else 'BAD'}")
    for e in directory.entries:
        if e.used:
            year, month, day, hour, minute, second = e.timestamp
            print(f"  slot {e.slot:02d}: v{e.version} mission {e.mission} {e.percent}% "
                  f"${e.cash_dollars} level {e.level} {e.minutes_played} min "
                  f"{day:02d}.{month:02d}.{year:02d} {hour:02d}:{minute:02d}:{second:02d}"
                  f"{' autosave' if e.autosave else ''}")


def inspect_profile(name, data):
    edition = _edition_by_size(data, PROFILE_SIZES)
    f = parse_profile(data, edition).fields
    print(f"{name}: profile, {edition}, {len(data)} bytes, {len(f['tracked_stats'])} tracked stats, "
          f"{len(f['key_bindings'])}/{f['key_binding_capacity']} key bindings, "
          f"{len(f['pad_bindings'])} pad bindings")


def inspect(path):
    files = sorted(p for p in path.iterdir() if p.is_file()) if path.is_dir() else [path]
    shown = 0
    for p in files:
        name = p.name.casefold()
        handler = (inspect_slot if SLOT_FILE.fullmatch(name) else inspect_directory if name == DIRECTORY_FILE
                   else inspect_profile if name == PROFILE_FILE else None)
        if handler is None:
            continue
        try:
            handler(p.name, p.read_bytes())
        except ValueError as error:
            print(f"{p.name}: unreadable: {error}")
        shown += 1
    if not shown:
        print(f"{path}: no save files", file=sys.stderr)
        return 1
    return 0


def convert(args):
    return _write(lambda: convert_set(args.src, args.out, slots=args.slot, allow_partial=args.allow_partial), args)


def import_(args):
    return _write(lambda: import_slot(args.src, args.dest, args.out, slot=args.slot, as_slot=args.as_slot,
                                      replace=args.replace, allow_partial=args.allow_partial), args)


def compare(args):
    try:
        sizes, diffs = compare_slots(args.a.read_bytes(), args.b.read_bytes())
    except (OSError, ValueError) as error:
        print(f"unreadable: {error}", file=sys.stderr)
        return 2
    changed = {d.domain for d in diffs}
    for domain, (a, b) in sizes.items():
        count = sum(1 for d in diffs if d.domain == domain)
        print(f"{domain:<26} {a:>4} | {b:<4} {'same' if domain not in changed else f'{count} differ'}")
    for d in diffs:
        print("  " + describe(d))
    return 1 if diffs else 0


def _write(run, args):
    try:
        diagnostics = run()
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    for d in diagnostics:
        where = f" at {d.offset:#x}" if d.offset is not None else ""
        print(f"{d.file}: {d.kind}: {d.section}{where}: {d.message}")
    if blocking(diagnostics) and not args.allow_partial:
        print("nothing written: some values can't be carried over (use --allow-partial to write anyway)",
              file=sys.stderr)
        return 1
    if diagnostics:
        print(f"wrote a partial set to {args.out}", file=sys.stderr)
        return 2
    print(f"wrote {args.out}", file=sys.stderr)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("inspect", help="print edition, integrity, sections and directory entries")
    p.add_argument("path", type=Path)
    p = sub.add_parser("convert", help="convert a Remastered save folder into a new folder")
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--slot", type=int, action="append", help="convert only this slot (repeatable)")
    p.add_argument("--allow-partial", action="store_true", help="write even when values are lost")
    p = sub.add_parser("import", help="add one converted Remastered slot to a copy of an SRTT set")
    p.add_argument("src", type=Path, help="a Remastered slot file, or a Remastered save folder with --slot")
    p.add_argument("dest", type=Path, help="the SRTT save set to add it to (read only)")
    p.add_argument("out", type=Path, help="a new, empty folder for the combined set")
    p.add_argument("--slot", type=int, help="the source slot number (needed with a folder)")
    p.add_argument("--as", dest="as_slot", type=int, help="the slot number in the SRTT set (default: the same)")
    p.add_argument("--replace", action="store_true", help="replace a slot the SRTT set already has")
    p.add_argument("--allow-partial", action="store_true", help="write even when values are lost")
    p = sub.add_parser("compare", help="list the game-state differences between two slots")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    args = parser.parse_args()
    return {"inspect": lambda: inspect(args.path), "convert": lambda: convert(args),
            "import": lambda: import_(args), "compare": lambda: compare(args)}[args.command]()


if __name__ == "__main__":
    sys.exit(main())
