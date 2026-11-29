import re
import struct
import unittest
from pathlib import Path

from sr3save import integrity, layout, parse_slot, serialize_slot, vehcust
from sr3save.convert import (UNLOCKABLE_CAPACITY, activity_orders, content_ids, convert_slot,
                             unlockable_entries)
from sr3save.records import CODECS
from tests.fixtures import EXAMPLES, native_files

CASH = 0x4A70
HOLDING = EXAMPLES / "local-backup" / "srttr-real-holding-2026-11-28"
# Captures 12 onwards hold converter output (docs/evidence/2026-11-29-qualification.md).
CONVERTED_CAPTURE = re.compile(r"captures/srtt/(1[2-9]|[2-9][0-9])-")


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
    for section in ("garage", "garage_alt"):
        replace_records(slot, section, lambda rs: [_carryable(r) for r in rs])
    for section in ("player_stats", "h28_state"):
        raw = bytearray(slot.sections[section])
        for i, h, _ in unlockable_entries(raw):
            if h not in ids.srtt_unlockables:
                set_unlock_flags(raw, i, (0, 0, 0))
        slot.sections[section] = bytes(raw)
    return serialize_slot(slot)


def set_unlock_flags(raw, index, flags):
    for k, bit in enumerate(flags):
        at = 4 * UNLOCKABLE_CAPACITY + 0x2C * k + (index >> 3)
        raw[at] = raw[at] & ~(1 << (index & 7)) | (bit << (index & 7))


def _carryable(record):
    """A garage record with only the customisation SRTT's table can hold."""
    if record["kind"] != "vehicle":
        return record
    fields, _ = vehcust.translate(vehcust.decode("srttr", record["vehicle"], record["custom"]), record["vehicle"])
    return dict(record, custom=vehcust.encode("srttr", record["vehicle"], fields))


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

    def test_srttr_only_unlockable_reported(self):
        """An unlocked unlockable SRTT has no entry for is reported where the source holds it,
        and a locked one is not: SRTT drops both on load, but only the first loses anything."""
        ids = content_ids()
        absent = 0x12345678
        self.assertNotIn(absent, ids.srtt_unlockables)
        slot = parse_slot(clean_source())
        raw = bytearray(slot.sections["h28_state"])
        n = len(unlockable_entries(raw))
        struct.pack_into("<II", raw, 4 * n, absent, absent + 1)
        set_unlock_flags(raw, n, (1, 1, 0))
        set_unlock_flags(raw, n + 1, (0, 0, 0))
        slot.sections["h28_state"] = bytes(raw)
        source = serialize_slot(slot)
        result = convert_slot(source)
        self.assertIsNone(result.data)
        self.assertEqual([(d.section, d.offset, d.kind) for d in result.diagnostics],
                         [("h28_state", layout.load("srttr").section("h28_state").offset + 4 * n,
                           "srttr_only")])
        converted = parse_slot(convert_slot(source, allow_partial=True).data)
        self.assertEqual(converted.sections["h28_state"][:4 * UNLOCKABLE_CAPACITY + 3 * 0x2C],
                         bytes(raw[:4 * UNLOCKABLE_CAPACITY + 3 * 0x2C]))

    def test_unlockable_table_matches_native_writes(self):
        """SRTT's writer (0x71c980) saves every entry of its live table, so a native slot lists
        exactly the unlockables ids.json gives for that edition."""
        raw = __import__("json").loads((layout.LAYOUTS / "ids.json").read_text())["unlockable"]
        tables = {"srtt": {s for s, r in raw if s is not None}, "srttr": {r for s, r in raw if r is not None}}
        sources = [("srtt", label, data) for label, data in native_files("slot", "srtt")]
        if HOLDING.is_dir():
            sources += [("srttr", p.name, p.read_bytes()) for p in sorted(HOLDING.glob("sr3save_*.sr3s_pc"))]
        checked = 0
        for edition, label, data in sources:
            slot = parse_slot(data)
            listed = {h for sec in ("player_stats", "h28_state") for _, h, _ in unlockable_entries(slot.sections[sec])}
            if edition == "srtt" and len(listed) != len(tables["srtt"]):
                continue    # written by an install with a different DLC set
            with self.subTest(label=label):
                self.assertEqual(listed, tables[edition])
                checked += 1
        if not checked:
            raise unittest.SkipTest("no native slot from these installs")

    def test_activity_order_matches_native_records(self):
        """Every native slot keeps its activity progress records in its edition's registration
        order (docs/re/activities.md). Converter output keeps SRTTR's record order, so captures
        of converted sets are left out."""
        orders = activity_orders()
        self.assertEqual(sorted(orders["srtt"]), sorted(orders["srttr"]))
        self.assertEqual(len(orders["srtt"]), 60)
        for edition in ("srtt", "srttr"):
            for label, data in native_files("slot", edition):
                if CONVERTED_CAPTURE.search(label):
                    continue
                with self.subTest(label=label):
                    raw = parse_slot(data).sections["mission_state"]
                    count = struct.unpack_from("<I", raw, 0x304)[0]
                    self.assertEqual([struct.unpack_from("<I", raw, 4 + 12 * i)[0] for i in range(count)],
                                     orders[edition])

    def test_discovered_activities_follow_names(self):
        orders = activity_orders()

        def discovered(data, edition):
            raw = parse_slot(data).sections["mission_flags"]
            return {orders[edition][i] for i in range(60) if raw[i >> 3] >> (i & 7) & 1}
        for label, data in native_files("slot", "srttr"):
            with self.subTest(label=label):
                result = convert_slot(data, allow_partial=True)
                self.assertEqual(discovered(result.data, "srtt"), discovered(data, "srttr"))
                self.assertEqual(parse_slot(result.data).sections["mission_flags"][-1] & 0xF0, 0)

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

    def test_garage_never_copies_raw(self):
        """Each output blob is the SRTT encoding of the translated SRTTR fields, and decodes
        under SRTT's tables (docs/re/vehicle-customisation.md)."""
        sources = [data for _, data in native_files("slot", "srttr")]
        if HOLDING.is_dir():
            sources += [p.read_bytes() for p in sorted(HOLDING.glob("sr3save_*.sr3s_pc"))]
        changed = 0
        for i, data in enumerate(sources):
            src = parse_slot(data)
            src_vehicles = [r for sec in ("garage", "garage_alt")
                            for r in CODECS[sec].decode("srttr", src.sections[sec]) if r["kind"] == "vehicle"]
            out = parse_slot(convert_slot(data, allow_partial=True).data)
            out_vehicles = [r for sec in ("garage", "garage_alt")
                            for r in CODECS[sec].decode("srtt", out.sections[sec]) if r["kind"] == "vehicle"]
            self.assertEqual(len(out_vehicles), len(src_vehicles))
            by_object = {r["object_id"]: r for r in out_vehicles}
            for record in src_vehicles:
                with self.subTest(source=i, vehicle=record["vehicle"]):
                    converted = by_object[record["object_id"]]
                    fields, _ = vehcust.translate(
                        vehcust.decode("srttr", record["vehicle"], record["custom"]), record["vehicle"])
                    self.assertEqual(converted["custom"], vehcust.encode("srtt", converted["vehicle"], fields))
                    vehcust.decode("srtt", converted["vehicle"], converted["custom"])
                    changed += converted["custom"] != record["custom"]
        if HOLDING.is_dir():
            self.assertGreater(changed, 0)


if __name__ == "__main__":
    unittest.main()
