"""Finite model of the linked Caps Word classifier, conditional on the lease getter."""

from linked import require

SEAL = bytes.fromhex(
    "e5 83 60 0a b4 02 4a e5 82 b4 2d 45 80 3f e5 82 24 e2 24 1a 40 31 24 dc 24 0a 40 31 e5 82 b4 2d 02 80 24 b4 2a 02 80 25 b4 4c 02 80 20 24 cf 24 02 40 06 24 f7 24 05 50 18 12 54 a6 e5 82 20 e3 06 20 e2 0d 30 53 0a 75 82 02 12 a7 2f 75 82 01 22 75 82 00 22"
)
HELPER = bytes.fromhex("af 82 90 0f af e0 4f f0 22")


def execute(start, code, key, saved, lease, weak):
    pc = start
    a = 0
    carry = 0
    dpl = key & 255
    dph = key >> 8
    calls = []

    def byte():
        nonlocal pc
        v = code[pc]
        pc += 1
        return v

    def branch(offset):
        nonlocal pc
        pc += offset if offset < 128 else offset - 256

    for step in range(50):
        assert start <= pc < start + len(SEAL), hex(pc)
        op = byte()
        if op == 0xE5:
            x = byte()
            assert x in (0x82, 0x83)
            a = dpl if x == 0x82 else dph
        elif op == 0x60:
            o = byte()
            if a == 0:
                branch(o)
        elif op == 0xB4:
            x = byte()
            o = byte()
            carry = int(a < x)
            if a != x:
                branch(o)
        elif op == 0x80:
            branch(byte())
        elif op == 0x24:
            x = byte()
            total = a + x
            a = total & 255
            carry = int(total > 255)
        elif op in (0x40, 0x50):
            o = byte()
            if carry == (op == 0x40):
                branch(o)
        elif op in (0x20, 0x30):
            bit = byte()
            o = byte()
            assert bit in (0xE3, 0xE2, 0x53)
            value = saved if bit == 0x53 else (a >> (bit - 0xE0)) & 1
            if value == (op == 0x20):
                branch(o)
        elif op == 0x75:
            assert byte() == 0x82
            dpl = byte()
        elif op == 0x12:
            target = (byte() << 8) | byte()
            calls.append(target)
            if target == 0x54A6:
                dpl = lease
            elif target == 0xA72F:
                weak |= dpl
            else:
                raise AssertionError(hex(target))
        elif op == 0x22:
            return dpl, weak, calls, step + 1
        else:
            raise AssertionError(hex(op))
    raise AssertionError("instruction bound exceeded")


def expected(key, saved, lease, weak):
    punctuation = key in range(0x2F, 0x31) or key in range(0x33, 0x38)
    shifted = 4 <= key <= 0x1D or key == 0x2D or (punctuation and (bool(lease & 8) or (not lease & 4 and saved)))
    continued = shifted or 0x1E <= key <= 0x27 or key in (0x2A, 0x4C, 0x22D)
    return int(continued), weak | (2 if shifted else 0)


def verify(symbols, code):
    require(__debug__, "Classifier proof needs assertions")
    start = symbols["_caps_word_press_user"]
    get = symbols["_ak820_os_indicator_get"]
    add = symbols["_add_weak_mods"]
    assert (start, get, add) == (0x2A51, 0x54A6, 0xA72F)
    assert bytes(code[start + i] for i in range(len(SEAL))) == SEAL
    assert bytes(code[add + i] for i in range(len(HELPER))) == HELPER
    count = 0
    max_steps = 0
    coverage = set()
    for saved in (0, 1):
        for lease in (0, 4, 8):
            for key in range(65536):
                # Alternate initial weak state exercises preservation and preexisting shift.
                weak = 0xA5 if key & 1 else 0x52
                actual, new, calls, steps = execute(start, code, key, saved, lease, weak)
                assert (actual, new) == expected(key, saved, lease, weak), (
                    hex(key),
                    saved,
                    lease,
                    actual,
                    new,
                    expected(key, saved, lease, weak),
                )
                punctuation = key in range(0x2F, 0x31) or key in range(0x33, 0x38)
                assert calls.count(0x54A6) == int(punctuation)
                assert calls.count(0xA72F) == int((expected(key, saved, lease, 0)[1] & 2) != 0)
                assert len(calls) == len(set(calls))
                count += 1
                max_steps = max(max_steps, steps)
                coverage.add((actual, new != weak))
    assert coverage == {(0, False), (1, False), (1, True)}
    for key in (0x2F, 0x30, 0x33, 0x34, 0x35, 0x36, 0x37):
        assert execute(start, code, key, 0, 8, 0)[:2] == (1, 2)
        assert execute(start, code, key, 1, 4, 0)[:2] == (0, 0)
    assert execute(start, code, 0x22D, 0, 0, 0)[:2] == (1, 0)
    return dict(
        cases=count,
        max_instructions=max_steps,
        language_bits=[0, 4, 8],
        limits=["Lease getter contract", "Weak modifier helper checked as linked bytes"],
    )
