"""The generated path may move. All edited assembly bytes remain bound."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import ak820_compact as compact


class MainReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Path(tmp.name).resolve()

    def generated(self, directory):
        folder = compact.HERE.parent / directory
        obj = 'obj_ajazz_ak820_vial'
        name = f'{directory}/{obj}/src/default_keyboard.asm'
        path = self.tree / name
        path.parent.mkdir(parents=True)
        path.write_bytes(b'; keyboard\n')
        info = {'input': str(folder / obj), 'output': str(folder / 'dce-input')}
        (self.tree / 'reachability.json').write_bytes(json.dumps(info).encode())
        return name

    def test_build_directory_is_a_path_not_an_identifier(self):
        name = self.generated('.build/Мой проект (2)/main')
        self.assertEqual(compact.generated(self.tree), name)
        self.assertEqual(compact.normalize({name: [name]}, name),
                         {compact.GENERATED: [compact.GENERATED]})
        with self.assertRaisesRegex(ValueError, 'duplicate generated'):
            compact.normalize({name: [], compact.GENERATED: []}, name)

    def test_captured_path_must_still_match(self):
        name = self.generated('.build/first/main')
        path = self.tree / name
        new = self.tree / name.replace('first', 'second')
        new.parent.mkdir(parents=True)
        path.rename(new)
        with self.assertRaisesRegex(ValueError, 'captured build directory'):
            compact.generated(self.tree)
        path.write_bytes(new.read_bytes())
        with self.assertRaisesRegex(ValueError, 'Expected one'):
            compact.generated(self.tree)

    def test_edits_preserve_exact_utf8_bytes(self):
        path = self.tree / 'test.asm'
        first = '; Проверка\n'
        old, new = '    nop\n', '    ret\n'
        before, after = [(first + command).encode() for command in (old, new)]
        path.write_bytes(before)
        recipe = {'before': {path.name: sha256(before).hexdigest()},
                  'edits': {path.name: [[1, old, new]]},
                  'after': {path.name: sha256(after).hexdigest()}}
        with patch.object(Path, 'write_text', side_effect=AssertionError('platform newline translation')):
            compact.apply_edits(self.tree, recipe)
        self.assertEqual(path.read_bytes(), after)
        path.write_bytes(before.replace(b'\n', b'\r\n'))
        with self.assertRaisesRegex(ValueError, 'assembly input'):
            compact.apply_edits(self.tree, recipe)


if __name__ == '__main__':
    unittest.main()
