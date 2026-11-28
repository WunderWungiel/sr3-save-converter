"""The profile ``sr3DEF_PROFILE`` (see docs/re/companions.md).

Both games write the in-memory profile struct as it is (SRTT 0x704d30 -> 0x704cc0, SRTTR
0x1402dff70 -> 0x1402df160), so the layout comes from the code that uses the struct. It has four
parts:

* ``0x0000``: two 4 KB pages of tracked stats, one length-prefixed record per ``stats.xtbl`` entry
  (writer SRTT 0x70fef0, reader 0x710aa0). They feed achievements and are the profile's progress.
* ``0x2000``: the versioned stats block (SRTT version 0x10, SRTTR 0x11) with the game options,
  two co-op settings and two further blocks, in an order that differs between editions.
* ``0x3000``: page lengths, the stats block's size and pointer, a save timestamp and state flags.
* after the header: the key-binding table (SRTT 0x7cd5b0, 0x705360; SRTTR 0x1402df510).

Field names are shared between editions. A field only one edition has carries an ``srtt_`` or
``srttr_`` prefix. Writer residue past a used length or count is kept in ``*_slack`` fields.
"""

import struct
from dataclasses import dataclass, field
from typing import Dict, List, Set

PAGE_SIZE = 0x1000
PAGES = 2
BLOCK_AT, BLOCK_REGION = 0x2000, 0x1000
HEADER_AT = 0x3000
KEY_BINDING_SIZE, PAD_BINDING_SIZE, PAD_BINDINGS = 20, 40, 34
STATS_VERSION = {"srtt": 0x10, "srttr": 0x11}
BINDINGS_AT = {"srtt": 0x301C, "srttr": 0x3024}
# Key-binding capacity by file length. SRTTR build 7026541 has 162. Older Remastered builds wrote 161.
CAPACITY_BY_SIZE = {"srtt": {16968: 164}, "srttr": {16936: 162, 16920: 161}}
SIZES = {edition: set(sizes) for edition, sizes in CAPACITY_BY_SIZE.items()}
PROGRESS_FIELDS = frozenset({"tracked_stats"})
KEY_BINDING_FIELDS = ("action", "input_a", "input_b", "mod_a", "mod_b")

# Stats block fields as (name, offset, size in bytes). Integer fields are 4 or 8 bytes; the rest are
# kept as bytes. The block's tail up to the stored block size follows as ``<edition>_block_tail``.
BLOCK_FIELDS = {
    "srtt": (
        ("stats_version", 0x00, 4),
        ("game_options", 0x04, 0x64),        # version 5 and 24 words (0x840190, applied by 0x840380)
        ("coop_a", 0x68, 4),                 # 0x7017b0 / 0x702010
        ("coop_b", 0x6C, 4),                 # 0x7017a0 / 0x701fe0
        ("srtt_online", 0x70, 0xB4),         # 0xbd9e90 from 0x5e51d48, the online-service block
        ("unidentified_a8", 0x124, 0xA8),    # 0x6e33f0 from 0x48fb220
        ("srtt_flag_1cc", 0x1CC, 1),
    ),
    "srttr": (
        ("stats_version", 0x00, 4),
        ("srttr_pad_04", 0x04, 4),
        ("srttr_word_08", 0x08, 8),          # always 0x141, set by 0x1402df220
        ("coop_a", 0x10, 4),                 # 0x1402dbf80 / 0x1402db6f0
        ("coop_b", 0x14, 4),                 # 0x1402dbf90 / 0x1402db7e0
        ("unidentified_a8", 0x18, 0xA8),     # 0x140262920
        ("game_options", 0xC0, 0x84),        # version 5 and 32 words (0x1404025a0)
    ),
}
BLOCK_TAIL_AT = {"srtt": 0x1CD, "srttr": 0x144}
BYTE_FIELDS = {"game_options", "srtt_online", "unidentified_a8"}

# Header fields after the page lengths as (name, offset, struct format).
HEADER_FIELDS = {
    "srtt": (
        ("stats_block_size", 0x3008, "<I"), ("stats_block_ptr", 0x300C, "<I"),
        ("saved_time", 0x3010, "<Q"), ("loaded", 0x3018, "<B"), ("save_pending", 0x3019, "<B"),
        ("refresh_stats", 0x301A, "<B"), ("flags_pad", 0x301B, "<B"),
    ),
    "srttr": (
        ("stats_block_size", 0x3008, "<I"), ("srttr_pad_300c", 0x300C, "<I"),
        ("stats_block_ptr", 0x3010, "<Q"), ("saved_time", 0x3018, "<Q"), ("loaded", 0x3020, "<B"),
        ("save_pending", 0x3021, "<B"), ("refresh_stats", 0x3022, "<B"), ("flags_pad", 0x3023, "<B"),
    ),
}


@dataclass
class Profile:
    edition: str
    fields: Dict[str, object]
    progress_fields: Set[str] = field(default_factory=lambda: set(PROGRESS_FIELDS))


def _check_edition(edition):
    if edition not in SIZES:
        raise ValueError(f"unknown edition: {edition}")


def _bindings_layout(edition, capacity):
    """(key bindings offset, alignment padding offset and size, pad bindings offset, end)."""
    keys = BINDINGS_AT[edition] + 12
    after = keys + capacity * KEY_BINDING_SIZE
    align = (-after) % 8 if edition == "srttr" else 0
    pads = after + align
    return keys, after, align, pads, pads + PAD_BINDINGS * PAD_BINDING_SIZE


# --- parse --------------------------------------------------------------------------------------

def parse_profile(data: bytes, edition: str) -> Profile:
    _check_edition(edition)
    capacity = CAPACITY_BY_SIZE[edition].get(len(data))
    if capacity is None:
        raise ValueError(f"{edition} profile length {len(data)} is not one of {sorted(SIZES[edition])}")
    f: Dict[str, object] = {"key_binding_capacity": capacity}

    stats, slack = [], []
    for page in range(PAGES):
        used = struct.unpack_from("<I", data, HEADER_AT + 4 * page)[0]
        if used > PAGE_SIZE:
            raise ValueError(f"stats page {page} length {used} exceeds {PAGE_SIZE}")
        base, at = page * PAGE_SIZE, 0
        while at < used:
            n = data[base + at]
            if at + 1 + n > used:
                raise ValueError(f"stats page {page}: record at {at} runs past the page length")
            stats.append(bytes(data[base + at + 1:base + at + 1 + n]))
            at += 1 + n
        slack.append(bytes(data[base + used:base + PAGE_SIZE]))
    f["tracked_stats"], f["tracked_stats_slack"] = stats, slack

    for name, offset, fmt in HEADER_FIELDS[edition]:
        f[name] = struct.unpack_from(fmt, data, offset)[0]
    size = f["stats_block_size"]
    if f.get("srttr_pad_300c"):
        raise ValueError("SRTTR stats block size is wider than 32 bits")
    tail_at = BLOCK_TAIL_AT[edition]
    if size < tail_at or size > BLOCK_REGION:
        raise ValueError(f"stats block size {size:#x} is outside {tail_at:#x}..{BLOCK_REGION:#x}")
    block = data[BLOCK_AT:BLOCK_AT + BLOCK_REGION]
    for name, offset, width in BLOCK_FIELDS[edition]:
        raw = bytes(block[offset:offset + width])
        f[name] = raw if name in BYTE_FIELDS else int.from_bytes(raw, "little")
    if f["stats_version"] != STATS_VERSION[edition]:
        raise ValueError(f"{edition} stats block version {f['stats_version']:#x}, "
                         f"expected {STATS_VERSION[edition]:#x}")
    f[f"{edition}_block_tail"] = bytes(block[tail_at:size])
    f["stats_block_slack"] = bytes(block[size:])

    at = BINDINGS_AT[edition]
    f["bindings_version"], keys_used, pads_used = struct.unpack_from("<3I", data, at)
    keys, after, align, pads, end = _bindings_layout(edition, capacity)
    if keys_used > capacity or pads_used > PAD_BINDINGS:
        raise ValueError(f"binding counts {keys_used}/{pads_used} exceed {capacity}/{PAD_BINDINGS}")
    f["key_bindings"] = [
        dict(zip(KEY_BINDING_FIELDS, struct.unpack_from("<5i", data, keys + i * KEY_BINDING_SIZE)))
        for i in range(keys_used)]
    f["key_bindings_slack"] = bytes(data[keys + keys_used * KEY_BINDING_SIZE:after])
    if edition == "srttr":
        f["srttr_bindings_align"] = bytes(data[after:pads])
    f["pad_bindings"] = [bytes(data[pads + i * PAD_BINDING_SIZE:pads + (i + 1) * PAD_BINDING_SIZE])
                         for i in range(pads_used)]
    f["pad_bindings_slack"] = bytes(data[pads + pads_used * PAD_BINDING_SIZE:end])
    assert end == len(data)
    return Profile(edition, f)


# --- serialize ----------------------------------------------------------------------------------

def _put(out, offset, raw, width, name):
    raw = bytes(raw)
    if len(raw) > width:
        raise ValueError(f"profile field {name} is {len(raw)} bytes, room for {width}")
    out[offset:offset + len(raw)] = raw


def _pack_stats(out, records, slack):
    page, used, lengths = 0, 0, [0] * PAGES
    for i, record in enumerate(records):
        if len(record) > 0xFF:
            raise ValueError(f"tracked stat {i} is {len(record)} bytes, more than 255")
        # The writer moves to the next page when the record would end past 0xfff (0x70fef0).
        if used + 1 + len(record) > 0xFFF:
            lengths[page], page, used = used, page + 1, 0
            if page == PAGES:
                raise ValueError("tracked stats do not fit in two pages")
        base = page * PAGE_SIZE + used
        out[base] = len(record)
        out[base + 1:base + 1 + len(record)] = record
        used += 1 + len(record)
    lengths[page] = used
    for p in range(PAGES):
        tail = bytes(slack[p]) if p < len(slack) else b""
        room = PAGE_SIZE - lengths[p]
        out[p * PAGE_SIZE + lengths[p]:(p + 1) * PAGE_SIZE] = tail[:room].ljust(room, b"\0")
        struct.pack_into("<I", out, HEADER_AT + 4 * p, lengths[p])


def serialize_profile(profile: Profile) -> bytes:
    edition, f = profile.edition, profile.fields
    _check_edition(edition)
    capacity = f.get("key_binding_capacity", max(CAPACITY_BY_SIZE[edition].values()))
    keys, after, align, pads, end = _bindings_layout(edition, capacity)
    if end not in SIZES[edition]:
        raise ValueError(f"{edition} profile has no layout for {capacity} key bindings")
    out = bytearray(end)

    _pack_stats(out, f.get("tracked_stats", []), f.get("tracked_stats_slack", ()))

    tail_at = BLOCK_TAIL_AT[edition]
    tail = bytes(f.get(f"{edition}_block_tail", b""))
    size = tail_at + len(tail)
    for name, offset, fmt in HEADER_FIELDS[edition]:
        value = size if name == "stats_block_size" else f.get(name, 0)
        struct.pack_into(fmt, out, offset, value)
    block = bytearray(BLOCK_REGION)
    for name, offset, width in BLOCK_FIELDS[edition]:
        value = f.get(name, STATS_VERSION[edition] if name == "stats_version" else 0)
        raw = value if name in BYTE_FIELDS else int(value).to_bytes(width, "little")
        _put(block, offset, raw, width, name)
    _put(block, tail_at, tail, BLOCK_REGION - tail_at, f"{edition}_block_tail")
    _put(block, size, f.get("stats_block_slack", b""), BLOCK_REGION - size, "stats_block_slack")
    out[BLOCK_AT:BLOCK_AT + BLOCK_REGION] = block

    key_bindings, pad_bindings = f.get("key_bindings", []), f.get("pad_bindings", [])
    if len(key_bindings) > capacity or len(pad_bindings) > PAD_BINDINGS:
        raise ValueError(f"{len(key_bindings)}/{len(pad_bindings)} bindings exceed "
                         f"{capacity}/{PAD_BINDINGS}")
    struct.pack_into("<3I", out, BINDINGS_AT[edition], f.get("bindings_version", 5),
                     len(key_bindings), len(pad_bindings))
    for i, binding in enumerate(key_bindings):
        struct.pack_into("<5i", out, keys + i * KEY_BINDING_SIZE,
                         *(binding.get(k, 0) for k in KEY_BINDING_FIELDS))
    used = keys + len(key_bindings) * KEY_BINDING_SIZE
    _put(out, used, f.get("key_bindings_slack", b""), after - used, "key_bindings_slack")
    _put(out, after, f.get("srttr_bindings_align", b""), align, "srttr_bindings_align")
    for i, raw in enumerate(pad_bindings):
        if len(raw) != PAD_BINDING_SIZE:
            raise ValueError(f"pad binding {i} is {len(raw)} bytes, not {PAD_BINDING_SIZE}")
        out[pads + i * PAD_BINDING_SIZE:pads + (i + 1) * PAD_BINDING_SIZE] = raw
    used = pads + len(pad_bindings) * PAD_BINDING_SIZE
    _put(out, used, f.get("pad_bindings_slack", b""), end - used, "pad_bindings_slack")
    return bytes(out)
