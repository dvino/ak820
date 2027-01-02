"""Exact-image certificate for the foreground portion of a Vial tap delay.

Inputs must come from linked.py's load().  This certificate
is conditional on the separate IRQ and stack contracts described in README.md.
"""

from hashlib import sha256
import json

RANGES = {
    0xCCD3: "91c5d006d0071259cd125527ec4d600d9000011283fa1cbcff011d80ef129e3b81c9",
    0x59CD: "90076102553b",
    0x553B: "12601422",
    0x6014: "e0f5f0a3e0f58385f08222",
    0x5527: "ac82ad8322",
    0x83B6: "c007c006af83e582900d03f0efa3f0900d03e0fea3e0ffee4f601d05a105a105a105a105a105a105a11ebeff011f900d03eef0efa3f080df900d03e4f0a3f0d006d00722c007c006af83e582900d03f0efa3f0900d03e0fea3e0ffee4f60159003e81283b61ebeff011f900d03eef0efa3f080e7900d03e4f0a3f0d006d00722",
    0x9E3B: "025a38",
    0x5A38: "8e828f8322",
}
ROWS_SHA = "58efce23452564f6e0739dbb7af0794138b65066302f944ee654512805c49f10"
ROOTS_SHA = "58f6dacf37e1d73dd82a92f57600f6d5870afaf4509685011bcac8d463e7b43f"
TABLES_SHA = "fa201fb82b8dfbddd2635eab32c57abf0aad63ea223e5430ace68b10916b0253"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value, *, sorted_keys=False):
    return sha256(json.dumps(value, separators=(",", ":"), sort_keys=sorted_keys).encode()).hexdigest()


def check(rows, tables, roots, code):
    require(digest(roots, sorted_keys=True) == ROOTS_SHA, "Stack roots changed")
    require(digest(tables, sorted_keys=True) == TABLES_SHA, "Dispatch inventory changed")
    covered = set()
    for start, expected in RANGES.items():
        data = bytes.fromhex(expected)
        for offset, byte in enumerate(data):
            require(code.get(start + offset) == byte, f"Code changed at {start + offset:04x}")
        covered.update(range(start, start + len(data)))
    selected = []
    instruction_bytes = set()
    for pc, row in sorted(rows.items()):
        if pc not in covered:
            continue
        require(row.address == pc, f"Row address changed at {pc:04x}")
        extent = set(range(pc, pc + len(row.data)))
        require(extent <= covered and not (extent & instruction_bytes), f"Bad instruction extent at {pc:04x}")
        require(all(code.get(pc + i) == byte for i, byte in enumerate(row.data)), f"Row bytes changed at {pc:04x}")
        instruction_bytes.update(extent)
        selected.append([pc, row.data.hex(), row.opcode, row.operand, row.function])
    require(instruction_bytes == covered, "Incomplete instruction listing")
    require(len(selected) == 115 and digest(selected) == ROWS_SHA, "Instruction listing changed")
    for name in ("_ak820_timer_irq", "_USB_DeviceInterrupt", "_ak820_led_irq"):
        require(not covered.intersection(roots[name]["reachable"]), f"{name} enters delay path")
    return {
        "complete_foreground": True,
        "path": "after down returns at 0xccd5, through up tail jump at 0xccf3",
        "callees": [
            "ak820_settings_tap_code_delay",
            "word",
            "ak820_outline_0024",
            "ak820_outline_0145",
            "mDelaymS",
            "mDelayuS",
            "ak820_outline_0126",
            "ak820_outline_0011",
        ],
        "xdata_reads": ["0x0761-0x0762", "0x0d03-0x0d04"],
        "xdata_writes": ["0x0d03-0x0d04"],
        "other_writes": ["registers and PSW flags", "stack via calls and push/pop", "SFR SAFE_MOD (0xa1)"],
        "irq_condition": "IRQ reachability roots exclude this path; IRQ memory effects and context preservation require separate proof",
        "stack_condition": "valid bounded stack and no overlap with protected state require separate proof",
    }
