"""Negative controls for accepting a plan. Run next to optimizer.py."""
from dataclasses import replace
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import placement

from optimizer import blocks, check_plan, short

MODULE = 'quantum/action.asm'
PLAN = '3204 900500 a3\n'


def sample():
    return short.Module(
        ['mov dptr,#_x\n', 'movx a,@dptr\n', '; comment\n', 'mov dptr,#(_x+0x0001)\n'],
        {0: short.Instruction(0x3200, bytes.fromhex('9004ff'), 'mov', 'dptr,#_x', 'go', 'CSEG'),
         1: short.Instruction(0x3203, b'\xe0', 'movx', 'a,@dptr', 'go', 'CSEG'),
         3: short.Instruction(0x3204, bytes.fromhex('900500'), 'mov', 'dptr,#(_x+0x0001)', 'go', 'CSEG')},
        {('go', '_go'): 0x3200})


def check(module, reply=PLAN, *, protected=(), name=MODULE, entries=None, base=0x4ff):
    return check_plan(blocks({name: module}, entries or {}, protected, {(name, '_x'): base}), reply)


class PlanTests(unittest.TestCase):
    def test_exact_load_and_anchor(self):
        self.assertEqual(check(sample()), [dict(module=MODULE, line=4, function='go', pc=0x3204,
                                                 anchor=0x3200, old='900500', new='a3')])

    def test_fallthrough_must_have_a_unique_entry(self):
        module = sample()
        module.instructions[1] = replace(module.instructions[1], data=b'\x60\x08', opcode='jz', operand='end')
        module.instructions[3] = replace(module.instructions[3], address=0x3205)
        plan = PLAN.replace('3204', '3205')
        self.assertEqual(len(check(module, plan)), 1)
        with self.assertRaises(ValueError):
            check(module, plan, entries={'_other': 0x3205})
        module.instructions[1] = replace(module.instructions[1], data=b'\x60\x00')
        with self.assertRaises(ValueError):
            check(module, plan)

    def test_acc_copy_requires_adjacent_matching_register(self):
        module = sample()
        module.instructions[1] = replace(module.instructions[1], data=b'\xff', opcode='mov', operand='r7,a')
        module.instructions[3] = replace(module.instructions[3], data=b'\x8f\xf0', operand='b,r7')
        plan = '3204 8ff0 f5f0\n'
        self.assertEqual(check(module, plan)[0]['anchor'], 0x3203)
        with self.assertRaises(ValueError):
            check(module, plan, entries={'_other': 0x3204})
        module.instructions[1] = replace(module.instructions[1], data=b'\xfe', operand='r6,a')
        with self.assertRaises(ValueError):
            check(module, plan)

    def test_invalid_plans(self):
        for text in ('', PLAN * 2, PLAN + 'garbage', PLAN.replace('a3', '00'),
                     PLAN.replace('0500', '05ff'), PLAN.replace('3204', '3203'),
                     PLAN.replace('a3', '2200'), PLAN.replace('a3', '1582')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                check(sample(), text)

    def test_scope_and_targets(self):
        for kwargs in (dict(protected=[MODULE]), dict(name='ak820_nvm.asm'),
                       dict(entries={'_other': 0x3203}), dict(entries={'_other': 0x3205}),
                       dict(base=0x450)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                check(sample(), **kwargs)
        for sep in ('00102$:', '.db 0', '_alias = .'):
            module = sample()
            module.source[2] = sep
            with self.subTest(sep=sep), self.assertRaises(ValueError):
                check(module)

    def test_incoming_edge_computed_jump_and_clobber(self):
        for data, opcode, operand in [('023204', 'ljmp', '00102$'), ('73', 'jmp', '@a+dptr'),
                                      ('83', 'movc', 'a,@a+pc')]:
            module = sample()
            module.instructions[4] = short.Instruction(0x3207, bytes.fromhex(data), opcode, operand, 'go', 'CSEG')
            with self.subTest(opcode=opcode), self.assertRaises(ValueError):
                check(module)
        for data, opcode, operand in [('f582', 'mov', '_alias,a'), ('850082', 'mov', '_alias,ar0'),
                                      ('120123', 'lcall', '_helper'), ('80ef', 'sjmp', '00102$')]:
            module = sample()
            module.instructions[1] = replace(module.instructions[1], data=bytes.fromhex(data),
                                             opcode=opcode, operand=operand)
            pc = 0x3203 + len(bytes.fromhex(data))
            module.instructions[3] = replace(module.instructions[3], address=pc)
            with self.subTest(data=data), self.assertRaises(ValueError):
                check(module, PLAN.replace('3204', f'{pc:04x}'))

    def test_guard_cell_is_a_barrier_even_through_an_alias(self):
        labels = {(MODULE, '_x'): 0x4ff, (MODULE, '_dynamic_keymap_macro_send_sending_1'): 0x500}
        groups = blocks({MODULE: sample()}, {}, (), labels)
        with self.assertRaises(ValueError):
            check_plan(groups, PLAN)


class PlacementTests(unittest.TestCase):
    def test_only_code_and_overlaid_bank_can_move(self):
        code = 'A CSEG size 2C flags 20 addr 0\n'
        bank = 'A REG_BANK_0 size 8 flags 4 addr 0\n'
        self.assertEqual(placement.sections(code + bank), (44, True))
        self.assertEqual(placement.sections(bank), (0, False))
        for line in (bank.replace('flags 4', 'flags 0'), 'A XSEG size 1 flags 40 addr 0',
                     'A GSINIT size 1 flags 20 addr 0', 'A CONST size 1 flags 20 addr 0'):
            self.assertEqual(placement.sections(code + line), (44, False))
        for line in ('A ???', code.replace('flags 20', 'flags 28'), code + code):
            with self.assertRaises(ValueError):
                placement.sections(line)

    def test_reject_fallthrough_and_wrong_order(self):
        with TemporaryDirectory() as directory:
            tree = Path(directory)
            (tree / 'test.rel').write_text('A CSEG size 7 flags 20 addr 0\n')
            with self.assertRaisesRegex(ValueError, 'exit'):
                placement.segments(tree, {'test.asm': sample()})
            with self.assertRaisesRegex(ValueError, 'order'):
                placement.objects(tree, dict(moves=[], order=['other.asm']))


if __name__ == '__main__':
    unittest.main()
