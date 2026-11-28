import struct
import unittest

from sr3save.edition import UnknownVersion, detect_edition
from tests.fixtures import native_files

SLOT_SIZE = 108776
HUNDRED_SAVE_RAR = "srtt/Saints Row The Third 100 Savegame.rar"


def slot_with_version(version, size=SLOT_SIZE):
    data = bytearray(size)
    struct.pack_into("<I", data, 0x08, version)
    return bytes(data)


class DetectEditionTest(unittest.TestCase):
    def test_known_headers(self):
        self.assertEqual(detect_edition(slot_with_version(94)), "srtt")
        self.assertEqual(detect_edition(slot_with_version(101)), "srttr")

    def test_unknown_header(self):
        with self.assertRaises(UnknownVersion):
            detect_edition(slot_with_version(95))
        with self.assertRaises(UnknownVersion):
            detect_edition(slot_with_version(94)[:11])


class FixtureTest(unittest.TestCase):
    def test_edition_from_header_not_path(self):
        slots = [data for label, data in native_files("slot") if label.startswith(HUNDRED_SAVE_RAR + "/")]
        self.assertEqual(len(slots), 32)
        for data in slots:
            self.assertEqual(detect_edition(data), "srttr")

    def test_fixture_counts(self):
        slots = native_files("slot")
        self.assertGreaterEqual(len(slots), 50)
        for label, data in slots:
            self.assertEqual(len(data), SLOT_SIZE, label)

    def test_edition_filter_and_companions(self):
        for edition in ("srtt", "srttr"):
            for role in ("slot", "directory", "profile"):
                files = native_files(role, edition)
                self.assertTrue(files, (role, edition))
        for label, data in native_files("profile", "srttr"):
            self.assertIn(len(data), (16920, 16936), label)
        for label, data in native_files("profile", "srtt"):
            self.assertEqual(len(data), 16968, label)


if __name__ == "__main__":
    unittest.main()
