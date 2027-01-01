"""Recheck slower upstream tests with the original CSEG extent, in a scratch directory."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from groups import compare, read, sha


def simulate(tools, commands, image):
    output = subprocess.run([tools / 's51', '-q', '-c', '-', '-t32', '-S', 'in=/dev/null,out=-', image],
                            input=commands, capture_output=True, text=True, timeout=30, check=True).stdout
    ticks = re.search(r'Total time since last reset=.*?\((\d+) clks\)', output)
    if not ticks or '--- Summary: 0/' not in output:
        raise ValueError(f'Incomplete simulation for {image}')
    return int(ticks[1])


def restore_extent(tools, folder, original, image, scratch):
    """Keep instructions unchanged. Only reserve the difference at the end of CSEG."""
    for name in ('testfwk.rel', 'support.rel', 'statics.rel', 'extern1.rel', 'extern2.rel',
                 'T2_isr.rel', 'fwk.lib'):
        shutil.copyfile(folder / name, scratch / name)
    command = image.with_suffix('.lk').read_text()
    relative = image.relative_to(folder.parent.parent)
    # Disable listing updates and keep linker output entirely in scratch.
    command = command.replace('-muwx', '-mwx').replace(str(relative), 'target.ihx')
    command = command.replace(str(relative.with_suffix('.rel')), 'target.rel')
    command = command.replace(str(folder.relative_to(folder.parent.parent)) + '/', '')
    (scratch / 'target.lk').write_text(command)

    def link(obj):
        (scratch / 'target.rel').write_text(obj)
        subprocess.run([tools / 'sdld', '-nf', 'target.lk'], cwd=scratch, check=True)
        return scratch / 'target.ihx'

    data = image.with_suffix('.rel').read_text()
    if link(data).read_bytes() != image.read_bytes():
        raise ValueError(f'Cannot reproduce {image}')
    area = re.compile(r'^A CSEG size ([0-9A-F]+) ', re.M)
    old, = area.findall(original.with_suffix('.rel').read_text())
    new, = area.findall(data)
    gap = int(old, 16) - int(new, 16)
    if gap <= 0:
        raise ValueError(f'Expected a smaller CSEG for {image}')
    return link(area.sub(f'A CSEG size {old} ', data)), gap


def check(home):
    root = home / 'sdcc-4.6.0/support/regression'
    report = compare(*(read(root / ('results-' + k), home / k) for k in ('stock', 'patched')))
    commands = (root / 'ports/mcs51-common/uCsim.cmd').read_text()
    stock, patched = [root / ('gen-' + name) / 'mcs51-large' for name in ('stock', 'patched')]
    tools = home / 'patched/bin'
    cases = {}
    for name in report['slower']:
        tests = sorted((patched / name).glob('*.ihx')) or [patched / (name + '.ihx')]
        totals = [0, 0]
        for image in tests:
            original = stock / image.relative_to(patched)
            a, b = [simulate(tools, commands, f) for f in (original, image)]
            totals[0] += a
            totals[1] += b
            if b <= a:
                continue
            with tempfile.TemporaryDirectory() as tmp:
                restored, gap = restore_extent(tools, patched, original, image, Path(tmp))
                cases[image.stem] = dict(group=name, stock_ticks=a, patched_ticks=b, gap_bytes=gap,
                                         restored_ticks=simulate(tools, commands, restored),
                                         stock_sha256=sha(original), patched_sha256=sha(image),
                                         restored_sha256=sha(restored))
        if totals != report['groups'][name][4::2]:
            raise ValueError(f'Unexpected group timings for {name}')
    return dict(cases=cases, linker_sha256=sha(tools / 'sdld'), simulator_sha256=sha(tools / 's51'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compilers', type=Path)
    print(json.dumps(check(parser.parse_args().compilers.resolve()), indent=2))
