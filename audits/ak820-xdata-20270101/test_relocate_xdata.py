import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import relocate_xdata as replay

BASE = Path(os.environ.get('AK820_MAIN', replay.scan.LOCAL / 'profiles/main')).resolve()


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (BASE / 'shortcalls/baseline.ihx').is_file():
            raise unittest.SkipTest('set AK820_MAIN to a prepared main profile')
        binary = Path(os.environ.get('AK820_OPT_BINARY', replay.scan.BINARY)).resolve()
        if not binary.is_file():
            raise unittest.SkipTest('set AK820_OPT_BINARY to the optimizer')
        cls.report = replay.scan.project(BASE, binary)
        cls.source = BASE / 'shortcalls-input'
        cls.modules = replay.short.modules(cls.source, replay.short.ihx_bytes(BASE / 'shortcalls/baseline.ihx'))
        cls.symbols = replay.short.code_symbols(BASE / 'shortcalls/baseline.map')

    def test_real_copy_and_model(self):
        before = replay.short.source_snapshot(self.source)
        with tempfile.TemporaryDirectory(prefix='ak820-replay-test-', dir='/tmp') as tmp:
            dest = Path(tmp) / 'copy'
            expected, labels, changes = replay.prepare(self.source, dest, self.modules, self.symbols,
                                                       report=self.report)
            self.assertEqual(len(changes), 23)
            self.assertEqual(len({(c['module'], c['line']) for c in changes}), 23)
            self.assertEqual(labels['ak820_tapping.asm', '_recent_code'], 2188)
            for name, original in self.modules.items():
                self.assertEqual((dest / name).read_text().splitlines(keepends=True), expected[name].source)
                self.assertEqual(len(original.source), len(expected[name].source))
                for i, row in original.instructions.items():
                    matching = [c for c in changes if (c['module'], c['line']) == (name, i + 1)]
                    self.assertEqual(expected[name].instructions[i].data.hex(), matching[0]['new'] if matching else row.data.hex())
            self.assertEqual(before, replay.short.source_snapshot(self.source))

    def test_rejects_modified_modules(self):
        altered = copy.deepcopy(self.modules)
        altered['ak820_tapping.asm'].source[0] += 'tamper'
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            with self.assertRaisesRegex(ValueError, 'Unauthenticated'):
                replay.prepare(self.source, Path(tmp) / 'copy', altered, self.symbols, report=self.report)
            self.assertFalse((Path(tmp) / 'copy').exists())

    def test_rejects_changed_mapping(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp, patch.dict(replay.MAPPING, {'unexpected.asm': []}):
            with self.assertRaisesRegex(ValueError, 'mapping'):
                replay.prepare(self.source, Path(tmp) / 'copy', self.modules, self.symbols)

    def test_rejects_destination_in_profile(self):
        with self.assertRaisesRegex(ValueError, 'outside input profile'):
            replay.prepare(self.source, BASE / 'forbidden-copy', self.modules, self.symbols)


if __name__ == '__main__':
    unittest.main()
