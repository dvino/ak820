#!/usr/bin/env python3
"""Compare the linked GUI pulse calculation to a separate, unlinked C52 candidate."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from survey import ROOT, sha, config, require
sys.path.insert(0, str(ROOT / 'audits/ak820-ralloc-20270101'))
from rgb_usb import emitted, verify


def timing(fw, label, address, setup):
    # Load sentinels, call the routine and store DPL followed by R0..R7.
    # No concurrent timer tick or ISR. All ROM changes are simulator-only.
    registers = [17 * (i + 1) for i in range(8)]
    commands = fw.initialize() + setup + ['echo @@start']
    for phase in range(2000):
        dest = 0x3000 + 9 * phase
        program = [b for i, value in enumerate(registers) for b in (0x78 + i, value)]
        program += [0x90, phase >> 8, phase & 255, 0x12, address >> 8, address & 255,
                    0xe5, 0x82, 0x90, dest >> 8, dest & 255, 0xf0]
        for reg in range(8):
            program += [0xa3, 0xe8 + reg, 0xf0]
        program += [0x02, 0x27, 0]
        commands += [emitted.memory('rom', 0x2000, program), 'run 0x2000 0x2700']
    commands += ['echo @@end'] + fw.dump('angles', 'xram', 0x3000, 18000)
    log, _ = fw.execute(label, commands)
    data = fw.extract(log, 'angles', 0x3000, 18000)
    require(data == [b for x in range(2000) for b in [(192 + x * 16 // 125) & 255, *registers]],
            label + ' value or register discrepancy')
    region = log.split('\n@@start\n')[1].split('\n@@end\n')[0]
    ticks = [int(x) for x in re.findall(r'(?m)^Simulated (\d+) ticks ', region)]
    require(len(ticks) == region.count('Stop at 0x002700:') == 2000 and all(x and x % 12 == 0 for x in ticks),
            'Incomplete execution')
    return [x // 12 for x in ticks]


def run(generator, build, out):
    identity = verify(generator, build)[1]
    tools = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin'
    out.mkdir(parents=True)
    source = Path(__file__).with_name('angle.asm')
    shutil.copyfile(source, out / 'angle.asm')
    subprocess.run([tools / 'sdas8051', '-plosgffw', 'angle.rel', 'angle.asm'], cwd=out, check=True)
    program = []
    for line in (out / 'angle.lst').read_text().splitlines():
        if '[' in line[:32]:
            require(int(line[6:12], 16) == len(program), 'Unexpected address')
            program.extend(bytes.fromhex(line[13:28]))
    require(program[-1] == 0x22 and len(program) < 128, 'Unexpected test code')
    require(all((131*r+9)//1024 == (16*r)//125 for r in range(173)), 'Invalid reciprocal')
    fw = emitted.Firmware(build, tools / 's51', out)
    require(not any(0x2000 <= a <= 0x2700 for a in fw.code), 'Scratch overlaps image')
    old = timing(fw, 'linked', fw.address('_gui_pulse_angle'), [])
    new = timing(fw, 'candidate', 0x2400, [emitted.memory('rom', 0x2400, program)])
    result = dict(format='ak820-angle-1', runner_sha256=sha(Path(__file__)), source_sha256=sha(source),
                  simulator_sha256=sha(tools / 's51'), linked_identity=identity, hardware_validated=False,
                  candidate_linked=False, candidate_bytes=len(program), phases=2000, preserved='R0..R7',
                  unit='C52 machine cycles including the same trampoline and observation stores',
                  faster=sum(b < a for a, b in zip(old, new)), equal=sum(b == a for a, b in zip(old, new)),
                  slower=sum(b > a for a, b in zip(old, new)), linked=old, candidate=new)
    (out / 'angle.json').write_text(json.dumps(result, indent=2) + '\n')
    print(result['faster'], result['equal'], result['slower'], min(old), max(old), min(new), max(new))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('generator', 'build', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.generator.resolve(), args.build.resolve(), args.output.resolve())
