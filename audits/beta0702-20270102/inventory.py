"""Recover pool labels, typed MOVs and shortened loads from the real build."""

from collections import Counter
import re
from linked import IMAGE, UTIL, read, require
import ak820_compact as compact
import ak820_main_asm as assembly

START, LIMIT = 0x0CEC, 0x0D0A
LENGTH = "_send_keyboard_report_report_bytes_10002_492"
LABEL = re.compile(r"^\s*([0-9A-F]{6})\s+\d+\s+(_\w+)::?\s*$")
SYMBOL = re.compile(r"(?<!\w)_\w+")
DEAD = {
    ("_direct_get_status_10000_275", 0),
    ("_ak820_key_override_valid_e_10000_642", 0),
    ("_ak820_key_override_valid_e_10000_642", 1),
    ("_release_PARM_2", 0),
    ("_ak820_layer_refresh_state_10000_380", 0),
    ("_ak820_layer_refresh_mask_10001_381", 0),
    ("_vial_keycode_event_keycode_10000_733", 0),
    ("_vial_keycode_event_keycode_10000_733", 1),
    ("_vial_keycode_event_PARM_2", 0),
    ("_ak820_os_indicator_value_normal_10000_186", 0),
    ("_ak820_os_indicator_value_phase_10000_187", 0),
    ("_get_supported_fixed_out_10000_320", 0),
}


def allocations(build):
    """Match XSEG labels to the original recipe, exact listing and both symbol tables."""
    recipe = read(UTIL / "ak820_storage_recipe.json")
    pooled = [(m, label, size, offset) for m, _, label, size, offset in recipe["objects"] if offset is not None]
    require(
        recipe["bytes"] == 29 and len(pooled) == len({x[1] for x in pooled}) == 283,
        "Unexpected number of original objects",
    )
    require(sum(o[2] for o in pooled) == 456, "Wrong unpooled byte count")
    listing = (build / "dce/quantum/vialrgb.rst").read_text().splitlines()
    labels = [(m[2], int(m[1], 16)) for line in listing if (m := LABEL.fullmatch(line))]
    table = Counter(labels)
    mapping = {
        (m[2], int(m[1], 16))
        for line in (build / IMAGE).with_suffix(".map").read_text().splitlines()
        if (m := re.match(r"^D:\s+([0-9A-Fa-f]+)\s+(_\w+)\s+vialrgb\s*$", line))
    }
    noi = {
        (m[1], int(m[2], 16))
        for line in (build / IMAGE).with_suffix(".noi").read_text().splitlines()
        if (m := re.fullmatch(r"DEF (_\w+) 0x([0-9A-Fa-f]+)", line))
    }
    result = {}
    covered = set()
    for i, (module, name, size, offset) in enumerate(pooled):
        addr = START if name == LENGTH else START + 1 + offset
        require(
            0 <= offset < offset + size <= recipe["bytes"]
            and table[name, addr] == 1
            and (name[:32], addr) in mapping
            and (name, addr) in noi,
            "Wrong XDATA label for " + name,
        )
        # Unique abstract byte identities, outside the 16-bit address space.
        # Each object starts on a separate abstract page. Physical address
        # arithmetic is checked separately, including every shortened load.
        require(size < 256 and (name != LENGTH or size == 1), "Wrong object length")
        result[name] = dict(address=(256 + i) << 8, after=addr, size=size, symbol=name, module=module)
        covered.update(range(addr, addr + size))
    require(covered == set(range(START, LIMIT)), "Pool does not cover the expected bytes")
    return result


def direct_sites(units, objects):
    """Every reference surviving in the linked source must be a named literal."""
    typed = {}
    for module, unit in units.items():
        for k, line in enumerate(unit.source):
            text = line.split(";", 1)[0].strip()
            refs = set(SYMBOL.findall(text)) & objects.keys()
            row = unit.instructions.get(k)
            if row and row.data[0] == 0x90:
                address = int.from_bytes(row.data[1:], "big")
                if START <= address < LIMIT:
                    require(len(refs) == 1, f"Untyped MOV DPTR at {row.address:04x}")
                    (name,) = refs
                    require(
                        row.operand == "dptr,#" + name and address == objects[name]["after"],
                        "Wrong DPTR symbol or relocation for " + name,
                    )
                    typed[row.address] = objects[name]["address"]
                    continue
            if refs:
                require(
                    row is None
                    and (
                        re.fullmatch(r"\.globl\s+_\w+", text)
                        or (module == "quantum/vialrgb.asm" and re.fullmatch(r"_\w+::", text))
                    ),
                    f"Escaped address in {module} line {k + 1}: {text}",
                )
    require(len(typed) == 739, "Unexpected number of direct overlay loads")
    return typed


def unchanged_lines(module, before, after):
    """Follow original line numbers through the explicit assembly edit ranges."""
    sources = dict(zip(assembly.MODULES, assembly.SOURCES, strict=True))
    lines = before.decode().splitlines(keepends=True)
    if module not in sources:
        require(before == after, "Undeclared main edit in " + module)
        return {k: k for k in range(len(lines))}
    change = (UTIL / sources[module]).read_text()
    require(assembly.project(module, before, change) == after, "Wrong final source in " + module)
    pos = 0
    out = []
    for row in change.splitlines()[3:]:
        if not row.startswith("; @replace "):
            out.append(None)
            continue
        first, count = map(int, row.split()[2:])
        out.extend(range(pos, first - 1))
        pos = first - 1 + count
    out.extend(range(pos, len(lines)))
    require(len(out) == len(after.splitlines()), "Source line count mismatch")
    return {i: k for k, i in enumerate(out) if i is not None}


def steps(build, units, objects):
    """Retain the semantic label of loads shortened to INC, DEC and NOP."""
    known = {}
    edits = read(compact.RECIPE)["compact"]["edits"]
    for module, items in edits.items():
        before = (build / "compact-output" / module).read_bytes()
        after = (build / "shortcalls-input" / module).read_bytes()
        index = unchanged_lines(module, before, after)
        lines = before.decode().splitlines()
        delta = 0
        for line, old, new in items:
            dst = line + delta
            delta += len(new.splitlines()) - len(old.splitlines())
            mov = re.fullmatch(r"movdptr,#(_\w+)", re.sub(r"\s+", "", old))
            if not mov or mov[1] not in objects or dst not in index:
                continue
            raw = {"incdptr": b"\xa3", "decdpl": b"\x15\x82", "nop": b"\x00"}.get(re.sub(r"\s+", "", new))
            if raw is None:
                continue
            row = units[module].instructions[index[dst]]
            require(
                lines[dst] == new.rstrip("\n") and row.data == raw and row.address not in known,
                f"Wrong shortened load in {module} line {dst + 1}",
            )
            known[row.address] = objects[mov[1]]["address"]
    # These two INCs are in handwritten replacements. Both transfer from
    # PARM_2 (green or id) to the adjacent PARM_3 (blue or down).
    for module, line, pc, owner, prefix in (
        ("ak820_board.asm", 1229, 0x36B9, "ak820_led_fill", "_rgb_matrix_set_color_all"),
        ("ak820_tapping.asm", 1500, 0x62A6, "layers", "_layers"),
    ):
        row = units[module].instructions[line - 1]
        require(
            row.address == pc and row.data == b"\xa3" and row.function == owner and pc not in known,
            "Unexpected handwritten step in " + owner,
        )
        known[pc] = objects[prefix + "_PARM_3"]["address"]
    require(len(known) == 60, f"Unexpected number of load substitutions: {len(known)}")
    return known
