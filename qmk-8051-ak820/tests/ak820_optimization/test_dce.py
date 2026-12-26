"""SDAS imports must follow the last real call, including table references."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import ak820_dce as dce


class LibraryImports(unittest.TestCase):
    def build(self, live='', dead='lcall _rand', data='', symbol='_rand', roots=()):
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory) / 'src'
            dst = Path(directory) / 'dce'
            src.mkdir()
            text = f""".globl _main
.globl _unused
.globl {symbol}
.area CSEG (CODE)
; function main
_main::
    {live}
    ret
; function unused
_unused::
    {dead}
    ret
.area CONST (CODE)
{data}
"""
            (src / 'input.asm').write_text(text)
            with contextlib.redirect_stdout(io.StringIO()):
                dce.optimize(src, dst, roots)
            self.assertEqual((src / 'input.asm').read_text(), text)
            manifest = json.loads((dst / 'reachability.json').read_text())
            return (dst / 'input.asm').read_text(), manifest['pruned_library_imports']

    def test_removes_only_proven_unused_library_calls(self):
        for op, symbol in (('lcall', '_rand'), ('ljmp', '_memset'), ('acall', '___memcpy')):
            with self.subTest(op=op, symbol=symbol):
                output, removed = self.build(dead=f'{op} {symbol}', symbol=symbol)
                self.assertNotIn('.globl ' + symbol, output)
                self.assertEqual(removed, [{'module': 'input.asm', 'symbol': symbol}])

    def test_retains_live_relocations_and_aliases(self):
        for live, data in (('lcall _rand', ''), ('mov dptr,#(_rand+2)', ''),
                           ('', '.dw _rand'), ('', 'alias = _rand'), ('', '_rand::')):
            with self.subTest(live=live, data=data):
                output, removed = self.build(live=live, data=data)
                self.assertIn('.globl _rand', output)
                self.assertEqual(removed, [])

    def test_unused_declaration_alone_is_not_proof(self):
        for args in (dict(dead='nop'), dict(symbol='_board', dead='lcall _board'),
                     dict(roots=('_unused',)), dict(live='lcall _unused')):
            with self.subTest(args=args):
                output, removed = self.build(**args)
                self.assertIn('.globl ' + args.get('symbol', '_rand'), output)
                self.assertEqual(removed, [])


if __name__ == '__main__':
    unittest.main()
