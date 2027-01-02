"""Conditional TD pointer certificate. See README.md for integration obligations.

Inputs must be authenticated by linked.load. In particular,
the caller must establish the XDATA isolation and execution preconditions in
README.md before using these spans as bounds.
"""

from gestures import interval
from linked import require
from macro import bytes_at
from origins import entries


def check(rows, tables, code):
    # Pin producer, resolver and cancel, and reject entries bypassing their
    # respective argument / pointer setup. No calculated jump may enter them.
    interval(code, 0x5B85, 0x5C19, "4392d2e372079c6548feac5ba34e95ee394a52fa8c55f2b861708cdefb472330")
    interval(code, 0x5D9F, 0x5F2F, "3348770655e6d735733689ee12379f404cf0bb481b210e49524a467bd61d4df5")
    interval(code, 0x5F2F, 0x5F55, "4e59dca8d7bd1d593837528d77968b1e3515cc3cf1e379378e9debc162cce7ee")
    entries(rows, tables, 0x5B85, 0x5C19, {(0x5C2C, 0x5B85)})
    entries(rows, tables, 0x5D9F, 0x5F2F, {(0xBCE3, 0x5D9F)})
    entries(rows, tables, 0x5F2F, 0x5F55, {(0x9DF3, 0x5F2F)})
    for pc, raw in (
        (0x4A07, "e0 f8 a3 e0 f9 22"),
        (0x5A70, "8882 8983 a3 a3 22"),
        (0x5A93, "e4 f0 a3 f0 22 8c82 8f83 22"),
        (0x5A4E, "f0 ef a3 f0 22"),
        (0xA88D, "025a4e e8 f0 e9 a3 f0 22"),
        (0x60B2, "8a82 8b83 22"),
        # XSEG clear, starting at 0440, 0b5d bytes.
        (0x30C5, "78 5d e8 44 0b 60 0c 79 0c 90 04 40 e4 f0 a3 d8 fc d9 fa"),
    ):
        bytes_at(code, pc, raw)
    refs = {
        pc
        for pc, row in rows.items()
        if row.data[:1] == b"\x90"
        and len(row.data) == 3
        and int.from_bytes(row.data[1:], "big") in (0x07E4, 0x07E5)
    }
    require(
        refs == {0x5B8F, 0x5BBA, 0x5C9B, 0x5D11, 0x5D17, 0x5E0C, 0x5EF1, 0x5F32},
        "Changed direct td_wait references",
    )
    slots = {0x07C4 + 4 * (i & 7) for i in range(256)}
    require(slots == set(range(0x07C4, 0x07E4, 4)), "Slot arithmetic changed")
    return {0x5BC9: {slot + 3 for slot in slots}, 0x5E9D: {slot + 2 for slot in slots}}
