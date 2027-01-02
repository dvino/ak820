"""Negative tests of unlisted code and saved results. No firmware build required."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import entry_guard as guard
import run_layout as layout


class EntryGuard(unittest.TestCase):
    def setUp(self):
        self.rows = guard.startup_rows(0xd200)
        self.data = {pc+i: byte for pc, raw in self.rows.items() for i, byte in enumerate(raw)}
        self.stack = dict(roots={name: dict(bound=2, unresolved=[], reachable=[0x3040])
                                 for name in guard.ROOTS},
                          proved_rom_pointer_thunks={}, proved_guarded_rom_callbacks={})
        self.boot = dict(reachable=list(self.rows) + [0x3040])
        self.labels = {'___sdcc_external_startup': 0xd200}

    def check(self):
        return guard.validate_paths(self.stack, self.boot, {0x3040, 0x5010},
                                    self.data, self.labels, {0x5010})

    def test_exact_boot_only(self):
        self.assertEqual(len(self.check()['unlisted_startup']), 31)

    def test_modified_startup_target(self):
        self.data[0x3079] = 0x50
        with self.assertRaisesRegex(ValueError, 'startup instruction'):
            self.check()

    def test_other_boot_instruction(self):
        self.boot['reachable'].append(0xd204)
        with self.assertRaisesRegex(ValueError, 'unlisted startup'):
            self.check()

    def test_side_entry_from_startup(self):
        self.boot['reachable'].append(0x5010)
        with self.assertRaisesRegex(ValueError, 'Startup enters'):
            self.check()

    def test_missing_runtime_row(self):
        self.stack['roots']['_main']['reachable'].append(0x6543)
        with self.assertRaisesRegex(ValueError, 'Unlisted instruction'):
            self.check()

    def test_unresolved_or_unchecked_return(self):
        self.stack['proved_rom_pointer_thunks'] = {0x3400: 0x5010}
        with self.assertRaisesRegex(ValueError, 'Indirect return'):
            self.check()
        self.stack['proved_rom_pointer_thunks'] = {}
        self.stack['roots']['_main']['unresolved'].append('unknown')
        with self.assertRaisesRegex(ValueError, 'Incomplete runtime'):
            self.check()

    def test_interrupt_entry(self):
        self.stack['roots']['_ak820_led_irq']['reachable'].append(0x5010)
        with self.assertRaisesRegex(ValueError, 'Interrupt enters'):
            self.check()


class Reports(unittest.TestCase):
    def test_existing_directory_untouched(self):
        with TemporaryDirectory() as name:
            path = Path(name)
            (path / 'scan.json').write_bytes(b'old run')
            with self.assertRaises(FileExistsError):
                layout.compare(path / 'main', path / 'selection', path, False)
            self.assertEqual(list(path.iterdir()), [path / 'scan.json'])
            self.assertEqual((path / 'scan.json').read_bytes(), b'old run')

    def test_final_save_rechecks_trace_and_regression(self):
        with TemporaryDirectory() as name:
            path = Path(name)
            trial = path / 'combined'
            trial.mkdir()
            (path / 'repeat').mkdir()
            (path / 'trace-combined').mkdir()
            image = trial / layout.IMAGE
            image.write_bytes(b'code')
            (path / 'repeat' / layout.IMAGE).write_bytes(image.read_bytes())
            scan = path / 'scan.json'
            scan.write_bytes(b'{}')
            (path / 'relocation.json').write_bytes(scan.read_bytes())
            trace = path / 'trace-combined/results.json'
            trace.write_bytes(b'{"summary":{"passed":true}}')
            regression = trial / 'keyboard.json'
            regression.write_bytes(b'{}')
            parent = path / 'parent'
            parent.mkdir()
            prior = parent / 'keyboard.json'
            prior.write_bytes(b'control')
            row = dict(ihx=layout.sha(image), witnesses={})
            tested = dict(row, xdata_trace=dict(passed=True), xdata_trace_sha256=layout.sha(trace))
            result = dict(variants={'combined': tested}, repeat=row, selected='combined',
                          full_profile=True, regression_sha256={'keyboard.json': layout.sha(regression)},
                          control_regression_sha256={'keyboard.json': layout.sha(prior)},
                          scan_sha256=layout.sha(scan), relocation_sha256=layout.sha(scan))
            layout.verify_results(path, result, parent)
            for artifact in (trace, regression, prior):
                original = artifact.read_bytes()
                artifact.write_bytes(original + b' ')
                with self.assertRaisesRegex(ValueError, 'Artifact differs'):
                    layout.verify_results(path, result, parent)
                artifact.write_bytes(original)

    def test_check_files_refuses_path_escape(self):
        with TemporaryDirectory() as name:
            with self.assertRaisesRegex(ValueError, 'Artifact differs'):
                layout.check_files(Path(name), {'../elsewhere': 'bad'})


if __name__ == '__main__':
    unittest.main()
