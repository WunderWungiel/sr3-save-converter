"""Snapshot a game's save folder into a numbered, labelled capture with hashes and notes."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil

HOME = Path.home()
# Local defaults for this machine; override with --source.
SOURCES = {
    "srtt": HOME / "Faugus/saints-row-the-third/drive_c/users/steamuser/AppData/Local/Saints Row The Third",
    "srttr": HOME / ".local/share/Steam/userdata/<steam-id>/978300/remote",
}
STORE = Path(__file__).resolve().parents[1] / "examples" / "captures"


def capture(source, store, edition, label, note):
    if not source.is_dir():
        raise ValueError(f"save folder not found: {source}")
    root = store / edition
    root.mkdir(parents=True, exist_ok=True)
    existing = sorted(p.name for p in root.iterdir() if p.is_dir())
    if any(name.split("-", 1)[1] == label for name in existing):
        raise ValueError(f"label already captured for {edition}: {label}")
    target = root / f"{len(existing) + 1:02d}-{label}"
    target.mkdir()

    files = []
    for path in sorted(p for p in source.iterdir() if p.is_file()):
        shutil.copy2(path, target / path.name)
        data = path.read_bytes()
        files.append({
            "name": path.name,
            "byte_length": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "mtime": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        })
    meta = {
        "edition": edition,
        "label": label,
        "note": note,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "files": files,
    }
    (target / "capture.json").write_text(json.dumps(meta, indent=2) + "\n")
    return target, meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", help=f"{' or '.join(sorted(SOURCES))}, or any name with --source")
    parser.add_argument("label", help="short slug, e.g. fresh, repeat1, cash-before")
    parser.add_argument("--note", default="", help="in-game values or what changed")
    parser.add_argument("--source", type=Path, help="save folder (default: this machine's location)")
    parser.add_argument("--store", type=Path, default=STORE)
    args = parser.parse_args()
    source = args.source or SOURCES.get(args.edition)
    if source is None:
        parser.error(f"--source is required for edition {args.edition!r}")
    try:
        target, meta = capture(source, args.store, args.edition, args.label, args.note)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(target)
    for f in meta["files"]:
        print(f"  {f['name']:<24} {f['byte_length']:>7}  {f['mtime']}  {f['sha256'][:16]}")


if __name__ == "__main__":
    main()
