"""Verify the old report collision is rejected and interrupt ownership is required."""

from copy import deepcopy
from dataclasses import replace
import os
from pathlib import Path
import unittest

from linked import IMAGE, load, read, short
import ak820_main_asm as assembly
import ec_contract
import foreground_liveness as flow
import interrupts
import inventory
import irq_contract
import peripherals
import region_bounds as regions
from foreground_bounds import A, ALL, HI, LO, ONE


class StorageContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        b = Path(os.environ["AK820_BUILD"])
        cls.units, cls.rows, cls.tables, cls.roots, cls.code = load(b)
        cls.build = b
        cls.symbols = short.code_symbols((b / IMAGE).with_suffix(".map"))
        cls.stack = read(b / "runtime-safety/summary.json")
        cls.boot = read(b / "runtime-safety/startup.json")
        cls.irq = read(b / "runtime-safety/irq/results.json")
        cls.slots = assembly.verify(b / IMAGE)["slots"]
        cls.reports = interrupts.verify(cls.rows, cls.tables, cls.symbols, cls.roots)

    def test_old_report_length_cell_would_alias_a_live_caller(self):
        # Obtain the actual conflict graph from the authenticated input. Only
        # change its target assignment, leaving the linked program untouched.
        objects = inventory.allocations(self.build)
        typed = inventory.direct_sites(self.units, objects)
        steps = inventory.steps(self.build, self.units, objects)
        raw, proof = flow.model(
            self.symbols["_main"], self.rows, self.code, self.tables, self.roots, objects, typed, steps
        )
        conflicts = {k: set(v["conflicts"]) for k, v in raw.items()}
        target = {k: v["target"] for k, v in raw.items()}
        self.assertEqual(len(target), 456)
        self.assertEqual(proof["alias_collisions"], 0)
        self.assertEqual(flow.check_placement(conflicts, target), 0)
        length = objects[inventory.LENGTH]["address"]
        self.assertEqual(target[length], 0xCEC)
        self.assertIn(
            "_send_extra_report_10000_396", {raw[k]["logical"] for k in conflicts[length] if target[k] == 0xD00}
        )
        target[length] = 0xD00
        with self.assertRaisesRegex(ValueError, "Live bytes share a cell"):
            flow.check_placement(conflicts, target)
        del target[length]
        with self.assertRaisesRegex(ValueError, "Partial temporary allocation"):
            flow.check_placement(conflicts, target)

    def irq_contract(self, reports):
        return irq_contract.verify(self.rows, self.tables, self.code, self.slots, self.irq, self.stack, reports)

    def test_peripheral_configuration_is_bound_to_the_image(self):
        resources = read(self.build / "configuration-report.json")["resources"]
        report = peripherals.verify(self.rows, self.tables, self.code, self.roots, resources)
        self.assertEqual(report["led_buffer"], [0x200, 0x3FF])
        self.assertEqual((report["led_rows"], report["led_reads_per_row"]), (16, 32))
        self.assertEqual(report["device0_endpoints"][3], [0x10C0, 0x10FF])
        self.assertFalse(report["hardware_validated"])
        # Initial pointer, wrap, LED read, USB mode, bus reset and IRQ enable.
        for pc in (0x34BA, 0x34F4, 0x3564, 0x85D1, 0x8EC8, 0x8FF6):
            code = dict(self.code)
            code[pc] ^= 1
            with self.subTest(pc=pc), self.assertRaisesRegex(ValueError, "Unexpected code"):
                peripherals.verify(self.rows, self.tables, code, self.roots, resources)

    def test_peripheral_side_entries_and_pointer_changes_are_rejected(self):
        resources = read(self.build / "configuration-report.json")["resources"]
        for pc in (0x3564, 0x85CE, 0x8FEB):
            tables = deepcopy(self.tables)
            tables[0]["targets"].append([pc, "injected"])
            with self.subTest(pc=pc), self.assertRaisesRegex(ValueError, "Unexpected peripheral entry"):
                peripherals.verify(self.rows, tables, self.code, self.roots, resources)
        rows = self.rows.copy()
        rows[0x34C6] = replace(rows[0x34C6], data=b"\x85\x01\xc7")
        with self.assertRaisesRegex(ValueError, "Unexpected LED DMA pointer access"):
            peripherals.verify(rows, self.tables, self.code, self.roots, resources)
        resources["xram"]["end_inclusive"] = 0x1000
        with self.assertRaisesRegex(ValueError, "XRAM placement changed"):
            peripherals.verify(self.rows, self.tables, self.code, self.roots, resources)

    def test_report_and_argument_bytes_are_protected_from_irq_writes(self):
        checked = self.irq_contract(self.reports)
        self.assertEqual(checked["ordered_nests"], 15)
        self.assertEqual(checked["analyzed_movx"], 213)
        self.assertEqual(checked["copy_zero_args_write_excluded"], [0x46B, 0x46C, 0x46D, 0x46E])
        for address, reason in (
            *((p, "IRQ alias") for p in regions.SCRATCH),
            (0x46B, "overwrites byte routine"),
            (0x46E, "overwrites byte routine"),
            (0xCEC, "IRQ alias"),
            (0xCDD, "IRQ alias"),
        ):
            with self.subTest(address=hex(address)):
                reports = deepcopy(self.reports)
                row = reports["_ak820_timer_irq"]["addresses"]
                pc = next(p for p in row if self.rows[p].data == b"\xf0")
                row[pc].append([address, address])
                with self.assertRaisesRegex(ValueError, reason):
                    self.irq_contract(reports)

    def test_foreground_regions(self):
        irq = self.irq_contract(self.reports)
        protected = set(range(0xCDD, 0xD0A)) | {0x7E4, 0x7E5, 0xC78}
        addresses = regions.check(self.rows, self.tables, self.code, self.symbols["_main"], irq, protected)
        self.assertEqual(len(addresses), 38)
        self.assertEqual(addresses[0x3458], set(range(0x200, 0x400)))
        self.assertEqual(addresses[0x3650], set(range(0x987, 0x997)))
        self.assertEqual(addresses[0x3F33], set(range(0x49F, 0x69F, 2)))
        self.assertEqual(addresses[0x426B], set(range(0x409, 0x440)))
        self.assertEqual(addresses[0x442D], {0x9A7, 0xF9F, 0xFA4})
        self.assertEqual(addresses[0x4F2F], {0x9B1})
        self.assertEqual(addresses[0x5896], set(range(0x9A7, 0x9C7)))
        self.assertEqual(addresses[0x7ABF], {0x950, 0x952})
        self.assertEqual(addresses[0x858A], {0x986})
        self.assertEqual(addresses[0x91B0], set(range(0x9C7, 0xBC6)))
        self.assertEqual(addresses[0x95A1], {0xC29})
        self.assertEqual(addresses[0xB505], set(range(0xC89, 0xC99)))
        self.assertTrue(set(range(0x7C7, 0x7E4, 4)) <= addresses[0x4865])
        self.assertTrue(set(range(0x6D5, 0x6DD)) <= addresses[0xA17E])
        self.assertTrue(set(range(0x800, 0x882)) <= addresses[0x6074])
        self.assertIn(0xF50, addresses[0x49DD])
        self.assertEqual(addresses[0xA4F8], {0xC08, 0xC09})
        for pc in (0xA69A, 0xA6A9):
            self.assertEqual(addresses[pc], set(range(0xC2B, 0xC31)))
        irq["scratch_write_excluded"].remove(0xD01)
        with self.assertRaisesRegex(ValueError, "Missing IRQ protection"):
            regions.check(self.rows, self.tables, self.code, self.symbols["_main"], irq, protected)

    def test_region_bypass_is_rejected(self):
        region = next(r for r in regions.REGIONS if 0x3426 in r.stores)
        for target in (0x3425, 0x3429, 0x6D8E, 0x990D):
            tables = deepcopy(self.tables)
            tables[0]["targets"].append([target, "injected"])
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Unexpected entry"):
                regions.evaluate(self.rows, self.code, regions.edges(self.rows, tables), region)

    def test_input_mirror_requires_the_bounded_loop_and_no_side_entry(self):
        for pc in (0x9186, 0x91B5, 0x91B6):
            code = dict(self.code)
            code[pc] ^= 1
            with self.subTest(pc=pc), self.assertRaisesRegex(ValueError, "Unexpected code"):
                regions.input_stage(regions.edges(self.rows, self.tables), code)
        with self.assertRaisesRegex(ValueError, "Unexpected input mirror entry"):
            regions.input_stage([(0x913C, 0x91AC)], self.code)

    def test_matrix_requires_restoring_the_saved_row_after_a_callback(self):
        region = next(r for r in regions.REGIONS if 0xB505 in r.stores)
        rows = self.rows.copy()
        rows[0xB4F6] = replace(rows[0xB4F6], data=b"\xd0\x06")
        # A missing restore lets R7 take any value after a callback.
        values = regions.evaluate(rows, self.code, regions.edges(rows, self.tables), region)
        self.assertIn(0xCEC, values[0xB505])

    def test_report_pointer_requires_both_checked_transfers(self):
        region = next(r for r in regions.REGIONS if 0x95A1 in r.stores)
        for target in (0x956D, 0x958B, 0xA6DB):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "Unexpected entry"):
                regions.evaluate(self.rows, self.code, [(0, target)], region)

    def test_unknown_pop_and_bad_return_are_rejected(self):
        region = next(r for r in regions.REGIONS if 0x7ABB in r.stores)
        for pc, data, error in (
            (0x7AAB, b"\xd0\x82", "Unbalanced pop"),
            (0x730E, b"\xc0\x82", "Unbalanced helper return"),
        ):
            rows = self.rows.copy()
            rows[pc] = replace(rows[pc], data=data)
            with self.subTest(pc=pc), self.assertRaisesRegex(ValueError, error):
                regions.evaluate(rows, self.code, regions.edges(rows, self.tables), region)

    def test_possible_alias_discards_the_known_byte(self):
        lo = regions.SCRATCH[0] & 255
        state = {HI: ONE[0xC], LO: ONE[lo], A: ONE[17]}
        memory = regions.scratch(state, {}, (ALL,) * len(regions.SCRATCH), True)
        read = {}
        regions.scratch(state, read, memory, False)
        self.assertEqual(read[A], {17})
        memory = regions.scratch({HI: ONE[0xC]}, {}, memory, True)
        self.assertEqual(memory[0], ALL)
        read = {}
        regions.scratch(state, read, memory, False)
        self.assertNotIn(A, read)

    def ownership(self, rows, roots):
        ec_contract.ownership(rows, self.tables, self.code, roots, self.boot, self.stack)

    def test_esc_caps_bit_ownership(self):
        self.ownership(self.rows, self.roots)
        for data, reason in [
            (b"\xc2\x4d", "Extra or missing bit"),
            (b"\xf5\x29", "Whole-byte access"),
            (b"\xe5\x29", "Whole-byte access"),
            (b"\x85\x20\x29", "Whole-byte access"),
            (b"\xf6", "Unbounded indirect IRAM"),
        ]:
            rows = self.rows.copy()
            pc = self.symbols["_main"]
            rows[pc] = replace(rows[pc], data=data)
            with self.assertRaisesRegex(ValueError, reason):
                self.ownership(rows, self.roots)
        roots = deepcopy(self.roots)
        roots["_USB_DeviceInterrupt"]["reachable"].append(ec_contract.WRITER)
        with self.assertRaisesRegex(ValueError, "belongs to startup or IRQ"):
            self.ownership(self.rows, roots)


if __name__ == "__main__":
    unittest.main()
