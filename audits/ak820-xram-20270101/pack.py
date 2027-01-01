#!/usr/bin/env python3
"""Overlay mutually exclusive foreground objects. Preserve all instruction lines."""
from collections import defaultdict
from layout import inventory, short, require, BASE, LIMIT, canonical


def allocate(objects, groups, reach, edges=None):
    sizes, nodes, spans = {}, {}, {}
    for block in groups:
        if any(objects[a]['exclude'] for a in block):
            continue
        key = block[0]
        sizes[key] = sum(objects[a]['size'] for a in block)
        nodes[key] = {node for a in block for node in objects[a]['owners']}
        spans[key] = set.union(*(reach[owner] for owner in nodes[key]))
    # Include callers setting up the argument as well as the callee.
    # All callers' other work is considered live, even before/after use.
    conflict = {a: {b for b in sizes if spans[a] & nodes[b] or spans[b] & nodes[a]} - {a}
                for a in sizes}
    if edges is not None:
        areas = {a:set(range(a,a+size)) for a,size in sizes.items()}
        for a in areas:
            spans[a] = set.union(*(edges[x] for x in areas[a]))
        conflict = {a:{b for b in sizes if areas[b]&spans[a]}-{a} for a in sizes}
        # The offline low-level ABI fixture prepares the page pointer
        # once, across erase, rejected program calls and the second page.
        # That entry sequence is outside the graph rooted at main.
        page = next(a for a,r in objects.items() if r['symbol']=='_ak820_flash_program_page_PARM_2')
        require(page in sizes and sizes[page]==2, 'Flash ABI changed')
        for other in sizes:
            if other!=page and objects[other]['module']=='ak820_flash.asm':
                conflict[page].add(other)
                conflict[other].add(page)
    weight = {a: sum(sizes[b] for b in conflict[a]) for a in sizes}
    def greedy(ordered):
        offsets, occupied = {}, defaultdict(int)
        for a in ordered:
            base = 0
            bits = (1 << sizes[a]) - 1
            while occupied[a] & (bits << base):
                base += 1
            offsets[a] = base
            for b in conflict[a]:
                occupied[b] |= bits << base
        return max(offsets[a]+sizes[a] for a in offsets), offsets
    trials = [greedy(sorted(sizes, key=lambda a: (-score(a), a))) for score in
              (lambda a: weight[a], lambda a: len(conflict[a]), lambda a: sizes[a]*10000 + weight[a],
               lambda a: weight[a]+sizes[a], lambda a: len(spans[a]), lambda a: weight[a]*sizes[a])]
    size, offsets = min(trials, key=lambda p:p[0])
    for a in offsets:
        for b in conflict[a]:
            require(offsets[a]+sizes[a] <= offsets[b] or offsets[b]+sizes[b] <= offsets[a], 'Overlapping lifetimes')
    slots = {a: offsets[b[0]] + a-b[0] for b in groups if b[0] in offsets for a in b}
    # A clique of disjoint blocks certifies a lower bound for this
    # whole-block allocation strategy. Do not claim global optimality.
    chosen = []
    if edges is not None:
        def clique(start):
            out, pending = [start],conflict[start]
            while pending:
                n = max(pending,key=lambda a:(sum(sizes[b] for b in pending & conflict[a])+sizes[a],-a))
                out.append(n)
                pending = pending & conflict[n]
            return sum(sizes[a] for a in out), out
        bound, chosen = max(clique(a) for a in sizes)
        require(bound==size and all(set(chosen)-{a}<=conflict[a] for a in chosen), 'Bound mismatch')
    return dict(clique=chosen, pool_bytes=size, isolated_bytes=sum(sizes.values()), offsets=slots,
                objects=len(slots), groups=len(offsets), conflicts=sum(map(len,conflict.values()))//2,
                greedy_sizes=[t[0] for t in trials])


USB = 'protocol/ch555/usb_ak820.asm'
BUFFERS = ('_raw_buffer','_input_snapshot')
TAIL = ('_g_direct_mode_colors','_ak820_direct_stage','_direct_generation','_direct_id','_direct_at')


def placement(objects, plan, pad):
    # Keep both USB reports and both Direct frames within their own pages.
    cursor = BASE
    positions = {}
    slots = plan['offsets']
    for addr,item in sorted(objects.items()):
        if item['kind'] != 'initialized' and addr not in slots and item['symbol'] not in TAIL:
            positions[addr] = cursor
            cursor += item['size']
    # The two USB buffers lead the USB module. They never share bytes.
    area = [a for a,r in sorted(objects.items()) if r['module']==USB and r['kind']!='initialized']
    require(all(a not in slots for a in area), 'IRQ storage cannot share')
    cursor_usb = positions[area[0]]
    for a in sorted(area,key=lambda a:objects[a]['symbol'] not in BUFFERS):
        positions[a] = cursor_usb
        cursor_usb += objects[a]['size']
    pool = cursor + pad
    for addr, offset in slots.items():
        positions[addr] = pool + offset
    cursor = pool + plan['pool_bytes']
    for label in TAIL:
        addr = next(a for a,r in objects.items() if r['symbol']==label)
        positions[addr] = cursor
        cursor += objects[addr]['size']
    for addr,item in sorted(objects.items()):
        if item['kind'] == 'initialized':
            positions[addr] = cursor
            cursor += item['size']
    require(cursor <= LIMIT, 'XRAM overflow')
    return positions, pool, cursor


def walk(objects, constraints, positions):
    moved = {addr+i: positions[addr]+i for addr,o in objects.items() for i in range(o['size'])}
    for c in constraints:
        for offsets in (None, moved):
            origin = (offsets[c['origin']] if offsets else c['origin']) + c['steps']
            want = offsets[c['target']] if offsets else c['target']
            actual = {'a3':origin + 1, '00':origin, '1582':(origin & 0xff00) | ((origin-1) & 255)}[c['op']]
            if actual != want:
                return False
    return True


def rewrite(build, out, objects, plan, pad):
    src = build / 'shortcalls-input'
    tree = out / 'shortcalls-input'
    short.write_tree(src, tree, [])
    slots = plan['offsets']
    path = tree / USB
    lines = path.read_text().splitlines(keepends=True)
    usb = [r for a,r in sorted(objects.items()) if r['module']==USB and r['kind']!='initialized']
    raw = next(t for t in usb if t['symbol']=='_raw_buffer')
    i, first = raw['line'] - 1, usb[0]['line'] - 1
    require(lines[i].strip()=='_raw_buffer::' and lines[i+1].split()==['.ds','32']
            and lines[i+2].strip()=='_input_snapshot:' and lines[i+3].split()==['.ds','52'],
            'USB layout changed')
    lines[first:i+4] = lines[i:i+4] + lines[first:i]
    path.write_text(''.join(lines))
    pool = defaultdict(list)
    changed = {}
    for addr, offset in slots.items():
        item = objects[addr]
        name, label, i = item['module'], item['symbol'], item['line'] - 1
        if name not in changed:
            changed[name] = (tree/name).read_text().splitlines(keepends=True)
        lines = changed[name]
        require(lines[i].strip() in (label+':',label+'::') and lines[i+1].split()==['.ds',str(item['size'])],
                'Unexpected storage declaration ' + label)
        lines[i:i+2] = ['\t.globl '+label+'\n','; Foreground overlay.\n']
        pool[offset].append(label)
    name = 'quantum/vialrgb.asm'
    if name not in changed:
        changed[name] = (tree/name).read_text().splitlines(keepends=True)
    lines = changed[name]
    lines.append('\n\t.area XSEG (XDATA)\n')
    if pad:
        lines.extend(['_ak820_xram_pad:\n', f'\t.ds {pad}\n'])
    starts = sorted(pool) + [plan['pool_bytes']]
    for begin, end in zip(starts, starts[1:]):
        lines.extend(label+'::\n' for label in sorted(pool[begin]))
        lines.append(f'\t.ds {end-begin}\n')
    for label in TAIL:
        t = next(o for o in objects.values() if o['symbol']==label)
        i = t['line']-1
        require(t['module']==name and lines[i].strip().rstrip(':')==label
                and lines[i+1].split()==['.ds',str(t['size'])], 'VialRGB declarations')
        lines.extend(lines[i:i+2])
        lines[i:i+2] = ['; Follows the foreground pool.\n',';\n']
    for name, lines in changed.items():
        (tree/name).write_text(''.join(lines))


def prepare(generator, build, out, pad):
    objects, groups, constraints, graph, reach, interrupts, tables = inventory(generator,build)
    from flow import model
    initial = allocate(objects,groups,reach)
    for r in objects.values():
        r['after']=r['address']
    sketch = dict(dispatch=tables,objects=list(objects.values()),plan=initial)
    edges,reference = model(build,sketch)
    plan = allocate(objects,groups,reach,edges)
    plan['whole_function_bytes'] = initial['pool_bytes']
    for extra in range(pad, pad + 256):
        positions, base, end = placement(objects,plan,extra)
        if walk(objects,constraints,positions):
            break
    else:
        raise ValueError('Unsafe DPTR walk. Change placement.')
    for addr,item in objects.items():
        item['after'] = positions[addr]
    for name in ('_ak820_direct_stage','_g_direct_mode_colors','_raw_buffer','_input_snapshot'):
        t = next(o for o in objects.values() if o['symbol']==name)
        require((t['after']&255) + t['size']<=256, 'Page split for '+name)
    plan.update(pool=base, pad=extra, end=end, saved=BASE+3005-end)
    print({k:v for k,v in plan.items() if k != 'offsets'},flush=True)
    proof = dict(dispatch=tables, objects=list(objects.values()), groups=groups, plan=plan, walks=constraints,
                 calls={k:sorted(v) for k,v in graph.items()}, irq=sorted(interrupts))
    check,actual = model(build,proof)
    require(check==edges and actual==reference, 'Mismatched access sets')
    proof['lifetime'] = actual
    proof['interference'] = {a:sorted(b) for a,b in edges.items()}
    (out/'allocation.json').write_bytes(canonical(proof))
    rewrite(build, out, objects, plan, extra)
    return proof
