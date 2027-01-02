import os
import copy
from dataclasses import replace
from pathlib import Path
import unittest
from linked import load
from zero_bounds import check, CALLS


class ZeroBounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.rows, cls.tables, cls.roots, cls.code = load(Path(os.environ["AK820_BUILD"]))

    def run_check(self, rows=None, tables=None, code=None, roots=None):
        return check(
            self.rows if rows is None else rows,
            self.tables if tables is None else tables,
            self.code if code is None else code,
            self.roots if roots is None else roots,
        )

    def test_exact_union(self):
        expected = set().union(*(set(range(a, a + n)) for a, n in CALLS.values()))
        self.assertEqual(self.run_check(), {0x3722: expected})
        self.assertEqual(len(expected), 170)

    def test_code_mutations_fail(self):
        # Length, destination, loop, report arithmetic, caller pointer, helper,
        # and a byte outside the selected windows (row/image agreement).
        for pc in (0x768B, 0x769E, 0x3724, 0x9648, 0x9DE7, 0xC71E, 0xCB4A, 0x97BA):
            with self.subTest(pc=hex(pc)):
                code = self.code.copy()
                code[pc] ^= 1
                with self.assertRaises((ValueError, KeyError)):
                    self.run_check(code=code)

    def test_bypass_dispatch_fails(self):
        tables = copy.deepcopy(self.tables)
        tables[0]["targets"].append([0x768A, "injected"])
        with self.assertRaises(ValueError):
            self.run_check(tables=tables)

    def test_extra_caller_fails(self):
        rows = self.rows.copy()
        original = rows[0x9DE8]
        # A second instruction decodes as a call to the primitive.
        rows[0x9DE8] = replace(original, data=bytes.fromhex("123712"))
        code = self.code.copy()
        for i, b in enumerate(rows[0x9DE8].data):
            code[0x9DE8 + i] = b
        with self.assertRaises(ValueError):
            self.run_check(rows=rows, code=code)

    def test_irq_entry_and_missing_root_fail(self):
        roots = copy.deepcopy(self.roots)
        roots["_ak820_timer_irq"]["reachable"].append(0x3712)
        with self.assertRaises(ValueError):
            self.run_check(roots=roots)
        roots = copy.deepcopy(self.roots)
        del roots["_ak820_led_irq"]
        with self.assertRaises(ValueError):
            self.run_check(roots=roots)


if __name__ == "__main__":
    unittest.main()
