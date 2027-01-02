#!/usr/bin/env python3
"""Export the offline action maps for a trusted AK820 main catalog.

One byte per 16-bit code, indexed by its unsigned value. A one denotes
admission in that source context. These data grant no update or write access.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/installer'))
import settings_backup as settings
from settings_backup import extensions, require

CONTEXTS = ('matrix', 'encoder', 'macro', 'macro-tap', 'macro-down', 'macro-up')
FIELDS = ('generated', 'trigger', 'override')

# Packed application through CODE_END, then the path-independent linker
# symbols. The two Main builds share the Vial definition and configuration.
IMAGES = {
    settings.EXPANDED_ACTIONS_IHX: (
        '653a3e11c7df702fe675c20e0b6f3240b8e215ceb5851f3fd543b6d719164f26',
        '48816658cc608937c3d1641336c8b531e391f4eca14fd32758333a0f1b0bc4cb'),
    settings.BETA2_ACTIONS_IHX: (
        '796167e876d67ac3a0f378210977e737548b101b39c905fba023bf669c2de91b',
        'aee39a5ce27cf17801c02f4cb56753c7394d6c1f90c5fc7a06fb16fc818714e8'),
}
DEFINITION = '72b2261e1f7da5ec8ba37b8276bab12f12642e3d6514ec76ca1e4cd9b499fa6e'
CONFIGURATION = '16b5733f35c2863f6cb7f67c7fc738e83c787fd1755bc2ec6dba10adc19a6435'
COMPILER = '3387975f6c295af8913065804c2f7f8d54a668849237ba98b119ad9b38d27891'


def image_for(catalog):
    """Match both catalog identities and the issuer's exact-image action policy."""
    images = settings._catalog_images(catalog)
    require(catalog.get('catalog_version') == 1 and catalog.get('default_profile') == 'main',
            'Unknown catalog version or default profile')
    rows = catalog['profiles']
    require(len(rows) == len(images) == 1 and rows[0].get('profile') == 'main' and
            not catalog.get('historical_profiles') and not catalog.get('historical_sources'),
            'Expected one current main image')
    image, = images.values()
    ihx = image['ihx_sha256']
    require(ihx in IMAGES and
            image['nvm_schema'] == extensions.SCHEMA and image['settings_record_version'] == 4,
            'Unsupported action image or schema')
    expected = rows[0]['reproducible_identity']
    require((image['code_sha256'], expected['symbols_sha256']) == IMAGES[ihx] and
            image['definition_sha256'] == DEFINITION and expected['configuration_sha256'] == CONFIGURATION and
            expected['compiler_sha256'] == COMPILER, 'Catalog does not match the pinned main image')
    require(all(expected[k] == rows[0]['identity'][k] for k in (
                'ihx_sha256', 'profile', 'nvm_schema', 'compiler_sha256', 'configuration_sha256')),
            'Catalog reproducible identity differs')
    require(catalog['settings_transitions'] == [{'source': ihx, 'target': ihx}],
            'Unexpected settings transitions')
    image['supported_keycodes'] = frozenset(image['supported_keycodes'])
    return image


def permitted(image, name, key):
    """Apply both the typed wire validator and the exact image restrictions."""
    fields = {'tap_dance': [], 'key_overrides': []}
    if name == 'generated':
        kind = 'tap_dance'
        raw = struct.pack('<5H', key, 0, 0, 0, 0)
    else:
        kind = 'key_overrides'
        trigger, replacement = (key, 4) if name == 'trigger' else (4, key)
        raw = struct.pack('<HHHBBBB', trigger, replacement, 0, 0, 0, 0, 0)
    try:
        fields[kind].append(extensions.validate_entry(kind, raw).hex())
        settings._validate_extension_actions(fields, image)
    except ValueError:
        return False
    return True


def compare_linked(directory, image, maps):
    """Check all three entry fields against ak820_action_domains/run.py output."""
    raw = (directory / 'checks.json').read_bytes()
    report = settings._json(raw)
    require(report.get('image_sha256') == image['ihx_sha256'] and
            report.get('hardware_validated') is False and report.get('physical_device_commands') == 0,
            'Wrong linked image or scope')
    for name in FIELDS:
        data = (directory / (name + '.bin')).read_bytes()
        trigger = name == 'trigger'
        info = report['contracts']['trigger'] if trigger else report['domains'][name]
        digest = info['results_sha256' if trigger else 'sha256']
        require(info['cases'] == len(data) == 65536 and info['accepted'] == sum(data)
                and sha256(data).hexdigest() == digest and data == maps[name],
                'Linked evidence differs for ' + name)
    return {'checks_sha256': sha256(raw).hexdigest(), 'maps': list(FIELDS)}


def export(catalog_path, output, linked=None):
    raw = catalog_path.read_bytes()
    image = image_for(settings._json(raw))
    if output.exists():
        raise FileExistsError(output)
    maps = {name: bytes(settings.image_keycode_supported(k, image, context=name) for k in range(65536))
            for name in CONTEXTS}
    maps.update({name: bytes(permitted(image, name, k) for k in range(65536)) for name in FIELDS})
    require(all(set(data) == {0, 1} for data in maps.values()), 'Invalid admission map')
    report = {
        'format': 'ak820-action-domains-1',
        'catalog_sha256': sha256(raw).hexdigest(),
        'identity': {k: image[k] for k in ('profile', 'nvm_schema', 'ihx_sha256',
                                            'code_sha256', 'definition_sha256')},
        'maps': {name: {'accepted': sum(data), 'sha256': sha256(data).hexdigest(),
                        'bytes': len(data)} for name, data in maps.items()},
        'linked_corroboration': compare_linked(linked, image, maps) if linked else None,
        'physical_device_commands': 0,
        'hardware_validated': False,
    }
    output.mkdir(parents=True, exist_ok=False)
    for name, data in maps.items():
        (output / (name + '.bin')).write_bytes(data)
    (output / 'checks.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=ROOT / 'tools/installer/settings-catalog.json')
    parser.add_argument('--output', type=Path, required=True, help='new directory')
    parser.add_argument('--linked', type=Path, help='optional ak820_action_domains output directory')
    args = parser.parse_args()
    try:
        export(args.catalog, args.output, args.linked)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f'Export failed: {exc}\n')


if __name__ == '__main__':
    main()
