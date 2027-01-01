#!/usr/bin/env python3
"""Replay the lifetime proof and verify the link between all three images."""
from collections import defaultdict, Counter
import argparse
import copy
from pathlib import Path
from layout import (short, IMAGE, require, load_json, sha, canonical, BASE,
                    dispatch, verify, PARENT, LIMIT, inventory, xdata, HERE)
from flow import model
from link import compare
from pack import walk

FINAL = '6ccd3216a867916e93c1297ae03506d1e722c13ddeefcdeb009a33964dd310a9'


def check_graph(parent, trial, proof):
    left,right = [short.modules(p/'dce',short.ihx_bytes(p/IMAGE)) for p in (parent,trial)]
    mapping = {}
    changed = {}
    for name,u in left.items():
        new = right[name]
        require(u.instructions.keys()==new.instructions.keys(), 'Row drift')
        for line,r in u.instructions.items():
            t = new.instructions[line]
            mapping[r.address]=t.address
            if (r.opcode,r.operand)!=(t.opcode,t.operand):
                require({r.opcode,t.opcode} in ({'acall','lcall'},{'ajmp','ljmp'}) and
                        r.operand==t.operand, 'Unexpected transfer')
                changed[r.address]=[t.address,r.opcode,t.opcode]
    require(len(mapping)==len(set(mapping.values())), 'Lost a PC')
    stack = [load_json(p/'runtime-stack.json')['roots'] for p in (parent,trial)]
    live = set()
    for name,root in stack[0].items():
        live.update(root['reachable'])
        require({mapping[a] for a in root['reachable']}==set(stack[1][name]['reachable']),
                'Reachability mismatch '+name)
    for name,u in left.items():
        for line,r in u.instructions.items():
            if r.address not in live:
                continue
            t = right[name].instructions[line]
            if short.edge(r) is not None:
                require(mapping[short.edge(r)]==short.edge(t), 'Branch target changed')
            if r.opcode not in ('ret','reti','jmp','sjmp','ljmp','ajmp'):
                require(mapping[r.address+len(r.data)]==t.address+len(t.data), 'Fallthrough changed')
    tables = dispatch(trial,right)
    for old,new in zip(proof['dispatch'],tables):
        require(mapping[old['pc']]==new['pc'] and mapping[old['guard']]==new['guard']
                and [[mapping[v],name] for v,name in old['targets']]==new['targets'], 'Jump table drift')
    return dict(instructions=len(mapping),reachable=len(live),width_changes=changed,dispatch=tables)


def run(generator,parent,frozen,trial,out):
    require(__debug__, 'Assertions required')
    ids = [verify(generator,p)[1] for p in (parent,frozen,trial)]
    require([d['ihx_sha256'] for d in ids]==[PARENT,
            '1a96d328b02d1b4d0a5c017a77f5dde445d5bb712d96989e5c576067d51f5141', FINAL], 'Wrong image')
    report = load_json(trial/'build-report.json')
    spec = report['xram_overlay']
    require(spec['parent']==ids[0] and report['repack']['frozen']==ids[1] and
            spec['allocation_sha256']==sha(frozen/'allocation.json') and
            all(sha(HERE/k)==v for k,v in spec['scripts'].items()) and
            report['repack']['runner_sha256']==sha(HERE/'place.py'), 'Unbound proof')
    proof = load_json(frozen/'allocation.json')
    plan = proof['plan']
    plan['offsets'] = {int(k):v for k,v in plan['offsets'].items()}
    stages = check_graph(parent,trial,proof)
    objs,groups,steps,graph,_,irq,tables = inventory(generator,parent)
    require(groups==proof['groups'] and steps==proof['walks'] and sorted(irq)==proof['irq']
            and tables==proof['dispatch'] and {k:sorted(v) for k,v in graph.items()}==proof['calls'], 'Inventory drift')
    occupied = defaultdict(list)
    positions = {}
    for o in proof['objects']:
        a = o['address']
        require(objs[a]=={k:v for k,v in o.items() if k!='after'}, 'Unverified object')
        positions[a]=o['after']
        if a in plan['offsets']:
            require(not o['exclude'] and not (set(o['owners']) & irq)
                    and o['after']==plan['pool']+plan['offsets'][a], 'Non-shareable location')
        for i in range(o['size']):
            occupied[o['after']+i].append((a,a+i))
    require(len(positions)==len(objs) and set(occupied)==set(range(BASE,plan['end']))
            and plan['end']==LIMIT-419 and walk(objs,steps,positions), 'Uncovered bytes')
    code,changes = compare(parent,frozen,proof['objects'],plan['offsets'])
    require(canonical(changes)==(frozen/'relocations.json').read_bytes() and xdata(frozen/'dce')==xdata(trial/'dce'),
            'Changed mapping')
    edges,details = model(parent,proof)
    require(canonical(details)==canonical(proof['lifetime']) and
            {str(a):sorted(b) for a,b in edges.items()}==proof['interference'], 'Lifetime drift')
    pairs = 0
    for where,entries in occupied.items():
        for i,(a,x) in enumerate(entries):
            for b,y in entries[i+1:]:
                require(x in edges and y in edges and y not in edges[x], 'Live or private alias')
                if objs[a]['module']==objs[b]['module']=='ak820_flash.asm':
                    require('_ak820_flash_program_page_PARM_2' not in (objs[a]['symbol'],objs[b]['symbol']),
                            'Page pointer clobbered across ABI calls')
                pairs+=1
    # Deliberately alias all groups and require rejection by the dataflow
    # checker itself, independently of the placement algorithm.
    bad = copy.deepcopy(proof)
    index = {t['address']:t for t in bad['objects']}
    for g in groups:
        if g[0] in plan['offsets']:
            for a in g:
                index[a]['after']=plan['pool']+a-g[0]
    try:
        model(parent,bad)
    except ValueError as error:
        require('Uninitialized or overwritten bytes' in str(error),str(error))
        rejected=str(error)
    else:
        raise ValueError('Forced alias accepted')
    result = dict(identities=ids,runner=sha(Path(__file__)),hardware_validated=False,
                  occupied=len(occupied),alias_pairs=pairs,histogram=dict(Counter(map(len,occupied.values()))),
                  exact_graph=stages,negative_test=rejected,passed=True)
    out.write_bytes(canonical(result))
    print(len(objs),'objects,',pairs,'byte pairs,',stages['reachable'],'reachable PCs')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ('generator','parent','frozen','trial','out'):
        parser.add_argument(n,type=Path)
    run(**vars(parser.parse_args()))
