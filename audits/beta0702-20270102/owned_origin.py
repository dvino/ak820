"""Bound the two changed reference-count writes including the Key Override entry."""

from linked import require
from origins import entries
from macro import bytes_at
from gestures import interval


def persistent(rows, roots, boot, code):
    """Prove DATA 0e/0f are zero or >= a5. The register bank remains zero.

    The stack and CRT certificates are required inputs, including the IRQ
    register contract. Their 4f base and 169-byte bound exclude wraparound.
    """
    require(
        boot["crt_initial_sp"] == 0x4F and {0x30AE, 0x30AF, 0x30B1, 0x30B2} <= set(boot["reachable"]),
        "No certified DATA clear",
    )
    bytes_at(code, 0x30AE, "e4 78ff f6 d8fd")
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
    indirect = {0x06, 0x07, 0x16, 0x17, 0x76, 0x77, 0xA6, 0xA7, 0xC6, 0xC7, 0xD6, 0xD7, 0xF6, 0xF7}
    writers = set()
    reachable = set(boot["reachable"]).union(*(v["reachable"] for v in roots.values()))
    for pc, row in rows.items():
        b = row.data
        if b[0] in direct:
            d = b[2 if b[0] == 0x85 else 1]
            require(d not in (0x81, 0xD0), "Explicit SP or PSW write")
            if d in (14, 15):
                writers.add((pc, d))
        if b[0] in (0x10, 0x92, 0xB2, 0xD2, 0xC2):
            require(b[1] not in (0xD3, 0xD4), "Register bank change")
        if b[0] in indirect:
            require(pc in {0x3044, 0x305F} and pc not in reachable, "Unbounded internal RAM write")
    require(
        writers == {(0xA46B, 14), (0xA61F, 15), (0xA636, 15), (0xA6D6, 14), (0xA6E4, 14)},
        "Unknown override writer",
    )
    require(
        not any({pc for pc, _ in writers} & set(v["reachable"]) for root, v in roots.items() if root != "_main"),
        "IRQ changes override",
    )
    bytes_at(code, 0xA46B, "750e00")
    # a60c zeroes the prospective usage. a61e CJNE establishes unsigned
    # carry and a621 skips the write when A < a5. Both a6c3 and a6d1
    # transfer the next value verbatim (the former only if zero).
    require(all(v == 0 or v >= 0xA5 for v in range(256) if not v or v >= code[0xA632]), "Override lower bound")


def check(rows, tables, code, roots, boot):
    # Three ordinary callers constrain the same value they pass to a480.
    # The register/unregister reloads at 983c/9842 refer to the same pool
    # cell without an intervening write. Its IRQ exclusion is checked too.
    # The fourth caller enters *after* the primitive macro bookkeeping.
    blocks = [
        (0x9AA7, 0x9AC2, "f929d4bc7ea411d2a61270fb000d567847443d1afbf84407e2a89b9c7eea961e", set()),
        (
            0x9CB2,
            0x9CD4,
            "614f2e87a8816a908a4e7077d29e613a872f489e93780013b86a4eb56600374f",
            {(0x9C9A, 0x9CB2), (0x9C9F, 0x9CB2)},
        ),
        (
            0x9D30,
            0x9D54,
            "da8360eab3eb4a74113a96d840ee12ac2989497ff08db89078fc1744059c2052",
            {(0x9D18, 0x9D30), (0x9D1D, 0x9D30)},
        ),
        (
            0xA495,
            0xA514,
            "fc20e46b11c583306d981145ae4b3b98f45b0f8b8255543a23094d51d48d9f49",
            {(0x9ABF, 0xA495), (0x9CD1, 0xA495), (0x9D51, 0xA495), (0xA70A, 0xA4CD)},
        ),
        (0xA61F, 0xA63A, "d3e6c1ba870f94a45de4638e4f0426c74a16438ff8775f736e80b8f670a575fa", set()),
        (
            0xA6AD,
            0xA70C,
            "d6535b3542268d2cd4b36ac47f954942a4fc2077bce5d33a7cab15e72f27ba8e",
            {(p, 0xA6AD) for p in (0xA638, 0xA668, 0xA67F, 0xA69B, 0xA6A2)},
        ),
        (
            0xA264,
            0xA29C,
            "eb1ae82327c276385cce230411977a9f114a49e11b5f1d1daeb59137b64bce16",
            {(p, 0xA264) for p in (0x9F34, 0x9F65, 0xA39C, 0xA400, 0xA4C9)},
        ),
    ]
    for lo, hi, sha, allowed in blocks:
        interval(code, lo, hi, sha)
        entries(rows, tables, lo, hi, allowed)
    persistent(rows, roots, boot, code)
    for p, b in (
        (0x37C6, "8c82 8d83 22"),
        (0xA83E, "e0 fe a3 e0 ff 8e04 8f05 22"),
        (0x983C, "900d00 e0 ff 22 900d00 e0 ff 22 7401 f0 8f82 22"),
        (0xA19C, "8982 8a83 22"),
        (0xA156, "02600c"),
        (0x600C, "fc 8b82 8c83 e0 fa 22"),
        (0xC761, "8b82 8c83 22"),
        (0x5A98, "8c82 8f83 22"),
    ):
        bytes_at(code, p, b)
    # a24f..a286 preserve R7. The carry delivered by the two report
    # paths becomes R3 at a6d9 and can only choose between these writes.
    # On a6dd the other values (cd..ff) follow the separate mouse path.
    targets = set()
    for key in range(256):
        offset = (key + code[0x9AB2]) & 255
        first = offset + code[0x9AB4] < 256
        normal = (
            key >= code[0x9CB5] and key + code[0x9CBB] < 256 or key >= code[0x9CC1] and key + code[0x9CC7] < 256
        )
        require(first == normal == (0xA5 <= key <= 0xC2), "Ordinary usage guard")
        if normal or (key >= code[0xA632] and key < code[0xA6EE]):
            # Includes the unused c3..cc gap on purpose. The proof here
            # concerns separation from shared temporaries and saved events.
            slot = (key + code[0xA6FE]) & 255
            require(slot == offset == ((key + code[0xA4A0]) & 255), "Usage index")
            targets.add((code[0xA4D6] << 8) + code[0xA4D2] + slot)
    require(
        targets == set(range(0xBEA, 0xC12)) and code[0xA501] == code[0xA4D6] and code[0xA4FD] == code[0xA4D2],
        "Reference span",
    )
    return {0xA4DD: targets, 0xA50F: targets}
