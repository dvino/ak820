"""Small host checks. The exact linked C52 comparison is in run.py."""
import hashlib
from pathlib import Path
import tempfile
import unittest

import generate
import link
import measure


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.planes = measure.portable()

    def test_reference(self):
        release = link.load_json(measure.REFERENCE / 'linked-actions.json')
        for name, data in zip(generate.DOMAINS, self.planes, strict=True):
            self.assertEqual(hashlib.sha256(data).hexdigest(),
                             release['tests'][name]['sha256'][-1])

    def test_exact_packed_bits(self):
        joint = bytes(x | y << 1 for x, y in zip(*self.planes, strict=True))
        high, low, packed = generate.classes(joint)
        self.assertEqual((len(set(high)), len(set(low)), len(packed)), (9, 15, 34))
        for code, expected in enumerate(joint):
            cell = high[code >> 8] + low[code & 255]
            self.assertEqual(packed[cell // 4] >> (2 * (cell % 4)) & 3, expected)

    def test_unsupported_rows(self):
        combo, override = self.planes
        for bit, field in ((0, 0x1000), (0, 0x4100), (1, 0x7c53)):
            changed = bytearray(self.planes[bit])
            changed[field] ^= 1
            with self.assertRaises(ValueError):
                generate.ranges((combo, changed) if bit else (changed, override))

    def test_folded_and_separate_instructions_are_identical(self):
        self.assertEqual(generate.generate('folded'), generate.generate('unit'))
        body = generate.standalone(generate.generate('unit')[0])
        self.assertEqual(''.join(body), (link.HERE / generate.UNIT).read_text())
        self.assertEqual([s for s in body if '.area' in s], ['\t.area CSEG (CODE)\n'])
        self.assertFalse(any(s.split()[0] in ('push', 'pop', 'lcall', 'acall') for s in body))

    def test_reject_stale_outline_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'outlining.json'
            path.write_text('{"selected_exact":[]}')
            with self.assertRaisesRegex(ValueError, 'Removed outline calls'):
                link.update_outline(path, {'_ak820_outline_0057': 2})

    def test_damaged_table(self):
        mod = link.short.Module([], {}, {(generate.OUTPUT, '_action_bits'): 10})
        with self.assertRaisesRegex(ValueError, 'Wrong linked table'):
            link.verify_data({generate.MODULE[generate.OUTPUT]: mod}, {10: 1}, {'_action_bits': b'\0'})


if __name__ == '__main__':
    unittest.main()
