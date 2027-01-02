"""Image-specific pointer origins for the replacement assembly.

The caller supplies the authenticated listing, decoded switches and physical
LED slots. These checks complement the path-sensitive direct-address model.
"""

from linked import require, short
from inventory import unchanged_lines
from macro import bytes_at
import ak820_main_asm as assembly


def edited_sites(build, units, proof):
    indirect = set(proof["other_sites"])
    result = {}
    for name in assembly.MODULES:
        index = unchanged_lines(
            name, (build / "compact-output" / name).read_bytes(), (build / "shortcalls-input" / name).read_bytes()
        )
        original = set(index.values())
        for line, row in units[name].instructions.items():
            if row.address in indirect and line not in original:
                result[row.address] = (name, line + 1, row.function)
    require(len(result) == 45, "Changed computed MOVX inventory")
    return result


def entries(rows, tables, lo, end, allowed):
    outside = {
        (p, dest)
        for p, r in rows.items()
        if (dest := short.edge(r)) is not None and lo <= dest < end and not lo <= p < end
    }
    require(
        outside == set(allowed) and all(not lo <= dest < end for t in tables for dest, _ in t["targets"]),
        f"Unknown entry into {lo:04x}..{end - 1:04x}",
    )


def overrides(rows, tables, code):
    # Only an override entry (kind 1) reaches this validator. Check every
    # transfer to the common accessors, including both Vial commands.
    callers = {
        0xD42C: {0xA949},
        0xA926: {0xAA24, 0xAA6D},
        0xA9B0: {0xAAEA, 0xAB02, 0xAB1A, 0xAB32},
        0xAA49: {0xAAF6, 0xAB0E, 0xAB26, 0xAB3E},
        0xAB28: {0x450D, 0xCB1A},
        0xAB34: {0xCB2F},
        0x44DE: {0xACA4, 0xC7F9, 0xCB3F},
    }
    for target, expected in callers.items():
        require(
            {pc for pc, r in rows.items() if short.edge(r) == target} == expected
            and all(target != p for t in tables for p, _ in t["targets"]),
            f"Changed row caller at {target:x}",
        )
    (dispatch,) = [t for t in tables if t["pc"] == 0xCA54]
    require({0xCB0A, 0xCB21} <= {p for p, _ in dispatch["targets"]}, "Missing Vial override action")
    # Reload row at 06e0 and the two packet positions at raw+1 and raw+4.
    bytes_at(code, 0x44F4, "f0 1250f5 e582 6041 900ced 74e0 f0 7406 12c741 c007 c006 c005 12ab28")
    bytes_at(
        code,
        0xCB0A,
        "12c715 c007 123712 d007 900ced 12c724 12ab28 12c730 22 12c766 900ced 74ab f0 7409 12c741 12ab34",
    )
    bytes_at(code, 0xC724, "74a8 f0 7409 a3 f0 e4 a3 02984a")
    bytes_at(code, 0xAB28, "af82 900ced 111f 758201 21b0")
    bytes_at(code, 0xAB34, "af82 900ced 112f 758201 4149")
    bytes_at(code, 0xA9BA, "bf0800")
    bytes_at(code, 0xAA53, "bf0800")
    bytes_at(code, 0xA941, "bf010c 900cfe 1148 12d42c 9250 0196")
    bytes_at(
        code,
        0xD42C,
        "e0 600c 24fc 2441 5006 24f6 24ed 4017 a3 e0 7013 a3 e0 fd a3 e0 24e0 400a cd 245b 24a1 4015 bdf002 c3 22 2404 600c 245b 24e2 5006 24f6 24e5 40ee e582 2406 f582 5002 0583 e0 a2e6 b3",
    )
    entries(rows, tables, 0xD42C, 0xD472, {(0xA949, 0xD42C)})
    return {
        pc: {base + offset for base in (0x06E0, 0x09A8, 0x09AB)}
        for pc, offset in [(0xD42C, 0), (0xD43C, 1), (0xD440, 2), (0xD443, 3), (0xD46E, 9)]
    }


def lighting(rows, tables, code, slots):
    # The indicator's second byte is selected by INC DPL at low byte 1c.
    bytes_at(code, 0x43D5, "c2ed 90031c ef f0 0582 f0 ed 4e 6002 74ff 90033c f0 90033f ed f0 90033d ee f0")
    entries(rows, tables, 0x43D5, 0x43F3, {(0x43D1, 0x43D5)})
    # Every active layer refresh visits six counters from 0a4a.
    bytes_at(code, 0x9EE2, "7d4a 740a d137 7d06 7e01 e0 6003 ee 4207 a3 ee 25e0 fe ddf3")
    bytes_at(code, 0x9E37, "fe 0260d3 025a38")
    bytes_at(code, 0x60D3, "8d82 8e83 22")
    entries(rows, tables, 0x9EE2, 0x9EF9, set())
    # End = min((led_index+8) mod 256,82). Compare before dereferencing.
    # End and the saved Direct pointer occupy typed temporaries in flow.model.
    bytes_at(
        code,
        0x7FF0,
        "af2e 7408 2f ff 900ced f0 ef 24ad 5004 00 7452 f0 900ced e0 ff c3 e52e 9f 4002 21c8 303641 e52e 12cd60 2400 fe 740e 35f0 ff 900cef 129561 900cee 7401 127d64 91f2 900cef 12a83e 900985 124eae 7401 124ec0 900984 124eae 129647 900986 e0 129e3b f0 21c4",
    )
    bytes_at(code, 0x81C4, "052e 0103")
    bytes_at(code, 0xCD60, "75f003 a4 22")
    bytes_at(code, 0x4EAE, "e0 8c82 8d83 f0 22")
    bytes_at(code, 0x4EC0, "2e fc e4 3f fd 22")
    bytes_at(code, 0x9647, "7402 2e fe e4 3f ff 22")
    bytes_at(code, 0x5A38, "8e82 8f83 22")
    bytes_at(
        code,
        0x8054,
        "e533 7006 e4 fa fb fc 21bf 54f8 607e fd ae32 9028a0 e52e 93 23 2440 fb e4 fa 34dc fc 301a0e eb 54c0 fa 90073c e0 03 03 6a 24d7 fa ed 25e0 fd 5028 ec b50212 eb 543f 24fc f582 e4 3406 f583 e0 ff a3 e0 800a 8b82 8c83 e4 93 ff 7401 93 bf001c 600d b4010f 1c ed 70ce",
    )
    entries(rows, tables, 0x7FF0, 0x80B7, {(0x7F2B, 0x7FF0), (0x81C6, 0x8003)})
    indices = {n for first in range(256) for n in range(first, min((first + 8) & 255, 82))}
    require(
        indices == set(range(82))
        and list(slots) == [code[0x28A0 + i] for i in range(82)]
        and all(0 <= slot < 128 for slot in slots),
        "Unexpected LED table or index",
    )
    low = {0x06FC + ((2 * slot + 0x40) & 63) for slot in slots}
    require(all((n & 1) == 0 and n + 1 < 0x073C for n in low), "Cross-page cached action")
    return {
        0x43DE: {0x31D},
        0x9EEC: set(range(0xA4A, 0xA50)),
        0x8051: {0xE00 + 3 * i + 2 for i in indices},
        0x809B: low,
        0x809E: {x + 1 for x in low},
    }


def mode_table(rows, tables, code):
    """The list and both VialRGB conversions read the same seven pairs."""
    entries(rows, tables, 0xD0A4, 0xD0D6, {(0xD258, 0xD0A4)})
    entries(rows, tables, 0xD0D6, 0xD0FE, {(0xD10F, 0xD0D6), (0xD129, 0xD0DA)})
    bytes_at(
        code,
        0xD0A4,
        "12cd42 fc 9009a9 74ff 7e1e f0 a3 defc ec 701f 7d02 7e02 90d683 ee 93 fc c3 ef 9c 500b ed 12cd2c ec f0 a3 e4 f0 0d 0d 0e 0e be0ee5 22",
    )
    bytes_at(
        code,
        0xD0D6,
        "7d0d 8002 7d0c e583 701a ae82 90d683 ed 93 b5060a ed 6401 93 f582 758300 22 1d 1d ed 30e7eb 900000 22",
    )
    bytes_at(code, 0xCD42, "9009a9 e0 ff a3 e0 22")
    bytes_at(code, 0xCD2C, "24a7 f582 e4 3409 f583 22")
    data = bytes(code[0xD683 + i] for i in range(14))
    pairs = ((0, 0), (1, 5), (2, 1), (6, 2), (13, 3), (14, 4), (31, 6))
    require(tuple(zip(data[::2], data[1::2])) == pairs, "Changed VialRGB mapping")
    # High bytes other than zero bypass both the list and lookup.
    for direction in (0, 1):
        wanted = {pair[direction]: pair[direction ^ 1] for pair in pairs}
        for low in range(256):
            index = 12 + direction
            while not index & 128 and data[index] != low:
                index = (index - 2) & 255
            reply = 0 if index & 128 else data[index ^ 1]
            require(reply == wanted.get(low, 0), "Non-inverse mode conversion")
    cells = set()
    for threshold in range(256):
        out = 2
        reply = []
        for i in range(2, 14, 2):
            if threshold >= data[i]:
                continue
            cells.add(0x9A7 + out)
            out += 2
            reply.append(data[i])
        require(out <= 14 and reply == [v for v, _ in pairs if v > threshold], "Unexpected mode list")
    require(cells == set(range(0x9A9, 0x9B5, 2)), "VialRGB output exceeds reply")
    return {0xD0CA: cells, 0xD0CD: {n + 1 for n in cells}}
