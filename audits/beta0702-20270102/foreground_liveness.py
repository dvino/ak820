#!/usr/bin/env python3
"""Check direct accesses and byte initialization on the linked 8051 control graph."""

from collections import defaultdict, deque
from linked import require, short
from inventory import DEAD
from loops import bounded_loops, validate_external_preconditions

BASE, LIMIT = 0, 0x1000


def direct(data):
    """Bit 0 for DPL, bit 1 for DPH. Return reads and full replacements."""
    op = data[0]

    def half(d):
        return {0x82: 1, 0x83: 2}.get(d, 0)

    if op in (0x73, 0x93, 0xA3):
        return 3, 0
    if op == 0x85:
        return half(data[1]), half(data[2])
    if op in (0x75, 0x86, 0x87, 0xD0, 0xF5) or 0x88 <= op <= 0x8F:
        return 0, half(data[1])
    if (
        op
        in (
            0x05,
            0x15,
            0x25,
            0x35,
            0x42,
            0x43,
            0x45,
            0x52,
            0x53,
            0x55,
            0x62,
            0x63,
            0x65,
            0x95,
            0xA6,
            0xA7,
            0xB5,
            0xC0,
            0xC5,
            0xD5,
            0xE5,
        )
        or 0xA8 <= op <= 0xAF
    ):
        return half(data[1]), 0
    return 0, 0


def check_placement(conflicts, target):
    """Treat the conflict graph and physical allocation as separate inputs."""
    require(conflicts.keys() == target.keys(), "Partial temporary allocation")
    for address, peers in conflicts.items():
        require(
            address not in peers and all(address in conflicts.get(b, ()) for b in peers),
            "Invalid or asymmetric conflict graph",
        )
    collisions = [(a, b) for a, items in conflicts.items() for b in items if a < b and target[a] == target[b]]
    require(not collisions, "Live bytes share a cell: " + str(collisions[:8]))
    return len(collisions)


def model(main, rows, code, tables, roots, objects, typed, steps):
    switches = {t["pc"]: [v for v, _ in t["targets"]] for t in tables}
    objects = {o["address"]: o for o in objects.values()}
    pooled = {a + j: a for a, o in objects.items() for j in range(o["size"])}
    live = set(roots["_main"]["reachable"])
    # For MOV DPTR literals, preserve the exact incoming DPTR across helpers, calls and returns.
    # -1 is unrelated or computed. Retain all XSEG immediates so that a
    # pointer walk can enter a neighboring temporary.
    first = (main, -1)
    bits = {a: 1 << i for i, a in enumerate(sorted(pooled))}
    full = (1 << len(bits)) - 1
    aliases = defaultdict(int)
    target = {}
    for a in bits:
        obj = objects[pooled[a]]
        target[a] = obj["after"] + a - pooled[a]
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
        old = states.get(node, (full, full))
        val = (gen & old[0], keep & old[1])
        if node not in states or val != old:
            states[node] = val
            todo.append(node)

    def resume(site, child, value):
        ctx, pc, _ = site
        gen, keep = states[site]
        made, left = returned[child, value]
        enter((ctx, pc + len(rows[pc].data), value), made | (gen & left), made | (keep & left))

    bounds = bounded_loops(code)
    guards = validate_external_preconditions(code, rows.values(), tables, short.edge)
    limited = set()
    used = set()
    incoming = defaultdict(set)
    enter((first, main, -1))
    while todo:
        node = todo.popleft()
        ctx, pc, dp = node
        gen, keep = states[node]
        ins = rows[pc]
        op = ins.data[0]
        dest = short.edge(ins)
        fall = pc + len(ins.data)
        if op == 0x22:
            old = returned.get((ctx, dp), (full, full))
            new = (gen & old[0], keep & old[1])
            if (ctx, dp) not in returned or new != old:
                returned[ctx, dp] = new
                outputs[ctx].add(dp)
                for site in continuations[ctx]:
                    resume(site, ctx, dp)
            continue
        if ins.opcode in ("acall", "lcall"):
            callee = (dest, dp)
            callee_at[node] = callee
            enter((callee, dest, dp))
            continuations[callee].add(node)
            for value in outputs[callee]:
                resume(node, callee, value)
            continue
        if pc in steps:
            incoming[pc].add(dp)
        if op == 0 and pc in steps:
            new = steps[pc]
            used.add(pc)
            require(target.get(dp, dp) == target[new], f"Unexpected NOP {pc:x} {dp:x}")
            dp = new
        elif op == 0x90:
            value = int.from_bytes(ins.data[1:], "big")
            if value in aliases:
                require(pc in typed and target[typed[pc]] == value, f"Untyped MOV DPTR to pooled byte {pc:x}")
                dp = typed[pc]
                used.add(pc)
            else:
                require(pc not in typed, f"Unexpected logical byte {pc:x}")
                dp = value if BASE <= value < LIMIT else -1
        elif dp >= 0 and dp not in bits and (op == 0xA3 or ins.data == b"\x15\x82"):
            address = dp + 1 if op == 0xA3 else (dp & 0xFF00) | ((dp - 1) & 255)
            require(address not in aliases, f"Foreign pointer entered overlay {pc:x} at {address:x}")
            dp = address if BASE <= address < LIMIT else -1
        elif dp in bits and (op == 0xA3 or ins.data == b"\x15\x82"):
            address = dp + 1 if op == 0xA3 else (dp & 0xFF00) | ((dp - 1) & 255)
            relocated = target[dp] + 1 if op == 0xA3 else (target[dp] & 0xFF00) | ((target[dp] - 1) & 255)
            if pc in steps:
                address = steps[pc]
                used.add(pc)
            elif pooled.get(address) != pooled[dp]:
                raise ValueError(
                    f"Unidentified step at {pc:x} from {objects[pooled[dp]]['symbol']} + {dp - pooled[dp]} to {relocated:x}"
                )
            require(target.get(address) == relocated, f"Invalid pointer step {pc:x} {dp:x}")
            dp = address
        elif op in (0xE0, 0xF0):
            require(dp >= -1, f"Mixed address at {pc:x}")
            access[pc].add(dp)
            if op == 0xF0 and dp in bits:
                keep = (keep & ~aliases[target[dp]]) | bits[dp]
                gen = (gen & ~aliases[target[dp]]) | bits[dp]
        elif dp >= 0 and dp not in bits:
            r, w = direct(ins.data)
            if w or op in (0x05, 0x15, 0x42, 0x43, 0x52, 0x53, 0x62, 0x63, 0xC5, 0xD5) and r:
                dp = -1
        elif dp != -1:
            # Track even one surviving half of a pointer. A use other
            # than a certified MOVX or adjacent-byte step is not allowed.
            taint = 3 if dp in bits else -dp - 1
            r, w = direct(ins.data)
            if r & taint:
                indirect[pc].add(dp)
            if w & taint:
                dp = -1 - (taint & ~w)
        if ins.opcode == "jmp":
            branch = switches[pc]
        elif ins.opcode in ("sjmp", "ljmp", "ajmp"):
            branch = [dest]
        else:
            branch = [fall] if dest is None else [fall, dest]
        if pc in bounds and dp >= bounds[pc]:
            require(dp == bounds[pc], "Loop overrun")
            limited.add(pc)
            branch = [fall]
        for nxt in branch:
            edges[node].add((ctx, nxt, dp))
            enter((ctx, nxt, dp), gen, keep)
    require(limited == bounds.keys(), "Incomplete loop coverage")
    hit = {pc for _, pc, _ in states}
    # The stack checker folds both Vial register-dispatch sequences into
    # their table jumps. It also explores the continuation of two resets.
    extras = {pc for pc in rows if 0xC84F <= pc <= 0xC861 or 0xCA42 <= pc <= 0xCA54} - {0xC853, 0xCA46}
    require(len(extras) == 24 and hit - live == extras, "Unexplained extra foreground PCs")
    require(
        live - hit == {0xBF15, 0xBF1C}
        and all(
            rows[pc - 2].operand == "_soft_reset_keyboard"
            and rows[pc - 2].opcode == "acall"
            and rows[pc].opcode == "ajmp"
            for pc in live - hit
        ),
        "Wrong non-returning reset sites",
    )
    require(used == set(typed) | set(steps), "Missing typed loads: " + str((set(typed) | set(steps)) - used))
    other = {pc: sorted(values - bits.keys()) for pc, values in incoming.items() if values - bits.keys()}
    # The retained legacy fill entry has no reachable caller in main.
    require(not other and not ({0x36B2, 0x36B4} & hit), f"Unexpected step inputs: {other}")
    require(not indirect, f"Escaped pool address {list(indirect)[:8]}")
    # Reads not supplied by an earlier definite write require a caller
    # input. Propagate each such demand to every matching call site.
    need = defaultdict(int)
    failed = defaultdict(int)
    for (ctx, pc, dp), (gen, keep) in states.items():
        if rows[pc].data[0] == 0xE0 and dp in bits:
            missing = bits[dp] & ~gen
            need[ctx] |= missing
            failed[pc] |= missing & ~keep
    todo = deque(need)
    while todo:
        child = todo.popleft()
        for site in continuations[child]:
            ctx, pc, dp = site
            gen, keep = states[site]
            missing = need[child] & ~gen
            failed[pc] |= missing & ~keep
            if missing & ~need[ctx]:
                need[ctx] |= missing
                todo.append(ctx)

    def expand(mask):
        return [a for a in sorted(bits) if bits[a] & mask]

    require(
        not need[first] and not any(failed.values()),
        "Read before definition or across an aliasing store: "
        + str([(hex(p), expand(m)[:4]) for p, m in failed.items() if m][:6]),
    )
    unseen = set(pooled) - set.union(*access.values())
    dead = {(objects[pooled[a]]["symbol"], a - pooled[a]) for a in unseen}
    require(dead == DEAD, "Changed unused byte set: " + str(dead ^ DEAD))
    # Backward liveness. A return can feed every compatible caller. A
    # call needs all inputs plus any later values it may leave untouched.
    prev = defaultdict(list)
    uses, define = {}, {}
    for node in states:
        ctx, pc, dp = node
        ins = rows[pc]
        op = ins.data[0]
        if op == 0x22:
            for site in continuations[ctx]:
                p = (site[0], site[1] + len(rows[site[1]].data), dp)
                prev[p].append((node, full))
        elif node in callee_at:
            child = callee_at[node]
            uses[node] = need[child]
            for val in outputs[child]:
                p = (ctx, pc + len(ins.data), val)
                prev[p].append((node, full ^ returned[child, val][0]))
        else:
            if dp in bits:
                if op == 0xE0:
                    uses[node] = bits[dp]
                if op == 0xF0:
                    define[node] = dp
            for succ in edges[node]:
                prev[succ].append((node, full))
    before = defaultdict(int, uses)
    q = deque(uses)
    forbidden = defaultdict(int)
    while q:
        node = q.popleft()
        for prior, mask in prev[node]:
            val = before[node] & mask
            if prior in define:
                a = define[prior]
                val &= ~bits[a]
                forbidden[a] |= val
            if val & ~before[prior]:
                before[prior] |= val
                q.append(prior)
    conflicts = {a: set() for a in bits}
    for a in bits:
        for b in expand(forbidden[a]):
            conflicts[a].add(b)
            conflicts[b].add(a)
    collision_count = check_placement(conflicts, target)
    raw = {
        a: dict(
            logical=objects[pooled[a]]["symbol"],
            offset=a - pooled[a],
            target=target[a],
            conflicts=sorted(conflicts[a]),
        )
        for a in bits
    }
    other_sites = sorted(pc for pc, values in access.items() if -1 in values)
    return raw, dict(
        loops=bounds,
        guards=guards,
        context_states=len(states),
        instructions=len(hit),
        soft_reset_returns=sorted(live - hit),
        dispatch_pcs=sorted(hit - live),
        call_contexts=len(continuations),
        pool_bytes=len(bits),
        read_sites={
            pc: sorted(values & bits.keys())
            for pc, values in access.items()
            if rows[pc].data[0] == 0xE0 and values & bits.keys()
        },
        write_sites={
            pc: sorted(values & bits.keys())
            for pc, values in access.items()
            if rows[pc].data[0] == 0xF0 and values & bits.keys()
        },
        conflicts=sum(map(len, conflicts.values())) // 2,
        main_requires=expand(need[first]),
        overwritten=[],
        dead=sorted(dead),
        alias_collisions=collision_count,
        escaped_pointers=len(indirect),
        other_sites=other_sites,
        other_step_pointers=other,
        step_inputs={pc: sorted(v) for pc, v in incoming.items()},
    )
