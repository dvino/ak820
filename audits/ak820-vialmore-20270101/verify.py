#!/usr/bin/env python3
"""Check archived reports, derive C52 counts and bind each total to the final main image."""
from collections import Counter
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = '6ccd3216a867916e93c1297ae03506d1e722c13ddeefcdeb009a33964dd310a9'
FINAL = '6c6a173aeb64a9dd7126a7e81b1100a8578ece11a637bc7eabe01e51a34636a0'


def read(name):
    return json.loads((HERE/(name+'.json')).read_bytes())


def sha(name):
    return hashlib.sha256((HERE/name).read_bytes()).hexdigest()


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    parent = read('../ak820-xram-20270101/final/build-report')
    report = read('final/build-report')
    image = report['identity']
    assert parent['identity']['ihx_sha256'] == PARENT and image['ihx_sha256'] == FINAL
    assert report['configuration'] == parent['configuration']
    assert len(report['configuration']['optional_features']) == 17
    assert report['configuration']['nvm_schema'] == 0x082004
    replay = read('reproduction')
    audit = read('audit')
    assert replay['passed'] and audit['passed'] and audit['alias_pairs'] == 7153
    assert audit['negative_test'].startswith('Uninitialized or overwritten bytes')
    for i, stage in enumerate(('source', 'frozen', 'final', 'repeat')):
        build = read(stage+'/build-report')
        identity = build['identity']
        assert build['resources']['code_bytes'] == (43698 if i < 2 else 43655)
        assert build['resources']['xram']['bytes'] == (3005 if i == 0 else 2589)
        assert replay['links'][('source', 'frozen', 'placed', 'placed')[i]][int(i == 3)]['identity'] == identity
        assert (audit if i < 3 else read('repeat/audit'))['identities'][min(i, 2)] == identity
        safety = read(stage+'/safety')
        irq = read(stage+'/irq/results')
        assert safety['identity'] == identity and safety['passed'] and safety['whole_program_stack_qualified']
        assert safety['stack_bound'] == 167 and safety['stack_margin'] == 9
        assert safety['pre_main_bound'] == 2 and not safety['unresolved_roots']
        assert irq['linked_image_sha256'] == identity['ihx_sha256'] and irq['pass']
        assert len(irq['ordered_nests']) == len(irq['cpu_cases']) == 15
        assert sha(stage+'/short-calls.json') == build['short_calls_sha256']
        assert sha('actions.patch') == build['action_pass']['patch']
        assert sha('actions.py') == build['action_pass']['runner_sha256']
    assert sha('source/build-report.json') == report['xram_overlay']['parent_report_sha256']
    assert sha('frozen/build-report.json') == report['repack']['frozen_report_sha256']
    for name in ('allocation', 'relocations'):
        assert sha('frozen/'+name+'.json') == report['xram_overlay'][name+'_sha256']
    expected = [parent['identity'], image]
    delta = read('delta')
    assert delta['passed'] and delta['identities'] == expected
    for name in ('recording', 'paths', 'focus', 'physical', 'linked-domains', 'stress', 'journal', 'masks'):
        r = read('final/'+name)
        assert r['passed'] and r['identities'] == expected, name
    for name in ('features', 'extra', 'sweep', 'tests', 'bitmap', 'helpers'):
        r = read('final/'+name)
        assert r['passed'] and r['identity'] == image, name
    for name in ('extra', 'physical', 'sweep'):
        assert sha(name+'.py') == read('final/'+name)['runner']
    tests = read('final/tests')['tests']
    assert len(tests) == 79 and not any(t['exit_code'] for t in tests.values())
    assert read('final/sweep')['count'] == 2940 and len(read('final/features')['tests']) == 262
    extra = read('final/extra')
    assert len(extra['tests']) == 611 and all(t['passed'] for t in extra['tests'])
    assert extra['storage']['passed'] and len(extra['storage']['operations']) == 40
    assert sum(len(c['rejected']) for c in extra['storage']['checks']) == 54
    assert read('final/linked-domains')['reference_sha256'] == sha('domains.json')
    domains = read('final/linked-domains')['tests']
    assert domains['combo_and_tap_dance']['accepted'] == [5751, 7248]
    assert domains['override_replacement']['accepted'] == [5191, 5431]
    groups = {name: list(delta[name]['cycles'].values()) for name in ('profile', 'mixed', 'backlog')}
    groups['physical'] = list(read('final/physical')['cycles'].values())
    groups['recording'] = [v for row in read('final/recording')['tests'].values() for v in row['cycles']]
    groups['paths'] = [v for row in read('final/paths')['tests'].values() for v in row['cycles'].values()]
    groups['override'] = list(read('final/focus')['overrides'].values())
    assert list(map(len, groups.values())) == [135, 1377, 4, 94, 422, 3366, 112]
    counts = {}
    for name, pairs in groups.items():
        assert all(a >= b > 0 for a,b in pairs)
        gains = Counter(a-b for a,b in pairs)
        counts[name] = dict(total=len(pairs), faster=len(pairs)-gains[0], equal=gains[0],
                            slower=0, saved_cycles_histogram=dict(sorted(gains.items())))
    summary = dict(identities=expected, groups=counts, runner=sha('verify.py'),
                   scope='Samples across suites may cover the same event. C52 cycles, no device access.',
                   hardware_validated=False, release_approved=False, passed=True)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
