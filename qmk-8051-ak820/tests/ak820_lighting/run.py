#!/usr/bin/env python3
"""Run offline linked-image lighting tests; never accesses USB or builds."""
import argparse
import json
from pathlib import Path
import sys
import traceback
import hints, pc_status, keymap_get, rgb_cache, indicators, sharing
from support import IMAGE, sha, load_json, verify

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', type=Path, required=True)
    p.add_argument('--sim', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    build, sim, output = (x.resolve() for x in (a.build, a.sim, a.output))
    if output.exists() or (output.is_relative_to(build) and not output.is_relative_to(build / 'profile-tests')):
        p.error('Choose a new path outside the build or under profile-tests')
    identity = load_json(build / 'configuration-report.json')['identity']
    verify(build, identity, sim)
    sim_hash = sha(sim)
    output.mkdir(parents=True, exist_ok=False)
    summary = {'format': 'ak820-lighting-tests-1', 'identity': identity, 'simulator_sha256': sim_hash,
               'physical_device_commands': 0, 'hardware_validated': False, 'passed': False, 'suites': {}}
    suites = [('hints', lambda dest: hints.run(build, sim, dest, True)),
              ('pc_status', lambda dest: pc_status.run(build, sim, dest, True)),
              ('keymap_get', lambda dest: keymap_get.run(build, sim, dest)),
              ('rgb_cache', lambda dest: rgb_cache.run(build, sim, dest)),
              ('indicators', lambda dest: indicators.run(build, sim, dest)),
              ('sharing', lambda dest: sharing.run(build, sim, dest))]
    try:
        for name, fn in suites:
            summary['suites'][name] = {'status': 'running'}
            fn(output / name)
            summary['suites'][name] = {'status': 'passed', 'result': name + '/results.json'}
        verify(build, identity, sim)
        if sha(sim) != sim_hash: raise ValueError('Simulator changed during run')
        summary['passed'] = True
    except Exception as exc:
        summary['suites'][name] = {'status': 'failed', 'error': str(exc)}
        traceback.print_exc()
    finally:
        (output / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    return 0 if summary['passed'] else 1
if __name__ == '__main__': sys.exit(main())
