"""Garage customisation blobs: decode, encode, and translate between editions.

The format is in docs/re/vehicle-customisation.md (writers SRTT 0xa97020 and SRTTR 0x1406de550,
reader SRTT 0xa991d0 → 0xa98de0). A blob can only be read against its own edition's table for the
vehicle, so the converter decodes with SRTTR's table, translates by name hash, and encodes with
SRTT's table.

A blob decodes to a list of ``Field``s in write order:

- ``sizing``: the 4 header bytes (state +0x40, +0x42, +0x41, +0x43), as ``bytes``.
- ``level`` with key ``(i,)``: the four 3-bit levels.
- ``colour_word``: the 4-byte word from the vehicle's vtable, as ``bytes``.
- ``variant``: the variant, as ``(name hash, occurrence)``.
- ``flag``: one bit (state +0x50 bit 3).
- ``slot`` and ``global`` with key ``(slot name hash, occurrence)``: an installed component, as
  ``(component name hash, occurrence)``, and its paint index or None. Absent slots have no field.
- ``residue``: nonzero high bits of the last bit byte, past the last field. The writer encodes into
  the vehicle's previous blob without clearing it (SRTT 0x8802c0), so old bits can survive there.
  Only present when nonzero. ``translate`` drops it.

Slots and components are named by occurrence as well as hash because a few vehicles repeat a slot
name (``suv_4dr_luxury06``) or a component within a slot (``car_4dr_muscle01``).
"""

from dataclasses import dataclass
import functools
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sr3save import layout
from sr3save.tables import CustSlot, CustTable

MAGIC = bytes.fromhex("0bb0550a")
CAPACITY = 0x39             # SRTT 0xa97020 → 0x8802c0(dst, 0x39)
LEVELS, LEVEL_BITS, PAINT_BITS, VARIANT_BITS = 4, 3, 10, 8

Name = Tuple[int, int]      # (name hash, occurrence among equal hashes)
_LABEL = {"slot": "slot", "global": "global slot"}


class BlobError(ValueError):
    """A blob that the given edition's table cannot read, or fields it cannot encode."""


@dataclass(frozen=True)
class Field:
    kind: str
    key: Tuple = ()
    value: Any = None
    paint: Optional[int] = None


@dataclass(frozen=True)
class _Tables:
    paints: int
    globals: List[CustSlot]
    vehicles: Dict[int, CustTable]


@functools.lru_cache(maxsize=None)
def _tables(edition: str) -> _Tables:
    raw = json.loads((layout.LAYOUTS / "vehcust.json").read_text())
    pool = [CustTable(v, [(h, list(c)) for h, c in s]) for v, s in raw["tables"]]
    return _Tables(raw["paints"][edition], [(h, list(c)) for h, c in raw["global"][edition]],
                   {int(i): pool[t] for i, t in raw["vehicles"][edition].items()})


def table(edition: str, vehicle: int) -> Optional[CustTable]:
    """The vehicle's cvtf table, or None for a vehicle without one."""
    return _tables(edition).vehicles.get(vehicle)


def _names(hashes: Sequence[int]) -> List[Name]:
    seen: Dict[int, int] = {}
    out = []
    for h in hashes:
        out.append((h, seen.get(h, 0)))
        seen[h] = seen.get(h, 0) + 1
    return out


def variant_name(edition: str, vehicle: int, index: int) -> Optional[Name]:
    t = table(edition, vehicle)
    names = _names(t.variants) if t else []
    return names[index] if 0 <= index < len(names) else None


def variant_index(edition: str, vehicle: int, name: Name) -> Optional[int]:
    t = table(edition, vehicle)
    names = _names(t.variants) if t else []
    return names.index(name) if name in names else None


def _width(count: int) -> int:
    return (count - 1).bit_length()


class _Reader:
    """The two-cursor stream of SRTT 0x880090/0x8801d0: whole bytes at the byte cursor, bits LSB
    first in a bit byte that the next bit claims at the byte cursor once the last one is full."""

    def __init__(self, blob: bytes):
        self.blob, self.pos, self.bit_byte, self.bit = blob, 0, 0, 0

    def remaining(self) -> int:
        return 8 * (len(self.blob) - self.pos) + ((8 - self.bit) & 7)

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.blob):
            raise BlobError("blob ends inside a field")
        out = self.blob[self.pos:self.pos + n]
        self.pos += n
        return out

    def bits(self, n: int) -> int:
        if n > self.remaining():
            raise BlobError("blob ends inside a field")
        value = int.from_bytes(self.take(n >> 3), "little")
        for i in range(n & 7):
            if self.bit == 0:
                self.bit_byte = self.pos
                self.take(1)
            value |= ((self.blob[self.bit_byte] >> self.bit) & 1) << ((n >> 3) * 8 + i)
            self.bit = (self.bit + 1) & 7
        return value


class _Writer:
    def __init__(self):
        self.out, self.bit_byte, self.bit = bytearray(), 0, 0

    def put(self, data: bytes):
        self.out += data

    def bits(self, value: int, n: int):
        whole = n >> 3
        self.put((value & ((1 << 8 * whole) - 1)).to_bytes(whole, "little"))
        value >>= 8 * whole
        for i in range(n & 7):
            if self.bit == 0:
                self.bit_byte = len(self.out)
                self.out.append(0)
            self.out[self.bit_byte] |= ((value >> i) & 1) << self.bit
            self.bit = (self.bit + 1) & 7


def _vehicle(edition: str, vehicle: int) -> CustTable:
    t = table(edition, vehicle)
    if t is None:
        raise BlobError(f"{edition} has no customisation table for vehicle {vehicle}")
    return t


def _read_slots(r: _Reader, kind: str, slots: List[CustSlot], paints: int, partial: bool) -> List[Field]:
    out = []
    for key, (_, comps) in zip(_names([h for h, _ in slots]), slots):
        if partial and r.remaining() == 0:
            # The reader stops at the end of the stream; no native blob relies on it.
            raise BlobError(f"blob ends before global slot {key}")
        if not r.bits(1):
            continue
        index = r.bits(_width(len(comps)))
        if index >= len(comps):
            raise BlobError(f"{kind} slot {key}: component {index} of {len(comps)}")
        paint = r.bits(PAINT_BITS) if r.bits(1) else None
        if paint is not None and paint >= paints:
            raise BlobError(f"{kind} slot {key}: paint {paint} of {paints}")
        out.append(Field(kind, key, _names(comps)[index], paint))
    return out


def decode(edition: str, vehicle: int, blob: bytes) -> List[Field]:
    if not blob:
        return []
    t, tabs = _vehicle(edition, vehicle), _tables(edition)
    r = _Reader(blob)
    if r.take(4) != MAGIC:
        raise BlobError("bad magic")
    fields = [Field("sizing", value=r.take(4))]
    fields += [Field("level", (i,), r.bits(LEVEL_BITS)) for i in range(LEVELS)]
    fields.append(Field("colour_word", value=r.take(4)))
    index = r.bits(VARIANT_BITS)
    if index >= len(t.variants):
        raise BlobError(f"variant {index} of {len(t.variants)}")
    fields.append(Field("variant", value=_names(t.variants)[index]))
    fields.append(Field("flag", value=r.bits(1)))
    fields += _read_slots(r, "slot", t.slots, tabs.paints, False)
    fields += _read_slots(r, "global", tabs.globals, tabs.paints, True)
    if r.pos != len(blob):
        raise BlobError(f"{len(blob) - r.pos} bytes after the last field")
    if r.bit and blob[r.bit_byte] >> r.bit:
        fields.append(Field("residue", value=blob[r.bit_byte] >> r.bit))
    return fields


def _write_slots(w: _Writer, kind: str, slots: List[CustSlot], given: Dict[Tuple, Field], paints: int):
    for key, (_, comps) in zip(_names([h for h, _ in slots]), slots):
        f = given.pop((kind, key), None)
        w.bits(f is not None, 1)
        if f is None:
            continue
        names = _names(comps)
        if f.value not in names:
            raise BlobError(f"{kind} slot {key} has no component {f.value}")
        w.bits(names.index(f.value), _width(len(comps)))
        w.bits(f.paint is not None, 1)
        if f.paint is not None:
            if not 0 <= f.paint < paints:
                raise BlobError(f"{kind} slot {key}: paint {f.paint} of {paints}")
            w.bits(f.paint, PAINT_BITS)


def encode(edition: str, vehicle: int, fields: List[Field]) -> bytes:
    if not fields:
        return b""
    t, tabs = _vehicle(edition, vehicle), _tables(edition)
    given = {(f.kind, f.key): f for f in fields}
    if len(given) != len(fields):
        raise BlobError("duplicate fields")

    def scalar(kind, key=()):
        f = given.pop((kind, key), None)
        if f is None:
            raise BlobError(f"missing {kind} field")
        return f.value

    w = _Writer()
    w.put(MAGIC)
    w.put(bytes(scalar("sizing")))
    for i in range(LEVELS):
        w.bits(scalar("level", (i,)), LEVEL_BITS)
    w.put(bytes(scalar("colour_word")))
    variant = scalar("variant")
    if variant not in _names(t.variants):
        raise BlobError(f"no variant {variant}")
    w.bits(_names(t.variants).index(variant), VARIANT_BITS)
    w.bits(scalar("flag"), 1)
    _write_slots(w, "slot", t.slots, given, tabs.paints)
    _write_slots(w, "global", tabs.globals, given, tabs.paints)
    residue = given.pop(("residue", ()), None)
    if residue is not None:
        if not w.bit or not 0 < residue.value < 1 << (8 - w.bit):
            raise BlobError(f"residue {residue.value:#x} does not fit the last bit byte")
        w.out[w.bit_byte] |= residue.value << w.bit
    if given:
        raise BlobError(f"fields with no slot in the {edition} table: {sorted(given)}")
    if len(w.out) > CAPACITY:
        raise BlobError(f"{len(w.out)} bytes exceed the {CAPACITY}-byte blob")
    return bytes(w.out)


def translate(fields: List[Field], vehicle: int, src: str = "srttr", dst: str = "srtt",
              dst_vehicle: Optional[int] = None) -> Tuple[List[Field], List[str]]:
    """Carry decoded ``src`` fields over to ``dst``'s table for the same vehicle. Slots, components
    and variants match by name. One the destination lacks is dropped, or for the variant replaced by
    the destination's first, with a message for each."""
    if not fields:
        return [], []
    dst_vehicle = vehicle if dst_vehicle is None else dst_vehicle
    t = table(dst, dst_vehicle)
    if t is None:
        return [], [f"vehicle {dst_vehicle} is not customisable in {dst}; its customisation is dropped"]
    tabs = _tables(dst)
    layouts = {"slot": dict(zip(_names([h for h, _ in t.slots]), t.slots)),
               "global": dict(zip(_names([h for h, _ in tabs.globals]), tabs.globals))}
    out, problems = [], []
    for f in fields:
        if f.kind == "residue":
            continue
        if f.kind == "variant" and f.value not in _names(t.variants):
            problems.append(f"variant {f.value[0]:#010x} #{f.value[1]} has no {dst} counterpart; using the first variant")
            f = Field("variant", value=_names(t.variants)[0])
        elif f.kind in layouts:
            slot = layouts[f.kind].get(f.key)
            if slot is None:
                problems.append(f"{_LABEL[f.kind]} {f.key[0]:#010x} #{f.key[1]} has no {dst} counterpart")
                continue
            if f.value not in _names(slot[1]):
                problems.append(f"{_LABEL[f.kind]} {f.key[0]:#010x} #{f.key[1]}: component {f.value[0]:#010x} #{f.value[1]} has no {dst} counterpart")
                continue
            if f.paint is not None and f.paint >= tabs.paints:
                problems.append(f"{_LABEL[f.kind]} {f.key[0]:#010x} #{f.key[1]}: paint {f.paint} has no {dst} counterpart")
                f = Field(f.kind, f.key, f.value, None)
        out.append(f)
    order = {("slot", k): i for i, k in enumerate(layouts["slot"])}
    order.update({("global", k): len(order) + i for i, k in enumerate(layouts["global"])})
    head = [f for f in out if f.kind not in layouts]
    tail = sorted((f for f in out if f.kind in layouts), key=lambda f: order[(f.kind, f.key)])
    return head + tail, problems
