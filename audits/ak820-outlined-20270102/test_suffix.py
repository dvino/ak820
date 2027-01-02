"""Static mutation tests for the pre-shortcall helper transformations."""
from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import unittest

import run_layout
import preimages
import preserved
import suffix
import tail_calls
from link import load_json


class TestFolding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = Path(os.environ['AK820_OUTLINE_CONTROL'])
        data, cls.modules, cls.symbols = run_layout.raw(p)
        cls.entries = preserved._entries(cls.modules, cls.symbols, data)
        cls.outline = load_json(p / 'shortcalls-input/outlining.json')

    def test_inventory(self):
        modules = deepcopy(self.modules)
        edits = suffix.apply(modules, self.symbols, self.entries)
        self.assertEqual(len(edits), 8)
        self.assertEqual(sum(r['bytes'] for r in edits), 45)
        for name, old in self.modules.items():
            current = modules[name]
            for i, row in old.instructions.items():
                if i not in current.instructions:
                    self.assertIn('_'+row.function, {r['helper'] for r in edits})
                    self.assertEqual(current.source[i], suffix.REMOVED)
                else:
                    self.assertEqual(current.source[i], old.source[i])

    def test_entry_to_second_instruction_rejected(self):
        symbol = suffix.helper(167)
        with self.assertRaises(ValueError):
            suffix.apply(deepcopy(self.modules), self.symbols, self.entries | {self.symbols[symbol]+2})

    def test_changed_donor_rejected(self):
        modules = deepcopy(self.modules)
        pc = self.symbols[suffix.helper(137)]+1
        name, line, row = preserved._index(modules)[pc]
        modules[name].instructions[line] = replace(row, data=b'\x8f\x82')
        with self.assertRaises(ValueError):
            suffix.apply(modules, self.symbols, self.entries)

    def test_symbol_as_data_rejected(self):
        modules = deepcopy(self.modules)
        modules['ak820_autoshift.asm'].source.append('\t.dw _ak820_outline_0144\n')
        with self.assertRaises(ValueError):
            suffix.apply(modules, self.symbols, self.entries)

    def test_altered_call_manifest_rejected(self):
        old = deepcopy(self.outline)
        old['selected_exact'][10]['locations'].pop()
        with self.assertRaises(ValueError):
            preimages.identify(old['selected_exact'], self.modules)

    def test_statement_projection(self):
        changes = tail_calls.apply(deepcopy(self.modules), self.symbols, self.entries)
        result = preimages.project(self.outline, self.modules, changes, None)
        self.assertEqual(len(result['tail_jumps']), 22)
        self.assertEqual(sum(g['occurrences'] for g in result['selected_exact']), 1462)
        changes[0]['function'] = 'another'
        with self.assertRaises(ValueError):
            preimages.project(self.outline, self.modules, changes, None)


if __name__ == '__main__':
    unittest.main()
