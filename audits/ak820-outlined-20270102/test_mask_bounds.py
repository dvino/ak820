"""Guard, pointer and frozen evidence rejection checks on real control rows."""
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import unittest

import run_layout
import mask_bounds as b
import mask_data as m
import preserved
import run_helpers
from link import short


class BoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ['AK820_OUTLINE_CONTROL'])
        cls.code, cls.original, cls.syms = run_layout.raw(root)
        cls.targets = preserved._entries(cls.original, cls.syms, cls.code)

    def setUp(self):
        self.modules = deepcopy(self.original)
        self.data = self.code.copy()
        self.symbols = self.syms.copy()
        self.entries = self.targets.copy()

    def check(self, cached=False):
        return b.check(self.modules, self.symbols, self.data, self.entries, cached=cached)

    def change(self, name, line, new):
        mod = self.modules[name]
        old = mod.instructions[line-1]
        mod.instructions[line-1] = replace(old, data=new)
        self.data.update((old.address+i, v) for i, v in enumerate(new))

    def test_control_and_checked_register(self):
        self.assertEqual(len(self.check()), 81)
        self.change(b.LEADER, 774, b'\xe9')
        self.assertEqual(len(self.check(True)), 81)
        with self.assertRaises(ValueError):
            self.check(False)

    def test_index_guards(self):
        for name, line, bad in [(b.LEADER, 756, b'\xb9\x09\x00'),
                                (b.MOUSE, 831, b'\x94\x14'),
                                (b.DM, 673, b'\x54\x0f'), (b.DM, 1445, b'\x74\x08')]:
            with self.subTest(line=line):
                old = self.modules[name].instructions[line-1].data
                self.change(name, line, bad)
                with self.assertRaises(ValueError):
                    self.check()
                self.change(name, line, old)

    def test_register_clobber(self):
        name, i, row = preserved._index(self.modules)[self.symbols['_ak820_outline_0144']]
        self.change(name, i+1, b'\x8c\x01')
        with self.assertRaises(ValueError):
            self.check()

    def test_new_entry_into_existing_label(self):
        row = self.modules[b.LEADER].instructions[768]
        self.symbols['_other'] = row.address
        with self.assertRaises(ValueError):
            self.check()

    def test_encoded_external_branch_into_guard(self):
        pc = self.modules[b.LEADER].instructions[768].address
        self.change(b.MOUSE, 833, b'\x02' + pc.to_bytes(2, 'big'))
        with self.assertRaises(ValueError):
            self.check()

    def test_literal_address_of_exported_table(self):
        self.modules[b.DM].source[0] = '\t.dw 0x%04x\n' % self.symbols['_pin_to_pinmask']
        with self.assertRaises(ValueError):
            m.apply(self.modules, self.symbols, self.data)

    def test_frozen_inputs(self):
        ref = run_helpers.load_json(run_helpers.PARENT / 'results.json')
        self.assertEqual(run_helpers.frozen_control(ref, deepcopy(ref)), ref['variants']['combined'])
        for key in ('code', 'runtime_files', 'witnesses', 'regression_sha256'):
            candidate = deepcopy(ref)
            record = candidate if key == 'regression_sha256' else candidate['variants']['combined']
            record[key] = None
            with self.subTest(key=key), self.assertRaises(ValueError):
                run_helpers.frozen_control(candidate, ref)


if __name__ == '__main__':
    unittest.main()
