"""Offline schema04 typed backup validation; synthetic images, no HID."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import test_catalog_settings as fixtures

s = fixtures.s
p = s.pack


class ExtensionBackup(unittest.TestCase):
    def fixture(self, directory):
        profile, row = fixtures.profile_for('main', 201)
        fixtures.bind(fixtures.catalog_for(row), profile)
        return profile, fixtures.backup_at(directory, profile)

    def test_roundtrip_metadata_and_schema_downgrade(self):
        with tempfile.TemporaryDirectory() as temp:
            profile, backup = self.fixture(Path(temp))
            self.assertIn('extensions', backup['settings'])
            with self.assertRaisesRegex(ValueError, 'qualification'):
                s.plan_restore(backup, profile, p.empty_nvm())
            with self.assertRaises(ValueError):
                s._plan_restore_offline(backup, profile, p.empty_nvm())
            del profile['compatible_images'][profile['ihx_sha256']]['extensions_version']
            with self.assertRaises(ValueError):
                s.validate_backup(Path(temp), profile)

    def test_offline_plan_restores_alt_repeat_without_enabling_live_transfer(self):
        with tempfile.TemporaryDirectory() as temp:
            profile, backup = self.fixture(Path(temp))
            target = bytearray(backup['nvm'])
            target[0x7c0:0x7c6] = bytes.fromhex('040005000000')
            plan = s._plan_restore_offline(backup, profile, target)
            self.assertEqual(plan['extension_data']['alt_repeat_keys'], [bytes(6).hex()] * 8)
            with self.assertRaisesRegex(ValueError, 'qualification'):
                s.plan_restore(backup, profile, target)

    def test_v4_getters_include_distinct_private_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            profile, backup = self.fixture(Path(temp))
            image = profile['compatible_images'][profile['ihx_sha256']]
            config = image['_configuration']
            values = backup['settings']['extensions']['qmk_settings']
            api = Mock()
            api.settings_query.side_effect = lambda cursor=0: [i for i in config['runtime_qmk_settings'] if i > cursor][:16]
            api.get_setting.side_effect = lambda qsid: values[str(qsid)]
            api.dynamic_entry_counts.return_value = (8, 8, 8, 8)
            api.get_extension.return_value = bytes(10)
            api.get_alt_repeat.return_value = bytes(6)
            api.get_layout_options.return_value = backup['settings']['layout_options']
            api.macros.return_value = bytes(p.MACRO_SIZE)
            api.rgb_mode.return_value = bytes.fromhex(backup['settings']['rgb']['current_mode_hex'])
            api.get_combo.return_value = bytes(10)
            api.combo_count.return_value = 8
            api.get_key.side_effect = lambda layer, key: next(x['keycode'] for x in backup['settings']['keys'] if x['layer'] == layer and (x['row'], x['column']) == key)
            api.get_encoder.side_effect = lambda layer, direction: next(x['keycode'] for x in backup['settings']['encoders'] if x['layer'] == layer and x['direction'] == direction)
            s._check_getters(api, backup['settings'], image)
            ids = [call.args[0] for call in api.get_setting.call_args_list]
            self.assertIn(22, ids)
            self.assertIn('ak820_22', ids)
            self.assertIn(23, ids)
            self.assertIn('ak820_23', ids)
            self.assertEqual(api.get_alt_repeat.call_count, 8)
            api.get_alt_repeat.return_value = bytes.fromhex('040005000000')
            with self.assertRaisesRegex(ValueError, 'Alt Repeat getter differs'):
                s._check_getters(api, backup['settings'], image)

    def test_private_restore_and_first_failure_stop(self):
        plan = {'settings_record_version': 4, 'leader_default': 300}
        raw = s.extensions.settings_record(version=4, default_leader=300)
        saved = s.extensions.decode_settings(raw, version=4)
        saved.update({'7': 9380, 'ak820_22': 0, 'ak820_23': 713, 'ak820_24': 1, 'ak820_25': 0})
        for failure in (None, 'ak820_22', 'ak820_23'):
            with self.subTest(failure=failure):
                expected = bytearray(0x1800)
                expected[3] = 1
                expected[0x780:0x7b4] = raw
                device = s.extensions.decode_settings(raw, version=4)
                api = Mock()
                api.get_setting.side_effect = lambda qsid: device[str(qsid)]
                def setter(qsid, value):
                    if qsid == failure:
                        raise ValueError('storage fault')
                    device[str(qsid)] = value
                    return True
                def durable(_stage):
                    self.assertEqual(expected[0x780:0x7b4], s.extensions.settings_record(device, version=4))
                api.set_setting.side_effect = setter
                def restore():
                    s._restore_settings_fields(api, [7, 'ak820_22', 'ak820_23'], saved, expected, plan,
                                               lambda _stage, op: self.assertTrue(op()), durable)
                if failure is None:
                    restore()
                    self.assertEqual(device, {k: v for k, v in saved.items() if k not in s.extensions.V4_HEADER})
                else:
                    with self.assertRaisesRegex(ValueError, 'storage fault'):
                        restore()
                    self.assertEqual(device[str(failure)], s.extensions.decode_settings(raw, version=4)[str(failure)])
                self.assertEqual([call.args[0] for call in api.set_setting.call_args_list],
                                 [7, 'ak820_22'] if failure == 'ak820_22' else [7, 'ak820_22', 'ak820_23'])

    def test_duplicate_and_missing_fields_rejected(self):
        for replacement in (b'{"version":1,"version":1}', b'{}'):
            with self.subTest(replacement=replacement), tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                profile, _ = self.fixture(directory)
                (directory / 'settings.json').write_bytes(replacement)
                manifest = json.loads((directory / 'manifest.json').read_bytes())
                manifest['files']['settings.json'] = s._record(replacement)
                (directory / 'manifest.json').write_bytes(s.canonical(manifest))
                with self.assertRaises(ValueError):
                    s.validate_backup(directory, profile)


if __name__ == '__main__':
    unittest.main()
