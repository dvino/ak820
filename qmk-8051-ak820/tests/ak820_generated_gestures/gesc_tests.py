#!/usr/bin/env python3
"""Offline linked-image Grave Escape ownership regression; no hardware."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
tap = load('tap_emitted', ROOT / 'tests/ak820_tapping/emitted.py')
physical_model = load('physical_model', ROOT / 'tests/ak820_classic_input/run.py')
physical_model.VALID = {tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout']}


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'results.json').exists():
        raise ValueError('Choose a fresh output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    a,b,c,d,td0,td1,physical,mod,other = sorted(physical_model.VALID)[:9]
    results = []
    def fixture(name, code=0x7c16):
        t = physical_model.Physical(fw, name)
        for pos, mapped in ((a,4),(b,5),(c,6),(d,20),(td0,0x5700),(td1,0x5701),(physical,0x7c16),(mod,0xe1),(other,0x29)):
            t.map(pos, mapped)
        rows = bytearray(80)
        rows[:10] = bytes((4,0,5,0,0,0,0,0,code & 255,code >> 8))
        t.commands += [tap.linked.memory('rom', 0xdd58, rows)] + fw.call('_ak820_combo_reload')
        dance = b''.join(x.to_bytes(2,'little') for x in (code,)*4 + (20,))
        for slot in range(2):
            t.commands += [tap.linked.memory('rom', 0xddc4+10*slot, dance)]
        return t
    def event(t,pos,down,ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4,'little')))
        t.event(pos,down,ms & 0xffff)
    def tick(t,ms):
        t.commands += fw.write('_timer_count', list(ms.to_bytes(4,'little')))
        t.tick(ms & 0xffff)
    def down(t, owner, ms):
        if owner == 'physical': event(t,physical,1,ms)
        elif owner == 'combo': event(t,a,1,ms-1); event(t,b,1,ms)
        else: event(t,td0 if owner == 'td0' else td1,1,ms-21); tick(t,ms)
    def up(t, owner, ms):
        if owner == 'physical': event(t,physical,0,ms)
        elif owner == 'combo': event(t,a,0,ms-1); event(t,b,0,ms)
        else: event(t,td0 if owner == 'td0' else td1,0,ms)
    def finish(t):
        r=t.run(); r.pop('pass_')
        # HID 6KRO slot order and holes are implementation details; compare
        # modifier bits and the set of occupied usages independently.
        for check in r['checks']:
            actual, expected = check['actual'], check['expected']
            check['pass'] = (len(actual)==len(expected)==8 and actual[:2]==expected[:2] and sorted(x for x in actual[2:] if x)==sorted(x for x in expected[2:] if x)) if check['label'].endswith('_report') else actual == expected
        r['pass']=all(check['pass'] for check in r['checks']); results.append(r)
    def flags(t, value):
        t.commands += [tap.linked.memory('xram', fw.address('_current')+5, [value])]
    # Positive controls include changed modifiers between edges.
    for shifted in (False, True):
        t=fixture('physical-shift-change-'+str(int(shifted)))
        if shifted: event(t,mod,1,80)
        down(t,'physical',100); t.check('resolved',tap.packet(2 if shifted else 0,0x35 if shifted else 0x29))
        event(t,mod,0 if shifted else 1,110)
        up(t,'physical',120); t.check('released',tap.packet(0 if shifted else 2))
        if not shifted: event(t,mod,0,130)
        finish(t)
    if enabled:
        # Establish that both mapped fixture paths produce a normal usage.
        for owner in ('combo','td0'):
            t=fixture(owner+'-plain-escape-control',0x29)
            down(t,owner,100); t.check('press',tap.packet(0,0x29))
            up(t,owner,130); t.check('release',tap.packet()); finish(t)
        # Every option bit, every left/right modifier, all flag combinations.
        # Holding Shift provides a Grave baseline for Ctrl/Alt override tests.
        for owner in ('combo','td0'):
            for i in range(8):
                t=fixture(f'{owner}-real-mod-{i}-all-options')
                t.map(mod,0xe0+i)
                for f in range(16):
                    base=100+f*160
                    flags(t,f); event(t,mod,1,base)
                    # A second mapped modifier supplies Shift for Ctrl/Alt.
                    t.map(other,0xe1)
                    if i not in (1,5): event(t,other,1,base+1)
                    bits=(1<<i) if i in (1,5) else (1<<i)|2
                    override=((f&1 and bits&0x44) or (f&2 and bits&0x11) or (f&4 and bits&0x88) or (f&8 and bits&0x22))
                    code=0x29 if override else 0x35
                    down(t,owner,base+40); t.check(f'f{f}-press',tap.packet(bits,code))
                    if i not in (1,5): event(t,other,0,base+50)
                    event(t,mod,0,base+51)
                    t.check(f'f{f}-held-after-mod-release',tap.packet(0,code))
                    up(t,owner,base+60); t.check(f'f{f}-released',tap.packet())
                finish(t)
            # Unmodified press then Shift: release must retire original Esc.
            t=fixture(owner+'-press-esc-add-shift')
            down(t,owner,100); t.check('esc',tap.packet(0,0x29)); event(t,mod,1,110)
            up(t,owner,120); t.check('esc-released',tap.packet(2)); event(t,mod,0,130); finish(t)
            # Physical key owns the same usage; releasing either owner leaves it held.
            for first in ('physical',owner):
                second=owner if first=='physical' else 'physical'
                t=fixture(f'{owner}-shared-esc-{first}-first')
                down(t,first,100); down(t,second,140); t.check('shared',tap.packet(0,0x29))
                up(t,first,180); t.check('second-survives',tap.packet(0,0x29))
                up(t,second,200); t.check('released',tap.packet()); finish(t)
            t=fixture(owner+'-cancel-stale-release')
            down(t,owner,100); t.commands += fw.call('_clear_keyboard'); t.check('cleared',tap.packet())
            event(t,other,1,120); up(t,owner,140); t.check('new-physical-survives',tap.packet(0,0x29))
            event(t,other,0,150); t.check('released',tap.packet()); finish(t)
        # A mapped modified basic key holds a weak Shift with its own usage.
        for owner in ('combo','td0'):
            for option in (0, 8):
                t=fixture(f'{owner}-weak-shift-option-{option}')
                t.map(other,0x0206); flags(t,option)
                event(t,other,1,80); t.check('weak-control',tap.packet(2,6))
                down(t,owner,120); t.check('resolved',tap.packet(2,6,0x29 if option else 0x35))
                up(t,owner,150); t.check('weak-owner-survives',tap.packet(2,6))
                event(t,other,0,160); t.check('released',tap.packet()); finish(t)
        # Two dances or a Combo and a dance may own the same output concurrently.
        for first,second in (('td0','td1'),('combo','td0')):
            for reverse in (False,True):
                t=fixture(f'overlap-{first}-{second}-{int(reverse)}')
                down(t,first,100); down(t,second,140); t.check('both',tap.packet(0,0x29))
                up(t,second if reverse else first,180); t.check('one-remains',tap.packet(0,0x29))
                up(t,first if reverse else second,200); t.check('released',tap.packet()); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),
             'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),
             'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),
             's51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),
             'scope':'Linked C52 mapped physical input and ROM fixtures; no device, transport, durable storage or IRQ timing; weak modifiers sampled with mapped modified basic key', 'tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n')
    return payload

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True); p.add_argument('--sim',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True); p.add_argument('--enabled',action='store_true')
    args=p.parse_args(); result=run(args.build,args.sim,args.output,args.enabled)
    print('PASS' if result['pass'] else 'FAIL',len(result['tests']),'cases',flush=True)
    raise SystemExit(0 if result['pass'] else 1)
