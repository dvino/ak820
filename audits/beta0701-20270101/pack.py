#!/usr/bin/env python3
"""Overlay mutually exclusive foreground objects. Preserve all instruction lines."""
from collections import defaultdict
from layout import require
BASE, LIMIT = 0x440, 0x1000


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
TAIL = ('_g_direct_mode_colors','_ak820_direct_stage','_direct_generation','_direct_id','_direct_at','_reactive_age', '_leader_suppressed')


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
