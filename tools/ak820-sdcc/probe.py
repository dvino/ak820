"""Check MCS51 transformations and exclusions without QMK or the Rust optimizer."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

SOURCE = Path(__file__).with_name('forward.c')


def require(value, message):
    if not value:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(directory, tools, source=SOURCE):
    directory.mkdir()
    cc = tools / 'bin/sdcc'
    subprocess.run([cc, '--model-large', '--opt-code-size', source], cwd=directory, check=True)
    for name, flags in [('speed', ['--opt-code-speed']), ('nopeep', ['--opt-code-size', '--no-peep'])]:
        subprocess.run([cc, '--model-large', *flags, '-S', source, '-o', name + '.asm'],
                       cwd=directory, check=True)

    stop = re.search(r'^C:\s+([0-9A-Fa-f]+)\s+_done\s', (directory / source.with_suffix('.map').name).read_text(), re.M)
    require(stop, 'No completion marker')
    output = subprocess.run([tools / 'bin/s51', '-t', 'C52', '-q', '-c', '-', source.with_suffix('.ihx').name],
                            cwd=directory, input=f'run 0 0x{stop[1]}\ndx 0x7000 0x7001\nquit\n',
                            text=True, capture_output=True, timeout=30, check=True).stdout
    require(re.search(r'^0x7000\s+00 5a\s', output, re.M), output[-600:])
    return {'compiler_sha256': sha(cc), 's51_sha256': sha(tools / 'bin/s51'),
            'ihx_sha256': sha(directory / source.with_suffix('.ihx').name), 'result_hex': '005a'}


def body(directory, name):
    text = (directory / 'forward.asm').read_text().split('_' + name + ':\n', 1)[1]
    return text.split('\n;-------', 1)[0]


def check(home, scratch):
    builds = ('stock', 'patched')
    report = {name: generate(scratch / name, home / name) for name in builds}
    require(report['stock']['s51_sha256'] == report['patched']['s51_sha256'], 'Different simulators')
    for mode in ('speed.asm', 'nopeep.asm'):
        require(sha(scratch / 'stock' / mode) == sha(scratch / 'patched' / mode), mode)

    reads = {}
    for function in ('copy16', 'sign8', 'check16', 'twice', 'absolute', 'address'):
        reads[function] = [body(scratch / name, function).count('movx\ta,@dptr') for name in builds]
    require(reads['copy16'] == [2, 0] and reads['sign8'] == [2, 1] and reads['check16'] == [4, 2],
            'Expected distinct register, byte and word transformations')
    for name in ('twice', 'absolute'):
        require('movx\t@dptr,a\n\tmovx\ta,@dptr' in body(scratch / 'patched', name),
                'Observable read lost in ' + name)
    require(body(scratch / 'stock', 'address') == body(scratch / 'patched', 'address')
            and 'movx\t@dptr,a' in body(scratch / 'patched', 'assembly'), 'Lost parameter store')
    return dict(report, source_sha256=sha(SOURCE), reads=reads, byte_inputs=256,
                word_tests=[0, 1, 32768, 65280, 65535], unchanged=['speed', 'nopeep'], passed=True)


def allocator_check(home, scratch):
    report = {}
    for source in (SOURCE, SOURCE.with_name('pressure.c')):
        pair = ('patched', 'allocator')
        builds = [scratch / (source.stem + name) for name in pair]
        before, after = [generate(d, home / name, source) for d, name in zip(builds, pair)]
        require(before['s51_sha256'] == after['s51_sha256'], 'Different simulators')
        for mode in ('speed.asm', 'nopeep.asm'):
            require(sha(builds[0] / mode) == sha(builds[1] / mode), mode)
        report[source.stem] = dict(source_sha256=sha(source), generator=before, allocator=after,
                                   byte_inputs=256, unchanged=['speed', 'nopeep'])
    old, new = [(d / 'pressure.asm').read_text() for d in builds]
    promoted = ('combine', 'promote', 'transform', 'pressure', 'branch')
    excluded = ('observable', 'guarded', 'escaped', 'cross_call')
    for name in promoted + excluded:
        label = r'^_' + name + r'_value_\d+_\d+:'
        require(re.search(label, old, re.M), 'Missing control parameter ' + name)
        require(bool(re.search(label, new, re.M)) == (name in excluded), 'Wrong allocation ' + name)
    require(re.search(r'mov\s+_pressure_sloc\d+_\d+_\d+,dpl', new), 'Spill was not exercised')
    sequences = ('movr6,amova,r6orlar7,amovdpl,r7', 'movr6,aorla,r7movr7,amovdpl,amova,r6')
    for text, sequence in zip((old, new), sequences):
        body = text.split('\n_flags:\n', 1)[1].split('\n;-------', 1)[0]
        require(sequence in ''.join(body.split()), 'Unexpected flag result sequence')
    return dict(report, promoted=promoted, excluded=excluded, pressure_spilled=True,
                flag_inputs=256, flag_sequences=sequences, passed=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compilers', type=Path)
    parser.add_argument('--allocator', action='store_true')
    args = parser.parse_args()
    run = allocator_check if args.allocator else check
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(args.compilers.resolve(), Path(tmp)), indent=2))
