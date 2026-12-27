"""Explicit AK820 build choices; feature costs must be measured after linking.

These are development profiles, not release approvals. The configurator owns
qualification. Keeping every Make switch explicit prevents an inherited
environment variable from silently selecting a different feature set.
"""
from __future__ import annotations

FORMAT = 'ak820-build-configuration-1'
SCHEMA = 0x082002
EXTENSION_SCHEMA = 0x082004
# Historical builders retained by the repository and published alpha.2. Their
# ordinary release checks still verify the actual builder, source and image.
LEGACY_BUILDERS = frozenset({
    '3f7a34aeb8666b0c98878d96ddc3335b4033515943af333449082bc733e93202',
    '166dff0bb41a7a029b8f3c1c8cd57976368e63714458ee26b8fabcf1eb6564a6',
    '4094ceba4c883b70355fb6fefa8a219cb18a0847bfbcb623c1e5833feaf276db',
})
SWITCHES = {
    'nkro': 'AK820_NKRO',
    'grave-escape': 'AK820_GRAVE_ESCAPE',
    'vialrgb-direct': 'AK820_VIALRGB_DIRECT',
    'tap-dance': 'AK820_COMPACT_TAP_DANCE',
    'key-overrides': 'AK820_COMPACT_KEY_OVERRIDE',
    'qmk-settings': 'AK820_QMK_SETTINGS',
    'mac-pc': 'AK820_MAC_PC',
    'os-indicators': 'AK820_OS_INDICATORS',
    'leader': 'AK820_COMPACT_LEADER',
    'nkro-control': 'AK820_NKRO_CONTROL',
    'one-shot': 'AK820_COMPACT_ONESHOT',
    'space-cadet': 'AK820_COMPACT_SPACE_CADET',
    'mouse-keys': 'AK820_COMPACT_MOUSEKEY',
    'auto-shift': 'AK820_COMPACT_AUTOSHIFT',
    'gui-lock': 'AK820_COMPACT_GUI_LOCK',
    'ctrl-gui-swap': 'AK820_COMPACT_CTRL_GUI_SWAP',
    'dynamic-macros': 'AK820_COMPACT_DYNAMIC_MACRO',
}
DEFAULT_PROFILE = 'main'
# Only main is offered for installation. Smaller configurations exercise
# feature guards and remain available for source-level comparisons.
RELEASE_PROFILES = (DEFAULT_PROFILE,)

PROFILES = {
    'work': ('nkro-control', 'one-shot', 'space-cadet', 'leader',
             'dynamic-macros', 'os-indicators'),
    'essential': ('nkro-control', 'one-shot', 'space-cadet', 'os-indicators'),
    'legacy-typing': ('nkro-control', 'one-shot', 'space-cadet', 'auto-shift', 'os-indicators'),
    'mouse': ('nkro-control', 'one-shot', 'space-cadet', 'mouse-keys', 'os-indicators'),
    'mouse-typing': ('nkro-control', 'one-shot', 'space-cadet', 'mouse-keys',
                     'auto-shift', 'gui-lock', 'os-indicators'),
    'system': ('nkro-control', 'one-shot', 'space-cadet', 'gui-lock',
               'ctrl-gui-swap', 'mac-pc', 'os-indicators'),
    'tap-dance': ('nkro-control', 'one-shot', 'space-cadet', 'tap-dance'),
    'key-overrides': ('nkro-control', 'one-shot', 'space-cadet', 'key-overrides'),
    'settings': ('nkro-control', 'one-shot', 'space-cadet', 'qmk-settings'),
    'full-tap-dance': ('nkro-control', 'one-shot', 'space-cadet', 'tap-dance'),
    'full-key-overrides': ('nkro-control', 'one-shot', 'space-cadet', 'key-overrides'),
    'full-qmk-settings': ('nkro-control', 'one-shot', 'space-cadet', 'qmk-settings'),
    'full-mac-pc': ('nkro-control', 'one-shot', 'space-cadet', 'mac-pc'),
    'full-mac-pc-os-indicators': ('nkro-control', 'one-shot', 'space-cadet', 'mac-pc', 'os-indicators'),
    'full-os-indicators': ('nkro-control', 'one-shot', 'space-cadet', 'os-indicators'),
    'full-leader': ('nkro-control', 'one-shot', 'space-cadet', 'leader'),
    'standard': (),
    'nkro': ('nkro-control',),
    'one-shot': ('one-shot',),
    'nkro-one-shot': ('nkro-control', 'one-shot'),
    'space-cadet': ('space-cadet',),
    'nkro-space-cadet': ('nkro-control', 'space-cadet'),
    'one-shot-space-cadet': ('one-shot', 'space-cadet'),
    'full': ('nkro-control', 'one-shot', 'space-cadet'),
    'full-gui-lock': ('nkro-control', 'one-shot', 'space-cadet', 'gui-lock'),
    'full-ctrl-gui': ('nkro-control', 'one-shot', 'space-cadet', 'gui-lock', 'ctrl-gui-swap'),
    'full-dynamic-macro-gui': ('nkro-control', 'one-shot', 'space-cadet', 'dynamic-macros', 'gui-lock'),
    'full-mouse-auto-shift-gui': ('nkro-control', 'one-shot', 'space-cadet', 'mouse-keys', 'auto-shift', 'gui-lock'),
    'full-auto-shift-dynamic-macro': ('nkro-control', 'one-shot', 'space-cadet', 'auto-shift', 'dynamic-macros'),
    'full-dynamic-macro': ('nkro-control', 'one-shot', 'space-cadet', 'dynamic-macros'),
    'full-mouse': ('nkro-control', 'one-shot', 'space-cadet', 'mouse-keys'),
    'full-auto-shift': ('nkro-control', 'one-shot', 'space-cadet', 'auto-shift'),
    'full-mouse-auto-shift': ('nkro-control', 'one-shot', 'space-cadet', 'mouse-keys', 'auto-shift'),
}
# Retain the historical feature sets under unambiguous names. The old
# firmware always included NKRO, Grave Escape and Direct.
PROFILES = {name: tuple(dict.fromkeys(tuple(features) + ('nkro', 'grave-escape', 'vialrgb-direct')))
            for name, features in PROFILES.items()}
_MAIN = ('one-shot', 'leader', 'dynamic-macros', 'os-indicators',
         'qmk-settings', 'key-overrides', 'vialrgb-direct')
def _variant(remove=(), add=()):
    return tuple(feature for feature in _MAIN if feature not in remove) + tuple(add)
PROFILES = {
    'main': tuple(SWITCHES),
    'game': _variant(('leader',), ('nkro', 'nkro-control', 'gui-lock')),
    'mmo': _variant(('leader', 'key-overrides'), ('nkro', 'nkro-control', 'gui-lock', 'tap-dance')),
    'typing': _variant(('vialrgb-direct',), ('auto-shift', 'space-cadet', 'tap-dance')),
    'code': _variant(('vialrgb-direct',), ('space-cadet', 'grave-escape', 'tap-dance')),
    'pointer': _variant(('vialrgb-direct',), ('mouse-keys', 'tap-dance')),
    'onehand': _variant(('vialrgb-direct', 'key-overrides'), ('mouse-keys', 'tap-dance')),
    'creative': _variant(('key-overrides',), ('tap-dance', 'nkro', 'nkro-control')),
    'shortcuts': _variant(('vialrgb-direct',), ('tap-dance', 'nkro', 'nkro-control')),
    'multios': _variant(('vialrgb-direct',), ('mac-pc', 'ctrl-gui-swap', 'tap-dance')),
    **PROFILES,
}
CONFLICTS = []
BASE_FEATURES = (
    'six-layers', 'sixteen-vial-macros', 'eight-combos',
    'compact-tap-hold', 'encoder-map', 'media-keys',
    'caps-word', 'repeat', 'alternate-repeat', 'tri-layer',
    'rgb-effects',
)
_LEGACY_BASE_FEATURES = tuple('eight-two-key-combos' if feature == 'eight-combos' else feature
                              for feature in BASE_FEATURES)
DEFERRED = {
    'magic': 'Magic keycodes change the session. Save persistent swaps through QMK Settings.',
}


MOUSE_DEFAULTS = {'cursor_step': 8, 'cursor_period': 20, 'wheel_step': 1, 'wheel_period': 80}
MOUSE_DEFINES = {key: 'AK820_MOUSE_' + key.upper() for key in MOUSE_DEFAULTS}


def configuration(name: str, *, mouse_keys=None) -> dict:
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError('Unknown profile: ' + str(name))
    value = _configuration(name, PROFILES[name], current=4)
    if mouse_keys is not None:
        if 'mouse-keys' not in PROFILES[name] or not isinstance(mouse_keys, dict) or set(mouse_keys) != set(MOUSE_DEFAULTS):
            raise ValueError('Invalid Mouse Keys overrides')
        if any(type(v) is not int or not 1 <= v <= (127 if k.endswith('step') else 255)
               for k, v in mouse_keys.items()):
            raise ValueError('Mouse Keys step must be 1..127 and period 1..255 ms')
        if mouse_keys != MOUSE_DEFAULTS:
            value['mouse_keys'] = dict(mouse_keys)
            value['timing_ms']['mouse_cursor'] = mouse_keys['cursor_period']
            value['timing_ms']['mouse_wheel'] = mouse_keys['wheel_period']
    return value


def _configuration(name, enabled, *, current=False):
    classic, private = [], []
    if 'qmk-settings' in enabled:
        classic = [1, 2, 7, 18, 19]
        if 'auto-shift' in enabled:
            classic.extend([3, 4] if current else [4])
        if current and 'one-shot' in enabled:
            classic.append(6)
        if current == 4:
            classic.append(21)
            if 'one-shot' in enabled:
                classic.extend([5, 20, 22, 23, 24, 25, 26, 27])
            if 'mouse-keys' in enabled:
                classic.extend(range(9, 18))
        if current in (3, 4):
            private = [22, 23] if 'leader' in enabled else [22]
            if current == 4 and 'one-shot' in enabled:
                private.extend([24, 25])
        elif current:
            classic.append(22)
    return {
        **({'compact_controls_version': current if current in (3, 4) else 2} if current else {}),
        'format': FORMAT, 'profile': name, 'optional_features': list(enabled),
        'base_features': list(BASE_FEATURES if current == 4 else _LEGACY_BASE_FEATURES) + [label for feature, label in
            (('nkro', 'nkro-reports'), ('grave-escape', 'grave-escape'),
             ('vialrgb-direct', 'vialrgb-direct-ram')) if feature in enabled and (current not in (3, 4) or label != feature)],
        'nvm_schema': (EXTENSION_SCHEMA if current == 4 else 0x082003) if any(f in enabled for f in ('tap-dance', 'key-overrides', 'qmk-settings')) else SCHEMA,
        'make_options': {switch: 'yes' if feature in enabled else 'no'
                         for feature, switch in SWITCHES.items()},
        'runtime_qmk_settings': sorted(classic),
        **({'runtime_ak820_settings': private} if current in (3, 4) else {}),
        'timing_ms': {'combo': 40, 'tap_hold': 200,
                      **({'os_indicator_lease': 3000, 'os_indicator_period': 4096}
                         if 'os-indicators' in enabled else {}),
                      **({'leader': 300} if 'leader' in enabled else {}),
                      **({'mouse_cursor': 20, 'mouse_wheel': 80} if 'mouse-keys' in enabled else {}),
                      **({'auto_shift': 175} if 'auto-shift' in enabled else {}),
                      **({'dynamic_macro_phase': 10} if 'dynamic-macros' in enabled else {})},
        'release_approved': False,
    }


# Frozen beta.2 packages are source contracts, independent of new builds.
_BETA2_MAIN = ('one-shot', 'leader', 'dynamic-macros', 'os-indicators',
               'qmk-settings', 'key-overrides', 'vialrgb-direct')
_BETA2_VARIANTS = {
    'main': ((), ()),
    'game': (('leader',), ('nkro', 'nkro-control', 'gui-lock')),
    'mmo': (('leader', 'key-overrides'), ('nkro', 'nkro-control', 'gui-lock', 'tap-dance')),
    'typing': (('vialrgb-direct',), ('auto-shift', 'space-cadet')),
    'code': (('vialrgb-direct',), ('space-cadet', 'grave-escape')),
    'pointer': (('vialrgb-direct',), ('mouse-keys',)),
    'onehand': (('vialrgb-direct', 'key-overrides'), ('mouse-keys', 'tap-dance')),
    'creative': (('key-overrides',), ('tap-dance',)),
    'shortcuts': (('vialrgb-direct', 'dynamic-macros'), ('tap-dance',)),
    'multios': (('vialrgb-direct',), ('mac-pc', 'ctrl-gui-swap')),
}


def historical_configuration(name):
    """Reconstruct a frozen beta.2 package for source-image readers."""
    if not isinstance(name, str) or name not in _BETA2_VARIANTS:
        raise ValueError('Unknown historical package: ' + str(name))
    remove, add = _BETA2_VARIANTS[name]
    return _configuration(name, tuple(f for f in _BETA2_MAIN if f not in remove) + add)


def validate_source_configuration(value):
    """Accept known source contracts, never arbitrary feature combinations."""
    if not isinstance(value, dict):
        raise ValueError('Invalid source configuration')
    name = value.get('profile')
    if not isinstance(name, str):
        raise ValueError('Invalid source profile')
    if name in PROFILES and value == configuration(name):
        return value
    if name in PROFILES and any(value == _configuration(name, PROFILES[name], current=current) for current in (False, True, 3)):
        return value
    if name in _BETA2_VARIANTS:
        remove, add = _BETA2_VARIANTS[name]
        previous = tuple(f for f in _BETA2_MAIN if f not in remove) + add
        if name == 'main':
            previous += ('auto-shift',)
        if any(value == _configuration(name, previous, current=current) for current in (False, True, 3)):
            return value
        if value == historical_configuration(name):
            return value
    raise ValueError('Source configuration differs from a known package')


def select(features: list[str]) -> str:
    if len(features) != len(set(features)):
        raise ValueError('Repeated feature selection')
    unknown = set(features) - SWITCHES.keys()
    if unknown:
        raise ValueError('Unsupported feature selection: ' + ', '.join(sorted(unknown)))
    for name, enabled in PROFILES.items():
        if set(features) == set(enabled):
            return name
    if not set(features) & {'nkro', 'grave-escape', 'vialrgb-direct'}:
        historical = set(features) | {'nkro', 'grave-escape', 'vialrgb-direct'}
        for name, enabled in PROFILES.items():
            if name not in RELEASE_PROFILES and historical == set(enabled):
                return name
    raise ValueError('This feature combination has no supported profile')


def legacy_configuration(name: str) -> dict:
    """Reconstruct beta.1 metadata for backup readers; never build or qualify it.

    New builds use configuration(), including legacy-typing when reproducing
    the historical Typing feature set. Historical metadata keeps its old name.
    """
    selected = 'legacy-typing' if name == 'typing' else name
    if selected in RELEASE_PROFILES or selected not in PROFILES:
        raise ValueError('Unknown historical profile: ' + str(name))
    value = _configuration(selected, PROFILES[selected])
    value['profile'] = name
    positive = {'nkro', 'grave-escape', 'vialrgb-direct'}
    value['optional_features'] = [feature for feature in value['optional_features'] if feature not in positive]
    value['make_options'] = {switch: setting for switch, setting in value['make_options'].items()
                             if switch not in {SWITCHES[feature] for feature in positive}}
    value['base_features'] = [
        'six-layers', 'sixteen-vial-macros', 'eight-two-key-combos',
        'compact-tap-hold', 'encoder-map', 'media-keys', 'nkro-reports',
        'caps-word', 'repeat', 'alternate-repeat', 'grave-escape', 'tri-layer',
        'rgb-effects', 'vialrgb-direct-ram',
    ]
    return value


def validate_legacy_configuration(value: dict) -> dict:
    """Validate frozen historical metadata without granting current approval."""
    if not isinstance(value, dict) or value != legacy_configuration(value.get('profile')):
        raise ValueError('Historical configuration differs from its original profile')
    return value


def validate_build_configuration(value: dict) -> dict:
    if not isinstance(value, dict):
        raise ValueError('Invalid build configuration')
    expected = configuration(value.get('profile'), mouse_keys=value.get('mouse_keys'))
    timing = value.get('timing_ms')
    if not isinstance(timing, dict) or any(type(item) is not int for item in timing.values()):
        raise ValueError('Build timing values must be integers')
    if value != expected:
        raise ValueError('Build configuration differs from the selected profile')
    return value


def validate_configuration(value: dict) -> dict:
    validate_build_configuration(value)
    if value != configuration(value.get('profile')):
        raise ValueError('Build configuration differs from the selected profile')
    return value


HISTORICAL_COMPILER_INPUT_PAIR = (
    '5d6e4f9eacab8bfe5e2b6e34f376f5825e60eba3a5c9b60900755bee3fd7bc01',
    '359a0fc97c2239090b84812a5000ed5dd8b6a91bdb5b14e62489857cb5949b25',
)


def historical_compiler_inputs(report: dict) -> bool:
    paths = ('util/build_ak820.py', 'keyboards/ajazz/ak820/ak820_mousekey.c')
    sources = report.get('sources', [])
    if not isinstance(sources, list):
        return False
    hashes = []
    for path in paths:
        rows = [row for row in sources if isinstance(row, dict) and row.get('origin') == 'source'
                and isinstance(row.get('path'), str) and row['path'].replace('\\', '/') == path]
        if len(rows) != 1:
            return False
        hashes.append(rows[0].get('sha256'))
    return tuple(hashes) == HISTORICAL_COMPILER_INPUT_PAIR and report.get('builder_sha256') == hashes[0]


def require_release_qualification(report: dict) -> None:
    """Keep new development profiles out of both existing release builders.

    Historical reports predate profile selection and retain their exact-image
    release policy. Configured images require the committed exact-image safety
    witnesses as well as the caller's existing build/review checks.
    """
    if report.get('compiler_input_contract') == 'unverified':
        raise ValueError('Unverified compiler-input contract cannot qualify for release')
    if 'compiler_input_contract' in report:
        raise ValueError('Unknown compiler-input contract cannot qualify for release')
    if 'configuration' in report:
        validate_configuration(report['configuration'])
        if not historical_compiler_inputs(report):
            raise ValueError('Compiler-input contract is not closed; configured build is not approved')
        from ak820_release_safety import validate
        validate(report)
        return
    if report.get('builder_sha256') not in LEGACY_BUILDERS or any(
            row.get('origin') == 'source' and row.get('path', '').replace('\\', '/') == 'util/ak820_profiles.py'
            for row in report.get('sources', [])):
        raise ValueError('Missing configuration is not legacy provenance; development build is not approved')
