"""Esc/Caps session storage and the linked key resolver. Offline only."""

from linked import require, short
from gestures import interval
from origins import entries
from macro import bytes_at

# 8051 instructions with bit, direct-byte or indirect IRAM operands.
BIT = {0x10, 0x20, 0x30, 0x72, 0x82, 0x92, 0xA0, 0xA2, 0xB0, 0xB2, 0xC2, 0xD2}
DIRECT = {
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
    0x75,
    0x85,
    0x86,
    0x87,
    *range(0x88, 0x90),
    0x95,
    0xA6,
    0xA7,
    *range(0xA8, 0xB0),
    0xB5,
    0xC0,
    0xC5,
    0xD0,
    0xD5,
    0xE5,
    0xF5,
}
INDIRECT = {base + i for base in range(6, 256, 16) for i in (0, 1)}
WRITER, READER, FLAG = 0xA233, 0x9E9C, 0x4D


def ownership(rows, tables, code, roots, boot, safety):
    """The register-bank and bounded startup proofs are separate prerequisites."""
    require(
        boot["crt_initial_sp"] == 0x4F
        and safety["stack_bound"] == 169
        and safety["stack_capacity"] == 176
        and 0x4F + safety["stack_bound"] <= 255,
        "Stack reaches flags",
    )
    reachable = set(boot["reachable"]).union(*(v["reachable"] for v in roots.values()))
    refs = {}
    for pc, row in rows.items():
        d = row.data
        if d[0] in DIRECT:
            # MOV direct,direct has both source and destination bytes.
            require(
                d[1] != 0x20 + FLAG // 8 and (d[0] != 0x85 or d[2] != 0x20 + FLAG // 8),
                "Whole-byte access to the Esc/Caps flag",
            )
        if d[0] in INDIRECT:
            require(pc not in reachable, "Unbounded indirect IRAM access")
        if d[0] in BIT and d[1] == FLAG:
            refs[pc] = d.hex()
    require(refs == {WRITER: "924d", READER: "304dfc"}, "Extra or missing bit access")
    require(
        set(refs) <= set(roots["_main"]["reachable"])
        and not set(refs) & set(boot["reachable"])
        and all(not set(refs) & set(v["reachable"]) for k, v in roots.items() if k != "_main"),
        "Esc/Caps reference belongs to startup or IRQ",
    )
    # The unlisted CRT loop clears addresses ff..01 before settings apply.
    bytes_at(code, 0x30AE, "e4 78ff f6 d8fd")
    require({0x30AE, 0x30AF, 0x30B1, 0x30B2} <= set(boot["reachable"]), "Missing startup clear")
    bytes_at(code, 0xA495, "af82 bfa800 b3 e4 33 fe ef")
    # Loading the high byte writes the mirror from ACC.3. Commands 1e and
    # 1f are inactive. 20..22 act on mask 8 of the high byte.
    entries(rows, tables, 0xA221, 0xA264, {(0x576D, 0xA221), (0xA213, 0xA221)})
    entries(rows, tables, 0xA1B8, 0xA21C, {(0x707F, 0xA1B8), (0xBDCF, 0xA1B8)})
    interval(code, 0xA221, 0xA264, "ea94507efef34b2c5730ea88d78bc100d0c1323a27f57ce6a48297345b7bfa5c")
    interval(code, 0xA1B8, 0xA21C, "2b78ad4e1b275f2719535353deea5cd6b8bbe9a27d19b9b4f9ef626147b65611")
    bytes_at(code, 0xA221, "c007 8582f0 af83 900c69 e5f0 f0 a3 ef f0 a2e3 924d")
    bytes_at(code, 0xD636, "0000 0000 0805 0804 0806")
    # One caller only. Reload R6 and R7 from returned DPTR unconditionally.
    entries(rows, tables, 0x9E45, 0x9EB0, {(0xA0CD, 0x9E45)})
    entries(rows, tables, 0xA0CA, 0xA0D3, set())
    bytes_at(code, 0xA0CA, "129e3b 129e45 12cd36")
    bytes_at(code, 0x9E3B, "025a38")
    bytes_at(code, 0x5A38, "8e82 8f83 22")
    bytes_at(code, 0xCD36, "ae82 af83 22")
    interval(code, 0x9E45, 0x9EB0, "15a0837d14b9ac931d71adac78de1346f538be54823d9291c4bb1fd3112bfd0d")
    require(
        short.edge(rows[0xA0CD]) == 0x9E45 and short.edge(rows[0xA0D0]) == 0xCD36,
        "Key cache no longer receives the result",
    )
    return {f"{pc:04x}": v for pc, v in refs.items()}


def resolve(code, key, flags, enabled, coverage):
    """Run exactly the instruction subset used by the linked resolver."""
    lo, hi = key & 255, key >> 8
    pc = 0x9E45

    def branch(addr, delta):
        return addr + delta - (256 if delta > 127 else 0)

    for count in range(1, 48):
        assert 0x9E45 <= pc < 0x9EB0
        coverage.add(pc)
        op = code[pc]
        pc += 1
        if op == 0xE5:
            reg = code[pc]
            pc += 1
            assert reg in (0x82, 0x83)
            a = lo if reg == 0x82 else hi
        elif op == 0xFF:
            r7 = a
        elif op == 0x24:
            a += code[pc]
            pc += 1
            carry = a > 255
            a &= 255
        elif op in (0x40, 0x60, 0x80):
            if op == 0x80 or (carry if op == 0x40 else a == 0):
                pc = branch(pc + 1, code[pc])
            else:
                pc += 1
        elif op == 0xAE:
            assert code[pc] == 0x82
            pc += 1
            r6 = lo
        elif op == 0x90:
            hi = code[pc]
            lo = code[pc + 1]
            pc += 2
        elif op == 0xE0:
            assert (hi, lo) == (0x0C, 0x69)
            a = flags
        elif op == 0x8F:
            assert code[pc] == 0x83
            pc += 1
            hi = r7
        elif op == 0x8E:
            assert code[pc] == 0x82
            pc += 1
            lo = r6
        elif op == 0x54:
            a &= code[pc]
            pc += 1
        elif op == 0xF5:
            assert code[pc] == 0xF0
            pc += 1
            b = a
        elif op == 0xB4:
            n = code[pc]
            delta = code[pc + 1]
            pc += 2
            carry = a < n
            if a != n:
                pc = branch(pc, delta)
        elif op == 0x30:
            bit = code[pc]
            delta = code[pc + 1]
            pc += 2
            assert bit in (FLAG, 0xF0, 0xF5, 0xF6)
            if not (enabled if bit == FLAG else b & (1 << (bit - 0xF0))):
                pc = branch(pc, delta)
        elif op == 0x75:
            assert code[pc] == 0x82
            lo = code[pc + 1]
            pc += 2
        elif op == 0x22:
            return (hi << 8) | lo, count
        else:
            raise AssertionError(f"Unexpected resolver opcode {op:02x}")
    raise AssertionError("Resolver bound exceeded")


def reference(key, flags, enabled):
    if key >= 0x5000:
        return key
    k = key & 255
    if k in (0x39, 0x82):
        if flags & 3:
            k = 0xE0
        elif enabled:
            k = 0x29
    elif k == 0xE0 and flags & 1:
        k = 0x39
    elif k == 0x35 and flags & 0x20:
        k = 0x29
    elif k == 0x29:
        if flags & 0x20:
            k = 0x35
        elif enabled:
            k = 0x39
    elif k in (0x31, 0x2A) and flags & 0x40:
        k ^= 0x31 ^ 0x2A
    return key & 0xFF00 | k


def check(rows, tables, code, roots, boot, safety):
    require(__debug__, "Resolver model requires Python assertions")
    refs = ownership(rows, tables, code, roots, boot, safety)
    # The sole low-byte load is immediately masked with 63. Check each
    # distinct input to the remaining code, including all 16-bit prefixes.
    bytes_at(code, 0x9E51, "e0 8f83 8e82 5463")
    coverage = set()
    maximum = 0
    cases = 0
    for flags in sorted({i & 0x63 for i in range(256)}):
        for enabled in (False, True):
            for key in range(65536):
                actual, n = resolve(code, key, flags, enabled, coverage)
                require(actual == reference(key, flags, enabled), "Magic key differs")
                cases += 1
                maximum = max(n, maximum)
    require(coverage == {p for p in rows if 0x9E45 <= p < 0x9EB0}, "Incomplete resolver coverage")
    return dict(cases=cases, max_instructions=maximum, bit=FLAG, bit_references=refs, covered=len(coverage))
