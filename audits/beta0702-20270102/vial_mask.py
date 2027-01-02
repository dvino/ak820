#!/usr/bin/env python3
"""One linked Vial mask lookup. Call check after authenticating the whole image.

Requires the same complete entries and dispatch targets used by mask_guards.
Does not prove interrupt/startup contracts, other readers, or dynamic pointer use.
"""

import re
import preserved
from linked import short, require

MODULE = "quantum/vial.asm"
MASK = bytes.fromhex("01 02 04 08 10 20 40 80")


def check(modules, symbols, code, entries, tables):
    index = preserved._index(modules)
    mod = modules[MODULE]
    refs = []
    for name, unit in modules.items():
        for i, line in enumerate(unit.source):
            text = line.split(";", 1)[0].strip()
            if re.search(r"(?<![\w$])_pin_to_pinmask(?![\w$])", text) and text not in (
                "_pin_to_pinmask:",
                ".globl _pin_to_pinmask",
            ):
                refs.append((name, i, text))
    require(
        len(refs) == 1
        and refs[0][0] == MODULE
        and re.fullmatch(r"mov\s+dptr\s*,\s*#_pin_to_pinmask", refs[0][2], re.I),
        "Unexpected pin mask source reference",
    )
    ref = mod.instructions[refs[0][1]]
    addr = symbols["_pin_to_pinmask"]
    require(bytes(code.get(addr + i, -1) for i in range(8)) == MASK, "Mask bytes changed")
    require(ref.data == bytes((0x90, addr >> 8, addr & 255)), "Wrong linked lookup base")
    # Anchor on the reference, not absolute PCs or assembly line numbers.
    rows = sorted((r for r in mod.instructions.values() if r.function == ref.function), key=lambda r: r.address)
    k = next(i for i, row in enumerate(rows) if row.address == ref.address)
    # 13 instructions immediately before MOV DPTR: high-byte test, low-byte guard,
    # three branches to primitive gate, fallback jump, primitive gate.
    window = rows[k - 13 : k + 2]
    require(len(window) == 15 and window[0].data[:2] == b"\xbf\x52", "Guard anchor changed")
    expected = [
        "bf52*",
        "ee",
        "247a",
        "2406",
        "40*",
        "24ba",
        "2406",
        "40*",
        "24da",
        "2406",
        "40*",
        "jump",
        "20*",
        "table",
        "93",
    ]
    for row, token in zip(window, expected, strict=True):
        require(
            row.area == "CSEG" and all(code.get(row.address + i) == b for i, b in enumerate(row.data)),
            "Instruction differs from image",
        )
        if token == "table":
            require(row.address == ref.address, "Wrong table instruction")
        elif token == "jump":
            require(row.opcode in ("ajmp", "ljmp"), "Fallback is not a jump")
        elif token.endswith("*"):
            require(row.data.hex().startswith(token[:-1]), "Changed guard opcode")
        else:
            require(row.data.hex() == token, "Changed guard instruction")
    require(all(a.address + len(a.data) == b.address for a, b in zip(window, window[1:])), "Noncontiguous guard")
    gate = window[12].address
    require(all(short.edge(window[i]) == gate for i in (4, 7, 10)), "Carry branch bypasses primitive gate")
    require(
        short.edge(window[0]) not in range(window[0].address, window[-1].address + 1),
        "High-byte mismatch enters guard",
    )
    require(
        short.edge(window[11]) not in range(window[0].address, window[-1].address + 1), "Fallback enters guard"
    )
    require(window[12].operand.startswith("_ak820_macro_primitive,"), "Wrong primitive flag")
    primitive_target = short.edge(window[12])
    require(
        primitive_target in index and index[primitive_target][2].data == b"\x22",
        "Primitive path does not immediately return",
    )
    begin, end = window[0].address, window[-1].address + len(window[-1].data)
    interior = set(range(begin + 1, end))
    computed = {pc for t in tables for pc, _ in t["targets"]}
    require(not (interior & (set(symbols.values()) | computed)), "Symbol or computed entry into guard")
    require(entries & interior == {gate}, "Unexpected direct entry into guard")
    for origin, (_, _, row) in index.items():
        target = short.edge(row)
        require(target not in interior or begin <= origin < end, "External edge into guard")
    for name, unit in modules.items():
        for (function, label), target in unit.labels.items():
            if target not in interior:
                continue
            pattern = re.compile(r"(?<![\w$])" + re.escape(label) + r"(?![\w$])")
            for i, line in enumerate(unit.source):
                text = line.split(";", 1)[0]
                if not pattern.search(text) or re.match(r"^\s*" + re.escape(label) + r"\s*:", text):
                    continue
                row = unit.instructions.get(i)
                require(
                    row is not None
                    and row.function == function
                    and begin <= row.address < end
                    and short.edge(row) == target,
                    "Address-taken or external guard label",
                )
    # Check every low byte using the exact immediates and carry semantics.
    admitted = {}
    for low in range(256):
        a = low
        for i in (2, 5, 8):
            a = (a + window[i].data[1]) & 255
            total = a + window[i + 1].data[1]
            a = total & 255
            if total > 255:
                admitted[low] = a
                break
    wanted = {base + i: i for base in (0x80, 0xC0, 0xE0) for i in range(6)}
    require(admitted == wanted, "Unexpected finite low-byte admission or index")
    return {r.address for r in window}, admitted
