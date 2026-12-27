#!/usr/bin/env python3
"""Historical schema diagnosis and current storage transfer checks; offline only."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import pack_ak820 as packer
import ak820_diagnose as diagnostic


def legacy_nvm(stream=b'hello\0' + bytes(15), *, padding=0):
    data = bytearray(10240)
    data[:2] = bytes.fromhex('e6fe')
    data[3] = 1
    data[24:32] = bytes((5, 12, 120, 90, 88, 255, 0, 0))
    data[37:40] = bytes.fromhex('012008')
    for index in range(256):
        struct.pack_into('>H', data, 0x40 + 2 * index, index + 4)
    data[0x240:0x248] = bytes.fromhex('00a900aa00bb00bc')
    data[0x2f1:0x2f3] = (len(stream) + padding).to_bytes(2, 'little')
    data[0x300:0x300 + len(stream)] = stream
    return bytes(data)


class EntropySchemaTest(unittest.TestCase):
    def test_prior_schema_rejected_without_inspecting_or_mutating_data(self):
        for schema in (0x082000, 0x082001, 0x082002, 0x082003):
            source = legacy_nvm()
            with self.subTest(schema=schema), self.assertRaisesRegex(ValueError, 'earlier images is unsupported'):
                packer.migrate_vial_nvm(source, schema, target_build_id=packer.EXTENSION_BUILD_ID)
            self.assertEqual(source, legacy_nvm())

    def test_macro_stream_validation(self):
        self.assertEqual(packer.macro_stream_length(b'hello\0' + bytes(15)), 21)
        for stream in (b'\x01\0' + bytes(16), b'\x01\x04\0\x01' + bytes(16),
                       b'\x80' + bytes(16), b'\x01\x08\x01' + bytes(16), b'A' + bytes(15)):
            with self.subTest(stream=stream), self.assertRaises(ValueError):
                packer.macro_stream_length(stream)

    def test_current_schema_is_copied_byte_exactly(self):
        import ak820_extension_settings as ext
        current = packer.empty_nvm()
        current[37:40] = packer.EXTENSION_BUILD_ID.to_bytes(3, 'little')
        current[ext.SETTINGS_ADDR:ext.SETTINGS_ADDR+52] = ext.settings_record(version=4, default_leader=300)
        current[0x580:0x582] = b'\x52\x25'
        current[0x900] = 0xA5
        result, report = packer.migrate_vial_nvm(current, packer.EXTENSION_BUILD_ID,
                                                  target_build_id=packer.EXTENSION_BUILD_ID)
        self.assertEqual(result, current)
        self.assertEqual(report['mode'], 'byte_exact_nvm_copy')

    def test_diagnostic_uses_the_dump_schema_for_layer_bounds(self):
        self.assertEqual(diagnostic.key_address(5, 15, 7), 0xCD3E)
        with self.assertRaises(ValueError):
            diagnostic.key_address(2, 0, 0, build_id=0x082001)
        rom = bytearray(65536)
        rom[0xc700:0xef00] = legacy_nvm()
        self.assertEqual(diagnostic.analyze(rom, key=(1, 0, 0))['key']['keycode'], 132)


if __name__ == '__main__':
    unittest.main()
