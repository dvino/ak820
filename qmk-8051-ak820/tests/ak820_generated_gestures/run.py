#!/usr/bin/env python3
"""Run linked-image C52 action regressions; does not verify image safety."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

MODULES = ('osl_tests', 'osl_lock_tests', 'osl_owner_tests', 'osm_tests',
           'osm_owner_tests', 'to_refresh_tests', 'tt_tests', 'tri_tests', 'overlap_tests',
           'gesc_tests', 'session_tests', 'pdf_tests', 'cm_tests', 'extra_tests', 'macro_aux_tests', 'backlight_tests',
           'macro_lighting_tests', 'macro_frame_tests', 'cadet_tests',
           'macro_shift_tests', 'macro_dynamic_tests', 'oneshot_macro_tests', 'pdf_macro_tests',
           'macro_osm_overlap_tests', 'macro_recovery_tests', 'macro_delay_tests', 'macro_overlap_tests',
           'esc_caps_tests')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('build', 'sim', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    build, sim, output = (p.resolve() for p in (args.build, args.sim, args.output))
    output.mkdir(parents=True, exist_ok=False)
    summary = {'pass': False, 'physical_device_commands': 0, 'hardware_validated': False,
               'scope': 'Offline C52 simulator; image safety must be verified separately',
               'tests': {}}
    result_path = output / 'results.json'
    try:
        inputs = {'image_sha256': build / 'ajazz_ak820_vial.ihx',
                  'map_sha256': build / 'ajazz_ak820_vial.map', 's51_sha256': sim}
        hashes = {key: digest(path) for key, path in inputs.items()}
        summary.update(hashes)
        for name in MODULES:
            module_output = output / name
            proc = subprocess.run([sys.executable, '-B', str(Path(__file__).absolute().parent / (name + '.py')),
                                   '--build', str(build), '--sim', str(sim), '--output', str(module_output),
                                   '--enabled'], capture_output=True, text=True)
            item = {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr, 'pass': False}
            summary['tests'][name] = item
            if proc.returncode != 0:
                raise RuntimeError(f'{name} failed with exit status {proc.returncode}')
            result = json.loads((module_output / 'results.json').read_text())
            if result.get('pass') is not True or result.get('enabled') is not True or not result.get('tests'):
                raise ValueError(f'{name} did not report enabled passing tests')
            if any(result.get(key) != value for key, value in hashes.items()):
                raise ValueError(f'{name} image identity mismatch')
            if any(digest(path) != hashes[key] for key, path in inputs.items()):
                raise ValueError('Image or simulator changed during test run')
            item.update(pass_=True, cases=len(result['tests']))
            item['pass'] = item.pop('pass_')
        summary['pass'] = True
    except Exception as exc:
        summary['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result_path.write_text(json.dumps(summary, indent=2) + '\n')
    print('PASS' if summary['pass'] else 'FAIL', summary.get('error', ''))
    return 0 if summary['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
