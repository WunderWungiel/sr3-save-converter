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


if __name__ == "__main__":
    unittest.main()
