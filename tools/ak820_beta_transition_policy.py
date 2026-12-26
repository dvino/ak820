"""Current release exact-image settings transition policy; no device operations."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'qmk-8051-ak820/util'))
from ak820_profiles import RELEASE_PROFILES


def require(value, message):
    if not value:
        raise ValueError(message)


def source_identities(catalog):
    require(type(catalog) is dict, 'Invalid catalog')
    rows = catalog.get('profiles')
    require(type(rows) is list and all(type(r) is dict for r in rows) and
            [r.get('profile') for r in rows] == list(RELEASE_PROFILES) and bool(rows),
            'Current catalog must contain the canonical ordered profiles')
    identities = {}
    for row in rows:
        image = row.get('settings_identity')
        require(type(image) is dict, 'Malformed settings image identity')
        config = row.get('configuration')
        features = config.get('optional_features') if type(config) is dict else None
        require(type(features) is list and all(type(f) is str for f in features)
                and image.get('features') == sorted(features)
                and len(set(features)) == len(features), 'Settings image feature contract differs')
        pair = (image.get('ihx_sha256'), image.get('code_sha256'))
        require(all(type(h) is str and len(h) == 64 and all(c in '0123456789abcdef' for c in h)
                    for h in pair), 'Malformed settings image identity')
        require(pair[0] not in identities, 'Duplicate current image identity')
        identities[pair[0]] = pair[1]
    return identities


def compose_catalog(fresh):
    """Admit only current images as sources and targets."""
    result = deepcopy(fresh)
    sources = source_identities(result)
    result['historical_sources'] = []
    result['historical_profiles'] = []
    result['settings_transitions'] = [
        {'source': source, 'target': row['settings_identity']['ihx_sha256']}
        for source in sorted(sources) for row in result['profiles']]
    result['compatibility_scope'] = (
        'Settings sources and targets are current release exact images only. '
        'Earlier releases are unsupported; byte-identical images cannot be distinguished. '
        'Offline plans do not prove physical restore.')
    return result


def validate_backup_scope(backups, catalog):
    expected = set(validate_catalog_scope(catalog).items())
    require(type(backups) is dict, 'Invalid backups')
    try:
        actual = {tuple(backup['source_identity']) for backup in backups.values()}
    except (KeyError, TypeError):
        raise ValueError('Malformed backup identity') from None
    require(len(actual) == len(backups), 'Duplicate backup image identity')
    require(actual == expected, 'Backups must cover exactly current release images')


def validate_catalog_scope(catalog):
    expected = compose_catalog({'profiles': catalog.get('profiles')})
    for key in ('historical_sources', 'historical_profiles', 'settings_transitions', 'compatibility_scope'):
        require(catalog.get(key) == expected[key], 'Current catalog scope differs: ' + key)
    return source_identities(catalog)


def unsupported_rejection(message):
    return (type(message) is str and (
        message in ('Inactive module data differs: tap_dance',
                    'Inactive module data differs: key_overrides',
                    'Inactive QMK setting differs') or
        message.startswith('Settings cannot be restored before any erase/write:\nUnsupported keycode ')))


def validate_transition_matrix(matrix, catalog):
    """Bind a complete exact-image source/target matrix to the reviewed scope."""
    sources = validate_catalog_scope(catalog)
    targets = {r['profile']: r['settings_identity'] for r in catalog['profiles']}
    require(matrix.get('format') == 'ak820-settings-transition-matrix-2'
            and matrix.get('offline_only') is True and matrix.get('hardware_validated') is False
            and type(matrix.get('physical_device_commands')) is int
            and matrix['physical_device_commands'] == 0
            and type(matrix.get('sources_per_target')) is int
            and matrix['sources_per_target'] == len(sources), 'Invalid beta transition matrix scope')
    cases = matrix.get('cases')
    require(type(cases) is list and len(cases) == len(sources) * len(targets),
            'Incomplete beta transition matrix')
    seen = set()
    labels = {}
    source_records = {}
    for case in cases:
        require(type(case) is dict, 'Invalid beta transition case')
        source, name = case.get('source'), case.get('target_profile')
        require(source in sources and name in targets, 'Out-of-scope beta transition source/target')
        target = targets[name]
        require(case.get('source_code_sha256') == sources[source]
                and case.get('target') == target['ihx_sha256']
                and case.get('target_code_sha256') == target['code_sha256'],
                'Beta transition exact image identity differs')
        pair = (source, name)
        require(pair not in seen, 'Duplicate beta transition case')
        seen.add(pair)
        label = case.get('source_case')
        require(type(label) is str and bool(label), 'Missing beta source label')
        require(source not in labels or labels[source] == label, 'Inconsistent beta source label')
        require(label not in labels.values() or labels.get(source) == label, 'Ambiguous beta source label')
        labels[source] = label
        require(case.get('passed') is True and case.get('offline_only') is True
                and type(case.get('physical_device_commands')) is int
                and case['physical_device_commands'] == 0
                and type(case.get('source_scope')) is str and bool(case['source_scope'])
                and type(case.get('backup_manifest_sha256')) is str
                and len(case['backup_manifest_sha256']) == 64
                and all(c in '0123456789abcdef' for c in case['backup_manifest_sha256']),
                'Beta transition case not qualified')
        if case.get('outcome') == 'accepted':
            require(type(case.get('key_count')) is int and case['key_count'] == 498
                    and type(case.get('encoder_count')) is int and case['encoder_count'] == 12
                    and type(case.get('combo_count')) is int and case['combo_count'] == 8
                    and 'reason' not in case, 'Invalid accepted transition')
        else:
            require(source != target['ihx_sha256'] and case.get('outcome') == 'rejected' and unsupported_rejection(case.get('reason'))
                    and not any(k in case for k in ('key_count', 'encoder_count', 'combo_count')),
                    'Invalid rejected transition')
        binding = (label, case['source_scope'], case['backup_manifest_sha256'])
        require(source not in source_records or source_records[source] == binding,
                'Beta transition source backup differs across targets')
        source_records[source] = binding
    require(seen == {(source, name) for source in sources for name in targets},
            'Incomplete beta transition source/target pairs')
    expected_pairs = {(source, target) for source in targets for target in targets}
    for field, payload, expected in (
        ('caps_word_combo_cases', 'combo_hex', '0400160000000000737c'),
        ('macro_layer_tap_cases', 'macro_data_sha256', hashlib.sha256(b'x' + bytes(16)).hexdigest()),
    ):
        actions = matrix.get(field)
        require(type(actions) is list and len(actions) == len(expected_pairs),
                'Incomplete action transition cases: ' + field)
        action_seen = set()
        for case in actions:
            require(type(case) is dict, 'Invalid action transition case')
            source, target = case.get('source_profile'), case.get('target_profile')
            require(type(source) is str and type(target) is str and
                    (source, target) in expected_pairs and (source, target) not in action_seen,
                    'Invalid or duplicate action transition pair')
            require(case.get('passed') is True and case.get(payload) == expected and
                    (field != 'macro_layer_tap_cases' or case.get('matrix_keycode') == '0x43f0'),
                    'Invalid action transition payload')
            for side, name in (('source', source), ('target', target)):
                require(all(case.get(side + '_' + key) == targets[name][key]
                            for key in ('ihx_sha256', 'code_sha256')),
                        'Action transition image identity differs')
            action_seen.add((source, target))
        require(action_seen == expected_pairs, 'Incomplete action transition pairs')
    # Exercise an optional action from every source that supports it against every target.
    configs = {row['profile']: row.get('configuration', {}).get('optional_features')
               for row in catalog['profiles']}
    require(all(type(features) is list and all(type(f) is str for f in features)
                for features in configs.values()), 'Invalid profile feature contract')
    pairs = {(source, target) for source in targets if 'tap-dance' in configs[source]
             for target in targets}
    actions = matrix.get('tap_dance_keycode_cases')
    require(type(actions) is list and len(actions) == len(pairs),
            'Incomplete optional keycode transition cases')
    seen_actions = set()
    for case in actions:
        require(type(case) is dict, 'Invalid optional keycode transition case')
        source, target = case.get('source_profile'), case.get('target_profile')
        require(type(source) is str and type(target) is str and (source, target) in pairs
                and (source, target) not in seen_actions, 'Invalid optional keycode pair')
        for side, name in (('source', source), ('target', target)):
            require(all(case.get(side + '_' + key) == targets[name][key]
                        for key in ('ihx_sha256', 'code_sha256')), 'Optional keycode image identity differs')
        expected = 'accepted' if 'tap-dance' in configs[target] else 'rejected'
        require(case.get('passed') is True and case.get('matrix_keycode') == '0x5700'
                and case.get('outcome') == expected, 'Optional keycode transition outcome differs')
        seen_actions.add((source, target))
    require(seen_actions == pairs, 'Incomplete optional keycode pairs')
    return sources
