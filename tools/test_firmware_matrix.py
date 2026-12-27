#!/usr/bin/env python3
"""Curated candidate coverage, selection and fail-closed status tests."""
import copy
import json
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import firmware_matrix as matrix


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.catalog = ('main',)
        self.assertEqual(matrix.profiles.RELEASE_PROFILES, self.catalog)
        self.assertEqual(matrix.candidate_names(), self.catalog)

    def test_only_curated_profiles_are_exposed(self):
        result = matrix.matrix()
        self.assertEqual([row['profile'] for row in result['profiles']], list(self.catalog))
        self.assertEqual(len(result['modules']), len(matrix.profiles.SWITCHES))
        for row in result['profiles']:
            self.assertIsNone(row['resources'])
            self.assertEqual(row['runtime_status'], 'not-proven')
            self.assertFalse(row['installable'])
            self.assertIsNone(row['settings_identity'])
            self.assertTrue(row['build_recipe']['short_calls'])
            self.assertEqual(row['build_recipe']['memory_windows']['xram'], [0x440, 0x1000])
            self.assertEqual(row['build_recipe']['pass30']['parameter_spills_context'],
                             'fresh exact-image source/IRQ certificate required')
            self.assertTrue(row['build_recipe']['pass30']['trim_parameter_spills'])
            self.assertEqual(row['build_recipe']['pass30']['outline_max_helpers'], 400)

    def test_v4_classic_and_private_capabilities_are_separate(self):
        row = matrix.default_row('main')
        standard = [i for i in range(1, 28) if i != 8]
        private = [22, 23, 24, 25]
        self.assertEqual(row['configuration']['runtime_qmk_settings'], standard)
        self.assertEqual(row['configuration']['runtime_ak820_settings'], private)
        self.assertEqual(row['capabilities']['runtime_qmk_settings_ids'], standard)
        self.assertEqual(row['capabilities']['runtime_ak820_settings_ids'], private)
        self.assertEqual(matrix.default_row('game')['configuration']['runtime_ak820_settings'], [22, 24, 25])
        self.assertEqual(matrix.default_row('work')['configuration']['runtime_ak820_settings'], [])
        for field in ('runtime_qmk_settings', 'runtime_ak820_settings'):
            bad = copy.deepcopy(row['configuration'])
            bad[field] = [22, 23] if field == 'runtime_qmk_settings' else [22]
            with self.assertRaises(ValueError):
                matrix.profiles.validate_build_configuration(bad)

    def test_exact_then_smallest_superset_catalog_tiebreak(self):
        names = ('onehand', 'pointer', 'creative', 'shortcuts')
        with patch.object(matrix.profiles, 'RELEASE_PROFILES', names), \
                patch.object(matrix.profiles, 'DEFAULT_PROFILE', names[0]):
            self.assertEqual(matrix.resolve(['leader', 'mouse-keys']), ['onehand', 'pointer'])
            self.assertEqual(matrix.resolve(['nkro', 'leader']), ['creative', 'shortcuts'])
            self.assertEqual(matrix.resolve(matrix.profiles.PROFILES['pointer'])[0], 'pointer')

    def test_single_release_resolves_all_supported_features(self):
        for features in ([], ['mouse-keys'], ['nkro', 'grave-escape'], list(matrix.profiles.SWITCHES)):
            self.assertEqual(matrix.resolve(features), ['main'])

    def test_unknown_and_duplicate_features_rejected(self):
        for features in (['unknown'], ['leader', 'leader']):
            with self.assertRaises(ValueError):
                matrix.resolve(features)

    def test_module_coverage_reflects_each_catalog(self):
        for names in (self.catalog, ('onehand',), ('onehand', 'pointer')):
            with self.subTest(names=names), patch.object(matrix.profiles, 'RELEASE_PROFILES', names), \
                    patch.object(matrix.profiles, 'DEFAULT_PROFILE', names[0]):
                result = matrix.matrix()
                expected = {feature: [name for name in names if feature in matrix.profiles.PROFILES[name]]
                            for feature in matrix.profiles.SWITCHES}
                self.assertEqual({row['feature']: row['profiles'] for row in result['modules']}, expected)
                uncovered = [feature for feature, members in expected.items() if not members]
                self.assertEqual(result['uncovered_modules'], uncovered)
                self.assertEqual(result['complete_module_coverage'], not uncovered)
                self.assertIn(result['default_profile'], names)
                for row in result['profiles']:
                    self.assertEqual(row['configuration']['nvm_schema'], matrix.profiles.EXTENSION_SCHEMA)

    def test_measurements_must_match_catalog(self):
        measured = matrix.default_row(self.catalog[0])
        measured['configuration']['nvm_schema'] += 1
        with self.assertRaises(ValueError):
            matrix.matrix({self.catalog[0]: measured})
        with self.assertRaises(ValueError):
            matrix.matrix({'not-a-candidate': {}})

    def test_catalog_rejects_duplicates_and_unknowns(self):
        for catalog in ((), ('standard', 'standard'), ('unknown',)):
            with patch.object(matrix.profiles, 'RELEASE_PROFILES', catalog):
                with self.assertRaises(ValueError):
                    matrix.candidate_names()

    def test_catalog_rejects_missing_default(self):
        with patch.object(matrix.profiles, 'DEFAULT_PROFILE', 'pointer'):
            with self.assertRaisesRegex(ValueError, 'Invalid curated profile catalog'):
                matrix.candidate_names()

    def test_pairwise_scope_and_reason(self):
        result = matrix.matrix()
        self.assertEqual(len(result['feature_pairs']), len(matrix.profiles.SWITCHES) *
                         (len(matrix.profiles.SWITCHES) - 1) // 2)
        for pair in result['feature_pairs']:
            expected = [name for name in self.catalog
                        if set(pair['features']) <= set(matrix.profiles.PROFILES[name])]
            self.assertEqual(pair['profiles'], expected)
            self.assertEqual(pair['disabled_reason'], None if expected else 'no_catalog_profile')

    def test_import_rejects_stale_identity_and_failed_inspection(self):
        import configure_firmware as configured
        fresh = {'configuration': matrix.profiles.configuration(self.catalog[0]),
                 'identity': {'ihx_sha256': 'current'}, 'resources': {}, 'short_calls': None}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'configuration-report.json').write_text(json.dumps({'identity': {'ihx_sha256': 'stale'}}))
            with patch.object(configured, 'inspect', return_value=fresh):
                with self.assertRaisesRegex(ValueError, 'different image'):
                    matrix.measured_row(directory, directory)
            with patch.object(configured, 'inspect', side_effect=ValueError('link failed')):
                with self.assertRaisesRegex(ValueError, 'link failed'):
                    matrix.measured_row(directory, directory)

    def test_import_rejects_variants_before_and_after_qualification(self):
        import configure_firmware as configured
        selected = matrix.profiles.configuration('pointer', mouse_keys=dict(matrix.profiles.MOUSE_DEFAULTS, wheel_step=2))
        fresh = {'configuration': selected, 'identity': {'ihx_sha256': 'variant'},
                 'resources': {}, 'short_calls': None}
        with tempfile.TemporaryDirectory() as tmp, patch.object(configured, 'inspect', return_value=fresh), \
                patch.object(matrix.profiles, 'RELEASE_PROFILES', ('pointer',)), \
                patch.object(matrix.profiles, 'DEFAULT_PROFILE', 'pointer'):
            directory = Path(tmp)
            for qualified in (False, True):
                (directory / 'configuration-report.json').write_text(json.dumps(
                    {'identity': fresh['identity'], 'offline_tests_passed': qualified}))
                with self.assertRaisesRegex(ValueError, 'canonical catalog profile'):
                    matrix.measured_row(directory, directory)

    def test_import_does_not_promote_unproved_pass_claim(self):
        import configure_firmware as configured
        fresh = {'configuration': matrix.profiles.configuration(self.catalog[0]),
                 'identity': {'ihx_sha256': 'current'}, 'resources': {}, 'short_calls': None}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / 'configuration-report.json').write_text(json.dumps({'identity': fresh['identity'], 'offline_tests_passed': True}))
            with patch.object(configured, 'inspect', return_value=fresh), \
                    patch.object(configured, 'validate_tests', side_effect=ValueError('empty suite')):
                with self.assertRaisesRegex(ValueError, 'empty suite'):
                    matrix.measured_row(directory, directory)

    def test_settings_contract_uses_single_catalog_shape(self):
        sys.path.insert(0, str(matrix.ROOT / 'tools/installer'))
        import settings_backup as settings
        row = matrix.default_row(self.catalog[0])
        row['identity'] = {'ihx_sha256': '1' * 64, 'nvm_schema': row['configuration']['nvm_schema']}
        row['settings_identity'] = settings.catalog_settings_identity(
            row['configuration'], '1' * 64, '2' * 64, '3' * 64,
            leader_default={'format': 'ak820-leader-default-1', 'milliseconds': 300})
        catalog = matrix.matrix({self.catalog[0]: row})
        images = settings._catalog_images(catalog)
        self.assertEqual(list(images), ['1' * 64])
        self.assertEqual(images['1' * 64]['code_sha256'], '2' * 64)
        self.assertEqual(catalog['settings_transitions'], [])
        row['settings_identity']['supported_keycodes'].append(65535)
        with self.assertRaises(ValueError):
            settings._catalog_images(matrix.matrix({self.catalog[0]: row}))

    def test_settings_hash_covers_contiguous_packed_code(self):
        import pack_ak820 as pack
        captured = {}
        def helper(configuration, ihx, code, definition, **capabilities):
            captured.update(configuration=configuration, ihx=ihx, code=code, definition=definition, **capabilities)
            return captured
        settings = SimpleNamespace(catalog_settings_identity=helper, canonical=lambda value: b'definition')
        payload = bytes((index % 251 for index in range(pack.APP_END - pack.APP_START)))
        fresh = {'configuration': matrix.profiles.configuration(self.catalog[0]), 'identity': {'ihx_sha256': 'linked-hash'}}
        with tempfile.TemporaryDirectory() as tmp:
            native = Path(tmp) / 'native.bin'
            native.write_bytes(b'native')
            (Path(tmp) / 'ajazz_ak820_vial.map').write_text('C: 00003100 _ak820_leader_default_marker\n')
            code = {0x3100 + i: v for i, v in enumerate(b'AKL\x01' + (300).to_bytes(2, 'little'))}
            with patch.dict(sys.modules, {'settings_backup': settings}), \
                    patch('ak820_leader_marker.extract', return_value={'format': 'ak820-leader-default-1', 'milliseconds': 300}) as leader, \
                    patch.object(pack, 'validate_native') as validate, \
                    patch.object(pack, 'read_ihex', return_value=code), \
                    patch.object(pack, 'pack', return_value=payload) as packed, \
                    patch.object(pack, 'verify_payload'), \
                    patch('build_capability_catalog.direct_contract', return_value={'available': True}):
                result = matrix.settings_identity(Path(tmp), fresh, native)
            validate.assert_called_once_with(b'native')
            self.assertFalse(packed.call_args.args[4])
            self.assertEqual(result['code'], pack.digest(payload[:pack.CODE_END - pack.APP_START]))
            self.assertEqual(result['ihx'], 'linked-hash')
            self.assertEqual(result['direct_protocol'], 1)
            self.assertEqual(result['leader_default'], {'format': 'ak820-leader-default-1', 'milliseconds': 300})
            self.assertTrue(leader.called)

    def test_matrix_does_not_modify_measurement(self):
        measured = matrix.default_row(self.catalog[0])
        measured.update(measurement_status='linked-memory-pass', resources={'code_bytes': 123})
        original = copy.deepcopy(measured)
        result = matrix.matrix({self.catalog[0]: measured})
        result['profiles'][0]['resources']['code_bytes'] = 999
        self.assertEqual(measured, original)
        self.assertFalse(original['release_approved'])


if __name__ == '__main__':
    unittest.main()
