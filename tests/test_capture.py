import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "tools" / "capture.py"
DIFF = ROOT / "tools" / "savediff.py"
sys.path.insert(0, str(ROOT / "tools"))

from savediff import changed_ranges  # noqa: E402


def run(*args, check=True):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, check=check)


class ChangedRangesTest(unittest.TestCase):
    def test_merges_runs_separated_by_small_gaps(self):
        old = bytes(32)
        new = bytearray(old)
        new[4] = new[5] = 1
        new[8] = 1
        new[20] = 1
        self.assertEqual(changed_ranges(old, bytes(new), gap=3), [(4, 9), (20, 21)])
        self.assertEqual(changed_ranges(old, bytes(new), gap=0), [(4, 6), (8, 9), (20, 21)])

    def test_length_difference_is_a_trailing_range(self):
        self.assertEqual(changed_ranges(b"abc", b"abcde", gap=0), [(3, 5)])
        self.assertEqual(changed_ranges(b"abc", b"abc", gap=0), [])


class CaptureAndDiffTest(unittest.TestCase):
    def test_capture_snapshot_then_diff(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            source, store = temp / "game", temp / "store"
            source.mkdir()
            (source / "sr3save_00.sr3s_pc").write_bytes(bytes(16))
            (source / "sr3def_profile").write_bytes(b"profile")

            run(CAPTURE, "--source", source, "--store", store, "orig", "fresh", "--note", "new game")
            (source / "sr3save_00.sr3s_pc").write_bytes(bytes(8) + b"\x01" + bytes(7))
            run(CAPTURE, "--source", source, "--store", store, "orig", "repeat")

            first, second = sorted((store / "orig").iterdir())
            self.assertEqual([first.name, second.name], ["01-fresh", "02-repeat"])
            meta = json.loads((first / "capture.json").read_text())
            self.assertEqual(meta["label"], "fresh")
            self.assertEqual(meta["note"], "new game")
            self.assertEqual(
                {f["name"]: f["byte_length"] for f in meta["files"]},
                {"sr3save_00.sr3s_pc": 16, "sr3def_profile": 7},
            )

            again = run(CAPTURE, "--source", source, "--store", store, "orig", "fresh", check=False)
            self.assertNotEqual(again.returncode, 0)

            report = run(DIFF, first, second).stdout
            self.assertIn("sr3save_00.sr3s_pc: 1 range(s), 1 byte(s) differ", report)
            self.assertIn("0x00000008", report)
            self.assertIn("sr3def_profile: identical", report)


if __name__ == "__main__":
    unittest.main()
