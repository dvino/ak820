"""Conservative register propagation for inherited foreground MOVX sites.

This pass tracks sets of possible register values without modeling RAM. Calls with a nontrivial control
graph may return every register value. Unconditional straight-line leaves
are replayed at each call site. Both interrupt context and bank 0 contracts
are checked elsewhere in the same audit.
"""

from collections import deque
from linked import require, short

LO, HI, A, B, C = 0x82, 0x83, 0xE0, 0xF0, 256
REGISTERS = {*range(8), LO, HI, A, B, C}
ALL = frozenset(range(256))
BITS = frozenset((0, 1))
ONE = tuple(frozenset((v,)) for v in range(256))
JUMPS = ("sjmp", "ljmp", "ajmp")
CALLS = ("lcall", "acall")


def at(state, key):
    return state.get(key, BITS if key == C else ALL)


def put(state, key, values):
    if key not in REGISTERS:
        return
    if len(values) > (1 if key == C else 96):
        state.pop(key, None)
    else:
        require(bool(values), "Empty register set")
        state[key] = frozenset(values)


def transfer(before, d, code):
    state = before.copy()
    op = d[0]

    def read(key):
        return at(before, key)

    def write(key, values=ALL):
        require(key != 0xD0, "Unexpected explicit PSW write")
        put(state, key, values)

    def source():
        if op & 15 == 4:
            return ONE[d[1]]
        if op & 15 == 5:
            return read(d[1])
        return read(op & 7)

    def inc(dst, values, amount):
        write(dst, {(x + amount) & 255 for x in values} if values is not ALL else ALL)

    if op == 0x90:
        write(HI, ONE[d[1]])
        write(LO, ONE[d[2]])
    elif op == 0xA3:
        inc(LO, read(LO), 1)
        if 255 in read(LO):
            inc(HI, read(HI), 1)
            if len(read(LO)) > 1:
                write(HI, read(HI) | at(state, HI))
    elif op == 0x74:
        write(A, ONE[d[1]])
    elif op == 0x75:
        write(d[1], ONE[d[2]])
    elif 0x78 <= op <= 0x7F:
        write(op & 7, ONE[d[1]])
    elif op == 0x85:
        write(d[2], read(d[1]))
    elif 0x88 <= op <= 0x8F:
        write(d[1], read(op & 7))
    elif 0xA8 <= op <= 0xAF:
        write(op & 7, read(d[1]))
    elif op == 0xE5:
        write(A, read(d[1]))
    elif 0xE8 <= op <= 0xEF:
        write(A, read(op & 7))
    elif op == 0xF5:
        write(d[1], read(A))
    elif 0xF8 <= op <= 0xFF:
        write(op & 7, read(A))
    elif op == 0xE4:
        write(A, ONE[0])
    elif op in (0x04, 0x14):
        inc(A, read(A), 1 if op == 4 else -1)
    elif op in (0x05, 0x15, 0xD5):
        inc(d[1], read(d[1]), 1 if op == 5 else -1)
    elif 0x08 <= op <= 0x0F or 0x18 <= op <= 0x1F or 0xD8 <= op <= 0xDF:
        inc(op & 7, read(op & 7), 1 if op < 16 else -1)
    elif op >> 4 in (2, 3, 9) and op & 15 in (4, 5, *range(8, 16)):
        left, right = read(A), source()
        cs = ONE[0] if op < 0x30 else read(C)
        if op < 0x90:
            low = min(left) + min(right) + min(cs)
            high = max(left) + max(right) + max(cs)
            carry = ONE[1] if low > 255 else ONE[0] if high < 256 else BITS
        else:
            low = min(left) - max(right) - max(cs)
            high = max(left) - min(right) - min(cs)
            carry = ONE[1] if high < 0 else ONE[0] if low >= 0 else BITS
        sign = -1 if op >= 0x90 else 1
        write(C, carry)
        write(
            A,
            ALL
            if len(left) * len(right) > 2048
            else {(x + sign * (y + c)) & 255 for x in left for y in right for c in cs},
        )
    elif op >> 4 in (4, 5, 6) and op & 15 in (2, 3, 4, 5, *range(8, 16)):
        dst = d[1] if op & 15 in (2, 3) else A
        rhs = read(A) if op & 15 == 2 else ONE[d[2]] if op & 15 == 3 else source()
        lhs = read(dst)
        if len(lhs) * len(rhs) > 2048:
            write(dst)
        elif op < 0x50:
            write(dst, {x | y for x in lhs for y in rhs})
        elif op < 0x60:
            write(dst, {x & y for x in lhs for y in rhs})
        else:
            write(dst, {x ^ y for x in lhs for y in rhs})
    elif op == 0xD0:
        write(d[1])
    elif op in (0x10, 0x92, 0xB2, 0xD2, 0xC2):
        bit = d[1]
        require(bit not in (0xD3, 0xD4), "Register bank change")
        if bit == 0xD7:
            write(C, ONE[0] if op in (0x10, 0xC2) else ONE[1] if op == 0xD2 else BITS)
        elif bit >= 128 and bit & 248 in (A, B):
            write(bit & 248)
    elif op in (0x72, 0x82, 0xA0, 0xA2, 0xB0):
        write(C, BITS)
    elif op in (0xC3, 0xD3):
        write(C, ONE[int(op == 0xD3)])
    elif op == 0xB3:
        write(C, {1 - x for x in read(C)})
    elif op in (0x84, 0xA4):
        left, right = read(A), read(B)
        write(C, ONE[0])
        if len(left) * len(right) > 2048 or (op == 0x84 and 0 in right):
            write(A)
            write(B)
        elif op == 0xA4:
            values = {x * y for x in left for y in right}
            write(A, {v & 255 for v in values})
            write(B, {v >> 8 for v in values})
        else:
            write(A, {x // y for x in left for y in right})
            write(B, {x % y for x in left for y in right})
    elif op in (3, 0x13, 0x23, 0x33):
        reg = read(A)
        if op < 0x20:
            write(A, {x >> 1 | c << 7 for x in reg for c in (read(C) if op == 0x13 else ONE[x & 1])})
            if op == 0x13:
                write(C, {x & 1 for x in reg})
        else:
            write(A, {(x << 1 & 255) | c for x in reg for c in (read(C) if op == 0x33 else ONE[x >> 7])})
            if op == 0x33:
                write(C, {x >> 7 for x in reg})
    elif op == 0xF4:
        write(A, {x ^ 255 for x in read(A)})
    elif op == 0xC4:
        write(A, {(x >> 4) | ((x & 15) << 4) for x in read(A)})
    elif op == 0xC5 or 0xC8 <= op <= 0xCF:
        dst = d[1] if op == 0xC5 else op & 7
        write(A, read(dst))
        write(dst, read(A))
    elif op == 0x93 and len(read(HI)) * len(read(LO)) * len(read(A)) <= 4096:
        # Only immutable linked CODE is available for constant folding.
        addresses = {((h << 8) + l + a) & 65535 for h in read(HI) for l in read(LO) for a in read(A)}
        values = {code.get(p) if 0x28A0 <= p < 0x3000 or 0x3027 <= p < 0xD700 else None for p in addresses}
        write(A, ALL if None in values else values)
    elif op in (0xE0, 0x83, 0x93):
        write(A)
    elif op in (0xB4, 0xB5) or 0xB8 <= op <= 0xBF:
        write(C, BITS)
    elif op not in (0x00, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0xC0, 0xF0):
        raise ValueError(f"Unsupported instruction {d.hex()}")
    return state


def branches(incoming, d):
    """Taken and fall-through restrictions after applying the instruction."""
    op = d[0]
    state = incoming.copy()
    if op in (0x40, 0x50):
        key = C
        match = int(op == 0x40)
    elif op in (0x60, 0x70):
        key = A
        match = 0
    elif op == 0xD5 or 0xD8 <= op <= 0xDF:
        key = d[1] if op == 0xD5 else op & 7
        match = 0
    elif op == 0xB4 or 0xB8 <= op <= 0xBF:
        key = A if op == 0xB4 else op & 7
        match = d[1]
    else:
        require(op in (0x10, 0x20, 0x30, 0xB5), "Unknown conditional branch")
        return incoming, incoming
    yes = at(state, key) & ONE[match]
    no = at(state, key) - ONE[match]
    eq = state if yes else None
    neq = incoming.copy() if no else None
    if eq is not None:
        put(eq, key, yes)
    if neq is not None:
        put(neq, key, no)
    if op == 0xB4 or 0xB8 <= op <= 0xBF:
        if eq is not None:
            put(eq, C, ONE[0])
        if neq is not None:
            put(neq, C, {int(n < match) for n in no})
    if op in (0x40, 0x50, 0x60):
        return eq, neq
    return neq, eq


def propagation(rows, tables, code, entry):
    """A missing register admits any byte. An unknown call result clobbers all registers."""
    switches = {z["pc"]: [v for v, _ in z["targets"]] for z in tables}
    queue = deque()
    pending = set()
    states = {}

    def enter(pc, state):
        if state is None:
            return
        require(pc in rows, f"No instruction at {pc:04x}")
        if pc in states:
            previous = states[pc]
            joined = {}
            for k in previous.keys() & state.keys():
                put(joined, k, previous[k] | state[k])
            if previous == joined:
                return
            state = joined
        states[pc] = state
        if pc not in pending:
            queue.append(pc)
            pending.add(pc)

    def returned(target, values):
        # If any branch, nested call or non-returning transfer intervenes,
        # forget everything. No assumption about a C calling convention.
        for _ in range(24):
            row = rows[target]
            if row.opcode == "ret":
                return values
            if row.opcode in JUMPS:
                target = short.edge(row)
            elif row.opcode == "jmp" or short.edge(row) is not None:
                return {}
            else:
                values = transfer(values, row.data, code)
                target += len(row.data)
        return {}

    enter(entry, {})
    while queue:
        pc = queue.popleft()
        pending.remove(pc)
        ins = rows[pc]
        after = pc + len(ins.data)
        target = short.edge(ins)
        before = states[pc]
        if ins.opcode == "ret":
            continue
        if ins.opcode in CALLS:
            enter(target, before)
            enter(after, returned(target, before))
        elif ins.opcode in JUMPS:
            enter(target, before)
        elif ins.opcode == "jmp":
            for site in switches[pc]:
                enter(site, before)
        else:
            state = transfer(before, ins.data, code)
            if target is None:
                enter(after, state)
            else:
                taken, fall = branches(state, ins.data)
                enter(target, taken)
                enter(after, fall)
    return states


def bounds(rows, tables, code, entry, items):
    states = propagation(rows, tables, code, entry)
    possible = {}
    for pc in items:
        if pc not in states or HI not in states[pc]:
            continue
        state = states[pc]
        possible[pc] = {(h << 8) | l for h in state[HI] for l in at(state, LO)}
    return possible


def evidence(rows, tables, code, entry, roots, flow, edits, irq):
    """Report partial disjointness. An unknown DPTR is never an empty set."""
    from interrupts import intervals
    import zero_bounds
    import region_bounds

    require(
        irq["copy_zero_args_write_excluded"] == list(range(0x46B, 0x46F)),
        "Missing IRQ preservation of the zero count",
    )
    require(entry in roots["_main"]["reachable"] and rows[entry].function == "main", "Wrong foreground entry")
    require(
        all(0x28A0 <= pc < 0x3000 or 0x3027 <= pc < 0xD700 for pc in code), "Code image includes mutable bytes"
    )
    sites = set(flow["other_sites"]) - {int(s, 16) for s in edits}
    require(
        len(sites) == 312
        and sum(rows[pc].data == b"\xf0" for pc in sites) == 148
        and all(rows[pc].data in (b"\xe0", b"\xf0") for pc in sites),
        "Inherited MOVX inventory has changed",
    )
    possible = bounds(rows, tables, code, entry, sites)
    exact = zero_bounds.check(rows, tables, code, roots)
    require(
        set(exact) == {0x3722} and set(exact) <= sites and len(exact[0x3722]) == 170,
        "Unexpected zero-fill write site or coverage",
    )
    for pc, values in exact.items():
        require(pc not in possible or values <= possible[pc], "Inconsistent zero-fill bounds")
        possible[pc] = values
    protected = set(range(0xCDD, 0xD0A)) | {0x7E4, 0x7E5, 0xC78}
    regions = region_bounds.check(rows, tables, code, entry, irq, protected)
    require(regions.keys() <= sites and regions.keys().isdisjoint(exact), "Unexpected local write site")
    for pc, values in regions.items():
        require(pc not in possible or values & possible[pc], "Disagreeing foreground write bounds")
        possible[pc] = values & possible[pc] if pc in possible else values
    checks = {}
    for pc in sorted(sites):
        v = possible.get(pc)
        spans = None
        if v is not None:
            spans = intervals(v)
            require(
                v and {address for left, right in spans for address in range(left, right + 1)} == v,
                "Lost addresses during interval compression",
            )
        checks[f"{pc:04x}"] = dict(
            function=rows[pc].function,
            op=rows[pc].data.hex(),
            source="zero"
            if pc in exact
            else "region"
            if pc in regions
            else "registers"
            if v is not None
            else "unknown",
            disjoint=v is not None and v.isdisjoint(protected),
            spans=spans,
        )
    counts = dict(
        sites=len(sites),
        writes=sum(r["op"] == "f0" for r in checks.values()),
        protected=intervals(protected),
        bounded=len(possible),
        zero_destinations=len(exact[0x3722]),
        local_writes=len(regions),
        disjoint=sum(r["disjoint"] for r in checks.values()),
        disjoint_writes=sum(r["disjoint"] and r["op"] == "f0" for r in checks.values()),
    )
    counts["remaining"] = counts["sites"] - counts["disjoint"]
    counts["remaining_writes"] = counts["writes"] - counts["disjoint_writes"]
    return checks, counts
