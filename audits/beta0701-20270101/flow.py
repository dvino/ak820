#!/usr/bin/env python3
"""Check direct accesses and byte initialization on the linked 8051 control graph."""
from collections import defaultdict, deque
from layout import short, IMAGE, require, load_json, BASE, LIMIT


def bounded_loops(code):
    """The five literal-pointer loops that otherwise grow into a pool slot.

    Check their exact counter setup, step and back edge against the reviewed
    parent. The settings cursor advances with R6 starting at 32 and subtracts
    two per pair before the remaining-byte fill. Mouse clear counts 19 writes.
    RGB stops at the low byte of base+82. The modifier mask doubles from 1
    to zero in eight shifts, starting from either of two adjacent arrays.
    Direct rejects zero and counts >8 before the sole call, with stride 3.
    The returned limit is the greatest DPTR at the last branch test.
    """
    loops = [
        (0x5ac8, '7e2090e6ad7023bf1b00501e0fc082c08390d55aef93d083d08260ebeff0a3e4f0a31e1eee600280de2274fff0a3defc22', 0x5af6, 0xe6cd),
        (0x7c14, '90e5f97f13e4f0a3dffc', 0x7c1c, 0xe60c),
        (0x7c9e, '90e61be0c395f05001e4f0a3e582b46df2', 0x7cac, 0xe66d),
        (0xa110, '90e83e30f10390e8467d007e01ef5e600de020f005600d14800104f08001e06003ed4efda3ee2efe70e3', 0xa138, 0xe84e),
        (0xcf11, '8582f090e6b58003a3a3a3e0245f500374a0f0d5f0f2', 0xcf24, 0xe6ca),
        (0xd03d, '90e6b1e0ff90e6b2e0fe601dee24f7401890ecb4e0fdc39f400fee2ffcc3ef9d40027d52c3ed9c500712cd7675820122ef12cda224b5fce434ebfdee12cda2fb8e8212cf11', None, None)]
    for start,raw,_,_ in loops:
        require(all(code[start+i]==v for i,v in enumerate(bytes.fromhex(raw))), 'Loop contract changed')
    return {pc:end for _,_,pc,end in loops if pc is not None}


def direct(data):
    """Bit 0 for DPL, bit 1 for DPH. Return reads and full replacements."""
    op = data[0]
    def half(d):
        return {0x82:1,0x83:2}.get(d,0)
    if op in (0x73,0x93,0xa3):
        return 3, 0
    if op==0x85:
        return half(data[1]),half(data[2])
    if op in (0x75,0x86,0x87,0xd0,0xf5) or 0x88<=op<=0x8f:
        return 0,half(data[1])
    if (op in (0x05,0x15,0x25,0x35,0x42,0x43,0x45,0x52,0x53,0x55,0x62,0x63,0x65,
               0x95,0xa6,0xa7,0xb5,0xc0,0xc5,0xd5,0xe5) or 0xa8<=op<=0xaf):
        return half(data[1]),0
    return 0,0

def model(parent, proof):
    code = short.ihx_bytes(parent/IMAGE)
    units = short.modules(parent/'dce',code)
    rows = {r.address:r for u in units.values() for r in u.instructions.values()}
    switches = {t['pc']:[v for v,_ in t['targets']] for t in proof['dispatch']}
    objects = {o['address']:o for o in proof['objects']}
    pooled = {a+j:a for a,o in objects.items() if not o['exclude'] and a in proof['plan']['offsets']
              for j in range(o['size'])}
    live = set(load_json(parent/'runtime-stack.json')['roots']['_main']['reachable'])
    main = short.code_symbols((parent/IMAGE).with_suffix('.map'))['_main']
    # For MOV DPTR literals, preserve the exact incoming DPTR across helpers, calls and returns.
    # -1 is unrelated or computed. Retain all XSEG immediates so that a
    # pointer walk can enter a neighboring temporary.
    first = (main,-1)
    bits = {a:1<<i for i,a in enumerate(sorted(pooled))}
    full = (1<<len(bits))-1
    aliases = defaultdict(int)
    target = {}
    for a in bits:
        obj = objects[pooled[a]]
        target[a] = obj['after'] + a-pooled[a]
        aliases[target[a]] |= bits[a]
    # Each context summarizes its effect as gen | (input & keep).
    # At joins intersect both masks. Storing one logical byte kills
    # every other logical byte backed by the same physical cell.
    states, returned = {}, {}
    continuations, outputs, access, indirect = [defaultdict(set) for _ in range(4)]
    edges = defaultdict(set)
    callee_at = {}
    todo = deque()
    def enter(node, gen=0, keep=full):
        old = states.get(node, (full,full))
        val = (gen & old[0], keep & old[1])
        if node not in states or val != old:
            states[node] = val
            todo.append(node)
    def resume(site, child, value):
        ctx,pc,_ = site
        gen, keep = states[site]
        made, left = returned[child,value]
        enter((ctx,pc+len(rows[pc].data),value), made | (gen & left), made | (keep & left))
    bounds = bounded_loops(code)
    limited = set()
    cross = set()
    enter((first,main,-1))
    while todo:
        node = todo.popleft()
        ctx,pc,dp = node
        gen,keep = states[node]
        ins = rows[pc]
        op = ins.data[0]
        dest = short.edge(ins)
        fall = pc + len(ins.data)
        if op == 0x22:
            old = returned.get((ctx,dp),(full,full))
            new = (gen & old[0],keep & old[1])
            if (ctx,dp) not in returned or new!=old:
                returned[ctx,dp] = new
                outputs[ctx].add(dp)
                for site in continuations[ctx]:
                    resume(site,ctx,dp)
            continue
        if ins.opcode in ('acall','lcall'):
            callee = (dest,dp)
            callee_at[node]=callee
            enter((callee,dest,dp))
            continuations[callee].add(node)
            for value in outputs[callee]:
                resume(node,callee,value)
            continue
        if op==0x90:
            value = int.from_bytes(ins.data[1:],'big')
            dp = value if BASE<=value<LIMIT else -1
        elif dp>=0 and dp not in bits and (op==0xa3 or ins.data==b'\x15\x82'):
            address = dp+1 if op==0xa3 else (dp&0xff00)|((dp-1)&255)
            if address in bits:
                # The last mouse iteration increments one byte past the
                # array, then exits to a fresh MOV DPTR without a MOVX.
                require((pc,address)==(0x7c1b,0xe60c), f'Foreign pointer entered overlay {pc:x}')
                cross.add((pc,dp,address))
            dp=address if BASE<=address<LIMIT else -1
        elif dp in bits and (op==0xa3 or ins.data==b'\x15\x82'):
            address = dp+1 if op==0xa3 else (dp&0xff00)|((dp-1)&255)
            relocated = target[dp]+1 if op==0xa3 else (target[dp]&0xff00)|((target[dp]-1)&255)
            require(target.get(address)==relocated, f'Invalid pointer step {pc:x} {dp:x}')
            dp = address
        elif op in (0xe0,0xf0):
            require(dp>=-1, f'Mixed address at {pc:x}')
            access[pc].add(dp)
            if op==0xf0 and dp in bits:
                keep = (keep & ~aliases[target[dp]]) | bits[dp]
                gen = (gen & ~aliases[target[dp]]) | bits[dp]
        elif dp>=0 and dp not in bits:
            r,w = direct(ins.data)
            if w or op in (0x05,0x15,0x42,0x43,0x52,0x53,0x62,0x63,0xc5,0xd5) and r:
                dp=-1
        elif dp!=-1:
            # Track even one surviving half of a pointer. A use other
            # than a certified MOVX or adjacent-byte step is not allowed.
            taint = 3 if dp in bits else -dp-1
            r, w = direct(ins.data)
            if r & taint:
                indirect[pc].add(dp)
            if w & taint:
                dp = -1-(taint & ~w)
        if ins.opcode == 'jmp':
            branch = switches[pc]
        elif ins.opcode in ('sjmp','ljmp','ajmp'):
            branch = [dest]
        else:
            branch = [fall] if dest is None else [fall,dest]
        if pc in bounds and dp>=bounds[pc]:
            require(dp==bounds[pc], 'Loop overrun')
            limited.add(pc)
            branch=[fall]
        for nxt in branch:
            edges[node].add((ctx,nxt,dp))
            enter((ctx,nxt,dp),gen,keep)
    require(limited==bounds.keys() and cross=={(0x7c1b,0xe60b,0xe60c)}, 'Incomplete loop coverage')
    hit = {pc for _,pc,_ in states}
    require(live-hit == {0xbf8b,0xbf82} and all(rows[pc].opcode in ('ajmp','ljmp') and
            rows[pc].operand=='_ak820_tailshare_00026' for pc in live-hit), 'Missing live instructions')
    require(not indirect, f'Escaped pool address {list(indirect)[:8]}')
    # Reads not supplied by an earlier definite write require a caller
    # input. Propagate each such demand to every matching call site.
    need = defaultdict(int)
    failed = defaultdict(int)
    for (ctx,pc,dp),(gen,keep) in states.items():
        if rows[pc].data[0]==0xe0 and dp in bits:
            missing = bits[dp] & ~gen
            need[ctx] |= missing
            failed[pc] |= missing & ~keep
    todo = deque(need)
    while todo:
        child = todo.popleft()
        for site in continuations[child]:
            ctx,pc,dp = site
            gen,keep=states[site]
            missing = need[child] & ~gen
            failed[pc] |= missing & ~keep
            if missing & ~need[ctx]:
                need[ctx] |= missing
                todo.append(ctx)
    def expand(mask):
        return [a for a in sorted(bits) if bits[a]&mask]
    require(not need[first] and not any(failed.values()),
            'Uninitialized or overwritten bytes '+str(expand(need[first])[:24])+
            ' at '+str([(hex(p),expand(m)[:4]) for p,m in failed.items() if m][:6]))
    require(set(pooled)<=set.union(*access.values()),'Unobserved slot')
    # Backward liveness. A return can feed every compatible caller. A
    # call needs all inputs plus any later values it may leave untouched.
    prev = defaultdict(list)
    uses, define = {}, {}
    for node in states:
        ctx,pc,dp = node
        ins = rows[pc]
        op = ins.data[0]
        if op==0x22:
            for site in continuations[ctx]:
                p = (site[0], site[1]+len(rows[site[1]].data), dp)
                prev[p].append((node,full))
        elif node in callee_at:
            child = callee_at[node]
            uses[node] = need[child]
            for val in outputs[child]:
                p = (ctx,pc+len(ins.data),val)
                prev[p].append((node,full ^ returned[child,val][0]))
        else:
            if dp in bits:
                if op==0xe0:
                    uses[node] = bits[dp]
                if op==0xf0:
                    define[node] = dp
            for succ in edges[node]:
                prev[succ].append((node,full))
    before = defaultdict(int, uses)
    q = deque(uses)
    forbidden = defaultdict(int)
    while q:
        node = q.popleft()
        for prior,mask in prev[node]:
            val = before[node] & mask
            if prior in define:
                a = define[prior]
                val &= ~bits[a]
                forbidden[a] |= val
            if val & ~before[prior]:
                before[prior] |= val
                q.append(prior)
    conflicts = {a:set() for a in bits}
    for a in bits:
        for b in expand(forbidden[a]):
            conflicts[a].add(b)
            conflicts[b].add(a)
    return conflicts, dict(loops=bounds, one_past=sorted(cross),context_states=len(states), instructions=len(hit), soft_reset_returns=sorted(live-hit),
              extra_pcs=sorted(hit-live), call_contexts=len(continuations), pool_bytes=len(bits),
              read_sites={pc:sorted(values & bits.keys()) for pc,values in access.items()
                          if rows[pc].data[0]==0xe0 and values & bits.keys()},
              write_sites={pc:sorted(values & bits.keys()) for pc,values in access.items()
                           if rows[pc].data[0]==0xf0 and values & bits.keys()},
              conflicts=sum(map(len,conflicts.values()))//2, main_requires=expand(need[first]),
              failed=[(pc,expand(m)) for pc,m in failed.items() if m])
