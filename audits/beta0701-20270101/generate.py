"""Generate and validate the application XDATA placement from an offline link."""
from layout import inventory, canonical, require, QMK, sha, IMAGE
from pack import allocate, placement, TAIL, USB, BUFFERS
from flow import model
from pathlib import Path
import ak820_main_layout as layout
import json
import sys

def generate(build, evidence):
    objects, groups, reach, interrupts, tables = inventory(build)
    base = allocate(objects, groups, reach)
    for addr,item in objects.items():
        item['after'] = addr
    proof = dict(objects=list(objects.values()),dispatch=tables,plan=base)
    edges, reference = model(build,proof)
    plan = allocate(objects,groups,reach,edges)
    pos, pool, end = placement(objects,plan,8)
    plan.update(pool=pool, end=end, pad=8, whole_function_bytes=base['pool_bytes'])
    proof.update(plan=plan, image=sha(build/IMAGE), irq=sorted(interrupts), lifetime=reference,
                 interference={k:sorted(v) for k,v in edges.items()})
    for addr,item in objects.items():
        item['after'] = pos[addr]
        if item['symbol'] in BUFFERS + TAIL[:2]:
            require((pos[addr]&255)+item['size']<=256, 'Page crossing: '+item['symbol'])
    require(model(build,proof)==(edges,reference), 'Changed read/write sets')
    evidence.write_bytes(canonical(proof))
    usb = [r for a,r in sorted(objects.items()) if r['module']==USB and r['kind']!='initialized']
    rows = sorted(plan['offsets']) + [next(a for a,r in objects.items() if r['symbol']==name) for name in TAIL]
    entries = [[objects[a][k] for k in ('module','line','symbol','size')]+[plan['offsets'].get(a)] for a in rows]
    return dict(assembly=layout.snapshot(build/'shortcalls-input'), objects=entries,bytes=plan['pool_bytes'],
                usb=[usb[0]['line']-1,next(r['line']-1 for r in usb if r['symbol']=='_raw_buffer')])

if __name__ == '__main__':
    build, evidence, output = map(Path, sys.argv[1:])
    output.write_text(json.dumps(generate(build,evidence),indent=2,sort_keys=True)+'\n')
