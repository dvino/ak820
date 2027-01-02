"""Conservative write bounds for selected regions of the authenticated foreground.

Each entry starts with arbitrary register and memory values. A split enumerates
all 256 values of a register, e.g. to keep the carry and the low byte of a
pointer together. Helpers within the region may only be entered by its code.
Follow nested calls to their returns. Track the software stack locally and
remember a few scratch bytes protected by the independent IRQ contract.
"""

from collections import defaultdict
from dataclasses import dataclass

from linked import require, short
from macro import bytes_at
from foreground_bounds import transfer, branches, at, put, LO, HI, A, ALL, ONE, JUMPS, CALLS


@dataclass(frozen=True)
class Region:
    stores: tuple[int, ...]
    # (entry, exclusive end, register to split or None)
    entries: tuple[tuple[int, int, int | None], ...]
    helpers: tuple[tuple[int, int], ...] = ()
    opaque_calls: tuple[int, ...] = ()


REGIONS = (
    # LED writes, the clock stamp and a saved action all use outline 0168.
    Region(
        (0x3426, 0x3429),
        (
            (0x3678, 0x3692, A),
            (0x6D7C, 0x6D7F, None),
            (0x990A, 0x9910, None),
            (0x6CC8, 0x6CCD, None),
            (0x6E40, 0x6E48, 0),
            (0x6EA6, 0x6EAB, None),
            (0x722A, 0x723A, 2),
        ),
        ((0x3425, 0x342C), (0x6D7F, 0x6D98)),
    ),
    Region((0x3458, 0x3476), ((0x344C, 0x3489, None),)),
    Region((0x3650,), ((0x84C9, 0x84CF, None),), ((0x3622, 0x3665),)),
    # Recording, release and playback. Treat slot and position as full bytes.
    Region((0x3C58,), ((0x3C3C, 0x3C59, 7),)),
    Region((0x3D04,), ((0x3CFC, 0x3D05, 0),)),
    Region((0x3D8E,), ((0x3D81, 0x3D8F, A),)),
    Region((0x3E84,), ((0x3E73, 0x3E85, 7),)),
    Region((0x3F33,), ((0x3F11, 0x3F34, 7),)),
    Region((0x3F77,), ((0x3F68, 0x3F78, A),)),
    Region((0x426B,), ((0x424C, 0x426E, None),)),
    Region(
        (0x442D,),
        (
            (0x4428, 0x442F, None),
            (0x60CD, 0x60D3, None),
            (0xC566, 0xC56D, None),
            (0xC58C, 0xC593, None),
            (0xC6F3, 0xC6FA, None),
            (0xC706, 0xC70D, None),
        ),
        ((0xC424, 0xC436),),
    ),
    Region((0x44D9,), ((0x44D0, 0x44DA, 7),)),
    Region((0x44F4,), ((0x44E4, 0x44F5, 7),)),
    # Diagnostic and settings packets, mouse timers, RGB result and RAW data.
    Region((0x4F03, 0x4F20, 0x4F2F), ((0x93A5, 0x93AB, None),), ((0x4EDC, 0x4F31),)),
    Region((0x5889, 0x588C, 0x5896), ((0x586C, 0x589A, 7),)),
    Region((0x7ABB, 0x7ABF), ((0x7AA0, 0x7AC0, None),)),
    Region((0x8584, 0x8587, 0x858A), ((0x8026, 0x8030, None), (0x81A1, 0x81AB, None)), ((0x84F2, 0x858C),)),
    Region((0x9382,), ((0x9354, 0x9383, 3),)),
    # Modifier ownership, usage heads and the six keyboard report slots.
    Region((0xA324,), ((0xA30C, 0xA325, 7),)),
    Region((0xA4F8,), ((0xA495, 0xA4F9, None), (0xA703, 0xA70C, None))),
    Region((0xA69A, 0xA6A9), ((0xA66A, 0xA6AD, None),)),
    # All callers of the shared Leader, Tap Dance, tapping and Vial store.
    Region(
        (0x4865,),
        (
            (0x4917, 0x4933, None),
            (0x5D2F, 0x5D79, None),
            (0x67CE, 0x67D7, None),
            (0xC8F3, 0xC8F7, None),
            (0xC8F7, 0xC920, None),
        ),
        ((0x4860, 0x4867),),
    ),
    Region((0x49DD,), ((0x4917, 0x49DE, None),)),
    # Journal, tapping and key ownership.
    Region(
        (0x6074,),
        (
            (0x4FF5, 0x501A, None),
            (0x6731, 0x6738, None),
            (0x6F13, 0x6F2E, None),
            (0x6FF0, 0x6FFF, None),
            (0xA404, 0xA40D, 7),
        ),
        ((0x606F, 0x6076),),
    ),
    # Both send paths supply the same projected keyboard report.
    Region((0x95A1,), ((0xA6CF, 0xA6DE, None),), ((0x956D, 0x95A2),)),
    Region(
        (0xA17E,),
        (
            (0x3191, 0x31BA, None),
            (0x44E4, 0x453D, 7),
            (0x5565, 0x557A, 7),
            (0xA30C, 0xA327, 7),
            (0xA3A0, 0xA3A6, 7),
        ),
        ((0xA17A, 0xA180),),
        (0x450D, 0x4510),
    ),
    # The matrix row survives both callbacks on the hardware stack.
    Region((0xB505,), ((0xB46E, 0xB506, 7),), (), (0xB4D5, 0xB4F0)),
)

SCRATCH = (0xCED, 0xCEE, 0xCF1, 0xCF2, 0xD00, 0xD01)


def edges(rows, tables):
    for pc, row in rows.items():
        dest = short.edge(row)
        if dest is not None:
            yield pc, dest
        if row.opcode not in (*JUMPS, "jmp", "ret", "reti"):
            yield pc, pc + len(row.data)
    for switch in tables:
        for dest, _ in switch["targets"]:
            yield switch["pc"], dest


def scratch(before, after, memory, store):
    """Update an exact byte, drop a possible alias and forget ambiguous reads."""
    high, low = at(before, HI), at(before, LO)
    for i, address in enumerate(SCRATCH):
        h, l = divmod(address, 256)
        if h in high and l in low:
            exact = high == ONE[h] and low == ONE[l]
            if store:
                value = at(before, A) if exact else ALL
                memory = memory[:i] + (value,) + memory[i + 1 :]
            elif exact:
                put(after, A, memory[i])
    return memory


def evaluate(rows, code, links, region):
    ranges = tuple((s, e) for s, e, _ in region.entries) + region.helpers
    inside = {p for lo, hi in ranges for p in range(lo, hi)}
    starts = {s for s, _, _ in region.entries}
    internal = inside - starts
    for pc, dest in links:
        require(dest not in internal or pc in inside, f"Unexpected entry {pc:04x} to {dest:04x}")
    require(all(p in inside and rows[p].data == b"\xf0" for p in region.stores), "Wrong write instruction")
    observed = defaultdict(set)
    work = []
    seen = set()
    for root, _, split in region.entries:
        initial = [{}] if split is None else [{split: v} for v in ONE]
        work.extend((root, (), (), s, (ALL,) * len(SCRATCH)) for s in initial)
    while work:
        pc, returns, saved, before, memory = work.pop()
        if not returns and pc not in inside:
            continue
        key = (pc, returns, saved, tuple(sorted(before.items())), memory)
        if key in seen:
            continue
        seen.add(key)
        require(len(seen) < 80000 and len(returns) + len(saved) < 32, "Exceeded local state budget")
        row = rows[pc]
        d = row.data
        fall = pc + len(d)
        target = short.edge(row)
        if row.opcode == "ret":
            if not returns:
                continue
            require(returns[-1][1] == len(saved), "Unbalanced helper return")
            work.append((returns[-1][0], returns[:-1], saved, before, memory))
            continue
        if row.opcode in CALLS:
            if pc in region.opaque_calls:
                # The linked stack and IRAM checks protect the saved bytes.
                # Assume no register or XRAM value survives these calls.
                require(not returns and target not in inside and pc in inside, "Invalid call barrier")
                work.append((fall, (), saved, {}, (ALL,) * len(SCRATCH)))
                continue
            continuation = returns + ((fall, len(saved)),)
            # A top-level transfer that returns outside the region may
            # revisit the store only through a checked entry.
            if not returns and target in inside and fall not in inside and not saved:
                continuation = ()
            work.append((target, continuation, saved, before, memory))
            continue
        if row.opcode in JUMPS:
            work.append((target, returns, saved, before, memory))
            continue
        after = transfer(before, d, code)
        if d[0] == 0xC0:
            saved = saved + (at(before, d[1]),)
        elif d[0] == 0xD0:
            require(saved and (not returns or returns[-1][1] < len(saved)), "Unbalanced pop")
            put(after, d[1], saved[-1])
            saved = saved[:-1]
        elif d[0] in (0xF0, 0xE0):
            if pc in region.stores:
                require(HI in before, f"Unknown page at {pc:04x}")
                observed[pc].update((h << 8) | l for h in before[HI] for l in at(before, LO))
            memory = scratch(before, after, memory, d[0] == 0xF0)
        if target is not None:
            taken, after = branches(after, d)
            if taken is not None:
                work.append((target, returns, saved, taken, memory))
        if after is not None:
            work.append((fall, returns, saved, after, memory))
    require(observed.keys() == set(region.stores), "Missing target write")
    return observed


def input_stage(links, code):
    """Bound the USB input mirror even for an arbitrary offset and byte count."""
    for pc, dest in links:
        require(not 0x917C < dest < 0x91B9 or 0x917C <= pc < 0x91B9, "Unexpected input mirror entry")
    bytes_at(code, 0x917C, "aa82 900a13 e0 24c7 f8 e4 3409 f9 900a0f e0 fd 900a0d e0 fb a3 e0 fc")
    bytes_at(code, 0x9196, "8b82 8c83 e0 0b bb0001 0c 8a82 758310 f0 bac000 0a 500a")
    bytes_at(code, 0x91AC, "8882 8983 f0 08 b80001 09 ddde 22")
    # R1:R0 starts at 09c7 + an unsigned byte. DJNZ R5 allows at most
    # 256 iterations, each with at most one increment after the store.
    return set(range(0x9C7, 0x9C7 + 255 + 255 + 1))


def check(rows, tables, code, entry, irq, protected):
    require(set(SCRATCH) <= set(irq["scratch_write_excluded"]), "Missing IRQ protection for local stores")
    links = tuple(edges(rows, tables)) + ((-1, entry),)
    result = {0x91B0: input_stage(links, code)}
    require(result[0x91B0].isdisjoint(protected), "Input mirror aliases protected XRAM")
    for region in REGIONS:
        values = evaluate(rows, code, links, region)
        require(result.keys().isdisjoint(values), "Duplicate local write proof")
        for pc, addresses in values.items():
            require(addresses and addresses.isdisjoint(protected), f"Potential alias at {pc:04x}")
        result.update(values)
    require(len(result) == 38, "Local store inventory changed")
    return result
