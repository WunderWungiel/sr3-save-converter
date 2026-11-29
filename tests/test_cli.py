import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sr3save import convert, integrity, parse_slot
from sr3save.convert import convert_set
from sr3save.directory import parse_directory, serialize_directory
from sr3save.profile import parse_profile
from tests.fixtures import EXAMPLES

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "sr3.py"
HOLDING = EXAMPLES / "local-backup" / "srttr-real-holding-2026-11-28"
CASH = 0x4A70
sys.path.insert(0, str(ROOT / "tools"))

from capture import SOURCES  # noqa: E402


def cli(*args):
    return subprocess.run([sys.executable, "-B", str(CLI), *map(str, args)], capture_output=True, text=True)


def holding_copy(test):
    if not HOLDING.is_dir():
        raise unittest.SkipTest("the owner's holding set is not present")
    tmp = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, tmp)
    src = tmp / "src"
    shutil.copytree(HOLDING, src)
    return tmp, src


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class ConvertSetTest(unittest.TestCase):
    def test_convert_holding_set(self):
        tmp, src = holding_copy(self)
        out = tmp / "out"
        diagnostics = convert_set(src, out, allow_partial=True)
        # Each slot keeps hat_m_dallas (SRTTR-only) and a dlc1 SOLAR with an exhaust, a slot only
        # SRTTR's table has, and four unlocked dlc4 unlockables SRTT lacks (DLC_dallas,
        # Clothing_STAG/NG/Police). The owner's directory has no entry for slot 03, so its entry
        # is rebuilt without the live counts.
        kinds = sorted((d.file, d.kind) for d in diagnostics)
        self.assertEqual(kinds, sorted([(f"sr3save_0{n}.sr3s_pc", "unmapped_id") for n in range(4)] * 2
                                       + [(f"sr3save_0{n}.sr3s_pc", "srttr_only") for n in range(4)] * 4
                                       + [("savedir.sr3d_pc", "missing_companion")]), diagnostics)
        names = sorted(p.name for p in out.iterdir())
        self.assertEqual(names, ["savedir.sr3d_pc", "sr3def_profile", "sr3save_00.sr3s_pc",
                                 "sr3save_01.sr3s_pc", "sr3save_02.sr3s_pc", "sr3save_03.sr3s_pc"])
        directory = parse_directory((out / "savedir.sr3d_pc").read_bytes(), "srtt")
        self.assertTrue(directory.crc_ok)
        self.assertEqual([e.slot for e in directory.entries if e.used], [0, 1, 2, 3])
        for entry in directory.entries[:4]:
            data = (out / f"sr3save_{entry.slot:02d}.sr3s_pc").read_bytes()
            slot = parse_slot(data)
            self.assertEqual(slot.edition, "srtt")
            self.assertTrue(integrity.verify(data, "slot", "srtt"))
            self.assertEqual(entry.cash_dollars, int(struct.unpack_from("<i", data, CASH)[0] / 100))
            self.assertEqual(entry.version, 94)
        source = parse_profile((src / "sr3DEF_PROFILE").read_bytes(), "srttr")
        profile = parse_profile((out / "sr3def_profile").read_bytes(), "srtt")
        self.assertEqual(profile.fields["tracked_stats"], source.fields["tracked_stats"])

    def test_holding_set_blocks_without_allow_partial(self):
        tmp, src = holding_copy(self)
        out = tmp / "out"
        diagnostics = convert_set(src, out)
        self.assertTrue(diagnostics)
        self.assertEqual(list(out.iterdir()) if out.exists() else [], [])

    def test_slot_selection_and_cli_exit_codes(self):
        tmp, src = holding_copy(self)
        result = cli("convert", src, tmp / "a")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        result = cli("convert", src, tmp / "b", "--slot", "1", "--allow-partial")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(sorted(p.name for p in (tmp / "b").iterdir()),
                         ["savedir.sr3d_pc", "sr3def_profile", "sr3save_01.sr3s_pc"])
        result = cli("inspect", tmp / "b")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("srtt", result.stdout)

    def test_refuses_nonempty_output(self):
        tmp, src = holding_copy(self)
        out = tmp / "out"
        out.mkdir()
        (out / "keep.txt").write_bytes(b"mine")
        before = snapshot(out)
        result = cli("convert", src, out, "--allow-partial")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(snapshot(out), before)
        for edition, folder in SOURCES.items():
            with self.subTest(edition=edition):
                with self.assertRaises(convert.Refused):
                    convert_set(src, folder, allow_partial=True)
                with self.assertRaises(convert.Refused):
                    convert_set(src, folder / "sub", allow_partial=True)

    def test_loose_slot_and_dangling_entry(self):
        tmp, src = holding_copy(self)
        loose = tmp / "loose"
        loose.mkdir()
        shutil.copy(src / "sr3save_02.sr3s_pc", loose / "SR3SAVE_02.SR3S_PC")
        diagnostics = convert_set(loose, tmp / "out1", allow_partial=True)
        missing = {d.file for d in diagnostics if d.kind == "missing_companion"}
        self.assertEqual(missing, {"savedir.sr3d_pc", "sr3def_profile"})
        self.assertEqual(sorted(p.name for p in (tmp / "out1").iterdir()),
                         ["savedir.sr3d_pc", "sr3save_02.sr3s_pc"])

        (src / "sr3save_02.sr3s_pc").unlink()
        diagnostics = convert_set(src, tmp / "out2", allow_partial=True)
        dangling = [d for d in diagnostics if d.kind == "dangling_entry"]
        self.assertEqual(len(dangling), 1)
        self.assertIn("sr3save_02", dangling[0].message)
        directory = parse_directory((tmp / "out2" / "savedir.sr3d_pc").read_bytes(), "srtt")
        self.assertEqual([e.slot for e in directory.entries if e.used], [0, 1, 3])

    def test_slot_numbers_above_srtt_directory(self):
        tmp, src = holding_copy(self)
        shutil.move(src / "sr3save_02.sr3s_pc", src / "sr3save_30.sr3s_pc")
        directory = parse_directory((src / "savedir.sr3d_pc").read_bytes(), "srttr")
        entries = list(directory.entries)
        entries[30] = type(entries[2])(**{**entries[2].__dict__, "slot": 30})
        entries[2] = type(entries[2]).empty(2)
        directory.entries = entries
        (src / "savedir.sr3d_pc").write_bytes(serialize_directory(directory))
        diagnostics = convert_set(src, tmp / "out", allow_partial=True)
        self.assertTrue(any(d.kind == "capacity" and d.file == "sr3save_30.sr3s_pc" for d in diagnostics))
        self.assertFalse((tmp / "out" / "sr3save_30.sr3s_pc").exists())

    def test_interrupted_leaves_no_partial(self):
        tmp, src = holding_copy(self)
        out = tmp / "out"
        real, calls = convert.serialize_slot, []

        def flaky(slot):
            calls.append(slot)
            if len(calls) == 2:
                raise RuntimeError("disk full")
            return real(slot)

        with mock.patch.object(convert, "serialize_slot", flaky):
            with self.assertRaises(RuntimeError):
                convert_set(src, out, allow_partial=True)
        self.assertEqual(snapshot(out) if out.exists() else {}, {})


if __name__ == "__main__":
    unittest.main()
