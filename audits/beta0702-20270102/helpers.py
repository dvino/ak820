"""Reapply the audited preimages and register, mask and tail guards to beta.2."""

from collections import Counter
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from linked import ROOT, IMAGE, digest, read, require, short
from startup import validate_paths

FOLDS = ROOT / "audits/ak820-outlined-20270102"
SAVES = ROOT / "audits/ak820-preserved-20270101"
sys.path.insert(0, str(FOLDS))
import run_helpers as base
import mask_guards

# Only the .inc line positions have moved. The actual calls, targets,
# next-address increments and intervening instructions must still match.
LOAD_SHIFT = {"quantum/vial.asm": 3, "quantum/vialrgb.asm": -10}
JUMP_SHIFT = {
    "td_prepare": 5,
    "get_record_keycode": -12,
    "rgb_matrix_get_suspend_state": 94,
    "pre_process_record_quantum": -11,
    "clear_reactive": -10,
    "mark_dirty": -14,
    "decode_keycode": 3,
    "dynamic_keymap_macro_set_buffer": 3,
    "ak820_print_blocked": 2,
}
REFS = "8ac7b14489979acf0b980319dda5943a7a60cdd62217a0bf187b2756b136781e"


def instance(name):
    """Use a private set of line positions without modifying the original audit."""
    spec = importlib.util.spec_from_file_location(name, FOLDS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def frozen(folder, identity, field):
    path = folder / "results.json"
    require(short.digest(path) == identity, "Wrong audited transform input")
    return read(path)[field]


def aliases(units, symbols, entries, folds):
    names = base.suffix.aliases(folds)
    refs = base.suffix.references(units, symbols, names, folded=True)
    require(digest(refs) == REFS, "Incoming suffix reference changed")
    for record in folds:
        for name in record["names"]:
            expected = Counter((k, f) for k, _, f in record["references"][name])
            if name == "_ak820_outline_0092":
                expected["ak820_combo.asm", "ak820_combo_process"] -= 1
                expected["ak820_combo.asm", "ak820_combo_before"] += 1
            if name in ("_ak820_outline_0066", "_ak820_outline_0139"):
                # The register ABI removes one Vial scratch round trip.
                expected["quantum/vial.asm", "vial_keycode_event"] -= 1
            require(expected == Counter((k, f) for k, _, f in refs[name]), "Suffix caller changed")
            record["references"][name] = refs[name]
    live = instance("suffix")
    live.SITES = tuple(v for v in live.SITES if v[0] not in (138, 203))
    return live.verify(units, symbols, entries, folds)


def preimages(build, changes):
    """Use the production .lst files, including the original unmodified calls."""
    with TemporaryDirectory() as name:
        work = Path(name)
        for path in [
            *build.glob("ajazz_ak820_vial.*"),
            build / "dce",
            build / "configuration-report.json",
            build / "build-report.json",
        ]:
            (work / path.name).symlink_to(path.resolve())
        (work / "shortcalls-input").symlink_to((build / "storage-output").resolve())
        (work / "dce-input").symlink_to((build / "register-saves-output").resolve())
        # The verifier uses only linked listings. No simulation is requested.
        result = base.preimages.prove(work, build, None, work, changes)
        require(
            result == dict(helpers=210, normal=1438, tail=22, inline_loads=15),
            "Unexpected outline preimage coverage",
        )
        return result


def verify(build, units, symbols, code, tables, stack, boot):
    changes = frozen(FOLDS, "cbc25befdfba04b553f3bfc6ae41cefdbf075cd1ae19f364d75a4f79c4296a59", "transforms")
    pairs = frozen(SAVES, "f45e72be4158110f39461f2df6ca735b08bb7f977502ac273f427e25c5d491be", "pairs")
    entries = base.preserved._entries(units, symbols, code)
    labels = base.xdata(build / "dce")
    require(
        labels[("quantum/repeat_key.asm", "_processing_repeat_count")] == 0xFF1, "Repeat count allocation changed"
    )
    base.preserved.verify_final(units, dict(symbols), pairs, code=code)
    sites = {}
    sites["register_calls"] = {units[m].instructions[i - 1].address for m, _, _, i, _, _ in base.preserved.SITES}
    loads = instance("helper_dptr")
    loads.WINDOWS = tuple(
        (name, fn, line + LOAD_SHIFT.get(name, 0), spec) for name, fn, line, spec in loads.WINDOWS
    )
    pointers = [
        dict(
            row,
            line=row["line"] + LOAD_SHIFT.get(row["module"], 0),
            anchor_line=row["anchor_line"] + LOAD_SHIFT.get(row["module"], 0),
        )
        for row in changes["pointer"]
    ]
    sites["increments"] = loads.verify(units, entries, labels, pointers)
    # Retiring 0059 and 0160 restores two stand-alone register transfers.
    restored = {
        row["retained"]: row
        for row in changes["folds"]
        if row["retained"] in ("_ak820_outline_0059", "_ak820_outline_0160")
    }
    require(
        len(restored) == 2 and all(label not in symbols for label in restored), "Unexpected retired suffix host"
    )
    bodies = set()
    for rec in restored.values():
        addresses = {symbols[k] for k in rec["names"]}
        require(len(addresses) == 1, "Aliases to restored helper do not agree")
        addr = addresses.pop()
        block = base.suffix.block(base.preserved._index(units), addr, entries, rec["helper"], rec["encoding"])
        require(
            not entries.intersection({row.address for _, _, row in block[1:]}),
            "Unexpected middle entry in restored helper",
        )
        bodies.update(r.address for _, _, r in block)
    sites["restored"] = bodies
    changes["folds"] = [row for row in changes["folds"] if row["retained"] not in restored]
    sites["suffixes"] = aliases(units, symbols, entries, changes["folds"])
    tails = instance("tail_calls")
    tails.SITES = tuple(
        (name, fn, helper, line + JUMP_SHIFT.get(fn, 0), ret + JUMP_SHIFT.get(fn, 0))
        for name, fn, helper, line, ret in tails.SITES
    )
    jumps = [
        dict(
            row,
            line=row["line"] + JUMP_SHIFT.get(row["function"], 0),
            ret_line=row["ret_line"] + JUMP_SHIFT.get(row["function"], 0),
        )
        for row in changes["tail"]
    ]
    folded = {rec["helper"]: rec["retained"] for rec in changes["folds"]}
    sites["tails"] = tails.verify(units, symbols, entries, jumps, folded)
    masks = instance("mask_data")
    require(
        masks.TABLES["_pin_to_pinmask"] == ("lib/ch555/gpio.asm", ())
        and changes["constants"]["references"]["_pin_to_pinmask"] == [],
        "Unexpected original mask reader",
    )
    require(
        masks.TABLES["_dm_masks"] == ("ak820_dynamic_macro.asm", (674, 1447))
        and changes["constants"]["references"]["_dm_masks"]
        == [["ak820_dynamic_macro.asm", 674], ["ak820_dynamic_macro.asm", 1447]],
        "Unexpected original dynamic macro references",
    )
    masks.TABLES["_dm_masks"] = ("ak820_dynamic_macro.asm", (674, 1449))
    changes["constants"]["references"]["_dm_masks"][1][1] = 1449
    masks.TABLES["_pin_to_pinmask"] = ("quantum/vial.asm", (1690,))
    changes["constants"]["references"]["_pin_to_pinmask"] = [["quantum/vial.asm", 1690]]
    sites["mask_data"] = masks.verify(units, symbols, code, changes["constants"])
    sites["mask_guards"] = mask_guards.check(units, symbols, code, entries, tables)
    import vial_mask

    sites["vial_mask"], indices = vial_mask.check(units, symbols, code, entries, tables)
    require(len(indices) == 18, "Wrong Vial mask admission")
    mask_guards.check_exports(build / "dce")
    protected = set().union(*sites.values())
    require(
        stack["identity"] == boot["identity"]
        and stack["identity"]["ihx_sha256"] == short.digest(build / IMAGE)
        and stack["identity"]["map_sha256"] == short.digest((build / IMAGE).with_suffix(".map")),
        "Unbound startup evidence",
    )
    starts = validate_paths(stack, boot, set(base.preserved._index(units)), code, symbols, protected)
    return dict(
        pairs=len(pairs),
        preimages=preimages(build, changes),
        pcs={k: len(v) for k, v in sites.items()},
        startup=starts,
        protected_sha256=digest({k: sorted(v) for k, v in sites.items()}),
    )
