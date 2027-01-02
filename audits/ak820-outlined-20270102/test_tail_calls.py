"""Offline fixed-image controls and rejection tests; no assembler or device."""
import copy
from dataclasses import replace
import os
from pathlib import Path
import unittest
import preserved
import tail_calls as t


class FixedControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build = Path(os.environ['AK820_OUTLINE_CONTROL'])
        image = build / 'shortcalls/baseline.ihx'
        code = t.short.ihx_bytes(image)
        cls.modules = t.short.modules(build / 'shortcalls-input', code)
        cls.symbols = t.short.code_symbols(image.with_suffix('.map'))
        cls.entries = preserved._entries(cls.modules, cls.symbols, code)

    def setUp(self):
        self.m = copy.deepcopy(self.modules)
        self.s = dict(self.symbols)
        self.e = set(self.entries)
        self.site = t.SITES[0]

    def test_control_and_recheck(self):
        edits = t.apply(self.m, self.s, self.e)
        self.assertEqual(len(edits), 22)
        self.assertEqual(len(t.verify(self.m, self.s, self.e, edits)), 66)
        self.assertEqual(self.modules[self.site[0]].instructions[self.site[3]-1].opcode, 'lcall')

    def test_call_and_return_drift_rejected_atomically(self):
        name, _, _, line, ret = self.site
        for number, data in ((line, b'\x00\x00\x00'), (ret, b'\x32')):
            with self.subTest(line=number):
                m = copy.deepcopy(self.m)
                r = m[name].instructions[number-1]
                m[name].instructions[number-1] = replace(r, data=data)
                with self.assertRaises(ValueError):
                    t.apply(m, self.s, self.e)
                self.assertEqual(m[name].instructions[line-1].opcode, 'lcall')

    def test_reject_entry_and_helper_mutation(self):
        name, _, helper, line, ret = self.site
        for address in (self.m[name].instructions[line-1].address+1,
                        self.m[name].instructions[ret-1].address):
            with self.subTest(address=address), self.assertRaises(ValueError):
                t.apply(copy.deepcopy(self.m), self.s, self.e | {address})
        pc = self.s[helper]
        module, number, row = preserved._index(self.m)[pc]
        self.m[module].instructions[number] = replace(row, data=b'\x00')
        with self.assertRaises(ValueError):
            t.apply(self.m, self.s, self.e)

    def test_recheck_rejects_reappearing_return_and_manifest(self):
        edits = t.apply(self.m, self.s, self.e)
        with self.assertRaises(ValueError):
            t.verify(self.m, self.s, self.e, edits[:-1])
        name, _, _, _, ret = self.site
        self.m[name].source[ret-1] = '\tret\n'
        with self.assertRaises(ValueError):
            t.verify(self.m, self.s, self.e, edits)

    def test_reject_changed_source(self):
        name, _, _, line, _ = self.site
        self.m[name].source[line-1] = '\tlcall\t_wrong\n'
        with self.assertRaises(ValueError):
            t.apply(self.m, self.s, self.e)


if __name__ == '__main__':
    unittest.main()
