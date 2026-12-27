#!/usr/bin/env python3
"""Offline exact-build development catalog; grants no device permissions."""
from __future__ import annotations
import argparse
import hashlib
import re
from pathlib import Path
import sys
import configure_firmware as configured
import ak820_extension_settings as extensions

FORMAT = 'ak820-development-capability-catalog-1'
MODEL = 'ajazz/ak820'


def code_identity(code):
    """Bind both complete linked CODE windows, using the packer's zero fill."""
    configured.require(bool(code), 'Empty CODE image')
    for address, value in code.items():
        configured.require(type(address) is int and
                           any(lo <= address < hi for lo, hi in configured.WINDOWS) and
                           type(value) is int and 0 <= value <= 255, 'Invalid CODE record')
    records = bytearray(b'ak820-code-windows-zero-v1\0')
    for lo, hi in configured.WINDOWS:
        records.extend(lo.to_bytes(4, 'big'))
        records.extend(hi.to_bytes(4, 'big'))
        records.extend(code.get(address, 0) for address in range(lo, hi))
    return {'algorithm': 'sha256-code-windows-zero-v1',
            'sha256': hashlib.sha256(records).hexdigest(),
            'ranges': [{'start': lo, 'end_exclusive': hi} for lo, hi in configured.WINDOWS],
            'fill_byte': 0, 'covered_bytes': sum(hi - lo for lo, hi in configured.WINDOWS)}


def validate_base_logs(build):
    report = configured.load_json(build / 'qualification.json')
    totals = {'run': 0, 'skipped': 0}
    seen = set()
    for index, row in enumerate(report.get('tests', [])):
        path = Path(row.get('log', '')).resolve()
        configured.require(path.is_relative_to(build) and
                           path.parent.name.startswith('qualification-logs-') and
                           path.name == f'{index:02d}.txt' and path not in seen,
                           'Missing, escaping or duplicate base suite log')
        seen.add(path)
        configured.require(row.get('exit_code') == 0 and
                           configured.sha(path) == row.get('log_sha256'),
                           'Base suite log changed or suite failed')
        counts = configured.unittest_counts(path.read_text())
        configured.require(counts == row.get('unit_tests') and counts['skipped'] == 0,
                           'Base suite log counts differ or tests skipped')
        for key in totals:
            totals[key] += counts[key]
    configured.require(seen and totals == report.get('unit_tests'),
                       'Base suite aggregate counts differ')


def runtime_proof(build, inspected, toolchain):
    paths = {'foreground': build / 'runtime-stack.json',
             'startup': build / 'runtime-safety/startup.json',
             'irq': build / 'runtime-safety/irq/results.json'}
    proof = configured.combine_runtime_safety(
        *(configured.load_json(paths[key]) for key in ('foreground', 'startup', 'irq')),
        inspected['identity'], inspected['resources']['internal_ram'],
        configured.runtime_source_snapshot())
    proof['reports'] = {key: {'path': path.relative_to(build).as_posix(),
                              'sha256': configured.sha(path)} for key, path in paths.items()}
    proof['logs'] = {key: configured.sha(build / 'runtime-safety' / (key + '.log'))
                     for key in ('startup', 'irq')}
    proof['simulator_sha256'] = configured.sha(toolchain / 'bin/s51')
    configured.require(configured.load_json(build / 'runtime-safety/summary.json') == proof,
                       'Runtime summary differs from component evidence')
    configured.apply_runtime_safety(inspected, proof)
    return proof


def fixed_limits(build):
    return fixed_limits_from_sources(configured.load_json(build / 'build-report.json')['sources'])


def fixed_limits_from_sources(sources):
    path = configured.QMK / 'keyboards/ajazz/ak820/config.h'
    matches = [row for row in sources if row.get('origin') == 'source' and
               row.get('path', '').replace('\\', '/') == 'keyboards/ajazz/ak820/config.h']
    configured.require(len(matches) == 1 and matches[0].get('sha256') == configured.sha(path),
                       'Fixed limits are not bound to compiled source')
    fields = {'layers': 'DYNAMIC_KEYMAP_LAYER_COUNT', 'macros': 'DYNAMIC_KEYMAP_MACRO_COUNT',
              'macro_bytes': 'DYNAMIC_KEYMAP_MACRO_EEPROM_SIZE', 'combos': 'VIAL_COMBO_ENTRIES',
              'tap_dance': 'VIAL_TAP_DANCE_ENTRIES', 'key_overrides': 'VIAL_KEY_OVERRIDE_ENTRIES',
              'encoders': 'NUM_ENCODERS', 'rgb_leds': 'RGB_MATRIX_LED_COUNT',
              'rgb_maximum_brightness': 'RGB_MATRIX_MAXIMUM_BRIGHTNESS'}
    result = {}
    for key, define in fields.items():
        values = re.findall(r'^#define\s+' + define + r'\s+(0x[0-9a-fA-F]+|[0-9]+)\s*$',
                            path.read_text(), re.M)
        configured.require(len(values) == 1, 'Unknown fixed limit: ' + define)
        result[key] = int(values[0], 0)
    return result


def module_contract(configuration, limits, *, leader_default=None):
    """Describe the current schema; qualification still requires exact-image evidence."""
    configured.profiles.validate_build_configuration(configuration)
    configured.require(configuration['nvm_schema'] == extensions.SCHEMA and
                       configuration.get('compact_controls_version') == 4,
                       'Only the current v4 storage contract is supported')
    enabled = set(configuration['base_features']) | set(configuration['optional_features'])
    modules = {}
    for kind, feature in (('tap_dance', 'tap-dance'), ('key_overrides', 'key-overrides')):
        count = limits[kind]
        configured.require(count == 8, 'Unknown typed module capacity')
        modules[kind] = {'enabled': feature in enabled, 'stored_entries': count,
            'enabled_entries': count if feature in enabled else 0, 'entry_bytes': 10,
            'codec': 'ak820_extension_settings.validate_entry',
            'entry_offsets': [extensions.slot_offset(kind, i) for i in range(count)],
            'wire_get_operation': 1 if kind == 'tap_dance' else 5,
            'wire_set_operation': 2 if kind == 'tap_dance' else 6}
    modules['alt_repeat_keys'] = {'enabled': 'alternate-repeat' in enabled,
        'stored_entries': 8, 'enabled_entries': 8 if 'alternate-repeat' in enabled else 0,
        'entry_bytes': 6, 'entry_offsets': [0x7c0 + 6 * i for i in range(8)],
        'codec': 'ak820_extension_settings.validate_alt_repeat'}
    names = {1: 'grave_escape_flags', 2: 'combo_term_ms', 3: 'auto_shift_flags',
             4: 'auto_shift_timeout_ms', 5: 'one_shot_tap_toggle', 6: 'one_shot_timeout_ms',
             7: 'tapping_term_ms', 9: 'mouse_delay', 10: 'mouse_interval',
             11: 'mouse_delta', 12: 'mouse_max_speed', 13: 'mouse_time_to_max',
             14: 'wheel_delay', 15: 'wheel_interval', 16: 'wheel_max_speed',
             17: 'wheel_time_to_max', 18: 'tap_code_delay_ms', 19: 'caps_lock_delay_ms',
             20: 'tapping_toggle', 21: 'magic', 22: 'permissive_hold',
             23: 'hold_on_other_press', 24: 'retro_tapping', 25: 'quick_tap_term_ms',
             26: 'chordal_hold', 27: 'flow_tap_term_ms'}
    private_names = {22: 'caps_word_language', 23: 'leader_timeout_ms'}
    standard, private = [], []
    for key, (offset, width, low, high, default) in extensions.V4_FIELDS.items():
        is_private = key.startswith('ak820_')
        selector = int(key[6:] if is_private else key)
        active = configuration.get('runtime_ak820_settings', []) if is_private else configuration['runtime_qmk_settings']
        field = {('selector' if is_private else 'qsid'): selector,
            'name': (private_names if is_private else names)[selector], 'stored': True,
            'enabled': selector in active, 'offset': extensions.SETTINGS_ADDR + offset,
            'width_bytes': width, 'wire_width_bytes': 4 if not is_private and selector == 21 else width,
            'encoding': 'uint8' if width == 1 else 'uint16-le',
            'minimum': low, 'maximum': high,
            'default': leader_default['milliseconds'] if is_private and selector == 23 and leader_default is not None else default,
            **({'default_source': 'exact-image-marker-required'} if is_private and selector == 23 else {}),
            **({'allowed_mask': 0x7f} if not is_private and selector == 3 else {}),
            **({'allowed_mask': 0x0f} if not is_private and selector == 1 else {}),
            **({'zero_means': 'unlimited'} if not is_private and selector == 6 else {})}
        (private if is_private else standard).append(field)
    for key, bit in extensions.V4_BITS.items():
        selector = int(key)
        standard.append({'qsid': selector, 'name': names[selector], 'stored': True,
            'enabled': selector in configuration['runtime_qmk_settings'],
            'offset': extensions.SETTINGS_ADDR + 24, 'width_bytes': 1, 'wire_width_bytes': 1,
            'encoding': 'bit', 'bit': bit, 'minimum': 0, 'maximum': 1, 'default': 0})
    standard.sort(key=lambda field: field['qsid'])
    private.sort(key=lambda field: field['selector'])
    modules['qmk_settings'] = {'enabled': 'qmk-settings' in enabled,
        'stored_record_bytes': 52, 'record_version': 4, 'accepted_record_versions': [4],
        'record_offset': extensions.SETTINGS_ADDR,
        'enabled_qsids': list(configuration['runtime_qmk_settings']), 'fields': standard,
        'wire_prefix': 0xfe, 'wire_commands': {'query': 9, 'get': 10, 'set': 11, 'reset': 12},
        'reset_scope': 'standard-only', 'selector_encoding': 'uint16-le', 'selector_offset': 2}
    modules['ak820_settings'] = {'enabled': 'qmk-settings' in enabled,
        'enabled_selectors': [field['selector'] for field in private if field['enabled']], 'fields': private,
        'wire_prefix': 0xfd, 'wire_commands': {'get': 10, 'set': 11},
        'selector_encoding': 'uint16-le', 'selector_offset': 2}
    # These selectors point into eeconfig. They are never appended to the
    # 52-byte QS record or passed through its reset or CRC calculation.
    header_ids = [i for i in configuration['runtime_ak820_settings'] if i in (24, 25)]
    modules['ak820_header'] = {
        'enabled': bool(header_ids), 'enabled_selectors': header_ids,
        'wire_prefix': 0xfd, 'wire_commands': {'get': 10, 'set': 11},
        'selector_encoding': 'uint16-le', 'selector_offset': 2,
        'get_value_offset': 1, 'set_value_offset': 4,
        'set_requires_unlock': True, 'get_requires_unlock': False,
        'status_offset': 0, 'success_status': 0, 'error_status': 255,
        'echo_from': {'get': 2, 'set': 1, 'error': 1},
        'reset_command': 6, 'preserved_by_qmk_settings_reset': True,
        'fields': [
            {'selector': 24, 'name': 'default_layer_mask', 'enabled': 24 in header_ids,
             'stored': True, 'offset': 3, 'width_bytes': 1, 'wire_width_bytes': 1,
             'encoding': 'uint8', 'allowed_values': [1, 2, 4, 8, 16, 32], 'default': 1},
            {'selector': 25, 'name': 'one_shot_enabled', 'enabled': 25 in header_ids,
             'stored': True, 'offset': 5, 'width_bytes': 1, 'wire_width_bytes': 1,
             'encoding': 'bit', 'bit': 2, 'allowed_values': [0, 1], 'default': 1}]}
    profile = configuration['profile']
    current = (profile in configured.profiles.RELEASE_PROFILES and
               configuration == configured.profiles.configuration(profile))
    return {'format': 'ak820-module-storage-contract-1', 'schema': configuration['nvm_schema'],
        'address_space': 'NVM-relative', 'modules': modules,
        'migration': {'scope': 'exact-current-image-only', 'explicit_target_required': True,
            'accepted_source_schemas': [configuration['nvm_schema']] if current else [],
            'schema03_downgrade_supported': False,
            'preserves': ['source-keymap-layers', 'source-encoder-map', 'nonempty-combos', 'published-macros'],
            'macro_capacity_check_required': True},
        'restore': {'backup_format': 'ak820-settings-backup-2',
            'exact_reviewed_image_required': True, 'offline_only': True,
            'inactive_data': 'preserve; reject differences before any write',
            'write_authorization_granted': False, 'failure_action': 'stop-without-retry'},
        'limits': {'tap_dance': {'maximum_waiting_gestures': 1, 'distinct_gestures': ['tap', 'hold', 'double', 'tap-hold'],
            'third_and_later': 'emit-three-singles-then-one-per-press',
            'default_term_ms': 200, 'explicit_term_ms': [0, 32767], 'expires_when': 'elapsed > term',
            'physical_sources_only': True, 'special_action_outputs': ['consumer', 'caps-word-toggle', 'mouse-keys',
                'LM', 'TO', 'MO', 'DF', 'TG']},
            'key_overrides': {'maximum_captured_triggers': 1, 'first_matching_row_wins': True,
                'stored_layer_mask': [0, 65535], 'active_layer_bits': [0, 5], 'runtime_enablement_persisted': False, 'callbacks': False}},
        'physical_behavior_verified': False, 'power_loss_persistence_verified': False}


def direct_contract(build, configuration):
    """Describe v1 only when exact build sources and linked symbols prove it."""
    enabled = 'vialrgb-direct' in configuration['optional_features']
    if not enabled:
        return {'available': False}
    report = configured.load_json(build / 'build-report.json')
    sources = report.get('sources', [])
    for relative in ('quantum/vialrgb.c', 'quantum/vialrgb.h'):
        path = configured.QMK / relative
        matches = [row for row in sources if row.get('origin') == 'source' and
                   row.get('path','').replace('\\','/') == relative]
        configured.require(len(matches) == 1 and matches[0].get('sha256') == configured.sha(path),
                           'Direct contract source not bound to compiled image: ' + relative)
    map_path = build / 'ajazz_ak820_vial.map'
    code_symbols = configured.read_symbols(map_path)
    # SDCC uses C: for CODE and D: for data. D: addresses here are absolute
    # XDATA addresses, not offsets from XSEG's 0x440 origin. Check each exact
    # symbol record before using the shared CODE parser, which collapses duplicates.
    expected = {'_ak820_direct_tick': ('C', 1), '_ak820_direct_cancel': ('C', 1),
                '_ak820_direct_stage': ('D', 246), '_ak820_direct_state': ('D', 1)}
    records = {name: [] for name in expected}
    for line in map_path.read_text().splitlines():
        for name in expected:
            if re.search(r'(?<!\S)' + re.escape(name) + r'(?!\S)', line):
                match = re.fullmatch(r'([CD]):[ \t]+([0-9A-Fa-f]{8})[ \t]+' +
                                     re.escape(name) + r'(?:[ \t]+\S+)?[ \t]*', line)
                configured.require(match is not None, 'Malformed Direct v1 linked symbol: ' + name)
                records[name].append((match[1], int(match[2], 16)))
    for name, (space, size) in expected.items():
        configured.require(len(records[name]) == 1, 'Direct v1 linked symbols missing or duplicate: ' + name)
        actual_space, address = records[name][0]
        configured.require(actual_space == space, 'Direct v1 linked symbol address space differs: ' + name)
        if space == 'C':
            configured.require(code_symbols.get(name) == address and
                               any(lo <= address < hi for lo, hi in configured.WINDOWS),
                               'Direct v1 CODE symbol outside linked windows: ' + name)
        else:
            configured.require(0x440 <= address and address + size <= 0x1000,
                               'Direct v1 XDATA symbol outside application RAM: ' + name)
    stage = records['_ak820_direct_stage'][0][1]
    state = records['_ak820_direct_state'][0][1]
    configured.require(not stage <= state < stage + 246, 'Direct v1 XDATA symbols overlap')
    return {'available': True, 'version': 1, 'capabilities': 3, 'count': 82,
            'encoding': 'HSV8', 'mapping': 1, 'maximum_brightness': 160,
            'read_chunk': 7, 'upload_chunk': 8, 'timeout_ms': 1000,
            'runtime_negotiation_required': True, 'storage': 'RAM-only',
            'commit': 'logical-palette; display-publication-may-be-pending',
            'physical_display_verified': False}


def inspect_entry(build, toolchain):
    build = Path(build).resolve()
    inspected = configured.inspect(build, toolchain)
    stored = configured.load_json(build / 'configuration-report.json')
    runtime_proof(build, inspected, toolchain)
    identity = inspected['identity']
    qualification = configured.validate_tests(build / 'qualification.json', identity)
    validate_base_logs(build)
    profile_path = build / 'profile-tests/results.json'
    configured.validate_profile_tests(configured.load_json(profile_path),
        inspected['configuration']['profile'], identity, build, toolchain, inspected['configuration'])
    inspected.update(offline_tests_passed=True, qualification=qualification,
        profile_tests={'sha256': configured.sha(profile_path),
                       'suites': [row[0] for row in configured.profile_test_plan(
                           inspected['configuration']['profile'], build, toolchain, inspected['configuration'])],
                       'hardware_validated': False})
    # Compare independently reconstructed fields; source Git metadata is descriptive.
    for key in ('format', 'configuration', 'identity', 'short_calls', 'resources',
                'runtime_analysis', 'qualification', 'offline_tests_passed',
                'hardware_validated', 'physical_device_commands', 'release_approved',
                'release_blockers', 'settings_compatibility'):
        configured.require(stored.get(key) == inspected[key], 'Configuration report differs: ' + key)
    configured.require(stored.get('profile_tests', {}).get('sha256') == configured.sha(profile_path) and
                       stored['profile_tests'].get('suites') == inspected['profile_tests']['suites'],
                       'Configuration profile evidence differs')
    code = configured.diagnostic_build(build / 'ajazz_ak820_vial.ihx',
        build / 'ajazz_ak820_vial.map', build / 'build-report.json')
    configuration = inspected['configuration']
    limits = fixed_limits(build)
    leader_default = None
    if configuration.get('compact_controls_version') == 4 and 'qmk-settings' in configuration['optional_features']:
        from ak820_leader_marker import extract_linked
        leader_default = extract_linked((build / 'ajazz_ak820_vial.map').read_text('ascii'), code)
    result = {'model': MODEL, 'profile': configuration['profile'],
              'settings_schema': configuration['nvm_schema'],
              'code_identity': code_identity(code), 'build_identity': identity,
              'features': sorted(configuration['base_features'] + configuration['optional_features']),
              'timing_ms': configuration['timing_ms'], 'fixed_limits': limits,
              **({'mouse_keys': configuration['mouse_keys']} if 'mouse_keys' in configuration else {}),
              'module_storage': module_contract(configuration, limits, leader_default=leader_default),
              'direct': direct_contract(build, configuration),
              'resources': inspected['resources'],
              'runtime_qmk_settings': configuration['runtime_qmk_settings'],
              'runtime_ak820_settings': configuration.get('runtime_ak820_settings', []),
              'evidence_sha256': {'configuration': configured.sha(build / 'configuration-report.json'),
                  'base_suites': qualification['sha256'], 'supplemental_suites': configured.sha(profile_path),
                  'runtime': configured.sha(build / 'runtime-safety/summary.json')},
              'status': 'development', 'project_verified': True,
              'release_approved': False, 'hardware_validated': False,
              'compatible_transitions': [], 'settings_writes_authorized': False,
              'flashing_authorized': False}
    configured.require(configured.inspect(build, toolchain)['identity'] == identity,
                       'Build changed during catalog verification')
    return result


def catalog(builds, toolchain):
    toolchain = configured.validate_tools(toolchain)
    entries = [inspect_entry(build, toolchain) for build in builds]
    configured.require(bool(entries), 'No builds supplied')
    fingerprints = [entry['code_identity']['sha256'] for entry in entries]
    configured.require(len(fingerprints) == len(set(fingerprints)), 'Duplicate CODE image identity')
    return {'format': FORMAT, 'status': 'development-only',
            'release_approved': False, 'hardware_validated': False,
            'settings_writes_authorized': False, 'flashing_authorized': False,
            'images': sorted(entries, key=lambda entry: entry['code_identity']['sha256'])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-dir', type=Path, action='append', required=True)
    parser.add_argument('--toolchain', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = configured.canonical(catalog(args.build_dir, args.toolchain))
    args.output.write_bytes(result)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError, TypeError) as error:
        print('STOP: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
