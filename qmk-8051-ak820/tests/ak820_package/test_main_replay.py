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
import ak820_frozen_order as frozen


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


class ToolchainReplayTests(unittest.TestCase):
    module = 'quantum/send_string/send_string.asm'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.toolchain = root / 'Мой SDCC'
        self.source = root / 'shortcalls-input'
        self.obj = root / 'obj_ajazz_ak820_vial'
        self.raw = self.obj / self.module
        self.raw.parent.mkdir(parents=True)
        self.name = '.build/example/obj_ajazz_ak820_vial/src/default_keyboard.asm'
        assembly = self.source / self.name
        assembly.parent.mkdir(parents=True)
        assembly.write_bytes(b'; keyboard\n')
        self.report = self.source / 'reachability.json'

    def comment(self, toolchain):
        return (f";\t{toolchain}/share/sdcc/include/ctype.h:62: "
                "return ((unsigned char)c >= '0' && (unsigned char)c <= '9');\n").encode()

    def capture(self, code=b'ret\n', comment=None, copies=1):
        if comment is None:
            comment = self.comment(self.toolchain)
        data = b'; SDCC\n' + comment + code
        self.raw.write_bytes(data)
        info = {'path': self.module, 'before_sha256': sha256(data).hexdigest(),
                'after_sha256': sha256(code).hexdigest()}
        folder = compact.HERE.parent / '.build/example'
        report = {'input': str(folder / self.obj.name), 'output': str(folder / 'dce-input'),
                  'input_output_hashes': [info] * copies + [{'path': self.name}]}
        self.report.write_bytes(json.dumps(report).encode())
        return data, self.report.read_bytes()

    def test_only_the_selected_sdcc_prefix_is_portable(self):
        original = self.capture()
        first = frozen.snapshot(self.source, self.toolchain)
        self.assertEqual(original, (self.raw.read_bytes(), self.report.read_bytes()))
        self.toolchain = self.obj.parent / 'runner' / 'sdcc'
        other = self.capture()
        self.assertNotEqual(original[0], other[0])
        self.assertNotEqual(original[1], other[1])
        self.assertEqual(first, frozen.snapshot(self.source, self.toolchain))
        self.assertEqual(other, (self.raw.read_bytes(), self.report.read_bytes()))

    def test_raw_input_and_report_are_both_bound(self):
        original, _ = self.capture()
        first = frozen.snapshot(self.source, self.toolchain)
        self.raw.write_bytes(original + b'nop\n')
        with self.assertRaisesRegex(ValueError, 'original assembly'):
            frozen.snapshot(self.source, self.toolchain)
        # A change in the removed body must remain visible even with a fresh
        # raw hash and no change to the reported output.
        self.capture(comment=self.comment(self.toolchain) + b'nop\n')
        self.assertNotEqual(first, frozen.snapshot(self.source, self.toolchain))
        self.capture()
        report = json.loads(self.report.read_bytes())
        report['input_output_hashes'][0]['after_sha256'] = '0' * 64
        self.report.write_bytes(json.dumps(report).encode())
        self.assertNotEqual(first, frozen.snapshot(self.source, self.toolchain))

    def test_ambiguous_or_unexpected_comment_fails(self):
        comment = self.comment(self.toolchain)
        for value in (b'', comment * 2, b';' + comment, comment.replace(b':62:', b':63:'),
                      comment.replace(b'\n', b'\r\n'), self.comment(self.toolchain / 'other')):
            with self.subTest(value=value):
                self.capture(comment=value)
                with self.assertRaisesRegex(ValueError, 'ctype.h'):
                    frozen.snapshot(self.source, self.toolchain)
        for copies in (0, 2):
            self.capture(copies=copies)
            with self.assertRaisesRegex(ValueError, 'send_string record'):
                frozen.snapshot(self.source, self.toolchain)

    def test_original_must_be_in_this_build(self):
        self.capture()
        other = self.obj.parent / 'external.asm'
        self.raw.rename(other)
        self.raw.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'original assembly'):
            frozen.snapshot(self.source, self.toolchain)


if __name__ == '__main__':
    unittest.main()
