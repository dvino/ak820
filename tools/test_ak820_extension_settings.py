"""Offline settings codec and protocol regression tests."""
import json
import struct
import sys
from pathlib import Path
import unittest
import tempfile
from unittest.mock import Mock, patch
import ak820_device_protocol as protocol
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qmk-8051-ak820/util'))
import ak820_extension_settings as e
import pack_ak820 as p

def fixture(version=4, leader=517):
    nvm = p.empty_nvm()
    if version == 4:
        nvm[3], nvm[5] = 1, 0x14
    nvm[37:40] = e.SCHEMA.to_bytes(3, 'little')
    start = e.SETTINGS_ADDR if version == 4 else 0x6a8
    record = e.settings_record(version=version, default_leader=leader)
    nvm[start:start+len(record)] = record
    return nvm

class Extensions(unittest.TestCase):
    def test_v4_fields_widths_limits_and_reserved_bytes(self):
        keys = set(e.V4_FIELDS) | set(e.V4_BITS)
        self.assertEqual(keys, {str(i) for i in range(1, 28) if i != 8} | {'ak820_22', 'ak820_23'})
        record = e.settings_record(version=4, default_leader=517)
        self.assertEqual(record[:5], b'QS\x04\x2d\xff')
        values = e.decode_settings(record, version=4)
        self.assertEqual((values['6'], values['3'], values['ak820_23']), (5000, 0, 517))
        for key in keys:
            if key in e.V4_BITS:
                low, high, width = 0, 1, 1
            else:
                _, width, low, high, _ = e.V4_FIELDS[key]
                if key == '21': width = 4
            for value in (low, high):
                updated = dict(values); updated[key] = value
                self.assertEqual(len(e.field_value(key, value, version=4)), width)
                self.assertEqual(e.decode_settings(e.settings_record(updated, version=4), version=4), updated)
            for value in (low - 1, high + 1, True):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    e.field_value(key, value, version=4)
        for offset, mask in ((24, 0x10), (31, 1)):
            bad = bytearray(record); bad[offset] |= mask
            import binascii
            bad[50:52] = binascii.crc_hqx(bad[:50], 0xffff).to_bytes(2, 'little')
            with self.assertRaises(ValueError): e.decode_settings(bytes(bad), version=4)
        for version in (1, 2, 3):
            with self.assertRaises(ValueError): e.decode_settings(e.settings_record(version=version, default_leader=517), version=4)

    def test_alt_repeat_validator_boundaries(self):
        for code in (0, 4, 0xa5, 0x1fdf, 0x4fa4):
            e.validate_alt_repeat(struct.pack('<HHBB', code, code, 255, 15))
        for code in (1, 0xc3, 0x10a5, 0x20a5, 0x5004, 0x7c73):
            with self.assertRaises(ValueError): e.validate_alt_repeat(struct.pack('<HHBB', code, 0, 0, 0))
        with self.assertRaises(ValueError): e.validate_alt_repeat(struct.pack('<HHBB', 4, 0, 0, 16))

    def test_v3_default_and_blank(self):
        raw = e.settings_record(version=3, default_leader=517)
        self.assertEqual(raw[16], 0)
        self.assertEqual(e.decode_settings(raw)['3'], 0)
        for blank in (bytes(24), b'\xff' * 24):
            self.assertEqual(e.decode_settings(blank, version=3, default_leader=517)['3'], 0)
        self.assertEqual(e.decode_settings(e.settings_record(version=2))['3'], 1)

    def test_saved_flags_and_invalid_mask(self):
        defaults = e.decode_settings(e.settings_record(version=3, default_leader=517))
        for flags in (0, 1, 2, 5, 9, 17, 29, 127):
            saved = dict(defaults, **{'3': flags})
            self.assertEqual(e.decode_settings(e.settings_record(saved, version=3)), saved)
        with self.assertRaises(ValueError):
            e.settings_record(dict(defaults, **{'3': 128}), version=3)

    def test_v3_limits_and_legacy_limits(self):
        limits = {1: (0, 15), 2: (0, 10000), 3: (0, 127), 4: (0, 1000),
                  6: (0, 60000), 7: (0, 10000), 18: (0, 1000),
                  19: (0, 1000), 22: (0, 1), 23: (1, 1000)}
        for qsid, (low, high) in limits.items():
            for value in (low, high):
                e.field_value(qsid, value, version=3)
            for value in (low - 1, high + 1):
                with self.assertRaises(ValueError):
                    e.field_value(qsid, value, version=3)
        for qsid, value in ((2, 0), (3, 2), (7, 1001), (18, 101)):
            with self.assertRaises(ValueError):
                e.field_value(qsid, value, version=2)

    def test_v3_wire_routes_and_rejects_cross_namespace(self):
        nvm, _ = (bytes(fixture(3)), None)
        payload = bytearray(p.APP_END-p.APP_START)
        payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
        with tempfile.TemporaryDirectory() as directory:
            raw = Mock()
            raw.raw.side_effect = lambda packet: b'\0' + (b'\x01' if packet[1] == 10 else packet[1:]) + bytes(30 if packet[1] == 10 else 0)
            api = protocol.DeviceAPI({'payload': bytes(payload), 'settings_record_version': 3}, Path(directory), lambda: raw, allow_writes=True, verification=())
            try:
                for command, qsid in ((254, 22), (254, 23), (253, 3)):
                    for sub in (10, 11):
                        with self.assertRaises(ValueError):
                            api._validate_request(api.packet(command, sub, qsid, 0))
                for packet in (api.packet(253, 9), api.packet(253, 12), api.packet(253, 10, 22, 1),
                               api.packet(253, 11, 22, 0, 0, 1), api.packet(254, 10, 3, 1)):
                    with self.assertRaises(ValueError):
                        api._validate_request(packet)
                raw.raw.assert_not_called()
                for qsid, command in ((3, 254), (22, 253), (23, 253)):
                    self.assertEqual(api.get_setting(qsid), 1)
                    self.assertEqual(raw.raw.call_args.args[0][:4], bytes((command, 10, qsid, 0)))
            finally:
                api.close()

    def test_v3_unchanged_control_setter_routes_only_language(self):
        nvm, _ = (bytes(fixture(3)), None)
        payload = bytearray(p.APP_END-p.APP_START)
        payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
        binding = {'payload': bytes(payload), 'settings_record_version': 3,
                   'leader_default': {'format': 'ak820-leader-default-1', 'milliseconds': 517}}
        with tempfile.TemporaryDirectory() as directory:
            raw = Mock()
            raw.raw.side_effect = lambda packet: b'\0' + packet[1:]
            api = protocol.DeviceAPI(binding, Path(directory), lambda: raw, allow_writes=True, verification=())
            try:
                api._require_writes = Mock()
                api.read_nvm = Mock(return_value=nvm)
                api.status = Mock()
                api.get_setting = Mock(side_effect=lambda qsid: {3: 0, 22: 1}[qsid])
                self.assertTrue(api.set_setting(3, 0))
                raw.raw.assert_not_called()
                self.assertTrue(api.set_setting(22, 1))
                raw.raw.assert_called_once_with(api.packet(253, 11, 22, 0, 1))
            finally:
                api.close()

    def test_settings_crc_and_reserved(self):
        raw = e.settings_record()
        self.assertEqual(e.decode_settings(raw)['7'], 200)
        self.assertEqual(e.decode_settings(bytes(24)), e.decode_settings(raw))
        for i in range(24):
            bad = bytearray(raw); bad[i] ^= 1
            with self.assertRaises(ValueError): e.decode_settings(bytes(bad))

    def test_current_defaults_preserve_saved_english_and_use_exact_leader(self):
        for timeout in (1, 517, 1000):
            with self.subTest(timeout=timeout):
                saved = e.decode_settings(e.settings_record(version=3, default_leader=timeout))
                self.assertEqual((saved['22'], saved['23']), (1, timeout))
                saved['22'] = 0
                self.assertEqual(e.decode_settings(e.settings_record(saved, version=3)), saved)
        self.assertEqual(e.decode_settings(e.settings_record(version=2))['22'], 0)

    def test_current_extension_rejects_migration(self):
        nvm = p.empty_nvm()
        with self.assertRaisesRegex(ValueError, 'unsupported'):
            p.migrate_vial_nvm(nvm, p.BUILD_ID, target_build_id=e.SCHEMA, default_leader=713)

    def test_current_image_rejects_old_records(self):
        for version in (1, 2, 3):
            nvm = fixture(4)
            nvm[e.SETTINGS_ADDR:e.SETTINGS_ADDR+52] = e.settings_record(version=version, default_leader=517) + bytes(28)
            with self.subTest(version=version), self.assertRaises(ValueError):
                p.validate_image_nvm(nvm, e.SCHEMA)
        nvm = fixture(4)
        self.assertEqual(p.validate_image_nvm(nvm, e.SCHEMA)['build_id'], e.SCHEMA)

    def test_offline_codec_defaults_follow_target_version(self):
        for record in (bytes(24), b'\xff'*24, e.settings_record(version=1)):
            values = e.decode_settings(record, version=3, default_leader=517)
            self.assertEqual((values['22'], values['23']), (1, 517))
        for mode in (0, 1):
            values = e.decode_settings(e.settings_record(version=2))
            values['22'] = mode
            decoded = e.decode_settings(e.settings_record(values, version=2), version=3, default_leader=713)
            self.assertEqual((decoded['22'], decoded['23']), (mode, 713))

    def test_current_payload_rejects_rehashed_old_settings_records(self):
        image = bytearray(p.APP_END - p.APP_START)
        offset = p.MANIFEST_START - p.APP_START
        image[offset:offset+16] = p.MAGIC + bytes((1, 0, 0, 0)) + e.SCHEMA.to_bytes(4, 'little')
        image[offset+16:offset+48] = bytes.fromhex(p.digest(image[:p.CODE_END-p.APP_START]))
        for version in (1, 2, 3):
            nvm = fixture(4)
            nvm[e.SETTINGS_ADDR:e.SETTINGS_ADDR+52] = e.settings_record(version=version, default_leader=713) + bytes(28)
            image[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
            image[-16:] = bytes.fromhex(p.digest(nvm))[:16]
            with self.subTest(version=version), self.assertRaises(ValueError):
                p.verify_payload(bytes(image), target_build_id=e.SCHEMA)

    def test_entries(self):
        for kind in ('tap_dance','key_overrides'):

            for i in range(8):
                start = e.slot_offset(kind, i)
                self.assertEqual(start // 64, (start + 9) // 64)
        e.validate_entry('tap_dance', struct.pack('<5H', 4, 0x104, 0, 0, 32767))
        for raw in (struct.pack('<5H', 1,0,0,0,0), struct.pack('<5H',4,0,0,0,32768)):
            with self.assertRaises(ValueError): e.validate_entry('tap_dance', raw)
        e.validate_entry('key_overrides', struct.pack('<HHHBBBB',4,5,63,1,0,0,1))
        with self.assertRaises(ValueError): e.validate_entry('key_overrides', struct.pack('<HHHBBBB',4,5,63,1,0,0,65))

    def test_v4_header_preferences_validation_and_record_separation(self):
        nvm = fixture(4)
        record = bytes(nvm[e.SETTINGS_ADDR:e.SETTINGS_ADDR+52])
        for mask in (1, 2, 4, 8, 16, 32):
            for enabled in (0, 1):
                nvm[3] = mask
                nvm[5] = 0x10 | (enabled << 2)
                values = e.from_nvm(nvm, version=4)['qmk_settings']
                self.assertEqual((values['ak820_24'], values['ak820_25']), (mask, enabled))
                self.assertEqual(bytes(nvm[e.SETTINGS_ADDR:e.SETTINGS_ADDR+52]), record)
        for mask in (0, 3, 64, 255):
            nvm[3] = mask
            with self.assertRaises(ValueError):
                e.from_nvm(nvm, version=4)
        for key, value in (('ak820_24', True), ('ak820_25', 2)):
            with self.assertRaises(ValueError): e.field_value(key, value, version=4)

    def test_v4_json_and_legacy_separation(self):
        nvm = fixture(4, 300)
        value = e.from_nvm(nvm, version=4)
        self.assertEqual(e.loads(json.dumps(value)), value)
        with self.assertRaises(ValueError): e.from_nvm(nvm, version=3)
        with self.assertRaises(ValueError): e.loads('{"version":1,"version":1}')
        for keys in (e.V4_HEADER, e.V4_HEADER[:1], e.V4_HEADER[1:]):
            incomplete = {k: v for k, v in value['qmk_settings'].items() if k not in keys}
            with self.assertRaisesRegex(ValueError, 'Missing header setting'):
                e.validate_json({**value, 'qmk_settings': incomplete})
        del value['qmk_settings']['1']
        with self.assertRaises(ValueError): e.validate_json(value)

class ProtocolFailure(unittest.TestCase):
    def test_extension_readback_failure_stops_without_retry(self):
        nvm,_ = (fixture(4, 300), None)
        payload = bytearray(p.APP_END-p.APP_START)
        payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
        raw = Mock()
        raw.raw.side_effect = lambda packet: b'\0' + packet[1:]
        with tempfile.TemporaryDirectory() as directory:
            api = protocol.DeviceAPI({'payload': bytes(payload)}, Path(directory), lambda: raw, allow_writes=True, verification=())
            try:
                api.read_nvm = Mock(return_value=nvm)
                api.status = Mock()
                api.get_extension = Mock(return_value=bytes(10))
                with self.assertRaisesRegex(ValueError, 'readback differs'):
                    api.set_extension('tap_dance',0,struct.pack('<5H',4,0,0,0,0))
                self.assertEqual(raw.raw.call_count,1)
                self.assertEqual(api.read_nvm.call_count,1)
            finally:
                api.close()

    def test_modeled_classic_reset_preserves_private_language_and_leader(self):
        expected, _ = (bytes(fixture(3)), None)
        before = bytearray(expected)
        saved = e.decode_settings(expected[0x6A8:0x6C0])
        saved.update({'3': 7, '22': 0, '23': 713})
        before[0x6A8:0x6C0] = e.settings_record(saved, version=3)
        after = bytearray(expected)
        saved['3'] = 0
        after[0x6A8:0x6C0] = e.settings_record(saved, version=3)
        payload = bytearray(p.APP_END - p.APP_START)
        payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = expected
        binding = {'payload': bytes(payload), 'nvm_schema': e.SCHEMA, 'settings_record_version': 3,
                   'leader_default': {'format': 'ak820-leader-default-1', 'milliseconds': 517}}
        with tempfile.TemporaryDirectory() as directory:
            raw = Mock()
            raw.raw.side_effect = lambda packet: b'\0' + packet[1:]
            api = protocol.DeviceAPI(binding, Path(directory), lambda: raw, allow_writes=True, verification=())
            try:
                api.read_nvm = Mock(side_effect=[bytes(before), bytes(after)])
                api.status = Mock()
                api.settings_query = Mock(side_effect=[[3], []])
                api.get_setting = Mock(return_value=0)
                self.assertTrue(api.reset_settings())
                raw.raw.assert_called_once_with(api.packet(254, 12))
                self.assertEqual(api.read_nvm.call_count, 2)
            finally:
                api.close()

    def test_v4_reset_preserves_private_fields_and_paginates(self):
        expected = bytes(fixture(4))
        before = bytearray(expected)
        saved = e.decode_settings(expected[0x780:0x7b4], version=4)
        saved.update({'3': 7, '22': 1, 'ak820_22': 0, 'ak820_23': 713})
        before[0x780:0x7b4] = e.settings_record(saved, version=4)
        saved.update({'3': 0, '22': 0})
        after = bytearray(expected)
        after[0x780:0x7b4] = e.settings_record(saved, version=4)
        payload = bytearray(p.APP_END - p.APP_START)
        payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = expected
        binding = {'payload': bytes(payload), 'settings_record_version': 4,
                   'leader_default': {'format': 'ak820-leader-default-1', 'milliseconds': 517}}
        ids = [i for i in range(1, 28) if i != 8]
        with tempfile.TemporaryDirectory() as directory:
            raw = Mock(); raw.raw.side_effect = lambda packet: b'\0' + packet[1:]
            api = protocol.DeviceAPI(binding, Path(directory), lambda: raw, allow_writes=True, verification=())
            try:
                api.read_nvm = Mock(side_effect=[bytes(before), bytes(after)])
                api.status = Mock()
                api.settings_query = Mock(side_effect=[ids[:16], ids[16:], []])
                api.get_setting = Mock(side_effect=lambda qsid: saved[str(qsid)])
                self.assertTrue(api.reset_settings())
                self.assertEqual(api.get_setting.call_count, 26)
                raw.raw.assert_called_once_with(api.packet(254, 12))
            finally:
                api.close()

    def test_blank_settings_noop_preserves_raw_record(self):
        nvm,_=(fixture(4, 300), None)
        for blank in (bytes(24),b'\xff'*24):
            before=bytearray(nvm);before[0x6A8:0x6C0]=blank;before=bytes(before)
            payload=bytearray(p.APP_END-p.APP_START)
            payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START]=before
            with tempfile.TemporaryDirectory() as directory:
                raw=Mock()
                raw.raw.side_effect=lambda packet:b'\0'+packet[1:]
                api=protocol.DeviceAPI({'payload':bytes(payload)},Path(directory),lambda:raw,allow_writes=True,verification=())
                try:
                    api.read_nvm=Mock(return_value=before)
                    api.status=Mock()
                    api.get_setting=Mock(side_effect=lambda qsid:e.FIELDS[qsid][4])
                    api.settings_query=Mock(side_effect=[[1,2,7,18,19], []])
                    self.assertTrue(api.set_setting(2,40))
                    self.assertTrue(api.reset_settings())
                    raw.raw.assert_called_once_with(api.packet(254,12))
                finally:api.close()

    def test_widths_rejected_before_transport(self):
        with tempfile.TemporaryDirectory() as directory:
            raw=Mock()
            api=protocol.DeviceAPI({},Path(directory),lambda:raw,allow_writes=True,verification=())
            try:
                for qsid,value in ((1,16),(2,0),(7,1001),(18,101),(4,True)):
                    with self.assertRaises(ValueError): api.set_setting(qsid,value)
                raw.raw.assert_not_called()
            finally: api.close()

if __name__ == '__main__': unittest.main()
