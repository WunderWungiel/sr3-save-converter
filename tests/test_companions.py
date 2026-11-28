import dataclasses
import struct
import unittest

from sr3save import integrity, parse_slot
from sr3save.directory import (LIVE_FIELDS, Directory, DirectoryEntry, entry_for_slot,
                               parse_directory, serialize_directory)
from tests.fixtures import native_files

EDITIONS = ("srtt", "srttr")


def slots_by_label():
    return {label: data for label, data in native_files("slot")}


def directory_pairs():
    """(directory label, edition, directory, slot number, slot bytes) for each used entry whose slot
    sits next to the directory in the same capture or archive folder."""
    slots = slots_by_label()
    for edition in EDITIONS:
        for label, data in native_files("directory", edition):
            folder = label.rsplit("/", 1)[0]
            directory = parse_directory(data, edition)
            for entry in directory.entries:
                slot = slots.get(f"{folder}/sr3save_{entry.slot:02d}.sr3s_pc")
                if entry.used and slot is not None:
                    yield label, edition, directory, entry, slot


class DirectoryTest(unittest.TestCase):
    def test_directory_roundtrip_all_native(self):
        for edition in EDITIONS:
            files = native_files("directory", edition)
            self.assertTrue(files)
            for label, data in files:
                with self.subTest(label=label):
                    directory = parse_directory(data, edition)
                    self.assertEqual(len(directory.entries), 24 if edition == "srtt" else 40)
                    self.assertTrue(directory.crc_ok)
                    self.assertEqual(serialize_directory(directory), data)

    def test_directory_cash_matches_slot(self):
        slots = slots_by_label()
        label, data = next((l, d) for l, d in native_files("directory", "srtt")
                           if l.startswith("captures/srtt/08-cash-after/"))
        entry = parse_directory(data, "srtt").entries[1]
        slot = slots["captures/srtt/08-cash-after/sr3save_01.sr3s_pc"]
        self.assertEqual(entry.cash_dollars, 7703748)
        self.assertEqual(entry.cash_dollars, struct.unpack_from("<I", slot, 0x4A70)[0] // 100)

    def test_entry_for_slot_matches_native(self):
        count = 0
        for label, edition, directory, native, slot in directory_pairs():
            built = entry_for_slot(parse_slot(slot), native.slot, base=native)
            with self.subTest(label=label, slot=native.slot):
                self.assertEqual(built, native)
            count += 1
        self.assertGreaterEqual(count, 50)

    def test_entry_without_base_leaves_live_fields_zero(self):
        label, edition, directory, native, slot = next(directory_pairs())
        built = entry_for_slot(parse_slot(slot), native.slot)
        for name in LIVE_FIELDS:
            self.assertEqual(getattr(built, name), 0)
        self.assertEqual(built.cash_dollars, native.cash_dollars)

    def test_serialize_recomputes_count_and_crc(self):
        label, data = native_files("directory", "srttr")[0]
        directory = parse_directory(data, "srttr")
        used = [e for e in directory.entries if e.used]
        directory.entries[used[0].slot] = DirectoryEntry.empty(used[0].slot)
        out = serialize_directory(directory)
        self.assertEqual(struct.unpack_from("<I", out, 4)[0], len(used) - 1)
        self.assertTrue(integrity.verify(out, "directory", "srttr"))
        self.assertFalse(parse_directory(out, "srttr").entries[used[0].slot].used)

    def test_field_range_checked(self):
        label, data = native_files("directory", "srtt")[0]
        directory = parse_directory(data, "srtt")
        entry = next(e for e in directory.entries if e.used)
        directory.entries[entry.slot] = dataclasses.replace(entry, level=64)
        with self.assertRaisesRegex(ValueError, "level"):
            serialize_directory(directory)

    def test_wrong_length_rejected(self):
        label, data = native_files("directory", "srtt")[0]
        with self.assertRaises(ValueError):
            parse_directory(data + b"\0", "srtt")
        with self.assertRaises(ValueError):
            parse_directory(data, "srttr")

    def test_directory_has_srtt_capacity(self):
        directory = Directory.empty("srtt")
        self.assertEqual(len(directory.entries), 24)
        out = serialize_directory(directory)
        self.assertEqual(len(out), 608)
        self.assertTrue(integrity.verify(out, "directory", "srtt"))


if __name__ == "__main__":
    unittest.main()
