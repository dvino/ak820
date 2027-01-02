import binascii
import struct
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'util'))
import ak820_extension_settings as ext
import pack_ak820 as pack
import ak820_diagnose as diag


class StorageV4(unittest.TestCase):
    def test_extension_action_domains_exhaustive(self):
        # Stable host domains plus the independently specified firmware delta.
        prefixes = set(range(1, 32)) - {16}
        keyboard = {0} | {h * 256 + k for h in range(32) for k in range(4, 0xa5)}
        modifier = {h * 256 + k for h in range(32) for k in range(0xe0, 0xe8)}
        mouse = set(range(0xa8, 0xc3)) | set(range(0xcd, 0xe0))
        stable_generated = (keyboard | modifier | mouse | {0x7c73} |
                            set(range(0x5000, 0x50c0)) |
                            {v for v in range(0x5200, 0x5280) if v % 32 < 6})
        new_mouse = set(range(0xa5, 0xc3)) | set(range(0xcd, 0xe0))
        generated_delta = (new_mouse | {h * 256 + k for h in prefixes for k in new_mouse | {0}} |
                           set(range(0x7000, 0x7011)) | set(range(0x7014, 0x701e)) |
                           set(range(0x7700, 0x7710)) | set(range(0x7820, 0x782e)) |
                           set(range(0x7c10, 0x7c16)) | set(range(0x7c53, 0x7c58)) |
                           set(range(0x7c5a, 0x7c60)) | set(range(0x7c70, 0x7c73)) |
                           set(range(0x7c79, 0x7c7c)) | set(range(0x5280, 0x5286)) |
                           set(range(0x52a1, 0x52b0)) | set(range(0x52b1, 0x52c0)) |
                           set(range(0x52c0, 0x52c6)) | set(range(0x52e0, 0x52e6)) |
                           set(range(0x7011, 0x7014)) | set(range(0x7020, 0x7023)) | set(range(0x7c50, 0x7c53)) |
                           set(range(0x7800, 0x7807)) | set(range(0x7e00, 0x7e03)) |
                           set(range(0x7c18, 0x7c1f)) | {0x7c16, 0x7c58, 0x7c77, 0x7c78})
        override_delta = {h * 256 + k for h in prefixes | {0} for k in range(0xe0, 0xe8)} | {h * 256 for h in prefixes}
        alt_stable = {0} | {h * 256 + k for h in range(0x50) for k in range(4, 0xa5)}
        alt_expected = alt_stable | {h * 256 + k for h in prefixes | {0} for k in new_mouse}
        self.assertEqual({v for v in range(65536) if ext.generated_output_valid(v)}, stable_generated | generated_delta)
        self.assertEqual({v for v in range(65536) if ext.output_valid(v, False)}, keyboard | override_delta)
        # Independently enumerate the full trigger and replacement fields.
        expected_trigger = {0} | set(range(4, 0xc3)) | set(range(0xcd, 0xe0))
        expected_replacement = keyboard | override_delta | {h * 256 + k for h in prefixes | {0} for k in new_mouse}
        for field, expected in ((0, expected_trigger), (1, expected_replacement)):
            accepted = set()
            for value in range(65536):
                values = [4, 4]
                values[field] = value
                try:
                    ext.validate_entry('key_overrides', struct.pack('<HHHBBBB', *values, 1, 0, 0, 0, 0))
                except ValueError:
                    continue
                accepted.add(value)
            self.assertEqual(accepted, expected)
        for field in (0, 1):
            accepted = set()
            for value in range(65536):
                codes = [0, 0]
                codes[field] = value
                try:
                    ext.validate_alt_repeat(struct.pack('<HHBB', *codes, 0, 0))
                except ValueError:
                    continue
                accepted.add(value)
            self.assertEqual(accepted, alt_expected)

    def test_extension_malformed_boundaries(self):
        for value in (0x1000, 0x10a5, 0x10df, 0x20a5, 0x00c3, 0x00cc, 0x701e, 0x701f, 0x7023, 0x782e, 0x7c7c):
            with self.subTest(value=hex(value)), self.assertRaises(ValueError):
                ext.validate_entry('tap_dance', struct.pack('<5H', value, 0, 0, 0, 0))
        for value in (0x1000, 0x10e0, 0x20e0, 0x00e8):
            with self.subTest(value=hex(value)), self.assertRaises(ValueError):
                ext.validate_entry('key_overrides', struct.pack('<HHHBBBB', 4, value, 1, 0, 0, 0, 0))
        for value in (0x10a5, 0x10df, 0x20a5, 0xc3, 0xcc, 0x50a5):
            for field in (0, 1):
                codes = [0, 0]
                codes[field] = value
                with self.subTest(value=hex(value), field=field), self.assertRaises(ValueError):
                    ext.validate_alt_repeat(struct.pack('<HHBB', *codes, 0, 0))

    def test_record_roundtrip_and_wire_width(self):
        raw = ext.settings_record(version=4, default_leader=300)
        self.assertEqual(len(raw), 52)
        self.assertEqual(raw[:5], b'QS\x04\x2d\xff')
        self.assertEqual(int.from_bytes(raw[18:20], 'little'), 5000)
        self.assertEqual(int.from_bytes(raw[50:], 'little'), binascii.crc_hqx(raw[:50], 0xffff))
        values = ext.decode_settings(raw, version=4)
        values.update({'22': 1, '23': 1, 'ak820_22': 0, 'ak820_23': 517, '21': 1023})
        self.assertEqual(ext.decode_settings(ext.settings_record(values, version=4)), values)
        self.assertEqual(ext.field_value('21', 1023, version=4), b'\xff\x03\x00\x00')
        self.assertEqual(ext.setting_prefix('22', 4), 0xfe)
        self.assertEqual(ext.setting_prefix('ak820_22', 4), 0xfd)

    def test_invalid_bits_reserved_crc_and_bounds(self):
        raw = ext.settings_record(version=4, default_leader=300)
        for offset, bit in ((24, 0x10), (31, 1), (50, 1)):
            broken = bytearray(raw)
            broken[offset] ^= bit
            if offset != 50:
                broken[50:] = binascii.crc_hqx(broken[:50], 0xffff).to_bytes(2, 'little')
            with self.assertRaises(ValueError):
                ext.decode_settings(bytes(broken))
        for key, value in (('21', 1024), ('5', 51), ('22', 2), ('9', 10001)):
            with self.assertRaises(ValueError):
                ext.field_value(key, value, version=4)
        with self.assertRaises(ValueError):
            ext.decode_settings(ext.settings_record(version=3, default_leader=300), version=4)

    def test_slots_and_alt_repeat(self):
        self.assertEqual([ext.slot_offset('tap_dance', i) for i in range(8)],
                         [0x6c4,0x6ce,0x6d8,0x6e2,0x6ec,0x6f6,0x700,0x70a])
        self.assertEqual([ext.slot_offset('key_overrides', i) for i in range(8)],
                         [0x718,0x722,0x72c,0x736,0x740,0x74a,0x754,0x75e])
        for kind in ('tap_dance', 'key_overrides'):
            for i in range(8):
                start = ext.slot_offset(kind, i)
                self.assertEqual(start // 64, (start + 9) // 64)
        self.assertLessEqual(ext.slot_offset('tap_dance', 7) + 10, ext.slot_offset('key_overrides', 0))
        self.assertLessEqual(ext.slot_offset('key_overrides', 7) + 10, ext.SETTINGS_ADDR)
        ext.validate_entry('key_overrides', struct.pack('<HHHBBBB', 0, 0, 0xffff, 0, 0, 0, 0))
        with self.assertRaises(ValueError):
            ext.validate_entry('key_overrides', struct.pack('<HHHBBBB', 4, 4, 0, 0, 0, 0, 0x40))
        for key, alt, flags in ((0x7c00, 4, 0), (4, 0x7c03, 0), (4, 5, 0x10)):
            with self.assertRaises(ValueError):
                ext.validate_alt_repeat(struct.pack('<HHBB', key, alt, 0, flags))

    def test_diagnostic_detects_old_and_new_seams(self):
        for schema, start in ((0x082001, 0xc700), (0x082002, 0xc700),
                              (0x082003, 0xc700), (0x082004, 0xd700)):
            rom = bytearray(65536)
            rom[start:start+2] = b'\xe6\xfe'
            rom[start+37:start+40] = schema.to_bytes(3, 'little')
            rom[start+0x40:start+0x42] = b'\x00\x04'
            report = diag.analyze(bytes(rom), key=(0, 0, 0), target_build_id=schema)
            self.assertEqual((report['nvm_start'], report['key']['code_address']),
                             (start, start+0x40))
            if start == 0xc700:
                with self.assertRaises(ValueError):
                    diag.analyze(bytes(rom), expected=b'old', target_build_id=schema)
        rom[0xc700:0xc702] = b'\xe6\xfe'
        rom[0xc725:0xc728] = (0x082003).to_bytes(3, 'little')
        with self.assertRaises(ValueError):
            diag.analyze(bytes(rom), target_build_id=0x082004)

    def test_old_schema_payload_cannot_verify_at_current_seam(self):
        # Construct the formerly accepted synthetic combination: an old ID
        # with code and configuration digests computed at the new seam.
        for schema in (0x082001, 0x082002, 0x082003):
            with self.subTest(schema=hex(schema)):
                nvm = pack.empty_nvm()
                nvm[37:40] = schema.to_bytes(3, 'little')
                payload = bytearray(pack.APP_END - pack.APP_START)
                payload[pack.NVM_START-pack.APP_START:pack.NVM_END-pack.APP_START] = nvm
                manifest = pack.MANIFEST_START - pack.APP_START
                payload[manifest:manifest+16] = pack.MAGIC + b'\x01\x01\x00\x00' + schema.to_bytes(4, 'little')
                payload[manifest+16:manifest+48] = bytes.fromhex(pack.digest(payload[:pack.CODE_END-pack.APP_START]))
                payload[manifest+48:manifest+64] = bytes.fromhex(pack.digest(nvm))[:16]
                for legacy in (False, True):
                    with self.assertRaisesRegex(ValueError, 'earlier image schemas'):
                        pack.verify_payload(payload, target_build_id=schema, allow_legacy=legacy)
                with self.assertRaises(ValueError):
                    pack.verify_payload(payload, target_build_id=ext.SCHEMA, allow_legacy=True)
                with self.assertRaisesRegex(ValueError, 'earlier image schemas'):
                    pack.pack({}, {}, b'', nvm, True, target_build_id=schema)

    def test_fresh_layout_enables_oneshot_and_exact_copy_preserves_disable(self):
        with patch.object(pack, '_target_leader', return_value=300):
            data, _ = pack.initial_nvm_for_target(pack.empty_nvm(), target_build_id=ext.SCHEMA,
                                                  code=None, map_bytes=None)
        self.assertEqual(pack.empty_nvm()[3], 1)
        self.assertEqual(data[3:6], bytes((1, 0, 0x14)))
        for index in range(8):
            start = ext.slot_offset('tap_dance', index)
            self.assertEqual(data[start:start+10], bytes(8) + b'\xc8\x00')
        disabled = bytearray(data)
        disabled[5] &= ~4
        copied, _ = pack.migrate_vial_nvm(disabled, ext.SCHEMA, target_build_id=ext.SCHEMA)
        self.assertEqual(copied, disabled)

    def test_nvm_layout_and_old_transfer_blocked(self):
        self.assertEqual((pack.CODE_END, pack.NVM_START, pack.NVM_END, pack.MACRO_SIZE),
                         (0xd700, 0xd700, 0xef00, 4096))
        nvm = pack.empty_nvm()
        with self.assertRaises(ValueError):
            pack.migrate_vial_nvm(nvm, pack.BUILD_ID, target_build_id=pack.EXTENSION_BUILD_ID)
        nvm[37:40] = ext.SCHEMA.to_bytes(3, 'little')
        nvm[ext.SETTINGS_ADDR:ext.SETTINGS_ADDR+52] = ext.settings_record(version=4, default_leader=300)
        pack.validate_image_nvm(nvm, ext.SCHEMA)
        value = ext.from_nvm(nvm)
        ext.validate_json(value)
        self.assertEqual(len(value['alt_repeat_keys']), 8)
        nvm[pack.MACRO_BUSY_ADDR+1:pack.MACRO_BUSY_ADDR+3] = (4097).to_bytes(2, 'little')
        with self.assertRaises(ValueError):
            pack.validate_nvm(nvm, ext.SCHEMA)


if __name__ == '__main__':
    unittest.main()
