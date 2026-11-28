import struct
import unittest

from sr3save import UnknownVersion, detect_edition, integrity, layout
from sr3save.slot import Slot, parse_slot, serialize_slot
from tests.fixtures import native_files

CASH = 0x4a70


class SlotTest(unittest.TestCase):
    def test_roundtrip_all_native(self):
        for edition in ("srtt", "srttr"):
            files = native_files("slot", edition)
            self.assertTrue(files)
            for label, data in files:
                with self.subTest(label=label):
                    slot = parse_slot(data)
                    self.assertEqual(slot.edition, edition)
                    names = [s.name for s in layout.load(edition).sections]
                    self.assertEqual(list(slot.sections), names)
                    self.assertEqual(serialize_slot(slot), data)

    def test_truncated_rejected(self):
        label, data = native_files("slot")[0]
        with self.assertRaisesRegex(ValueError, "slot length"):
            parse_slot(data[:-1])
        with self.assertRaisesRegex(ValueError, "slot length"):
            parse_slot(data + b"\0")

    def test_unknown_version_rejected(self):
        label, data = native_files("slot")[0]
        bad = bytearray(data)
        struct.pack_into("<I", bad, 0x08, 95)
        with self.assertRaises(UnknownVersion):
            parse_slot(bytes(bad))

    def test_section_edit_recomputes(self):
        for edition in ("srtt", "srttr"):
            label, data = native_files("slot", edition)[0]
            slot = parse_slot(data)
            section = layout.load(edition).section_at(CASH)
            raw = bytearray(slot.sections[section.name])
            struct.pack_into("<I", raw, CASH - section.offset, 12345600)
            slot.sections[section.name] = bytes(raw)
            out = serialize_slot(slot)
            with self.subTest(label=label):
                self.assertEqual(struct.unpack_from("<I", out, CASH)[0], 12345600)
                self.assertTrue(integrity.verify(out, "slot", edition))
                self.assertEqual(detect_edition(out), edition)

    def test_wrong_section_size_rejected(self):
        label, data = native_files("slot")[0]
        slot = parse_slot(data)
        name = next(iter(slot.sections))
        slot.sections[name] = slot.sections[name] + b"\0"
        with self.assertRaisesRegex(ValueError, name):
            serialize_slot(slot)

    def test_missing_section_rejected(self):
        label, data = native_files("slot")[0]
        slot = parse_slot(data)
        name = list(slot.sections)[-1]
        del slot.sections[name]
        with self.assertRaisesRegex(ValueError, name):
            serialize_slot(slot)


if __name__ == "__main__":
    unittest.main()
