"""Exact-image loop contracts. Static evidence only; see README.md."""

import hashlib
import json

_CAND = "d6a8f19a5779b5ea4027ce9e173dd4345c26195b358c63b404fbbbb1dc3166a4"
_SPANS = {
    "candidate": [
        (
            0x940C,
            "9009a9 e0 fd a3 e0 ff a3 e0 fe a3 e0 bd0208 b4a822 ee 24f4 8008 bd011a 7054 ee 24fc 404f bf0102 8004 ef 4e 7046 7d1a a3 e0 7040 ddfa",
        ),
        (
            0xD0A4,
            "12cd42 fc 9009a9 74ff 7e1e f0 a3 defc ec 701f 7d02 7e02 90d683 ee 93 fc c3 ef 9c 500b ed 12cd2c ec f0 a3 e4 f0 0d 0d 0e 0e be0ee5 22",
        ),
        (
            0x586C,
            "7e20 9009a7 7021 bf1b00 501c 0f c082 c083 90d565 ef 93 d083 d082 60eb ef f0 a3 e4 f0 a3 1e 1e ee 70e0 22 74ff f0 a3 defc 22",
        ),
        (0x7D2B, "90095e 7f13 e4 f0 a3 dffc 90094b"),
        (0x7DA8, "8582f0 900efe e0 c3 95f0 5001 e4 f0 a3 e582 b450f2 22"),
        (
            0xA2B5,
            "900b16 30f103 900b1e 7d00 7e01 ef 5e 600d e0 20f005 600d 14 8001 04 f0 8001 e0 6003 ed 4e fd a3 ee 2e fe 70e3 900b26 30f101 a3 ed f0 22",
        ),
        (0xCE9A, "8582f0 9009af 8003 a3 a3 a3 e0 245f 5003 74a0 f0 d5f0f2 22"),
        (
            0xCFB2,
            "9009ab e0 ff a3 e0 fe 601d ee 24f7 4018 900f9b e0 fd c3 9f 400f ee 2f fc c3 ef 9d 4002 7d52 c3 ed 9c 5006 b13b 758201 22 ef b160 2400 fc e4 340e fd ee b160 fb 8e82 d19a",
        ),
    ],
}
_BOUNDS = {
    "candidate": {
        0x943D: 0x09C6,
        0xD0B1: 0x09C7,
        0x5898: 0x09C7,
        0x7D33: 0x0971,
        0x7DB9: 0x0F50,
        0xA2DD: 0x0B26,
        0xCEAD: 0x09C4,
    }
}


def _image(code):
    h = hashlib.sha256()
    for address, value in sorted(code.items()):
        h.update(address.to_bytes(4, "big") + bytes([value]))
    digest = h.hexdigest()
    if digest == _CAND:
        return "candidate"
    raise ValueError("unrecognized complete sparse code image")


def bounded_loops(code):
    """Return branch-PC to maximum DPTR. Requires separate entry validation."""
    image = _image(code)
    if bytes(code.get(i, -1) for i in range(0xCD60, 0xCD65)) != bytes.fromhex("75f003a422"):
        raise ValueError("clamp caller helper changed")
    for start, raw in _SPANS[image]:
        for offset, byte in enumerate(bytes.fromhex(raw)):
            if code.get(start + offset) != byte:
                raise ValueError(f"contract mismatch at {start + offset:04x}")
    return dict(_BOUNDS[image])


def validate_counted_loops(code):
    """Check arithmetic bounds, including all possible guarded clamp counts."""
    image = _image(code)
    bounded_loops(code)
    base = {"candidate": (0x09A7, 0x095E, 0x0EFE, 0x0B16, 0x0B1E, 0x09AF)}[image]
    settings, mouse, rgb, mods, weak, clamp = base
    # Every even remaining count can enter fill, and only 16 pairs fit.
    for pairs in range(17):
        if settings + 2 * pairs + (32 - 2 * pairs) != settings + 32:
            raise ValueError("settings bound")
    if mouse + 19 != _BOUNDS[image][0x7D33]:
        raise ValueError("mouse bound")
    if rgb + 82 != _BOUNDS[image][0x7DB9]:
        raise ValueError("RGB bound")
    if not mods + 8 <= weak + 8 == _BOUNDS[image][0xA2DD]:
        raise ValueError("modifier bound")
    # The supported-mode reply clears bytes 2..31. DJNZ tests R6 after
    # every store and increment. Only the return at d0c4 ends this region.
    if settings + 2 + 30 != _BOUNDS[image][0xD0B1]:
        raise ValueError("mode fill bound")
    # The FD02 validator starts with DPTR at byte 5. R5 counts 26
    # increments and reads, with an early exit on the first nonzero byte.
    if settings + 5 + 26 != _BOUNDS[image][0x943D]:
        raise ValueError("lease tail bound")
    for count in range(1, 9):
        if clamp + 3 * (count - 1) > _BOUNDS[image][0xCEAD]:
            raise ValueError("clamp bound")
    return {
        "lease_reserved_bytes": 26,
        "mode_fill_bytes": 30,
        "settings_bytes": 32,
        "mouse_writes": 19,
        "rgb_bytes": 82,
        "modifier_iterations": 8,
        "clamp_count_range": (1, 8),
    }


# Regions include both direct clamp guard and loop, to reject entry after guard.
_REGIONS = (
    (0x940C, 0x943F),
    (0xD0A4, 0xD0D6),
    (0x5865, 0x589B),
    (0x7D29, 0x7D35),
    (0x7DA8, 0x7DBD),
    (0xA29C, 0xA2E9),
    (0xCE9A, 0xCEB1),
    (0xCFB2, 0xCFF1),
)
_EDGES = {
    (0xD258, 0xD0A4),
    (0xCA26, 0x5865),
    (0x9E31, 0x7D29),
    (0x7DF4, 0x7DA8),
    (0x7DCB, 0x7DBC),
    (0xA2F0, 0xA29C),
    (0xA2F6, 0xA29C),
    (0xA2FF, 0xA29C),
    (0xA308, 0xA29C),
    (0xCFEF, 0xCE9A),
    (0xCF75, 0xCFB2),
}


def validate_external_preconditions(code, rows, tables, edge):
    """Validate listed transfer edges. Caller must supply complete, verified rows and decoded tables.

    rows: iterable of linked instruction objects; tables: verified dispatch output;
    edge: short.edge. This is not a completeness or ABI proof.
    """
    image = _image(code)
    validate_counted_loops(code)
    rows = list(rows)
    by_pc = {r.address: r for r in rows}
    if len(by_pc) != len(rows):
        raise ValueError("duplicate instruction PC")
    for r in rows:
        if any(code.get(r.address + i) != b for i, b in enumerate(r.data)):
            raise ValueError(f"listing differs at {r.address:04x}")
    h = hashlib.sha256()
    for r in sorted(rows, key=lambda row: row.address):
        h.update(r.address.to_bytes(4, "big") + bytes([len(r.data)]) + r.data)
    expected = {"candidate": "2185d1e63dc1537b6b12ade0fdd4627e7d35f6b057df170534165f6abf9252e2"}
    if h.hexdigest() != expected[image]:
        raise ValueError("listing identity changed")
    targets = [(t["pc"], [x[0] for x in t["targets"]]) for t in tables]
    if (
        hashlib.sha256(json.dumps(targets, separators=(",", ":")).encode()).hexdigest()
        != "996564fd13d9d2b439de13cb1d049083949859ffe5b041804483fbd9d5025575"
    ):
        raise ValueError("dispatch target identity changed")
    jumps = {r.address for r in rows if r.data[0] == 0x73}
    if jumps != {0x359E, 0x8889, 0xC861, 0xCA54}:
        raise ValueError("unexpected computed jump set")
    if {t["pc"] for t in tables} != jumps or len(tables) != 4:
        raise ValueError("incomplete dispatch tables")
    for t in tables:
        if not t["targets"]:
            raise ValueError("empty dispatch table")
        for dst, _ in t["targets"]:
            if any(lo <= dst < hi for lo, hi in _REGIONS):
                raise ValueError(f"computed entry at {dst:04x}")
    # age_reactive shares only the final RET with the loop.
    if by_pc[0x7DBC].data != b"\x22" or by_pc[0x7DCB].data != b"\x60\xef":
        raise ValueError("shared return changed")
    found = set()
    for r in rows:
        dst = edge(r)
        if isinstance(dst, int):
            for lo, hi in _REGIONS:
                if lo <= dst < hi and not lo <= r.address < hi:
                    found.add((r.address, dst))
    if found != _EDGES:
        raise ValueError(f"external edge mismatch: {found ^ _EDGES}")
    return {
        "external_edges": len(found),
        "computed_jumps": len(jumps),
        "mouse_step_pc": 0x7D32,
        "mouse_exit_pc": 0x7D35,
    }
