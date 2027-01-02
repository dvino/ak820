#!/usr/bin/env python3
"""Offline linked C52 session-command regressions; no device access."""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).absolute().parents[2]
spec = importlib.util.spec_from_file_location('physical_model', ROOT / 'tests/ak820_classic_input/run.py')
physical_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical_model)
tap = physical_model.emitted
physical_model.VALID = {tuple(k['matrix']) for k in json.loads((ROOT / 'keyboards/ajazz/ak820/info.json').read_text())['layouts']['LAYOUT']['layout']}


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError('Choose an empty output directory')
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xd700 for a in fw.code):
        raise ValueError('Image overlaps simulator fixture')
    a, b, dance, direct, selector, ordinary, modifier, special = sorted(physical_model.VALID)[:8]
    results = []

    def fixture(name, code, protocol=0, magic=0):
        t = physical_model.Physical(fw, name, magic=magic)
        t.commands += fw.write('_keyboard_protocol', [protocol])
        for pos, value in ((a,4),(b,5),(dance,0x5700),(direct,code),(selector,0x1e),(ordinary,6),(modifier,0xe1),(special,0x5221)):
            t.map(pos, value)
        rows = bytearray(80)
        rows[:10] = bytes((4,0,5,0,0,0,0,0,code & 255,code >> 8))
        t.commands += [tap.linked.memory('rom',0xdd58,rows)] + fw.call('_ak820_combo_reload')
        data = b''.join(x.to_bytes(2,'little') for x in (code,code,code,code,20))
        t.commands += [tap.linked.memory('rom',0xddc4,data)]
        return t

    def event(t,pos,down,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.event(pos,down,ms & 0xffff)
    def tick(t,ms):
        t.commands += fw.write('_timer_count',list((ms & 0xffffffff).to_bytes(4,'little')))
        t.tick(ms & 0xffff)
    def down(t,route,at):
        if route == 'physical': event(t,direct,1,at)
        elif route == 'combo': event(t,a,1,at-1); event(t,b,1,at)
        else: event(t,dance,1,at-21); tick(t,at)
    def up(t,route,at):
        if route == 'physical': event(t,direct,0,at)
        elif route == 'combo': event(t,a,0,at-1); event(t,b,0,at)
        else: event(t,dance,0,at)
    def mem(t,label,symbol,value): t.check_memory(label,symbol,0,value)
    def finish(t):
        r=t.run(); r['pass']=r.pop('pass_'); results.append(r)

    routes = ('physical','combo','dance') if enabled else ('physical',)
    for route in routes:
        for base in (100,65520):
            for elapsed in (299,300):
                t=fixture(f'leader-{route}-boundary-{base}-{elapsed}',0x7c58)
                down(t,route,base); up(t,route,base+4)
                event(t,selector,1,base+elapsed)
                mem(t,'strict-timeout','_leader_pending',[0 if elapsed==299 else 255])
                t.check('selector-report',tap.packet() if elapsed==299 else tap.packet(0,0x1e))
                event(t,selector,0,base+elapsed+1); tick(t,base+elapsed+2)
                t.check('released',tap.packet()); mem(t,'dispatched','_leader_pending',[255]); finish(t)
        t=fixture(f'leader-{route}-one-physical-slot',0x7c58)
        down(t,route,100); up(t,route,104)
        event(t,selector,1,120); mem(t,'selected','_leader_pending',[0]); t.check('consumed-down',tap.packet())
        event(t,selector,0,121); t.check('consumed-up',tap.packet()); tick(t,122)
        event(t,ordinary,1,130); t.check('next-normal',tap.packet(0,6)); event(t,ordinary,0,131); t.check('empty',tap.packet()); finish(t)
        t=fixture(f'leader-{route}-special-cancels',0x7c58)
        down(t,route,100); up(t,route,104); event(t,special,1,120); event(t,special,0,121)
        mem(t,'no-slot','_leader_pending',[255]); event(t,ordinary,1,130); t.check('next-normal',tap.packet(0,6)); event(t,ordinary,0,131); t.check('released',tap.packet(),0); finish(t)
        for protocol in (0,1):
            for code,initial,target in ((0x7011,0,128),(0x7012,128,0),(0x7013,0,128),(0x7013,128,0)):
                t=fixture(f'nkro-{route}-p{protocol}-{code:04x}-{initial}',code,protocol,initial)
                event(t,modifier,1,80); event(t,ordinary,1,81)
                down(t,route,100)
                mem(t,'mode','_keymap_config',[target,0]); mem(t,'old-modifier-cleared','_owned_mods',[0])
                up(t,route,104); event(t,ordinary,0,110); event(t,modifier,0,111)
                mem(t,'no-resurrection','_owned_mods',[0])
                width=32 if protocol and target else 8
                t.set_report_width(width)
                t.check_memory('empty-after-release-payload','_actual_keyboard_report',1,[0]*(width-1))
                event(t,ordinary,1,130)
                t.check('new-key',([6,0,0x40,0]+[0]*28) if width==32 else tap.packet(0,6))
                event(t,ordinary,0,131); t.check('final-empty',([6,0]+[0]*30) if width==32 else tap.packet()); finish(t)
    payload={'pass':all(r['pass'] for r in results),'enabled':bool(enabled),'image_sha256':hashlib.sha256(fw.image.read_bytes()).hexdigest(),'map_sha256':hashlib.sha256((build/'ajazz_ak820_vial.map').read_bytes()).hexdigest(),'s51_sha256':hashlib.sha256(sim.read_bytes()).hexdigest(),'scope':'Offline linked C52 physical dispatcher and simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence','tests':results}
    (output/'results.json').write_text(json.dumps(payload,indent=2)+'\n')
    return payload

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,required=True); p.add_argument('--sim',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--enabled',action='store_true')
    args=p.parse_args(); result=run(args.build,args.sim,args.output,args.enabled)
    print(json.dumps({'pass':result['pass'],'cases':len(result['tests']),'failed':[r['name'] for r in result['tests'] if not r['pass']]}))
    raise SystemExit(not result['pass'])
