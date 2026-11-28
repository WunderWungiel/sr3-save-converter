"""Record-level codecs for slot sections whose records need decoding (docs/re/layout-crosswalk.md).

A codec turns a section's bytes into a list of record dicts and back. Every dict has a ``kind``.
One ``header`` dict holds the section's scalar and padding fields, and the other dicts are the
records of the section's arrays (``item``, ``outfit_item``, ``saved_outfit``, ``vehicle``, ...).
Field names are shared between editions. A field only one edition has carries an ``srtt_`` or
``srttr_`` prefix. Encoding for an edition ignores the other edition's prefixed fields and fills a
missing field with zeros, so records decoded from one edition can be encoded for the other. Array
counts are not stored: they come from the number of records.
"""

import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from sr3save import layout


class CapacityExceeded(ValueError):
    def __init__(self, section: str, count: int, capacity: int):
        super().__init__(f"{section}: {count} records do not fit in {capacity}")
        self.section, self.count, self.capacity = section, count, capacity


# --- record codecs ------------------------------------------------------------------------------

class RecordCodec:
    kind = ""
    size = 0

    def decode(self, raw: bytes) -> dict:
        raise NotImplementedError

    def encode(self, record: dict) -> bytes:
        raise NotImplementedError


def _variants(record):
    variants = list(record.get("variants", (0xFF, 0xFF, 0xFF)))
    if len(variants) != 3 or not all(0 <= v <= 0xFF for v in variants):
        raise ValueError(f"variants must be three bytes: {variants}")
    return variants


class OwnedItem(RecordCodec):
    """Owned-item bitstream, LSB first: id:32, three variant indices:8 (0xff = none), extra:4,
    flag:1, pad:3. Writers SRTT 0x822810, SRTTR 0x1403d23d0."""
    kind, size = "item", 8

    def decode(self, raw):
        v = int.from_bytes(raw, "little")
        return {"kind": self.kind, "id": v & 0xFFFFFFFF,
                "variants": [(v >> 32) & 0xFF, (v >> 40) & 0xFF, (v >> 48) & 0xFF],
                "extra": (v >> 56) & 0xF, "flag": (v >> 60) & 1, "pad": v >> 61}

    def encode(self, r):
        a, b, c = _variants(r)
        v = (r["id"] | a << 32 | b << 40 | c << 48 | r.get("extra", 0) << 56
             | r.get("flag", 0) << 60 | r.get("pad", 0) << 61)
        return v.to_bytes(8, "little")


class OutfitPiece(RecordCodec):
    """Saved-outfit piece bitstream: id:32, three variant indices:8, pad:8.
    Writers SRTT 0x822d30, SRTTR 0x1403d2180."""
    kind, size = "piece", 8

    def decode(self, raw):
        v = int.from_bytes(raw, "little")
        return {"id": v & 0xFFFFFFFF,
                "variants": [(v >> 32) & 0xFF, (v >> 40) & 0xFF, (v >> 48) & 0xFF], "pad": v >> 56}

    def encode(self, r):
        a, b, c = _variants(r)
        return (r["id"] | a << 32 | b << 40 | c << 48 | r.get("pad", 0) << 56).to_bytes(8, "little")


class U32Id(RecordCodec):
    kind, size = "outfit_item", 4

    def decode(self, raw):
        return {"kind": self.kind, "id": struct.unpack("<I", raw)[0]}

    def encode(self, r):
        return struct.pack("<I", r["id"])


class Pair(RecordCodec):
    size = 8

    def __init__(self, kind):
        self.kind = kind

    def decode(self, raw):
        a, b = struct.unpack("<II", raw)
        return {"kind": self.kind, "a": a, "b": b}

    def encode(self, r):
        return struct.pack("<II", r.get("a", 0), r.get("b", 0))


class Vehicle(RecordCodec):
    """Garage record, 0x70 bytes, the same in both builds (writers SRTT 0xb95870,
    SRTTR 0x1402a9d70). ``custom`` is the variable-length customisation blob, colours included."""
    kind, size = "vehicle", 0x70
    CUSTOM_CAPACITY = 0x6C - 0x33

    def decode(self, raw):
        obj, length, unk_08, vehicle, unk_0e, unk_10, unk_12 = struct.unpack_from("<IIIHHHB", raw)
        if length > self.CUSTOM_CAPACITY or any(raw[0x33 + length:0x6C]):
            raise ValueError(f"garage record with a malformed customisation blob ({length} bytes)")
        return {"kind": self.kind, "object_id": obj, "unk_08": unk_08, "vehicle": vehicle,
                "unk_0e": unk_0e, "unk_10": unk_10, "unk_12": unk_12,
                "appearance": bytes(raw[0x13:0x33]), "custom": bytes(raw[0x33:0x33 + length]),
                "flags": raw[0x6C], "pad": bytes(raw[0x6D:0x70])}

    def encode(self, r):
        custom = r.get("custom", b"")
        if len(custom) > self.CUSTOM_CAPACITY:
            raise ValueError(f"customisation blob of {len(custom)} bytes exceeds {self.CUSTOM_CAPACITY}")
        out = bytearray(self.size)
        struct.pack_into("<IIIHHHB", out, 0, r.get("object_id", 0), len(custom), r.get("unk_08", 0),
                         r["vehicle"], r.get("unk_0e", 0), r.get("unk_10", 0), r.get("unk_12", 0))
        out[0x13:0x33] = _fixed(r.get("appearance", b""), 0x20, "appearance")
        out[0x33:0x33 + len(custom)] = custom
        out[0x6C] = r.get("flags", 0)
        out[0x6D:0x70] = _fixed(r.get("pad", b""), 3, "pad")
        return bytes(out)


class SavedOutfit(RecordCodec):
    """Saved outfit: UTF-16 name (16 units), 19 pieces, piece count, a header and one dye u32 per
    piece. Writers SRTT 0x823110 (stride 0x114), SRTTR 0x1403d04b0 (stride 0x128). The loader
    (SRTT 0x8232a0 → 0x820a40) zeroes ``unk`` and overwrites ``*_self_ptr`` with a pointer into
    the outfit itself, so neither carries data between sessions."""
    kind = "saved_outfit"
    PIECES = 19
    NAME_BYTES = 0x20

    def __init__(self, edition):
        self.edition = edition
        if edition == "srtt":
            self.size, self.dyes_at = 0x114, 0xC8
            self.header = [("unk", 0xBC, "<I"), ("srtt_self_ptr", 0xC0, "<I"),
                           ("flag", 0xC4, "<H"), ("srtt_pad", 0xC6, "<H")]
        else:
            self.size, self.dyes_at = 0x128, 0xD8
            self.header = [("srttr_pad0", 0xBC, "<I"), ("unk", 0xC0, "<I"), ("srttr_pad1", 0xC4, "<I"),
                           ("srttr_self_ptr", 0xC8, "<Q"), ("flag", 0xD0, "<I"),
                           ("srttr_pad2", 0xD4, "<I"), ("srttr_pad3", 0x124, "<I")]
        self.piece = OutfitPiece()

    def decode(self, raw):
        name_raw = raw[:self.NAME_BYTES]
        name = name_raw.decode("utf-16-le").split("\0")[0]
        if _name_bytes(name) != name_raw:
            raise ValueError("saved outfit name has bytes after its terminator")
        count = struct.unpack_from("<I", raw, 0xB8)[0]
        if count > self.PIECES:
            raise ValueError(f"saved outfit with {count} pieces")
        pieces = []
        for i in range(count):
            piece = self.piece.decode(raw[0x20 + 8 * i:0x28 + 8 * i])
            piece["dye"] = struct.unpack_from("<I", raw, self.dyes_at + 4 * i)[0]
            pieces.append(piece)
        if any(raw[0x20 + 8 * count:0xB8]) or any(raw[self.dyes_at + 4 * count:self.dyes_at + 4 * self.PIECES]):
            raise ValueError("saved outfit has data past its piece count")
        record = {"kind": self.kind, "name": name, "pieces": pieces}
        for field, at, fmt in self.header:
            record[field] = struct.unpack_from(fmt, raw, at)[0]
        return record

    def encode(self, r):
        pieces = r.get("pieces", [])
        if len(pieces) > self.PIECES:
            raise CapacityExceeded("saved_outfit.pieces", len(pieces), self.PIECES)
        out = bytearray(self.size)
        out[:self.NAME_BYTES] = _name_bytes(r.get("name", ""))
        struct.pack_into("<I", out, 0xB8, len(pieces))
        for i, piece in enumerate(pieces):
            out[0x20 + 8 * i:0x28 + 8 * i] = self.piece.encode(piece)
            struct.pack_into("<I", out, self.dyes_at + 4 * i, piece.get("dye", 0))
        for field, at, fmt in self.header:
            if _mine(field, self.edition):
                struct.pack_into(fmt, out, at, r.get(field, 0))
        return bytes(out)


def _name_bytes(name):
    raw = name.encode("utf-16-le")
    if len(raw) >= SavedOutfit.NAME_BYTES:
        raise ValueError(f"saved outfit name too long: {name!r}")
    return raw + bytes(SavedOutfit.NAME_BYTES - len(raw))


# --- section codecs -----------------------------------------------------------------------------

def _mine(field, edition):
    other = "srttr_" if edition == "srtt" else "srtt_"
    return not field.startswith(other)


def _fixed(value, size, name):
    value = bytes(value)
    if len(value) > size:
        if any(value[size:]):
            raise ValueError(f"{name}: {len(value)} bytes do not fit in {size}")
        value = value[:size]
    return value + bytes(size - len(value))


# Segment forms, in file order:
#   ("u8" | "u32", field)              header scalar
#   ("raw", field, size)               header bytes
#   ("count8" | "count32", array)      record count of a named array
#   ("array", array, capacity, codec)  fixed-capacity array. Bytes past the count are normally
#                                      zero; when not (writer residue, e.g. SRTTR 0x1403d04b0 writes
#                                      an outfit's pieces before it knows whether the outfit belongs
#                                      to this list), they are kept as header "<edition>_<array>_slack".
Segment = Tuple


@dataclass
class SectionCodec:
    section: str
    specs: Dict[str, Sequence[Segment]]

    def _spec(self, edition):
        spec = self.specs.get(edition)
        if spec is None:
            raise ValueError(f"no {self.section} codec for edition {edition!r}")
        return spec

    def _arrays(self, edition):
        return [s for s in self._spec(edition) if s[0] == "array"]

    @staticmethod
    def _width(seg) -> int:
        if seg[0] == "raw":
            return seg[2]
        if seg[0] == "array":
            return seg[2] * seg[3].size
        return {"u8": 1, "u32": 4, "count8": 1, "count32": 4}[seg[0]]

    def _placed(self, edition):
        at = 0
        for seg in self._spec(edition):
            yield at, seg
            at += self._width(seg)

    def array_offset(self, edition: str, array: str) -> int:
        """Byte offset of an array's first record inside the section."""
        for at, seg in self._placed(edition):
            if seg[0] == "array" and seg[1] == array:
                return at
        raise KeyError(f"{self.section} has no array {array!r} in {edition}")

    def size(self, edition) -> int:
        return sum(self._width(seg) for seg in self._spec(edition))

    def decode(self, edition: str, raw: bytes) -> List[dict]:
        if len(raw) != self.size(edition):
            raise ValueError(f"{self.section}: {len(raw)} bytes, expected {self.size(edition)}")
        placed = list(self._placed(edition))
        scalar = lambda form, at: raw[at] if form in ("u8", "count8") else struct.unpack_from("<I", raw, at)[0]
        counts = {seg[1]: scalar(seg[0], at) for at, seg in placed if seg[0].startswith("count")}
        header, records = {"kind": "header"}, []
        for at, seg in placed:
            form = seg[0]
            if form in ("u8", "u32"):
                header[seg[1]] = scalar(form, at)
            elif form == "raw":
                header[seg[1]] = bytes(raw[at:at + seg[2]])
            elif form == "array":
                _, name, capacity, codec = seg
                count = counts[name]
                if count > capacity:
                    raise ValueError(f"{self.section}.{name}: count {count} over capacity {capacity}")
                for i in range(count):
                    record = codec.decode(raw[at + i * codec.size:at + (i + 1) * codec.size])
                    record["kind"] = codec.kind
                    records.append(record)
                slack = raw[at + count * codec.size:at + capacity * codec.size]
                if any(slack):
                    header[f"{edition}_{name}_slack"] = bytes(slack)
        return [header] + records

    def encode(self, edition: str, records: List[dict], capacity: Optional[int] = None) -> bytes:
        """``capacity`` lowers the limit of the section's first array; the edition's own limit
        always applies."""
        spec = self._spec(edition)
        headers = [r for r in records if r["kind"] == "header"]
        if len(headers) > 1:
            raise ValueError(f"{self.section}: more than one header record")
        header = headers[0] if headers else {}
        arrays = self._arrays(edition)
        known = {"header"} | {seg[3].kind for seg in arrays}
        stray = sorted({r["kind"] for r in records} - known)
        if stray:
            raise ValueError(f"{self.section}: record kinds {stray} do not belong here")
        by_array = {}
        for index, (_, name, limit, codec) in enumerate(arrays):
            members = [r for r in records if r["kind"] == codec.kind]
            if index == 0 and capacity is not None:
                if capacity > limit:
                    raise ValueError(f"{self.section}: capacity {capacity} over the format's {limit}")
                limit = capacity
            if len(members) > limit:
                raise CapacityExceeded(self.section, len(members), limit)
            by_array[name] = members  # padding below uses the format's capacity, not ``limit``
        out = bytearray()
        for seg in spec:
            form = seg[0]
            if form == "u8":
                out.append(header.get(seg[1], 0) if _mine(seg[1], edition) else 0)
            elif form == "u32":
                out += struct.pack("<I", header.get(seg[1], 0) if _mine(seg[1], edition) else 0)
            elif form == "raw":
                value = header.get(seg[1], b"") if _mine(seg[1], edition) else b""
                out += _fixed(value, seg[2], f"{self.section}.{seg[1]}")
            elif form == "count8":
                out.append(len(by_array[seg[1]]))
            elif form == "count32":
                out += struct.pack("<I", len(by_array[seg[1]]))
            elif form == "array":
                _, name, limit, codec = seg
                for record in by_array[name]:
                    out += codec.encode(record)
                slack_size = (limit - len(by_array[name])) * codec.size
                out += _fixed(header.get(f"{edition}_{name}_slack", b""), slack_size,
                              f"{self.section}.{name} slack")
        return bytes(out)


_ITEM, _ID, _VEHICLE = OwnedItem(), U32Id(), Vehicle()
_SAVED = {e: SavedOutfit(e) for e in ("srtt", "srttr")}
_OUTFIT_CAP = {"srtt": 74, "srttr": 84}   # SRTT 0x821bc0 (< 0x4a), SRTTR 0x1403d06c0 (< 0x54)


def _both(build):
    return {e: build(e) for e in ("srtt", "srttr")}


def _wardrobe_alt(e):
    spec = [("u32", "version")]
    if e == "srttr":
        spec.append(("u32", "srttr_unk_04"))
    return spec + [("count32", "items"), ("array", "items", 0x800, _ITEM)]


def _outfit(e):
    return [("array", "ids", _OUTFIT_CAP[e], _ID), ("count8", "ids"),
            ("raw", f"{e}_pad", 3 if e == "srtt" else 7)]


def _saved_outfits(e):
    return [("array", "outfits", 32, _SAVED[e]), ("count32", "outfits")]


def _garage(e):
    spec = [("count32", "vehicles"), ("array", "vehicles", 152, _VEHICLE), ("u32", "counter")]
    return spec + ([("u32", "srttr_pad")] if e == "srttr" else [])


def _garage_alt(e):
    return [("count32", "vehicles"), ("array", "vehicles", 20, _VEHICLE), ("u32", "pad"),
            ("raw", "tail", 0x28)]


def _h28_state(e):
    spec = [("raw", "state", 0x5FC), ("raw", "block_308", 0x308),
            ("array", "status", 16, Pair("status")), ("count32", "status"),
            ("count8", "ids"), ("raw", "pad_ids", 3), ("array", "ids", _OUTFIT_CAP[e], _ID),
            ("count32", "outfits")]
    if e == "srttr":
        spec.append(("raw", "srttr_pad_outfits", 4))
    spec += [("array", "outfits", 32, _SAVED[e]),
             ("count32", "table"), ("array", "table", 32, Pair("table")),
             ("raw", f"{e}_pad_table", 4 if e == "srtt" else 12)]
    return spec


def _h29(e):
    return [("raw", "data", layout.load(e).section("h29_b96190").size)]


CODECS: Dict[str, SectionCodec] = {
    "wardrobe": SectionCodec("wardrobe", _both(lambda e: [("count32", "items"),
                                                        ("array", "items", 0x800, _ITEM)])),
    "wardrobe_alt": SectionCodec("wardrobe_alt", _both(_wardrobe_alt)),
    "outfit": SectionCodec("outfit", _both(_outfit)),
    "saved_outfits": SectionCodec("saved_outfits", _both(_saved_outfits)),
    "garage": SectionCodec("garage", _both(_garage)),
    "garage_alt": SectionCodec("garage_alt", _both(_garage_alt)),
    "h28_state": SectionCodec("h28_state", _both(_h28_state)),
    "h29_b96190": SectionCodec("h29_b96190", _both(_h29)),
}
