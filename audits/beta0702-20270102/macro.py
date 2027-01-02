"""Check the sole Vial macro entry, playback guard and nested SDCC frame."""

from collections import deque
from linked import require, short


def bytes_at(code, pc, expected):
    data = bytes.fromhex(expected)
    require(all(code.get(pc + i) == v for i, v in enumerate(data)), f"Unexpected code at {pc:04x}")


def check_entries(rows, tables, roots):
    # Local labels can be reached from inside a routine. External edges
    # must enter at the checked first instruction and from a known caller.
    callers = {
        "dynamic_keymap_macro_send": (0xAF5A, {0x48D0, 0x6A74, 0xBE5F}),
        "vial_keycode_tap": (0xCCCD, {0xB139}),
        "vial_keycode_down": (0xCCC5, {0xB14C, 0xCCD3}),
        "vial_keycode_up": (0xCCC9, {0xB15C, 0xCCF3}),
        "vial_keycode_event": (0xCB7A, {0xCCC7, 0xCCCB}),
        "ak820_vial_exchange": (0xCCA4, {0xCC9D, 0xCCA2}),
        "ak820_macro_osm": (0x72A1, {0xCC7B}),
        "ak820_macro_tt": (0x29BF, {0xCBF5}),
    }
    owners = {p: ins.function for p, ins in rows.items() if ins.function in callers}
    found = {name: set() for name in callers}
    require(
        all(target not in owners for table in tables for target, _ in table["targets"]),
        "A dispatch table enters macro playback",
    )
    require(
        all(not (owners.keys() & set(details["reachable"])) for key, details in roots.items() if key != "_main"),
        "Interrupt enters macro playback",
    )
    for pc, ins in rows.items():
        dest = short.edge(ins)
        if dest in owners and owners[dest] != ins.function:
            name = owners[dest]
            require(dest == callers[name][0], "Alternate entry in " + name)
            found[name].add(pc)
        if ins.opcode not in ("ret", "reti", "jmp", "ajmp", "ljmp", "sjmp"):
            fall = pc + len(ins.data)
            require(fall not in owners or owners[fall] == ins.function, "Unexpected macro fallthrough")
    require(found == {key: value[1] for key, value in callers.items()}, "Macro caller set changed")
    return sum(map(len, found.values()))


def check_sending(rows, code):
    # Before the first branch on entry, only the one-byte slot number is
    # stored. When playback is busy, the routine returns at af52.
    bytes_at(code, 0xAF5A, "e582 900cfe f0 900c78 e0 6001 22")
    bytes_at(code, 0xAFC9, "900c78 7401 f0 c24a c24b")
    bytes_at(code, 0xB168, "c24a 900c78 e4 f0 22")
    require(
        {pc for pc, ins in rows.items() if ins.data == bytes.fromhex("900c78")} == {0xAF60, 0xAFC9, 0xB16A},
        "Unexpected direct reference to the playback guard",
    )
    # Traverse the interpreter with calls returning to the next instruction.
    # Prove entry/set/clear order on every local branch, including cancellation.
    todo = deque([(0xAF5A, False)])
    seen = set()
    dispatch = set()
    while todo:
        pc, busy = todo.popleft()
        if (pc, busy) in seen:
            continue
        seen.add((pc, busy))
        ins = rows[pc]
        require(ins.function == "dynamic_keymap_macro_send", "Unexpected interpreter exit")
        if pc == 0xAFCE:
            require(not busy, "Playback guard set twice")
            busy = True
        if pc == 0xB16E:
            require(busy, "Playback guard cleared too early")
            busy = False
        if ins.opcode == "ret":
            require(not busy, "Playback guard left set")
            continue
        if pc in (0xB139, 0xB14C, 0xB15C):
            require(busy and ins.opcode == "lcall", "Unguarded synthetic event")
            dispatch.add(pc)
        require(ins.opcode not in ("jmp", "reti"), "Unexpected macro transfer")
        dest = short.edge(ins)
        if dest is not None and ins.opcode not in ("lcall", "acall"):
            todo.append((dest, busy))
        if ins.opcode not in ("ljmp", "ajmp", "sjmp"):
            todo.append((pc + len(ins.data), busy))
    require(dispatch == {0xB139, 0xB14C, 0xB15C} and len(seen) == 273, f"Incomplete macro paths {len(seen)}")
    return len(seen)


def writes(rows):
    """Check all direct writers of byte and bit flags in the authenticated link."""
    direct = {
        0x05,
        0x15,
        0x42,
        0x43,
        0x52,
        0x53,
        0x62,
        0x63,
        0x75,
        0x85,
        0x86,
        0x87,
        *range(0x88, 0x90),
        0xC5,
        0xD0,
        0xD5,
        0xF5,
    }
    changed = {9: set(), 0x4A: set(), 0x4B: set()}
    for pc, row in rows.items():
        b = row.data
        if b[0] in direct:
            require(b[2 if b[0] == 0x85 else 1] not in (0x21, 0x29), "Byte writer to macro flags")
        if b[0] in (0x10, 0x92, 0xB2, 0xD2, 0xC2) and b[1] in changed:
            changed[b[1]].add((pc, b[0]))
    require(
        changed[0x4B] == {(0xA338, 0xD2), (0xAFD1, 0xC2)}
        and changed[0x4A] == {(0xAFCF, 0xC2), (0xB05E, 0x92), (0xB12D, 0x92), (0xB163, 0xC2), (0xB168, 0xC2)},
        "Unknown cancellation or primitive edge writer",
    )
    require(
        {pc for pc, op in changed[9] if op != 0xC2} == {0x6CB6}
        and (0x6CB6, 0xD2) in changed[9]
        and (0x72A1, 0xC2) in changed[9],
        "Unknown TT series acquisition",
    )
    return set().union(*({p for p, _ in v} for v in changed.values()))


def paired(rows, tables, roots, code):
    from linked import digest
    from origins import entries
    import delay_proof

    flags = writes(rows)
    require(
        not any(flags.intersection(v["reachable"]) for k, v in roots.items() if k != "_main"),
        "Interrupt changes a playback flag",
    )
    # The opcode check sets primitive = (opcode != EXT_TAP). Every
    # primitive reaches the old event path or returns before scratch use.
    bytes_at(
        code,
        0xB123,
        "bf0503 d3 8001 c3 9252 b3 924a bf0510 12c761 c006 c005 12cccd d005 d006 8021 bf0610 12c761 c006 c005 12ccc5 d005 d006 800e 12c761 c006 c005 12ccc9 d005 d006 c24a 02afd3",
    )
    entries(rows, tables, 0xB123, 0xB163, set())
    bytes_at(code, 0xCC64, "bf5217 204a14 ee 54e0 b4a00e ee 540f 60ee 8c03 8e04 7ae0 0272a1")
    entries(rows, tables, 0xCC64, 0xCC7E, {(x, 0xCC64) for x in (0xCBDB, 0xCC2E, 0xCC33, 0xCC39)})
    bytes_at(code, 0x72A1, "c209 900f93 eb 6002 e4 f0 e582 026de7")
    bytes_at(code, 0x6C7A, "900a48 e0 6c f0 8c01 900f93 300929")
    # A TT hold has its own byte at a48. The ownership bit guards *all*
    # history reads: 6c85 skips directly to the new-press/release test
    # at 6cb1. A new series writes all seven bytes before returning.
    bytes_at(code, 0x6CB1, "eb 6019 7800 d209 900f93 ea f0 a3 e9 f0 a3 b86401 18 08 e8 f0 900f96 b17f 029ecd")
    delay = delay_proof.check(rows, tables, roots, code)
    # Explore both outcomes of every branch and follow callees as well
    # as return sites. There is no indirect transfer in this closure.
    todo = [0x72A1]
    hit = set()
    while todo:
        pc = todo.pop()
        if pc in hit:
            continue
        row = rows[pc]
        require(row.opcode not in ("jmp", "reti"), "Unexpected OSM transfer")
        hit.add(pc)
        dest = short.edge(row)
        if dest is not None:
            todo.append(dest)
        if row.opcode not in ("ret", "ajmp", "ljmp", "sjmp"):
            todo.append(pc + len(row.data))
    require(
        len(hit) == 2417
        and digest(sorted(hit)) == "ee27cabfebd92f60a9cee265faff16c812fb9aa6be677f4c159e88f8a06d1a77"
        and flags & hit == {0x72A1},
        "OSM path changes macro or history ownership",
    )
    require(
        not any(
            rows[pc].function
            in (
                "ak820_generated_tt",
                "ak820_generated_dispatch",
                "dynamic_keymap_macro_send",
                "vial_keycode_event",
                "action_exec",
            )
            for pc in hit
        ),
        "Foreground reentry during paired OSM",
    )
    require(
        {
            pc
            for pc in hit
            if rows[pc].data[0] == 0x90 and 0xF93 <= int.from_bytes(rows[pc].data[1:], "big") < 0xF9A
        }
        == {0x72A3},
        "Unexpected direct history reference",
    )
    return dict(paired_delay=delay, osm_reachable=len(hit), history_bytes=7, borrowed_bytes=5)


def check(rows, tables, roots, code):
    from gestures import interval

    count = check_entries(rows, tables, roots)
    interval(code, 0xAF5A, 0xB170, "6e41f8ec4cf1ae3b800ff04a9802de6d2628f75a2498cbca7322670ebaba9d6a")
    interval(code, 0xCB7A, 0xCCA4, "8a2181894b1065d90e5dc7a4130c968177c1ac4ff55fd6aa6408ee7a8a57bd8a")
    interval(code, 0xCCA4, 0xCCF5, "d2eb44aba0a405354f5db0a3e4baa5272118aaf96e677c012c26eb640bb1832c")
    instructions = check_sending(rows, code)
    # Clear-cancel is confined to the accepted entry. A nested call
    # encountering busy returns before it can touch the flag or frame.
    bytes_at(code, 0xA338, "d24b 22")
    bytes_at(code, 0xAFDE, "5003 304b03 02b168")
    bytes_at(code, 0xCC59, "1250f5 e582 7003 029de0 22")
    bytes_at(code, 0x60A5, "af83 e582 22")
    bytes_at(code, 0xCB7A, "1260a5 fe ef 24e0 24d0 4008 7f00 ee 24fe 4001 22 900cdb 129561 ef 24e0 402d")
    for value in range(65536):
        in_range = (((value >> 8) - 0x20) & 255) + 0xD0 < 256
        require(in_range == (0x2000 <= value <= 0x4FFF), "Dual-role high byte")
    bytes_at(code, 0xCCC5, "7c01 617a 7c00 617a")
    # R4 holds the edge, written before reading the clock. The helper
    # stores the two bytes of the timestamp and leaves DPTR at the high byte.
    bytes_at(
        code,
        0xCC7E,
        "900ce2 ec f0 900cdd 74f0 f0 a3 f0 127311 b136 430601 900cdf 129561 a3 7401 f0 91a4 129853 81a4",
    )
    bytes_at(code, 0xCD36, "ae82 af83 22")
    bytes_at(code, 0x9561, "ee 025a4e")
    bytes_at(code, 0x5A4E, "f0 ef a3 f0 22")
    bytes_at(code, 0xCCA4, "7c36 7ddd 7e0f 75830a 8c82 e0 ff 75830c 8d82 e0 cf f0 75830a 8c82 ef f0 0c 0d dee6 22")
    edges = {
        (pc, dest) for pc, ins in rows.items() if (dest := short.edge(ins)) is not None and 0xCC7E <= dest < 0xCCC5
    }
    require(
        edges
        == {
            (0xCC64, 0xCC7E),
            (0xCC67, 0xCC7E),
            (0xCC6D, 0xCC7E),
            (0xCC9D, 0xCCA4),
            (0xCCA2, 0xCCA4),
            (0xCCC2, 0xCCAA),
        }
        and rows[0xCC9F].operand == "_action_exec",
        "Frame exchange bypass",
    )
    require(
        {
            pc
            for pc, row in rows.items()
            if row.data[0] == 0x90 and 0xCDD <= int.from_bytes(row.data[1:], "big") < 0xCEC
        }
        == {0xCC7E, 0xCC83, 0xCC93},
        "Unknown immediate frame pointer",
    )
    pairs = [(0xA36 + i, 0xCDD + i) for i in range(15)]
    require(
        len({v for pair in pairs for v in pair}) == 30 and pairs[-1] == (0xA44, 0xCEB),
        "Frame spans or adjacency changed",
    )
    return dict(
        incoming_edges=count,
        interpreter_states=instructions,
        range_checks=65536,
        saved_pairs=pairs,
        event_bytes=6,
        record_bytes=9,
        **paired(rows, tables, roots, code),
    )
