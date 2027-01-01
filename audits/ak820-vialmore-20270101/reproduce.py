#!/usr/bin/env python3
"""Compare two clean runs including memory and safety reports."""
import argparse
import hashlib
import json
from pathlib import Path

IMAGE = 'ajazz_ak820_vial'
FINAL = '6c6a173aeb64a9dd7126a7e81b1100a8578ece11a637bc7eabe01e51a34636a0'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def links(first, repeat):
    data = {}
    for stage in ('source', 'frozen', 'placed'):
        records = []
        for root in (first, repeat):
            build = root/'qmk-8051-ak820/.build/more01'
            d = build/stage/'rust'
            raw = {s:(d/(IMAGE+'.'+s)).read_bytes() for s in ('ihx','map','mem')}
            identity = {s+'_sha256':sha(v) for s,v in raw.items()}
            report = read(d/'build-report.json')
            safety = read(d/'safety.json')
            assert safety['identity']==report['identity']==identity and safety['passed']
            assert safety['stack_bound']==167 and safety['stack_margin']==9
            assert len(report['configuration']['optional_features'])==17
            assert report['configuration']['nvm_schema']==0x082004
            assert report['resources']['xram']['bytes']==(3005 if stage=='source' else 2589)
            assert read(build/'audit.json')['passed']
            assert read(build/'audit.json')['identities'][['source','frozen','placed'].index(stage)]==identity
            norm = raw['map'].replace((str(root)+'/').encode(),b'ROOT/')
            records.append(dict(identity=identity,map_normalized_sha256=sha(norm),
                                allocation_sha256=sha((build/'frozen/rust/allocation.json').read_bytes())))
        for key in ('map_normalized_sha256','allocation_sha256'):
            assert records[0][key]==records[1][key]
        for key in ('ihx_sha256','mem_sha256'):
            assert records[0]['identity'][key]==records[1]['identity'][key]
        data[stage]=records
    assert data['placed'][0]['identity']['ihx_sha256']==FINAL
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('primary_root','repeat_root','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    roots = [args.primary_root.resolve(),args.repeat_root.resolve()]
    assert roots[0]!=roots[1]
    result = dict(links=links(*roots), hardware_validated=False, runner=sha(Path(__file__).read_bytes()))
    result['passed']=True
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print('All three stages match after project-root normalization in the maps.')


if __name__ == '__main__':
    main()
