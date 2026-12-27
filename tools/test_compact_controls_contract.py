"""Offline versioned compact controls and historical image ABI boundaries."""
import binascii
import struct
import threading
import unittest
from unittest.mock import Mock
from installer import settings_backup as s
from ak820_device_protocol import DeviceAPI

e=s.extensions
p=s.ak820_profiles

def api_fixture():
    api=object.__new__(DeviceAPI)
    api._operation_lock=threading.RLock()
    api._guard_active=False
    api._restore_active=False
    api._setter_depth=0
    # These tests cover codec and durable readback, not image authorization.
    api._require_writes=Mock()
    return api

class CompactContract(unittest.TestCase):
    def test_v1_roundtrip_and_forward_only_normalization(self):
        old=e.settings_record(version=1)
        values=e.decode_settings(old)
        self.assertEqual(set(map(int,values)),set(e.LEGACY_FIELDS))
        self.assertEqual(e.settings_record(values,version=1),old)
        current=e.decode_settings(old,version=2)
        self.assertEqual({i:current[i] for i in ('3','6','22')},{'3':1,'6':0,'22':0})
        self.assertEqual(e.decode_settings(e.settings_record(current)),current)
        with self.assertRaisesRegex(ValueError,'downgrade'):
            e.decode_settings(e.settings_record(),version=1)

    def test_v2_range_mask_reserved_and_crc(self):
        raw=e.settings_record()
        self.assertEqual(raw[:5],bytes.fromhex('5153020f7f'))
        self.assertEqual(raw[16:22],bytes([1,0,0,0,0,0]))
        for qsid,valid,invalid in ((3,(0,1,4,8,16,29),(2,3,30)),(6,(0,1,30000),(-1,30001)),(22,(0,1),(-1,2))):
            for value in valid:e.field_value(qsid,value)
            for value in invalid:
                with self.assertRaises(ValueError):e.field_value(qsid,value)
        for version in (1,2):
            record=e.settings_record(version=version)
            for offset in range(24):
                broken=bytearray(record);broken[offset]^=1
                with self.assertRaises(ValueError):e.decode_settings(bytes(broken))
            for offset in ((16,17,18,19,20,21) if version==1 else (20,21)):
                broken=bytearray(record);broken[offset]=1
                broken[22:]=binascii.crc_hqx(broken[:22],0xffff).to_bytes(2,'little')
                with self.assertRaises(ValueError):e.decode_settings(bytes(broken))

    def test_historical_identity_stays_frozen(self):
        for name in p.RELEASE_PROFILES:
            old=p._configuration(name,p.PROFILES[name])
            p.validate_source_configuration(old)
            self.assertNotIn('compact_controls_version',old)
            self.assertFalse(set((3,6,22)) & set(old['runtime_qmk_settings']))
            current=p.configuration(name)
            self.assertEqual(current['compact_controls_version'],4)
            previous=p._configuration(name,p.PROFILES[name],current=True)
            self.assertEqual(previous['compact_controls_version'],2)
            p.validate_source_configuration(previous)
            self.assertEqual(current['optional_features'],old['optional_features'])
            image=s._settings_identity(old,'a'*64,'b'*64,'c'*64,combo_actions=['caps-word-toggle'],macro_layer_tap=True)
            self.assertNotIn('settings_record_version',image)
            for code in (0x7c50,0x7c51,0x7c52,0x7c5a,0x7c5b,0x7c5c,0x7e00,0x7e01,0x7e02):
                self.assertNotIn(code,image['supported_keycodes'])
        for name in p.RELEASE_PROFILES:
            self.assertNotIn('compact_controls_version',p.historical_configuration(name))

    def test_v2_equal_set_and_reset_reapply_runtime_without_persistence(self):
        for record in (e.settings_record(version=1),e.settings_record(),bytes(24),b'\xff'*24):
            for operation in (3,22,'reset'):
                with self.subTest(record=record.hex(),operation=operation):
                    before=bytearray(0x2800)
                    before[37:40]=e.SCHEMA.to_bytes(3,'little')
                    before[0x6a8:0x6c0]=record
                    before=bytes(before)
                    api=api_fixture()
                    api.binding={'settings_record_version':2}
                    api.allow_writes=True
                    api.read_nvm=Mock(return_value=before)
                    api.status=Mock()
                    api.settings_query=Mock(side_effect=lambda cursor=0: [1,2,3,4,6,7,18,19,22] if cursor == 0 else [])
                    api.get_setting=Mock(side_effect=lambda qsid:e.fields_for(2)[qsid][4])
                    runtime={'3':0,'22':1}
                    def exchange(packet):
                        if packet[1:3]==bytes([12,0]):
                            runtime.update({'3':1,'22':0})
                        else:
                            runtime[str(packet[2])]=packet[4]
                        return b'\0'+packet[1:]
                    api.exchange=Mock(side_effect=exchange)
                    if operation=='reset':
                        # Isolated legacy model; production decoder admits schema04 only.
                        with unittest.mock.patch.object(e, 'from_nvm', side_effect=lambda nvm, **kw: {'qmk_settings': e.decode_settings(nvm[0x6a8:0x6c0], version=kw['version'])}):
                            api.reset_settings()
                        self.assertEqual(runtime,{'3':1,'22':0})
                    else:
                        api.set_setting(operation,e.fields_for(2)[operation][4])
                        self.assertEqual(runtime[str(operation)],e.fields_for(2)[operation][4])
                    api.exchange.assert_called_once()
                    self.assertEqual(api.read_nvm.call_count,2)
                    api.status.assert_called_once()

    def test_legacy_default_reset_sends_command_without_upgrading_storage(self):
        for record in (e.settings_record(version=1),bytes(24),b'\xff'*24):
            before=bytearray(0x2800)
            before[37:40]=e.SCHEMA.to_bytes(3,'little')
            before[0x6a8:0x6c0]=record
            api=api_fixture()
            api.binding={'settings_record_version':1}
            api.allow_writes=True
            api.read_nvm=Mock(return_value=bytes(before))
            api.status=Mock()
            api.settings_query=Mock(side_effect=lambda cursor=0: list(e.LEGACY_FIELDS) if cursor == 0 else [])
            api.get_setting=Mock(side_effect=lambda qsid:e.LEGACY_FIELDS[qsid][4])
            api.exchange=Mock(side_effect=lambda packet:b'\0'+packet[1:])
            with unittest.mock.patch.object(e, 'from_nvm', side_effect=lambda nvm, **kw: {'qmk_settings': e.decode_settings(nvm[0x6a8:0x6c0], version=kw['version'])}):
                api.reset_settings()
            api.exchange.assert_called_once_with(api.packet(254,12))
            self.assertEqual(api.read_nvm.call_count,2)

    def test_v4_combo_programs_partial_row_without_marker(self):
        data = struct.pack('<5H', 0, 4, 0, 5, 0)
        before = bytes(0x1800)
        after = bytearray(before)
        after[DeviceAPI.COMBO_OFFSET:DeviceAPI.COMBO_OFFSET+10] = data
        api = api_fixture()
        api.binding = {'settings_record_version': 4, 'combo_media': True}
        api.allow_writes = True
        api.read_nvm = Mock(side_effect=[before, bytes(after)])
        api.status = Mock()
        api.get_combo = Mock(return_value=data)
        api.exchange = Mock(side_effect=lambda packet: b'\0' + packet[1:])
        self.assertTrue(api.set_combo(0, data))
        api.exchange.assert_called_once_with(api.packet(254, 13, 4, 0, *data))
        api.get_combo.assert_called_once_with(0)

    def test_media_write_requires_explicit_exact_capability_before_transport(self):
        for binding in ({},{'settings_record_version':1},{'settings_record_version':1,'combo_media':True},{'settings_record_version':2},
                        {'ihx_sha256':'old','combo_media':True,'compatible_images':{'old':{'settings_record_version':1}}}):
            api=api_fixture()
            api.binding=binding
            api.allow_writes=True
            api.exchange=Mock()
            api.read_nvm=Mock()
            for output in (0xa8,0xc2):
                with self.assertRaisesRegex(ValueError,'Media Combo unsupported'):
                    api.set_combo(0,struct.pack('<5H',4,5,0,0,output))
            api.exchange.assert_not_called()
            api.read_nvm.assert_not_called()

    def test_media_write_accepts_current_exact_capability(self):
        data=struct.pack('<5H',4,5,0,0,0xa8)
        before=bytes(0x2800)
        after=bytearray(before)
        after[DeviceAPI.COMBO_OFFSET:DeviceAPI.COMBO_OFFSET+10]=DeviceAPI.stored_combo(data)
        for binding in ({'settings_record_version':2,'combo_media':True},
                        {'ihx_sha256':'current','compatible_images':{'current':{'settings_record_version':2,'combo_media':True}}}):
            api=api_fixture()
            api.binding=binding
            api.allow_writes=True
            api.read_nvm=Mock(side_effect=[before,bytes(after)])
            api.exchange=Mock(side_effect=lambda packet:b'\0'+packet[1:])
            api.status=Mock()
            api.get_combo=Mock(return_value=data)
            self.assertTrue(api.set_combo(0,data))
            api.exchange.assert_called_once()

    def test_legacy_protocol_rejects_new_fields_before_transport(self):
        api=api_fixture()
        api.binding={'settings_record_version':1}
        api.allow_writes=True
        api.exchange=Mock()
        for qsid in (3,6,22):
            with self.assertRaisesRegex(ValueError,'unsupported'):
                api.get_setting(qsid)
            with self.assertRaisesRegex(ValueError,'unsupported'):
                api.set_setting(qsid,e.FIELDS[qsid][4])
        api.exchange.assert_not_called()

    def test_physical_controls_and_media_combo_boundary(self):
        old={'features':['one-shot']}
        current={**old,'compact_controls_version':2,'combo_media':True}
        for code in (*range(0x7c50,0x7c53),*range(0x7e00,0x7e03)):
            self.assertFalse(s.image_keycode_supported(code,old))
            self.assertTrue(s.image_keycode_supported(code,current))
            for context in ('encoder','macro','macro-tap','macro-down','macro-up'):
                self.assertFalse(s.image_keycode_supported(code,current,context=context))
        # One Shot session controls are outside the compact version 2 contract.
        for code in range(0x7c5a,0x7c5d):
            for features in ([],['one-shot']):
                image={'compact_controls_version':2,'features':features}
                self.assertFalse(s.keycode_supported(code,features=features))
                for context in ('matrix','encoder','macro','macro-tap','macro-down','macro-up'):
                    self.assertFalse(s.image_keycode_supported(code,image,context=context))
        for output in range(0xa8,0xc3):
            raw=struct.pack('<5H',4,5,0,0,output)
            DeviceAPI.validate_combo(raw)
            combo={'entries_hex':[raw.hex()]}
            s._validate_combo_actions(combo,current)
            with self.assertRaises(ValueError):s._validate_combo_actions(combo,old)
            with self.assertRaises(ValueError):DeviceAPI.validate_combo(struct.pack('<5H',4,5,0,0,0x100|output))

class V4OfflineContract(unittest.TestCase):
    def test_identity_schema_and_historical_boundary(self):
        config = p.configuration('main')
        marker = {'format': 'ak820-leader-default-1', 'milliseconds': 350}
        identity = s.catalog_settings_identity(config, 'a'*64, 'b'*64, 'c'*64,
                                               leader_default=marker)
        self.assertEqual((identity['compact_controls_version'], identity['settings_record_version'],
                          identity['nvm_schema']), (4, 4, 0x082004))
        self.assertEqual(identity['leader_default'], marker)
        old = p._configuration('main', p.PROFILES['main'], current=3)
        historic = s._settings_identity(old, 'a'*64, 'b'*64, 'c'*64,
                                         combo_actions=['caps-word-toggle'], macro_layer_tap=True,
                                         leader_default=marker)
        self.assertEqual(historic['nvm_schema'], 0x082003)
        self.assertEqual(historic['extensions_version'], 1)
        self.assertNotIn(0x7c7b, historic['supported_keycodes'])
        with self.assertRaises(ValueError):
            s.catalog_settings_identity(config, 'a'*64, 'b'*64, 'c'*64)

    def test_space_cadet_codes_follow_the_image_and_source(self):
        for version in (1, 2, 3, 4):
            image = {'compact_controls_version': version, 'features': ['space-cadet']}
            for code in range(0x7c18, 0x7c1f):
                expected = version >= 4 or code in (0x7c1a, 0x7c1b, 0x7c1e)
                for source in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
                    self.assertEqual(s.image_keycode_supported(code, image, context=source),
                                     expected and not source.startswith('macro'), (code, version, source))
                self.assertFalse(s.keycode_supported(code, features=[], compact_controls_version=version))

    def test_v4_magic_keycodes_require_full_projection(self):
        features = ['qmk-settings', 'one-shot', 'gui-lock', 'mac-pc', 'ctrl-gui-swap']
        for version in (3, 4):
            for code in range(0x7000, 0x7020):
                expected = (code in (*range(0x7009, 0x700c), *range(0x7014, 0x7017), *range(0x701b, 0x701e))
                            or (version == 4 and code <= 0x701d and not 0x7011 <= code <= 0x7013))
                self.assertEqual(s.keycode_supported(code, features=features, compact_controls_version=version),
                                 expected, (code, version))
        for name in features:
            self.assertFalse(s.keycode_supported(0x7005, features=[x for x in features if x != name],
                                                 compact_controls_version=4))

    def test_new_layer_controls_are_physical_only(self):
        image = {'compact_controls_version': 4, 'features': ['one-shot']}
        for code in (0x7c7b, *range(0x7c5a, 0x7c5d), *range(0x5280, 0x5286), *range(0x52c0, 0x52c6),
                     *range(0x52e0, 0x52e6)):
            for context in ('matrix', 'encoder'):
                self.assertTrue(s.image_keycode_supported(code, image, context=context), (code, context))
            for context in ('macro', 'macro-tap', 'macro-down', 'macro-up'):
                self.assertFalse(s.image_keycode_supported(code, image, context=context), (code, context))
        for code in (0x5286, 0x52e6, 0x52ff):
            self.assertFalse(s.image_keycode_supported(code, image))
        for code in (0x5280, *range(0x7c5a, 0x7c5d)):
            self.assertFalse(s.image_keycode_supported(code, {'compact_controls_version': 4, 'features': []}))

    def test_production_v4_load_and_restore_stay_closed(self):
        profile = {'ihx_sha256': 'x', 'compatible_images': {'x': {'settings_record_version': 4}}}
        with unittest.mock.patch.object(s, '_load_profile_offline', return_value=profile), \
             unittest.mock.patch.object(s, '_profile_images', return_value=profile['compatible_images']):
            with self.assertRaisesRegex(ValueError, 'v3\\+'):
                s.load_profile(None, None, trusted_catalog={})
        api = Mock()
        for action in (lambda: s.capture_settings(api, profile),
                       lambda: s.export_settings(api, '/unused', profile),
                       lambda: s.restore_settings(api, None, profile)):
            with unittest.mock.patch.object(s, '_profile_images', return_value=profile['compatible_images']):
                with self.assertRaisesRegex(ValueError, 'v3\\+'):
                    action()
        api.assert_not_called()
        with unittest.mock.patch.object(s, '_profile_images', return_value=profile['compatible_images']):
            with self.assertRaisesRegex(ValueError, 'v3\\+'):
                s.plan_restore(None, profile)

    def test_v4_mouse_buttons_and_acceleration_follow_feature_and_version(self):
        for code in range(0xcd, 0xe0):
            for version in (1, 2, 3, 4):
                allowed = version == 4 or code <= 0xd5 or 0xd9 <= code <= 0xdc
                for encoded in (code, 0x0100 | code, 0x4000 | code):
                    self.assertEqual(s.keycode_supported(encoded, features=['mouse-keys'],
                                                        compact_controls_version=version), allowed)
                    self.assertFalse(s.keycode_supported(encoded, features=[],
                                                         compact_controls_version=version))

    def test_v4_macro_capacity(self):
        stream = bytes(16)
        self.assertEqual(s.macro_chunks(stream), [(0, stream)])
        with self.assertRaisesRegex(ValueError, 'size'):
            s.macro_chunks(bytes(4097))

    def test_explicit_v4_record_and_migration_refusal(self):
        nvm = bytearray(0x1800)
        nvm[37:40] = (0x082004).to_bytes(3, 'little')
        nvm[0x780:0x7b4] = e.settings_record(version=4, default_leader=350)
        with self.assertRaises(ValueError):
            s._extensions_from_explicit_record(nvm, version=4, default_leader=350)
        nvm[3], nvm[5] = 32, 0x14
        result = s._extensions_from_explicit_record(nvm, version=4, default_leader=350)
        self.assertEqual(result['qmk_settings']['ak820_24'], 32)
        self.assertEqual(result['qmk_settings']['ak820_25'], 1)
        self.assertEqual(result['qmk_settings']['6'], 5000)
        self.assertEqual(result['qmk_settings']['22'], 0)
        self.assertEqual(result['qmk_settings']['ak820_22'], 1)
        for record in (bytes(52), b'\xff'*52, e.settings_record(version=3, default_leader=350) + bytes(28)):
            nvm[0x780:0x7b4] = record
            with self.assertRaises(ValueError):
                s._extensions_from_explicit_record(nvm, version=4, default_leader=350)
        with self.assertRaises(ValueError):
            e.normalize_settings(e.decode_settings(e.settings_record(version=2)), version=4, source_version=2)

if __name__=='__main__':unittest.main()
