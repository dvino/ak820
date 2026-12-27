"""Exact-image desktop settings contract; synthetic ROMs, no HID or flash."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, call, patch
import test_settings_backup as model
import settings_workflow as workflow

s = model.settings
p = s.pack


def profile_for(name, seed):
    return _profile_for(name, seed)


def legacy_profile_for(name, seed):
    return _profile_for(name, seed)


def pre_v3_profile_for(name, seed):
    return _profile_for(name, seed, pre_v3=True)


def _profile_for(name, seed, *, pre_v3=False):
    profile = model.synthetic_profile()
    config = (s.ak820_profiles._configuration(name, s.ak820_profiles.PROFILES[name], current=True)
              if pre_v3 else s.ak820_profiles.configuration(name))
    nvm = model.base_nvm()
    if config['nvm_schema'] == p.EXTENSION_BUILD_ID:
        # Construct a v4 fixture directly; no historical settings migration occurs.
        nvm = bytearray(nvm)
        nvm[37:40] = p.EXTENSION_BUILD_ID.to_bytes(3, 'little')
        nvm[s.extensions.SETTINGS_ADDR:s.extensions.SETTINGS_ADDR+52] = (
            s.extensions.settings_record(version=4, default_leader=350))
    payload = bytearray(profile['payload'])
    payload[:p.CODE_END-p.APP_START] = bytes((seed,)) * (p.CODE_END-p.APP_START)
    leader_default = {'format': 'ak820-leader-default-1', 'milliseconds': 350}
    if not pre_v3 and 'qmk-settings' in config['optional_features']:
        marker = b'AKL\x01' + leader_default['milliseconds'].to_bytes(2, 'little')
        offset = 0x28a0 - p.APP_START
        payload[offset:offset+len(marker)] = marker
    else:
        leader_default = None
    code_hash = p.digest(payload[:p.CODE_END-p.APP_START])
    at = p.MANIFEST_START-p.APP_START
    payload[at:at+48] = p.MAGIC + b'\1\0\0\0' + config['nvm_schema'].to_bytes(4, 'little') + bytes.fromhex(code_hash)
    payload[p.NVM_START-p.APP_START:p.NVM_END-p.APP_START] = nvm
    payload[-16:] = bytes.fromhex(p.digest(nvm))[:16]
    profile.update(payload=bytes(payload), ihx_sha256=p.digest(bytes((seed,))), code_sha256=code_hash, schema=config['nvm_schema'])
    contract = (s._settings_identity(config, profile['ihx_sha256'], code_hash, profile['definition_sha256'],
                                     combo_actions=['caps-word-toggle'], macro_layer_tap=True)
                if pre_v3 else s.catalog_settings_identity(config, profile['ihx_sha256'], code_hash,
                                                            profile['definition_sha256'], leader_default=leader_default))
    row = {'profile': name, 'configuration': config, 'identity': {'ihx_sha256': profile['ihx_sha256'], 'nvm_schema': config['nvm_schema']}, 'settings_identity': contract}
    return profile, row


def catalog_for(*rows, transitions=()):
    return {'format': 'ak820-firmware-matrix-1', 'profiles': list(rows), 'settings_transitions': list(transitions)}


def bind(catalog, *profiles):
    images = s._catalog_images(catalog)
    for profile in profiles:
        profile['compatible_images'] = images
        profile['settings_transitions'] = catalog['settings_transitions']


def backup_at(folder, profile, nvm=None):
    nvm = bytes(nvm if nvm is not None else profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
    image = s._profile_images(profile)[profile['ihx_sha256']]
    data = s.settings_from_nvm(nvm, s.rgb_wire(nvm[24:32], image=image), combos=True, settings_version=image.get('settings_record_version',1), default_leader=image.get('leader_default', {}).get('milliseconds'))
    files = {'settings.json': s.canonical(data), 'before-full-rom.bin': model.WireDevice(profile, nvm).rom(),
             'saved-nvm.bin': nvm, 'read-log.jsonl': b'', '.gitignore': b'*\n'}
    manifest = {'format': s.FORMAT_V2 if profile['schema'] == s.extensions.SCHEMA else s.FORMAT,
                'device': s.DEVICE, 'definition_sha256': profile['definition_sha256'],
                'source_ihx_sha256': profile['ihx_sha256'], 'code_sha256': profile['code_sha256'],
                'nvm_schema': profile['schema'], 'source_build_id': profile['schema'],
                'counts': {'layers': 6, 'physical_keys': 83, 'assignments': 498, 'encoder_assignments': 12, 'macros': 16, 'macro_capacity': p.MACRO_SIZE},
                'files': {name: s._record(value) for name, value in files.items()}}
    for name, value in {**files, 'manifest.json': s.canonical(manifest)}.items():
        (folder/name).write_bytes(value)
    return s.validate_backup(folder, profile)


class CatalogSettings(unittest.TestCase):
    def test_production_requires_current_only_catalog_and_never_merges_pinned_images(self):
        _, row = profile_for('main', 201)
        catalog = catalog_for(row)
        for extra in ({'historical_sources': [{'ihx_sha256': s.SUPPORTED_IHX}]},
                      {'historical_profiles': [row]}):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, 'current-only'):
                s.load_profile('.', b'', trusted_catalog={**catalog, **extra})
        with self.assertRaisesRegex(ValueError, 'current-only'):
            s.load_profile('.', b'')
        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp)
            (bundle / 'firmware').mkdir()
            (bundle / 'firmware/application.ihx').write_bytes(b'synthetic')
            with patch.object(s.pack, 'digest', return_value=s.SUPPORTED_IHX):
                with self.assertRaisesRegex(ValueError, 'Unsupported firmware'):
                    s._load_profile_offline(bundle, b'', trusted_catalog=catalog)


    def test_v4_plan_stop_precedes_transition_authorization(self):
        source, source_row = profile_for('main', 181)
        target, target_row = profile_for('main', 182)
        bind(catalog_for(source_row, target_row), source, target)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), source)
            original = (Path(temp) / 'settings.json').read_bytes()
            for profile in (source, target):
                with self.subTest(same_image=profile is source), \
                     self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                    s.plan_restore(backup, profile)
            self.assertEqual((Path(temp) / 'settings.json').read_bytes(), original)


    def test_offline_plan_does_not_authorize_workflow_restore(self):
        profile, row = profile_for('main', 186)
        bind(catalog_for(row), profile)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), profile)
            self.assertEqual(s._plan_restore_offline(backup, profile)['key_count'], 498)
            host = Mock()
            with patch.object(workflow, 'selected_values', return_value=(backup, {})), \
                 patch.object(workflow, 'check_backup', return_value=backup), \
                 patch.object(workflow, 'fingerprint', return_value={}), \
                 patch.object(workflow, 'physical_unlock') as unlock, \
                 patch.object(workflow, 'open_api') as open_api, \
                 self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                workflow.restore(host, Mock(), Mock(), {'profile': profile}, backup['path'],
                                 target_backup=backup, selected_backup={})
            unlock.assert_not_called()
            open_api.assert_not_called()


    def test_offline_v4_rechecks_backup_and_both_encoder_directions(self):
        profile, row = profile_for('main', 187)
        bind(catalog_for(row), profile)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            backup = backup_at(folder, profile)
            for name in ('settings.json', 'before-full-rom.bin', 'saved-nvm.bin', 'manifest.json'):
                path = folder / name
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.subTest(file=name), self.assertRaises(ValueError):
                    s._plan_restore_offline(backup, profile)
                path.write_bytes(original)
            self.assertEqual(s._plan_restore_offline(backup, profile)['encoder_count'], 12)
        for direction in (0, 1):
            with self.subTest(direction=direction), tempfile.TemporaryDirectory() as temp:
                nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                at = s.DeviceAPI.encoder_offset(0, direction)
                nvm[at:at+2] = (0x7C58).to_bytes(2, 'big')
                backup = backup_at(Path(temp), profile, nvm)
                with self.assertRaisesRegex(ValueError, 'Unsupported keycode'):
                    s._plan_restore_offline(backup, profile)


    def test_wrong_unknown_duplicate_and_feature_poisoned_metadata_fail(self):
        _, row = profile_for('main', 31)
        edits = [lambda r: r['settings_identity'].update(extra=True),
                 lambda r: r['settings_identity']['supported_keycodes'].__setitem__(0, False),
                 lambda r: r['settings_identity']['features'].append('mouse-keys'),
                 lambda r: r['settings_identity']['features'].append('future'),
                 lambda r: r['settings_identity']['supported_keycodes'].append(0xCD),
                 lambda r: r['settings_identity'].update(nvm_schema=p.BUILD_ID),
                 lambda r: r['identity'].update(ihx_sha256='0'*64)]
        for edit in edits:
            poisoned = copy.deepcopy(row); edit(poisoned)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                s._catalog_images(catalog_for(poisoned))
        with self.assertRaises(ValueError): s._catalog_images(catalog_for(row, row))
        with self.assertRaises(ValueError): s._catalog_images(catalog_for(row, transitions=[{'source': '0'*64, 'target': row['settings_identity']['ihx_sha256']}]))


    def test_exact_code_mismatch_and_unknown_backup_fields_fail(self):
        profile, row = profile_for('main', 32)
        bind(catalog_for(row), profile)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp); backup_at(path, profile)
            manifest = json.loads((path/'manifest.json').read_bytes()); manifest['extra'] = True
            (path/'manifest.json').write_bytes(s.canonical(manifest))
            with self.assertRaisesRegex(ValueError, 'Unknown backup manifest'): s.validate_backup(path, profile)
        rom = bytearray(model.WireDevice(profile).rom()); rom[p.APP_START] ^= 1
        with self.assertRaisesRegex(ValueError, 'exact reviewed'): s.validate_rom(rom, profile)


    def test_v4_combo_identity_requires_version_two(self):
        _, row = profile_for('main', 17)
        self.assertEqual(row['settings_identity']['combos_version'], 2)
        s._catalog_images(catalog_for(row))
        changed = copy.deepcopy(row)
        changed['settings_identity']['combos_version'] = 1
        with self.assertRaises(ValueError):
            s._catalog_images(catalog_for(changed))

    def test_catalog_identity_uses_code_and_validated_owner_settings_not_full_rom_hash(self):
        source, sr = profile_for('main', 124)
        target, tr = profile_for('main', 125)
        edge = {'source': source['ihx_sha256'], 'target': target['ihx_sha256']}
        bind(catalog_for(sr, tr, transitions=[edge]), source, target)
        original = source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START]
        snapshots = []
        with tempfile.TemporaryDirectory() as temp:
            for index, (key, left, right) in enumerate(((4, 5, 6), (7, 8, 9))):
                nvm = bytearray(original)
                # Layer 0 row 0 column 0, then encoder directions 0 and 1.
                for offset, value in ((0x40, key), (0x642, left), (0x640, right)):
                    nvm[offset:offset+2] = value.to_bytes(2, 'big')
                folder = Path(temp)/str(index); folder.mkdir()
                backup_at(folder, source, nvm)
                saved = s.validate_backup(folder, target)
                self.assertEqual(saved['source_identity'], (source['ihx_sha256'], source['code_sha256']))
                self.assertEqual(saved['rom'][p.APP_START:p.CODE_END], source['payload'][:p.CODE_END-p.APP_START])
                self.assertEqual(saved['nvm'], bytes(nvm))
                self.assertEqual(saved['settings']['keys'][0],
                                 {'layer': 0, 'row': 0, 'column': 0, 'keycode': key})
                self.assertEqual(saved['settings']['encoders'][:2], [
                    {'layer': 0, 'direction': 0, 'keycode': left},
                    {'layer': 0, 'direction': 1, 'keycode': right}])
                with self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                    s.plan_restore(saved, target)
                snapshots.append(saved)
            self.assertNotEqual(p.digest(snapshots[0]['rom']), p.digest(snapshots[1]['rom']))
            self.assertNotEqual(snapshots[0]['settings'], snapshots[1]['settings'])

            folder = Path(temp)/'0'
            manifest = json.loads((folder/'manifest.json').read_bytes())
            for name, offset, error in (('code', p.APP_START, 'exact reviewed'),
                                        ('loader', 0, 'Protected loader/tail'),
                                        ('tail', p.APP_END, 'Protected loader/tail'),
                                        ('marker', 0x27c0, 'boot marker'),
                                        ('journal', p.NVM_END+64, 'Journal header'),
                                        ('nvm', p.NVM_START, 'NVM magic/schema'),
                                        ('manifest', p.MANIFEST_START, 'manifest/build')):
                with self.subTest(name=name):
                    rom = bytearray(snapshots[0]['rom']); rom[offset] ^= 1
                    (folder/'before-full-rom.bin').write_bytes(rom)
                    manifest['files']['before-full-rom.bin'] = s._record(bytes(rom))
                    (folder/'manifest.json').write_bytes(s.canonical(manifest))
                    with self.assertRaisesRegex(ValueError, error):
                        s.validate_backup(folder, target)

            (folder/'before-full-rom.bin').write_bytes(snapshots[0]['rom'])
            manifest['files']['before-full-rom.bin'] = s._record(snapshots[0]['rom'])
            settings = json.loads((folder/'settings.json').read_bytes())
            settings['keys'][0]['keycode'] = 10
            data = s.canonical(settings)
            (folder/'settings.json').write_bytes(data)
            manifest['files']['settings.json'] = s._record(data)
            (folder/'manifest.json').write_bytes(s.canonical(manifest))
            with self.assertRaisesRegex(ValueError, 'Settings JSON differs'):
                s.validate_backup(folder, target)


    def test_command_domains_and_source_restrictions(self):
        domains = {'nkro-control': (0x7011,0x7012,0x7013), 'space-cadet': (0x7C1A,0x7C1B,0x7C1E),
                   'gui-lock': (0x7009,0x700A,0x700B), 'ctrl-gui-swap': (0x701B,0x701C,0x701D),
                   'mac-pc': (0x7014,0x7015,0x7016), 'auto-shift': (0x7C13,0x7C14,0x7C15),
                   'dynamic-macros': tuple(range(0x7C53,0x7C58)), 'leader': (0x7C58,),
                   'mouse-keys': tuple(range(0xCD,0xD6)) + tuple(range(0xD9,0xDD)),
                   'tap-dance': tuple(range(0x5700,0x5708)), 'key-overrides': (0x7C5D,0x7C5E,0x7C5F)}
        for feature, values in domains.items():
            for code in values:
                self.assertTrue(s.keycode_supported(code, features=[feature]), (feature, code))
                self.assertFalse(s.keycode_supported(code), (feature, code))
        for code in (0xD6,0xD7,0xD8,0xDD,0xDE,0xDF,0x7005,0x7017,0x7C10,0x7C18,0x5280):
            self.assertFalse(s.keycode_supported(code, features=list(s.MODULE_FEATURES)), hex(code))
        for feature, code in [('tap-dance',0x5700), ('leader',0x7C58), ('auto-shift',0x7C13)] + [('dynamic-macros', code) for code in range(0x7C53,0x7C58)]:
            image = {'features':[feature]}
            self.assertTrue(s.image_keycode_supported(code, image))
            for context in ('encoder','macro'): self.assertFalse(s.image_keycode_supported(code,image,context=context))


    def test_dynamic_macro_controls_require_physical_matrix_for_every_opcode(self):
        profile,row=profile_for('main',63);bind(catalog_for(row),profile)
        image=profile['compatible_images'][profile['ihx_sha256']]
        for code in range(0x7C53,0x7C58):
            self.assertTrue(s.image_keycode_supported(code,image,context='matrix'))
            for context in ('encoder','macro-tap','macro-down','macro-up'):
                with self.subTest(code=hex(code),context=context):
                    nvm=bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                    if context=='encoder':
                        at=s.DeviceAPI.encoder_offset(0,0);nvm[at:at+2]=code.to_bytes(2,'big')
                    else:
                        opcode={'macro-tap':5,'macro-down':6,'macro-up':7}[context]
                        stream=bytes((1,opcode))+code.to_bytes(2,'little')+bytes(16)
                        nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)]=stream
                        nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3]=len(stream).to_bytes(2,'little')
                    with tempfile.TemporaryDirectory() as temp:
                        backup=backup_at(Path(temp),profile,nvm)
                        with self.assertRaisesRegex(ValueError,'Unsupported keycode'):s._plan_restore_offline(backup,profile)


    def test_key_override_macro_controls_accept_tap_and_reject_down_up(self):
        profile,row=profile_for('main',64);bind(catalog_for(row),profile)
        image=profile['compatible_images'][profile['ihx_sha256']]
        for code in range(0x7C5D,0x7C60):
            for opcode,context in ((5,'macro-tap'),(6,'macro-down'),(7,'macro-up')):
                with self.subTest(code=hex(code),context=context):
                    self.assertEqual(s.image_keycode_supported(code,image,context=context),opcode==5)
                    nvm=bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                    stream=bytes((1,opcode))+code.to_bytes(2,'little')+bytes(16)
                    nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)]=stream
                    nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3]=len(stream).to_bytes(2,'little')
                    with tempfile.TemporaryDirectory() as temp:
                        backup=backup_at(Path(temp),profile,nvm)
                        if opcode==5:self.assertIsNotNone(s._plan_restore_offline(backup,profile))
                        else:
                            with self.assertRaisesRegex(ValueError,'Unsupported keycode in macro'):s._plan_restore_offline(backup,profile)


    def test_grave_escape_is_allowed_only_when_compiled(self):
        for name in s.ak820_profiles.RELEASE_PROFILES:
            features = s.ak820_profiles.configuration(name)['optional_features']
            self.assertEqual(s.keycode_supported(0x7c16, features=features), 'grave-escape' in features)


    def test_rgb_modes_follow_exact_profile_enum(self):
        for name in s.ak820_profiles.RELEASE_PROFILES:
            config = s.ak820_profiles.configuration(name)
            image = {'features': config['optional_features'], 'supported_keycodes': []}
            direct = 'vialrgb-direct' in config['optional_features']
            expected = {1:2,2:6,3:13,4:14,5:1,6:31} if direct else {1:2,2:6,3:13,4:14,5:31}
            self.assertEqual(s.rgb_modes(image), expected)
            raw = bytes((5*4+1,0,255,80,96,255,0,0))
            self.assertEqual(int.from_bytes(s.rgb_wire(raw,image=image)[:2], 'little'), 1 if direct else 31)
            if not direct:
                with self.assertRaisesRegex(ValueError, 'enable/mode'):
                    s.rgb_wire(bytes((6*4+1,0,255,80,96,255,0,0)),image=image)


    def test_loader_constructs_schema04_and_rejects_wrong_actual_code(self):
        profile,row=profile_for('main',50)
        with tempfile.TemporaryDirectory() as temp:
            bundle=Path(temp);(bundle/'firmware').mkdir();(bundle/'reference').mkdir()
            ihx=b'synthetic ihx';(bundle/'firmware/application.ihx').write_bytes(ihx)
            row['identity']['ihx_sha256']=p.digest(ihx);row['settings_identity']['ihx_sha256']=p.digest(ihx)
            (bundle/'reference/vial.json').write_bytes(s.canonical(profile['definition']))
            mapfile = bundle/'firmware/application.map'
            mapfile.write_text('C:   000028A0  _ak820_leader_default_marker synthetic\n', encoding='ascii')
            code = {at: profile['payload'][at-p.APP_START]
                    for lo, hi in s.ak820_leader_marker.WINDOWS for at in range(lo, hi)}
            with patch.object(p,'validate_native'),patch.object(s.diagnostic,'diagnostic_build',return_value=code),patch.object(p,'read_symbols',return_value={}),patch.object(p,'migrate',return_value=(p.empty_nvm(),{})),patch.object(p,'initial_nvm_for_target', wraps=p.initial_nvm_for_target) as converted,patch.object(p,'pack',return_value=profile['payload']) as packed:
                with self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                    s.load_profile(bundle,profile['backup'],trusted_catalog=catalog_for(row))
                offline = s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(row))
                self.assertEqual(offline['code_sha256'], profile['code_sha256'])
                self.assertEqual(packed.call_args.kwargs['target_build_id'],s.extensions.SCHEMA)
                self.assertEqual(converted.call_args.kwargs['map_bytes'], mapfile.read_bytes())
                converted_nvm = packed.call_args.args[3]
                values = s._extensions_from_explicit_record(converted_nvm, version=4, default_leader=350)['qmk_settings']
                self.assertEqual((values['ak820_22'], values['ak820_23']), (1, 350))
                wrong_default = copy.deepcopy(row)
                wrong_default['settings_identity']['leader_default']['milliseconds'] = 300
                with self.assertRaisesRegex(ValueError, 'Leader default differs'):
                    s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(wrong_default))
                wrong_definition = copy.deepcopy(row)
                wrong_definition['settings_identity']['definition_sha256'] = '0'*64
                with self.assertRaisesRegex(ValueError, 'definition differs'):
                    s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(wrong_definition))
                for field, value in (('nvm_schema', 0), ('features', [])):
                    bad = copy.deepcopy(row)
                    bad['settings_identity'][field] = value
                    with self.subTest(field=field), self.assertRaises(ValueError):
                        s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(bad))
                (bundle/'firmware/application.ihx').write_bytes(b'altered ihx')
                with self.assertRaisesRegex(ValueError, 'Unsupported firmware'):
                    s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(row))
                (bundle/'firmware/application.ihx').write_bytes(ihx)
                mapfile.write_text('', encoding='ascii')
                with self.assertRaisesRegex(ValueError, 'Missing or duplicate Leader marker'):
                    s.load_profile(bundle,profile['backup'],trusted_catalog=catalog_for(row))
                mapfile.write_text('C:   000028A0  _ak820_leader_default_marker synthetic\n', encoding='ascii')
                row['settings_identity']['code_sha256']='0'*64
                with self.assertRaisesRegex(ValueError,'CODE does not match'):s.load_profile(bundle,profile['backup'],trusted_catalog=catalog_for(row))
                with self.assertRaisesRegex(ValueError,'current-only settings catalog'):s.load_profile(bundle,profile['backup'])


class V4OfflinePlanning(unittest.TestCase):
    def test_exact_v4_backup_plans_both_encoder_directions_and_never_opens_live_gate(self):
        profile, row = profile_for('main', 211)
        bind(catalog_for(row), profile)
        nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        nvm[0x640:0x644] = bytes.fromhex('00040005')
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), profile, nvm)
            plan = s._plan_restore_offline(backup, profile)
            self.assertEqual(plan['settings_record_version'], 4)
            values = {(entry['layer'], entry['direction']): entry['keycode']
                      for entry in backup['settings']['encoders']}
            self.assertEqual({values[(0, 0)], values[(0, 1)]}, {4, 5})
            with self.assertRaisesRegex(ValueError, 'qualification'):
                s.plan_restore(backup, profile)

    def test_schema04_rejects_old_record_and_rows_stay_within_pages(self):
        profile, row = profile_for('main', 212)
        bind(catalog_for(row), profile)
        nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        nvm[0x780:0x7b4] = s.extensions.settings_record(version=3, default_leader=350) + bytes(28)
        with self.assertRaises(ValueError):
            s.settings_from_nvm(nvm, bytes(6), settings_version=4, default_leader=350)
        for kind in ('tap_dance', 'key_overrides'):
            for index in range(8):
                offset = s.extensions.slot_offset(kind, index)
                self.assertEqual(offset // 64, (offset + 9) // 64)

    def test_historical_schema_and_record_versions_are_refused(self):
        profile, row = profile_for('main', 215)
        bind(catalog_for(row), profile)
        original = profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START]
        for schema in (p.BUILD_ID, s.extensions.SCHEMA - 1):
            nvm = bytearray(original)
            nvm[37:40] = schema.to_bytes(3, 'little')
            with self.subTest(schema=schema), self.assertRaisesRegex(ValueError, 'Only explicit schema04 v4'):
                s.settings_from_nvm(nvm, bytes(6), settings_version=4, default_leader=350)
        for version in (1, 2, 3):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, 'Only explicit schema04 v4'):
                s.settings_from_nvm(original, bytes(6), settings_version=version, default_leader=350)

    def test_offline_preflight_rejects_corrupt_source_data(self):
        profile, row = profile_for('main', 216)
        bind(catalog_for(row), profile)
        for kind, error in (('matrix', 'Unsupported keycode'),
                            ('macro', 'Unsupported keycode in macro'),
                            ('rgb', 'RGB flags/padding'),
                            ('core', 'Core NVM configuration')):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                if kind == 'matrix':
                    at = s.DeviceAPI.key_offset(0, s.PHYSICAL[0])
                    nvm[at:at+2] = (0xFFFF).to_bytes(2, 'big')
                elif kind == 'macro':
                    stream = b'\x01\x05' + (0xFFFF).to_bytes(2, 'little') + bytes(16)
                    nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)] = stream
                    nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3] = len(stream).to_bytes(2, 'little')
                elif kind == 'rgb':
                    nvm[29] ^= 1
                else:
                    nvm[2] ^= 1
                backup = backup_at(Path(temp), profile, nvm)
                with self.assertRaisesRegex(ValueError, error):
                    s._plan_restore_offline(backup, profile)

    def test_explicit_transition_cannot_migrate_between_v4_images(self):
        source, sr = profile_for('main', 213)
        target, tr = profile_for('main', 214)
        bind(catalog_for(sr, tr, transitions=[{'source': source['ihx_sha256'],
                                              'target': target['ihx_sha256']}]), source, target)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), source)
            with self.assertRaisesRegex(ValueError, 'migration between images'):
                s._plan_restore_offline(backup, target)


if __name__ == "__main__":
    unittest.main()
