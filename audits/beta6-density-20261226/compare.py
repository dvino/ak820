"""Summarize two linked main builds and their exact-image runtime reports."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def measure(path):
    build = json.loads((path / 'build-report.json').read_bytes())
    proof = json.loads((path / 'runtime-safety/summary.json').read_bytes())
    image = (path / 'ajazz_ak820_vial.ihx').read_bytes()
    ihx_hash = hashlib.sha256(image).hexdigest()
    artifact, = [a for a in build['artifacts'] if a['path'].endswith('/ajazz_ak820_vial.ihx')]
    if (artifact['size'] != len(image) or artifact['sha256'] != ihx_hash
            or proof['identity']['ihx_sha256'] != ihx_hash or proof['passed'] is not True
            or proof['whole_program_stack_qualified'] is not True or proof['unresolved_roots']
            or proof['physical_device_commands'] != 0 or proof['hardware_validated'] is not False):
        raise ValueError('Missing or inconsistent exact-image runtime evidence')
    if (build['configuration']['profile'] != 'main' or build['xram_window'] != [0x440, 0x1000]
            or build['code_windows'] != [[0x3027, 0xc700], [0x28a0, 0x3000]]
            or build['code_bytes'] != build['code_low_bytes'] + build['code_main_bytes']):
        raise ValueError('Unexpected build or memory windows')
    mem = (path / 'ajazz_ak820_vial.mem').read_text()
    match = re.search(r'EXTERNAL RAM\s+0x0440\s+0x([0-9a-f]+)\s+(\d+)\s+3008\b', mem, re.I)
    if not match or int(match[1], 16) + 1 - 0x440 != int(match[2]):
        raise ValueError('Unexpected XRAM placement')
    total = proof['foreground_bound'] + proof['main_entry_frame_bound'] + proof['irq_bound']
    if (proof['stack_bound'] != total or proof['stack_capacity'] - total != proof['stack_margin']
            or proof['stack_margin'] < 0):
        raise ValueError('Inconsistent whole-program bound')
    return {
        'ihx_sha256': ihx_hash, 'ihx_size': len(image), 'compiler_sha256': build['compiler_sha256'],
        'modules': build['configuration']['optional_features'], 'xram_bytes': int(match[2]),
        **{k: build[k] for k in ('code_low_bytes', 'code_main_bytes', 'code_bytes', 'code_max_inclusive')},
        **{k: proof[k] for k in ('pre_main_bound', 'foreground_bound', 'main_entry_frame_bound',
                                 'irq_bound', 'stack_bound', 'stack_capacity', 'stack_margin')},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    base, current = measure(args.baseline), measure(args.candidate)
    if base['compiler_sha256'] != current['compiler_sha256']:
        raise ValueError('Compiler differs between builds')
    if not set(base['modules']) <= set(current['modules']):
        raise ValueError('A baseline feature is missing')
    print(json.dumps({'baseline': base, 'candidate': current,
                      'added_modules': sorted(set(current['modules']) - set(base['modules'])),
                      'delta_bytes': {key: current[key] - base[key] for key in
                                      ('code_bytes', 'xram_bytes', 'stack_bound', 'stack_margin')},
                      'physical_device_commands': 0, 'hardware_validated': False}, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
