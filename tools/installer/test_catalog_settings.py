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
    if config['nvm_schema'] != p.BUILD_ID:
        nvm, _ = p.migrate_vial_nvm(nvm, p.BUILD_ID, target_build_id=config['nvm_schema'], default_leader=350)
        nvm = bytearray(nvm)
        nvm[s.extensions.SETTINGS_ADDR:s.extensions.SETTINGS_ADDR+24] = (
            s.extensions.settings_record(version=2) if pre_v3 else
            s.extensions.settings_record(version=3, default_leader=350))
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
                'counts': {'layers': 6, 'physical_keys': 83, 'assignments': 498, 'encoder_assignments': 12, 'macros': 16, 'macro_capacity': 8192},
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

    def test_v3_explicit_records_normalize_with_synthetic_packed_marker(self):
        # These artificial bytes exercise codec semantics, not image approval or planning.
        for name, qsid22, default in (('main', 1, 517), ('game', 0, 713)):
            with self.subTest(profile=name, qsid22=qsid22, default=default):
                profile, row = profile_for(name, 171)
                payload = bytearray(profile['payload'])
                marker_offset = 0x28a0 - p.APP_START
                payload[marker_offset:marker_offset+6] = b'AKL\x01' + default.to_bytes(2, 'little')
                code_hash = p.digest(payload[:p.CODE_END-p.APP_START])
                manifest = p.MANIFEST_START-p.APP_START
                payload[manifest+16:manifest+48] = bytes.fromhex(code_hash)
                record = p.NVM_START-p.APP_START+s.extensions.SETTINGS_ADDR
                payload[record:record+24] = s.extensions.settings_record(version=3, default_leader=default)
                profile.update(payload=bytes(payload), code_sha256=code_hash)
                row['settings_identity'] = s.catalog_settings_identity(row['configuration'],
                    profile['ihx_sha256'], code_hash, profile['definition_sha256'],
                    leader_default={'format': 'ak820-leader-default-1', 'milliseconds': default})
                bind(catalog_for(row), profile)
                target_nvm = profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START]
                s.validate_rom(model.WireDevice(profile, target_nvm).rom(), profile,
                               (profile['ihx_sha256'], code_hash))
                image = s._profile_images(profile)[profile['ihx_sha256']]
                start = p.NVM_START - p.APP_START
                nvm = bytearray(profile['payload'][start:start + p.NVM_END - p.NVM_START])
                target_record = s._extensions_from_explicit_record(nvm, version=3, default_leader=default)
                self.assertEqual(target_record['qmk_settings']['23'], default)
                packed_code = profile['payload'][:p.CODE_END-p.APP_START]
                at = 0x28a0
                marker_bytes = packed_code[at-p.APP_START:at-p.APP_START+6]
                linked = {at+i: value for i, value in enumerate(marker_bytes)}
                map_text = f'C:   {at:08X}  {s.ak820_leader_marker.SYMBOL} module\n'
                marker = s.ak820_leader_marker.extract(map_text, linked, packed_code)
                self.assertEqual(p.digest(packed_code), image['code_sha256'])
                self.assertEqual(marker, image['leader_default'])

                values = {'1': 5, '2': 321, '3': 29, '4': 488, '6': 9876,
                          '7': 87, '18': 51, '19': 49, '22': qsid22}
                begin = s.extensions.SETTINGS_ADDR
                tap = bytes.fromhex('0400050000000000c800')
                override = bytes.fromhex('04000500010000000001')
                tap_at = s.extensions.slot_offset('tap_dance', 6)
                override_at = s.extensions.slot_offset('key_overrides', 7)
                nvm[tap_at:tap_at+10] = tap
                nvm[override_at:override_at+10] = override
                nvm[begin:begin+24] = s.extensions.settings_record(values, version=2)
                before = bytes(nvm)
                source = s._extensions_from_explicit_record(nvm, version=2)
                self.assertEqual(source['qmk_settings'], values)
                migrated = s.extensions.normalize_settings(source['qmk_settings'], version=3,
                    source_version=2, default_leader=marker['milliseconds'])
                self.assertEqual(migrated, {**values, '23': marker['milliseconds']})
                encoded = s.extensions.settings_record(migrated, version=3)
                self.assertEqual(s.extensions.decode_settings(encoded, version=3,
                    default_leader=marker['milliseconds']), migrated)
                self.assertEqual(bytes(nvm), before)
                self.assertEqual(source['tap_dance'][6], tap.hex())
                self.assertEqual(source['key_overrides'][7], override.hex())

                current = {**values, '23': 777 if name == 'main' else marker['milliseconds']}
                nvm[begin:begin+24] = s.extensions.settings_record(current, version=3)
                explicit = s._extensions_from_explicit_record(nvm, version=3,
                    default_leader=marker['milliseconds'])
                self.assertEqual(explicit['qmk_settings'], current)
                self.assertEqual(explicit['tap_dance'], source['tap_dance'])
                self.assertEqual(explicit['key_overrides'], source['key_overrides'])
                self.assertEqual(s.extensions.normalize_settings(explicit['qmk_settings'], version=3,
                    source_version=3, default_leader=marker['milliseconds']), current)

    def test_v3_marker_and_explicit_record_negative_controls(self):
        profile, row = profile_for('main', 171)
        bind(catalog_for(row), profile)
        start = p.NVM_START - p.APP_START
        nvm = bytearray(profile['payload'][start:start + p.NVM_END - p.NVM_START])
        packed = profile['payload'][:p.CODE_END-p.APP_START]
        at = 0x28a0
        raw = packed[at-p.APP_START:at-p.APP_START+6]
        code = {at+i: value for i, value in enumerate(raw)}
        text = f'C:   {at:08X}  {s.ak820_leader_marker.SYMBOL} module\n'
        stale = bytearray(packed)
        stale[at-p.APP_START+4] ^= 1
        duplicate = bytearray(packed)
        duplicate[at-p.APP_START+20:at-p.APP_START+26] = raw
        duplicate_code = {**code, **{at+20+i: value for i, value in enumerate(raw)}}
        for args in (('', code, packed), (text + text, code, packed),
                     (text, duplicate_code, bytes(duplicate)), (text, code, bytes(stale)),
                     (text, {k: v for k, v in code.items() if k != at+5}, packed)):
            with self.subTest(kind=args[0][:10]), self.assertRaises(ValueError):
                s.ak820_leader_marker.extract(*args)
        begin = s.extensions.SETTINGS_ADDR
        for fill in (0, 255):
            nvm[begin:begin+24] = bytes((fill,)) * 24
            with self.assertRaisesRegex(ValueError, 'Cannot recover the saved Caps Word language'):
                s._extensions_from_explicit_record(nvm, version=3, default_leader=350)
        valid = s.extensions.settings_record(version=3, default_leader=350)
        for offset in (0, 2, 4, 21, 22):
            invalid = bytearray(valid)
            invalid[offset] ^= 0x80
            nvm[begin:begin+24] = invalid
            with self.subTest(corrupt_offset=offset), self.assertRaises(ValueError):
                s._extensions_from_explicit_record(nvm, version=3, default_leader=350)
        for value in (0, 1001):
            invalid = bytearray(valid)
            invalid[20:22] = value.to_bytes(2, 'little')
            invalid[22:] = s.extensions.binascii.crc_hqx(invalid[:22], 0xffff).to_bytes(2, 'little')
            nvm[begin:begin+24] = invalid
            with self.subTest(invalid_leader=value), self.assertRaises(ValueError):
                s._extensions_from_explicit_record(nvm, version=3, default_leader=350)
        invalid = bytearray(s.extensions.settings_record(version=2))
        invalid[17] = 2
        invalid[22:] = s.extensions.binascii.crc_hqx(invalid[:22], 0xffff).to_bytes(2, 'little')
        nvm[begin:begin+24] = invalid
        with self.assertRaises(ValueError):
            s._extensions_from_explicit_record(nvm, version=2)
        current = s.extensions.decode_settings(s.extensions.settings_record(version=3, default_leader=350))
        with self.assertRaisesRegex(ValueError, 'downgrade'):
            s.extensions.normalize_settings(current, version=2, source_version=3)
        with self.assertRaises(ValueError):
            s.extensions.decode_settings(s.extensions.settings_record(version=2), version=3, default_leader=None)
        bad = catalog_for(row, transitions=[{'source': 'f' * 64, 'target': profile['ihx_sha256']}])
        with self.assertRaisesRegex(ValueError, 'transition'):
            s._catalog_images(bad)

    def test_v3_plan_stop_precedes_transition_authorization(self):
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

    def test_offline_v3_transitions_and_public_refusal(self):
        for version in (1, 2, 3):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as temp:
                source, sr = (profile_for('main', 183) if version == 3 else pre_v3_profile_for('main', 183))
                target, tr = profile_for('main', 184)
                target_payload = bytearray(target['payload'])
                marker = 0x28a0 - p.APP_START
                target_payload[marker+4:marker+6] = (517).to_bytes(2, 'little')
                target_code = p.digest(target_payload[:p.CODE_END-p.APP_START])
                manifest = p.MANIFEST_START - p.APP_START
                target_payload[manifest+16:manifest+48] = bytes.fromhex(target_code)
                target_record = p.NVM_START - p.APP_START + s.extensions.SETTINGS_ADDR
                target_payload[target_record:target_record+24] = s.extensions.settings_record(version=3, default_leader=517)
                target.update(payload=bytes(target_payload), code_sha256=target_code)
                tr['settings_identity'] = s.catalog_settings_identity(tr['configuration'], target['ihx_sha256'], target_code, target['definition_sha256'], leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 517})
                if version == 1:
                    config = s.ak820_profiles._configuration('main', s.ak820_profiles.PROFILES['main'])
                    sr['configuration'] = config
                    sr['settings_identity'] = s._settings_identity(config, source['ihx_sha256'], source['code_sha256'], source['definition_sha256'], combo_actions=['caps-word-toggle'], macro_layer_tap=True)
                start = p.NVM_START - p.APP_START + s.extensions.SETTINGS_ADDR
                payload = bytearray(source['payload'])
                all_values = {'1': 7, '2': 300, '4': 175, '7': 500, '18': 50, '19': 77,
                              '3': 29, '6': 12345, '22': 1, '23': 375}
                values = {str(key): all_values[str(key)] for key in s.extensions.fields_for(version)}
                record = s.extensions.settings_record(values, version=version)
                if version == 3:
                    self.assertEqual(record.hex(), '51530311ff072c01f40132004d00af001d013930770101c0')
                payload[start:start+24] = record
                source['payload'] = bytes(payload)
                edge = {'source': source['ihx_sha256'], 'target': target['ihx_sha256']}
                catalog = catalog_for(sr, tr, transitions=[edge])
                bind(catalog, source, target)
                backup = backup_at(Path(temp), source)
                if version != 3:
                    with self.assertRaisesRegex(ValueError, 'Earlier settings records are ineligible'):
                        s._plan_restore_offline(backup, target)
                    continue
                plan = s._plan_restore_offline(backup, target)
                self.assertEqual(plan['extension_data']['qmk_settings'], all_values)
                with self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                    s.plan_restore(backup, target)
                target_nvm = bytearray(target['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                for erased in (0, 255):
                    target_nvm[s.extensions.SETTINGS_ADDR:s.extensions.SETTINGS_ADDR+24] = bytes([erased])*24
                    with self.subTest(target_erased=erased), self.assertRaisesRegex(ValueError, 'Cannot recover the saved Caps Word language'):
                        s._plan_restore_offline(backup, target, target_nvm)
                target['settings_transitions'] = []
                with self.assertRaisesRegex(ValueError, 'explicitly reviewed'):
                    s._plan_restore_offline(backup, target)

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

    def test_offline_v3_rechecks_backup_and_both_encoder_directions(self):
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

    def test_offline_v3_rejects_unrestorable_source_data(self):
        source, sr = profile_for('main', 189)
        target, tr = profile_for('game', 190)
        tr['settings_identity'] = s.catalog_settings_identity(tr['configuration'], target['ihx_sha256'],
            target['code_sha256'], target['definition_sha256'], combo_actions=[],
            leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 350})
        bind(catalog_for(sr, tr, transitions=[{'source': source['ihx_sha256'],
                                             'target': target['ihx_sha256']}]), source, target)
        for kind, error in (('matrix', 'Unsupported keycode'), ('macro', 'Unsupported keycode in macro'),
                            ('combo', 'Caps Word Combo'), ('rgb', 'RGB flags/padding'),
                            ('core', 'Core NVM configuration')):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                nvm = bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                if kind == 'matrix':
                    at = s.DeviceAPI.key_offset(0, s.PHYSICAL[0])
                    nvm[at:at+2] = (0x7C58).to_bytes(2, 'big')
                elif kind == 'macro':
                    stream = b'\x01\x05' + (0x7C58).to_bytes(2, 'little') + bytes(16)
                    nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)] = stream
                    nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3] = len(stream).to_bytes(2, 'little')
                elif kind == 'combo':
                    nvm[0x658:0x662] = s.DeviceAPI.stored_combo(bytes.fromhex('0400050000000000737c'))
                elif kind == 'rgb':
                    nvm[29] ^= 1
                else:
                    nvm[2] ^= 1
                backup = backup_at(Path(temp), source, nvm)
                with self.assertRaisesRegex(ValueError, error):
                    s._plan_restore_offline(backup, target)

    def test_offline_v3_inactive_tables_must_match(self):
        for name, kind, raw in (('game', 'tap_dance', '0400050000000000c800'),
                                ('mmo', 'key_overrides', '04000500010000000001')):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                profile, row = profile_for(name, 188)
                bind(catalog_for(row), profile)
                nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                at = s.extensions.slot_offset(kind, 0)
                nvm[at:at+10] = bytes.fromhex(raw)
                backup = backup_at(Path(temp), profile, nvm)
                with self.assertRaisesRegex(ValueError, 'Inactive module data differs'):
                    s._plan_restore_offline(backup, profile)
                plan = s._plan_restore_offline(backup, profile, nvm)
                self.assertEqual(plan['extension_data'][kind][0], raw)

    def test_offline_v3_boundaries_and_inactive_setting(self):
        for name, value in (('main', 1), ('main', 1000), ('game', 1)):
            with self.subTest(name=name, leader=value), tempfile.TemporaryDirectory() as temp:
                profile, row = profile_for(name, 185)
                bind(catalog_for(row), profile)
                nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                start = s.extensions.SETTINGS_ADDR
                values = s.extensions.decode_settings(bytes(nvm[start:start+24]))
                values['23'] = value
                nvm[start:start+24] = s.extensions.settings_record(values, version=3)
                backup = backup_at(Path(temp), profile, nvm)
                if name == 'game':
                    with self.assertRaisesRegex(ValueError, 'Inactive QMK setting differs'):
                        s._plan_restore_offline(backup, profile)
                else:
                    plan = s._plan_restore_offline(backup, profile)
                    self.assertEqual(plan['extension_data']['qmk_settings']['23'], value)

    def test_v3_synthetic_identity_and_erased_record_fail_closed(self):
        profile, row = profile_for('main', 171)
        bind(catalog_for(row), profile)
        image = s._profile_images(profile)[profile['ihx_sha256']]
        self.assertEqual(image['leader_default']['milliseconds'], 350)
        for default in (None, {'format': 'ak820-leader-default-1', 'milliseconds': 0},
                        {'format': 'ak820-leader-default-1', 'milliseconds': 1001}):
            bad = copy.deepcopy(row)
            bad['settings_identity']['leader_default'] = default
            with self.subTest(default=default), self.assertRaises(ValueError):
                s._catalog_images(catalog_for(bad))
        with self.assertRaisesRegex(ValueError, 'Invalid exact-image Leader default'):
            s.catalog_settings_identity(row['configuration'], profile['ihx_sha256'],
                profile['code_sha256'], profile['definition_sha256'])
        nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        for version in (1, 2):
            nvm[s.extensions.SETTINGS_ADDR:s.extensions.SETTINGS_ADDR+24] = s.extensions.settings_record(version=version)
            with self.subTest(older_version=version), self.assertRaisesRegex(ValueError, 'version differs'):
                s.settings_from_nvm(nvm, s.rgb_wire(nvm[24:32], image=image),
                                    settings_version=3, default_leader=350)
        for fill in (0, 255):
            nvm[s.extensions.SETTINGS_ADDR:s.extensions.SETTINGS_ADDR+24] = bytes([fill]) * 24
            with self.subTest(fill=fill), self.assertRaisesRegex(ValueError, 'Cannot recover the saved Caps Word language'):
                s.settings_from_nvm(nvm, s.rgb_wire(nvm[24:32], image=image),
                                    settings_version=3, default_leader=350)
            for version in (None, 2, 3):
                with self.subTest(fill=fill, version=version), self.assertRaisesRegex(ValueError, 'Cannot recover the saved Caps Word language'):
                    s._extensions_from_explicit_record(nvm, version=version, default_leader=350)

    def test_v3_offline_plan_preserves_explicit_english_setting(self):
        profile, row = profile_for('main', 191)
        bind(catalog_for(row), profile)
        nvm = bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        start = s.extensions.SETTINGS_ADDR
        values = s.extensions.decode_settings(bytes(nvm[start:start+24]), version=3, default_leader=350)
        values['22'] = 0
        nvm[start:start+24] = s.extensions.settings_record(values, version=3)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), profile, nvm)
            self.assertEqual(backup['settings']['extensions']['qmk_settings']['22'], 0)
            self.assertEqual(s._plan_restore_offline(backup, profile)['extension_data']['qmk_settings']['22'], 0)

    def test_v3_inactive_leader_still_has_authenticated_storage_default(self):
        profile, row = profile_for('game', 172)
        bind(catalog_for(row), profile)
        image = s._profile_images(profile)[profile['ihx_sha256']]
        self.assertNotIn('leader', image['features'])
        self.assertNotIn(23, row['configuration']['runtime_qmk_settings'])
        self.assertEqual(image['leader_default']['milliseconds'], 350)
        malformed = copy.deepcopy(row)
        malformed['settings_identity']['leader_default']['milliseconds'] = True
        with self.assertRaises(ValueError):
            s._catalog_images(catalog_for(malformed))

    def test_explicit_transition_cannot_downgrade_settings_record(self):
        source, source_row = profile_for('main', 121)
        target, target_row = pre_v3_profile_for('main', 122)
        config = s.ak820_profiles._configuration('main', s.ak820_profiles.PROFILES['main'])
        target_row['configuration'] = config
        target_row['settings_identity'] = s._settings_identity(config, target['ihx_sha256'],
            target['code_sha256'], target['definition_sha256'], combo_actions=['caps-word-toggle'], macro_layer_tap=True)
        payload = bytearray(target['payload'])
        begin = p.NVM_START-p.APP_START+0x6a8
        payload[begin:begin+24] = s.extensions.settings_record(version=1)
        target['payload'] = bytes(payload)
        edge = {'source': source['ihx_sha256'], 'target': target['ihx_sha256']}
        bind(catalog_for(source_row, target_row, transitions=[edge]), source, target)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), source)
            original = (Path(temp)/'settings.json').read_bytes()
            with self.assertRaisesRegex(ValueError, 'downgrade'):
                s.plan_restore(backup, target)
            with self.assertRaisesRegex(ValueError, 'downgrade'):
                s._plan_restore_offline(backup, target)
            self.assertEqual((Path(temp)/'settings.json').read_bytes(), original)

    def test_historical_main_survives_current_composition_change(self):
        profiles = s.ak820_profiles
        # Build the historical row under its original composition, even after
        # the real current MAIN has changed.
        old_features = profiles.historical_configuration('main')['optional_features']
        with patch.dict(profiles.PROFILES, main=tuple(old_features)):
            old, row = pre_v3_profile_for('main', 112)
        row['configuration'] = profiles.historical_configuration('main')
        row['settings_identity'] = s._settings_identity(row['configuration'], old['ihx_sha256'], old['code_sha256'], old['definition_sha256'], combo_actions=[], macro_layer_tap=False)
        old_nvm = bytearray(old['payload'])
        begin = s.pack.NVM_START-s.pack.APP_START+0x6a8
        old_nvm[begin:begin+24] = s.extensions.settings_record(version=1)
        old['payload'] = bytes(old_nvm)
        del row['settings_identity']['combo_actions']
        row['settings_identity']['supported_keycodes'] = [
            code for code in row['settings_identity']['supported_keycodes']
            if not s.macro_layer_tap_keycode(code)]
        del row['settings_identity']['macro_layer_tap']
        with patch.dict(profiles.PROFILES, main=tuple(old_features) + ('gui-lock', 'auto-shift')):
            new, current = pre_v3_profile_for('main', 113)
            catalog = catalog_for(current, transitions=[
                {'source': old['ihx_sha256'], 'target': new['ihx_sha256']}])
            catalog['historical_profiles'] = [row]
            bind(catalog, old, new)
            image = s._profile_images(new)[old['ihx_sha256']]
            self.assertEqual(s._image_configuration(image)['runtime_qmk_settings'], [1, 2, 7, 18, 19])
            for code in (0x7009, 0x7C13, 0x40F0):
                self.assertFalse(s.image_keycode_supported(code, image))
                self.assertTrue(s.image_keycode_supported(code, new['compatible_images'][new['ihx_sha256']]))
            with tempfile.TemporaryDirectory() as temp:
                saved = backup_at(Path(temp), old)
                self.assertIsNotNone(s.plan_restore(saved, new))
                api = Mock()
                data = saved['settings']['extensions']
                api.settings_query.return_value = [1, 2, 7, 18, 19]
                api.get_setting.side_effect = lambda qsid: data['qmk_settings'][str(qsid)]
                api.dynamic_entry_counts.return_value = (0, 8, 8)
                api.get_extension.side_effect = lambda kind, index: bytes.fromhex(data[kind][index])
                api.combo_count.return_value = 8
                api.get_combo.side_effect = lambda index: bytes.fromhex(saved['settings']['combos']['entries_hex'][index])
                keys = {(r['layer'], r['row'], r['column']): r['keycode'] for r in saved['settings']['keys']}
                encoders = {(r['layer'], r['direction']): r['keycode'] for r in saved['settings']['encoders']}
                api.get_key.side_effect = lambda layer, coordinate: keys[(layer, *coordinate)]
                api.get_encoder.side_effect = lambda layer, direction: encoders[layer, direction]
                api.get_layout_options.return_value = saved['settings']['layout_options']
                stream = bytes.fromhex(saved['settings']['macros']['data_hex'])
                api.macros.return_value = stream + bytes(8192-len(stream))
                api.rgb_mode.return_value = bytes.fromhex(saved['settings']['rgb']['current_mode_hex'])
                s._check_getters(api, saved['settings'], image)
                self.assertEqual([call.args[0] for call in api.get_setting.call_args_list], [1, 2, 7, 18, 19])
            bad = copy.deepcopy(catalog)
            bad['profiles'][0]['configuration'] = row['configuration']
            with self.assertRaises(ValueError): s._catalog_images(bad)
            bad = copy.deepcopy(catalog)
            bad['historical_profiles'][0]['configuration']['optional_features'].append('gui-lock')
            with self.assertRaises(ValueError): s._catalog_images(bad)
            with self.assertRaises(ValueError):
                s.catalog_settings_identity(row['configuration'], '1'*64, '2'*64, '3'*64)

    def test_macro_layer_tap_exact_image_contract(self):
        new, row = pre_v3_profile_for('main', 110)
        old, oldrow = pre_v3_profile_for('main', 111)
        identity = oldrow['settings_identity']
        identity['supported_keycodes'] = [code for code in identity['supported_keycodes']
                                          if not s.macro_layer_tap_keycode(code)]
        del identity['macro_layer_tap']
        catalog = catalog_for(row, oldrow, transitions=[
            {'source': new['ihx_sha256'], 'target': old['ihx_sha256']}])
        bind(catalog, new, old)
        image = new['compatible_images'][new['ihx_sha256']]
        old_image = old['compatible_images'][old['ihx_sha256']]
        codes = {layer << 8 | tap for layer in range(0x40, 0x46) for tap in range(0xF0, 0x100)}
        self.assertEqual(len(codes), 96)
        for code in codes:
            self.assertTrue(s.image_keycode_supported(code, image))
            self.assertFalse(s.image_keycode_supported(code, old_image))
            for context in ('encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'):
                self.assertFalse(s.image_keycode_supported(code, image, context=context))
        for code in (0x40EF, 0x46F0, 0x4FFF, 0x20F0, 0xF0):
            self.assertFalse(s.keycode_supported(code))
        for bad_value in (1, None, 'true', []):
            bad = copy.deepcopy(catalog)
            bad['profiles'][0]['settings_identity']['macro_layer_tap'] = bad_value
            with self.assertRaises(ValueError): s._catalog_images(bad)
        bad = copy.deepcopy(catalog)
        bad['profiles'][1]['settings_identity']['supported_keycodes'].append(0x40F0)
        with self.assertRaises(ValueError): s._catalog_images(bad)
        nvm = bytearray(new['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        offset = s.DeviceAPI.key_offset(0, (0, 0))
        nvm[offset:offset+2] = bytes.fromhex('40f0')
        with tempfile.TemporaryDirectory() as temp:
            saved = backup_at(Path(temp), new, nvm)
            self.assertIsNotNone(s.plan_restore(saved, new))
            with self.assertRaisesRegex(ValueError, 'Unsupported keycode'):
                s.plan_restore(saved, old)
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'backup source'):
                backup_at(Path(temp), old, nvm)
        nvm[offset:offset+2] = bytes(2)
        stream = bytes.fromhex('0105f040') + bytes(16)
        nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)] = stream
        nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3] = len(stream).to_bytes(2, 'little')
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'backup source macro'):
                backup_at(Path(temp), new, nvm)

    def test_all_curated_contracts_exact_and_no_release_approval(self):
        self.assertIn('main', s.ak820_profiles.RELEASE_PROFILES)
        self.assertEqual(s.ak820_profiles.DEFAULT_PROFILE, 'main')
        for i, name in enumerate(s.ak820_profiles.RELEASE_PROFILES, 20):
            with self.subTest(name=name):
                profile, row = profile_for(name, i)
                catalog = catalog_for(row)
                bind(catalog, profile)
                self.assertEqual(s._profile_images(profile)[profile['ihx_sha256']]['build_id'], profile['schema'])
                self.assertNotIn('release_approved', row['settings_identity'])
                self.assertIs(row['settings_identity']['macro_layer_tap'], True)
                self.assertEqual(sum(s.macro_layer_tap_keycode(code) for code in
                                     row['settings_identity']['supported_keycodes']), 96)
                self.assertEqual(row['settings_identity']['supported_keycodes'], sorted(set(row['settings_identity']['supported_keycodes'])))
                with tempfile.TemporaryDirectory() as temp:
                    backup = backup_at(Path(temp), profile)
                    self.assertEqual(s._plan_restore_offline(backup, profile)['key_count'], 498)
                    with self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                        s.plan_restore(backup, profile)
        for i, name in enumerate(s.ak820_profiles.RELEASE_PROFILES, 20):
            with self.subTest(pre_v3=name), tempfile.TemporaryDirectory() as temp:
                profile, row = pre_v3_profile_for(name, i)
                bind(catalog_for(row), profile)
                backup = backup_at(Path(temp), profile)
                self.assertEqual(len(backup['settings']['keys']), 498)
                self.assertEqual(s.plan_restore(backup, profile)['key_count'], 498)

    def test_caps_word_combo_exact_image_migration_and_old_target_stop(self):
        source, sr = pre_v3_profile_for('main', 101)
        target, tr = pre_v3_profile_for('main', 102)
        old, oldrow = pre_v3_profile_for('main', 103)
        del oldrow['settings_identity']['combo_actions']
        catalog = catalog_for(sr, tr, oldrow, transitions=[
            {'source': source['ihx_sha256'], 'target': target['ihx_sha256']},
            {'source': source['ihx_sha256'], 'target': old['ihx_sha256']}])
        bind(catalog, source, target, old)
        self.assertEqual(old['compatible_images'][old['ihx_sha256']]['combo_actions'], [])
        nvm = bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        data = bytes.fromhex('0400050000000000737c')
        nvm[0x658:0x662] = s.DeviceAPI.stored_combo(data)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saved = backup_at(root, source, nvm)
            self.assertEqual(s.plan_restore(saved, target)['combo_entries'][0], data.hex())
            before_dir = root/'before'; before_dir.mkdir()
            before = backup_at(before_dir, old)
            api = Mock(allow_writes=True, _operation_lock=threading.RLock(), _restore_active=False, _guard_active=False)
            with self.assertRaisesRegex(ValueError, 'Caps Word Combo'):
                s.restore_settings(api, saved, old, target_backup=before)
            self.assertEqual(api.mock_calls, [call._invalidate_write_identity()])
        # An old source cannot claim this action merely because the reader knows it.
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'Caps Word Combo'):
                backup_at(Path(temp), old, nvm)

    def test_typed_historical_profiles_remain_strict_and_source_only(self):
        old, row = pre_v3_profile_for('main', 104)
        new, current = pre_v3_profile_for('main', 105)
        del row['settings_identity']['combo_actions']
        catalog = catalog_for(current, transitions=[{'source':old['ihx_sha256'], 'target':new['ihx_sha256']}])
        catalog['historical_profiles'] = [row]
        images = s._catalog_images(catalog)
        self.assertEqual(images[old['ihx_sha256']]['combo_actions'], [])
        self.assertEqual(images[new['ihx_sha256']]['combo_actions'], ['caps-word-toggle'])
        for change in (lambda r:r['settings_identity'].update(combo_actions=['future']),
                       lambda r:r['settings_identity'].update(extra=True),
                       lambda r:r['settings_identity']['supported_keycodes'].append(65535)):
            bad = copy.deepcopy(catalog); change(bad['historical_profiles'][0])
            with self.assertRaises(ValueError): s._catalog_images(bad)
        bad = copy.deepcopy(catalog); bad['historical_profiles'].append(copy.deepcopy(row))
        with self.assertRaises(ValueError): s._catalog_images(bad)
        bad = copy.deepcopy(catalog); bad['settings_transitions'].append({'source':new['ihx_sha256'], 'target':old['ihx_sha256']})
        with self.assertRaisesRegex(ValueError, 'Unknown settings transition'): s._catalog_images(bad)
        bind(catalog, old, new)
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNotNone(s.plan_restore(backup_at(Path(temp), old), new))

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

    def test_reviewed_transition_does_not_override_module_or_schema(self):
        work, wr = pre_v3_profile_for('main', 40); mouse, mr = pre_v3_profile_for('game', 41)
        transition = {'source': work['ihx_sha256'], 'target': mouse['ihx_sha256']}
        catalog = catalog_for(wr,mr); bind(catalog,work,mouse)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp); backup=backup_at(path,work)
            self.assertIsNotNone(s.plan_restore(backup,work))
            with self.assertRaisesRegex(ValueError,'explicitly reviewed'): s.plan_restore(backup,mouse)
            catalog['settings_transitions'].append(transition)
            self.assertIsNotNone(s.plan_restore(backup,mouse))
        nvm=bytearray(work['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        at=s.DeviceAPI.key_offset(0,s.PHYSICAL[0]);nvm[at:at+2]=(0x7C58).to_bytes(2,'big')
        with tempfile.TemporaryDirectory() as temp:
            backup=backup_at(Path(temp),work,nvm)
            with self.assertRaisesRegex(ValueError,'Unsupported keycode'): s.plan_restore(backup,mouse)
        legacy, lr = legacy_profile_for('work', 42)
        typed, tr = pre_v3_profile_for('main', 43)
        catalog = catalog_for(lr, tr, transitions=[
            {'source': legacy['ihx_sha256'], 'target': typed['ihx_sha256']},
            {'source': typed['ihx_sha256'], 'target': legacy['ihx_sha256']}])
        bind(catalog, legacy, typed)
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), legacy)
            self.assertIsNotNone(s.plan_restore(backup, typed)['extension_data'])
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp), typed)
            with self.assertRaisesRegex(ValueError, 'downgrade'):
                s.plan_restore(backup, legacy)

    def test_unsupported_encoder_and_macro_actions_block_preflight(self):
        for name, code, context in [('main',0x7C58,'encoder'), ('typing',0x7C13,'encoder'),
                                     ('creative',0x5700,'encoder'), ('main',0x7C58,'macro')]:
            with self.subTest(name=name,context=context):
                profile,row=pre_v3_profile_for(name,60);bind(catalog_for(row),profile)
                nvm=bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                if context=='encoder':
                    at=s.DeviceAPI.encoder_offset(0,0);nvm[at:at+2]=code.to_bytes(2,'big')
                else:
                    stream=b'\1\5'+code.to_bytes(2,'little')+bytes(16)
                    nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)]=stream
                    nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3]=len(stream).to_bytes(2,'little')
                with tempfile.TemporaryDirectory() as temp:
                    backup=backup_at(Path(temp),profile,nvm)
                    with self.assertRaisesRegex(ValueError,'Unsupported keycode'):s.plan_restore(backup,profile)

    def test_dynamic_macro_controls_require_physical_matrix_for_every_opcode(self):
        profile,row=pre_v3_profile_for('main',63);bind(catalog_for(row),profile)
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
                        with self.assertRaisesRegex(ValueError,'Unsupported keycode'):s.plan_restore(backup,profile)

    def test_key_override_macro_controls_accept_tap_and_reject_down_up(self):
        profile,row=pre_v3_profile_for('main',64);bind(catalog_for(row),profile)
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
                        if opcode==5:self.assertIsNotNone(s.plan_restore(backup,profile))
                        else:
                            with self.assertRaisesRegex(ValueError,'Unsupported keycode in macro'):s.plan_restore(backup,profile)

    def test_macro_module_keycode_cannot_cross_profile_even_with_transition(self):
        source,sr=pre_v3_profile_for('game',61);target,tr=pre_v3_profile_for('typing',62)
        catalog=catalog_for(sr,tr,transitions=[{'source':source['ihx_sha256'],'target':target['ihx_sha256']}])
        bind(catalog,source,target)
        nvm=bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        stream=bytes.fromhex('01050970')+bytes(16)
        nvm[p.MACRO_ADDR:p.MACRO_ADDR+len(stream)]=stream
        nvm[p.MACRO_BUSY_ADDR+1:p.MACRO_BUSY_ADDR+3]=len(stream).to_bytes(2,'little')
        with tempfile.TemporaryDirectory() as temp:
            backup=backup_at(Path(temp),source,nvm)
            self.assertIsNotNone(s.plan_restore(backup,source))
            with self.assertRaisesRegex(ValueError,'Unsupported keycode in macro'):s.plan_restore(backup,target)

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

    def test_reactive_mode_translates_between_direct_and_no_direct_enums(self):
        for source_name,target_name,enum in [('typing','main',5),('main','typing',6)]:
            source,row = pre_v3_profile_for(source_name,61)
            target,target_row = pre_v3_profile_for(target_name,62)
            edge = {'source': source['ihx_sha256'], 'target': target['ihx_sha256']}
            bind(catalog_for(row,target_row,transitions=[edge]),source,target)
            nvm = bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
            nvm[24] = enum*4+1
            with tempfile.TemporaryDirectory() as temp:
                backup = backup_at(Path(temp),source,nvm)
                plan = s.plan_restore(backup,target)
                self.assertEqual(int.from_bytes(plan['rgb_saved_mode'][:2],'little'),31)

    def test_direct_palette_is_blocked_before_restore_into_no_direct_image(self):
        source,row = pre_v3_profile_for('main',63)
        target,target_row = pre_v3_profile_for('typing',64)
        edge = {'source':source['ihx_sha256'],'target':target['ihx_sha256']}
        bind(catalog_for(row,target_row,transitions=[edge]),source,target)
        nvm = bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
        nvm[24] = 5*4+1
        with tempfile.TemporaryDirectory() as temp:
            backup = backup_at(Path(temp),source,nvm)
            with self.assertRaisesRegex(ValueError,'unsupported by the selected target'):
                s.plan_restore(backup,target)
            target_dir = Path(temp)/'target-snapshot'
            target_dir.mkdir()
            before = backup_at(target_dir,target)
            api = Mock(allow_writes=True, _operation_lock=threading.RLock(), _restore_active=False, _guard_active=False)
            with self.assertRaisesRegex(ValueError,'unsupported by the selected target'):
                s.restore_settings(api,backup,target,target_backup=before)
            self.assertEqual(api.mock_calls, [call._invalidate_write_identity()])

    def test_known_beta1_work_source_requires_exact_pins_and_explicit_transition(self):
        # These are historical image descriptors, not invented ROM contents.
        source = {'ihx_sha256': '652ee9b583a285cea779d3937b8bcd84035e391d823d71d8ea1d34db2fdef880',
                  'code_sha256': 'a7ad972f47acff20f3492ed846f5c6ca0825d43de263f26cc9328069a27cdd10'}
        for index, name in enumerate(s.ak820_profiles.RELEASE_PROFILES, 65):
            target, row = profile_for(name, index)
            edge = {'source': source['ihx_sha256'], 'target': target['ihx_sha256']}
            catalog = catalog_for(row, transitions=[edge])
            with self.subTest(target=name):
                with self.assertRaisesRegex(ValueError, 'Unknown settings transition'):
                    s._catalog_images(catalog)
                catalog['historical_sources'] = [copy.deepcopy(source)]
                images = s._catalog_images(catalog)
                legacy = images[s.WORK_IHX]
                self.assertEqual(legacy, s._legacy_images()[s.WORK_IHX])
                self.assertEqual(legacy['build_id'], p.BUILD_ID)
                self.assertEqual(images[target['ihx_sha256']]['build_id'], p.EXTENSION_BUILD_ID)
                self.assertNotIn('supported_keycodes', legacy)
                self.assertNotIn('profile', legacy)
                self.assertNotIn('qmk-settings', legacy['features'])
                catalog['historical_sources'][0]['code_sha256'] = '0' * 64
                with self.assertRaisesRegex(ValueError, 'historical settings source'):
                    s._catalog_images(catalog)


    def test_pinned_alpha2_source_requires_explicit_descriptor_and_edge(self):
        target,row = profile_for('main',91)
        source = s.SUPPORTED_IHX
        edge = {'source':source,'target':target['ihx_sha256']}
        catalog = catalog_for(row,transitions=[edge])
        with self.assertRaisesRegex(ValueError,'Unknown settings transition'):
            s._catalog_images(catalog)
        descriptor = {'ihx_sha256':source,'code_sha256':s._legacy_images()[source]['code_sha256']}
        catalog['historical_sources'] = [descriptor]
        self.assertEqual(s._catalog_images(catalog)[source],s._legacy_images()[source])
        catalog['historical_sources'].append(copy.deepcopy(descriptor))
        with self.assertRaisesRegex(ValueError,'duplicate historical'):
            s._catalog_images(catalog)
        catalog['historical_sources'] = [{'ihx_sha256':'f'*64,'code_sha256':'e'*64}]
        with self.assertRaisesRegex(ValueError,'Unknown or duplicate historical'):
            s._catalog_images(catalog)

    def test_fabricated_approval_stops_before_write(self):
        # Snapshot inputs are synthetic; the approval verifier itself is not mocked.
        import test_release_snapshot as release_tests
        case = release_tests.SnapshotTests('test_success_snapshot_and_path_wrapper')
        case.setUp()
        try:
            case.approval.write_text('{}', encoding='utf-8')
            output = case.root / 'wire-output'
            output.mkdir()
            wire = Mock()
            api = s.DeviceAPI({}, output, lambda: wire, allow_writes=True,
                              verification=(case.bundle, case.root / 'session', case.approval))
            try:
                with patch('ak820_device_protocol._installer', return_value=release_tests.app), \
                     patch.object(release_tests.app, 'BUNDLE'), patch.object(release_tests.app, 'APPROVAL'), \
                     patch.object(release_tests.app, 'RELEASE'):
                    with self.assertRaisesRegex(ValueError, 'Approval does not match exact release bytes'):
                        api.exchange(api.packet(9))
                wire.raw.assert_not_called()
            finally:
                api.close()
        finally:
            case.doCleanups()

    def test_restore_reapplies_saved_controls_without_rewriting_v1_or_v2(self):
        for record_version in (1,2):
            with self.subTest(record_version=record_version), tempfile.TemporaryDirectory() as temp:
                root=Path(temp)
                profile,row=pre_v3_profile_for('main',123)
                bind(catalog_for(row),profile)
                nvm=bytearray(profile['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                nvm[0x6a8:0x6c0]=s.extensions.settings_record(version=record_version)
                for index in range(8):
                    begin=0x658+index*10
                    nvm[begin:begin+10]=s.DeviceAPI.stored_combo(bytes(10))
                saved=backup_at(root,profile,nvm)
                raw=model.WireDevice(profile,bytes(nvm))
                raw.runtime_controls={3:0,22:1}
                (root/'wire').mkdir()
                api=s.DeviceAPI(profile,root/'wire',lambda:raw,allow_writes=True,verification=())
                api.settings_query=Mock(return_value=row['configuration']['runtime_qmk_settings'])
                api.get_setting=lambda qsid:s.extensions.decode_settings(bytes(raw.nvm[0x6a8:0x6c0]),version=2)[str(qsid)]
                api.dynamic_entry_counts=Mock(return_value=(8,8,8))
                api.get_extension=lambda kind,index:bytes(raw.nvm[s.extensions.slot_offset(kind,index):s.extensions.slot_offset(kind,index)+10])
                try:
                    # Synthetic approval lookup; live ROM validation and restore checks remain real.
                    with patch('ak820_device_protocol.time.sleep'), \
                         patch('ak820_device_protocol._approved_write_profile', return_value=(s, profile)):
                        result=s.restore_settings(api,saved,profile,target_backup=saved)
                    self.assertTrue(result['verified'])
                    self.assertEqual(raw.runtime_controls,{3:1,22:0})
                    self.assertEqual(bytes(raw.nvm),bytes(nvm))
                    self.assertEqual([int.from_bytes(packet[2:4],'little') for packet in raw.writes if packet[:2]==bytes([254,11])],[3,22])
                finally:api.close()

    def test_restore_and_final_verification_translate_rgb_enum_both_directions(self):
        for source_name,target_name,source_enum,target_enum in [('main','typing',6,5),('typing','main',5,6)]:
            for enabled in (0,1):
                with self.subTest(source=source_name,target=target_name,enabled=enabled), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    source,row = pre_v3_profile_for(source_name,71)
                    target,target_row = pre_v3_profile_for(target_name,72)
                    edge = {'source':source['ihx_sha256'],'target':target['ihx_sha256']}
                    bind(catalog_for(row,target_row,transitions=[edge]),source,target)
                    nvm = bytearray(source['payload'][p.NVM_START-p.APP_START:p.NVM_END-p.APP_START])
                    nvm[24] = source_enum*4+enabled
                    saved_dir,target_dir = root/'source',root/'target'
                    saved_dir.mkdir();target_dir.mkdir()
                    saved = backup_at(saved_dir,source,nvm)
                    before = backup_at(target_dir,target)
                    target_nvm = before['nvm']
                    raw = model.WireDevice(target,target_nvm)
                    raw.mode_ids = ({1:2,2:6,3:13,4:14,5:31} if target_name=='typing' else {1:2,2:6,3:13,4:14,5:1,6:31})
                    (root/'wire').mkdir()
                    api = s.DeviceAPI(target,root/'wire',lambda:raw,allow_writes=True,verification=())
                    config = target_row['configuration']
                    api.settings_query = Mock(return_value=config['runtime_qmk_settings'])
                    api.get_setting = lambda qsid:s.extensions.decode_settings(bytes(raw.nvm[0x6a8:0x6c0]))[str(qsid)]
                    api.dynamic_entry_counts = Mock(return_value=(8 if 'tap-dance' in config['optional_features'] else 0,8,8))
                    api.get_extension = lambda kind,index:bytes(raw.nvm[s.extensions.slot_offset(kind,index):s.extensions.slot_offset(kind,index)+10])
                    try:
                        # Synthetic approval lookup; live ROM validation and restore checks remain real.
                        with patch('ak820_device_protocol.time.sleep'), \
                             patch('ak820_device_protocol._approved_write_profile', return_value=(s, target)):
                            result = s.restore_settings(api,saved,target,target_backup=before)
                        self.assertTrue(result['verified'])
                        self.assertEqual(raw.nvm[24],target_enum*4+enabled)
                        self.assertTrue(any(packet[0]==9 for packet in raw.writes))
                        with patch('ak820_device_protocol.time.sleep'):
                            self.assertTrue(s.verify_restore(api,saved,target)['verified'])
                    finally:
                        api.close()

    def test_loader_constructs_schema03_and_rejects_wrong_actual_code(self):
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
            with patch.object(p,'validate_native'),patch.object(s.diagnostic,'diagnostic_build',return_value=code),patch.object(p,'read_symbols',return_value={}),patch.object(p,'migrate',return_value=(model.base_nvm(),{})),patch.object(p,'nvm_for_target', wraps=p.nvm_for_target) as converted,patch.object(p,'pack',return_value=profile['payload']) as packed:
                with self.assertRaisesRegex(ValueError, 'qualification and identity gates are pending'):
                    s.load_profile(bundle,profile['backup'],trusted_catalog=catalog_for(row))
                offline = s._load_profile_offline(bundle, profile['backup'], trusted_catalog=catalog_for(row))
                self.assertEqual(offline['code_sha256'], profile['code_sha256'])
                self.assertEqual(packed.call_args.kwargs['target_build_id'],s.extensions.SCHEMA)
                self.assertEqual(converted.call_args.kwargs['map_bytes'], mapfile.read_bytes())
                converted_nvm = packed.call_args.args[3]
                values = s._extensions_from_explicit_record(converted_nvm, version=3, default_leader=350)['qmk_settings']
                self.assertEqual((values['22'], values['23']), (1, 350))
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


if __name__ == '__main__': unittest.main()
