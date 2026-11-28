"""Report byte ranges that differ between two save snapshots (files or capture folders)."""

import argparse
from pathlib import Path
import struct


def changed_ranges(old, new, gap=3):
    """Half-open [start, end) ranges where old and new differ, merging runs separated by <= gap equal bytes."""
    ranges = []
    common = min(len(old), len(new))
    for index in range(common):
        if old[index] != new[index]:
            if ranges and index - ranges[-1][1] <= gap:
                ranges[-1][1] = index + 1
            else:
                ranges.append([index, index + 1])
    if len(old) != len(new):
        end = max(len(old), len(new))
        if ranges and common - ranges[-1][1] <= gap:
            ranges[-1][1] = end
        else:
            ranges.append([common, end])
    return [tuple(r) for r in ranges]


def words(data, start, end):
    """Little-endian u32 values of the aligned words covering [start, end)."""
    first, last = start & ~3, (end + 3) & ~3
    return " ".join(
        f"{struct.unpack_from('<I', data, offset)[0]:>10}" if offset + 4 <= len(data) else "         -"
        for offset in range(first, last, 4)
    )


def describe(name, old, new, gap, limit):
    ranges = changed_ranges(old, new, gap)
    if not ranges:
        return [f"{name}: identical ({len(old)} bytes)"]
    differing = sum(a != b for a, b in zip(old, new)) + abs(len(old) - len(new))
    lines = [f"{name}: {len(ranges)} range(s), {differing} byte(s) differ"
             + (f"; length {len(old)} -> {len(new)}" if len(old) != len(new) else "")]
    for start, end in ranges[:limit]:
        lines.append(f"  0x{start:08x}..0x{end:08x} ({end - start:>5} B)  "
                     f"{old[start:end][:24].hex()} -> {new[start:end][:24].hex()}")
        lines.append(f"      u32 {words(old, start, end)[:110]}")
        lines.append(f"      ->  {words(new, start, end)[:110]}")
    if len(ranges) > limit:
        lines.append(f"  ... {len(ranges) - limit} more range(s)")
    return lines


def save_files(folder):
    return {p.name: p for p in sorted(folder.iterdir()) if p.is_file() and p.name != "capture.json"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--gap", type=int, default=3, help="merge runs separated by at most this many equal bytes")
    parser.add_argument("--limit", type=int, default=40, help="ranges to print per file")
    args = parser.parse_args()

    if args.old.is_file() and args.new.is_file():
        pairs = {args.new.name: (args.old, args.new)}
    else:
        old, new = save_files(args.old), save_files(args.new)
        pairs = {name: (old.get(name), new.get(name)) for name in sorted(old.keys() | new.keys())}
    for name, (a, b) in pairs.items():
        if a is None or b is None:
            print(f"{name}: only in {'new' if a is None else 'old'}")
            continue
        print("\n".join(describe(name, a.read_bytes(), b.read_bytes(), args.gap, args.limit)))


if __name__ == "__main__":
    main()
