#!/usr/bin/env python3
"""Check linked helpers against inline execution using the existing C52 fixture."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import sys
from survey import ROOT, load_json, sha, config, require
from ledger import verify

QMK = ROOT / 'qmk-8051-ak820'
sys.path.insert(0, str(QMK / 'tests/ak820_optimization'))
import outline


@lru_cache(maxsize=1)
def worker_image(build, simulator, output):
    # Each process has its own symbol table and writes disjoint helper logs.
    return outline.Firmware(build, simulator, output)


def compare(job):
    build, simulator, output, helper = job
    fw = worker_image(build, simulator, output)
    return outline.differential(fw, helper, 16)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'build', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    require(__debug__ and args.jobs > 0, 'Enable assertions and select at least one worker')
    base, build, output = (getattr(args, name).resolve() for name in ('generator', 'build', 'output'))
    identity = verify(base, build)[1]
    fixture = Path(outline.__file__)
    digest = sha(fixture)
    manifest = build / 'dce/outlining.json'
    simulator = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    output.mkdir(parents=True)
    fw = outline.Firmware(build, simulator, output / 'verify')
    helpers = outline.integrity(fw, build / 'dce-input', load_json(manifest), '.lst')
    require({h['name'] for h in helpers} ==
            {s for s in fw.symbols if s.startswith('_ak820_outline_')}, 'Incomplete helper list')
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        tests = list(pool.map(compare, [(build, simulator, output, h) for h in helpers]))
    require(digest == sha(fixture) and identity == verify(base, build)[1], 'Changed verifier or image')
    for test in tests:
        require(test['pass'] and test['state_cases'] == 16 and test['complete_log_sha256'] ==
                sha(output / (test['name'] + '.log.gz')), 'Missing helper evidence')
    result = dict(format='ak820-helpers-1', runner_sha256=sha(Path(__file__)), verifier_sha256=digest,
                  simulator_sha256=sha(simulator), identity=identity, manifest_sha256=sha(manifest),
                  hardware_validated=False, physical_device_commands=0, helpers=len(tests), tests=tests,
                  replacements=sum(t['call_sites'] for t in tests), passed=True,
                  scope='Inline versus called helper, 16 initial states. Tail sites checked by relocation.')
    (output / 'results.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result['helpers'], result['replacements'], 'verified')


if __name__ == '__main__':
    main()
