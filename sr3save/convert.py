"""Convert a Remastered (srttr) slot into an original (srtt) slot, section by section.

``identical`` and ``shifted`` sections are copied. Sections with records (``records.CODECS``) are
decoded, their content IDs remapped through ``layouts/ids.json``, and the halves each pair of lists
splits into are merged and split again by the SRTT writer's rule (docs/re/layout-crosswalk.md):

- owned items and outfit IDs: base-table entries in the flag-0 list, DLC-table entries in flag 1,
  with flag-0 overflow spilling into flag 1;
- saved outfits: flag 1 when any piece is a DLC-table item (SRTT 0x823110), with overflow spilling;
- garage: flag 1 for vehicle indices above 0x67 (SRTT 0xb95870). Each customisation blob is
  decoded with SRTTR's table for the vehicle and re-encoded with SRTT's (``vehcust``), and the
  record's variant indices are mapped by variant name.

The header is rebuilt as SRTT 0xb992e0 writes it. Anything that can't be carried over becomes a
``Diagnostic``. With any diagnostic the result has no data unless ``allow_partial``.
"""

from dataclasses import dataclass
import functools
import json
from pathlib import Path
import re
import struct
from typing import Dict, List, Optional, Set, Tuple

from sr3save import integrity, layout, locations, vehcust
from sr3save.directory import Directory, entry_for_slot, parse_directory, serialize_directory
from sr3save.profile import Profile, parse_profile, serialize_profile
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
DIAGNOSTIC_KINDS = {"unmapped_id", "capacity", "srttr_only", "unresolved_section",
                    "missing_companion", "dangling_entry", "shared_profile"}
# Kinds that describe the input set rather than a value lost in conversion. They make the output
# partial (CLI exit 2) but don't block writing it.
INPUT_KINDS = {"missing_companion", "dangling_entry", "shared_profile"}


@dataclass
class Diagnostic:
    section: str
    offset: Optional[int]
    kind: str
    message: str
    file: Optional[str] = None      # output file name, set by convert_set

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
    srtt_unlockables: Set[int]              # every unlockable SRTT loads (base, patch and DLC)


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
        # vehcust carries paint indices over unchanged, which is only right while every paint
        # keeps its index (docs/re/layout-crosswalk.md).
        raise ValueError("ids.json: vehicle paint indices differ between editions")
    return ContentIds(items, outfits, pairs("cheat"), pairs("vehicle"),
                      {s: base for s, base in items.values()},
                      only_items | only_outfits | {r for s, r in raw["cheat"] if s is None},
                      {s for s, r in raw["unlockable"] if s is not None})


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
            converted = _garage_vehicle(ctx, section, offset, record, index)
            if converted is not None:
                entries.append((converted, index > GARAGE_SPLIT))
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


NO_VARIANT = 0xFFFF


def _variant(ctx, section, offset, source, index, value, field):
    """Map a record's variant index (+0x0e base, +0x10 look) by variant name."""
    if value == NO_VARIANT or (vehcust.table("srttr", source) is None and vehcust.table("srtt", index) is None):
        return value
    name = vehcust.variant_name("srttr", source, value)
    mapped = None if name is None else vehcust.variant_index("srtt", index, name)
    if mapped is None:
        ctx.report(section, offset, "unmapped_id",
                   f"vehicle {source} {field} variant {value} has no SRTT variant; using the first")
        return 0
    return mapped


def _garage_vehicle(ctx, section, offset, record, index):
    """The SRTT record for one SRTTR garage record, or None when it can't be carried over."""
    source = record["vehicle"]
    try:
        fields = vehcust.decode("srttr", source, record["custom"])
    except vehcust.BlobError as e:
        ctx.report(section, offset, "unresolved_section", f"vehicle {source} customisation: {e}")
        return None
    fields, problems = vehcust.translate(fields, source, dst_vehicle=index)
    for problem in problems:
        ctx.report(section, offset, "unmapped_id", f"vehicle {source}: {problem}")
    try:
        custom = vehcust.encode("srtt", index, fields)
    except vehcust.BlobError as e:
        ctx.report(section, offset, "capacity", f"vehicle {source} customisation: {e}")
        return None
    return dict(record, vehicle=index, custom=custom,
                unk_0e=_variant(ctx, section, offset, source, index, record["unk_0e"], "base"),
                unk_10=_variant(ctx, section, offset, source, index, record["unk_10"], "look"))


def _h29(ctx, out):
    data = _header(ctx.decode("h29_b96190"))["data"]
    if any(data):
        # SRTTR copies this block past the end of its build buffer, so the file holds only its
        # first 0x8b8 bytes and the rest cannot be recovered.
        ctx.report("h29_b96190", ctx.src_layout.section("h29_b96190").offset, "unresolved_section",
                   "SRTTR truncates this block; its tail is lost")
    out["h29_b96190"] = CODECS["h29_b96190"].encode("srtt", [{"kind": "header", "data": data}])


# Unlockable lists (SRTT writer 0x71c980, both editions): 350 u32 name hashes, zero after the
# last entry, then three bitsets of 0x2c bytes indexed like the list. The base half sits at the
# start of player_stats, the DLC half at the start of h28_state. SRTT's loader matches entries by
# hash across both halves, and drops a hash its live table lacks.
UNLOCKABLE_LISTS = ("player_stats", "h28_state")
UNLOCKABLE_CAPACITY, UNLOCKABLE_BITS = 350, 0x2C


def unlockable_entries(raw: bytes) -> List[Tuple[int, int, Tuple[int, int, int]]]:
    """[(index, name hash, (flag bits))] of one unlockables list, up to its zero terminator."""
    bits = [raw[4 * UNLOCKABLE_CAPACITY + k * UNLOCKABLE_BITS:][:UNLOCKABLE_BITS] for k in range(3)]
    entries = []
    for i, h in enumerate(struct.unpack_from(f"<{UNLOCKABLE_CAPACITY}I", raw)):
        if h == 0:
            break
        entries.append((i, h, tuple((b[i >> 3] >> (i & 7)) & 1 for b in bits)))
    return entries


def _unlockables(ctx):
    """Report unlockables SRTTR has set that SRTT has no entry for, such as dlc4's
    ``DLC_dallas``. The lists themselves are carried over unchanged: SRTT discards those
    entries on load and rebuilds both halves from its own table."""
    for section in UNLOCKABLE_LISTS:
        base = ctx.src_layout.section(section).offset
        for i, h, flags in unlockable_entries(ctx.src.sections[section]):
            if any(flags) and h not in ctx.ids.srtt_unlockables:
                ctx.report(section, base + 4 * i, "srttr_only",
                           f"unlockable {h:#010x} (flags {flags}) has no SRTT unlockable")


@functools.lru_cache(maxsize=None)
def activity_orders() -> Dict[str, List[int]]:
    """Each edition's base activity registration order (docs/re/activities.md)."""
    return json.loads((layout.LAYOUTS / "activities.json").read_text())


def _mission_flags(ctx, out):
    """``mission_flags`` bit i marks the i-th registered base activity as discovered on the map
    (SRTT writer 0xb98f60, loader 0xb96db0). The editions register the same 60 activities in
    different orders, so each bit moves to the SRTT index of the same activity name."""
    orders = activity_orders()
    srtt_index = {h: i for i, h in enumerate(orders["srtt"])}
    raw = ctx.src.sections["mission_flags"]
    bits = bytearray(len(raw))
    for i in range(8 * len(raw)):
        if not raw[i >> 3] >> (i & 7) & 1:
            continue
        if i >= len(orders["srttr"]):
            ctx.report("mission_flags", ctx.src_layout.section("mission_flags").offset + (i >> 3),
                       "unresolved_section", f"discovered bit {i} has no known activity")
            continue
        j = srtt_index[orders["srttr"][i]]
        bits[j >> 3] |= 1 << (j & 7)
    out["mission_flags"] = bytes(bits)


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
                   "h28_state", "h29_b96190", "mission_flags"}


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
        _unlockables(ctx)
        _mission_flags(ctx, out)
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


# --- whole save sets ----------------------------------------------------------------------------

SLOT_FILE = re.compile(r"sr3save_([0-9]{2})\.sr3s_pc")
DIRECTORY_FILE, PROFILE_FILE = "savedir.sr3d_pc", "sr3def_profile"
TRACKED_STATS = 179     # records stats.xtbl defines in both editions (docs/re/companions.md)


class Refused(Exception):
    """convert_set will not write: the output folder is occupied, live, or the input is ambiguous."""


def slot_file(number: int) -> str:
    return f"sr3save_{number:02d}.sr3s_pc"


def _inputs(src_dir: Path):
    """({slot number: path}, directory path or None, profile path or None), matched ignoring case."""
    slots, companions = {}, {}
    for path in sorted(src_dir.iterdir()):
        if not path.is_file():
            continue
        name = path.name.casefold()
        match = SLOT_FILE.fullmatch(name)
        key = int(match.group(1)) if match else name if name in (DIRECTORY_FILE, PROFILE_FILE) else None
        if key is None:
            continue
        found = slots if match else companions
        if key in found:
            raise Refused(f"{found[key].name} and {path.name} differ only in case")
        found[key] = path
    return slots, companions.get(DIRECTORY_FILE), companions.get(PROFILE_FILE)


def _check_output(out_dir: Path, *inputs: Path):
    target = out_dir.resolve()
    for folder in (*locations.LIVE_FOLDERS, *inputs):
        live = folder.resolve()
        if target == live or live in target.parents:
            raise Refused(f"{out_dir} is inside {folder}, a save folder; convert into a new, empty folder")
    if out_dir.exists() and (not out_dir.is_dir() or any(out_dir.iterdir())):
        raise Refused(f"{out_dir} is not an empty folder")


def _read_slot(path: Path, edition: str) -> bytes:
    """A slot's bytes, refused unless it is a whole slot of ``edition``."""
    data = path.read_bytes()
    try:
        found = detect_edition(data)
        parse_slot(data)
    except ValueError as error:       # includes UnknownVersion and a wrong length
        raise Refused(f"{path.name} is not a readable save slot: {error}") from None
    if found != edition:
        raise Refused(f"{path.name} is a {found} slot; expected {edition}")
    return data


def _read_companion(path: Path, parse, edition: str):
    try:
        return parse(path.read_bytes(), edition)
    except ValueError as error:
        raise Refused(f"{path.name} is not a readable {edition} file: {error}") from None


def convert_profile(data: bytes) -> Tuple[bytes, List[Diagnostic]]:
    """An SRTT profile with the source's progress (``progress_fields``) and SRTT's default settings.

    The game options are written with version 0 and the binding tables empty: SRTT applies the
    options only at version 5 (0x8401b0) and the bindings only at counts 164/34 (0x705360), so it
    keeps its defaults. The two co-op settings are copied (they pair by setter order)."""
    source = parse_profile(data, "srttr").fields
    diagnostics = []
    stats = source["tracked_stats"]
    if len(stats) != TRACKED_STATS:
        diagnostics.append(Diagnostic("tracked_stats", None, "unresolved_section",
                                      f"{len(stats)} tracked stats, SRTT reads {TRACKED_STATS}"))
    if any(source["unidentified_a8"]):
        diagnostics.append(Diagnostic("unidentified_a8", None, "unresolved_section",
                                      "unidentified stats-block field is set and is not carried over"))
    fields = {"key_binding_capacity": 164, "tracked_stats": stats, "saved_time": source["saved_time"],
              "coop_a": source["coop_a"], "coop_b": source["coop_b"]}
    return serialize_profile(Profile("srtt", fields)), diagnostics


def blocking(diagnostics: List[Diagnostic]) -> bool:
    return any(d.kind not in INPUT_KINDS for d in diagnostics)


def convert_set(src_dir: Path, out_dir: Path, slots: Optional[List[int]] = None,
                allow_partial: bool = False) -> List[Diagnostic]:
    """Convert an SRTTR save folder into a new SRTT save folder.

    Files are built in ``out_dir/.staging`` and moved into place only when every one of them was
    built. With a diagnostic that loses a value, nothing is written unless ``allow_partial``.
    Raises ``Refused`` before reading anything if ``out_dir`` is occupied or a save folder."""
    src_dir, out_dir = Path(src_dir), Path(out_dir)
    _check_output(out_dir, src_dir)
    slot_paths, directory_path, profile_path = _inputs(src_dir)
    diagnostics: List[Diagnostic] = []

    def report(file, diags):
        for d in diags:
            d.file = file
            diagnostics.append(d)

    source_dir = None
    if directory_path is None:
        report(DIRECTORY_FILE, [Diagnostic("directory", None, "missing_companion",
                                           "no source directory: the load menu's live counts start at 0")])
    else:
        source_dir = _read_companion(directory_path, parse_directory, "srttr")
    if profile_path is None:
        report(PROFILE_FILE, [Diagnostic("profile", None, "missing_companion",
                                         "no source profile: no profile is written")])

    wanted = sorted(slot_paths) if slots is None else sorted(set(slots))
    for number in wanted:
        if number not in slot_paths:
            raise Refused(f"there is no {slot_file(number)} in {src_dir}")
    sources = {n: _read_slot(slot_paths[n], "srttr") for n in wanted}
    if profile_path is not None:
        _read_companion(profile_path, parse_profile, "srttr")
    if source_dir is not None:
        for entry in source_dir.entries:
            if entry.used and entry.slot not in slot_paths and (slots is None or entry.slot in wanted):
                report(DIRECTORY_FILE, [Diagnostic("directory", None, "dangling_entry",
                                                   f"the directory lists {slot_file(entry.slot)}, which is missing")])

    outputs: Dict[str, bytes] = {}
    entries = Directory.empty("srtt").entries
    for number in wanted:
        name = slot_file(number)
        if number >= len(entries):
            report(name, [Diagnostic("directory", None, "capacity",
                                     f"SRTT lists slots 0-{len(entries) - 1} only; slot {number} is not converted")])
            continue
        result = convert_slot(sources[number], allow_partial=True)
        report(name, result.diagnostics)
        outputs[name] = result.data
        base = None
        if source_dir is not None:
            base = source_dir.entries[number]
            if not base.used:
                report(DIRECTORY_FILE, [Diagnostic("directory", None, "missing_companion",
                                                   f"the directory has no entry for {name}")])
                base = None
        entries[number] = entry_for_slot(result.data, number, base=base)
    if outputs:
        outputs[DIRECTORY_FILE] = serialize_directory(Directory("srtt", entries))
    if profile_path is not None:
        data, diags = convert_profile(profile_path.read_bytes())
        report(PROFILE_FILE, diags)
        outputs[PROFILE_FILE] = data

    if blocking(diagnostics) and not allow_partial:
        return diagnostics
    _publish(out_dir, outputs)
    return diagnostics


def import_slot(src: Path, dest_dir: Path, out_dir: Path, slot: Optional[int] = None,
                as_slot: Optional[int] = None, replace: bool = False,
                allow_partial: bool = False) -> List[Diagnostic]:
    """Convert one SRTTR slot into a new folder that holds a copy of the SRTT set ``dest_dir``.

    ``src`` is a slot file, or an SRTTR save folder with ``slot`` naming the slot. Its directory
    entry, when there is one, gives the load menu's live counts. The slot lands at ``as_slot``
    (default: its own number). Every other file of the destination set is copied unchanged,
    including its profile, and only the target's directory entry changes. ``dest_dir`` itself is
    never written. Raises ``Refused`` if the target is taken and ``replace`` is not set."""
    src, dest_dir, out_dir = Path(src), Path(dest_dir), Path(out_dir)
    src_dir = src if src.is_dir() else src.parent
    _check_output(out_dir, src_dir, dest_dir)
    diagnostics: List[Diagnostic] = []

    def report(file, diags):
        for d in diags:
            d.file = file
            diagnostics.append(d)

    base = None
    source_profile = None
    if src.is_dir():
        slot_paths, directory_path, profile_path = _inputs(src)
        if slot is None:
            raise Refused(f"{src} is a save folder: name the slot to import")
        if slot not in slot_paths:
            raise Refused(f"there is no {slot_file(slot)} in {src}")
        slot_path = slot_paths[slot]
        if directory_path is not None:
            entry = _read_companion(directory_path, parse_directory, "srttr").entries[slot]
            base = entry if entry.used else None
        if profile_path is not None:
            source_profile = _read_companion(profile_path, parse_profile, "srttr")
    else:
        match = SLOT_FILE.fullmatch(src.name.casefold())
        if match is None and slot is None:
            raise Refused(f"{src.name} has no slot number in its name: name the slot to import")
        slot_path, slot = src, int(match.group(1)) if match else slot
    target = slot if as_slot is None else as_slot
    name = slot_file(target)
    if base is None:
        report(DIRECTORY_FILE, [Diagnostic("directory", None, "missing_companion",
                                           f"no source directory entry for {slot_path.name}: "
                                           "its load-menu live counts start at 0")])

    dest_slots, dest_directory_path, dest_profile_path = _inputs(dest_dir)
    if dest_directory_path is None:
        raise Refused(f"{dest_dir} has no {DIRECTORY_FILE}; import needs an existing SRTT set")
    directory = _read_companion(dest_directory_path, parse_directory, "srtt")
    if not 0 <= target < len(directory.entries):
        raise Refused(f"SRTT lists slots 0-{len(directory.entries) - 1} only; can't import as slot {target}")
    if (target in dest_slots or directory.entries[target].used) and not replace:
        raise Refused(f"{dest_dir} already has slot {target:02d}; pick another with --as or pass --replace")
    kept = {n: _read_slot(p, "srtt") for n, p in dest_slots.items() if n != target}
    data = _read_slot(slot_path, "srttr")
    for entry in directory.entries:
        if entry.used and entry.slot != target and entry.slot not in dest_slots:
            report(DIRECTORY_FILE, [Diagnostic("directory", None, "dangling_entry",
                                               f"the destination directory lists {slot_file(entry.slot)}, "
                                               "which is missing; the entry is kept")])

    result = convert_slot(data, allow_partial=True)
    report(name, result.diagnostics)
    entries = list(directory.entries)
    entries[target] = entry_for_slot(result.data, target, base=base)
    outputs: Dict[str, bytes] = {slot_file(n): d for n, d in kept.items()}
    outputs[name] = result.data
    outputs[DIRECTORY_FILE] = serialize_directory(Directory("srtt", entries))
    if dest_profile_path is not None:
        outputs[PROFILE_FILE] = dest_profile_path.read_bytes()
    if source_profile is not None:
        mine = parse_profile(outputs[PROFILE_FILE], "srtt").fields["tracked_stats"] if dest_profile_path else None
        if mine != source_profile.fields["tracked_stats"]:
            report(PROFILE_FILE, [Diagnostic("profile", None, "shared_profile",
                                             "the destination profile is kept; the source profile's tracked "
                                             "stats differ and are not merged")])
    elif dest_profile_path is None:
        report(PROFILE_FILE, [Diagnostic("profile", None, "missing_companion",
                                         "neither set has a profile: no profile is written")])

    if blocking(diagnostics) and not allow_partial:
        return diagnostics
    _publish(out_dir, outputs)
    return diagnostics


def _publish(out_dir: Path, outputs: Dict[str, bytes]):
    created = not out_dir.exists()
    staging = out_dir / ".staging"
    try:
        staging.mkdir(parents=True)
        for name, data in outputs.items():
            (staging / name).write_bytes(data)
        for name in outputs:
            (staging / name).replace(out_dir / name)
        staging.rmdir()
    except BaseException:
        for name in outputs:
            for path in (staging / name, out_dir / name):
                if path.exists():
                    path.unlink()
        if staging.exists():
            staging.rmdir()
        if created and out_dir.exists() and not any(out_dir.iterdir()):
            out_dir.rmdir()
        raise
