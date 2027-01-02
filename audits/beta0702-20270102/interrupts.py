"""Conservative MOVX destinations on the complete three interrupt graphs.

Carry and input bytes are unconstrained. Branches take both directions.
No assumptions on R6, the current row, the raw command or the LED table
are needed for disjointness. Use the separate wrapper, register bank and
nested stack contracts from the same build.
"""

from collections import deque
from linked import require, short
from inventory import START, LIMIT

DPL, DPH, ACC, B = 0x82, 0x83, 0xE0, 0xF0
TRACKED = frozenset((*range(8), DPL, DPH, ACC, B, 0x44))
ALL = frozenset(range(256))


def update(incoming, data, pc):
    """Sets of allowed byte values. Absent register means all 256 values."""
    state = incoming.copy()
    op = data[0]

    def read(address):
        return incoming.get(address, ALL)

    def put(address, values=ALL):
        if address == 0x44:
            require(pc == 0x8C28, "Unexpected write to the EP0 address temporary")
        if address not in TRACKED:
            return
        if len(values) > 16:
            state.pop(address, None)
        else:
            state[address] = frozenset(values)

    def math(dst, lhs, rhs, carries=(0,)):
        if len(lhs) == 256 or len(rhs) == 256:
            put(dst)
        else:
            put(dst, {(x + y + c) & 255 for x in lhs for y in rhs for c in carries})

    if op == 0x90:
        put(DPH, {data[1]})
        put(DPL, {data[2]})
    elif op == 0xA3:
        math(DPL, read(DPL), (1,))
        math(DPH, read(DPH), {int(n == 255) for n in read(DPL)})
    elif op == 0x74:
        put(ACC, {data[1]})
    elif op == 0x75:
        put(data[1], {data[2]})
    elif 0x78 <= op <= 0x7F:
        put(op & 7, {data[1]})
    elif op == 0x85:
        put(data[2], read(data[1]))
    elif 0x88 <= op <= 0x8F:
        put(data[1], read(op & 7))
    elif 0xA8 <= op <= 0xAF:
        put(op & 7, read(data[1]))
    elif op == 0xE5:
        put(ACC, read(data[1]))
    elif 0xE8 <= op <= 0xEF:
        put(ACC, read(op & 7))
    elif op == 0xF5:
        put(data[1], read(ACC))
    elif 0xF8 <= op <= 0xFF:
        put(op & 7, read(ACC))
    elif op == 0xE4:
        put(ACC, {0})
    elif op in (0x04, 0x14):
        math(ACC, read(ACC), (1 if op == 0x04 else -1,))
    elif op in (0x05, 0x15):
        math(data[1], read(data[1]), (1 if op == 0x05 else -1,))
    elif 0x08 <= op <= 0x0F or 0xD8 <= op <= 0xDF:
        math(op & 7, read(op & 7), (1 if op < 0x10 else -1,))
    elif op in (0x24, 0x34, 0x25, 0x35) or 0x28 <= op <= 0x2F or 0x38 <= op <= 0x3F:
        arg = {data[1]} if op & 15 == 4 else read(data[1] if op & 15 == 5 else op & 7)
        math(ACC, read(ACC), arg, (0, 1) if op & 16 else (0,))
    elif op in (0x43, 0x53, 0x44, 0x54):
        dst = data[1] if op & 15 == 3 else ACC
        imm = data[-1]
        put(dst, {(v & imm if op & 16 else v | imm) for v in read(dst)})
    elif op in (0x42, 0x52, 0xD0):
        put(data[1])
    elif op in (0x10, 0x92, 0xD2, 0xC2):
        require(data[1] not in (0xD3, 0xD4), "Register bank change")
        if data[1] >= 128:
            put(data[1] & 0xF8)
    elif op == 0xA4:
        put(ACC)
        put(B)
    elif op in (0x23, 0x33, 0x45, 0x64, 0x83, 0x93, 0x94, 0x95, 0xE0, 0xF4) or (
        0x48 <= op <= 0x4F or 0x58 <= op <= 0x5F or 0x98 <= op <= 0x9F
    ):
        put(ACC)
    elif (
        op
        in (
            0,
            2,
            0x12,
            0x20,
            0x22,
            0x30,
            0x40,
            0x50,
            0x60,
            0x70,
            0x73,
            0x80,
            0xA2,
            0xB3,
            0xB4,
            0xB5,
            0xC0,
            0xC3,
            0xF0,
        )
        or 0xB8 <= op <= 0xBF
    ):
        pass
    else:
        raise ValueError(f"Unsupported interrupt instruction {data.hex()}")
    return state


def check_one(rows, switches, entry, reachable):
    states = {}
    todo = deque()

    def enter(pc, returns, values):
        require(len(returns) <= 3, "Unexpected interrupt call depth")
        # Keep distinct high bytes separate. In particular the 32 LED
        # delay reads inherit DPTR from the preceding publish routine.
        key = (pc, returns, values.get(DPH))
        if key in states:
            previous = states[key]
            joined = {}
            for addr in previous.keys() & values.keys():
                combined = previous[addr] | values[addr]
                if len(combined) <= 16:
                    joined[addr] = combined
            if previous == joined:
                return
            values = joined
        states[key] = values
        todo.append(key)

    enter(entry, (), {})
    addresses = {}
    while todo:
        key = todo.popleft()
        pc, returns, _ = key
        incoming = states[key]
        row = rows[pc]
        op = row.data[0]
        if op in (0xE0, 0xF0):
            hi = incoming.get(DPH, ALL)
            lo = incoming.get(DPL, ALL)
            require(len(hi) < 256, f"Unbounded DPH at {pc:04x}")
            possible = {h * 256 + l for h in hi for l in lo}
            require(possible.isdisjoint(range(START, LIMIT)), f"IRQ alias at {pc:04x}")
            addresses.setdefault(pc, set()).update(possible)
        state = update(incoming, row.data, pc)
        after = pc + len(row.data)
        target = short.edge(row)
        if op == 0x22:
            if returns:
                enter(returns[-1], returns[:-1], state)
        elif op == 0x12:
            enter(target, returns + (after,), state)
        elif op == 0x73:
            for dest in switches[pc]:
                enter(dest, returns, state)
        elif op in (2, 0x80):
            enter(target, returns, state)
        else:
            enter(after, returns, state)
            if target is not None:
                enter(target, returns, state)
    hit = {pc for pc, _, _ in states}
    require(not reachable - hit, "Missing IRQ PCs " + str(sorted(reachable - hit)))
    require(
        set(addresses) == {pc for pc in reachable if rows[pc].opcode == "movx"},
        "MOVX inventory differs from the stack proof",
    )
    return addresses, sorted(hit - reachable), len(states)


def intervals(values):
    result = []
    for value in sorted(values):
        if result and value == result[-1][1] + 1:
            result[-1][1] = value
        else:
            result.append([value, value])
    return result


def verify(rows, tables, symbols, roots):
    switches = {t["pc"]: [v for v, _ in t["targets"]] for t in tables}
    reports = {}
    for root, count in (("_ak820_timer_irq", 8), ("_USB_DeviceInterrupt", 157), ("_ak820_led_irq", 48)):
        reached = set(roots[root]["reachable"])
        addrs, extra, state_count = check_one(rows, switches, symbols[root], reached)
        require(len(addrs) == count, "Wrong IRQ memory instruction count")
        reports[root] = dict(
            movx_sites=count,
            states=state_count,
            stack_pcs=len(reached),
            expanded_dispatch_pcs=extra,
            addresses={pc: intervals(data) for pc, data in addrs.items()},
        )
    return reports
