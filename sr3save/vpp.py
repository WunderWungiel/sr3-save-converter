"""Read version-6 packfiles (``*.vpp_pc``) of both editions.

Both games use packfile version 6, but each build lays it out for its own word size:

| | SRTT (x86) | SRTTR (x64) |
|---|---|---|
| Header block | 0x800 bytes | 0x1000 bytes |
| Header fields from 0x14c | u32 flags, then u32 sector, file count, file size, directory size, name size, data size, compressed size | u32 flags, then u64 sector, file count, file size, directory size, name size, data size, compressed size |
| Directory entry | 6 × u32 (24 bytes) | 6 × u64 (48 bytes) |
| Block alignment | 0x800 | 0x1000 |
| Compression (flag bit 0) | one zlib stream per file, ending at a flush point with no final block | LZ4 blocks per file, each behind a 16-byte chunk header |

An entry is: name offset (into the name table), sector, offset in the uncompressed data, size,
compressed size, and a runtime pointer slot. The directory, the name table and the data each start
on the block alignment. With compression, each file's compressed bytes also start on it.
An SRTTR chunk header is u32 ``0x0feedbee``, u32 ``0x00badbee``, u32 compressed length,
u32 uncompressed length.
"""

from dataclasses import dataclass
from pathlib import Path
import struct
from typing import List
import zlib

MAGIC = 0x51890ACE
VERSION = 6
CHUNK_MAGIC = (0x0FEEDBEE, 0x00BADBEE)
FLAG_COMPRESSED = 0x1
FLAG_CONDENSED = 0x2


@dataclass(frozen=True)
class Header:
    wide: bool          # True for the x64 (SRTTR) layout
    flags: int
    count: int
    directory_size: int
    names_size: int
    data_size: int
    compressed_size: int

    @property
    def align(self) -> int:
        return 0x1000 if self.wide else 0x800

    @property
    def entry_size(self) -> int:
        return 48 if self.wide else 24


@dataclass(frozen=True)
class VppEntry:
    name: str
    offset: int             # in the uncompressed data
    size: int
    compressed_size: int
    file_offset: int        # where this entry's stored bytes start in the packfile


def _align(value, to):
    return (value + to - 1) // to * to


def parse_header(raw: bytes) -> Header:
    magic, version = struct.unpack_from("<II", raw)
    if magic != MAGIC:
        raise ValueError(f"not a packfile (magic {magic:#x})")
    if version != VERSION:
        raise ValueError(f"packfile version {version} is not {VERSION}")
    flags = struct.unpack_from("<I", raw, 0x14C)[0]
    # x86: u32 sector at 0x150, then u32 count and sizes. x64: u64 sector at 0x150, u64 count at
    # 0x158, u64 sizes from 0x160. The x86 directory size at 0x15c is never 0, the x64 count's high
    # half always is.
    if struct.unpack_from("<I", raw, 0x15C)[0] == 0:
        count, _file_size, directory, names, data, compressed = struct.unpack_from("<6Q", raw, 0x158)
        wide = True
    else:
        count, _file_size, directory, names, data, compressed = struct.unpack_from("<6I", raw, 0x154)
        wide = False
    header = Header(wide, flags, count, directory, names, data, compressed)
    if directory != count * header.entry_size:
        raise ValueError(f"directory of {directory} bytes for {count} entries")
    return header


def entries(path: Path) -> List[VppEntry]:
    with open(path, "rb") as f:
        header = parse_header(f.read(0x200))
        start = header.align
        f.seek(start)
        directory = f.read(header.directory_size)
        names_at = _align(start + header.directory_size, header.align)
        f.seek(names_at)
        names = f.read(header.names_size)
    data_at = _align(names_at + header.names_size, header.align)
    if header.flags & FLAG_CONDENSED:
        raise ValueError(f"{path.name}: condensed packfiles are not supported")
    form = "<6Q" if header.wide else "<6I"
    result, stored_at = [], data_at
    for i in range(header.count):
        name_at, _sector, offset, size, csize, _ptr = struct.unpack_from(form, directory, i * header.entry_size)
        name = names[name_at:names.index(b"\0", name_at)].decode("ascii")
        compressed = header.flags & FLAG_COMPRESSED
        file_offset = stored_at if compressed else data_at + offset
        result.append(VppEntry(name, offset, size, csize if compressed else size, file_offset))
        if compressed:
            stored_at = _align(stored_at + csize, header.align)
    return result


def read(path: Path, entry: VppEntry) -> bytes:
    with open(path, "rb") as f:
        header = parse_header(f.read(0x200))
        f.seek(entry.file_offset)
        stored = f.read(entry.compressed_size)
    if len(stored) != entry.compressed_size:
        raise ValueError(f"{entry.name}: packfile truncated")
    if not header.flags & FLAG_COMPRESSED:
        return stored
    if not header.wide:
        # The streams end at a flush point without a final block, so zlib.decompress() refuses them.
        out = zlib.decompressobj().decompress(stored)
    else:
        out, at = bytearray(), 0
        while len(out) < entry.size:
            m1, m2, clen, ulen = struct.unpack_from("<IIII", stored, at)
            if (m1, m2) != CHUNK_MAGIC:
                raise ValueError(f"{entry.name}: bad chunk header at {at:#x}")
            out += lz4_block(stored[at + 16:at + 16 + clen], ulen)
            at += 16 + clen
        out = bytes(out)
    if len(out) != entry.size:
        raise ValueError(f"{entry.name}: {len(out)} bytes unpacked, directory says {entry.size}")
    return out


def lz4_block(src: bytes, size: int) -> bytes:
    """Decode one raw LZ4 block that unpacks to exactly ``size`` bytes."""
    out = bytearray()
    i, n = 0, len(src)
    while i < n:
        token = src[i]
        i += 1
        length = token >> 4
        if length == 15:
            while True:
                b = src[i]
                i += 1
                length += b
                if b != 255:
                    break
        out += src[i:i + length]
        i += length
        if i >= n:
            break
        offset = src[i] | src[i + 1] << 8
        i += 2
        if offset == 0 or offset > len(out):
            raise ValueError(f"lz4: bad match offset {offset}")
        length = token & 15
        if length == 15:
            while True:
                b = src[i]
                i += 1
                length += b
                if b != 255:
                    break
        length += 4
        start = len(out) - offset
        if length <= offset:
            out += out[start:start + length]
        else:
            for k in range(length):
                out.append(out[start + k])
    if len(out) != size:
        raise ValueError(f"lz4: {len(out)} bytes decoded, expected {size}")
    return bytes(out)
