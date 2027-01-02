"""Negative controls for the authenticated beta.2 linked guards; no device I/O."""

import copy
from dataclasses import replace
import os
from pathlib import Path
import unittest

import linked
import helpers  # installs the production audit's supporting module paths
import vial_mask
import mask_guards
import macro
import loops


class LinkedGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = Path(os.environ["AK820_BUILD"])
        cls.units, cls.rows, cls.tables, cls.roots, cls.code = linked.load(cls.build)
        cls.symbols = linked.short.code_symbols((cls.build / linked.IMAGE).with_suffix(".map"))
        cls.entries = helpers.base.preserved._entries(cls.units, cls.symbols, cls.code)
        cls.protected, cls.admitted = vial_mask.check(cls.units, cls.symbols, cls.code, cls.entries, cls.tables)
        cls.ref = next(
            r for r in cls.units[vial_mask.MODULE].instructions.values() if r.operand == "dptr,#_pin_to_pinmask"
        )

    def test_positive(self):
        self.assertEqual(self.admitted, {base + i: i for base in (0x80, 0xC0, 0xE0) for i in range(6)})
        self.assertEqual(len(self.protected), 15)
        self.assertGreater(
            len(mask_guards.check(self.units, self.symbols, self.code, self.entries, self.tables)), 0
        )
        mask_guards.check_exports(self.build / "dce")
        result = macro.check(self.rows, self.tables, self.roots, self.code)
        self.assertEqual(
            (result["interpreter_states"], result["range_checks"], result["osm_reachable"]), (273, 65536, 2417)
        )
        self.assertEqual(loops.bounded_loops(self.code), loops._BOUNDS["candidate"])
        self.assertEqual(loops.validate_counted_loops(self.code)["clamp_count_range"], (1, 8))
        self.assertEqual(
            loops.validate_external_preconditions(self.code, self.rows.values(), self.tables, linked.short.edge)[
                "external_edges"
            ],
            11,
        )

    def test_vial_table_and_entries(self):
        bad = self.code.copy()
        bad[self.symbols["_pin_to_pinmask"]] ^= 1
        with self.assertRaisesRegex(ValueError, "Mask bytes changed"):
            vial_mask.check(self.units, self.symbols, bad, self.entries, self.tables)
        with self.assertRaisesRegex(ValueError, "Unexpected direct entry into guard"):
            vial_mask.check(self.units, self.symbols, self.code, self.entries | {self.ref.address}, self.tables)
        tables = copy.deepcopy(self.tables)
        tables[0]["targets"][0][0] = self.ref.address
        with self.assertRaisesRegex(ValueError, "Symbol or computed entry into guard"):
            vial_mask.check(self.units, self.symbols, self.code, self.entries, tables)
        symbols = self.symbols.copy()
        symbols["_injected"] = self.ref.address
        with self.assertRaisesRegex(ValueError, "Symbol or computed entry into guard"):
            vial_mask.check(self.units, symbols, self.code, self.entries, self.tables)

    def test_vial_consistent_guard_mutations(self):
        for address, offset, value, message in (
            (min(self.protected), 1, 0x53, "Guard anchor changed"),
            (self.ref.address - 3, 2, 0, "Primitive path does not immediately return"),
        ):
            with self.subTest(address=hex(address)):
                units = copy.deepcopy(self.units)
                mod = units[vial_mask.MODULE]
                idx, row = next((i, r) for i, r in mod.instructions.items() if r.address == address)
                data = bytearray(row.data)
                data[offset] = value
                mod.instructions[idx] = replace(row, data=bytes(data))
                code = self.code.copy()
                code[address + offset] = value
                with self.assertRaisesRegex(ValueError, message):
                    vial_mask.check(units, self.symbols, code, self.entries, self.tables)

    def test_mask_reader_bytes_and_entries(self):
        unit = self.units[mask_guards.DM]
        row = unit.instructions[672]
        code = self.code.copy()
        code[row.address] ^= 1
        with self.assertRaisesRegex(ValueError, "Mask reader bytes differ"):
            mask_guards.check(self.units, self.symbols, code, self.entries, self.tables)
        interior = unit.instructions[673].address
        with self.assertRaisesRegex(ValueError, "Mask guard side entry"):
            mask_guards.check(self.units, self.symbols, self.code, self.entries | {interior}, self.tables)

    def test_macro_bytes_dispatch_interrupt_and_callers(self):
        for pc in (0xAF5A, 0xCB7A, 0xCCA4):
            with self.subTest(pc=hex(pc)):
                code = self.code.copy()
                code[pc] ^= 1
                with self.assertRaisesRegex(ValueError, "changed|mismatch|Unexpected|[Ii]nterval"):
                    macro.check(self.rows, self.tables, self.roots, code)
        tables = copy.deepcopy(self.tables)
        tables[0]["targets"][0][0] = 0xCB7A
        with self.assertRaisesRegex(ValueError, "dispatch table enters macro playback"):
            macro.check_entries(self.rows, tables, self.roots)
        roots = copy.deepcopy(self.roots)
        irq = next(k for k in roots if k != "_main")
        roots[irq]["reachable"].append(0xCB7A)
        with self.assertRaisesRegex(ValueError, "Interrupt enters macro playback"):
            macro.check_entries(self.rows, self.tables, roots)
        rows = self.rows.copy()
        del rows[0xB139]
        with self.assertRaisesRegex(ValueError, "Macro caller set changed"):
            macro.check_entries(rows, self.tables, self.roots)

    def test_loop_identity_inventory_and_dispatch(self):
        code = self.code.copy()
        code[0x5898] ^= 1
        with self.assertRaisesRegex(ValueError, "unrecognized complete sparse code image"):
            loops.bounded_loops(code)
        rows = list(self.rows.values())
        with self.assertRaisesRegex(ValueError, "listing identity changed"):
            loops.validate_external_preconditions(self.code, rows[:-1], self.tables, linked.short.edge)
        with self.assertRaisesRegex(ValueError, "duplicate instruction PC"):
            loops.validate_external_preconditions(self.code, rows + [rows[0]], self.tables, linked.short.edge)
        tables = copy.deepcopy(self.tables)
        tables[0]["targets"][0][0] = 0x5866
        with self.assertRaisesRegex(ValueError, "dispatch target identity changed"):
            loops.validate_external_preconditions(self.code, rows, tables, linked.short.edge)


if __name__ == "__main__":
    unittest.main()
