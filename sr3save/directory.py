"""The save directory ``savedir.sr3d_pc`` (see docs/re/companions.md).

A directory is a CRC word, a used-entry count and one 25-byte entry per slot: 24 in the original
game, 40 in Remastered. An entry is a used byte and a 24-byte bit stream with the load menu's
summary of the slot. Writers: SRTT 0xb95360 (directory) and 0xb942f0 (entry), SRTTR 0x1402aaf70
and 0x1402a3920. The summary is built from the slot by SRTT 0xb98bb0 and SRTTR 0x1402a87a0.
"""

import dataclasses
import re
import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple, Union

from sr3save import integrity, layout
from sr3save.slot import Slot, serialize_slot

ENTRY_SIZE = 25
ENTRIES = {"srtt": 24, "srttr": 40}
SIZES = {e: 8 + n * ENTRY_SIZE for e, n in ENTRIES.items()}

# Bit-stream fields in write order, with their widths. ``stat_441c`` follows as 4 whole bytes.
FIELDS = (
    ("reserved", 6), ("missions_completed", 7), ("progress_done", 9), ("live_0c", 5),
    ("minutes_played", 17), ("difficulty", 2), ("flag_c8", 1), ("autosave", 1), ("percent", 7),
    ("version", 8), ("mission", 7), ("unk_3c", 5), ("month", 4), ("day", 5), ("year", 7),
    ("hour", 5), ("minute", 6), ("second", 6), ("cash_dollars", 32), ("level", 6),
    ("progress_total", 9), ("stat_441c", 32),
)
# Taken from live game state when the game saves, not from the slot. entry_for_slot copies them
# from ``base``.
LIVE_FIELDS = ("missions_completed", "live_0c")
TIMESTAMP_FIELDS = ("month", "day", "year", "hour", "minute", "second")


class BitStream:
    """The games' bit stream (SRTT 0x8800f0, 0x880020, 0x4d3360). Whole bytes of a value go to
    the next fresh byte. The remaining bits go one at a time, LSB first, into the current partial
    byte, and a new partial byte is taken from the fresh-byte cursor only when the old one is full.
    So a field of 8 bits or more can land after bits that were written later."""

    def __init__(self, data: bytearray):
        self.data, self.next, self.partial, self.bit = data, 0, 0, 0

    def _take(self, nbytes):
        if self.next + nbytes > len(self.data):
            raise ValueError("bit stream overrun")
        at, self.next = self.next, self.next + nbytes
        return at

    def _step(self):
        if self.bit == 0:
            self.partial = self._take(1)
        position, self.bit = self.bit, (self.bit + 1) & 7
        return position

    def read(self, nbits: int) -> int:
        whole = nbits >> 3
        at = self._take(whole)
        value = int.from_bytes(self.data[at:at + whole], "little")
        for i in range(nbits & 7):
            position = self._step()  # may move to a new partial byte, so read after it
            value |= ((self.data[self.partial] >> position) & 1) << (whole * 8 + i)
        return value

    def write(self, value: int, nbits: int):
        whole = nbits >> 3
        at = self._take(whole)
        self.data[at:at + whole] = (value & ((1 << whole * 8) - 1)).to_bytes(whole, "little")
        for i in range(nbits & 7):
            position = self._step()
            bit = (value >> (whole * 8 + i)) & 1
            self.data[self.partial] = self.data[self.partial] & ~(1 << position) | bit << position


@dataclass(frozen=True)
class DirectoryEntry:
    slot: int
    used: bool = False
    reserved: int = 0
    missions_completed: int = 0
    progress_done: int = 0
    live_0c: int = 0
    minutes_played: int = 0
    difficulty: int = 0
    flag_c8: int = 0
    autosave: int = 0
    percent: int = 0
    version: int = 0
    mission: int = 0
    unk_3c: int = 0
    month: int = 0
    day: int = 0
    year: int = 0
    hour: int = 0
    minute: int = 0
    second: int = 0
    cash_dollars: int = 0
    level: int = 0
    progress_total: int = 0
    stat_441c: int = 0

    @classmethod
    def empty(cls, slot: int) -> "DirectoryEntry":
        return cls(slot)

    @property
    def timestamp(self) -> Tuple[int, int, int, int, int, int]:
        """(year within the century, month, day, hour, minute, second), as the slot's save time."""
        return (self.year, self.month, self.day, self.hour, self.minute, self.second)


def _decode_entry(slot: int, raw: bytes) -> DirectoryEntry:
    if raw[0] not in (0, 1):
        raise ValueError(f"directory entry {slot}: used byte {raw[0]}")
    if not raw[0]:
        if any(raw):
            raise ValueError(f"directory entry {slot} is unused but not blank")
        return DirectoryEntry.empty(slot)
    stream = BitStream(bytearray(raw[1:]))
    values = {name: stream.read(width) for name, width in FIELDS}
    entry = DirectoryEntry(slot, True, **values)
    if _encode_entry(entry) != bytes(raw):
        raise ValueError(f"directory entry {slot} has bits outside its fields")
    return entry


def _encode_entry(entry: DirectoryEntry) -> bytes:
    if not entry.used:
        return bytes(ENTRY_SIZE)
    body = bytearray(ENTRY_SIZE - 1)
    stream = BitStream(body)
    for name, width in FIELDS:
        value = getattr(entry, name)
        if not 0 <= value < 1 << width:
            raise ValueError(f"directory entry {entry.slot}: {name}={value} does not fit {width} bits")
        stream.write(value, width)
    return b"\x01" + bytes(body)


@dataclass
class Directory:
    edition: str
    entries: List[DirectoryEntry]
    crc_ok: bool = True

    @classmethod
    def empty(cls, edition: str) -> "Directory":
        return cls(edition, [DirectoryEntry.empty(i) for i in range(_entries(edition))])


def _entries(edition):
    try:
        return ENTRIES[edition]
    except KeyError:
        raise ValueError(f"unknown edition: {edition}") from None


def parse_directory(data: bytes, edition: str) -> Directory:
    count = _entries(edition)
    if len(data) != SIZES[edition]:
        raise ValueError(f"{edition} directory length {len(data)} is not {SIZES[edition]}")
    entries = [_decode_entry(i, data[8 + i * ENTRY_SIZE:8 + (i + 1) * ENTRY_SIZE])
               for i in range(count)]
    used = struct.unpack_from("<I", data, 4)[0]
    if used != sum(e.used for e in entries):
        raise ValueError(f"directory count {used} does not match {sum(e.used for e in entries)} used entries")
    return Directory(edition, entries, integrity.verify(data, "directory", edition))


def serialize_directory(directory: Directory) -> bytes:
    count = _entries(directory.edition)
    if [e.slot for e in directory.entries] != list(range(count)):
        raise ValueError(f"a {directory.edition} directory needs entries for slots 0..{count - 1} in order")
    body = b"".join(_encode_entry(e) for e in directory.entries)
    raw = struct.pack("<II", 0, sum(e.used for e in directory.entries)) + body
    return integrity.apply(raw, "directory", directory.edition)


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _minutes(seconds: int) -> int:
    # Both builds divide the seconds as float32 by 60 and cast to int, truncating. In SRTT
    # (0xb98bb0) the cast is MSVC's x87 sequence, which saves the FPU control word and
    # truncates; SRTTR (0x1402a87a0) uses cvttss2si.
    return int(_f32(_f32(float(seconds)) / 60.0))


def _numbers(text: str, separator: str) -> Tuple[int, int, int]:
    match = re.match(rf"(\d+)\{separator}(\d+)\{separator}(\d+)", text)
    if not match:
        raise ValueError(f"slot time field {text!r} is not three numbers")
    return tuple(int(g) for g in match.groups())


def _utf16(data: bytes, at: int, units: int) -> str:
    return data[at:at + 2 * units].decode("utf-16-le", "replace").split("\0")[0]


def entry_for_slot(slot: Union[Slot, bytes], number: int, base: Optional[DirectoryEntry] = None,
                   autosave: Optional[bool] = None) -> DirectoryEntry:
    """The entry the game would write for ``slot`` saved as slot ``number``.

    ``missions_completed`` and ``live_0c`` come from live game state, not the slot, so they are
    copied from ``base`` (for a conversion, the source edition's entry), or left 0. ``autosave``
    defaults to ``base``'s value, or to whether ``number`` is 0, the autosave slot.
    """
    data = serialize_slot(slot) if isinstance(slot, Slot) else bytes(slot)
    edition = slot.edition if isinstance(slot, Slot) else None
    if edition is None:
        from sr3save.edition import detect_edition
        edition = detect_edition(data)
    u32 = lambda at: struct.unpack_from("<I", data, at)[0]
    progress = layout.load(edition).section("h22_b95e60").offset
    total = u32(progress)
    capacity = (layout.load(edition).section("h22_b95e60").size - 0x10) // 0x10
    if total > capacity:
        raise ValueError(f"progress list count {total} over its capacity {capacity}")
    done = sum(data[progress + 0x10 + 0x10 * i] & 1 for i in range(total))
    month, day, year = _numbers(_utf16(data, 0x72, 9), ".")
    hour, minute, second = _numbers(_utf16(data, 0x60, 9), ":")
    cash = struct.unpack_from("<i", data, 0x4A70)[0]
    if autosave is None:
        autosave = bool(base.autosave) if base is not None else number == 0
    live = {name: getattr(base, name) for name in LIVE_FIELDS} if base is not None else {}
    return DirectoryEntry(
        slot=number, used=True, progress_done=done, progress_total=total,
        minutes_played=_minutes(u32(0xA0)), difficulty=u32(0x2B64), flag_c8=data[0xC8],
        autosave=int(autosave), percent=u32(0x88), version=u32(0x08), mission=u32(0x84),
        month=month, day=day, year=year, hour=hour, minute=minute, second=second,
        cash_dollars=int(cash / 100), level=u32(0x4420), stat_441c=u32(0x441C), **live)
