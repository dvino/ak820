"""Check the peripheral configuration emitted in Main, without simulating silicon.

The CPU MOVX model is independent. This check pins the declared address map,
the initialization and reset sequences, and the instruction stream feeding
the LED peripheral. Whether hardware observes that map is an assumption.
"""

from hashlib import sha256

from ec_contract import DIRECT
from linked import QMK, require
from macro import bytes_at
from region_bounds import edges

HEADER = QMK / "lib/ch555/ch555.h"
HEADER_SHA = "d5ae2193f3fb4f92749bcde19b1216f752b05e1a4187f733efb202b7d02fa7b8"


def verify(rows, tables, code, roots, resources):
    require(sha256(HEADER.read_bytes()).hexdigest() == HEADER_SHA, "Changed peripheral declarations")
    links = tuple(edges(rows, tables))

    def block(start, instructions, callers):
        bytes_at(code, start, instructions)
        end = start + len(bytes.fromhex(instructions))
        incoming = {(p, dest) for p, dest in links if start <= dest < end and not start <= p < end}
        require(incoming == {(p, start) for p in callers}, f"Unexpected peripheral entry at {start:04x}")

    require(
        resources["absolute_xram"]
        == [
            {"start": 0x200, "reserved_end_exclusive": 0x400, "symbol": "_ak820_led_dma"},
            {"start": 0x400, "reserved_end_exclusive": 0x440, "symbol": "_ak820_flash_stage", "bytes": 64},
        ]
        and resources["xram"]["start"] == 0x440
        and resources["xram"]["end_inclusive"] == 0xFFB,
        "Peripheral or application XRAM placement changed",
    )
    paths = {
        "_main": {0x34B8, 0x34BB, 0x34D5, 0x85CE, 0x8FA2, 0x8FD9, 0x8FEB},
        "_ak820_led_irq": {0x34E3, 0x34EF, 0x34F2, 0x34F5, 0x34F8, 0x3560},
        "_USB_DeviceInterrupt": {0x85CE, 0x8966, 0x8EBF, 0x8EC6},
    }
    for name, pcs in paths.items():
        require(pcs <= set(roots[name]["reachable"]), "Missing peripheral path in " + name)

    # C7:C6 is the LED buffer pointer. These non-bit-addressable SFRs
    # are set to 0200 both at initialization and when the row wraps.
    refs = {
        pc: r.data.hex()
        for pc, r in rows.items()
        if r.data[0] in DIRECT and (r.data[1] in (0xC6, 0xC7) or (r.data[0] == 0x85 and r.data[2] in (0xC6, 0xC7)))
    }
    require(
        refs == {0x34B8: "75c702", 0x34BB: "75c600", 0x34EF: "75c702", 0x34F2: "75c600"},
        "Unexpected LED DMA pointer access",
    )
    block(
        0x3489,
        "90045f e4 f0 900460 f0 7580ff 75b0ff 7590ff 75a0ff 75c0ff f5c4 f596 f5c2 f594 f592 "
        "9021d1 04 f0 a3 7430 f0 a3 7450 f0 75c702 75c600 9021d8 e4 f0 75a7ff 75a6ff "
        "9021d1 74fd f0 75f103 43f740 d2ed",
        {0x3487},
    )
    block(0x34E3, "05a6 e5a6 540f fe 7009 75a610 75c702 75c600 1235cf 123560", set())
    # No MOVX store in this burst. Four groups of eight reads per row.
    burst = "d2ae d2d0 " + "00".join(["e0" * 8] * 4) + " c2ae"
    block(0x3560, burst, {0x34F8})
    frame = resources["absolute_xram"][0]
    led_base = code[0x34BA] << 8 | code[0x34BD]
    row_count = code[0x34E8] + 1
    reads = sum(r.data == b"\xe0" for pc, r in rows.items() if 0x3560 <= pc < 0x3589)
    require(
        led_base == frame["start"] and led_base + row_count * reads == frame["reserved_end_exclusive"],
        "Unexpected LED scan size",
    )

    # D0_EP_MOD = 01, EP1/2/3 responses = 12. Initialization, bus reset
    # and the control request all enter the same reset routine.
    block(0x85C9, "900752 e4 f0 90220c 04 f0 f582 7412 f0 a3 f0 a3 f0", {0x8966, 0x8EC6, 0x8FA2})
    block(0x8F99, "c2e9 90223c e4 f0 f53b 1285c9", {0x75DE})
    block(0x8EBF, "90223d e0 30e03e 1285c9", {0x8F95})
    block(0x8FD9, "902200 7402 f0 902237 747f f0 90223d 74ff f0 90223b 7407 f0 a3 7480 f0 d2e9", {0x8FD7})
    usb_pages = [[0x1000 + i * 256, 0x10FF + i * 256] for i in range(4)]
    require(
        resources["xram"]["end_inclusive"] < min(page[0] for page in usb_pages),
        "USB pages overlap application XRAM",
    )
    return dict(
        declarations_sha256=HEADER_SHA,
        led_pointer_accesses=refs,
        led_rows=row_count,
        led_reads_per_row=reads,
        led_buffer=[led_base, frame["reserved_end_exclusive"] - 1],
        device0_mode=1,
        device0_endpoints=[[0x1000 + n * 64, 0x103F + n * 64] for n in range(4)],
        declared_usb_pages=usb_pages,
        hardware_validated=False,
        assumptions=[
            "The LED engine consumes the indicated frame as a read source.",
            "The USB controller confines endpoint transfers to the declared pages.",
        ],
    )
