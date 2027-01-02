"""Negative controls for calls to the delay routine."""

import os
from copy import deepcopy
from pathlib import Path
import unittest
from dataclasses import replace

import linked
import delay_proof


class DelayProofTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.rows, cls.tables, cls.roots, cls.code = linked.load(Path(os.environ["AK820_BUILD"]))

    def test_qualified_program(self):
        result = delay_proof.check(self.rows, self.tables, self.roots, self.code)
        self.assertTrue(result["complete_foreground"])
        self.assertEqual(result["xdata_writes"], ["0x0d03-0x0d04"])

    def test_every_certified_byte_is_guarded(self):
        for start, expected in delay_proof.RANGES.items():
            for offset in range(len(bytes.fromhex(expected))):
                pc = start + offset
                code = self.code.copy()
                code[pc] ^= 1
                with self.subTest(pc=hex(pc)), self.assertRaises(ValueError):
                    delay_proof.check(self.rows, self.tables, self.roots, code)

    def test_missing_and_changed_instruction(self):
        for pc in (0xCCD3, 0xCCD9, 0x83D1, 0x8418, 0xCCF3):
            rows = self.rows.copy()
            del rows[pc]
            with self.subTest(pc=hex(pc)), self.assertRaises(ValueError):
                delay_proof.check(rows, self.tables, self.roots, self.code)
        rows = self.rows.copy()
        rows[0x8418] = replace(rows[0x8418], operand="_other")
        with self.assertRaises(ValueError):
            delay_proof.check(rows, self.tables, self.roots, self.code)

    def test_changed_roots_and_dispatch(self):
        roots = deepcopy(self.roots)
        roots["_USB_DeviceInterrupt"]["reachable"].append(0x83B6)
        with self.assertRaises(ValueError):
            delay_proof.check(self.rows, self.tables, roots, self.code)
        tables = deepcopy(self.tables)
        tables[0]["targets"][0][0] = 0xCCD5
        with self.assertRaises(ValueError):
            delay_proof.check(self.rows, tables, self.roots, self.code)


if __name__ == "__main__":
    unittest.main()
