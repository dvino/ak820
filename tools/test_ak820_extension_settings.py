"""Offline schema03 codec and migration regression tests."""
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

class Extensions(unittest.TestCase):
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
        nvm, _ = p.migrate_vial_nvm(p.empty_nvm(), p.BUILD_ID, target_build_id=e.SCHEMA, default_leader=517)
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
        nvm, _ = p.migrate_vial_nvm(p.empty_nvm(), p.BUILD_ID, target_build_id=e.SCHEMA, default_leader=517)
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

    def test_current_extension_initialization_requires_the_linked_marker(self):
        nvm = p.empty_nvm()
        marker = b'AKL\x01' + (713).to_bytes(2, 'little')
        code = {0x3100 + i: v for i, v in enumerate(marker)}
        line = b'C: 00003100 _ak820_leader_default_marker settings\n'
        with self.assertRaisesRegex(ValueError, 'Leader default'):
            p.migrate_vial_nvm(nvm, p.BUILD_ID, target_build_id=e.SCHEMA)
        for text in (b'', line + line, line.replace(b'3100', b'3101')):
            with self.subTest(map_bytes=text), self.assertRaises(ValueError):
                p.nvm_for_target(nvm, p.BUILD_ID, target_build_id=e.SCHEMA, code=code, map_bytes=text)
        data, _ = p.nvm_for_target(nvm, p.BUILD_ID, target_build_id=e.SCHEMA, code=code, map_bytes=line)
        self.assertEqual(data[0x6A8:0x6C0], e.settings_record(version=3, default_leader=713))
        self.assertEqual(data[0x6A8+17], 1)
        self.assertEqual(int.from_bytes(data[0x6A8+20:0x6A8+22], 'little'), 713)

    def test_current_image_rejects_erased_and_old_records_and_preserves_saved_v3(self):
        marker = b'AKL\x01' + (517).to_bytes(2, 'little')
        kwargs = dict(target_build_id=e.SCHEMA, code={0x3100+i: v for i, v in enumerate(marker)},
                      map_bytes=b'C: 00003100 _ak820_leader_default_marker settings\n')
        nvm = bytearray(p.nvm_for_target(p.empty_nvm(), p.BUILD_ID, **kwargs)[0])
        for record in (bytes(24), b'\xff'*24, e.settings_record(version=1), e.settings_record(version=2)):
            nvm[0x6A8:0x6C0] = record
            with self.subTest(version=record[2]):
                with self.assertRaisesRegex(ValueError, 'v3 settings'):
                    p.nvm_for_target(bytes(nvm), e.SCHEMA, **kwargs)
                if record[2] in (0, 255):
                    self.assertEqual(p.validate_image_nvm(nvm, e.SCHEMA, allow_blank=True)['build_id'], e.SCHEMA)
                else:
                    with self.assertRaisesRegex(ValueError, 'v3 settings'):
                        p.validate_image_nvm(nvm, e.SCHEMA, allow_blank=True)
        values = e.decode_settings(e.settings_record(version=3, default_leader=713))
        values['22'] = 0
        nvm[0x6A8:0x6C0] = e.settings_record(values, version=3)
        self.assertEqual(p.nvm_for_target(bytes(nvm), e.SCHEMA, **kwargs)[0], bytes(nvm))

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
        # A valid manifest and CRC do not make a v1/v2 record usable by main.
        image = bytearray(p.APP_END - p.APP_START)
        offset = p.MANIFEST_START - p.APP_START
        image[offset:offset+16] = p.MAGIC + bytes((1, 0, 0, 0)) + e.SCHEMA.to_bytes(4, 'little')
        image[offset+16:offset+48] = bytes.fromhex(p.digest(image[:p.CODE_END-p.APP_START]))
        nvm = p.empty_nvm()
        nvm[37:40] = e.SCHEMA.to_bytes(3, 'little')
        for version in (1, 2, 3):
            values = e.decode_settings(e.settings_record(version=version, default_leader=713))
            if version == 3:
                values.update({'22': 0, '23': 547})  # A valid user record is not a factory reset.
            nvm[0x6A8:0x6C0] = e.settings_record(values, version=version)
            image[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
            image[-16:] = bytes.fromhex(p.digest(nvm))[:16]
            with self.subTest(version=version):
                if version == 3:
                    self.assertFalse(p.verify_payload(bytes(image), target_build_id=e.SCHEMA)['trial'])
                else:
                    with self.assertRaisesRegex(ValueError, 'v3 settings'):
                        p.verify_payload(bytes(image), target_build_id=e.SCHEMA)

    def test_entries(self):
        for kind in ('tap_dance','key_overrides'):
            self.assertEqual(e.slot_offset(kind, 6) % 64, 0)
        e.validate_entry('tap_dance', struct.pack('<5H', 4, 0x104, 0, 0, 32767))
        for raw in (struct.pack('<5H', 1,0,0,0,0), struct.pack('<5H',4,0,0,0,32768)):
            with self.assertRaises(ValueError): e.validate_entry('tap_dance', raw)
        e.validate_entry('key_overrides', struct.pack('<HHHBBBB',4,5,63,1,0,0,1))
        with self.assertRaises(ValueError): e.validate_entry('key_overrides', struct.pack('<HHHBBBB',4,5,63,1,0,0,65))

    def test_migration_preserves_combos_and_legacy(self):
        nvm = p.empty_nvm()
        nvm[0x658:0x662] = bytes.fromhex('04000500200801000600')
        migrated,_ = p.migrate_vial_nvm(nvm,p.BUILD_ID,target_build_id=e.SCHEMA, default_leader=300)
        self.assertEqual(migrated[:37],nvm[:37])
        self.assertEqual(migrated[40:0x6A8],nvm[40:0x6A8])
        self.assertEqual(migrated[0x7F0:],nvm[0x7F0:])
        self.assertEqual(p.migrate_vial_nvm(nvm,p.BUILD_ID)[0],nvm)
        with self.assertRaises(ValueError): p.migrate_vial_nvm(migrated,e.SCHEMA)
        value=e.from_nvm(migrated)
        self.assertEqual(e.loads(json.dumps(value)),value)
        with self.assertRaises(ValueError): e.loads('{"version":1,"version":1}')
        del value['qmk_settings']['1']
        with self.assertRaises(ValueError): e.validate_json(value)

class ProtocolFailure(unittest.TestCase):
    def test_extension_readback_failure_stops_without_retry(self):
        nvm,_ = p.migrate_vial_nvm(p.empty_nvm(),p.BUILD_ID,target_build_id=e.SCHEMA,default_leader=300)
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
        expected, _ = p.migrate_vial_nvm(p.empty_nvm(), p.BUILD_ID, target_build_id=e.SCHEMA,
                                         default_leader=517)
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
                api.settings_query = Mock(return_value=[3])
                api.get_setting = Mock(return_value=0)
                self.assertTrue(api.reset_settings())
                raw.raw.assert_called_once_with(api.packet(254, 12))
                self.assertEqual(api.read_nvm.call_count, 2)
            finally:
                api.close()

    def test_blank_settings_noop_preserves_raw_record(self):
        nvm,_=p.migrate_vial_nvm(p.empty_nvm(),p.BUILD_ID,target_build_id=e.SCHEMA,default_leader=300)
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
                    api.settings_query=Mock(return_value=[1,2,7,18,19])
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
