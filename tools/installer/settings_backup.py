"""Local settings export and typed Vial restore for exact-image contracts.

No HID is imported and no firmware writes are implemented here. The caller
supplies DeviceAPI, an approved firmware profile and physical unlock consent.
Backups contain private data and must stay local. A backup is not an OEM
recovery image, an atomic snapshot or a copy of every live RAM field.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import copy
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

ROOT = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'qmk-8051-ak820/util'))
from ak820_device_protocol import DeviceAPI
import ak820_diagnose as diagnostic
import pack_ak820 as pack
import ak820_extension_settings as extensions
import ak820_profiles
import ak820_leader_marker

FORMAT = 'ak820-settings-backup-1'
FORMAT_V2 = 'ak820-settings-backup-2'
# Exact-image admissions are independent of settings migration and live access.
EXPANDED_ACTIONS_IHX = '812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b'
BETA2_ACTIONS_IHX = 'e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661'
SUPPORTED_IHX = 'f1c4347e60ca5f7ea6c557debe60272259f4ddf9acfac9897fa992210bf7ef2e'
SUPPORTED_IMAGES = (
    (SUPPORTED_IHX, '6ff7b1653925da7dc12bdb6f7ef5fc1dc4319c5b931def50c68b9cf45c4054d7'),
    ('feac6dae864e801b6177fb8c57a23a65c59b850c5dd3ce84dfb2abb853058cc8',
     '119c907421d45154b0e6c16fb176ec2c1a51c1fec9627e341599d5b0cc8dca52'),
    ('d5842186152b0a612289775c89cc8564167cb8f0bb0b2cc34858a37dda7b8fd3',
     '7e6b90f51a99ac335c0cb910fffc85f1d1705e7159a12de46f8e492807c36d40'),
    ('45f28e80cd9e269cb507d6fff47b43cea2766b00967912599a98b036b638011d',
     'cc5af6cc86724103fbc3e2c1815bf7a2235edc0ed85a932fd3e993cd6b4f7931'),
)
CANDIDATE_IHX = 'a64dc561ba898a0107a5c21cbdb861fc0653583856ad64bd379c35343a58022f'
SUPPORTED_IMAGES += ((CANDIDATE_IHX, 'd787703f62f96d7204bf25c566eac39f66b8c8c3f711ce152d7ff1eded9716da'),)
FULL_IHX = 'd505d4f420f745dbd5e98a0e3638c8f3ae6d7719c8729dad274595b71b641f18'
SUPPORTED_IMAGES += ((FULL_IHX, '01f0f7a979d8cfa8217b3bba333758ae3509cf7f3f8e35fbffb1ed034b808e5d'),)
WORK_IHX = '652ee9b583a285cea779d3937b8bcd84035e391d823d71d8ea1d34db2fdef880'
SUPPORTED_IMAGES += ((WORK_IHX, 'a7ad972f47acff20f3492ed846f5c6ca0825d43de263f26cc9328069a27cdd10'),)
WORK_FEATURES = frozenset(('nkro-control', 'one-shot', 'space-cadet', 'leader',
                           'dynamic-macros', 'os-indicators'))
MODULE_FEATURES = frozenset(ak820_profiles.SWITCHES)
FULL_FEATURES = frozenset(('nkro-control', 'one-shot', 'space-cadet'))
UID = '0470ff9001b915d3'
DEVICE = {'vid': 0x320F, 'pid': 0x505B, 'vial_uid': UID}
# Pinned enum in rgb_matrix.h / vialrgb_effects.inc for this exact image.
RGB_MODES = {1: 2, 2: 6, 3: 13, 4: 14, 5: 1, 6: 31}
BRIGHTNESS = 160
PHYSICAL = tuple((slot // 8, slot % 8) for slot in pack.PHYSICAL)
FILES = {'settings.json': 512 * 1024, 'before-full-rom.bin': 65536,
         'saved-nvm.bin': pack.NVM_END - pack.NVM_START,
         'read-log.jsonl': 8 * 1024 * 1024, '.gitignore': 2}
LIMITATIONS = [
    'Direct HSV palette: no getter; not exported or restored.',
    'Hidden current RGB mode while off and current RGB flags: no getter; only saved NVM values are preserved.',
    'Unused matrix slots and reserved NVM bytes: captured as evidence, not imported.',
    'Animation phase, reactive ages, held keys and macro execution position: not exported.',
    'No firmware freeze: repeated stable reads do not guarantee an atomic snapshot.',
    'Vial UID identifies a model, not a unique physical keyboard; connect only one supported device.',
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _comparison_bytes(value):
    """Compare JSON types and values without rendering a human-readable file.

    Recheck the live inputs on each call. The canonical representation for
    manifests, digests and exported files stays unchanged.
    """
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def _json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'Duplicate JSON field: ' + key)
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Invalid JSON number')))


def load_profile(bundle, native_backup, *, trusted_catalog=None, release_files=None):
    """Reconstruct a production-facing profile; v3 remains blocked."""
    require(type(trusted_catalog) is dict and not trusted_catalog.get('historical_profiles', [])
            and not trusted_catalog.get('historical_sources', []),
            'A current-only settings catalog is required')
    profile = _load_profile_offline(bundle, native_backup, trusted_catalog=trusted_catalog, release_files=release_files)
    _require_live_settings_qualified(profile)
    return profile


def _load_profile_offline(bundle, native_backup, *, trusted_catalog=None, release_files=None):
    """Reconstruct exact packed CODE from candidate inputs and valid OEM bytes.

    The installer must separately validate release approval. The optional
    trusted matrix supplies development settings contracts for offline/desktop
    work; it does not approve installation. Each contract binds field semantics
    to exact IHX, packed CODE, definition and schema, never a profile name alone.
    """
    bundle = Path(bundle)
    ihx, mapfile = bundle / 'firmware/application.ihx', bundle / 'firmware/application.map'
    ihx_sha256 = pack.digest(ihx.read_bytes() if release_files is None else release_files['firmware/application.ihx'])
    images = _catalog_images(trusted_catalog) if trusted_catalog is not None else _legacy_images()
    require(ihx_sha256 in images,
            'Unsupported firmware build for settings preservation')
    require(images[ihx_sha256]['build_id'] == extensions.SCHEMA and
            images[ihx_sha256].get('settings_record_version') == 4,
            'Historical package reconstruction is unsupported')
    native_backup = bytes(native_backup)
    pack.validate_native(native_backup)
    if release_files is None:
        code = diagnostic.diagnostic_build(ihx, mapfile, bundle / 'reports/build-report.json')
        symbols = pack.read_symbols(mapfile)
    else:
        code = diagnostic.diagnostic_build_bytes(release_files['firmware/application.ihx'],
            release_files['firmware/application.map'], release_files['reports/build-report.json'])
        symbols = pack.parse_symbols_bytes(release_files['firmware/application.map'])
    nvm, _ = pack.migrate(native_backup, code, symbols)
    schema = images[ihx_sha256]['build_id']
    map_bytes = mapfile.read_bytes() if release_files is None else release_files['firmware/application.map']
    if schema != pack.BUILD_ID:
        nvm, _ = pack.initial_nvm_for_target(nvm, target_build_id=schema,
                                             code=code, map_bytes=map_bytes)
    payload = pack.pack(code, symbols, native_backup, nvm, False, target_build_id=schema)
    definition = _json((bundle / 'reference/vial.json').read_bytes() if release_files is None
                       else release_files['reference/vial.json'])
    code_sha256 = pack.digest(payload[:pack.CODE_END-pack.APP_START])
    require(images[ihx_sha256]['code_sha256'] == code_sha256,
            'Firmware CODE does not match a reviewed settings profile')
    require(images[ihx_sha256].get('definition_sha256', pack.digest(canonical(definition))) ==
            pack.digest(canonical(definition)), 'Settings definition differs from the exact catalog image')
    image = images[ihx_sha256]
    if image.get('settings_record_version') in (3, 4):
        map_text = map_bytes.decode('ascii')
        require(ak820_leader_marker.extract(map_text, code, payload[:pack.CODE_END-pack.APP_START]) == image['leader_default'],
                'Leader default differs from the exact packed image')
    return {'payload': payload, 'backup': native_backup, 'native_backup': native_backup,
            'definition': definition, 'code': code,
            'definition_sha256': pack.digest(canonical(definition)), 'schema': schema,
            'ihx_sha256': ihx_sha256, 'code_sha256': code_sha256,
            'compatible_images': images,
            **({'settings_transitions': trusted_catalog['settings_transitions']} if trusted_catalog is not None else {})}


def _legacy_images():
    return {ihx: {'ihx_sha256': ihx, 'code_sha256': code, 'build_id': pack.BUILD_ID,
                  'combos_version': 1 if ihx in (CANDIDATE_IHX, FULL_IHX, WORK_IHX) else None,
                  'features': (sorted(WORK_FEATURES) if ihx == WORK_IHX else
                               sorted(FULL_FEATURES) if ihx == FULL_IHX else []) + ['nkro', 'grave-escape', 'vialrgb-direct']}
            for ihx, code in SUPPORTED_IMAGES}


def _sha(value):
    return (type(value) is str and len(value) == 64 and
            all(c in '0123456789abcdef' for c in value))


@lru_cache(maxsize=64)
def _supported_keycodes(features, macro_layer_tap, compact_controls_version=1):
    return tuple(code for code in range(65536) if keycode_supported(code, features=features, compact_controls_version=compact_controls_version)
                 and (macro_layer_tap or not macro_layer_tap_keycode(code)))


def catalog_settings_identity(configuration, ihx_sha256, code_sha256, definition_sha256, *, combo_actions=None, macro_layer_tap=True, direct_protocol=None, leader_default=None):
    """Describe a measured packed image; this grants no release/write approval.

    CODE is SHA256 of permanent packed bytes [APP_START:CODE_END], including
    entry, vectors and OEM erase helper. A linked-window hash is not equivalent.
    The caller must obtain the catalog from a separately trusted source.
    """
    config = ak820_profiles.validate_configuration(configuration)
    if combo_actions is None:
        combo_actions = ['caps-word-toggle']
        if config['nvm_schema'] == extensions.SCHEMA and 'mouse-keys' in config['optional_features']:
            combo_actions.append('mouse-keys')
    return _settings_identity(config, ihx_sha256, code_sha256, definition_sha256,
                              combo_actions=combo_actions, macro_layer_tap=macro_layer_tap, direct_protocol=direct_protocol, leader_default=leader_default)


def _settings_identity(config, ihx_sha256, code_sha256, definition_sha256, *, combo_actions, macro_layer_tap, direct_protocol=None, leader_default=None):
    require(all(_sha(v) for v in (ihx_sha256, code_sha256, definition_sha256)),
            'Invalid settings image digest')
    require(type(combo_actions) in (list, tuple) and (
            list(combo_actions) in ([], ['caps-word-toggle']) or
            (list(combo_actions) == ['caps-word-toggle', 'mouse-keys'] and
             config['nvm_schema'] == extensions.SCHEMA and 'mouse-keys' in config['optional_features'])),
            'Unknown Combo action capability')
    require(type(macro_layer_tap) is bool, 'Invalid macro layer tap capability')
    features = config['optional_features']
    version = config.get('compact_controls_version', 1)
    settings_version = version if 'qmk-settings' in features else min(version, 2)
    if settings_version in (3, 4):
        require(type(leader_default) is dict and set(leader_default) == {'format', 'milliseconds'} and
                leader_default['format'] == 'ak820-leader-default-1', 'Invalid exact-image Leader default')
        extensions.leader_default(leader_default['milliseconds'])
    else:
        require(leader_default is None, 'Unexpected Leader default identity')
    require(direct_protocol is None or (type(direct_protocol) is int and direct_protocol == 1 and 'vialrgb-direct' in features), 'Invalid Direct exact-image capability')
    return {'ihx_sha256': ihx_sha256, 'code_sha256': code_sha256,
            'definition_sha256': definition_sha256, 'nvm_schema': config['nvm_schema'],
            'profile': config['profile'], 'features': sorted(features),
            'supported_keycodes': list(_supported_keycodes(tuple(sorted(features)), macro_layer_tap, config.get('compact_controls_version', 1))),
            'macro_layer_tap': macro_layer_tap,
            **({'compact_controls_version': version, 'settings_record_version': settings_version, 'combo_media': True} if version >= 2 else {}),
            **({'leader_default': leader_default} if settings_version in (3, 4) else {}),
            **({'direct_protocol': 1} if direct_protocol == 1 else {}),
            'combo_actions': list(combo_actions), 'combos_version': 2 if config['nvm_schema'] == extensions.SCHEMA else 1, 'extensions_version': 1 if config['nvm_schema'] in (0x082003, extensions.SCHEMA) else None}


def _catalog_images(catalog):
    """Consume the typed section of an explicitly trusted firmware matrix.

    Matrix measurements describe candidates, not release/install approval.
    Unknown contract fields fail closed so future semantics need a new reader.
    """
    require(type(catalog) is dict and catalog.get('format') == 'ak820-firmware-matrix-1' and
            type(catalog.get('profiles')) is list and type(catalog.get('settings_transitions')) is list,
            'Invalid trusted settings catalog')
    images = {}
    historical_profiles = catalog.get('historical_profiles', [])
    require(type(historical_profiles) is list and all(type(row) is dict and
            type(row.get('settings_identity')) is dict for row in historical_profiles),
            'Invalid historical settings profiles')
    for historical_row, row in ([(False, r) for r in catalog['profiles']] +
                                [(True, r) for r in historical_profiles]):
        require(type(row) is dict, 'Invalid settings catalog row')
        value = row.get('settings_identity')
        if value is None:
            continue
        require(type(value) is dict, 'Invalid settings identity')
        validator = ak820_profiles.validate_source_configuration
        config = validator(row.get('configuration'))
        expected = _settings_identity(config, value.get('ihx_sha256'),
                                             value.get('code_sha256'), value.get('definition_sha256'),
                                             combo_actions=value.get('combo_actions', []), macro_layer_tap=value.get('macro_layer_tap', False), direct_protocol=value.get('direct_protocol'), leader_default=value.get('leader_default'))
        compared = {'combo_actions': [], 'macro_layer_tap': False, **value}
        require(_comparison_bytes(compared) == _comparison_bytes(expected), 'Settings identity fields/features/keycodes differ from configuration')
        require(row.get('profile') == config['profile'] and row.get('identity', {}).get('ihx_sha256') == value['ihx_sha256']
                and row['identity'].get('nvm_schema') == value['nvm_schema'],
                'Settings identity differs from measured image')
        require(value['ihx_sha256'] not in images and
                value['code_sha256'] not in {i['code_sha256'] for i in images.values()},
                'Duplicate or ambiguous settings image')
        images[value['ihx_sha256']] = {**expected, 'build_id': value['nvm_schema'], '_configuration': config}
    current_images = {row['settings_identity']['ihx_sha256'] for row in catalog['profiles']
                      if row.get('settings_identity') is not None}
    historical = catalog.get('historical_sources', [])
    require(type(historical) is list, 'Invalid historical settings sources')
    for source in historical:
        require(type(source) is dict and set(source) == {'ihx_sha256', 'code_sha256'},
                'Unknown historical settings source fields')
        ihx = source['ihx_sha256']
        pinned = _legacy_images().get(ihx) if type(ihx) is str else None
        require(pinned is not None and source['code_sha256'] == pinned['code_sha256'] and
                ihx not in images, 'Unknown or duplicate historical settings source')
        images[ihx] = pinned
    for transition in catalog['settings_transitions']:
        require(type(transition) is dict and set(transition) == {'source', 'target'} and
                transition['source'] in images and transition['target'] in current_images,
                'Unknown settings transition image/fields')
    return images


def _image_configuration(image):
    config = image.get('_configuration')
    if config is None:
        return ak820_profiles._configuration(image.get('profile'), ak820_profiles.PROFILES[image.get('profile')])
    config = ak820_profiles.validate_source_configuration(config)
    require(config['profile'] == image.get('profile'), 'Image configuration profile differs')
    return config


def _profile_images(profile):
    images = profile.get('compatible_images')
    if images is None:
        # Synthetic in-memory profiles used by the isolated model tests.
        return {profile['ihx_sha256']: {'ihx_sha256': profile['ihx_sha256'],
                                        'code_sha256': profile['code_sha256'],
                                        'build_id': pack.BUILD_ID}}
    for key, image in images.items():
        require(image.get('ihx_sha256') == key, 'Settings image index differs')
        if 'supported_keycodes' in image:
            config = _image_configuration(image)
            expected = _settings_identity(config, image.get('ihx_sha256'), image.get('code_sha256'),
                                                 image.get('definition_sha256'), combo_actions=image.get('combo_actions', []), macro_layer_tap=image.get('macro_layer_tap', False), direct_protocol=image.get('direct_protocol'), leader_default=image.get('leader_default'))
            compared = {'combo_actions': [], 'macro_layer_tap': False,
                        **{k: v for k, v in image.items() if k != '_configuration'}}
            require(_comparison_bytes(compared) == _comparison_bytes({**expected, 'build_id': expected['nvm_schema']}),
                    'Settings image metadata differs from exact capability contract')
        if image.get('build_id') == extensions.SCHEMA:
            config = _image_configuration(image)
            require(image.get('extensions_version') == 1 and image.get('combos_version') == 2
                    and config['nvm_schema'] == extensions.SCHEMA
                    and set(image.get('features', ())) == set(config['optional_features'])
                    and len(image.get('features', ())) == len(config['optional_features']),
                    'Schema04 requires reviewed typed module metadata matching configuration')
    return images


def _rom_identity(rom, profile):
    return _match_rom(rom, _profile_images(profile))


def _match_rom(rom, images):
    code_sha256 = pack.digest(rom[pack.APP_START:pack.CODE_END])
    matches = [image for image in images.values()
               if image['code_sha256'] == code_sha256]
    require(len(matches) == 1, 'Running CODE is not an exact reviewed settings image')
    image = matches[0]
    at = pack.MANIFEST_START
    expected = (pack.MAGIC + b'\1\0\0\0' + int(image['build_id']).to_bytes(4, 'little') +
                bytes.fromhex(image['code_sha256']))
    require(rom[at:at+48] == expected, 'Application manifest/build identity differs')
    return image


def validate_rom(rom, profile, expected_identity=None):
    return _validate_rom(rom, profile, _profile_images(profile), expected_identity)


def _validate_rom(rom, profile, images, expected_identity):
    require(len(rom) == 65536, 'Incomplete full ROM')
    native, payload = profile['backup'], profile['payload']
    require(rom[:0x27C0] == native[:0x27C0] and rom[pack.APP_END:] == native[pack.APP_END:],
            'Protected loader/tail differs from the OEM recovery session')
    require(rom[0x27C0:0x27C4] == bytes.fromhex('aa5533cc'), 'Permanent boot marker is missing')
    image = _match_rom(rom, images)
    if expected_identity is not None:
        require((image['ihx_sha256'], image['code_sha256']) == tuple(expected_identity),
                'ROM CODE differs from the recorded source image')
    elif not profile.get('compatible_images'):
        require(rom[pack.APP_START:pack.CODE_END] == payload[:pack.CODE_END-pack.APP_START],
                'Running CODE differs from the exact supported image')
    # The last16 manifest bytes describe the original installation's NVM,
    # which may differ from a fresh migration of the OEM recovery snapshot.
    require(not any(rom[pack.NVM_END+64:pack.MANIFEST_START]), 'Journal header is not empty')
    nvm = rom[pack.NVM_START:pack.NVM_END]
    if image.get('settings_record_version') == 4:
        require(image['build_id'] == extensions.SCHEMA, 'Settings v4 requires schema04')
        return pack.validate_image_nvm(nvm, image['build_id'], allow_blank=True)
    return pack.validate_nvm(nvm, image['build_id'])


def macro_commands(stream):
    """Describe already validated bytecode; operands are binary, not text."""
    logical = pack.macro_stream_length(stream)
    result, commands, text, offset = [], [], bytearray(), 0
    names = {1: 'tap', 2: 'down', 3: 'up', 4: 'delay', 5: 'tap16', 6: 'down16', 7: 'up16'}
    def flush():
        if text:
            commands.append({'text_hex': bytes(text).hex()})
            text.clear()
    while offset < logical:
        value = stream[offset]
        offset += 1
        if value == 0:
            flush()
            result.append(commands)
            commands = []
        elif value == 1:
            flush()
            opcode = stream[offset]
            count = 1 if opcode <= 3 else 2
            operands = stream[offset+1:offset+1+count]
            commands.append({'command': names[opcode], 'operands_hex': operands.hex()})
            offset += 1 + count
        else:
            text.append(value)
    return result


def rgb_modes(image=None):
    # Historical images and old synthetic fixtures used the Direct enum.
    direct = image is None or 'supported_keycodes' not in image or 'vialrgb-direct' in image.get('features', ())
    return RGB_MODES if direct else {1: 2, 2: 6, 3: 13, 4: 14, 5: 31}


def rgb_wire(raw, *, selected=False, image=None):
    require(len(raw) == 8, 'RGB config requires eight saved bytes')
    mode, enabled = raw[0] >> 2, raw[0] & 3
    modes = rgb_modes(image)
    require(enabled in (0, 1) and mode in modes, 'Saved RGB enable/mode is unsupported')
    require(raw[3] <= BRIGHTNESS, 'Saved RGB brightness exceeds the target limit')
    wire = modes[mode] if enabled or selected else 0
    return wire.to_bytes(2, 'little') + bytes((raw[4], raw[1], raw[2], raw[3]))


def translated_rgb_config(raw, source_image, target_image):
    """Preserve the wire effect while encoding the target's exact saved enum."""
    selected = rgb_wire(raw, selected=True, image=source_image)
    effect = int.from_bytes(selected[:2], 'little')
    inverse = {value: key for key, value in rgb_modes(target_image).items()}
    require(effect in inverse, 'Saved RGB effect is unsupported by the selected target image')
    target = bytearray(raw)
    target[0] = inverse[effect] * 4 + (raw[0] & 3)
    return bytes(target)


def combo_settings(nvm, version=1):
    require(version in (1, 2), 'Unknown Combo profile version')
    entries = []
    for index in range(8):
        offset = DeviceAPI.COMBO_OFFSET + index*10
        raw = bytes(nvm[offset:offset+10])
        # Freshly migrated images have an unused all-zero extension.
        if version == 2 or raw == bytes(10):
            data = raw
        else:
            require(raw[4:8] == DeviceAPI.COMBO_MARKER, 'Unknown Combo marker/version')
            data = raw[:4] + bytes(4) + raw[8:]
        entries.append(DeviceAPI.validate_combo(data, version=version).hex())
    return {'version': version, 'entries_hex': entries}


def _validate_combo_actions(combos, image):
    for entry in combos['entries_hex']:
        output = int.from_bytes(bytes.fromhex(entry)[8:10], 'little')
        if image.get('ihx_sha256') == BETA2_ACTIONS_IHX:
            continue
        if image.get('ihx_sha256') == EXPANDED_ACTIONS_IHX:
            require(extensions.beta1_generated_output_valid(output), 'Combo output is unsupported by the exact image')
            continue
        require(all(value == 0 or 4 <= value <= 0xA4 for value in struct.unpack('<4H', bytes.fromhex(entry)[:8])),
                'Combo inputs are unsupported by the exact image')
        require(_legacy_generated_output(output), 'Combo output is unsupported by the exact image')
        require(not 0xA8 <= output <= 0xC2 or image.get('combo_media') is True, 'Media Combo is unsupported by the exact image')
        require(not 0xCD <= output <= 0xDF or 'mouse-keys' in image.get('combo_actions', []),
                'Mouse Keys Combo is unsupported by the exact image')
        require(output != 0x7C73 or 'caps-word-toggle' in image.get('combo_actions', []),
                'Caps Word Combo is unsupported by the exact image')


def _legacy_generated_output(code):
    return (code == 0 or (0 <= code < 0x2000 and
            (4 <= (code & 255) <= 0xa4 or 0xe0 <= (code & 255) <= 0xe7))
            or 0xa8 <= code <= 0xc2 or 0xcd <= code <= 0xdf or code == 0x7c73
            or 0x5000 <= code < 0x50c0 or (0x5200 <= code < 0x5280 and (code & 31) < 6))


def _validate_extension_actions(data, image):
    identity = image.get('ihx_sha256')
    if identity == BETA2_ACTIONS_IHX:
        return
    if identity == EXPANDED_ACTIONS_IHX:
        for entry in data['tap_dance']:
            require(all(extensions.beta1_generated_output_valid(code) for code in struct.unpack('<5H', bytes.fromhex(entry))[:4]),
                    'Tap Dance output is unsupported by the exact image')
        for entry in data['key_overrides']:
            trigger, replacement = struct.unpack('<HH', bytes.fromhex(entry)[:4])
            require((trigger == 0 or 4 <= trigger <= 0xA4) and extensions.output_valid(replacement, False),
                    'Key Override action is unsupported by the exact image')
        return
    for entry in data['tap_dance']:
        require(all(_legacy_generated_output(code) for code in struct.unpack('<5H', bytes.fromhex(entry))[:4]),
                'Tap Dance output is unsupported by the exact image')
    for entry in data['key_overrides']:
        trigger, replacement = struct.unpack('<HH', bytes.fromhex(entry)[:4])
        require(trigger == 0 or 4 <= trigger <= 0xA4, 'Key Override trigger is unsupported by the exact image')
        require(replacement == 0 or (replacement < 0x2000 and 4 <= (replacement & 255) <= 0xa4),
                'Key Override output is unsupported by the exact image')
    for entry in data['alt_repeat_keys']:
        for code in struct.unpack('<HHBB', bytes.fromhex(entry))[:2]:
            require(code == 0 or (code < 0x5000 and 4 <= (code & 255) <= 0xa4),
                    'Alt Repeat output is unsupported by the exact image')


def _combo_capable(profile, identity=None):
    return _has_combos(_profile_images(profile)[identity or profile['ihx_sha256']])


def _has_combos(image):
    version = image.get('combos_version')
    require(version in (None, 1, 2), 'Unknown Combo profile version')
    return version in (1, 2)


def _extensions_from_explicit_record(nvm, *, version, default_leader=None):
    require(version == 4 and len(nvm) == 0x1800 and
            nvm[37:40] == extensions.SCHEMA.to_bytes(3, 'little'),
            'Only explicit schema04 v4 extension records are supported')
    record = bytes(nvm[extensions.SETTINGS_ADDR:extensions.SETTINGS_ADDR + 52])
    require(record not in (bytes(52), b'\xff' * 52), 'Settings record is erased')
    require(record[:5] == b'QS\x04\x2d\xff', 'Settings record version differs from exact v4 image')
    return extensions.from_nvm(nvm, version=version, default_leader=default_leader)


def settings_from_nvm(nvm, rgb_mode, *, combos=False, direct_capable=False, settings_version=None, default_leader=None):
    schema = int.from_bytes(nvm[37:40], 'little')
    require(schema == extensions.SCHEMA and settings_version == 4,
            'Only explicit schema04 v4 settings are supported')
    metadata = pack.validate_nvm(nvm, schema)
    length = metadata['published_macro_length']
    stream = nvm[pack.MACRO_ADDR:pack.MACRO_ADDR+length]
    keys = [{'layer': layer, 'row': row, 'column': col,
             'keycode': int.from_bytes(nvm[DeviceAPI.key_offset(layer, (row, col)):
                                           DeviceAPI.key_offset(layer, (row, col))+2], 'big')}
            for layer in range(6) for row, col in PHYSICAL]
    encoders = [{'layer': layer, 'direction': direction,
                 'keycode': int.from_bytes(nvm[DeviceAPI.encoder_offset(layer, direction):
                                               DeviceAPI.encoder_offset(layer, direction)+2], 'big')}
                for layer in range(6) for direction in (0, 1)]
    result = {'keys': keys, 'encoders': encoders, 'layout_options': nvm[40],
            'macros': {'count': 16, 'capacity': pack.MACRO_SIZE, 'published_length': length,
                       'logical_length': metadata['logical_macro_length'],
                       'data_hex': stream.hex(), 'commands': macro_commands(stream)},
            'rgb': {'saved_config_hex': nvm[24:32].hex(), 'current_mode_hex': rgb_mode.hex(),
                    'saved_source': 'NVM[24:32]', 'current_source': 'VialRGB 0x08/0x41'},
            'limitations': ([
                'Direct HSV palette is RAM-only; a separate direct-ram.json sidecar is required to recover it.',
                'Current RGB flags are sampled separately from NVM and the palette generation.',
                *LIMITATIONS[2:]] if direct_capable else LIMITATIONS)}
    if schema == extensions.SCHEMA:
        result['extensions'] = _extensions_from_explicit_record(
            nvm, version=settings_version, default_leader=default_leader)
    if combos:
        result['combos'] = combo_settings(nvm, version=2 if settings_version == 4 else 1)
    return result


def _settings_ids(api, config):
    """Match the public form before adding the exact image's private selectors."""
    public, cursor = [], 0
    while True:
        page = api.settings_query(cursor)
        if not page:
            break
        require(page[0] > cursor, 'Settings capability pagination did not advance')
        public.extend(page)
        cursor = page[-1]
    require(public == config['runtime_qmk_settings'], 'Settings capabilities differ')
    private = config.get('runtime_ak820_settings', [])
    if config.get('compact_controls_version') == 4:
        private = ['ak820_' + str(qsid) for qsid in private]
    return public + private


def _check_getters(api, settings, image=None):
    if 'extensions' in settings:
        require(image is not None, 'Missing typed image metadata')
        config = _image_configuration(image)
        features = config['optional_features']
        data = settings['extensions']
        for qsid in _settings_ids(api, config):
            require(api.get_setting(qsid) == data['qmk_settings'][str(qsid)], 'Settings getter differs')
        counts = api.dynamic_entry_counts()
        expected_counts = (8 if 'tap-dance' in features else 0, 8,
                           8 if 'key-overrides' in features else 0)
        if image.get('settings_record_version') == 4:
            expected_counts += (8,)
        require(counts == expected_counts, 'Dynamic capabilities differ')
        for kind, feature in (('tap_dance','tap-dance'), ('key_overrides','key-overrides')):
            if feature in features:
                for index, raw in enumerate(data[kind]):
                    require(api.get_extension(kind, index).hex() == raw, 'Extension getter differs')
        if image.get('settings_record_version') == 4:
            for index, raw in enumerate(data['alt_repeat_keys']):
                require(api.get_alt_repeat(index).hex() == raw, 'Alt Repeat getter differs')
    if 'combos' in settings:
        require(api.combo_count() == 8, 'Combo count differs')
        for index, data in enumerate(settings['combos']['entries_hex']):
            require(api.get_combo(index) == bytes.fromhex(data), 'Combo getter differs from saved NVM')
    for item in settings['keys']:
        require(api.get_key(item['layer'], (item['row'], item['column'])) == item['keycode'],
                'Key getter differs from saved NVM: ' + str(item))
    for item in settings['encoders']:
        require(api.get_encoder(item['layer'], item['direction']) == item['keycode'],
                'Encoder getter differs from saved NVM: ' + str(item))
    require(api.get_layout_options() == settings['layout_options'], 'Layout getter differs from saved NVM')
    stream = bytes.fromhex(settings['macros']['data_hex'])
    require(api.macros() == stream + bytes(pack.MACRO_SIZE-len(stream)), 'Macro getter differs from published NVM')
    require(api.rgb_mode().hex() == settings['rgb']['current_mode_hex'], 'RGB RAM differs from saved settings')


def _require_live_settings_qualified(profile):
    image = _profile_images(profile)[profile['ihx_sha256']]
    require(image.get('settings_record_version', 1) < 3 and
            image.get('build_id', 0) < 0x082003,
            'Settings v3+ exact-image qualification and identity gates are pending')


def capture_settings(api, profile):
    _require_live_settings_qualified(profile)
    api.status()
    require(set(api.definition()) == set(PHYSICAL), 'Physical definition coordinates differ')
    rom = api.read_code(0, 65536)
    validate_rom(rom, profile)
    nvm = rom[pack.NVM_START:pack.NVM_END]
    require(api.read_nvm() == nvm, 'NVM changed during export')
    rgb = api.rgb()
    image = _rom_identity(rom, profile)
    require(rgb['effects'] == sorted(rgb_modes(image).values()) and rgb['info_hex'] == '0100a0',
            'RGB capabilities differ from the supported image')
    current = bytes.fromhex(rgb['mode_hex'])
    require(current == rgb_wire(nvm[24:32], image=image),
            'RGB RAM and saved NVM differ; save the intended settings explicitly before export')
    settings = settings_from_nvm(nvm, current, combos=_combo_capable(profile, _rom_identity(rom, profile)['ihx_sha256']), direct_capable=image.get('direct_protocol') == 1, settings_version=image.get('settings_record_version', 1), default_leader=image.get('leader_default', {}).get('milliseconds'))
    if 'combos' in settings:
        _validate_combo_actions(settings['combos'], image)
    _validate_extension_actions(settings['extensions'], image)
    _check_getters(api, settings, _rom_identity(rom, profile))
    require(api.read_nvm() == nvm, 'NVM changed during getters; export is not a firmware freeze')
    require(api.rgb_mode() == current, 'RGB changed during export')
    api.status()
    return rom, nvm, settings


def _record(data):
    return {'size': len(data), 'sha256': pack.digest(data)}


def export_settings(api, output, profile):
    """Publish a new local backup only after rereading and validating all files."""
    _require_live_settings_qualified(profile)
    output = Path(output).absolute()
    require(not output.exists() and not output.is_symlink(), 'Backup output already exists; choose a new directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.' + output.name + '-pending-', dir=output.parent))
    try:
        api.trace.flush()
        trace_start = Path(api.trace.name).stat().st_size
        api.boot_liveness()
        rom, nvm, settings = capture_settings(api, profile)
        api.trace.flush()
        with Path(api.trace.name).open('rb') as trace:
            trace.seek(trace_start)
            read_log = trace.read()
        files = {'settings.json': canonical(settings), 'before-full-rom.bin': rom,
                 'saved-nvm.bin': nvm, 'read-log.jsonl': read_log, '.gitignore': b'*\n'}
        source_image = _rom_identity(rom, profile)
        if source_image.get('direct_protocol') == 1:
            palette = api.direct_snapshot()
            require(palette is not None, 'Exact image Direct capability unavailable at runtime')
            files['direct-ram.json'] = canonical(validate_direct_palette(palette))
            api.trace.flush()
            with Path(api.trace.name).open('rb') as trace:
                trace.seek(trace_start)
                files['read-log.jsonl'] = trace.read()
        manifest = {'format': FORMAT_V2 if source_image['build_id'] == extensions.SCHEMA else FORMAT, 'created_utc': datetime.now(timezone.utc).isoformat(),
                    'device': DEVICE, 'definition_sha256': profile['definition_sha256'],
                    'nvm_schema': source_image['build_id'], 'source_build_id': source_image['build_id'],
                    'source_ihx_sha256': source_image['ihx_sha256'],
                    'code_sha256': source_image['code_sha256'],
                    'counts': {'layers': 6, 'physical_keys': 83, 'assignments': 498,
                               'encoder_assignments': 12, 'macros': 16, 'macro_capacity': pack.MACRO_SIZE},
                    'scope': 'saved supported settings and exposed RGB values; not all current RAM',
                    'files': {name: _record(data) for name, data in files.items()}}
        for name, data in {**files, 'manifest.json': canonical(manifest)}.items():
            with (temp / name).open('xb') as target:
                target.write(data)
                target.flush()
                os.fsync(target.fileno())
        validate_backup(temp, profile)
        require(not output.exists() and not output.is_symlink(), 'Backup output appeared during export')
        # A completed destination is nonempty and cannot be replaced by rename.
        # Windows also rejects any existing destination. No ready backup is overwritten.
        temp.rename(output)
        return validate_backup(output, profile)
    finally:
        if temp.exists():
            shutil.rmtree(temp)


def _read_file(folder, name, maximum):
    path = folder / name
    require(not path.is_symlink() and path.is_file(), 'Missing or linked backup file: ' + name)
    require(path.stat().st_size <= maximum, 'Oversized backup file: ' + name)
    with path.open('rb') as source:
        data = source.read(maximum+1)
    require(len(data) <= maximum, 'Backup file grew during read: ' + name)
    return data


def validate_backup(path, profile, expected_identity=None, *, retain_files=False):
    """Read immutable bytes, verify hashes and derive values from saved NVM.

    JSON supplies no writable addresses or USB packets. Even a self-consistent
    edited settings.json must agree with the exact supported ROM and NVM.
    """
    path = Path(path).absolute()
    require(path.is_dir() and not path.is_symlink(), 'Backup must be a real directory')
    raw = _read_file(path, 'manifest.json', 65536)
    identity = pack.digest(raw)
    require(expected_identity is None or identity == expected_identity, 'Backup manifest changed after validation')
    manifest = _json(raw)
    require(isinstance(manifest, dict) and manifest.get('format') in (FORMAT, FORMAT_V2), 'Unknown backup format')
    require(set(manifest) <= {'format', 'created_utc', 'device', 'definition_sha256', 'nvm_schema',
                            'source_build_id', 'source_ihx_sha256', 'code_sha256', 'counts', 'scope', 'files'},
            'Unknown backup manifest field')
    require(_comparison_bytes(manifest.get('device')) == _comparison_bytes(DEVICE), 'Backup device identity differs')
    source_ihx = manifest.get('source_ihx_sha256')
    source_code = manifest.get('code_sha256')
    # Validate the capabilities once per read, including the complete list
    # of allowed keycodes. Derive ROM and Combo checks from that same set.
    images = _profile_images(profile)
    image = images.get(source_ihx)
    require(image is not None and image['code_sha256'] == source_code and
            manifest.get('definition_sha256') == profile['definition_sha256'] and
            type(manifest.get('nvm_schema')) is int and manifest['nvm_schema'] == image['build_id'] and
            type(manifest.get('source_build_id')) is int and manifest['source_build_id'] == image['build_id'],
            'Unsupported backup firmware/definition/schema')
    require(manifest['format'] == (FORMAT_V2 if image['build_id'] == extensions.SCHEMA else FORMAT), 'Backup format/schema mismatch')
    require(manifest.get('counts') == {'layers': 6, 'physical_keys': 83, 'assignments': 498,
                                     'encoder_assignments': 12, 'macros': 16, 'macro_capacity': pack.MACRO_SIZE},
            'Backup dimensions differ')
    require(isinstance(manifest.get('files'), dict) and set(manifest['files']) in (set(FILES), set(FILES) | {'direct-ram.json'}),
            'Unexpected backup files')
    limits = dict(FILES)
    if 'direct-ram.json' in manifest['files']:
        require(image.get('direct_protocol') == 1, 'RAM palette requires exact-image Direct capability')
        limits['direct-ram.json'] = 4096
    files = {name: _read_file(path, name, limit) for name, limit in limits.items()}
    for name, data in files.items():
        require(manifest['files'][name] == _record(data), 'Backup hash/size mismatch: ' + name)
    require(_read_file(path, 'manifest.json', 65536) == raw, 'Backup manifest changed during read')
    require(files['.gitignore'] == b'*\n', 'Backup Git exclusion is missing')
    rom, nvm = files['before-full-rom.bin'], files['saved-nvm.bin']
    _validate_rom(rom, profile, images, (source_ihx, source_code))
    require(nvm == rom[pack.NVM_START:pack.NVM_END], 'Saved NVM differs from the full ROM')
    settings = _json(files['settings.json'])
    expected = settings_from_nvm(nvm, rgb_wire(nvm[24:32], image=image), combos=_has_combos(image), direct_capable=image.get('direct_protocol') == 1, settings_version=image.get('settings_record_version', 1), default_leader=image.get('leader_default', {}).get('milliseconds'))
    for item in expected['keys'] + expected['encoders']:
        if macro_layer_tap_keycode(item['keycode']):
            require(image_keycode_supported(item['keycode'], image,
                    context='encoder' if 'direction' in item else 'matrix'),
                    'Unsupported macro layer tap keycode in backup source')
    for commands in expected['macros']['commands']:
        for command in commands:
            if command.get('command') in ('tap16', 'down16', 'up16'):
                value = int.from_bytes(bytes.fromhex(command['operands_hex']), 'little')
                require(not macro_layer_tap_keycode(value),
                        'Unsupported macro layer tap keycode in backup source macro')
    if 'combos' in expected:
        _validate_combo_actions(expected['combos'], image)
    _validate_extension_actions(expected['extensions'], image)
    require(_comparison_bytes(settings) == _comparison_bytes(expected), 'Settings JSON differs from validated NVM or RGB contract')
    result = {'path': path, 'identity': identity, 'manifest': manifest, 'settings': expected,
              'rom': rom, 'nvm': nvm, 'source_identity': (source_ihx, source_code),
              **({'direct_ram': validate_direct_palette(_json(files['direct-ram.json']))}
                 if 'direct-ram.json' in files else {})}
    return (result, {'manifest.json': raw, **files}) if retain_files else result


def macro_layer_tap_keycode(code):
    return type(code) is int and 0x40 <= code >> 8 <= 0x45 and 0xF0 <= (code & 255) <= 0xFF


def keycode_supported(code, *, features=(), compact_controls_version=2):
    """Conservative current-build allowlist, including documented tap fallbacks.

    quantum/keymap_common.c, quantum.c, process_rgb.c and enabled key processors
    define this list. Unknown feature namespaces are never silently restored.
    """
    if type(code) is not int or not 0 <= code <= 65535:
        return False
    require(set(features) <= MODULE_FEATURES and len(features) == len(set(features)), 'Unknown settings feature profile')
    if compact_controls_version >= 4 and 0x7000 <= code <= 0x701D and not 0x7011 <= code <= 0x7013:
        if {'qmk-settings', 'one-shot', 'gui-lock', 'mac-pc', 'ctrl-gui-swap'} <= set(features):
            return True
    if compact_controls_version >= 4 and (code == 0x7C7B or 0x52E0 <= code <= 0x52E5 or
                                          ('one-shot' in features and (0x5280 <= code <= 0x5285 or
                                                                       0x7C5A <= code <= 0x7C5C))):
        return True
    if compact_controls_version >= 2 and (0x7C50 <= code <= 0x7C52 or 0x7E00 <= code <= 0x7E02):
        return True
    optional = {
        'nkro-control': (0x7011, 0x7012, 0x7013),
        'space-cadet': range(0x7C18, 0x7C1F) if compact_controls_version >= 4 else (0x7C1A, 0x7C1B, 0x7C1E),
        'gui-lock': (0x7009, 0x700A, 0x700B),
        'ctrl-gui-swap': (0x701B, 0x701C, 0x701D),
        'mac-pc': (0x7014, 0x7015, 0x7016),
        'auto-shift': (0x7C13, 0x7C14, 0x7C15),
        'dynamic-macros': tuple(range(0x7C53, 0x7C58)),
        'leader': (0x7C58,),
        'grave-escape': (0x7C16,),
    }
    if any(feature in features and code in values for feature, values in optional.items()):
        return True
    mouse_key = lambda value: ('mouse-keys' in features and
        (0xCD <= value <= 0xDF if compact_controls_version >= 4 else
         (0xCD <= value <= 0xD5 or 0xD9 <= value <= 0xDC)))
    if mouse_key(code):
        return True
    if 'tap-dance' in features and 0x5700 <= code <= 0x5707:
        return True
    if 'key-overrides' in features and code in (0x7C5D, 0x7C5E, 0x7C5F):
        return True
    basic = lambda value: (value in (0, 1) or 4 <= value <= 0xC2 or 0xE0 <= value <= 0xE7 or
                           mouse_key(value))
    if code < 256:
        return basic(code)
    if code < 0x4000:  # modifiers; mod-tap retains its existing tap-only fallback
        return basic(code & 255)
    if code < 0x5000:  # layer-tap retains tap-only fallback, known layers only
        return macro_layer_tap_keycode(code) or ((code >> 8) & 15 < 6 and basic(code & 255))
    if code < 0x5200:
        return ((code - 0x5000) >> 5) < 6
    if (code & 0xFFE0) in (0x5200, 0x5220, 0x5240, 0x5260, 0x52C0):
        return (code & 31) < 6
    if 0x52A0 <= code <= 0x52BF:  # existing held-mod OSM fallback, not one-shot
        return True
    return (0x7700 <= code <= 0x770F or 0x7820 <= code <= 0x782A or
            code in (0x7C00, 0x7C01, 0x7C02, 0x7C03, 0x7C73,
                     0x7C77, 0x7C78, 0x7C79, 0x7C7A))


def image_keycode_supported(code, image, *, context='matrix'):
    require(context in ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up'), 'Unknown keycode source')
    if type(code) is not int or not 0 <= code <= 65535:
        return False
    identity = image.get('ihx_sha256')
    if identity == BETA2_ACTIONS_IHX:
        # Backlight and Esc/Caps Magic run on press. The release is inert.
        if 0x7800 <= code <= 0x7806 or 0x7020 <= code <= 0x7022:
            return True
        # A paired Vial tap can use the same controls as the encoder. The
        # interpreter owns both edges and the QSID 18 delay between them.
        # A macro has no physical source slot for a pending Tap Dance.
        if context == 'macro-tap':
            if 0x5700 <= code <= 0x5707:
                return False
            context = 'encoder'
        if context == 'encoder' and (0x7C50 <= code <= 0x7C52 or 0x7E00 <= code <= 0x7E02):
            return True
        if context == 'encoder' and code == 0x7C58:
            return 'leader' in image.get('features', ())
    if identity in (EXPANDED_ACTIONS_IHX, BETA2_ACTIONS_IHX):
        if 0x7C13 <= code <= 0x7C15 and context == 'encoder':
            return 'auto-shift' in image.get('features', ())
        if (0x7C10 <= code <= 0x7C12 or 0x7C53 <= code <= 0x7C57 or
                0x7C70 <= code <= 0x7C72):
            return 'dynamic-macros' in image.get('features', ()) and context in ('matrix', 'encoder')
        if 0x782B <= code <= 0x782D:
            return True
    if macro_layer_tap_keycode(code) and (context != 'matrix' or image.get('macro_layer_tap') is not True):
        return False
    if not keycode_supported(code, features=image.get('features', ()), compact_controls_version=image.get('compact_controls_version', 1)):
        return False
    if 'supported_keycodes' in image and code not in image['supported_keycodes']:
        return False
    # Unpaired macro primitives cannot own a tap-only control.
    if image.get('compact_controls_version', 1) >= 4 and context.startswith('macro') and (
            code == 0x7C7B or 0x7C5A <= code <= 0x7C5C or 0x5280 <= code <= 0x5285 or
            0x52C0 <= code <= 0x52C5 or 0x52E0 <= code <= 0x52E5):
        return False
    if 0x5700 <= code <= 0x5707:
        return context == 'matrix' or (context == 'encoder' and image.get('compact_controls_version') == 4)
    # These compact processors admit physical matrix positions only.
    if context != 'matrix' and (0x7C53 <= code <= 0x7C58 or
                                0x7C13 <= code <= 0x7C15 or 0x7C50 <= code <= 0x7C52 or
                                0x7E00 <= code <= 0x7E02):
        return False
    if context.startswith('macro') and 0x7C5D <= code <= 0x7C5F and context != 'macro-tap':
        return False
    if context.startswith('macro') and 0x7C18 <= code <= 0x7C1E:
        return False
    return True


def macro_chunks(stream):
    logical = pack.macro_stream_length(stream)
    require(16 <= len(stream) <= pack.MACRO_SIZE, 'Macro stream size is unsupported')
    # Publish at exactly the saved length. Earlier chunks must not contain the
    # sixteenth terminator, otherwise firmware publishes early and ignores tail.
    final_start = max(0, len(stream)-28)
    require(final_start < logical, 'Published macro padding cannot be reproduced (more than27 bytes)')
    chunks, offset = [], 0
    while offset < final_start:
        count = min(28, final_start-offset)
        chunks.append((offset, stream[offset:offset+count]))
        offset += count
    chunks.append((offset, stream[offset:]))
    return chunks


def plan_restore(backup, profile, target_nvm=None):
    """Plan a production-facing restore; v3 and later remain blocked."""
    _require_live_settings_qualified(profile)
    prepared = _prepare_restore(backup, profile, target_nvm)
    return _plan_restore_prepared(*prepared)


def _plan_restore_offline(backup, profile, target_nvm=None):
    """Compute unapproved offline evidence, not permission to write."""
    return _plan_restore_prepared(*_prepare_restore(backup, profile, target_nvm))


def _prepare_restore(backup, profile, target_nvm):
    backup = validate_backup(backup['path'], profile, backup['identity'])
    target_nvm = bytes(target_nvm if target_nvm is not None else
                       profile['payload'][pack.NVM_START-pack.APP_START:pack.NVM_END-pack.APP_START])
    target_schema = int.from_bytes(target_nvm[37:40], 'little')
    pack.validate_nvm(target_nvm, target_schema)
    require(not ('extensions' in backup['settings'] and target_schema != extensions.SCHEMA), 'Extension schema downgrade is forbidden')
    require(target_schema == _profile_images(profile)[profile['ihx_sha256']]['build_id'],
            'Target NVM schema differs from exact image')
    images = list(_profile_images(profile).values())
    target_image = _profile_images(profile)[profile['ihx_sha256']]
    source_image = _profile_images(profile)[backup['source_identity'][0]]
    return backup, profile, target_nvm, target_schema, images, target_image, source_image


def _plan_restore_prepared(backup, profile, target_nvm, target_schema, images, target_image, source_image):
    settings, nvm = backup['settings'], backup['nvm']
    target_identity = (profile['ihx_sha256'], profile['code_sha256'])
    require(backup['source_identity'] == target_identity,
            'Settings migration between images is unsupported')
    target_features = target_image.get('features', ())
    target_version = target_image.get('settings_record_version', 1)
    target_default = target_image.get('leader_default', {}).get('milliseconds')
    require(set(target_features) <= MODULE_FEATURES, 'Unknown settings feature profile')
    source_rank = next(i for i, image in enumerate(images)
                       if (image['ihx_sha256'], image['code_sha256']) == backup['source_identity'])
    target_rank = next(i for i, image in enumerate(images)
                       if (image['ihx_sha256'], image['code_sha256']) == target_identity)
    if 'settings_transitions' in profile:
        require(backup['source_identity'] == target_identity or
                {'source': backup['source_identity'][0], 'target': target_identity[0]} in profile['settings_transitions'],
                'Settings transition is not explicitly reviewed for these exact images')
    else:
        require(source_rank <= target_rank,
                'Settings restore would downgrade firmware; only same-image or approved forward transitions are allowed')
    extension_data = backup['settings'].get('extensions')
    if target_version >= 3:
        require(source_image.get('settings_record_version', 1) == target_version and extension_data is not None
                and source_image['build_id'] == target_schema,
                'Settings migration between schemas or record versions is forbidden')
    if target_schema == extensions.SCHEMA and extension_data is None:
        extension_data = _extensions_from_explicit_record(target_nvm, version=target_version, default_leader=target_default)
        require(extension_data['qmk_settings'] == extensions.decode_settings(extensions.settings_record(version=target_version, default_leader=target_default)) and
                all(v == bytes(10).hex() for kind in ('tap_dance','key_overrides') for v in extension_data[kind]),
                'Legacy backup cannot overwrite nondefault target extensions')
    if extension_data is not None:
        _validate_extension_actions(extension_data, target_image)
        extension_data = {**extension_data, 'qmk_settings': extensions.normalize_settings(extension_data['qmk_settings'], version=target_version, source_version=source_image.get('settings_record_version', 1), default_leader=target_default)}
        target_extensions = _extensions_from_explicit_record(target_nvm, version=target_version, default_leader=target_default)
        for kind, feature in (('tap_dance','tap-dance'), ('key_overrides','key-overrides')):
            require(feature in target_features or extension_data[kind] == target_extensions[kind],
                    'Inactive module data differs: ' + kind)
        config = _image_configuration(target_image)
        writable_ids = {str(i) for i in config['runtime_qmk_settings']}
        writable_ids.update(('ak820_' + str(i) if target_version == 4 else str(i))
                            for i in config.get('runtime_ak820_settings', []))
        for qsid in extension_data['qmk_settings']:
            require(qsid in writable_ids or extension_data['qmk_settings'][qsid] ==
                    target_extensions['qmk_settings'][qsid], 'Inactive QMK setting differs')
    blockers = []
    combo_entries = None
    if _combo_capable(profile):
        target_combos = combo_settings(target_nvm, version=target_image.get('combos_version', 1))
        if 'combos' in settings:
            _validate_combo_actions(settings['combos'], target_image)
            combo_entries = settings['combos']['entries_hex']
        else:
            require(all(data == bytes(10).hex() for data in target_combos['entries_hex']),
                    'Legacy backup has no Combos; existing target Combos must not be cleared')
    else:
        require('combos' not in settings, 'Target firmware does not support Combos')
    for item in settings['keys'] + settings['encoders']:
        context = 'encoder' if 'direction' in item else 'matrix'
        if not image_keycode_supported(item['keycode'], target_image, context=context):
            blockers.append('Unsupported keycode ' + hex(item['keycode']) + ': ' + str(item))
    raw = nvm[24:32]
    selected_rgb = rgb_wire(raw, selected=True, image=source_image)
    if int.from_bytes(selected_rgb[:2], 'little') not in rgb_modes(target_image).values():
        blockers.append('Saved RGB effect is unsupported by the selected target image')
    if int.from_bytes(selected_rgb[:2], 'little') == 1:
        blockers.append('Direct Control palette has no getter; selected Direct mode cannot be preserved')
    if raw[5:8] != target_nvm[29:32] or raw[6:8] != bytes(2):
        blockers.append('Saved RGB flags/padding have no setter or differ from the target')
    # Only the two v4 header fields have setters. All other differences
    # in the saved core settings must remain blockers.
    for start, end in ((2, 24), (32, 37)):
        source_core, target_core = bytearray(nvm[start:end]), bytearray(target_nvm[start:end])
        if target_version == 4 and start == 2:
            source_core[1] = target_core[1]
            source_core[3] = (source_core[3] & ~4) | (target_core[3] & 4)
        if source_core != target_core:
            blockers.append(f'Core NVM configuration {start}..{end-1} has no restore setter')
    stream = bytes.fromhex(settings['macros']['data_hex'])
    try:
        chunks = macro_chunks(stream)
    except ValueError as error:
        blockers.append(str(error))
        chunks = []
    # Validate key-bearing macro commands as well as matrix/encoder values.
    for number, commands in enumerate(settings['macros']['commands']):
        for command in commands:
            name = command.get('command', '')
            if name in ('tap', 'down', 'up', 'tap16', 'down16', 'up16'):
                operands = bytes.fromhex(command['operands_hex'])
                value = int.from_bytes(operands, 'little')
                if len(operands) == 2 and value > 0xFF00:
                    value = (value & 255) << 8  # firmware's encoded low-zero keycode
                if not image_keycode_supported(value, target_image, context='macro-' + name.removesuffix('16')):
                    blockers.append(f'Unsupported keycode in macro {number}: {value:#06x}')
    require(not blockers, 'Settings cannot be restored before any erase/write:\n' + '\n'.join(blockers))
    return {'extension_features': target_features, 'extension_data': extension_data, 'combo_entries': combo_entries, 'key_count': 498, 'encoder_count': 12, 'macro_chunks': chunks,
            'settings_record_version': target_version, 'leader_default': target_default,
            'rgb_saved_mode': selected_rgb, 'rgb_effective_mode': rgb_wire(raw, image=source_image),
            'rgb_saved_config': translated_rgb_config(raw, source_image, target_image),
            'limitations': list(settings['limitations']) + (['Runtime NKRO mode and pending One Shot modifiers are volatile; not restored.']
                if target_features else []), 'requires_physical_unlock': True}


def recheck_source(api, backup, profile):
    backup = validate_backup(backup['path'], profile, backup['identity'])
    rom = api.read_code(0, 65536)
    validate_rom(rom, profile, backup['source_identity'])
    require(rom == backup['rom'], 'Source ROM/settings changed after backup; start a new operation')
    _check_getters(api, backup['settings'], _rom_identity(rom, profile))
    require(api.read_nvm() == backup['nvm'], 'Source NVM changed after backup')
    api.status()


def require_target_backup(backup, profile):
    """Require a captured target snapshot to contain the selected image."""
    backup = validate_backup(backup['path'], profile, backup['identity'])
    expected = (profile['ihx_sha256'], profile['code_sha256'])
    require(backup['source_identity'] == expected,
            'Target firmware differs from the selected image; settings cannot be restored')
    return backup


def verify_restore(api, backup, profile):
    backup = validate_backup(backup['path'], profile, backup['identity'])
    rom, nvm, actual = capture_settings(api, profile)
    expected_target = (profile['ihx_sha256'], profile['code_sha256'])
    require(_rom_identity(rom, profile)['ihx_sha256'] == expected_target[0] and
            _rom_identity(rom, profile)['code_sha256'] == expected_target[1],
            'Final running firmware differs from the selected target image')
    expected_settings = dict(backup['settings'])
    expected_settings['limitations'] = actual['limitations']
    if 'extensions' in expected_settings and 'extensions' in actual:
        images = _profile_images(profile)
        source = images[backup['source_identity'][0]]
        target = images[profile['ihx_sha256']]
        if target.get('settings_record_version', 1) == 3:
            require(source.get('settings_record_version', 1) == 3,
                    'Earlier settings records are ineligible for a v3 image')
        expected_settings['extensions'] = {**expected_settings['extensions'], 'qmk_settings': extensions.normalize_settings(expected_settings['extensions']['qmk_settings'], version=target.get('settings_record_version', 1), source_version=source.get('settings_record_version', 1), default_leader=target.get('leader_default', {}).get('milliseconds'))}
    images = _profile_images(profile)
    rgb = translated_rgb_config(backup['nvm'][24:32], images[backup['source_identity'][0]],
                                images[profile['ihx_sha256']])
    expected_settings['rgb'] = {**expected_settings['rgb'], 'saved_config_hex': rgb.hex()}
    if _combo_capable(profile) and 'combos' not in expected_settings:
        require(all(data == bytes(10).hex() for data in actual['combos']['entries_hex']),
                'Legacy restore target Combos are not empty')
        expected_settings['combos'] = actual['combos']
    if 'extensions' in actual and 'extensions' not in expected_settings:
        expected_settings['extensions'] = actual['extensions']
        require(actual['extensions']['qmk_settings'] == extensions.decode_settings(extensions.settings_record(version=images[profile['ihx_sha256']].get('settings_record_version', 1), default_leader=images[profile['ihx_sha256']].get('leader_default', {}).get('milliseconds'))) and all(v == bytes(10).hex() for kind in ('tap_dance','key_overrides') for v in actual['extensions'][kind]), 'Legacy restore target extensions differ')
    require(_comparison_bytes(actual) == _comparison_bytes(expected_settings), 'Final restored settings differ from the backup')
    # User values are compared, not journal data, unused slots, stale macro tail
    # or the new firmware's initial-config manifest digest.
    return {'verified': True, 'rom_sha256': pack.digest(rom), 'nvm_sha256': pack.digest(nvm),
            'keys': 498, 'encoders': 12, 'macros': 16, 'rgb_saved_bytes': 8,
            'physical_behavior': 'not tested', 'power_loss_persistence': 'not tested'}


def restore_settings(api, backup, profile, before_write=None, *, target_backup=None):
    """Restore with exclusive API ownership; concurrent or nested restores fail."""
    _require_live_settings_qualified(profile)
    require(api._operation_lock.acquire(blocking=False), 'DeviceAPI is owned by another operation')
    try:
        require(not api._restore_active and not api._guard_active, 'Reentrant settings restore is forbidden')
        api._restore_active = True
        try:
            return _restore_settings(api, backup, profile, before_write, target_backup=target_backup)
        finally:
            api._restore_active = False
            if hasattr(api, '_invalidate_write_identity'):
                api._invalidate_write_identity()
    finally:
        api._operation_lock.release()


def _restore_settings_fields(api, ids, values, expected, plan, write, durable):
    version = plan['settings_record_version']
    record = extensions.settings_slice(version)
    current = extensions.decode_settings(bytes(expected[record]), version=version,
                                         default_leader=plan['leader_default'])
    if version == 4:
        current.update(extensions.header_settings(expected))
    for qsid in ids:
        value = values[str(qsid)]
        if api.get_setting(qsid) != value or extensions.reapply_setting(qsid, version):
            write('setting:' + str(qsid), lambda: api.set_setting(qsid, value))
            if current[str(qsid)] != value:
                current[str(qsid)] = value
                if version == 4 and qsid in extensions.V4_HEADER:
                    extensions.update_header(expected, qsid, value)
                else:
                    record_values = {k: v for k, v in current.items() if k not in extensions.V4_HEADER}
                    expected[record] = extensions.settings_record(record_values, version=version, default_leader=plan['leader_default'])
            durable('setting')
    require(current == values, 'Unexposed settings differ')


def _restore_settings(api, backup, profile, before_write=None, *, target_backup=None):
    """Restore through existing commands; any failure leaves evidence and stops.

    The installer has to request fresh physical unlock. The target snapshot is
    created here unless the same workflow already exported it before unlock.
    No rollback, reset, retry or command replay occurs on an exception.
    """
    require(api.allow_writes, 'Settings restore requires explicit write mode')
    backup = copy.deepcopy(backup)
    require(validate_backup(backup['path'], profile, backup['identity']) == backup,
            'Selected settings backup changed before restore')
    if target_backup is None:
        target_backup = export_settings(api, api.output / ('before-restore-' +
                                       datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')), profile)
    target_backup = require_target_backup(target_backup, profile)
    plan = plan_restore(backup, profile, target_backup['nvm'])
    recheck_source(api, target_backup, profile)
    require(api.status()['vial_unlocked'], 'A fresh physical Vial unlock is required before restore')
    if plan['extension_data'] is not None:
        image = _profile_images(profile)[profile['ihx_sha256']]
        ids = _settings_ids(api, _image_configuration(image))
    expected = bytearray(target_backup['nvm'])
    settings = backup['settings']
    writes = 0

    def preliminary_guard(stage):
        if before_write:
            previous = api._guard_active
            api._guard_active = True
            try:
                before_write(stage)
            finally:
                api._guard_active = previous

    def write(stage, operation):
        nonlocal writes
        preliminary_guard(stage)
        validate_backup(backup['path'], profile, backup['identity'])
        require(api.status()['vial_unlocked'], 'Vial locked during restore; stopped without retry')
        preliminary_guard(stage)
        had_guard = hasattr(api, '_before_setter')
        previous_guard = getattr(api, '_before_setter', None)
        try:
            def final_guard():
                if previous_guard is not None:
                    previous_guard()
                if before_write:
                    before_write(stage)
                validate_backup(backup['path'], profile, backup['identity'])
                validate_backup(target_backup['path'], profile, target_backup['identity'])
            api._before_setter = final_guard
            require(operation() is True, 'Restore ACK mismatch at ' + stage)
        finally:
            if had_guard:
                api._before_setter = previous_guard
            else:
                del api._before_setter
        writes += 1
        api.status()

    def durable(stage):
        require(api.read_nvm() == bytes(expected), 'Durable settings or neighboring bytes differ after ' + stage)

    for layer in range(6):
        for item in settings['keys'][layer*83:(layer+1)*83]:
            key, value = (item['row'], item['column']), item['keycode']
            offset = DeviceAPI.key_offset(layer, key)
            data = value.to_bytes(2, 'big')
            if expected[offset:offset+2] != data:
                write(f'key:{layer}:{key[0]}:{key[1]}', lambda: api.set_key(layer, key, value))
                expected[offset:offset+2] = data
                require(api.get_key(layer, key) == value, 'Key readback differs')
        durable('key layer ' + str(layer))
    for item in settings['encoders']:
        layer, direction, value = item['layer'], item['direction'], item['keycode']
        offset = DeviceAPI.encoder_offset(layer, direction)
        data = value.to_bytes(2, 'big')
        if expected[offset:offset+2] != data:
            write(f'encoder:{layer}:{direction}', lambda: api.set_encoder(layer, direction, value))
            expected[offset:offset+2] = data
            require(api.get_encoder(layer, direction) == value, 'Encoder readback differs')
    durable('encoders')
    if expected[40] != settings['layout_options']:
        write('layout', lambda: api.set_layout_options(settings['layout_options']))
        expected[40] = settings['layout_options']
        require(api.get_layout_options() == expected[40], 'Layout readback differs')
        durable('layout')
    stream = bytes.fromhex(settings['macros']['data_hex'])
    meta = pack.MACRO_BUSY_ADDR
    if (expected[pack.MACRO_ADDR:pack.MACRO_ADDR+len(stream)] != stream or
            int.from_bytes(expected[meta+1:meta+3], 'little') != len(stream)):
        for offset, data in plan['macro_chunks']:
            write('macro:' + str(offset), lambda: api.upload_macro_chunk(offset, data))
            require(api.read_code(pack.NVM_START+pack.MACRO_ADDR+offset, len(data)) == data,
                    'Macro chunk durable readback differs')
        expected[pack.MACRO_ADDR:pack.MACRO_ADDR+len(stream)] = stream
        expected[meta:meta+3] = b'\0' + len(stream).to_bytes(2, 'little')
        require(api.macros() == stream + bytes(pack.MACRO_SIZE-len(stream)), 'Published macro readback differs')
        durable('macros')
    rgb = plan['rgb_saved_config']
    if expected[24:32] != rgb:
        write('rgb:selected', lambda: api.set_rgb_mode(plan['rgb_saved_mode']))
        require(api.rgb_mode() == plan['rgb_saved_mode'], 'Selected RGB mode readback differs')
        if not rgb[0] & 3:
            write('rgb:off', lambda: api.set_rgb_mode(plan['rgb_effective_mode']))
        require(api.rgb_mode() == plan['rgb_effective_mode'], 'RGB readback differs')
        write('rgb:save', api.save_rgb)
        expected[24:32] = rgb
        durable('RGB save')
    if plan['combo_entries'] is not None:
        require(api.combo_count() == 8, 'Combo count differs before restore')
        for index, value in enumerate(plan['combo_entries']):
            data = bytes.fromhex(value)
            offset = DeviceAPI.COMBO_OFFSET + index*10
            stored = DeviceAPI.stored_combo(data, version=_profile_images(profile)[profile['ihx_sha256']].get('combos_version', 1))
            if expected[offset:offset+10] != stored:
                write('combo:' + str(index), lambda: api.set_combo(index, data))
                expected[offset:offset+10] = stored
                require(api.get_combo(index) == data, 'Combo readback differs')
                durable('Combo ' + str(index))
    if plan['extension_data'] is not None:
        values = plan['extension_data']
        _restore_settings_fields(api, ids, values['qmk_settings'], expected, plan, write, durable)
        for kind, feature in (('tap_dance','tap-dance'), ('key_overrides','key-overrides')):
            if feature not in plan['extension_features']:
                continue
            for index, raw in enumerate(values[kind]):
                offset = extensions.slot_offset(kind, index)
                data = bytes.fromhex(raw)
                if expected[offset:offset+10] != data:
                    write(kind + ':' + str(index), lambda: api.set_extension(kind, index, data))
                    expected[offset:offset+10] = data
                    durable(kind)
        if plan['settings_record_version'] == 4:
            for index, raw in enumerate(values['alt_repeat_keys']):
                slot = extensions.alt_repeat_slice(index)
                data = bytes.fromhex(raw)
                if expected[slot] != data:
                    write('alt_repeat_keys:' + str(index), lambda: api.set_alt_repeat(index, data))
                    expected[slot] = data
                    durable('Alt Repeat ' + str(index))
    durable('final settings')
    result = verify_restore(api, backup, profile)
    result.update(writes=writes, target_backup=str(target_backup['path']))
    return result


def validate_direct_palette(value):
    """Validate a separate volatile palette; ROM bytes cannot reconstruct it."""
    require(type(value) is dict and set(value) == {'format','capability','generation','flags','hsv_hex'}
            and value['format'] == 'ak820-direct-ram-1', 'Invalid Direct RAM backup')
    require(type(value['flags']) is int and 0 <= value['flags'] <= 7, 'Invalid Direct RAM flags')
    expected = {'version': 1, 'capabilities': 3, 'count': 82, 'encoding': 'HSV8',
                'mapping': 1, 'maximum_brightness': 160, 'read_chunk': 7,
                'upload_chunk': 8, 'timeout_ms': 1000}
    require(_comparison_bytes(value['capability']) == _comparison_bytes(expected), 'Direct RAM capability mismatch')
    require(type(value['generation']) is int and 0 <= value['generation'] <= 0xffffffff,
            'Invalid Direct RAM generation')
    require(type(value['hsv_hex']) is str and len(value['hsv_hex']) == 492,
            'Invalid Direct RAM colors')
    raw = bytes.fromhex(value['hsv_hex'])
    require(raw.hex() == value['hsv_hex'] and all(v <= 160 for v in raw[2::3]), 'Invalid Direct RAM HSV')
    return value


def restore_direct_palette(api, backup, profile, *, frame_id):
    """Explicit separate RAM restore; no mode selection, EEPROM save or retry."""
    _require_live_settings_qualified(profile)
    require(api.allow_writes, 'Writes are disabled for this DeviceAPI instance')
    backup = validate_backup(backup['path'], profile, backup['identity'])
    palette = validate_direct_palette(backup.get('direct_ram'))
    image = _profile_images(profile)[profile['ihx_sha256']]
    require(image.get('direct_protocol') == 1, 'Target exact image lacks Direct RAM contract')
    # Validate live CODE before issuing any write, using the existing exact-image check.
    rom = api.read_code(0,65536)
    validate_rom(rom, profile, (profile['ihx_sha256'], profile['code_sha256']))
    require(api.direct_info() == palette['capability'], 'Target Direct runtime capability mismatch')
    current = api.direct_snapshot()
    require(current is not None, 'Target Direct palette unavailable')
    result = api.set_direct_frame(bytes.fromhex(palette['hsv_hex']), frame_id=frame_id,
                                  expected_generation=current['generation'])
    actual = api.direct_snapshot()
    require(actual is not None and actual['hsv_hex'] == palette['hsv_hex'], 'Direct RAM restore readback differs')
    return result
