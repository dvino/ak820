"""Relate the IRQ byte bounds to the exact foreground allocations."""

from itertools import permutations
from linked import require, short
from macro import bytes_at
from usb_bounds import check as usb_bounds


def nesting(report, stack):
    sizes = {"timer": 19, "usb": 22, "led": 19}
    orders = {p: sum(sizes[n] for n in p) for length in (1, 2, 3) for p in permutations(sizes, length)}
    actual = {tuple(row["irq_order"]): row["stack_bound"] for row in report["ordered_nests"]}
    require(
        report["pass"]
        and report["initial_sp"] == 0x4F
        and report["stack_capacity"] == stack["stack_capacity"] == 176
        and report["wrapper_bytes_on_stack"] == 17
        and report["irq_bounds"] == sizes
        and actual == orders
        and len(report["ordered_nests"]) == 15
        and report["all_distinct_source_irq_bound"] == stack["irq_bound"] == max(actual.values()) == 60,
        "IRQ nesting or wrapper contract changed",
    )
    contracts = report["emitted_contracts"]
    owner = {"module": "protocol/ch555/usb_ak820.rst", "area": "DSEG", "address": 67, "size": 2}
    require(
        contracts["compiler_register_bank"] == 0
        and [
            r
            for r in contracts["nonoverlay_allocations"]
            if r["area"] == "DSEG" and r["address"] <= 0x44 < r["address"] + r["size"]
        ]
        == [owner],
        "USB temporary or register bank changed",
    )
    return len(actual)


def direct_bounds(rows, tables, code, slots):
    # The ISR masks the physical row to four bits. The publisher rotates
    # it three places and visits all eight slots of that row. The LED map
    # must be the exact inverse of the forward map in the same image.
    bytes_at(code, 0x34E3, "05a6 e5a6 540f fe 7009 75a610 75c702 75c600 1235cf")
    bytes_at(
        code,
        0x35CF,
        "900f9a e0 b40306 ee 7048 7404 f0 b40442 ee 23 23 23 fd 7f08 90d487 ed 93 20e730 fa 23 2a 2400 f582 e4 340e f583 e0 fa a3 e0 fb a3 e0 fc ed 23 25e0 f582 e4 3402 f583 ea 4b 4c 6002 74ff f0 a3 ea f0 a3 eb f0 a3 ec f0 0d dfc5 22",
    )

    def in_region(pc):
        return 0x34E3 <= pc < 0x34F8 or 0x35CF <= pc < 0x3622

    edges = {(p, dest) for p, ins in rows.items() if (dest := short.edge(ins)) is not None and in_region(dest)}
    require(
        edges
        == {
            (0x34EA, 0x34F5),
            (0x34F5, 0x35CF),
            (0x35D3, 0x35DC),
            (0x35D7, 0x3621),
            (0x35DC, 0x3621),
            (0x35EB, 0x361E),
            (0x3610, 0x3614),
            (0x361F, 0x35E6),
        }
        and all(not in_region(pc) for t in tables for pc, _ in t["targets"]),
        "Unexpected Direct publication entry",
    )
    require(len(slots) == len(set(slots)) == 82, "Expected one slot per LED")
    indices = set()
    dma = set()
    for row in range(16):
        for slot in range(row * 8, row * 8 + 8):
            idx = code[0xD487 + slot]
            if slot not in slots:
                require(idx == 255, "Unexpected non-key slot")
                continue
            require(idx == slots.index(slot) and idx * 3 + 2 < 246, "Direct palette index changed")
            indices.add(idx)
            dma.update(range(0x200 + 4 * slot, 0x204 + 4 * slot))
    require(
        indices == set(range(82))
        and len(dma) == 328
        and max(dma) <= 0x3FF
        and not dma.intersection((*range(0x31C, 0x320), *range(0x33C, 0x340))),
        "Direct scan touches indicator or non-DMA data",
    )
    # R5 holds the slot (0..127). RL then ADD A,ACC plus carry into
    # DPH forms 0x200 + 4*slot. Three INC DPTRs advance within one cell.
    writes = {pc: (0x200 + i, 0x3FC + i) for i, pc in enumerate((0x3614, 0x3617, 0x361A, 0x361D))}
    return {0x35FA: (0xE00, 0xEF3), 0x35FD: (0xE01, 0xEF4), 0x3600: (0xE02, 0xEF5), **writes}


def verify(rows, tables, code, slots, irq, stack, reports):
    count = nesting(irq, stack)
    # A branch-free control_setup window holds DPH = 0x10 in the high
    # byte of its own two-byte DSEG slot. The next store is to EP0.
    bytes_at(code, 0x8C24, "7410 2400 f544 8900 7b00 74c0 28 f8 e4 3b fb 8882 7410 2b f583 e0 854382 854483 f0")
    require(reports["_USB_DeviceInterrupt"]["addresses"][0x8C43] == [[0x1000, 0x10FF]], "Unexpected EP0 range")
    tight = {**usb_bounds(rows, tables, code), **direct_bounds(rows, tables, code, slots)}
    protected = (
        set(range(0xCDD, 0xD0A))
        | set(range(0xA36, 0xA45))
        | set(range(0xF60, 0xF9A))
        | {0xC78, 0xF9B, 0xF9C, 0x7E4, 0x7E5}
    )
    # Arguments to the byte copy (source, count) and zero (count) helpers.
    immutable_args = set(range(0x46B, 0x46F))
    refined = {}
    state_writes = set()
    sites = 0
    for report in reports.values():
        for pc, intervals in report["addresses"].items():
            values = {v for a, b in intervals for v in range(a, b + 1)}
            if pc in tight:
                lo, hi = tight[pc]
                bound = set(range(lo, hi + 1))
                require(bound <= values, "Invalid IRQ refinement")
                values = bound
                refined[pc] = (lo, hi)
            require(values and not values.intersection(protected), f"IRQ alias at {pc:04x}")
            if rows[pc].data == b"\xf0":
                require(values.isdisjoint(immutable_args), f"IRQ overwrites byte routine arguments at {pc:04x}")
            if rows[pc].data == b"\xf0" and 0xF9A in values:
                require(values == {0xF9A}, "Ambiguous Direct state store")
                state_writes.add(pc)
            sites += 1
    require(
        sites == 213 and refined == tight and state_writes == {0x3507, 0x35DB},
        "Changed interrupt access inventory",
    )
    return dict(
        ordered_nests=count,
        analyzed_movx=sites,
        refined=refined,
        direct_state_writes=sorted(state_writes),
        protected_bytes=len(protected),
        scratch_write_excluded=sorted(protected.intersection(range(0xCED, 0xD0A))),
        copy_zero_args_write_excluded=sorted(immutable_args),
    )
