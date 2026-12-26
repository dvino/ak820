"""Exact factory keymap decoding; no firmware build or physical operations."""
import struct
import subprocess
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import ak820_default_keymap as defaults
import pack_ak820 as packer


class DefaultKeymapsTest(unittest.TestCase):
    def test_generator_records_actual_nested_commands_and_failures(self):
        invocations = []
        command = [sys.executable, '-s', '-c', 'import sys; sys.exit(3)']
        with self.assertRaises(subprocess.CalledProcessError):
            defaults.run_compiler(command, invocations)
        self.assertEqual(invocations[0]['argv'], command)
        self.assertEqual(invocations[0]['exit_code'], 3)
        self.assertEqual(invocations[0]['cwd'], str(Path.cwd()))
        self.assertIn('PATH', invocations[0]['environment'])
        good = [sys.executable, '-s', '-c', 'import sys; assert sys.flags.no_user_site == 1; print("ok")']
        result = defaults.run_compiler(good, invocations, stdout=subprocess.PIPE, text=True)
        self.assertEqual(result.stdout, 'ok\n')
        self.assertEqual(invocations[1]['argv'], good)
        self.assertEqual(invocations[1]['exit_code'], 0)

    def fixture(self, words=None):
        # Exercise implicit NO/TRNS and one/two-byte payloads within 255 bytes.
        words = words or ([0, 1, 2, 255, 256, 0xffff, 0, 1] * 16 + [0, 1] * 64)
        raw = struct.pack('<256H', *words)
        classes, payload, offsets = defaults.encode(list(raw), [16, 8, 2, 2, 0, 1])
        symbols = {'_ak820_default_classes': 0x4000,
                   '_ak820_default_payload': 0x4100, '_ak820_default_offsets': 0x4200}
        data = {}
        for name, values in (('classes', classes), ('payload', payload), ('offsets', offsets)):
            data.update(enumerate(values, symbols['_ak820_default_' + name]))
        return data, symbols, raw

    def test_encoder_defaults_preserve_cw_ccw_order_in_native_import(self):
        data, symbols, _ = self.fixture([1] * 256)
        # ENCODER_CCW_CW emits CW first. The compiled and persistent tables
        # differ in endianness only. Use distinct values for both directions.
        symbols['_encoder_map'] = 0x4300
        data.update(enumerate(struct.pack('<4H', 0xA9, 0xAA, 0xBB, 0xBC), 0x4300))
        live = bytearray(65536)
        for slot in packer.PHYSICAL:
            live[0xA100 + 3 * slot:0xA103 + 3 * slot] = bytes([0x20, 0, 4])
            live[0xD200 + 3 * slot:0xD203 + 3 * slot] = b'\xff' * 3
        for slot, usage in ((87, 0xe9), (111, 0xea)):
            live[0xA100 + 3 * slot:0xA103 + 3 * slot] = bytes([0x30, usage, 0])
        for variant, cw, ccw, expected in (
                ('factory', 5, 6, (0xBB, 0xBC)),
                ('patched', None, None, (0xBB, 0xBC)),
                ('patched', 5, None, (5, 0xBC)),
                ('patched', None, 6, (0xBB, 6)),
                ('patched', 5, 6, (5, 6))):
            with self.subTest(variant=variant, cw=cw, ccw=ccw):
                for slot, code in ((87, cw), (111, ccw)):
                    value = b'\xff' * 3 if code is None else bytes([0x20, 0, code])
                    live[0xD200 + 3 * slot:0xD203 + 3 * slot] = value
                with patch.object(packer, 'validate_native', return_value=variant):
                    nvm, _ = packer.migrate(live, data, symbols)
                self.assertEqual(struct.unpack_from('>12H', nvm, packer.ENCODER_ADDR),
                                 (0xA9, 0xAA, *expected) + (1,) * 8)

    def test_exact_tables_in_distinct_bootstrap_and_final_sections(self):
        def table(name, data):
            return name + ':\n.db ' + ','.join(f'#0x{v:02x}' for v in data) + '\n'

        _, _, raw = self.fixture()
        metadata = [16, 8, 2, 2, 0, 1]
        bootstrap = ('.area CONST (CODE)\n' + table('_keymaps', raw)
                     + table('_ak820_default_metadata', metadata))
        tables = defaults.encode(list(raw), metadata)
        final = '.area AK820LOW (CODE)\n' + ''.join(
            table('_ak820_default_' + name, data)
            for name, data in zip(('classes', 'payload', 'offsets'), tables))
        defaults.verify_final(final, bootstrap)
        with self.assertRaisesRegex(ValueError, 'Expected CONST CODE'):
            defaults.verify_final(final, bootstrap.replace('CONST', 'AK820LOW'))
        for wrong in ('CONST (CODE)', 'AK820LOW (XDATA)', 'AK820LOW2 (CODE)'):
            with self.subTest(section=wrong), self.assertRaisesRegex(ValueError, 'Expected AK820LOW CODE'):
                defaults.verify_final(final.replace('AK820LOW (CODE)', wrong), bootstrap)
        with self.assertRaisesRegex(ValueError, 'Final default table differs'):
            defaults.verify_final(final.replace('#0x00', '#0xff', 1), bootstrap)

    def test_compressed_defaults_recover_exact_little_endian_words(self):
        data, symbols, raw = self.fixture()
        self.assertEqual(packer.factory_keymaps(data, symbols), raw)

    def test_payload_free_tables_are_valid(self):
        data, symbols, raw = self.fixture([0, 1] * 128)
        self.assertEqual(packer.factory_keymaps(data, symbols), raw)

    def test_raw_defaults_are_exact_and_cannot_mix_with_compressed_tables(self):
        raw = struct.pack('<256H', *range(256))
        symbols = {'_keymaps': 0x4000}
        data = dict(enumerate(raw, 0x4000))
        self.assertEqual(packer.factory_keymaps(data, symbols), raw)
        for name in ('classes', 'payload', 'offsets'):
            with self.assertRaisesRegex(ValueError, 'Ambiguous'):
                packer.factory_keymaps(data, {**symbols, '_ak820_default_' + name: 0x4200})
        del data[0x4000 + 511]
        with self.assertRaisesRegex(ValueError, 'Missing compiled constant'):
            packer.factory_keymaps(data, symbols)

    def test_incomplete_or_overlapping_tables_and_changed_offsets_fail(self):
        data, symbols, _ = self.fixture()
        for name in symbols:
            partial = dict(symbols)
            del partial[name]
            with self.assertRaisesRegex(ValueError, 'Missing compressed'):
                packer.factory_keymaps(data, partial)
        for name in symbols:
            truncated = dict(data)
            del truncated[symbols[name]]
            with self.assertRaisesRegex(ValueError, 'Missing compiled constant'):
                packer.factory_keymaps(truncated, symbols)
        changed = dict(data)
        changed[symbols['_ak820_default_offsets'] + 1] += 1
        with self.assertRaisesRegex(ValueError, 'Non-contiguous'):
            packer.factory_keymaps(changed, symbols)
        data, symbols, _ = self.fixture([0] * 256)
        # Zero-filled tables make overlap otherwise invisible to the decoder.
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            packer.factory_keymaps(data, {**symbols, '_ak820_default_offsets': 0x4000})

    def test_noncanonical_payload_values_fail(self):
        data, symbols, _ = self.fixture()
        for low, high, position in ((1, None, 0), (1, 0, 2)):
            changed = dict(data)
            payload = symbols['_ak820_default_payload']
            changed[payload + position] = low
            if high is not None:
                changed[payload + position + 1] = high
            with self.assertRaisesRegex(ValueError, 'Non-canonical'):
                packer.factory_keymaps(changed, symbols)

    def test_payload_length_cannot_wrap_byte_offsets(self):
        symbols = {'_ak820_default_classes': 0x4000,
                   '_ak820_default_payload': 0x4100, '_ak820_default_offsets': 0x4300}
        data = dict(enumerate([0xaa] * 64, 0x4000))
        data.update(enumerate([2] * 256, 0x4100))
        data.update(enumerate(range(0, 256, 8), 0x4300))
        with self.assertRaisesRegex(ValueError, 'exceeds byte offsets'):
            packer.factory_keymaps(data, symbols)

    def test_startup_accepts_reserved_staging_layout_and_retains_exact_crt_check(self):
        from startup_fixture import add_startup_fixture
        data, symbols = {}, {}
        add_startup_fixture(data, symbols)
        for start in (0x400, 0x440):
            layout = {**symbols, 's_XSEG': start, 'l_XSEG': 0xa00 - start}
            packer.validate_startup(data, layout)
        for layout in ({**symbols, 's_XSEG': 0x420, 'l_XSEG': 0x5e0},
                       {**symbols, 's_XSEG': 0x440},
                       {**symbols, 'l_PSEG': 1}):
            with self.assertRaisesRegex(ValueError, 'startup XRAM/PSEG'):
                packer.validate_startup(data, layout)
        data[symbols['__mcs51_genXINIT']] ^= 1
        with self.assertRaisesRegex(ValueError, 'Unsupported XINIT'):
            packer.validate_startup(data, {**symbols, 's_XSEG': 0x440, 'l_XSEG': 0x5c0})

    def test_generator_exports_exact_three_tables_for_map_only_packaging(self):
        _, _, raw = self.fixture()
        def table(name, values):
            return '.area CONST (CODE)\n' + name + ':\n' + ''.join(
                '\t.db #0x%02x\n' % value for value in values)
        bootstrap = table('_keymaps', raw) + table('_ak820_default_metadata', [16, 8, 2, 2, 0, 1])
        generated = defaults.generate(bootstrap)
        self.assertNotIn('static', generated)
        for name in ('classes', 'payload', 'offsets'):
            self.assertEqual(generated.count('const uint8_t __code ak820_default_' + name + '[]'), 1)


if __name__ == '__main__':
    unittest.main()
