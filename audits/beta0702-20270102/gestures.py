"""Address checks for the changed gesture handlers in main.

These are certificates for inspected byte sequences and finite domains, not
an interpreter for arbitrary firmware. See README for the caller contracts.
"""

from hashlib import sha256
from itertools import product, permutations

from linked import require, short
from macro import bytes_at
from origins import entries


def interval(code, lo, end, sha):
    require(
        sha256(bytes(code[p] for p in range(lo, end))).hexdigest() == sha, f"Inspected code changed at {lo:04x}"
    )


def chord_bound(rows, tables, code):
    # Reload/cancel, matching, settlement, tick, release and insertion.
    interval(code, 0x381C, 0x3874, "e399a44c38dab63e31157a9c1fa969aa40b3451324e3ae08be23793c749b408e")
    interval(code, 0x3874, 0x3BA7, "952a0de1d5f49d50b0f495808080160edb18e0840532404cbe1fda95bfd503c7")
    entries(
        rows,
        tables,
        0x3874,
        0x3BA7,
        {(0x6B70, 0x3A6A), (0x987D, 0x397C), (0x9898, 0x39A9), (0xBCB2, 0x397C), (0xBCEF, 0x3A78)},
    )
    require(
        {p for p, v in rows.items() if v.operand.split(",")[0] == "_held"} == {0x3821, 0x391E, 0x3A13, 0x3B9B},
        "Combo counter writer changed",
    )
    bytes_at(code, 0x39E6, "ff 7e00 c3 ee 9508 50ef ee 2494 fc e4 3404 1237c5 e0")
    bytes_at(code, 0x37C5, "fd 8c82 8d83 22")
    # A row still possible after k distinct hits must contain those k
    # low bytes plus another nonzero position. Hit four therefore always
    # completes or eliminates it. Zero holes and duplicates are included.
    # 1..5 name distinct keys, 6 any other nonzero value.
    checks = 0
    sequences = [v for count in range(1, 5) for v in permutations(range(1, 6), count)]
    for row in product(range(7), repeat=4):
        size = sum(v != 0 for v in row)
        for seq in sequences:
            for n, key in enumerate(seq, 1):
                checks += 1
                if size == 1 or key not in row:
                    break
                require(size >= n, "Hit requires another position")
                if size == n:
                    break
                require(n < 4, "A chord can admit a fifth owner")
    # Settlement replaces held by prefix. Cancellation clears both.
    for held in range(5):
        for prefix in range(held + 1):
            for stop in range(prefix, held + 1):
                require(
                    all(0 <= i < 4 for i in range(prefix, stop)) and prefix <= 4,
                    "Combo replay escapes the saved records",
                )
    return checks


def records(rows, tables, code):
    entries(rows, tables, 0xBC60, 0xBCF7, {(0x98D4, 0xBC60)})
    entries(rows, tables, 0x5D9F, 0x5F2F, {(0xBCE3, 0x5D9F)})
    # action_exec -> pre_process_record_quantum. R6:R7 carry the
    # address, including across saved calls on the optional Leader path.
    bytes_at(code, 0x98D1, "900a3c 12bc60")
    interval(code, 0xBC60, 0xBCF7, "79854bc70431b2452de7595904e55917d85dd2069ba1a758c2c7c181ff86ad6d")
    for pc, raw in (
        (0x9653, "ae82 af83 ef 22"),
        (0x6063, "7401 f0 025a38"),
        (0x5A38, "8e82 8f83 22"),
        (0xBB56, "7407 024416 8e04 8f05 6153"),
        (0x4416, "2e f582 e4 3f f583 22"),
        (0xA86E, "ec f0 ed a3 f0 22"),
        (0x310A, "2e fc e4 3f fd 8c82 8d83 e0 22"),
        (0x9816, "8e82 8f83 a3 e0 22"),
        (0x37B2, "8e82 8f83 e0 fd 22"),
        (0x4858, "8e82 8f83 a3 a3 e0 22"),
        (0x59B9, "90075d 02553b"),
        (0x553B, "126014 22"),
        (0x6014, "e0 f5f0 a3 e0 f583 85f082 22"),
        (0x3129, "aa82 ab83 22"),
        (0x9E3B, "025a38"),
        # TD saves that argument at CF8, restores it and adds 7 then 1.
        (0x5D9F, "1260a5 900cf8 12a88d e514 7011 900cf8 5124 a3 e0"),
        (0x60A5, "af83 e582 22"),
        (0xA88D, "025a4e"),
        (0x5A4E, "f0 ef a3 f0 22"),
        (0x5A24, "e0 fe a3 e0 ff 7407 2e f582 e4 3f 023bc6"),
        (0x3BC6, "f583 e0 22"),
        # All three edges into generated dispatch pass a static record.
        (0x3941, "900f62 e0 900470 126b77"),
        (0x3A4F, "900f62 e0 900470 126b77"),
        (0x5B18, "9007e6 e0 c3 94c4 03 03 44d0 9007f4 026b77"),
        (0x6B77, "fa a882 a983 7405 2582 f582 e4 3583 f583 e0 fb a3 a3 e0 fc a3 e0"),
    ):
        bytes_at(code, pc, raw)
    entries(rows, tables, 0x5B18, 0x5B29, {(0x5C7A, 0x5B18), (0x5D99, 0x5B18)})
    entries(rows, tables, 0x6B77, 0x6C7A, {(0x3948, 0x6B77), (0x3A56, 0x6B77), (0x5B26, 0x6B77)})
    return {
        0x39F9: set(range(0x494, 0x498)),
        0x5DB2: {0xA44},
        **{pc: {0x470 + d, 0x7F4 + d} for pc, d in [(0x6B87, 5), (0x6B8B, 7), (0x6B8E, 8)]},
    }


def check(rows, tables, code):
    count = chord_bound(rows, tables, code)
    result = records(rows, tables, code)
    # Dispatch, GESC, TL, TT, OSL, OSM and Space Cadet use either a fixed
    # target or one of nine engine slots. During paired OSM only, the
    # first five bytes of retired TT history are separate scratch space.
    interval(code, 0x6B77, 0x6C7A, "3943b5924dc15befa0cf76f86c883af5f56e2be7af28d602d941509e14910209")
    interval(code, 0x6C7A, 0x6CD0, "3f06e43a9fba80128daf0e62ac4302290cd775ecfeddf0cc16cb43e18c7d7f4d")
    interval(code, 0x6CD0, 0x6D7C, "220fde3c05b1625c766378332019f70fbea72684e5ef97f6086cec5edeb2b193")
    interval(code, 0x6D7C, 0x6EDE, "a74f63b0495bbb9cd243e36753e8a25b17bf578e5b49d70c75b5f8860c7b8c2c")
    interval(code, 0x7221, 0x72A1, "ce6bb24e764c56679db854203c95b372857319d8da98645a8addac50bcfbbb5a")
    interval(code, 0x72A1, 0x72B0, "ecf16aad2cd81d5e737c215a16d1d5dcec6eaf593615f2e7f41352970f4de1e4")
    interval(code, 0x29BF, 0x29DB, "8110d9f2db8d0ff8c08af95bffa35b73c609c4827adc0c3f895147f7dea20073")
    entries(rows, tables, 0x7221, 0x72A1, {(0x6BB9, 0x7221)})
    entries(rows, tables, 0x72A1, 0x72B0, {(0xCC7B, 0x72A1)})
    entries(rows, tables, 0x29BF, 0x29DB, {(0xCBF5, 0x29BF)})
    entries(rows, tables, 0x6C7A, 0x6CD0, {(0x6C2B, 0x6C7A), (0x29D7, 0x6C7A)})
    entries(
        rows,
        tables,
        0x6CD0,
        0x6D7C,
        {(0x610E, 0x6CD9), (0x634F, 0x6CEA), (0x6BFB, 0x6CEA), (0x9BC2, 0x6CD0), (0xCBEF, 0x6CEA)},
    )
    # A = (low - 24) mod 256. ADD #-7 skips Space Cadet when A >= 7.
    bytes_at(code, 0x29B8, "01 10 02 20 04 40 20")
    require(
        {n for n in range(256) if ((n - 24) & 255) + 249 < 256} == set(range(24, 31)), "Space Cadet mask index"
    )
    entries(
        rows,
        tables,
        0x6D7C,
        0x6EDE,
        {
            (0x722A, 0x6DD1),
            (0x7237, 0x6D7F),
            (0x7257, 0x6D9B),
            (0x72AD, 0x6DE7),
            (0x6164, 0x6EBA),
            (0x6BDC, 0x6DE5),
            (0x6C09, 0x6DD1),
            (0x6C34, 0x6DD1),
            (0x6C54, 0x6DD1),
            (0x6C94, 0x6D9B),
            (0x6CCB, 0x6D7F),
            (0x6D07, 0x6D98),
            (0x6D12, 0x6D7C),
            (0x6D56, 0x6D98),
            (0x6D7A, 0x6D7C),
            (0x6EE5, 0x6EC2),
            (0x71D6, 0x6EBA),
        },
    )
    require(
        {p for p, r in rows.items() if short.edge(r) == 0x6D9B} == {0x6C94, 0x6E30, 0x6E69, 0x7257}
        and {p for p, r in rows.items() if short.edge(r) == 0x6D7F} == {0x6CCB, 0x6E46, 0x6EA9, 0x7237},
        "Unknown stamp caller",
    )
    # R0 retains the low byte of the slot while comparison and timestamp
    # helpers run. Their register sets exclude R0. Stamp restores DPTR
    # from the stack and advances twice in 0168 before its final stores.
    for pc, raw in (
        (0x6DD1, "ea 540f 30e302 7408 75f005 a4 2466 75830f f582 22"),
        (0x3425, "ea f0 a3 eb f0 a3 22"),
        (0x72F5, "900901 d3 10af01 c3 e0 c0e0 a3 e0 c0e0 a3 e0 f5f0 a3 e0 92af d083 d082 22"),
        (0x7314, "ac82 ad83 aef0 ff 1272f5 c3 c582 9c c582 c583 9d c583 c5f0 9e c5f0 9f 22"),
        (0x59BF, "c007 c006 9007bf 5133 d006 d007 22"),
        (0x5A33, "e0 fe a3 e0 ff 8e82 8f83 22"),
        (0x59FF, "900770 02553b"),
        (0xC316, "900ff2 0246f1 900ff3 6119"),
        (0x46F1, "e0 f582 22"),
    ):
        bytes_at(code, pc, raw)
    slots = set()
    for owner in range(256):
        index = min(owner & 15, 8)
        offset = 0x66 + 5 * index
        require(offset + 4 <= 255, "Engine slot crosses page")
        slots.add(0xF00 + offset)
    require(slots == set(range(0xF66, 0xF93, 5)), "Unexpected owner span")
    for i in range(8):
        low = 4 * i
        require((((low >> 2) | (low << 6)) & 255) | 0xD0 == 0xD0 + i, "TD owner alias")
    for p in (0x6C1B, 0x6C25, 0x6C48, 0x6C4E, 0x6C6E, 0x6C74):
        result[p] = {n + 1 for n in slots}
    for p in (0x6ED0, 0x6ED4, 0x7233, 0x7244, 0x7248):
        result[p] = slots
    for p in (0x6E53, 0x6E5E, 0x6E63):
        result[p] = slots | {0xF93}
    stamps = {0x893, 0x8FC, 0xF96, 0xF94} | {n + 1 for n in slots}
    for p, offset in ((0x6D93, 2), (0x6D96, 3), (0x6D9B, 0), (0x6D9E, 1), (0x6DA1, 2), (0x6DA5, 3)):
        result[p] = {n + offset for n in stamps}
    require(len(result) == 25, "Changed gesture access count")
    return result, count
