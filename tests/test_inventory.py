import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCANNER = ROOT / "tools" / "inventory.py"
CORPUS = ROOT / "examples"


def scan(corpus):
    result = subprocess.run(
        [sys.executable, str(SCANNER), str(corpus)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


class InventoryTest(unittest.TestCase):
    def test_separate_roots_and_duplicate_payloads(self):
        data = bytes(range(40))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with zipfile.ZipFile(root / "fixture.zip", "w") as archive:
                archive.writestr("wrapper/A/SR3SAVE_03.SR3S_PC", data)
                archive.writestr("wrapper/B/sr3save_03.sr3s_pc", data)
                archive.writestr("wrapper/B/sr3def_profile", b"profile")
                archive.writestr("wrapper/remotecache.vdf", b"metadata")

            manifest = scan(root)

        first, profile, second = manifest["members"]
        self.assertEqual(first, {
            "archive": "fixture.zip",
            "member_path": "wrapper/A/SR3SAVE_03.SR3S_PC",
            "logical_set": "wrapper/A",
            "slot_number": 3,
            "role": "slot",
            "byte_length": 40,
            "sha256": hashlib.sha256(data).hexdigest(),
            "header_hex": data[:32].hex(),
            "duplicate": True,
        })
        self.assertEqual(second["logical_set"], "wrapper/B")
        self.assertTrue(second["duplicate"])
        self.assertEqual(profile["role"], "profile")
        self.assertIsNone(profile["slot_number"])
        self.assertEqual(profile["header_hex"], b"profile".hex())
        self.assertFalse(profile["duplicate"])

    @unittest.skipUnless(CORPUS.is_dir(), "local fixture corpus is unavailable")
    def test_scan_all_supplied_archives(self):
        manifest = scan(CORPUS)
        self.assertEqual(len(manifest["archives"]), 6)
        self.assertEqual(len(manifest["members"]), 55)
        self.assertEqual(
            {Path(path).suffix for path in manifest["archives"]},
            {".zip", ".rar", ".7z"},
        )
        self.assertEqual(
            {row["role"] for row in manifest["members"]},
            {"slot", "directory", "profile"},
        )


if __name__ == "__main__":
    unittest.main()
