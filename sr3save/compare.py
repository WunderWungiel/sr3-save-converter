"""Decode a slot of either edition into edition-neutral game state, and compare two of them.

Each domain is a ``{key: value}`` map whose keys are the IDs both games share: name hashes, world
handles, vehicle info-slot indices. Positional data is turned into names first: activity
discovery bits through ``layouts/activities.json``, and both halves of each pair of lists
(base and DLC) are merged. Two slots of different editions then compare by what the player has,
not by where it is stored. See docs/re/layout-crosswalk.md and docs/re/activities.md for the
formats.
"""

from collections import Counter
from dataclasses import dataclass
import struct
from typing import Any, Dict, List, Tuple

from sr3save import vehcust
from sr3save.convert import activity_orders, unlockable_entries
from sr3save.records import CODECS
from sr3save.slot import parse_slot

CASH_AT = 0x4A70
CHEATS_AT = 0xCC
PROGRESS_COUNT_AT, PROGRESS_RECORD = 0x304, 12   # mission_state and the h28 copy (0x61ae60)
DLC_PROGRESS_AT = 0x5FC                           # h28_state block_308 (slot 0x1638c in SRTT)
# h19_b98670, relative to the section (the section keeps its field offsets in both editions):
# two 72-bit bitsets and 72 world handles of map shops (loader SRTT 0xb99ae0).
SHOP_SEEN_AT, SHOP_DISCOVERED_AT, SHOP_HANDLES_AT, SHOPS = 0x194, 0x19D, 0x1A8, 72

Domain = Dict[Any, Any]


def _u32(raw, at):
    return struct.unpack_from("<I", raw, at)[0]


def _bit(raw, i):
    return raw[i >> 3] >> (i & 7) & 1


def _records(edition, slot, section, kind):
    return [r for r in CODECS[section].decode(edition, slot.sections[section]) if r["kind"] == kind]


def _progress(raw):
    out = {}
    for i in range(_u32(raw, PROGRESS_COUNT_AT)):
        h, levels, mask, extra = struct.unpack_from("<IIBB", raw, 4 + PROGRESS_RECORD * i)
        out[h] = (levels, mask, extra)
    return out


def _garage(edition, slot):
    """{(vehicle index, n): (looks, fields)}, the n-th record of that vehicle in sorted order, so
    that records keep their pairing when the two lists are ordered differently."""
    found: Dict[int, list] = {}
    for section in ("garage", "garage_alt"):
        for r in _records(edition, slot, section, "vehicle"):
            index = r["vehicle"]
            try:
                fields = frozenset(f for f in vehcust.decode(edition, index, r["custom"]) if f.kind != "residue")
            except vehcust.BlobError as e:
                fields = frozenset({f"undecodable: {e}"})
            looks = tuple(None if v == 0xFFFF else vehcust.variant_name(edition, index, v) or v
                          for v in (r["unk_0e"], r["unk_10"]))
            found.setdefault(index, []).append((looks, fields))
    return {(index, n): value for index, values in found.items()
            for n, value in enumerate(sorted(values, key=lambda v: (repr(v[0]), sorted(map(repr, v[1])))))}


def state(data: bytes) -> Dict[str, Domain]:
    slot = parse_slot(data)
    e, s = slot.edition, slot.sections
    out: Dict[str, Domain] = {}
    out["cash"] = {"cents": _u32(s["cash_and_stats"], 0)}
    header = s["header"]
    out["cheats"] = {c: True for c in struct.unpack_from(f"<{_u32(header, CHEATS_AT)}I", header, CHEATS_AT + 4)}

    missions = s["missions"]
    out["missions"] = {missions[8 + 16 * i:16 + 16 * i].hex(): missions[16 + 16 * i:24 + 16 * i].hex()
                       for i in range(_u32(missions, 0))}
    out["activity_progress"] = {**_progress(s["mission_state"]),
                                **_progress(s["h28_state"][DLC_PROGRESS_AT:])}
    order = activity_orders()[e]
    flags = s["mission_flags"]
    out["activities_discovered"] = {h: _bit(flags, i) for i, h in enumerate(order)}
    keys = s["h28_flags"]
    dlc = {}
    for i in range(64):
        key = struct.unpack_from("<II", keys, 8 + 8 * i)
        if key == (0, 0):
            break
        dlc[key] = True
    out["dlc_activities_discovered"] = dlc
    shops = s["h19_b98670"]
    out["shops"] = {}
    for i in range(SHOPS):
        handle = struct.unpack_from("<II", shops, SHOP_HANDLES_AT + 8 * i)
        if handle != (0, 0):
            out["shops"][handle] = (_bit(shops[SHOP_SEEN_AT:], i), _bit(shops[SHOP_DISCOVERED_AT:], i))

    out["unlockables"] = {h: flags for sec in ("player_stats", "h28_state")
                          for _, h, flags in unlockable_entries(s[sec])}
    items = Counter()
    for section in ("wardrobe", "wardrobe_alt"):
        for r in _records(e, slot, section, "item"):
            items[(r["id"], tuple(r["variants"]))] += 1
    out["owned_items"] = dict(items)
    outfit_ids = Counter(r["id"] for sec in ("outfit", "h28_state") for r in _records(e, slot, sec, "outfit_item"))
    out["outfits"] = dict(outfit_ids)
    saved = Counter()
    for section in ("saved_outfits", "h28_state"):
        for r in _records(e, slot, section, "saved_outfit"):
            pieces = tuple(sorted((p["id"], tuple(sorted((k, v) for k, v in p.items() if k != "id")))
                                  for p in r["pieces"]))
            saved[(r["name"], pieces)] += 1
    out["saved_outfits"] = dict(saved)
    out["garage"] = _garage(e, slot)
    return out


@dataclass
class Difference:
    domain: str
    key: Any
    a: Any          # None: absent from A
    b: Any          # None: absent from B


def compare(a: bytes, b: bytes) -> Tuple[Dict[str, Tuple[int, int]], List[Difference]]:
    """({domain: (entries in A, entries in B)}, differences), in domain order."""
    sa, sb = state(a), state(b)
    sizes, diffs = {}, []
    for domain in sa:
        x, y = sa[domain], sb[domain]
        sizes[domain] = (len(x), len(y))
        for key in sorted(set(x) | set(y), key=repr):
            if x.get(key) != y.get(key):
                diffs.append(Difference(domain, key, x.get(key), y.get(key)))
    return sizes, diffs


def describe(d: Difference) -> str:
    """One line per difference; for a garage record, only the parts that changed."""
    head = f"{d.domain} {show(d.key)}:"
    if d.domain == "garage" and d.a is not None and d.b is not None:
        parts = [f"looks {show(d.a[0])} -> {show(d.b[0])}"] if d.a[0] != d.b[0] else []
        parts += [f"-{show(f)}" for f in sorted(d.a[1] - d.b[1], key=repr)]
        parts += [f"+{show(f)}" for f in sorted(d.b[1] - d.a[1], key=repr)]
        return f"{head} " + "; ".join(parts)
    if d.domain == "garage":
        return f"{head} {'only in B' if d.a is None else 'only in A'}"
    return f"{head} {'(absent)' if d.a is None else show(d.a)} -> {'(absent)' if d.b is None else show(d.b)}"


def show(value) -> str:
    """A compact rendering of a key or value, with IDs in hex."""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return f"{value:#010x}" if value > 0xFFFF else str(value)
    if isinstance(value, tuple):
        return "(" + ", ".join(show(v) for v in value) + ")"
    if isinstance(value, vehcust.Field):
        parts = [value.kind] + [show(v) for v in (value.key, value.value) if v not in ((), None)]
        return " ".join(parts) + (f" paint {value.paint}" if value.paint is not None else "")
    return str(value)
