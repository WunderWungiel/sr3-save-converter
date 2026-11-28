import unittest
from pathlib import Path

from sr3save import vpp

HOME = Path.home()
PACKFILES = {
    "srtt": HOME / "Downloads/Saints Row 3/packfiles/pc/cache",
    "srttr": HOME / ".local/share/Steam/steamapps/common/Saints Row The Third Remastered/cache",
}


def packfile(edition, name):
    path = PACKFILES[edition] / name
    if not path.is_file():
        raise unittest.SkipTest(f"{edition} install not present ({path})")
    return path


class LZ4Test(unittest.TestCase):
    def test_literals_and_overlapping_match(self):
        # 4 literals "abcd", then a match of offset 4 and length 4 + 8 = 12, then 5 final literals.
        block = bytes([0x48]) + b"abcd" + (4).to_bytes(2, "little") + bytes([0x50]) + b"wxyz!"
        self.assertEqual(vpp.lz4_block(block, 21), b"abcd" * 4 + b"wxyz!")

    def test_wrong_size_rejected(self):
        with self.assertRaises(ValueError):
            vpp.lz4_block(bytes([0x40]) + b"abcd", 5)


class MiscTablesTest(unittest.TestCase):
    def test_vpp_lists_misc_tables(self):
        for edition in PACKFILES:
            with self.subTest(edition=edition):
                path = packfile(edition, "misc_tables.vpp_pc")
                entries = vpp.entries(path)
                self.assertGreater(len(entries), 10)
                names = {e.name for e in entries}
                self.assertIn("customization_items.xtbl", names)
                for entry in entries:
                    self.assertEqual(len(vpp.read(path, entry)), entry.size, entry.name)

    def test_bad_magic_rejected(self):
        with self.assertRaises(ValueError):
            vpp.parse_header(bytes(0x200))


if __name__ == "__main__":
    unittest.main()
