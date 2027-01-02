import copy
from dataclasses import replace
from pathlib import Path
import unittest
import linked
import usb_bounds


class Bounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os

        _, cls.rows, cls.tables, _, cls.code = linked.load(Path(os.environ["AK820_BUILD"]))

    def test_exact_image(self):
        self.assertEqual(
            usb_bounds.check(self.rows, self.tables, self.code),
            {0x85F3: (0x9C7, 0x9FA), 0x8E32: (0x9A7, 0x9C6), 0x8D3F: (0x9C7, 0x9FA)},
        )

    def test_changed_instructions_fail_even_if_code_agrees(self):
        # Counter initialization, loop limit, carry, host clamp, index check.
        for pc in (0x85E7, 0x85F5, 0x8E22, 0x8E34, 0x8BCE, 0x8D1B, 0x8D28):
            with self.subTest(pc=hex(pc)):
                rows, code = self.rows.copy(), self.code.copy()
                row = rows[pc]
                data = bytes([row.data[0] ^ 1]) + row.data[1:]
                rows[pc] = replace(row, data=data)
                code[pc] = data[0]
                with self.assertRaises(ValueError):
                    usb_bounds.check(rows, self.tables, code)

    def test_missing_row_and_code_mismatch_fail(self):
        rows = self.rows.copy()
        del rows[0x85F3]
        with self.assertRaises(ValueError):
            usb_bounds.check(rows, self.tables, self.code)
        code = self.code.copy()
        code[0x8E32] ^= 1
        with self.assertRaises(ValueError):
            usb_bounds.check(self.rows, self.tables, code)

    def test_changed_tables_fail(self):
        for pc in (0xD5A4, 0xD5AB):
            code = self.code.copy()
            code[pc] ^= 1
            with self.assertRaises(ValueError):
                usb_bounds.check(self.rows, self.tables, code)
        tables = copy.deepcopy(self.tables)
        next(t for t in tables if t["pc"] == 0x8889)["targets"][0][0] = 0x8D21
        with self.assertRaises(ValueError):
            usb_bounds.check(self.rows, tables, self.code)


if __name__ == "__main__":
    unittest.main()
