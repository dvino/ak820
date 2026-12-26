#!/usr/bin/env python3
"""Cross-module relocation identity and operand parsing regressions."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import ak820_tailshare_xmod as xm

class CrossModuleTests(unittest.TestCase):
    def test_defining_module_must_export_and_aliases_are_not_locations(self):
        modules = {'a': ['_private:\n', '_exported:\n', '.globl _exported\n',
                         '_alias = _private\n', '.globl _alias\n', '_dup:\n'],
                   'b': ['.globl _private\n', '_dup:\n', '.globl _dup\n']}
        shared, ambiguous, _ = xm.collect_symbols([], modules)
        self.assertEqual(shared, {'_exported'})
        self.assertEqual(ambiguous, {'_dup'})

    def test_operands_consume_hex_and_collect_immediate_expressions(self):
        for operand, expected in [('#0xff', set()), ('#_private', {'_private'}),
                                  ('#(_shared+0x1f)', {'_shared'}),
                                  ('@a+dptr', set()), ('0x82', set()),
                                  ('#00100$', None), ('#_foo?1', None),
                                  ('0x80+1', None)]:
            with self.subTest(operand=operand):
                self.assertEqual(xm.operand_symbols(operand), expected)

    def test_cross_module_sharing_requires_same_exported_location(self):
        for name, defs, expected in [
            ('private', ('_priv:\n', '_priv:\n'), False),
            ('import_only', ('_priv:\n', '.globl _priv\n'), False),
            ('exported', ('_priv:\n.globl _priv\n', '.globl _priv\n'), True),
            ('alias', ('_priv = _other\n.globl _priv\n', '.globl _priv\n'), False),
        ]:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                root = Path(d); source = root / 'src'
                for index, definition in enumerate(defs):
                    p = source / 'quantum' / f'm{index}.asm'; p.parent.mkdir(parents=True, exist_ok=True)
                    lines = ['.area CSEG\n', f'; function f{index}\n', f'_f{index}:\n',
                             '\tmov dptr,#_priv\n', '\tmovx a,@dptr\n', '\tmov dpl,a\n', '\tret\n', definition]
                    p.write_text(''.join(lines))
                    p.with_suffix('.lst').write_text(''.join(
                        f'{addr:06X} '+('00 '*size)+f'[12] {line} {instruction}\n'
                        for addr,size,line,instruction in [(0,3,4,'mov dptr,#_priv'),(3,1,5,'movx a,@dptr'),(4,2,6,'mov dpl,a'),(6,1,7,'ret')]))
                report = xm.prepare(source, root/'out', root/'report.json')
                self.assertEqual(any('_priv' in str(g['body']) for g in report['groups']), expected)

if __name__ == '__main__':
    unittest.main()
