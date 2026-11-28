import unittest

from sr3save import parse_slot, vehcust
from sr3save.records import CODECS
from tests.fixtures import EXAMPLES, native_files

HOLDING = EXAMPLES / "local-backup" / "srttr-real-holding-2026-11-28"
CRIMINAL, SOLAR, SOLAR_YRN = 61, 66, 106        # truck_4dr_pickup07, car_4dr_compact01, …_yrn
JUNK_CLUTTER, EXHAUST, JIMMY = 2569056203, 359101871, 740905828   # name hashes
# GOG captures whose slots came from the converter, before blobs were translated (plan Task 10a).
CONVERTED_CAPTURES = tuple(f"captures/srtt/{n}-" for n in (12, 13, 14, 15, 18, 19, 20))


def garage_blobs(data):
    slot = parse_slot(data)
    for section in ("garage", "garage_alt"):
        for record in CODECS[section].decode(slot.edition, slot.sections[section]):
            if record["kind"] == "vehicle":
                yield slot.edition, record


def holding_blobs(vehicle):
    if not HOLDING.is_dir():
        raise unittest.SkipTest("the owner's holding set is not present")
    found = [record["custom"] for path in sorted(HOLDING.glob("sr3save_*.sr3s_pc"))
             for _, record in garage_blobs(path.read_bytes()) if record["vehicle"] == vehicle]
    return list(dict.fromkeys(found))


def slots(fields, kind="slot"):
    return {f.key: f for f in fields if f.kind == kind}


class BlobCodecTest(unittest.TestCase):
    def test_blob_roundtrip_all_fixtures(self):
        seen = {"srtt": 0, "srttr": 0}
        for edition in ("srtt", "srttr"):
            for label, data in native_files("slot", edition):
                for _, record in garage_blobs(data):
                    blob, vehicle = record["custom"], record["vehicle"]
                    with self.subTest(label=label, vehicle=vehicle):
                        try:
                            fields = vehcust.decode(edition, vehicle, blob)
                        except vehcust.BlobError:
                            # Only converter output may hold a blob its own edition can't read.
                            self.assertTrue(any(c in label for c in CONVERTED_CAPTURES), label)
                            continue
                        self.assertEqual(vehcust.encode(edition, vehicle, fields), blob)
                        seen[edition] += bool(blob)
        self.assertGreater(seen["srtt"], 1000)
        self.assertGreater(seen["srttr"], 1000)

    def test_empty_blob(self):
        self.assertEqual(vehcust.decode("srtt", SOLAR, b""), [])
        self.assertEqual(vehcust.encode("srtt", SOLAR, []), b"")

    def test_rejects_drifted_blob(self):
        """A blob read against the wrong table runs out of range, as in the crash."""
        for blob in holding_blobs(SOLAR_YRN):
            with self.assertRaises(vehcust.BlobError):
                vehcust.decode("srtt", SOLAR_YRN, blob)


class TranslationTest(unittest.TestCase):
    def translate(self, vehicle, blob):
        fields = vehcust.decode("srttr", vehicle, blob)
        out, problems = vehcust.translate(fields, vehicle)
        encoded = vehcust.encode("srtt", vehicle, out)
        self.assertEqual(vehcust.decode("srtt", vehicle, encoded), out)
        return fields, out, problems

    def test_criminal_translation(self):
        blobs = holding_blobs(CRIMINAL)
        self.assertGreaterEqual(len(blobs), 3)
        table = vehcust.table("srtt", CRIMINAL)
        names = {h for h, _ in table.slots}
        for blob in blobs:
            fields, out, problems = self.translate(CRIMINAL, blob)
            for f in out:
                if f.kind == "slot":
                    self.assertIn(f.key[0], names)
            dropped = set(slots(fields)) - set(slots(out))
            self.assertTrue(dropped <= {(JUNK_CLUTTER, 0)}, dropped)
            self.assertEqual(len(problems), len(dropped))
            self.assertEqual([f for f in fields if f.key != (JUNK_CLUTTER, 0)], out)

    def test_solar_translation(self):
        """The base Solar's tables match, so its blob is unchanged. The dlc1 SOLAR (…_yrn) that
        crashed loses only SRTTR's extra Exhaust slot."""
        for blob in holding_blobs(SOLAR):
            fields, out, problems = self.translate(SOLAR, blob)
            self.assertEqual((out, problems), (fields, []))
            self.assertEqual(vehcust.encode("srtt", SOLAR, out), blob)
        blobs = holding_blobs(SOLAR_YRN)
        self.assertTrue(blobs)
        for blob in blobs:
            fields, out, problems = self.translate(SOLAR_YRN, blob)
            self.assertEqual([f for f in fields if f.key != (EXHAUST, 0)], out)
            self.assertEqual(len(problems), len(fields) - len(out))

    def test_missing_variant_gets_default(self):
        jimmy = vehcust.variant_index("srttr", CRIMINAL, (JIMMY, 0))
        self.assertIsNotNone(jimmy)
        self.assertIsNone(vehcust.variant_index("srtt", CRIMINAL, (JIMMY, 0)))
        fields = [f if f.kind != "variant" else vehcust.Field("variant", (), (JIMMY, 0))
                  for f in vehcust.decode("srttr", CRIMINAL, holding_blobs(CRIMINAL)[0])]
        out, problems = vehcust.translate(fields, CRIMINAL)
        variant = next(f for f in out if f.kind == "variant")
        self.assertEqual(vehcust.variant_index("srtt", CRIMINAL, variant.value), 0)
        self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
