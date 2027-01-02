"""Check the set-valued transfer functions against concrete instruction semantics."""

import unittest
from types import SimpleNamespace
import foreground_bounds as f


def row(address, opcode, *data):
    return SimpleNamespace(address=address, opcode=opcode, data=bytes(data))


class ForegroundBoundsTests(unittest.TestCase):
    def transfer(self, data, state=None, code=None):
        return f.transfer(state or {}, bytes(data), code or {})

    def values(self, state, key):
        return f.at(state, key)

    def test_arithmetic_concrete_comparison(self):
        # Independent arithmetic over all concrete inputs, including wrap/borrow.
        for opcode in (0x24, 0x34, 0x94):
            for x in (0, 1, 127, 128, 254, 255):
                for y in (0, 1, 127, 255):
                    for carry in (0, 1):
                        with self.subTest(op=opcode, x=x, y=y, carry=carry):
                            state = {f.A: {x}, f.C: {carry}}
                            actual = self.transfer((opcode, y), state)
                            c = 0 if opcode == 0x24 else carry
                            raw = x - y - c if opcode == 0x94 else x + y + c
                            self.assertIn(raw & 255, self.values(actual, f.A))
                            self.assertIn(int(raw < 0 if opcode == 0x94 else raw > 255), self.values(actual, f.C))

    def test_dptr_increment_wrap_and_mixed_carry(self):
        state = self.transfer((0xA3,), {f.HI: {255}, f.LO: {255}})
        self.assertEqual(self.values(state, f.HI), {0})
        self.assertEqual(self.values(state, f.LO), {0})
        state = self.transfer((0xA3,), {f.HI: {3}, f.LO: {254, 255}})
        self.assertEqual(self.values(state, f.HI), {3, 4})
        self.assertEqual(self.values(state, f.LO), {0, 255})

    def test_rotations_against_concrete_rules(self):
        for op in (0x03, 0x13, 0x23, 0x33):
            for x in (0, 1, 0x81, 0xFE, 0xFF):
                for c in (0, 1):
                    s = self.transfer((op,), {f.A: {x}, f.C: {c}})
                    bit = c if op in (0x13, 0x33) else (x & 1 if op == 3 else x >> 7)
                    a = (x >> 1 | bit << 7) if op < 0x20 else ((x << 1) & 255 | bit)
                    self.assertEqual(self.values(s, f.A), {a})
                    self.assertEqual(self.values(s, f.C), {x & 1 if op == 0x13 else x >> 7 if op == 0x33 else c})

    def test_bit_writes_clobber_or_restrict(self):
        for op in (0x92, 0xB2, 0xD2, 0xC2):
            s = self.transfer((op, 0xE0), {f.A: {0x42}, f.C: {1}})
            self.assertEqual(self.values(s, f.A), f.ALL)
        for op, expected in ((0xC2, {0}), (0xD2, {1}), (0x10, {0}), (0x92, {0, 1})):
            self.assertEqual(self.values(self.transfer((op, 0xD7), {f.C: {1}}), f.C), expected)
        with self.assertRaises(ValueError):
            self.transfer((0xD2, 0xD3))
        with self.assertRaises(ValueError):
            self.transfer((0x75, 0xD0, 0))

    def test_movc_reads_code_and_unknown(self):
        s = {f.HI: {0x30}, f.LO: {0}, f.A: {0x100 - 1}}
        self.assertEqual(self.values(self.transfer((0x93,), s, {0x30FF: 0x42}), f.A), {0x42})
        s = {f.HI: {0x30}, f.LO: {1}, f.A: {0xFF}}
        self.assertEqual(self.values(self.transfer((0x93,), s, {0x3100: 0x42}), f.A), {0x42})
        self.assertEqual(self.values(self.transfer((0x93,), s, {}), f.A), f.ALL)
        self.assertEqual(self.values(self.transfer((0x83,), s, {0x3100: 0x42}), f.A), f.ALL)

    def test_mutable_flash_is_not_a_constant(self):
        for addr in (0x2800, 0x3000, 0x3026, 0xD700, 0xEF00):
            state = {f.HI: {addr >> 8}, f.LO: {addr & 255}, f.A: {0}}
            self.assertEqual(self.values(self.transfer((0x93,), state, {addr: 0x55}), f.A), f.ALL)

    def test_cjne_and_djnz_branches(self):
        state = self.transfer((0xB4, 5, 0), {f.A: {4, 5, 6}, f.C: {1}})
        taken, fall = f.branches(state, bytes((0xB4, 5, 0)))
        self.assertEqual(self.values(taken, f.A), {4, 6})
        self.assertEqual(self.values(taken, f.C), {0, 1})
        self.assertEqual(self.values(fall, f.A), {5})
        self.assertEqual(self.values(fall, f.C), {0})
        state = self.transfer((0xD8, 0), {0: {0, 1, 2}})
        taken, fall = f.branches(state, bytes((0xD8, 0)))
        self.assertEqual(self.values(taken, 0), {1, 255})
        self.assertEqual(self.values(fall, 0), {0})
        state = self.transfer((0xD5, 0x82, 0), {f.LO: {1}})
        taken, fall = f.branches(state, bytes((0xD5, 0x82, 0)))
        self.assertIsNone(taken)
        self.assertEqual(self.values(fall, f.LO), {0})

    def test_returned_calls_and_unknown_graph(self):
        rows = {
            0: row(0, "mov", 0x74, 0x11),
            2: row(2, "lcall", 0x12, 0, 0x10),
            5: row(5, "ret", 0x22),
            0x10: row(0x10, "mov", 0x74, 0x55),
            0x12: row(0x12, "ret", 0x22),
        }
        states = f.propagation(rows, [], {}, 0)
        self.assertEqual(self.values(states[5], f.A), {0x55})
        rows[0x10] = row(0x10, "jz", 0x60, 0)
        states = f.propagation(rows, [], {}, 0)
        self.assertEqual(self.values(states[5], f.A), f.ALL)

    def test_unsupported_instruction_rejected(self):
        with self.assertRaises(ValueError):
            self.transfer((0xE2,))


if __name__ == "__main__":
    unittest.main()
