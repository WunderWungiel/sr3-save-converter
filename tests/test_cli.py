import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sr3save import convert, integrity, parse_slot
from sr3save.compare import compare
from sr3save.convert import Refused, convert_set, convert_slot, import_slot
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


class InputValidationTest(unittest.TestCase):
    def test_refuses_unreadable_slots(self):
        """A truncated slot, an unknown version and an SRTT slot as source are refused by name,
        before anything is written."""
        cases = {"truncated": lambda d: d[:-1], "unknown version": lambda d: d[:8] + struct.pack("<I", 77) + d[12:],
                 "srtt slot": None}
        for label, damage in cases.items():
            with self.subTest(case=label):
                tmp, src = holding_copy(self)
                path = src / "sr3save_01.sr3s_pc"
                if damage is None:
                    convert_set(src, tmp / "srtt", slots=[1], allow_partial=True)
                    shutil.copy(tmp / "srtt" / "sr3save_01.sr3s_pc", path)
                else:
                    path.write_bytes(damage(path.read_bytes()))
                with self.assertRaisesRegex(Refused, "sr3save_01"):
                    convert_set(src, tmp / "out", allow_partial=True)
                self.assertFalse((tmp / "out").exists())
                result = cli("convert", src, tmp / "out2", "--allow-partial")
                self.assertEqual(result.returncode, 1)
                self.assertIn("refused: sr3save_01", result.stderr)

    def test_refuses_truncated_directory(self):
        tmp, src = holding_copy(self)
        path = src / "savedir.sr3d_pc"
        path.write_bytes(path.read_bytes()[:100])
        with self.assertRaisesRegex(Refused, "savedir"):
            convert_set(src, tmp / "out", allow_partial=True)

    def test_interrupted_publish_then_retry(self):
        """A failure while finished files are moved into place leaves nothing behind, and a
        retry with the same inputs writes the same bytes as an uninterrupted run."""
        tmp, src = holding_copy(self)
        convert_set(src, tmp / "clean", allow_partial=True)
        out = tmp / "out"
        real, calls = Path.replace, []

        def flaky(self_, target):
            calls.append(target)
            if len(calls) == 3:
                raise OSError("disk full")
            return real(self_, target)

        with mock.patch.object(Path, "replace", flaky):
            with self.assertRaises(OSError):
                convert_set(src, out, allow_partial=True)
        self.assertFalse(out.exists())
        convert_set(src, out, allow_partial=True)
        self.assertEqual(snapshot(out), snapshot(tmp / "clean"))


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp, self.src = holding_copy(self)
        self.dest = self.tmp / "dest"
        convert_set(self.src, self.dest, slots=[0, 1], allow_partial=True)
        self.before = snapshot(self.dest)

    def test_import_keeps_the_rest_of_the_set(self):
        out = self.tmp / "out"
        diagnostics = import_slot(self.src, self.dest, out, slot=2, as_slot=7, allow_partial=True)
        self.assertEqual(snapshot(self.dest), self.before)
        result = snapshot(out)
        self.assertEqual(sorted(p.name for p in result),
                         ["savedir.sr3d_pc", "sr3def_profile", "sr3save_00.sr3s_pc", "sr3save_01.sr3s_pc",
                          "sr3save_07.sr3s_pc"])
        for name in ("sr3save_00.sr3s_pc", "sr3save_01.sr3s_pc", "sr3def_profile"):
            self.assertEqual(result[Path(name)], self.before[Path(name)], name)
        expected = convert_slot((self.src / "sr3save_02.sr3s_pc").read_bytes(), allow_partial=True).data
        self.assertEqual(result[Path("sr3save_07.sr3s_pc")], expected)
        old = parse_directory(self.before[Path("savedir.sr3d_pc")], "srtt")
        new = parse_directory(result[Path("savedir.sr3d_pc")], "srtt")
        self.assertTrue(new.crc_ok)
        self.assertEqual([e for e in new.entries if e.slot != 7], [e for e in old.entries if e.slot != 7])
        source = parse_directory((self.src / "savedir.sr3d_pc").read_bytes(), "srttr").entries[2]
        self.assertTrue(new.entries[7].used)
        self.assertEqual((new.entries[7].missions_completed, new.entries[7].cash_dollars),
                         (source.missions_completed, source.cash_dollars))
        # The holding set's profile differs from the destination's, which came from the same
        # profile through convert_profile: tracked stats match, so no shared-profile report.
        self.assertEqual(sorted({d.kind for d in diagnostics}), ["srttr_only", "unmapped_id"])

    def test_target_taken(self):
        with self.assertRaisesRegex(Refused, "already has slot 01"):
            import_slot(self.src, self.dest, self.tmp / "out", slot=2, as_slot=1, allow_partial=True)
        import_slot(self.src, self.dest, self.tmp / "out", slot=2, as_slot=1, replace=True, allow_partial=True)
        self.assertEqual(snapshot(self.dest), self.before)
        self.assertNotEqual(snapshot(self.tmp / "out")[Path("sr3save_01.sr3s_pc")],
                            self.before[Path("sr3save_01.sr3s_pc")])

    def test_refusals(self):
        with self.assertRaisesRegex(Refused, "inside"):
            import_slot(self.src, self.dest, self.dest / "sub", slot=2, allow_partial=True)
        with self.assertRaisesRegex(Refused, "name the slot"):
            import_slot(self.src, self.dest, self.tmp / "out", allow_partial=True)
        with self.assertRaisesRegex(Refused, "slots 0-23"):
            import_slot(self.src, self.dest, self.tmp / "out", slot=2, as_slot=24, allow_partial=True)
        with self.assertRaisesRegex(Refused, "not a readable srtt file"):
            import_slot(self.src, self.src, self.tmp / "out", slot=2, as_slot=9, allow_partial=True)
        srttr_slot = self.tmp / "dest2"
        shutil.copytree(self.dest, srttr_slot)
        shutil.copy(self.src / "sr3save_03.sr3s_pc", srttr_slot)
        with self.assertRaisesRegex(Refused, "expected srtt"):
            import_slot(self.src, srttr_slot, self.tmp / "out", slot=2, as_slot=9, allow_partial=True)
        self.assertEqual(snapshot(self.dest), self.before)

    def test_loose_slot_and_shared_profile(self):
        loose = self.tmp / "loose"
        loose.mkdir()
        shutil.copy(self.src / "sr3save_03.sr3s_pc", loose)
        diagnostics = import_slot(loose / "sr3save_03.sr3s_pc", self.dest, self.tmp / "out", allow_partial=True)
        self.assertIn(("savedir.sr3d_pc", "missing_companion"), {(d.file, d.kind) for d in diagnostics})
        self.assertTrue((self.tmp / "out" / "sr3save_03.sr3s_pc").exists())
        # Without a destination profile the source's tracked stats have nowhere to go.
        (self.dest / "sr3def_profile").unlink()
        diagnostics = import_slot(self.src, self.dest, self.tmp / "out2", slot=2, allow_partial=True)
        self.assertIn("shared_profile", {d.kind for d in diagnostics})
        self.assertFalse((self.tmp / "out2" / "sr3def_profile").exists())

    def test_cli(self):
        result = cli("import", self.src, self.dest, self.tmp / "out", "--slot", "2", "--as", "4", "--allow-partial")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertTrue((self.tmp / "out" / "sr3save_04.sr3s_pc").exists())


class CompareTest(unittest.TestCase):
    def test_converted_holding_slot(self):
        """Against its own conversion, the owner's slot differs only by what the converter
        reports: the Remastered-only hat and the SOLAR's exhaust."""
        if not HOLDING.is_dir():
            raise unittest.SkipTest("the owner's holding set is not present")
        source = (HOLDING / "sr3save_00.sr3s_pc").read_bytes()
        _, diffs = compare(source, source)
        self.assertEqual(diffs, [])
        converted = convert_slot(source, allow_partial=True).data
        sizes, diffs = compare(source, converted)
        self.assertEqual([(d.domain, d.key[0]) for d in diffs], [("owned_items", 0xC1DEC751), ("garage", 106)])
        self.assertEqual(sizes["activities_discovered"], (60, 60))

    def test_cli_exit_codes(self):
        if not HOLDING.is_dir():
            raise unittest.SkipTest("the owner's holding set is not present")
        a, b = HOLDING / "sr3save_00.sr3s_pc", HOLDING / "sr3save_01.sr3s_pc"
        self.assertEqual(cli("compare", a, a).returncode, 0)
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        bad = tmp / "bad.sr3s_pc"
        bad.write_bytes(a.read_bytes()[:10])
        self.assertEqual(cli("compare", a, bad).returncode, 2)
        result = cli("compare", a, b)
        self.assertIn(result.returncode, (0, 1))


if __name__ == "__main__":
    unittest.main()
