"""Image-specific USB array bounds certificate; see README.md for assumptions."""

from hashlib import sha256

# SHA-256 over sorted (16-bit address, byte length, instruction bytes).
_FUNCTIONS = {
    "endpoints_reset": (58, "ca9f7ede6c41fe1d544ba2731fd791a3a90e4e5e1a309dea24579f425149fcb8"),
    "control_out": (82, "e4d0e84dec67727bb7b91750c0a2459f22ac6aca2d753244b1b9fc9a8964c67a"),
    "control_setup": (780, "2ddef022d02bc8afec8c49dfaeaece769c5ce2d7e5df692d7e0b808bfbdf57f6"),
}
_DISPATCH = [
    0x862A,
    0x8A8E,
    0x8B16,
    0x8D9E,
    0x8B16,
    0x8DD4,
    0x8934,
    0x88A2,
    0x8DD4,
    0x89E6,
    0x8953,
    0x8A0E,
    0x8A53,
]
_OFFSETS = (0, 0, 40, 46, 49, 0, 8)
_LENGTHS = (0, 0, 6, 3, 3, 0, 32)


def check(rows, tables, code):
    """Return inclusive address intervals or raise ValueError on any mismatch.

    Inputs are the rows, tables, code returned by linked.load.
    Caller must authenticate the image and listing before invoking this check.
    """

    def require(condition, what):
        if not condition:
            raise ValueError(what)

    for name, (count, expected) in _FUNCTIONS.items():
        selected = sorted((pc, row) for pc, row in rows.items() if row.function == name)
        require(len(selected) == count, name + ": instruction count")
        packed = bytearray()
        for pc, row in selected:
            data = bytes(row.data)
            require(row.address == pc and 0 <= pc <= 0xFFFF and 0 < len(data) < 256, name + ": invalid row")
            require(all(code.get(pc + i) == b for i, b in enumerate(data)), name + ": code/listing mismatch")
            packed.extend(pc.to_bytes(2, "big") + bytes([len(data)]) + data)
        require(sha256(packed).hexdigest() == expected, name + ": instruction identity")

    dispatch = [t for t in tables if t["pc"] == 0x8889]
    require(
        len(dispatch) == 1 and [target[0] for target in dispatch[0]["targets"]] == _DISPATCH,
        "control setup dispatch identity",
    )
    require(
        all(code.get(0xD5A2 + i) == v for i, v in enumerate(_OFFSETS))
        and all(code.get(0xD5A9 + i) == v for i, v in enumerate(_LENGTHS)),
        "linked offset/length table identity",
    )

    # Keyboard path is (0,8); shared paths use the paired CODE tables.
    selected = [(0, 8)] + [(o, n) for o, n in zip(_OFFSETS, _LENGTHS) if n]
    require(
        all(0 <= o < 52 and 0 < n <= 32 and o + n <= 52 for o, n in selected), "snapshot selection exceeds array"
    )
    return {0x85F3: (0x09C7, 0x09FA), 0x8E32: (0x09A7, 0x09C6), 0x8D3F: (0x09C7, 0x09FA)}
