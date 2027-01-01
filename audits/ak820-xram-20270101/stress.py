#!/usr/bin/env python3
"""Poison the foreground pool between top-level calls and rerun the mixed C52 scenarios."""
import argparse
from pathlib import Path
from layout import ROOT, PARENT, config, load_json, require, verify, sha, canonical
from rgb_usb import emitted, sample, MODES, INPUTS
import sys
sys.path.insert(0,str(ROOT/"audits/ram-analysis"))
import reads


class Stress(emitted.Firmware):
    def call(self, name, argument=None):
        commands = super().call(name, argument)
        if name in ('_protocol_task', '_housekeeping_task'):
            require(argument is None, 'Expected no-argument task')
            start, end = self.pool
            return [f'fill xram {start:#x} {end:#x} {self.pattern:#x}'] + commands
        return commands


def run(generator, parent, frozen, trial, output):
    images = [parent, trial]
    ids = [verify(generator,b)[1] for b in images]
    require(__debug__ and ids[0]['ihx_sha256']==PARENT and
            sha(frozen/'allocation.json')==load_json(trial/'build-report.json')['xram_overlay']['allocation_sha256'],
            'Wrong input')
    plan = load_json(frozen/'allocation.json')['plan']
    sim = config.validate_tools(ROOT/'toolchains/sdcc-4.6.0')/'bin/s51'
    output.mkdir(parents=True)
    before, after = [reads.execute(emitted.Firmware(b,sim,output/n))
                     for b,n in zip(images,('parent','final'))]
    require(before==after, 'Read scenarios differ')
    control = emitted.Firmware(trial,sim,output/'normal')
    checks = {}
    for pattern in (0x55,0xaa):
        fw = Stress(trial,sim,output/str(pattern))
        fw.pool = (plan['pool'],plan['pool']+plan['pool_bytes']-1)
        fw.pattern = pattern
        for mode in MODES:
            for action in INPUTS:
                name = mode+'-'+action
                if name not in checks:
                    checks[name] = sample(control,mode,action)
                require(sample(fw,mode,action)==checks[name], 'Pool dependency '+name)
    require(ids==[verify(generator,b)[1] for b in images], 'Image drift')
    counts = dict(scenarios=len(checks), cycles=sum(len(v[0]) for v in checks.values()),
                  dma=sum(len(v[1]) for v in checks.values()))
    require(counts==dict(scenarios=21, cycles=1377, dma=303), 'Changed test coverage')
    report = dict(identities=ids, runner=sha(Path(__file__)), simulator=sha(sim), readers=sha(Path(reads.__file__)),
                  cases_per_image=after, patterns=[0x55,0xaa], pool_inclusive=fw.pool,
                  matches_per_pattern=counts, passed=True, hardware_validated=False)
    (output/'stress.json').write_bytes(canonical(report))
    print(after,counts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ('generator','parent','frozen','trial','output'):
        parser.add_argument(n,type=Path)
    run(**vars(parser.parse_args()))
