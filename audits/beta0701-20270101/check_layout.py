"""Verify the exact change in every linked instruction, branch and XDATA address."""
from layout import *
from pack import TAIL
from pathlib import Path

def normalize(left, right):
    a,b = (next(k for k in tree if k.endswith("/src/default_keyboard.asm")) for tree in (left,right))
    if a != b:
        right[a] = right.pop(b)
    require(left.keys()==right.keys(),"Module drift")

def compare(parent, out, objects, slots):
    before, after = [short.ihx_bytes(d/IMAGE) for d in (parent,out)]
    require(before.keys() == after.keys(), 'CODE address changed')
    left, right = [short.modules(d/'dce',c) for d,c in [(parent,before),(out,after)]]
    expected = {(o['module'],o['symbol']):o for o in objects}
    external = {o['symbol']:o for o in objects}
    actual = xdata(out/'dce')
    require(actual == xdata(out/'shortcalls-input'), 'Relaxation moved XDATA')
    for o in objects:
        module = 'quantum/vialrgb.asm' if o['address'] in slots or o['symbol'] in TAIL else o['module']
        require(actual[module,o['symbol']] == o['after'], 'Wrong allocation '+o['symbol'])
    changed, differences = set(), []
    normalize(left,right)
    for name, unit in left.items():
        new = right[name]
        require(unit.instructions.keys() == new.instructions.keys(), 'Instruction rows changed')
        for line,row in unit.instructions.items():
            r = new.instructions[line]
            require((r.address,r.opcode,r.operand) == (row.address,row.opcode,row.operand), 'Changed op or PC')
            if r.data == row.data:
                continue
            width = 2 if row.data[0] == 0x90 else 1
            require('#' in row.operand, 'Unexpected instruction change')
            expr = row.operand.split('#')[1].split(',')[0].replace('(','').replace(')','')
            match = re.fullmatch(r'([<>]?)(_\w+|s_XISEG)(?:\+(0x[0-9a-fA-F]+|\d+))?(>>8)?', expr)
            require(match, 'Unrecognized relocation '+expr)
            prefix, sym, off, high = match.groups()
            item = expected.get((name,sym),external.get(sym))
            if sym == 's_XISEG':
                item = next(o for o in objects if o['kind']=='initialized')
            require(item and int(off or '0',0)<=item['size'], 'Unexpected object '+expr)
            start = len(row.data) - width - int(row.opcode=='cjne')
            require(start >= 1, 'Immediate offset')
            for k, ins in (('address',row), ('after',r)):
                value = (item[k] + int(off or '0',0)) >> (8 if high or prefix == '>' else 0)
                require(value & (256**width-1) == int.from_bytes(ins.data[start:start+width], 'big'), 'Bad XRAM immediate')
            changed.update(range(r.address+start,r.address+start+width))
            differences.append([r.address,sym,row.data.hex(),r.data.hex()])
    # Startup uses three immediate bytes to clear the uninitialized area.
    # The R0/R1 loop encodes the low byte, high byte and rounded page count.
    for image, key, base in [(before,'address',0xe000),(after,'after',0x440)]:
        paged = bytes([0x78,0,0xe8,0x44,0,0x60,10,0x79,base&255,0x75,0xa0,base>>8,0xe4,0xf3,9,0xd8,0xfc])
        require(bytes(image[i] for i in range(0x30b4,0x30c5))==paged, 'Unexpected PSEG initialization')
        size = min(o[key] for o in objects if o['kind']=='initialized') - base
        loop = bytes([0x78,size&255,0xe8,0x44,size>>8,0x60,12,0x79,(size+255)>>8,
                      0x90,base>>8,base&255,0xe4,0xf0,0xa3,0xd8,0xfc,0xd9,0xfa])
        require(bytes(image[i] for i in range(0x30c5,0x30d8)) == loop, 'Wrong XSEG clear sequence')
    changed.update((0x30bc,0x30bf,0x30c6,0x30c9,0x30cd,0x30cf,0x30d0))
    left_over = [[k,before[k],after[k]] for k in before if before[k]!=after[k] and k not in changed]
    require(not left_over, f'Unverified CODE changes {left_over[:24]}')
    return after, differences


def check_graph(parent, trial, proof):
    left,right = [short.modules(p/'dce',short.ihx_bytes(p/IMAGE)) for p in (parent,trial)]
    mapping = {}
    changed = {}
    normalize(left,right)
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
    normalize(left,right)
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



def check(parent,trial,proof):
    plan = proof['plan']
    code,changes = compare(parent,trial,proof['objects'],set(map(int,plan['offsets'])))
    require(sha(parent/IMAGE) == proof['image'], 'Different diagnostic')
    graph = check_graph(parent,trial,proof)
    require(not graph['width_changes'], 'Changed transfer encoding')
    for obj in proof['objects']:
        require(0x440 <= obj['after'] and obj['after'] + obj['size'] <= 0x1000, 'Object out of bounds')
    return dict(graph=graph,changes=changes,ihx=sha(trial/IMAGE),bytes=len(code),diagnostic=proof['image'])

if __name__ == '__main__':
    parent,trial,folder=map(Path,sys.argv[1:])
    report=check(parent,trial,load_json(folder/'allocation.json'))
    (folder/'relocations.json').write_bytes(canonical(report))
    print(report['ihx'],len(report['changes']),report['graph']['reachable'])
