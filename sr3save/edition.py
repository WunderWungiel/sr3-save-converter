"""Tell the original game's slots from the Remastered ones by their header version word."""

import struct

VERSION_OFFSET = 0x08
EDITIONS = {94: "srtt", 101: "srttr"}


class UnknownVersion(ValueError):
    """The slot header carries a version word this package does not know."""


def detect_edition(slot: bytes) -> str:
    if len(slot) < VERSION_OFFSET + 4:
        raise UnknownVersion(f"slot too short for a header: {len(slot)} bytes")
    version = struct.unpack_from("<I", slot, VERSION_OFFSET)[0]
    try:
        return EDITIONS[version]
    except KeyError:
        raise UnknownVersion(f"unknown slot version {version}") from None
