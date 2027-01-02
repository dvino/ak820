"""Linked-image certificate for ak820_zero_bytes.

Requires the separately verified IRQ contract excluding XDATA 046e and the
8051 interrupt ABI preserving the interrupted registers. See README.md.
"""

from linked import require, short
from macro import bytes_at

CALLS = {
    0x7690: (0x906, 8),
    0x769F: (0x90E, 32),
    0x7D9A: (0xEFE, 82),
    0x7E2F: (0x971, 8),
    0x97BA: (0xFB2, 30),
    0xCA87: (0x9A8, 10),
    0xCAB3: (0x9A8, 10),
    0xCB0F: (0x9A8, 10),
    0xCB50: (0x9A8, 6),
}


def region(rows, tables, lo, end, edges=(), dispatch=()):
    incoming = {
        (p, d) for p, r in rows.items() if (d := short.edge(r)) is not None and lo <= d < end and not lo <= p < end
    }
    targets = {(t["pc"], d) for t in tables for d, _ in t["targets"] if lo <= d < end}
    require(incoming == set(edges) and targets == set(dispatch), f"Changed entry {lo:04x}")
    # Sequential entry is allowed only at the first instruction.
    for p, r in rows.items():
        if r.opcode not in ("ret", "reti", "jmp", "ajmp", "ljmp", "sjmp"):
            q = p + len(r.data)
            require(not (lo < q < end and not lo <= p < end), f"Fallthrough into {lo:04x}")


def check(rows, tables, code, roots):
    """Return the write-site bounds, conditional on README.md IRQ contract."""
    require(
        all(all(code.get(pc + i) == b for i, b in enumerate(row.data)) for pc, row in rows.items()),
        "Rows and image disagree",
    )
    require(
        set(roots) == {"_main", "_ak820_timer_irq", "_USB_DeviceInterrupt", "_ak820_led_irq"},
        "Changed interrupt roots",
    )
    bytes_at(code, 0x3712, "aa82 ab83 90046e e0 600a fc 8a82 8b83 e4 f0 a3 dcfc 22")
    region(rows, tables, 0x3712, 0x3727, [(p, 0x3712) for p in CALLS])
    for lo, end, raw, edges, dispatch in (
        (0x7687, 0x7693, "90046e 7408 f0 900906 123712", (), ()),
        (0x7696, 0x76A2, "90046e 7420 f0 90090e 123712", (), ()),
        (
            0x7D91,
            0x7D9D,
            "90046e 7452 f0 900efe 123712",
            [(p, 0x7D91) for p in (0x7E8F, 0x8280, 0x82C6, 0x82CE, 0x82E0, 0x82FC)],
            (),
        ),
        (0x7E26, 0x7E32, "90046e 7408 f0 900971 123712", [(0x7E7D, 0x7E26)], ()),
        (
            0x97AC,
            0x97BD,
            "d153 900a30 d147 90046e 741e d14f 023712",
            [(p, 0x97AC) for p in (0x9DE8, 0x9E1C, 0xA443)],
            (),
        ),
        (0x9DE5, 0x9DEB, "900fb0 1297ac", [(0x9DE3, 0x9DE5)], ()),
        (0x9E19, 0x9E1F, "900fb0 1297ac", (), ()),
        (0xA440, 0xA446, "900fb0 1297ac", (), ()),
        (
            0xC715,
            0xC724,
            "9009aa e0 ff 90046e 740a f0 9009a8 22",
            [(p, 0xC715) for p in (0xCA82, 0xCAAE, 0xCB0A)],
            (),
        ),
        (0xCA82, 0xCA8A, "12c715 c007 123712", (), [(0xCA54, 0xCA82)]),
        (0xCAAE, 0xCAB6, "12c715 c007 123712", (), [(0xCA54, 0xCAAE)]),
        (0xCB0A, 0xCB12, "12c715 c007 123712", (), [(0xCA54, 0xCB0A)]),
        (0xCB42, 0xCB53, "12c766 90046e 7406 f0 9009a8 c007 123712", (), [(0xCA54, 0xCB42)]),
    ):
        bytes_at(code, lo, raw)
        region(rows, tables, lo, end, edges, dispatch)
    # The report pointer is captured in R6:R7, advanced by two with carry;
    # the last helper stores the count and restores that pointer to DPTR.
    for pc, raw in (
        (0x9653, "ae82 af83 ef 22"),
        (0x9647, "7402 2e fe e4 3f ff 22"),
        (0x964F, "f0 025a38"),
        (0x5A38, "8e82 8f83 22"),
        (0xC766, "9009aa e0 ff 22"),
    ):
        bytes_at(code, pc, raw)
    require(
        all(not ({0x3712, 0x3722} & set(v["reachable"])) for k, v in roots.items() if k != "_main"),
        "IRQ reaches zero helper",
    )
    protected = set(range(0xCDD, 0xD0A)) | {0x7E4, 0x7E5, 0xC78, 0x46E}
    out = set()
    for base, length in CALLS.values():
        require(0 < length <= 255 and base + length <= 0x10000, "Invalid span")
        span = set(range(base, base + length))
        require(not span & protected, "Zero span aliases protected XDATA")
        out.update(span)
    return {0x3722: out}
