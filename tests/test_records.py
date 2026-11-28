import unittest

from sr3save import layout, parse_slot
from sr3save.records import CODECS, CapacityExceeded
from tests.fixtures import native_files

EDITIONS = ("srtt", "srttr")


def slot_named(label_suffix, edition):
    for label, data in native_files("slot", edition):
        if label.endswith(label_suffix):
            return parse_slot(data)
    raise AssertionError(f"no fixture ending {label_suffix}")


def shared(record):
    """Drop the fields only one edition has, recursively."""
    if isinstance(record, dict):
        return {k: shared(v) for k, v in record.items() if not k.startswith(("srtt_", "srttr_"))}
    if isinstance(record, list):
        return [shared(v) for v in record]
    return record


def items(records, kind):
    return [r for r in records if r["kind"] == kind]


class RoundTripMixin:
    section = None

    def test_roundtrip(self):
        codec = CODECS[self.section]
        for edition in EDITIONS:
            files = native_files("slot", edition)
            self.assertTrue(files)
            for label, data in files:
                raw = parse_slot(data).sections[self.section]
                with self.subTest(label=label):
                    self.assertEqual(codec.encode(edition, codec.decode(edition, raw)), raw)


def roundtrip_case(name):
    return type(f"Test_{name}_roundtrip", (RoundTripMixin, unittest.TestCase), {"section": name})


for _name in ("wardrobe", "wardrobe_alt", "outfit", "saved_outfits", "garage", "garage_alt",
              "h28_state", "h29_b96190"):
    globals()[f"Test_{_name}_roundtrip"] = roundtrip_case(_name)


class ValueTest(unittest.TestCase):
    def test_wardrobe_purchase_srttr(self):
        slot = slot_named("srttr/07-cash-after/sr3save_02.sr3s_pc", "srttr")
        records = CODECS["wardrobe_alt"].decode("srttr", slot.sections["wardrobe_alt"])
        owned = items(records, "item")
        self.assertEqual(len(owned), 57)
        # The evidence doc gives the record's bytes, ff 02 b6 bc. The bitstream writer (SRTT
        # 0x8800f0) is LSB first, so the ID is their little-endian u32.
        self.assertEqual(owned[-1]["id"].to_bytes(4, "little").hex(), "ff02b6bc")
        self.assertEqual(items(records, "header")[0]["version"], 9)

    def test_garage_respray_srtt(self):
        slot = slot_named("srtt/10-colour-after/sr3save_01.sr3s_pc", "srtt")
        vehicle = items(CODECS["garage"].decode("srtt", slot.sections["garage"]), "vehicle")[42]
        self.assertEqual(vehicle["custom"][0x16:0x19], bytes([0xEC, 0x4C, 0xEC]))
        self.assertTrue(vehicle["flags"] & 0x10)

    def test_garage_respray_srttr(self):
        slot = slot_named("srttr/09-colour-after/sr3save_02.sr3s_pc", "srttr")
        vehicle = items(CODECS["garage"].decode("srttr", slot.sections["garage"]), "vehicle")[31]
        self.assertTrue(vehicle["flags"] & 0x10)

    def test_srttr_saved_outfit_names(self):
        names = set()
        for label, data in native_files("slot", "srttr"):
            records = CODECS["h28_state"].decode("srttr", parse_slot(data).sections["h28_state"])
            names.update(r["name"] for r in items(records, "saved_outfit"))
        self.assertIn("THUG", names)


class SizeTest(unittest.TestCase):
    def test_codec_sizes_match_layout(self):
        for name, codec in CODECS.items():
            for edition in EDITIONS:
                with self.subTest(section=name, edition=edition):
                    self.assertEqual(codec.size(edition), layout.load(edition).section(name).size)


class CrossEditionTest(unittest.TestCase):
    """A record decoded from one edition encodes into the other and decodes back unchanged."""

    def check(self, section, kind, source, target):
        codec = CODECS[section]
        for label, data in native_files("slot", source):
            records = codec.decode(source, parse_slot(data).sections[section])
            wanted = [r for r in records if r["kind"] == kind]
            if not wanted:
                continue
            raw = codec.encode(target, wanted)
            back = [r for r in codec.decode(target, raw) if r["kind"] == kind]
            with self.subTest(label=label):
                self.assertEqual(shared(back), shared(wanted))

    def test_outfit_ids(self):
        self.check("outfit", "outfit_item", "srtt", "srttr")

    def test_saved_outfits(self):
        self.check("saved_outfits", "saved_outfit", "srtt", "srttr")

    def test_h28_saved_outfits(self):
        self.check("h28_state", "saved_outfit", "srttr", "srtt")

    def test_garage(self):
        self.check("garage", "vehicle", "srttr", "srtt")

    def test_wardrobe_alt(self):
        self.check("wardrobe_alt", "item", "srttr", "srtt")


class CapacityTest(unittest.TestCase):
    def test_capacity_exceeded(self):
        cases = {"wardrobe": ("item", 0x800), "outfit": ("outfit_item", 74),
                 "saved_outfits": ("saved_outfit", 32), "garage": ("vehicle", 152),
                 "garage_alt": ("vehicle", 20)}
        label, data = native_files("slot", "srtt")[0]
        slot = parse_slot(data)
        for section, (kind, capacity) in cases.items():
            codec = CODECS[section]
            one = items(codec.decode("srtt", slot.sections[section]), kind)[:1]
            if not one:
                continue
            with self.subTest(section=section):
                codec.encode("srtt", one * capacity)
                with self.assertRaises(CapacityExceeded) as caught:
                    codec.encode("srtt", one * (capacity + 1))
                self.assertEqual((caught.exception.section, caught.exception.count,
                                  caught.exception.capacity), (section, capacity + 1, capacity))

    def test_explicit_capacity(self):
        label, data = native_files("slot", "srttr")[0]
        records = CODECS["outfit"].decode("srttr", parse_slot(data).sections["outfit"])
        owned = items(records, "outfit_item")
        self.assertTrue(owned)
        with self.assertRaises(CapacityExceeded):
            CODECS["outfit"].encode("srttr", owned, capacity=len(owned) - 1)
        raw = CODECS["outfit"].encode("srttr", owned, capacity=len(owned))
        self.assertEqual(len(raw), CODECS["outfit"].size("srttr"))
        with self.assertRaises(ValueError):
            CODECS["outfit"].encode("srttr", owned, capacity=85)

    def test_srttr_outfit_overflows_srtt(self):
        record = {"kind": "outfit_item", "id": 1}
        CODECS["outfit"].encode("srttr", [record] * 84)
        with self.assertRaises(CapacityExceeded):
            CODECS["outfit"].encode("srtt", [record] * 84)


if __name__ == "__main__":
    unittest.main()
