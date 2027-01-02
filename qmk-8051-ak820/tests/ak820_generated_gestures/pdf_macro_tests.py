#!/usr/bin/env python3
"""Offline linked C52 macro PDF and modeled IAP contract; no device access."""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import traceback


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    if not __debug__ or not enabled:
        raise ValueError("PDF tests require --enabled with Python assertions")
    root = Path(__file__).resolve().parents[2]
    iap = load("iap_model", root / "tests/ak820_iap/run.py")
    pack = load("packer", root / "util/pack_ak820.py")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    listing = build / "dce/quantum/process_keycode/process_caps_word.rst"
    inputs = {
        "image_sha256": build / "ajazz_ak820_vial.ihx",
        "map_sha256": build / "ajazz_ak820_vial.map",
        "s51_sha256": sim,
        "language_listing_sha256": listing,
    }
    hashes = {k: sha(v) for k, v in inputs.items()}
    matches = re.findall(r"^\s*([0-9A-Fa-f]{6})\s+\d+\s+_caps_word_ru::\s*$", listing.read_text(), re.M)
    if len(matches) != 1 or int(matches[0], 16) >= 128:
        raise ValueError("Missing or ambiguous Caps Word language bit")
    langbit = int(matches[0], 16)
    header0 = [0xE6, 0xFE, 0, 1, 0x21, 0x94] + [0] * 31 + [4, 0x20, 8] + [0] * 24
    cases = [
        (0x52E0 + layer, mode)
        for layer in range(6)
        for mode in ("save", "unchanged", "next", "fault", "down", "up")
    ]
    cases += [(code, "neighbor") for code in (0x52DF, 0x52E6)]
    results = []
    for code, mode in cases:
        name = f"{code:04x}-{mode}"
        f = None
        try:
            f = iap.Fixture(build, sim, output, name, ie=0x80)
            target = 1 << (code - 0x52E0) if mode != "neighbor" else None
            initial = target if mode == "unchanged" else (2 if target == 1 else 1)
            header = header0.copy()
            header[3] = initial
            f.console.command(iap.emitted.memory("rom", 0xD700, header))
            f.call("_eeprom_driver_init")
            f.call("_default_layer_set", initial)
            f.call("_eeconfig_read_default_layer")
            assert f.read("sfr", 0x82, 1) == [initial] and not f.operations
            op = {"down": 6, "up": 7}.get(mode, 5)
            # Sentinel detects continuation even when storage is unhealthy.
            body = [1, op, code & 255, code >> 8, 1, 5, 2, 0x7E]
            stream = bytes(body) + bytes(pack.MACRO_COUNT)
            length = pack.macro_stream_length(stream)
            f.console.command(
                iap.emitted.memory("rom", pack.NVM_START + pack.MACRO_BUSY_ADDR, [0, length & 255, length >> 8])
            )
            f.console.command(iap.emitted.memory("rom", pack.NVM_START + pack.MACRO_ADDR, stream[:length]))
            f.call("_ak820_macro_init")

            def lang():
                return (f.read("iram", 0x20 + langbit // 8, 1)[0] >> (langbit % 8)) & 1

            before = lang()
            if mode == "fault":
                f.fault_at = 1
            f.call("_dynamic_keymap_macro_send", 0)
            expected = target if mode in ("save", "unchanged", "next") else initial
            page = header.copy()
            page[3] = expected
            assert f.read("rom", 0xD700, 64) == page, "header page mismatch"
            assert f.symbol("_default_layer_state", 1) == [expected], "published default mismatch"
            if mode == "fault":
                assert not f.healthy() and len(f.operations) == 1, (
                    f"fault not latched or retried: {f.operations!r}"
                )
            assert lang() == (before ^ (mode != "fault")), "sentinel continuation mismatch"
            if mode == "fault":
                pass
            else:
                assert f.healthy(), "storage fault"
                writes = sum(o["address"] == 0xD700 and o["opcode"] == 0x9A for o in f.operations)
                assert writes == int(mode in ("save", "next")), f"wrong commits: {f.operations!r}"
                if mode in ("unchanged", "down", "up", "neighbor"):
                    assert not f.operations, f"unexpected IAP: {f.operations!r}"
                f.call("_eeconfig_read_default_layer")
                assert f.read("sfr", 0x82, 1) == [expected], "cached default mismatch"
                f.call("_eeprom_driver_init")
                f.call("_eeconfig_read_default_layer")
                assert f.read("sfr", 0x82, 1) == [expected], "reinitialized read mismatch"
            assert f.pending_post_status is None and f.read("sfr", 0xA8, 1) == [0x80], (
                "incomplete IAP or IE changed"
            )
            result = f.finish(
                {
                    "pass": True,
                    "initial": initial,
                    "expected": expected,
                    "macro_sha256": hashlib.sha256(stream[:length]).hexdigest(),
                }
            )
            f = None
        except Exception as exc:
            operations = list(f.operations) if f is not None else []
            if f is not None:
                f.close()
            result = {
                "name": name,
                "pass": False,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(),
                "operations": operations,
            }
        results.append(result)
        print(name, "PASS" if result["pass"] else "FAIL", result.get("error", ""), flush=True)
    stable = hashes == {k: sha(v) for k, v in inputs.items()}
    report = {
        "pass": all(r["pass"] for r in results) and stable,
        **hashes,
        "inputs_unchanged": stable,
        "enabled": enabled,
        "tests": results,
        "limits": "Linked C52 and modeled IAP only; no physical device, real power loss, USB, interrupt timing or physical persistence.",
    }
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "sim", "output"):
        p.add_argument("--" + arg, required=True, type=Path)
    p.add_argument("--enabled", action="store_true")
    try:
        result = run(**vars(p.parse_args()))
    except Exception as exc:
        p.exit(2, f"{type(exc).__name__}: {exc}\n")
    raise SystemExit(0 if result["pass"] else 1)
