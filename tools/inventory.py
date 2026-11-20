"""Inventory Saints Row PC save fixtures without extracting files to disk."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile


ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z"}
SLOT_NAME = re.compile(r"sr3save_([0-9]+)\.sr3s_pc")
COMPANION_ROLES = {"savedir.sr3d_pc": "directory", "sr3def_profile": "profile"}
HEADER_SIZE = 32


def archive_rows(archive, archive_name):
    rows = []
    command = ["bsdtar", "-cf", "-", f"@{archive.resolve()}"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode="r|") as stream:
            for member in stream:
                if not member.isfile():
                    continue
                path = PurePosixPath(member.name)
                name = path.name.casefold()
                slot = SLOT_NAME.fullmatch(name)
                role = "slot" if slot else COMPANION_ROLES.get(name)
                if role is None:
                    continue

                with stream.extractfile(member) as payload:
                    header = payload.read(HEADER_SIZE)
                    digest = hashlib.sha256(header)
                    while chunk := payload.read(65536):
                        digest.update(chunk)

                rows.append({
                    "archive": archive_name,
                    "member_path": member.name,
                    "logical_set": str(path.parent),
                    "slot_number": int(slot[1]) if slot else None,
                    "role": role,
                    "byte_length": member.size,
                    "sha256": digest.hexdigest(),
                    "header_hex": header.hex(),
                })

        # Tar readers stop at the end marker. Drain any trailing padding
        # before waiting for bsdtar so it can finish writing to the pipe.
        while process.stdout.read(65536):
            pass
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    return rows


def inventory(root):
    if not root.is_dir():
        raise ValueError(f"corpus directory not found: {root}")
    archives = sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.suffix.casefold() in ARCHIVE_SUFFIXES
    )
    rows = []
    for archive in archives:
        try:
            rows.extend(archive_rows(root / archive, archive))
        except (OSError, tarfile.TarError, subprocess.CalledProcessError) as error:
            raise ValueError(f"could not scan {archive}: {error}") from error

    rows.sort(key=lambda row: (row["archive"], row["member_path"], row["sha256"]))
    hashes = Counter(row["sha256"] for row in rows)
    for row in rows:
        row["duplicate"] = hashes[row["sha256"]] > 1
    return {"archives": archives, "members": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="directory containing ZIP, RAR and 7z fixtures")
    args = parser.parse_args()
    try:
        manifest = inventory(args.corpus)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
