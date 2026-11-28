import struct
import unittest

from sr3save import layout
from tests.fixtures import native_files

SLOT_SIZE = 108776
STATUSES = {"decoded", "opaque", "unused", "unresolved"}


class LayoutShapeMixin:
    edition = None

    def setUp(self):
        self.layout = layout.load(self.edition)

    def test_tiles_file(self):
        sections = self.layout.sections
        self.assertEqual(self.layout.file_size, SLOT_SIZE)
        self.assertEqual(sections[0].offset, 0)
        for before, after in zip(sections, sections[1:]):
            self.assertEqual(before.offset + before.size, after.offset, (before.name, after.name))
        self.assertEqual(sections[-1].offset + sections[-1].size, SLOT_SIZE)

    def test_fields_valid(self):
        names = [s.name for s in self.layout.sections]
        self.assertEqual(len(names), len(set(names)))
        for s in self.layout.sections:
            self.assertGreater(s.size, 0, s.name)
            self.assertIn(s.status, STATUSES, s.name)
            self.assertRegex(s.name, r"^[a-z][a-z0-9_]*$")

    def test_section_at_bounds(self):
        self.assertEqual(self.layout.section_at(0).name, self.layout.sections[0].name)
        self.assertEqual(self.layout.section_at(SLOT_SIZE - 1).name, self.layout.sections[-1].name)
        with self.assertRaises(ValueError):
            self.layout.section_at(SLOT_SIZE)

    # (section, offset of the u32 count within it, offset of the first record, capacity, record size)
    ARRAYS = {
        "srtt": [("wardrobe", 0x0, 0x4, 0x800, 8), ("wardrobe_alt", 0x4, 0x8, 0x800, 8),
                 ("garage", 0x0, 0x4, 0x98, 0x70), ("garage_alt", 0x0, 0x4, 0x14, 0x70)],
        "srttr": [("wardrobe", 0x0, 0x4, 0x800, 8), ("wardrobe_alt", 0x8, 0xc, 0x800, 8),
                  ("garage", 0x0, 0x4, 0x98, 0x70), ("garage_alt", 0x0, 0x4, 0x14, 0x70)],
    }

    def test_counts_within_capacity_and_tails_zero(self):
        for label, data in native_files("slot", self.edition):
            for name, count_at, first, capacity, size in self.ARRAYS[self.edition]:
                base = self.layout.section(name).offset
                count = struct.unpack_from("<I", data, base + count_at)[0]
                with self.subTest(label=label, section=name):
                    self.assertLessEqual(count, capacity)
                    start, end = base + first + count * size, base + first + capacity * size
                    self.assertEqual(data[start:end], bytes(end - start))

    def test_unused_is_zero(self):
        for label, data in native_files("slot", self.edition):
            for s in self.layout.sections:
                if s.status == "unused":
                    self.assertEqual(data[s.offset:s.offset + s.size], bytes(s.size), (label, s.name))


class SrttLayoutTest(LayoutShapeMixin, unittest.TestCase):
    edition = "srtt"

    def test_srtt_anchors(self):
        at = self.layout.section_at
        self.assertEqual(at(0x0060).name, "header")
        self.assertEqual(at(0x0900).name, "player_appearance")
        self.assertEqual(at(0x0900).size, 8788)
        self.assertEqual(at(0x37f0).name, "missions")
        self.assertEqual(at(0x3390).name, "stats")
        self.assertEqual(at(0x4008).name, "timers")
        self.assertEqual(at(0x4a70).name, "cash_and_stats")
        self.assertEqual(at(0x51d0).name, "wardrobe")
        self.assertEqual(at(0xb760).name, "garage")
        self.assertEqual(at(0xca0d).name, "garage")
        self.assertEqual(at(0x11d8c).name, "wardrobe_alt")
        self.assertEqual(at(0x18bd0).name, "dlc_packs")


class SrttrLayoutTest(LayoutShapeMixin, unittest.TestCase):
    edition = "srttr"

    def test_srttr_anchors(self):
        at = self.layout.section_at
        self.assertEqual(at(0x4a70).name, "cash_and_stats")
        self.assertEqual(at(0x51d0).name, "wardrobe")
        self.assertEqual(at(0x12040).name, "wardrobe_alt")
        self.assertEqual(at(0x12204).name, "wardrobe_alt")
        self.assertEqual(at(0xc7d0).name, "garage")
        self.assertEqual(at(0xc80c).name, "garage")

    def test_garage_records_share_format(self):
        # Evidence 2026-11-28: the respray changed record byte +0x49 and finish bit at +0x6c in both editions.
        srtt, srttr = layout.load("srtt").section("garage"), self.layout.section("garage")
        record = 0x70
        self.assertEqual((0xca0d - (srtt.offset + 4)) % record, (0xc7e9 - (srttr.offset + 4)) % record)
        self.assertEqual((0xca30 - (srtt.offset + 4)) % record, (0xc80c - (srttr.offset + 4)) % record)


class CrosswalkTest(unittest.TestCase):
    def test_crosswalk_covers_both(self):
        entries = layout.crosswalk()
        for edition in ("srtt", "srttr"):
            names = [getattr(e, edition) for e in entries if getattr(e, edition)]
            self.assertEqual(sorted(names), sorted(s.name for s in layout.load(edition).sections), edition)
        self.assertEqual(len({e.section for e in entries}), len(entries))

    def test_relations_match_layouts(self):
        srtt, srttr = layout.load("srtt"), layout.load("srttr")
        for e in layout.crosswalk():
            self.assertIn(e.relation, {"identical", "shifted", "reformatted", "srtt_only", "srttr_only"})
            if e.relation in ("identical", "shifted"):
                a, b = srtt.section(e.srtt), srttr.section(e.srttr)
                self.assertEqual(a.size, b.size, e.section)
                self.assertEqual(a.handler, b.handler, e.section)
                self.assertEqual(a.offset == b.offset, e.relation == "identical", e.section)
            if e.relation == "srtt_only":
                self.assertIsNone(e.srttr)
            if e.relation == "srttr_only":
                self.assertIsNone(e.srtt)

    def test_prefix_is_identical(self):
        # Every section before the outfit block sits at the same offset with the same size.
        for e in layout.crosswalk():
            if e.srtt and layout.load("srtt").section(e.srtt).offset < 0x8f70:
                self.assertEqual(e.relation, "identical", e.section)


if __name__ == "__main__":
    unittest.main()
