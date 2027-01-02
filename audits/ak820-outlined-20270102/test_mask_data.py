"""In-memory mutation tests; no assembler or device access."""
import copy
from dataclasses import replace
import os
from pathlib import Path
import unittest
import mask_data as m


class Masks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ['AK820_OUTLINE_CONTROL'])
        image = root / 'shortcalls/baseline.ihx'
        cls.code = m.short.ihx_bytes(image)
        cls.original = m.short.modules(root / 'shortcalls-input', cls.code)
        cls.symbols = m.short.code_symbols(image.with_suffix('.map'))

    def setUp(self):
        self.mods = copy.deepcopy(self.original)
        self.sy = self.symbols.copy()
        self.code = self.code.copy()

    def apply(self):
        return m.apply(self.mods, self.sy, self.code)

    def simulate(self, manifest):
        # Model only alias relocation. This is not an assembler or linker test.
        address = manifest['original_addresses']['_mouse_masks'] + 4
        mouse = self.mods[m.MOUSE]
        owner = next(owner for (owner, name) in mouse.labels if name == '_mouse_masks')
        for symbol, (name, lines) in m.TABLES.items():
            mod = self.mods[name]
            mod.labels = {k: v for k, v in mod.labels.items() if k[1] != symbol}
            mouse.labels[(owner, symbol)] = address
            self.sy[symbol] = address
            for line in lines:
                row = mod.instructions[line-1]
                mod.instructions[line-1] = replace(row, data=bytes((0x90, address >> 8, address & 255)))

    def test_apply_and_simulated_verify(self):
        manifest = self.apply()
        self.assertEqual(manifest['saved_bytes'], 24)
        self.simulate(manifest)
        self.assertEqual(len(m.verify(self.mods, self.sy, self.code, manifest)), 4)

    def test_changed_data_rejected(self):
        addr = self.sy['_pin_to_pinmask']
        self.code[addr] ^= 1
        with self.assertRaises(ValueError): self.apply()

    def test_unknown_reference_rejected(self):
        self.mods['ak820_dynamic_macro.asm'].source[0] = '\t.dw _dm_masks\n'
        with self.assertRaises(ValueError): self.apply()

    def test_changed_table_directive_rejected(self):
        mod = self.mods['ak820_leader.asm']
        i = mod.source.index('_ak820_leader_process_masks_10001_660:\n')
        mod.source[i+1] = '\t.db #0x01,#0x02\n'
        with self.assertRaises(ValueError): self.apply()

    def test_changed_alias_and_operand_rejected(self):
        manifest = self.apply()
        self.simulate(manifest)
        self.sy['_dm_masks'] += 1
        with self.assertRaises(ValueError): m.verify(self.mods, self.sy, self.code, manifest)
        self.sy['_dm_masks'] -= 1
        mod = self.mods['ak820_dynamic_macro.asm']
        row = mod.instructions[673]
        mod.instructions[673] = replace(row, data=b'\x90\x00\x00')
        with self.assertRaises(ValueError): m.verify(self.mods, self.sy, self.code, manifest)

    def test_unexpected_numeric_pointer_rejected(self):
        mod = self.mods['ak820_dynamic_macro.asm']
        line, row = next((i, r) for i, r in mod.instructions.items() if r.opcode == 'mov' and r.operand.startswith('dptr,#'))
        addr = self.sy['_pin_to_pinmask'] + 1
        mod.instructions[line] = replace(row, data=bytes((0x90, addr >> 8, addr & 255)))
        with self.assertRaises(ValueError): self.apply()


if __name__ == '__main__': unittest.main()
