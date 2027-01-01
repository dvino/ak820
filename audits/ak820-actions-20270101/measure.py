"""Independent portable C, linked C52 predicates and full-row ABI checks."""
import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import contracts
from generate import DOMAINS, ROOT, truth
from link import HERE, IMAGE, config, load_json, replay, require, sha

sys.path[:0] = [str(HERE.parent / name) for name in
                ('ak820-vialplus-20270101', 'ak820-ralloc-20270101', 'beta0701-20270101')]
import domains
import linked_domains
import rgb_usb

REFERENCE = HERE.parent / 'beta0701-20270101'


def portable():
    """Compile the two unmodified portable C bodies independently of the generator."""
    board = domains.BOARD
    override = board / 'ak820_key_override.c'
    header = (domains.ROOT / 'quantum/vial.h').read_text()
    row = re.search(r'typedef struct \{[^}]*\} vial_key_override_entry_t;', header)[0]
    basic = re.search(r'^#define basic_byte\(.*$', override.read_text(), re.M)[0]
    fixture = r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define AK820_STATE_MEM
#define KC_A 4
#define KC_EXSEL 164
typedef bool ak820_predicate_t;
typedef bool ak820_key_override_result_t;
'''
    fixture += '\n'.join([row, basic, domains.definition(board / 'ak820_combo.c', 'ak820_output_valid'),
                          domains.definition(override, 'ak820_key_override_valid')])
    fixture += r'''
int main(void) {
    vial_key_override_entry_t row = {0};
    for (unsigned v = 0; v < 65536; ++v) {
        row.replacement = v;
        putchar(ak820_output_valid(v) | (ak820_key_override_valid(&row) << 1));
    }
}
'''
    with tempfile.TemporaryDirectory(prefix='ak820-domain-') as tmp:
        binary = Path(tmp) / 'reference'
        subprocess.run(['cc', '-std=c11', '-O2', '-Werror', '-x', 'c', '-', '-o', binary],
                       input=fixture.encode(), check=True)
        data = subprocess.check_output([binary])
    require(len(data) == 65536 and max(data) <= 3, 'Malformed portable result')
    planes = tuple(bytes((v >> b) & 1 for v in data) for b in (0, 1))
    require(planes == truth(), 'Portable C disagrees with host codec')
    return planes


def verify(build, identity):
    for suffix in ('ihx', 'map', 'mem'):
        require(sha((build / IMAGE).with_suffix('.' + suffix)) == identity[suffix + '_sha256'],
                'Changed artifact: ' + suffix)
    stack = load_json(build / 'runtime-stack.json')
    for key in ('ihx_sha256', 'map_sha256'):
        require(stack['identity'][key] == identity[key], 'Wrong stack input: ' + key)
    for name, digest in stack['identity']['listing_sha256'].items():
        require(sha(build / name) == digest, 'Changed listing: ' + name)
    if identity['ihx_sha256'] == replay.BASE_IHX:
        return
    safety = load_json(build / 'safety.json')
    report = load_json(build / ('replay.json' if (build / 'replay.json').is_file() else 'build-report.json'))
    proof = config.combine_runtime_safety(stack, load_json(build / 'startup.json'),
                                          load_json(build / 'irq/results.json'), identity,
                                          report['resources']['internal_ram'], config.runtime_source_snapshot())
    require(proof['passed'] and proof == safety and report['identity'] == identity,
            'Missing or stale exact-image stack and IRQ evidence')


def timings(directory, index):
    # Each simulator run enumerates one high byte and all 256 low bytes.
    pages = []
    for high in range(0, 256, 32):
        text = (directory / f'domain_{index}_{high}.log').read_text()
        runs = text.split('\nrun 0x2000 0x2700\n')[1:]
        require(len(runs) == 32, 'Incomplete page timings')
        for run in runs:
            ticks = re.findall(r'(?m)^Simulated (\d+) ticks ', run)
            require(run.count('Stop at 0x002700:') == 1 and len(ticks) == 1
                    and int(ticks[0]) > 0 and not int(ticks[0]) % 12, 'Interrupted page timing')
            pages.append(int(ticks[0]) // 12)
    return pages


def check(build, identity, directory, simulator, expected):
    verify(build, identity)
    reference = load_json(REFERENCE / 'linked-actions.json')
    require(reference['ihx'][-1] == replay.BASE_IHX and reference['simulator'] == sha(simulator)
            and reference['collector'] == sha(Path(linked_domains.__file__)), 'Wrong collector or simulator')
    fw = rgb_usb.emitted.Firmware(build, simulator, directory)
    result = dict(ihx_sha256=identity['ihx_sha256'], simulator=sha(simulator),
                  physical_device_commands=0, hardware_validated=False, predicates={},
                  unit='C52 machine cycles per 256 inputs, including the test loop')
    for index, name in enumerate(DOMAINS):
        bits = linked_domains.collect(fw, index)
        digest = hashlib.sha256(bits).hexdigest()
        require(bits == expected[index] and digest == reference['tests'][name]['sha256'][-1],
                'Action domain changed: ' + name)
        result['predicates'][name] = dict(cases=len(bits), accepted=sum(bits), sha256=digest,
                                           cycles=timings(directory, index))
    result['contracts'] = contracts.check(fw)
    verify(build, identity)
    (directory / 'checks.json').write_bytes(config.canonical(result))
    return result


def compare(trial, parent):
    stats = {}
    for key in DOMAINS:
        old, new = (entry['predicates'][key] for entry in (parent, trial))
        require(old['sha256'] == new['sha256'], 'Different action results')
        delta = [y-x for x, y in zip(old['cycles'], new['cycles'], strict=True)]
        stats[key] = dict(cycles=sum(new['cycles']), faster=sum(v < 0 for v in delta),
                          equal=delta.count(0), slower=sum(v > 0 for v in delta))
    for key, actual in trial['contracts'].items():
        require(actual['results_sha256'] == parent['contracts'][key]['results_sha256'],
                'Different predicate ABI results')
    return stats
