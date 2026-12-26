"""Policy unit models only; synthetic current identities do not qualify firmware."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch
import ak820_beta_transition_policy as policy


def fresh():
    return {'profiles': [{'profile': name, 'settings_identity': {
        'ihx_sha256': hashlib.sha256(('image-' + name).encode()).hexdigest(),
        'code_sha256': hashlib.sha256(('code-' + name).encode()).hexdigest(),
        'features': ['tap-dance'] if name == policy.RELEASE_PROFILES[0] else []},
        'configuration': {'optional_features': ['tap-dance'] if name == policy.RELEASE_PROFILES[0] else []}}
        for name in policy.RELEASE_PROFILES]}


def backups(catalog):
    return {ihx: {'source_identity': (ihx, code)}
            for ihx, code in policy.source_identities(catalog).items()}


def matrix_fixture(catalog):
    sources = policy.source_identities(catalog)
    cases = []
    for source, code in sources.items():
        for row in catalog['profiles']:
            identity = row['settings_identity']
            cases.append({'source': source, 'source_code_sha256': code,
                          'target_profile': row['profile'], 'target': identity['ihx_sha256'],
                          'target_code_sha256': identity['code_sha256'], 'source_case': source,
                          'passed': True, 'outcome': 'accepted', 'offline_only': True, 'physical_device_commands': 0,
                          'key_count': 498, 'encoder_count': 12, 'combo_count': 8,
                          'source_scope': 'offline', 'backup_manifest_sha256': 'a' * 64})
    caps, macro = [], []
    for source in catalog['profiles']:
        for target in catalog['profiles']:
            case = {'source_profile': source['profile'], 'target_profile': target['profile'],
                    'source_ihx_sha256': source['settings_identity']['ihx_sha256'],
                    'source_code_sha256': source['settings_identity']['code_sha256'],
                    'target_ihx_sha256': target['settings_identity']['ihx_sha256'],
                    'target_code_sha256': target['settings_identity']['code_sha256'], 'passed': True}
            caps.append(dict(case, combo_hex='0400160000000000737c'))
            macro.append(dict(case, matrix_keycode='0x43f0',
                              macro_data_sha256=hashlib.sha256(b'x' + bytes(16)).hexdigest()))
    optional = []
    for source in catalog['profiles']:
        if 'tap-dance' not in source['configuration']['optional_features']:
            continue
        for target in catalog['profiles']:
            optional.append({'source_profile': source['profile'], 'target_profile': target['profile'],
                'source_ihx_sha256': source['settings_identity']['ihx_sha256'],
                'source_code_sha256': source['settings_identity']['code_sha256'],
                'target_ihx_sha256': target['settings_identity']['ihx_sha256'],
                'target_code_sha256': target['settings_identity']['code_sha256'],
                'matrix_keycode': '0x5700', 'passed': True,
                'outcome': 'accepted' if 'tap-dance' in target['configuration']['optional_features'] else 'rejected'})
    return {'format': 'ak820-settings-transition-matrix-2', 'tap_dance_keycode_cases': optional, 'offline_only': True,
            'hardware_validated': False, 'physical_device_commands': 0,
            'sources_per_target': len(sources), 'cases': cases,
            'caps_word_combo_cases': caps, 'macro_layer_tap_cases': macro}


class SyntheticPairTests(unittest.TestCase):
    def setUp(self):
        # Exercise cross-profile rejection even with a single release image.
        pair = patch.object(policy, 'RELEASE_PROFILES', ('with-dance', 'without-dance'))
        pair.start()
        self.addCleanup(pair.stop)


class ActionMatrixTests(SyntheticPairTests):
    def setUp(self):
        super().setUp()
        self.catalog = policy.compose_catalog(fresh())
        self.matrix = matrix_fixture(self.catalog)

    def test_complete_and_reordered(self):
        policy.validate_transition_matrix(self.matrix, self.catalog)
        for field in ('caps_word_combo_cases', 'macro_layer_tap_cases'):
            self.matrix[field].reverse()
        policy.validate_transition_matrix(self.matrix, self.catalog)

    def test_optional_action_pairs_fail_closed(self):
        cases = self.matrix['tap_dance_keycode_cases']
        self.assertTrue(any(case['outcome'] == 'rejected' for case in cases))
        for changed in (cases[:-1], cases + [cases[0]],
                        [dict(cases[0], outcome='rejected')] + cases[1:],
                        [dict(cases[0], target_code_sha256='0' * 64)] + cases[1:]):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                policy.validate_transition_matrix(dict(self.matrix, tap_dance_keycode_cases=changed), self.catalog)

    def test_tampered_action_arrays_fail_closed(self):
        for field in ('caps_word_combo_cases', 'macro_layer_tap_cases'):
            original = self.matrix[field]
            invalid = [None, {}, [], original[:-1], original + [original[0]],
                       [None] + original[1:], [original[1]] + original[1:]]
            for key, value in [('source_profile', []), ('target_profile', 'historical'),
                               ('source_ihx_sha256', 'bad'), ('source_code_sha256', 'bad'),
                               ('target_ihx_sha256', 'bad'), ('target_code_sha256', 'bad'),
                               ('passed', 1), ('passed', False),
                               ('combo_hex' if field.startswith('caps') else 'macro_data_sha256', 'bad')]:
                invalid.append([dict(original[0], **{key: value})] + original[1:])
            if field.startswith('macro'):
                invalid.append([dict(original[0], matrix_keycode='bad')] + original[1:])
            for value in invalid:
                with self.subTest(field=field, value=str(value)[:80]):
                    matrix = dict(self.matrix, **{field: value})
                    with self.assertRaises(ValueError):
                        policy.validate_transition_matrix(matrix, self.catalog)
            matrix = dict(self.matrix)
            del matrix[field]
            with self.assertRaises(ValueError):
                policy.validate_transition_matrix(matrix, self.catalog)


class CurrentPolicyTests(unittest.TestCase):
    def test_exact_current_scope_and_backups(self):
        catalog = policy.compose_catalog(fresh())
        policy.validate_catalog_scope(catalog)
        policy.validate_backup_scope(backups(catalog), catalog)
        self.assertEqual(len(catalog['settings_transitions']), len(policy.RELEASE_PROFILES) ** 2)
        self.assertEqual(catalog['historical_profiles'], [])
        self.assertEqual(catalog['historical_sources'], [])
        for field in ('historical_sources', 'historical_profiles', 'settings_transitions'):
            bad = deepcopy(catalog)
            bad[field] = [{'source': 'older'}]
            with self.subTest(field=field), self.assertRaises(ValueError):
                policy.validate_catalog_scope(bad)
        values = backups(catalog)
        values['older'] = {'source_identity': ('a' * 64, 'b' * 64)}
        with self.assertRaises(ValueError):
            policy.validate_backup_scope(values, catalog)

    def test_malformed_profiles_and_identities_fail_closed(self):
        for field, value in [('profiles', []), ('profiles', None)]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                policy.compose_catalog({field: value})
        for value in (None, '', '0' * 63, 'G' * 64):
            catalog = fresh()
            catalog['profiles'][0]['settings_identity']['ihx_sha256'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                policy.compose_catalog(catalog)
        catalog = fresh()
        catalog['profiles'][0]['profile'] = 'outside-catalog'
        with self.assertRaises(ValueError):
            policy.compose_catalog(catalog)

    def test_reject_same_image_with_inactive_data_reason(self):
        catalog = policy.compose_catalog(fresh())
        matrix = matrix_fixture(catalog)
        case = matrix['cases'][0]
        for key in ('key_count', 'encoder_count', 'combo_count'):
            del case[key]
        case.update(outcome='rejected', reason='Inactive module data differs: tap_dance')
        with self.assertRaises(ValueError):
            policy.validate_transition_matrix(matrix, catalog)


class CrossProfileTests(SyntheticPairTests):
    def test_reordered_profiles(self):
        catalog = fresh()
        catalog['profiles'].reverse()
        with self.assertRaises(ValueError):
            policy.compose_catalog(catalog)

    def test_negative_pair_and_tampering(self):
        catalog = policy.compose_catalog(fresh())
        matrix = matrix_fixture(catalog)
        case = matrix['cases'][1]
        for key in ('key_count', 'encoder_count', 'combo_count'):
            del case[key]
        case.update(outcome='rejected', reason='Inactive module data differs: tap_dance')
        policy.validate_transition_matrix(matrix, catalog)
        case['reason'] = 'unrelated error'
        with self.assertRaises(ValueError):
            policy.validate_transition_matrix(matrix, catalog)


if __name__ == '__main__':
    unittest.main()
