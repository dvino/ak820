"""Offline host validation against the documented generated-action domain.

The expected sets are enumerated from the wire contract, independently of the
Python predicates. Firmware C and 8051 execution require their own tests.
"""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820' / 'util'))
sys.path.insert(0, str(ROOT / 'tools' / 'installer'))
import ak820_extension_settings as extensions
from ak820_device_protocol import DeviceAPI
import settings_backup


def accepted(function, *args, **kwargs):
    try:
        function(*args, **kwargs)
        return True
    except ValueError:
        return False


def original_domain():
    # Unmodified and modifier-wrapped keyboard usages; unwrapped consumers;
    # Caps Word; six-layer LM and TO/MO/DF/TG action encodings.
    values = {0, 0x7c73}
    for modifier in range(32):
        for usage in (*range(4, 0xa5), *range(0xe0, 0xe8)):
            values.add(modifier * 256 + usage)
    values.update(range(0xa8, 0xc3))
    values.update(range(0xcd, 0xe0))
    values.update(range(0x5000, 0x50c0))
    for action in (0x5200, 0x5220, 0x5240, 0x5260):
        values.update(range(action, action + 6))
    return values



def generated_domain():
    values = original_domain()
    for prefix in (*range(16), *range(17, 32)):
        if prefix:
            values.add(prefix * 256)
        values.update(prefix * 256 + k for k in (*range(0xa5, 0xc3), *range(0xcd, 0xe0)))
    for start, count in ((0x7000,17), (0x7014,10), (0x7700,16), (0x7820,14),
                         (0x7c10,6), (0x7c53,5), (0x7c5a,6), (0x7c70,3), (0x7c79,3)):
        values.update(range(start, start + count))
    values.update(range(0x5280, 0x5286))
    values.update(range(0x52a1, 0x52b0))
    values.update(range(0x52b1, 0x52c0))
    values.update(range(0x52c0, 0x52c6))
    values.update(range(0x52e0, 0x52e6))
    values.update(range(0x7011, 0x7014))
    values.update(range(0x7020, 0x7023))
    values.update(range(0x7c50, 0x7c53))
    values.update(range(0x7c18, 0x7c1f))
    values.update(range(0x7800, 0x7807))
    values.update(range(0x7e00, 0x7e03))
    values.update((0x7c16, 0x7c58, 0x7c77, 0x7c78))
    return values

class GeneratedActions(unittest.TestCase):
    def test_encoder_tap_dance_requires_current_controls(self):
        for version in (1, 2, 3, 4):
            image = {'compact_controls_version': version, 'features': ['tap-dance']}
            for code in range(0x5700, 0x5708):
                self.assertEqual(settings_backup.image_keycode_supported(code, image, context='encoder'), version == 4)
                self.assertFalse(settings_backup.image_keycode_supported(code, image, context='macro'))

    def test_all_output_values_and_legacy_domain(self):
        expected = generated_domain()
        self.assertEqual(len(expected), 7333)
        legacy = original_domain() - set(range(0xcd, 0xe0)) - {0} - set(range(0x5000, 0x50c0))
        for base in (0x5200, 0x5220, 0x5240, 0x5260):
            legacy.difference_update(range(base, base + 6))
        for value in range(65536):
            row = struct.pack('<5H', 4, 5, 0, 0, value)
            self.assertEqual(extensions.generated_output_valid(value), value in expected, hex(value))
            self.assertEqual(accepted(DeviceAPI.validate_combo, row, version=2), value in expected, hex(value))
            self.assertEqual(accepted(DeviceAPI.validate_combo, row, version=1), value in legacy, hex(value))
            td = struct.pack('<5H', value, 0, 0, 0, 0)
            self.assertEqual(accepted(extensions.validate_entry, 'tap_dance', td), value in expected, hex(value))

    def test_all_input_values_in_each_position_and_sparse_rows(self):
        for position in range(4):
            for value in range(65536):
                inputs = [0, 0, 0, 0]
                inputs[position] = value
                row = struct.pack('<5H', *inputs, 4)
                self.assertEqual(accepted(DeviceAPI.validate_combo, row, version=2),
                                 value == 0 or 4 <= value <= 0xc2 or 0xcd <= value <= 0xdf,
                                 (position, hex(value)))
        for inputs, valid in (((0, 0, 0, 0), True), ((4, 0, 5, 0), True),
                              ((0, 4, 0, 5), True), ((4, 0, 0, 4), False),
                              ((4, 5, 4, 6), False)):
            for output in (0, 4, 0x5205, 0x5206):
                row = struct.pack('<5H', *inputs, output)
                self.assertEqual(accepted(DeviceAPI.validate_combo, row, version=2),
                                 valid and output in generated_domain(), (inputs, output))

    def test_tap_dance_positions_term_and_backup(self):
        for position in range(4):
            for code in (0, 4, 0xa8, 0xcd, 0xdf, 0x1cd, 0x7c73, 0x5000, 0x50bf, 0x5205,
                         0x5265, 1, 0xa5, 0x50c0, 0x5206, 0x5286):
                fields = [0] * 5
                fields[position] = code
                for term in (0, 32767, 32768, 65535):
                    fields[4] = term
                    row = struct.pack('<5H', *fields)
                    self.assertEqual(accepted(extensions.validate_entry, 'tap_dance', row),
                                     code in generated_domain() and term <= 32767)
        nvm = bytearray(0x1800)
        for row in (struct.pack('<5H', 0, 4, 0, 5, 0x5265), bytes(10)):
            nvm[0x658:0x662] = row
            self.assertEqual(settings_backup.combo_settings(nvm, version=2)['entries_hex'][0], row.hex())
        for row in (struct.pack('<5H', 4, 0, 4, 0, 5), struct.pack('<5H', 4, 5, 0, 0, 0x5206)):
            nvm[0x658:0x662] = row
            with self.assertRaises(ValueError):
                settings_backup.combo_settings(nvm, version=2)
        for row in (bytes(10), struct.pack('<5H', 4, 5, 0, 0, 0x7c73)):
            nvm[0x658:0x662] = DeviceAPI.stored_combo(row, version=1)
            self.assertEqual(settings_backup.combo_settings(nvm, version=1)['entries_hex'][0], row.hex())
        for row in (struct.pack('<5H', 0, 0, 0, 0, 4), struct.pack('<5H', 4, 5, 0, 0, 0x5200),
                    struct.pack('<5H', 4, 5, 6, 0, 4)):
            with self.assertRaises(ValueError):
                DeviceAPI.validate_combo(row, version=1)


if __name__ == '__main__':
    unittest.main()
