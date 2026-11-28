"""Native save files from local captures and fixture archives, for tests. Skips when examples/ is absent."""

from collections import defaultdict
import functools
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import unittest

from sr3save.edition import detect_edition

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
MANIFEST = ROOT / "docs" / "fixture-manifest.json"
SLOT_NAME = re.compile(r"sr3save_[0-9]+\.sr3s_pc")
COMPANION_ROLES = {"savedir.sr3d_pc": "directory", "sr3def_profile": "profile"}


def role_of(name):
    name = name.casefold()
    return "slot" if SLOT_NAME.fullmatch(name) else COMPANION_ROLES.get(name)


def archive_members(archive):
    """{member_path: bytes} for every regular file in an archive, read in one bsdtar pass."""
    members = {}
    command = ["bsdtar", "-cf", "-", f"@{archive.resolve()}"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        with tarfile.open(fileobj=process.stdout, mode="r|") as stream:
            for member in stream:
                if member.isfile() and role_of(PurePosixPath(member.name).name):
                    with stream.extractfile(member) as payload:
                        members[member.name] = payload.read()
        while process.stdout.read(65536):
            pass
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    return members


@functools.lru_cache(maxsize=None)
def _all_files():
    """[(set_key, label, role, bytes)] for every native file, without duplicates by content."""
    if not EXAMPLES.is_dir():
        raise unittest.SkipTest("examples/ is not present in this checkout")
    rows = []
    for folder in sorted(p for p in (EXAMPLES / "captures").glob("*/*") if p.is_dir()):
        key = folder.relative_to(EXAMPLES).as_posix()
        for path in sorted(folder.iterdir()):
            role = path.is_file() and role_of(path.name)
            if role:
                rows.append((key, f"{key}/{path.name}", role, path.read_bytes()))
    manifest = json.loads(MANIFEST.read_text())
    for archive in manifest["archives"]:
        path = EXAMPLES / archive
        if not path.is_file():
            continue
        for member, data in sorted(archive_members(path).items()):
            key = f"{archive}/{PurePosixPath(member).parent}"
            rows.append((key, f"{archive}/{member}", role_of(PurePosixPath(member).name), data))
    seen, unique = set(), []
    for row in rows:
        if row[3] not in seen:
            seen.add(row[3])
            unique.append(row)
    return unique


@functools.lru_cache(maxsize=None)
def _set_editions():
    editions = defaultdict(set)
    for key, _, role, data in _all_files():
        if role == "slot":
            editions[key].add(detect_edition(data))
    for key, found in editions.items():
        if len(found) != 1:
            raise AssertionError(f"save set {key} mixes editions: {sorted(found)}")
    return {key: found.pop() for key, found in editions.items()}


def native_files(role, edition=None):
    """[(label, bytes)] for one role, optionally restricted to an edition detected from the set's slots."""
    if role not in ("slot", "directory", "profile"):
        raise ValueError(f"unknown role: {role}")
    editions = _set_editions()
    return [
        (label, data)
        for key, label, file_role, data in _all_files()
        if file_role == role and (edition is None or editions.get(key) == edition)
    ]
