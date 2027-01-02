#!/usr/bin/env python3
"""Offline linked C52 One Shot macro and IAP contract; no device access.

Standalone CLI; for use in tests/ak820_generated_gestures import run. Dependencies
are the repository's existing tests/ak820_iap/run.py and util/pack_ak820.py.
"""

import argparse
import hashlib
import importlib.util
import json
import re
from pathlib import Path
import traceback


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(build, sim, output, enabled):
    build, sim, output = map(lambda x: Path(x).resolve(), (build, sim, output))
    if not __debug__ or not enabled:
        raise ValueError("One Shot tests require --enabled with Python assertions")
    root = Path(__file__).resolve().parents[2]
    iap = load("iap_model", root / "tests/ak820_iap/run.py")
    pack = load("packer", root / "util/pack_ak820.py")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    image, mapfile = build / "ajazz_ak820_vial.ihx", build / "ajazz_ak820_vial.map"
    listing = build / "dce/ak820_tapping.rst"
    inputs = [
        ("image_sha256", image),
        ("map_sha256", mapfile),
        ("s51_sha256", sim),
        ("tapping_listing_sha256", listing),
    ]
    lang_listing = build / "dce/quantum/process_keycode/process_caps_word.rst"
    language = re.findall(r"^\s*([0-9A-Fa-f]{6})\s+\d+\s+_caps_word_ru::\s*$", lang_listing.read_text(), re.M)
    if len(language) != 1 or int(language[0], 16) >= 128:
        raise ValueError("Missing or ambiguous Caps Word bit")
    langbit = int(language[0], 16)
    inputs.append(("language_listing_sha256", lang_listing))
    identities = {name: sha(path) for name, path in inputs}
    matches = re.findall(r"^\s*([0-9A-Fa-f]{6})\s+\d+\s+_os_disabled:\s*$", listing.read_text(), re.M)
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous linked os_disabled bit in listing")
    disabled_bit = int(matches[0], 16)
    if disabled_bit >= 128:
        raise ValueError("os_disabled is outside bit-addressable IRAM")
    header0 = [0xE6, 0xFE, 0, 1, 0x21, 0x90] + [0] * 31 + [4, 0x20, 8] + [0] * 24
    cases = [
        (code, initial, mode) for code in (0x5A, 0x5B, 0x5C) for initial in (0, 1) for mode in ("single", "next")
    ]
    cases += [
        (code, initial, "fault")
        for code in (0x5A, 0x5B, 0x5C)
        for initial in (0, 1)
        if (1 if code == 0x5A else 0 if code == 0x5B else 1 - initial) != initial
    ]
    cases += [
        (code, initial, mode) for code in (0x5A, 0x5B, 0x5C) for initial in (0, 1) for mode in ("down", "up")
    ]
    results = []
    for code, initial, mode in cases:
        name = f"{code:02x}-{initial}-{mode}"
        f = None
        try:
            f = iap.Fixture(build, sim, output, name, ie=0x80)
            header = header0.copy()
            header[5] |= initial * 4
            f.console.command(iap.emitted.memory("rom", 0xD700, header))
            f.call("_eeprom_driver_init")
            f.call("_ak820_oneshot_init")
            op = {"down": 6, "up": 7}.get(mode, 5)
            body = [1, op, code, 0x7C]
            if mode in ("next", "fault"):
                # Language toggle has no NVM dependency. An unchanged bit
                # after a fault proves that the following action did not run.
                body += [1, 5, 2, 0x7E, 1, 5, 0x5C, 0x7C]
            if mode == "fault":
                # A fault between macro DOWN and UP must not strand the key.
                body = [1, 2, 4, 1, 2, 0xE1] + body + [1, 3, 4, 1, 3, 0xE1]

            def lang():
                return (f.read("iram", 0x20 + langbit // 8, 1)[0] >> (langbit % 8)) & 1

            language_before = lang()
            stream = bytes(body) + bytes(pack.MACRO_COUNT)
            length = pack.macro_stream_length(stream)
            f.console.command(
                iap.emitted.memory("rom", pack.NVM_START + pack.MACRO_BUSY_ADDR, [0, length & 255, length >> 8])
            )
            f.console.command(iap.emitted.memory("rom", pack.NVM_START + pack.MACRO_ADDR, stream[:length]))
            f.call("_ak820_macro_init")
            assert not f.operations, "fixture unexpectedly wrote IAP"
            if mode == "fault":
                f.fault_at = 1
            f.call("_dynamic_keymap_macro_send", 0)
            target = 1 if code == 0x5A else 0 if code == 0x5B else 1 - initial
            expected = initial if mode in ("down", "up", "fault") else (1 - target if mode == "next" else target)
            actual_page = f.read("rom", 0xD700, 64)
            expected_page = header.copy()
            expected_page[5] = (header[5] & ~4) | expected * 4
            assert actual_page == expected_page, (
                f"header mismatch: actual={actual_page!r} expected={expected_page!r}"
            )
            disabled = (f.read("iram", 0x20 + disabled_bit // 8, 1)[0] >> (disabled_bit % 8)) & 1
            assert disabled == 1 - expected, f"published One Shot state incorrect: disabled={disabled}"
            if lang() != (language_before ^ (mode == "next")):
                raise ValueError("Unexpected fallthrough or early stop in macro")
            healthy = f.healthy()
            if mode == "fault":
                if (
                    any(f.symbol("_actual_keyboard_report", 8))
                    or f.symbol("_key_refs", 5)[4]
                    or f.symbol("_owned_mod_refs", 2)[1]
                ):
                    raise ValueError("Macro key or modifier retained after storage failure")
                assert not healthy and len(f.operations) == 1, f"fault not latched or retried: {f.operations!r}"
            else:
                assert healthy, "NVM failure"
                writes_expected = 0 if mode in ("down", "up") else int(target != initial) + int(mode == "next")
                assert (len(f.operations) > 0) == bool(writes_expected), f"wrong IAP activity: {f.operations!r}"
                if mode == "next":
                    # A second toggle proves that the following real action reads
                    # the state published by the preceding action.
                    assert (
                        sum(o["address"] == 0xD700 and o["opcode"] == 0x9A for o in f.operations)
                        == writes_expected
                    ), "incorrect number of header commits"
                if mode == "single" and not writes_expected:
                    assert not f.operations, "idempotent action wrote"
            assert f.pending_post_status is None and f.read("sfr", 0xA8, 1) == [0x80], (
                "incomplete IAP or IE changed"
            )
            result = f.finish(
                {
                    "pass": True,
                    "initial": initial,
                    "target": target,
                    "expected_final": expected,
                    "fault_latched": not healthy,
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
    after = {name: sha(path) for name, path in inputs}
    report = {
        "pass": all(r["pass"] for r in results) and identities == after,
        **identities,
        "inputs_unchanged": identities == after,
        "enabled": enabled,
        "tests": results,
        "limits": "C52 CPU and modeled IAP only; no physical device, real power loss, USB, interrupt timing or physical persistence. A non-storage language toggle distinguishes an early stop from a second suppressed write.",
    }
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "sim", "output"):
        p.add_argument("--" + arg, required=True, type=Path)
    p.add_argument("--enabled", action="store_true")
    args = p.parse_args()
    try:
        result = run(**vars(args))
    except Exception as exc:
        p.exit(2, f"{type(exc).__name__}: {exc}\n")
    raise SystemExit(0 if result["pass"] else 1)
