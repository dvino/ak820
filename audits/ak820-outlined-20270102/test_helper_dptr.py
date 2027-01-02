"""Offline in-memory tests using an authenticated existing build."""
import copy
from dataclasses import replace
import os
from pathlib import Path
import unittest

import preserved
from link import short, xdata
import helper_dptr as h


class PointerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ['AK820_OUTLINE_CONTROL'])
        image = root / 'shortcalls/baseline.ihx'
        cls.original = short.modules(root / 'shortcalls-input', short.ihx_bytes(image))
        symbols = short.code_symbols(image.with_suffix('.map'))
        cls.targets = preserved._entries(cls.original, symbols, short.ihx_bytes(image))
        cls.labels = xdata(root / 'shortcalls-input')

    def setUp(self):
        self.modules = copy.deepcopy(self.original)
        self.entries = self.targets.copy()

    def apply(self):
        return h.apply(self.modules, self.entries, self.labels)

    def relocated(self):
        # Reconstruct actual rows at arbitrary new addresses, including shorter INCs.
        for name, _, first, spec in h.WINDOWS:
            mod = self.modules[name]
            address = mod.instructions[first-1].address + 0x10000
            for i in range(len(spec)):
                line = first - 1 + i
                row = mod.instructions[line]
                mod.instructions[line] = replace(row, address=address)
                address += len(row.data)

    def test_six_edits_and_relocated_verification(self):
        edits = self.apply()
        self.assertEqual([(e['module'], e['line']) for e in edits], [
            ('quantum/vial.asm', 668), ('quantum/vialrgb.asm', 699),
            ('quantum/via.asm', 636), ('quantum/via.asm', 639),
            ('quantum/keymap_common.asm', 576), ('quantum/bitwise.asm', 570)])
        self.relocated()
        pcs = h.verify(self.modules, set(), self.labels, edits)
        self.assertEqual(len(pcs), sum(len(w[3]) for w in h.WINDOWS))

    def test_reject_all_interior_entry_bytes_before_and_after(self):
        for name, _, first, spec in h.WINDOWS:
            rows = [self.original[name].instructions[first-1+i] for i in range(len(spec))]
            for pc in range(rows[0].address+1, rows[-1].address+len(rows[-1].data)):
                with self.subTest(name=name, pc=pc), self.assertRaises(ValueError):
                    h.apply(self.original, {pc}, self.labels)
        edits = self.apply()
        self.relocated()
        for name, _, first, spec in h.WINDOWS:
            rows = [self.modules[name].instructions[first-1+i] for i in range(len(spec))]
            for pc in range(rows[0].address+1, rows[-1].address+len(rows[-1].data)):
                with self.subTest(name=name, pc=pc), self.assertRaises(ValueError):
                    h.verify(self.modules, {pc}, self.labels, edits)

    def test_reject_mutations_and_do_not_partially_rewrite(self):
        name = 'quantum/via.asm'
        for line, changes in [(633, {'data': b'\x90\x00\x00'}),
                              (634, {'data': b'\x00'}), (635, {'operand': 'r4,a'}),
                              (636, {'function': 'other'}), (638, {'address': 1}),
                              (639, {'data': b'\x90\x00\x00'})]:
            mods = copy.deepcopy(self.original)
            row = mods[name].instructions[line-1]
            mods[name].instructions[line-1] = replace(row, **changes)
            with self.subTest(line=line), self.assertRaises(ValueError):
                h.apply(mods, set(), self.labels)
            self.assertEqual(mods['quantum/vial.asm'].instructions[667].opcode, 'mov')

    def test_reject_source_symbol_and_final_mutations(self):
        self.modules['quantum/via.asm'].source[634] = '\tmov\tr4,a\n'
        with self.assertRaises(ValueError): self.apply()
        self.modules = copy.deepcopy(self.original)
        labels = dict(self.labels)
        key = next(k for k in labels if k[1] == '_raw_buffer')
        labels[key] = 0xfff
        with self.assertRaises(ValueError): h.apply(self.modules, set(), labels)
        edits = self.apply()
        self.relocated()
        row = self.modules['quantum/via.asm'].instructions[635]
        self.modules['quantum/via.asm'].instructions[635] = replace(row, data=b'\x00')
        with self.assertRaises(ValueError): h.verify(self.modules, set(), self.labels, edits)

    def test_reject_manifest_mutation(self):
        edits = self.apply()
        self.relocated()
        edits[0]['old'] = '900000'
        with self.assertRaises(ValueError): h.verify(self.modules, set(), self.labels, edits)


if __name__ == '__main__':
    unittest.main()
