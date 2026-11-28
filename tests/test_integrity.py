import struct
import unittest

from sr3save import integrity
from tests.fixtures import native_files

CASH = 0x4a70


def flip(data, offset, bit=0):
    out = bytearray(data)
    out[offset] ^= 1 << bit
    return bytes(out)


class IntegrityTest(unittest.TestCase):
    def test_all_native_files_verify(self):
        for role in ("slot", "directory"):
            for edition in ("srtt", "srttr"):
                files = native_files(role, edition)
                self.assertTrue(files)
                for label, data in files:
                    with self.subTest(label=label):
                        self.assertTrue(integrity.verify(data, role, edition))

    def test_single_bit_flip_fails(self):
        for edition in ("srtt", "srttr"):
            label, data = native_files("slot", edition)[0]
            self.assertFalse(integrity.verify(flip(data, CASH), "slot", edition), label)
            label, data = native_files("directory", edition)[0]
            self.assertFalse(integrity.verify(flip(data, 0x17), "directory", edition), label)

    def test_apply_restores(self):
        for edition in ("srtt", "srttr"):
            label, data = native_files("slot", edition)[0]
            fixed = integrity.apply(flip(data, CASH), "slot", edition)
            self.assertTrue(integrity.verify(fixed, "slot", edition), label)
            changed = [i for i in range(len(data)) if data[i] != fixed[i]]
            self.assertIn(CASH, changed)
            self.assertTrue(set(changed) <= {0, 1, 2, 3, CASH}, changed)

    def test_known_value(self):
        # A zero-filled slot: CRC-32 (reflected, seed 0, no final xor) over 109,052 zero bytes is 0.
        self.assertEqual(integrity.compute(bytes(108776), "slot", "srtt"), 0)
        sample = b"\x00" * 8 + b"123456789"
        self.assertEqual(integrity.compute(sample, "directory", "srtt"), 0x2DFD2D88)

    def test_profile_has_no_integrity_word(self):
        with self.assertRaises(ValueError):
            integrity.compute(bytes(16968), "profile", "srtt")

    def test_unknown_role_or_edition(self):
        with self.assertRaises(ValueError):
            integrity.compute(bytes(608), "savedir", "srtt")
        with self.assertRaises(ValueError):
            integrity.compute(bytes(608), "directory", "sr2")


if __name__ == "__main__":
    unittest.main()
