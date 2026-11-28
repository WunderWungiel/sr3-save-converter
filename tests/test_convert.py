import struct
import unittest
from pathlib import Path

from sr3save import integrity, layout, parse_slot, serialize_slot
from sr3save.convert import content_ids, convert_slot
from sr3save.records import CODECS
from tests.fixtures import EXAMPLES, native_files

CASH = 0x4A70
HOLDING = EXAMPLES / "local-backup" / "srttr-real-holding-2026-11-28"


def owned(slot, edition):
    return [r for sec in ("wardrobe", "wardrobe_alt")
            for r in CODECS[sec].decode(edition, slot.sections[sec]) if r["kind"] == "item"]


def replace_records(slot, section, edit):
    """Decode a section of an srttr slot, let ``edit`` change the records, and re-encode it."""
    records = CODECS[section].decode("srttr", slot.sections[section])
    slot.sections[section] = CODECS[section].encode("srttr", edit(records))
    return slot


def clean_source():
    """An SRTTR slot that converts with no diagnostics: the first native slot, minus anything
    the SRTT install lacks."""
    label, data = native_files("slot", "srttr")[0]
    ids = content_ids()
    slot = parse_slot(data)
    for section in ("wardrobe", "wardrobe_alt"):
        replace_records(slot, section, lambda rs: [r for r in rs if r["kind"] != "item"
                                                   or r["id"] in ids.items])
    return serialize_slot(slot)


class ConvertTest(unittest.TestCase):
    def test_convert_all_srttr_native(self):
        files = native_files("slot", "srttr")
        self.assertTrue(files)
        for label, data in files:
            with self.subTest(label=label):
                result = convert_slot(data, allow_partial=True)
                self.assertIsNotNone(result.data)
                out = parse_slot(result.data)
                self.assertEqual(out.edition, "srtt")
                self.assertTrue(integrity.verify(result.data, "slot", "srtt"))
                self.assertEqual(serialize_slot(out), result.data)
                self.assertEqual(result.data[CASH:CASH + 4], data[CASH:CASH + 4])

    def test_header_rebuilt_as_srtt_writer(self):
        result = convert_slot(clean_source())
        self.assertEqual(result.diagnostics, [])
        version, one, build = struct.unpack_from("<III", result.data, 8)
        self.assertEqual((version, one, build), (94, 1, 0xF0F6E))

    def test_wardrobe_preserved(self):
        ids = content_ids()
        for label, data in native_files("slot", "srttr"):
            with self.subTest(label=label):
                result = convert_slot(data, allow_partial=True)
                source = [ids.items[r["id"]][0] for r in owned(parse_slot(data), "srttr")
                          if r["id"] in ids.items]
                converted = [r["id"] for r in owned(parse_slot(result.data), "srtt")]
                self.assertEqual(sorted(converted), sorted(source))

    def test_srtt_split_rule(self):
        """Base-table items in the flag-0 list, DLC-table items in flag 1; garage split at 0x67."""
        ids = content_ids()
        for label, data in native_files("slot", "srttr")[:8]:
            out = parse_slot(convert_slot(data, allow_partial=True).data)
            for section, base in (("wardrobe", True), ("wardrobe_alt", False)):
                for r in CODECS[section].decode("srtt", out.sections[section]):
                    if r["kind"] == "item":
                        self.assertEqual(ids.srtt_item_base[r["id"]], base, (label, hex(r["id"])))
            for section, alt in (("garage", False), ("garage_alt", True)):
                for r in CODECS[section].decode("srtt", out.sections[section]):
                    if r["kind"] == "vehicle":
                        self.assertEqual(r["vehicle"] > 0x67, alt)

    def test_unmapped_id_blocks(self):
        absent = 0x12345678
        ids = content_ids()
        self.assertNotIn(absent, ids.items)
        slot = parse_slot(clean_source())

        def insert(records):
            return records + [{"kind": "item", "id": absent, "variants": [0xFF] * 3}]
        source = serialize_slot(replace_records(slot, "wardrobe", insert))
        result = convert_slot(source)
        self.assertIsNone(result.data)
        unmapped = [d for d in result.diagnostics if d.kind == "unmapped_id"]
        self.assertEqual(len(unmapped), 1, result.diagnostics)
        self.assertEqual(unmapped[0].section, "wardrobe")
        count = struct.unpack_from("<I", source, layout.load("srttr").section("wardrobe").offset)[0]
        self.assertEqual(unmapped[0].offset, 0x4F70 + 8 * (count - 1))
        self.assertIsNotNone(convert_slot(source, allow_partial=True).data)

    def test_rejects_srtt_source(self):
        label, data = native_files("slot", "srtt")[0]
        with self.assertRaises(ValueError):
            convert_slot(data)

    def test_no_unresolved_sections(self):
        slots = sorted(HOLDING.glob("sr3save_*.sr3s_pc")) if HOLDING.is_dir() else []
        if not slots:
            raise unittest.SkipTest("owner's holding set not present")
        for path in slots:
            with self.subTest(slot=path.name):
                result = convert_slot(path.read_bytes(), allow_partial=True)
                self.assertEqual([d for d in result.diagnostics if d.kind == "unresolved_section"], [])


if __name__ == "__main__":
    unittest.main()
