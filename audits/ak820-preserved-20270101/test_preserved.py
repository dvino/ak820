"""Focused tests of the conservative linked-byte gate; no build or device."""
import unittest

import preserved as p


def row(address, data, opcode, operand='', function='f'):
    return p.short.Instruction(address, bytes.fromhex(data), opcode, operand, function, 'CSEG')


def module(*rows):
    return p.short.Module([], {i: r for i, r in enumerate(rows)}, {})


class CalleeTests(unittest.TestCase):
    def check(self, *rows):
        p._callee({'x': module(*rows)}, {}, rows[0].address)

    def test_safe_paths_and_convergence(self):
        m = module(row(0, '6001', 'jz', 'done'), row(2, 'e4', 'clr', 'a'), row(3, '22', 'ret'))
        m.labels[('f', 'done')] = 3
        p._callee({'x': m}, {}, 0)

    def test_branch_loop_with_returning_sibling(self):
        m = module(row(0, '60fe', 'jz', 'again'), row(2, '22', 'ret'))
        m.labels[('f', 'again')] = 0
        with self.assertRaises(ValueError):
            p._callee({'x': m}, {}, 0)

    def test_reject_register_write(self):
        with self.assertRaises(ValueError):
            self.check(row(0, '7f01', 'mov', 'r7,#1'), row(2, '22', 'ret'))

    def test_reject_sp_read(self):
        with self.assertRaises(ValueError):
            self.check(row(0, 'e581', 'mov', 'a,sp'), row(2, '22', 'ret'))

    def test_reject_bank_switch_and_indirect_write(self):
        for code in ('d2d3', 'f6', '758100'):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.check(row(0, code, 'bad'), row(len(bytes.fromhex(code)), '22', 'ret'))

    def test_reject_missing_branch_target(self):
        with self.assertRaises(ValueError):
            self.check(row(0, '6003', 'jz', 'missing'), row(2, '22', 'ret'))

    def test_reject_call_to_unknown_code(self):
        with self.assertRaises(ValueError):
            self.check(row(0, '120020', 'lcall', '_missing'), row(3, '22', 'ret'))

    def test_reject_computed_incoming_edge(self):
        with self.assertRaisesRegex(ValueError, 'Unresolved computed jump'):
            p._entries({'x': module(row(0, '73', 'jmp', '@a+dptr'))}, {}, {0: 0x73})

    def test_reject_unexpected_final_manifest(self):
        with self.assertRaises(ValueError):
            p.verify_final({}, {}, [], code={})


class Discovery(unittest.TestCase):
    def discover(self, middle='e582', reg=6, entries=(), direct='e0'):
        arg = 'ar' + str(reg)
        m = module(row(0, 'c00' + str(reg), 'push', arg),
                   row(2, '120020', 'lcall', '_helper'),
                   row(5, middle, 'mov', 'r3,dpl' if middle == 'ab82' else 'a,dpl'),
                   row(7, 'd00' + str(reg), 'pop', arg),
                   row(32, direct, 'movx', 'a,@dptr'),
                   row(33, '7582ff', 'mov', 'dpl,#255'), row(36, '22', 'ret'))
        return list(p.discover({'ak820_leader.asm': m}, {'_helper': 32}, set(entries)))

    def test_accepts_complete_neighborhood(self):
        self.assertEqual(self.discover(entries=(0,)),
                         [('ak820_leader.asm', 'f', '_helper', 2, '6', 'e582')])

    def test_rejects_all_interior_entries(self):
        for pc in range(1, 9):
            self.assertEqual(self.discover(entries=(pc,)), [])

    def test_protects_post_call_result(self):
        self.assertEqual(self.discover(middle='ab82', reg=3), [])
        self.assertTrue(self.discover(middle='ab82', reg=5))

    def test_rejects_unrecognized_writer(self):
        self.assertEqual(self.discover(direct='fe'), [])


class DispatchTests(unittest.TestCase):
    def fixture(self):
        rows = [row(0, '5401', 'anl', 'a,#1'), row(2, 'ff', 'mov', 'r7,a'),
                row(3, '2f', 'add', 'a,r7'), row(4, '2f', 'add', 'a,r7'),
                row(5, '900009', 'mov', 'dptr,#9'), row(8, '73', 'jmp', '@a+dptr'),
                row(9, 'c200', 'clr', '0'), row(11, '22', 'ret'),
                row(12, 'c201', 'clr', '1'), row(14, '22', 'ret')]
        code = {r.address+i: b for r in rows for i, b in enumerate(r.data)}
        return module(*rows), code

    def test_exact_masked_targets(self):
        m, code = self.fixture()
        entries = p._entries({'x': m}, {}, code)
        self.assertTrue({9, 12} <= entries)
        self.assertNotIn(10, entries)

    def test_image_mismatch_rejected(self):
        m, code = self.fixture()
        code[12] = 0
        with self.assertRaisesRegex(ValueError, 'Image/listing mismatch'):
            p._entries({'x': m}, {}, code)

    def test_unknown_target_table_rejected(self):
        m, code = self.fixture()
        m.instructions[6] = row(9, '7400', 'mov', 'a,#0')
        code[9], code[10] = 0x74, 0
        with self.assertRaisesRegex(ValueError, 'Unresolved computed'):
            p._entries({'x': m}, {}, code)

    def test_branch_into_guard_rejected(self):
        m, code = self.fixture()
        m.instructions[9] = row(20, '80ef', 'sjmp', 'guard')
        code.update({20: 0x80, 21: 0xef})  # target 5
        with self.assertRaisesRegex(ValueError, 'External branch'):
            p._entries({'x': m}, {}, code)

    def test_symbol_inside_guard_rejected(self):
        m, code = self.fixture()
        with self.assertRaisesRegex(ValueError, 'Entry into computed'):
            p._entries({'x': m}, {'external': 6}, code)

    def test_missing_image_rejected(self):
        m, _ = self.fixture()
        with self.assertRaisesRegex(ValueError, 'Authenticated image'):
            p._entries({'x': m}, {}, None)


class EntryMappingTests(unittest.TestCase):
    def test_removed_first_push_target_maps_through_short_verify(self):
        source = ['ljmp entry\n', 'lcall _callee\n']
        before = p.short.Module(source[:], {0: row(0, '02000a', 'ljmp', 'entry'),
                                          1: row(12, '12001e', 'lcall', '_callee')},
                                {('f', 'entry'): 10})
        after = p.short.Module(source[:], {0: row(0, '020008', 'ljmp', 'entry'),
                                         1: row(8, '12001e', 'lcall', '_callee')},
                               {('f', 'entry'): 8})
        alias = p._alias('x', 2)
        with self.assertRaisesRegex(ValueError, 'Relocated control-flow edge'):
            p.short.verify({'x': before}, {'x': after}, {'_callee': 30}, {'_callee': 30}, [])
        p.short.verify({'x': before}, {'x': after},
                       {'_callee': 30, alias: 10}, {'_callee': 30, alias: 8}, [])


if __name__ == '__main__':
    unittest.main()
