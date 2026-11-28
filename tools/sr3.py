#!/usr/bin/env python3
"""Inspect Saints Row: The Third PC saves, or convert a Remastered save folder for the original game.

    python3 tools/sr3.py inspect <file-or-dir>
    python3 tools/sr3.py convert <src> <out> [--slot N ...] [--allow-partial]

``convert`` exits 0 when everything carried over, 2 when it wrote a partial set (see the
diagnostics it prints), and 1 when it refused and wrote nothing.
"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sr3save import integrity, layout  # noqa: E402
from sr3save.convert import (DIRECTORY_FILE, PROFILE_FILE, SLOT_FILE, Refused, blocking,  # noqa: E402
                             convert_set)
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
    try:
        diagnostics = convert_set(args.src, args.out, slots=args.slot, allow_partial=args.allow_partial)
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
    args = parser.parse_args()
    return inspect(args.path) if args.command == "inspect" else convert(args)


if __name__ == "__main__":
    sys.exit(main())
