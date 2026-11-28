"""Convert a Remastered (srttr) slot into an original (srtt) slot, section by section.

``identical`` and ``shifted`` sections are copied. Sections with records (``records.CODECS``) are
decoded, their content IDs remapped through ``layouts/ids.json``, and the halves each pair of lists
splits into are merged and split again by the SRTT writer's rule (docs/re/layout-crosswalk.md):

- owned items and outfit IDs: base-table entries in the flag-0 list, DLC-table entries in flag 1,
  with flag-0 overflow spilling into flag 1;
- saved outfits: flag 1 when any piece is a DLC-table item (SRTT 0x823110), with overflow spilling;
- garage: flag 1 for vehicle indices above 0x67 (SRTT 0xb95870).

The header is rebuilt as SRTT 0xb992e0 writes it. Anything that can't be carried over becomes a
``Diagnostic``. With any diagnostic the result has no data unless ``allow_partial``.
"""

from dataclasses import dataclass
import functools
import json
import struct
from typing import Dict, List, Optional, Set, Tuple

from sr3save import integrity, layout
from sr3save.edition import detect_edition
from sr3save.records import CODECS, CapacityExceeded
from sr3save.slot import Slot, parse_slot, serialize_slot

SRTT_VERSION = 94
SRTT_BUILD = 0xF0F6E          # SRTT 0xb992e0 writes this constant at header +0x10
CHEATS_AT, CHEAT_CAPACITY = 0xCC, 200   # h14 (SRTT 0xb95af0): count, then u32 cheat IDs to 0x3f0
PACK_BITS_AT, PACK_BITS_SIZE = 0xA4, 0x20
# Header +0xa4 is a bitset of the content packages present when the slot was written (SRTT
# 0x481e30). The loader only stores it for a package check (0xbbfc00 → 0xbc0320). It describes
# the install, not the campaign, so the converter keeps only bits the GOG build itself writes:
# the union over all 14 GOG captures and 6 GOG-loaded fixtures.
SRTT_PACK_BITS = bytes.fromhex("00f0ffff0730") + bytes(PACK_BITS_SIZE - 6)
GARAGE_SPLIT = 0x67
DIAGNOSTIC_KINDS = {"unmapped_id", "capacity", "srttr_only", "unresolved_section"}


@dataclass
class Diagnostic:
    section: str
    offset: Optional[int]
    kind: str
    message: str

    def __post_init__(self):
        if self.kind not in DIAGNOSTIC_KINDS:
            raise ValueError(f"unknown diagnostic kind {self.kind!r}")


@dataclass
class ConversionResult:
    data: Optional[bytes]
    diagnostics: List[Diagnostic]


@dataclass(frozen=True)
class ContentIds:
    items: Dict[int, Tuple[int, bool]]      # srttr id -> (srtt id, defined in SRTT's base table)
    outfits: Dict[int, Tuple[int, bool]]
    cheats: Dict[int, int]
    vehicles: Dict[int, int]
    srtt_item_base: Dict[int, bool]
    srttr_only: Set[int]                    # hashed IDs only SRTTR defines


@functools.lru_cache(maxsize=None)
def content_ids() -> ContentIds:
    raw = json.loads((layout.LAYOUTS / "ids.json").read_text())

    def hashed(base_kind, dlc_kind):
        mapping, only = {}, set()
        for kind, base in ((base_kind, True), (dlc_kind, False)):
            for srtt, srttr in raw[kind]:
                if srttr is None:
                    continue
                if srtt is None:
                    only.add(srttr)
                else:
                    mapping[srttr] = (srtt, base)
        return mapping, only

    items, only_items = hashed("item", "item_dlc")
    outfits, only_outfits = hashed("outfit", "outfit_dlc")
    pairs = lambda kind: {r: s for s, r in raw[kind] if s is not None and r is not None}
    colours = pairs("colour")
    if any(s != r for r, s in colours.items()) or len(colours) != len(raw["colour"]):
        # Garage customisation blobs are copied byte for byte, which is only right while every
        # paint keeps its index (docs/re/layout-crosswalk.md).
        raise ValueError("ids.json: vehicle paint indices differ between editions")
    return ContentIds(items, outfits, pairs("cheat"), pairs("vehicle"),
                      {s: base for s, base in items.values()},
                      only_items | only_outfits | {r for s, r in raw["cheat"] if s is None})


class _Context:
    def __init__(self, source: Slot, ids: ContentIds):
        self.src, self.ids, self.diagnostics = source, ids, []
        self.src_layout = layout.load("srttr")

    def report(self, section, offset, kind, message):
        self.diagnostics.append(Diagnostic(section, offset, kind, message))

    def decode(self, section):
        return CODECS[section].decode("srttr", self.src.sections[section])

    def array(self, section, records, kind, array):
        """[(record, absolute source offset)] for one array of a decoded srttr section."""
        codec = CODECS[section]
        start = self.src_layout.section(section).offset + codec.array_offset("srttr", array)
        members = [r for r in records if r["kind"] == kind]
        size = next(seg[3].size for seg in codec.specs["srttr"] if seg[0] == "array" and seg[1] == array)
        return [(r, start + i * size) for i, r in enumerate(members)]

    def check_srttr_fields(self, section, header):
        """SRTTR-only header fields must be empty. Self-pointers are runtime values the loader
        overwrites, and ``*_slack`` is writer residue past a count: neither is save data."""
        for key, value in header.items():
            if key.startswith("srttr_") and not key.endswith(("_slack", "_self_ptr")) and _nonzero(value):
                self.report(section, None, "srttr_only", f"{key} = {_show(value)} has no SRTT field")


def _nonzero(value):
    return any(value) if isinstance(value, (bytes, bytearray)) else bool(value)


def _show(value):
    return value.hex() if isinstance(value, (bytes, bytearray)) else hex(value)


def _header(records):
    return next(r for r in records if r["kind"] == "header")


def _split(ctx, entries, lists, overflow_section):
    """Put each (record, goes_to_alt) into lists[0] or lists[1] in order, spilling a full first
    list into the second, as the SRTT writers do."""
    (first, first_cap), (second, second_cap) = lists
    for record, alt in entries:
        if not alt and len(first) < first_cap:
            first.append(record)
        elif len(second) < second_cap:
            second.append(record)
        else:
            ctx.report(overflow_section, None, "capacity",
                       f"{len(entries)} records exceed {first_cap} + {second_cap}")
            return


def _owned_items(ctx, out):
    wardrobe, alt = ctx.decode("wardrobe"), ctx.decode("wardrobe_alt")
    alt_header = _header(alt)
    ctx.check_srttr_fields("wardrobe_alt", alt_header)
    entries = []
    for section, records in (("wardrobe", wardrobe), ("wardrobe_alt", alt)):
        for record, offset in ctx.array(section, records, "item", "items"):
            mapped = ctx.ids.items.get(record["id"])
            if mapped is None:
                ctx.report(section, offset, "unmapped_id", f"owned item {record['id']:#010x} has no SRTT item")
                continue
            entries.append((dict(record, id=mapped[0]), not mapped[1]))
    base, dlc = [], []
    _split(ctx, entries, ((base, 0x800), (dlc, 0x800)), "wardrobe_alt")
    out["wardrobe"] = CODECS["wardrobe"].encode("srtt", [{"kind": "header"}] + base)
    out["wardrobe_alt"] = CODECS["wardrobe_alt"].encode(
        "srtt", [{"kind": "header", "version": alt_header["version"]}] + dlc)


def _remap_pieces(ctx, section, outfit, offset):
    pieces, dlc = [], False
    for piece in outfit["pieces"]:
        mapped = ctx.ids.items.get(piece["id"])
        if mapped is None:
            ctx.report(section, offset, "unmapped_id",
                       f"saved outfit {outfit['name']!r} piece {piece['id']:#010x} has no SRTT item")
            continue
        pieces.append(dict(piece, id=mapped[0]))
        dlc |= not mapped[1]
    return {"kind": "saved_outfit", "name": outfit["name"], "pieces": pieces,
            "flag": outfit["flag"], "unk": 0}, dlc


def _outfits(ctx, out, h28):
    outfit = ctx.decode("outfit")
    saved = ctx.decode("saved_outfits")
    ctx.check_srttr_fields("outfit", _header(outfit))
    ids = []
    for section, records in (("outfit", outfit), ("h28_state", h28)):
        for record, offset in ctx.array(section, records, "outfit_item", "ids"):
            mapped = ctx.ids.outfits.get(record["id"])
            if mapped is None:
                ctx.report(section, offset, "unmapped_id", f"outfit {record['id']:#010x} has no SRTT outfit")
                continue
            ids.append(({"kind": "outfit_item", "id": mapped[0]}, not mapped[1]))
    cap = CODECS["outfit"].specs["srtt"][0][2]
    base_ids, dlc_ids = [], []
    _split(ctx, ids, ((base_ids, cap), (dlc_ids, cap)), "h28_state")

    outfits = []
    for section, records in (("saved_outfits", saved), ("h28_state", h28)):
        for record, offset in ctx.array(section, records, "saved_outfit", "outfits"):
            for key, value in record.items():
                if key.startswith("srttr_pad") and value:
                    ctx.report(section, offset, "srttr_only", f"saved outfit {key} = {value:#x}")
            outfits.append(_remap_pieces(ctx, section, record, offset))
    base_saved, dlc_saved = [], []
    _split(ctx, outfits, ((base_saved, 32), (dlc_saved, 32)), "h28_state")

    out["outfit"] = CODECS["outfit"].encode("srtt", [{"kind": "header"}] + base_ids)
    out["saved_outfits"] = CODECS["saved_outfits"].encode("srtt", [{"kind": "header"}] + base_saved)
    return dlc_ids, dlc_saved


def _h28_state(ctx, out, h28, dlc_ids, dlc_saved):
    header = _header(h28)
    ctx.check_srttr_fields("h28_state", header)
    keep = {"kind": "header", "state": header["state"], "block_308": header["block_308"],
            "pad_ids": header["pad_ids"]}
    others = [r for r in h28 if r["kind"] in ("status", "table")]
    out["h28_state"] = CODECS["h28_state"].encode("srtt", [keep] + others + dlc_ids + dlc_saved)


def _garage(ctx, out):
    garage, alt = ctx.decode("garage"), ctx.decode("garage_alt")
    header, alt_header = _header(garage), _header(alt)
    ctx.check_srttr_fields("garage", header)
    entries = []
    for section, records in (("garage", garage), ("garage_alt", alt)):
        for record, offset in ctx.array(section, records, "vehicle", "vehicles"):
            index = ctx.ids.vehicles.get(record["vehicle"])
            if index is None:
                ctx.report(section, offset, "unmapped_id", f"vehicle index {record['vehicle']} has no SRTT vehicle")
                continue
            entries.append((dict(record, vehicle=index), index > GARAGE_SPLIT))
    base = [r for r, alt_list in entries if not alt_list]
    dlc = [r for r, alt_list in entries if alt_list]
    for section, records, cap in (("garage", base, 152), ("garage_alt", dlc, 20)):
        if len(records) > cap:
            ctx.report(section, None, "capacity", f"{len(records)} vehicles exceed {cap}")
            del records[cap:]
    counter = max(header["counter"], len(base))
    out["garage"] = CODECS["garage"].encode("srtt", [{"kind": "header", "counter": counter}] + base)
    out["garage_alt"] = CODECS["garage_alt"].encode(
        "srtt", [{"kind": "header", "pad": alt_header["pad"], "tail": alt_header["tail"]}] + dlc)


def _h29(ctx, out):
    data = _header(ctx.decode("h29_b96190"))["data"]
    if any(data):
        # SRTTR copies this block past the end of its build buffer, so the file holds only its
        # first 0x8b8 bytes and the rest cannot be recovered.
        ctx.report("h29_b96190", ctx.src_layout.section("h29_b96190").offset, "unresolved_section",
                   "SRTTR truncates this block; its tail is lost")
    out["h29_b96190"] = CODECS["h29_b96190"].encode("srtt", [{"kind": "header", "data": data}])


def _header_section(ctx, raw):
    header = bytearray(raw)
    struct.pack_into("<III", header, 0x08, SRTT_VERSION, 1, SRTT_BUILD)
    pack_bits = header[PACK_BITS_AT:PACK_BITS_AT + PACK_BITS_SIZE]
    header[PACK_BITS_AT:PACK_BITS_AT + PACK_BITS_SIZE] = bytes(a & b for a, b in zip(pack_bits, SRTT_PACK_BITS))
    count = struct.unpack_from("<I", header, CHEATS_AT)[0]
    if count > CHEAT_CAPACITY:
        ctx.report("header", CHEATS_AT, "capacity", f"{count} cheats exceed {CHEAT_CAPACITY}")
        count = CHEAT_CAPACITY
    cheats = []
    for i, cheat in enumerate(struct.unpack_from(f"<{count}I", header, CHEATS_AT + 4)):
        mapped = ctx.ids.cheats.get(cheat)
        if mapped is None:
            ctx.report("header", CHEATS_AT + 4 + 4 * i, "unmapped_id", f"cheat {cheat:#010x} has no SRTT cheat")
        else:
            cheats.append(mapped)
    struct.pack_into("<I", header, CHEATS_AT, len(cheats))
    end = CHEATS_AT + 4 + 4 * CHEAT_CAPACITY
    header[CHEATS_AT + 4:end] = struct.pack(f"<{len(cheats)}I", *cheats) + bytes(4 * (CHEAT_CAPACITY - len(cheats)))
    return bytes(header)


def _scan_srttr_only(ctx, name, raw):
    """Flag any aligned word of a copied section that is an ID only SRTTR defines, such as a worn
    Remastered-only item in the player's appearance."""
    base = ctx.src_layout.section(name).offset
    for at in range(0, len(raw) - 3, 4):
        word = struct.unpack_from("<I", raw, at)[0]
        if word in ctx.ids.srttr_only:
            ctx.report(name, base + at, "srttr_only", f"Remastered-only content ID {word:#010x}")


RECORD_SECTIONS = {"wardrobe", "wardrobe_alt", "outfit", "saved_outfits", "garage", "garage_alt",
                   "h28_state", "h29_b96190"}


def convert_slot(src: bytes, allow_partial: bool = False) -> ConversionResult:
    if detect_edition(src) != "srttr":
        raise ValueError("convert_slot needs a Remastered (srttr) slot")
    ctx = _Context(parse_slot(src), content_ids())
    dst_layout = layout.load("srtt")
    out: Dict[str, bytes] = {}
    for entry in layout.crosswalk():
        if entry.srtt is None:
            if any(ctx.src.sections[entry.srttr]):
                ctx.report(entry.srttr, ctx.src_layout.section(entry.srttr).offset, "srttr_only",
                           "section has no SRTT counterpart")
            continue
        size = dst_layout.section(entry.srtt).size
        if entry.srttr is None:
            out[entry.srtt] = bytes(size)
            continue
        if entry.section in RECORD_SECTIONS:
            continue
        raw = ctx.src.sections[entry.srttr]
        if entry.relation in ("identical", "shifted") and len(raw) == size:
            _scan_srttr_only(ctx, entry.srttr, raw)
            out[entry.srtt] = _header_section(ctx, raw) if entry.srtt == "header" else raw
        else:
            ctx.report(entry.srttr, ctx.src_layout.section(entry.srttr).offset, "unresolved_section",
                       f"{entry.relation} section with no converter")
            out[entry.srtt] = bytes(size)
    try:
        _owned_items(ctx, out)
        h28 = ctx.decode("h28_state")
        dlc_ids, dlc_saved = _outfits(ctx, out, h28)
        _h28_state(ctx, out, h28, dlc_ids, dlc_saved)
        _garage(ctx, out)
        _h29(ctx, out)
    except CapacityExceeded as exc:
        ctx.report(exc.section, None, "capacity", str(exc))
        return ConversionResult(None, ctx.diagnostics)
    data = serialize_slot(Slot("srtt", out))
    return ConversionResult(None if ctx.diagnostics and not allow_partial else data, ctx.diagnostics)
