import unittest
import os
import tempfile
import shutil
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import placement_scan as scan


class ScanTest(unittest.TestCase):
    def module(self, extra=''):
        lines = ['\t.area XSEG (XDATA)\n', '_a:\n', '\t.ds 1\n',
                 '_b:\n', '\t.ds 1\n', '\t.area CSEG (CODE)\n',
                 '\tmov dptr,#_a\n', '\tmov dptr,#_b\n', extra]
        ins = scan.opt.short.Instruction
        rows = {6: ins(0x100, bytes.fromhex('900500'), 'mov', 'dptr,#_a', 'f', 'CSEG'),
                7: ins(0x103, bytes.fromhex('900501'), 'mov', 'dptr,#_b', 'f', 'CSEG')}
        return scan.opt.short.Module(lines, rows, {})

    def test_candidate_rejects_unrecognized_reference_and_protected(self):
        labels = {('ak820_tapping.asm', '_a'): 0x500, ('ak820_tapping.asm', '_b'): 0x501}
        name = 'ak820_tapping.asm'
        self.assertEqual(len(scan.candidates(name, self.module(), labels, set())), 1)
        self.assertFalse(scan.candidates(name, self.module('\t.dw _a\n'), labels, set()))
        self.assertFalse(scan.candidates(name, self.module(), labels, {name}))

    def test_real_optimizer_counts_lost_savings(self):
        name = 'ak820_tapping.asm'
        module = self.module()
        labels = {(name, '_a'): 0x500, (name, '_b'): 0x501}
        candidate = scan.candidates(name, module, labels, set())[0]
        groups = [[(name, i, module.instructions[i]) for i in (6, 7)]]
        binary = Path(os.environ.get('AK820_OPT_BINARY', str(scan.BINARY)))
        if not binary.is_file():
            self.skipTest('set AK820_OPT_BINARY to an existing ak820-opt executable')
        with tempfile.TemporaryDirectory() as tmp:
            relocated = Path(tmp) / 'optimizer'
            shutil.copy2(binary, relocated)
            before, _ = scan.measure(groups, relocated)
            after, _ = scan.measure(scan.shifted(groups, candidate), relocated)
        self.assertEqual((before, after), (2, 1))

    def test_runs_are_disjoint_and_permutation_preserves_span(self):
        pairs = []
        for i in range(5):
            pairs.append(dict(module='m', first=f'_{i}', second=f'_{i+1}',
                              first_line=1+2*i, second_line=3+2*i,
                              first_size=1, second_size=1,
                              old_first=0x500+i, old_second=0x501+i))
        runs = scan.runs_from_pairs(pairs)
        self.assertEqual([len(decls) for _, decls in runs], [4, 2])
        self.assertFalse(set(d[0] for d in runs[0][1]) & set(d[0] for d in runs[1][1]))
        decls = runs[0][1]
        mapping = scan.permutation_mapping('m', decls, tuple(reversed(decls)))
        self.assertEqual(sorted(v[1] for v in mapping.values()), list(range(0x500, 0x504)))


if __name__ == '__main__':
    unittest.main()
