"""Integrity words of slots and directories (see docs/re/integrity.md)."""

import struct
import zlib

# Both editions build a slot in a 0x1aa00-byte zeroed buffer, CRC everything after the first word,
# and write only the first 108,776 bytes. The unwritten tail is zero.
SLOT_BUFFER = 0x1AA00
COVERAGE_START = {"slot": 4, "directory": 8}
EDITIONS = {"srtt", "srttr"}


def crc(data: bytes, seed: int = 0) -> int:
    """The games' CRC-32: reflected, polynomial 0xEDB88320, caller seed, no final inversion."""
    return zlib.crc32(data, seed ^ 0xFFFFFFFF) ^ 0xFFFFFFFF


def _check(role, edition):
    if edition not in EDITIONS:
        raise ValueError(f"unknown edition: {edition}")
    if role == "profile":
        raise ValueError("profiles carry no integrity word")
    if role not in COVERAGE_START:
        raise ValueError(f"unknown role: {role}")


def compute(data: bytes, role: str, edition: str) -> int:
    _check(role, edition)
    value = crc(data[COVERAGE_START[role]:])
    if role == "slot" and len(data) < SLOT_BUFFER:
        value = zlib.crc32(bytes(SLOT_BUFFER - len(data)), value ^ 0xFFFFFFFF) ^ 0xFFFFFFFF
    return value


def verify(data: bytes, role: str, edition: str) -> bool:
    return len(data) >= 4 and struct.unpack_from("<I", data)[0] == compute(data, role, edition)


def apply(data: bytes, role: str, edition: str) -> bytes:
    return struct.pack("<I", compute(data, role, edition)) + bytes(data[4:])
