#!/usr/bin/env python3
"""Offline linked C52 Escape/Caps Magic regressions; no device access."""

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("physical_model", ROOT / "tests/ak820_classic_input/run.py")
physical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical)
tap = physical.emitted
physical.VALID = {
    tuple(k["matrix"])
    for k in json.loads((ROOT / "keyboards/ajazz/ak820/info.json").read_text())["layouts"]["LAYOUT"]["layout"]
}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def session_cases(fw, current, results):
    fw.symbols["_ec_fixture_current"] = current
    fw.symbol_spaces["_ec_fixture_current"] = "xram"
    key, magic, other = sorted(physical.VALID)[:3]

    def fixture(name, saved=0):
        t = physical.Physical(fw, name, magic=saved)
        t.map(key, 0x29)
        t.map(magic, 0x7022)
        t.map(other, 4)
        return t

    def event(t, pos, down, ms):
        t.commands += fw.write("_timer_count", list(ms.to_bytes(4, "little")))
        t.event(pos, down, ms)

    def state(t, label, value):
        t.check_memory(label, "_keymap_config", 0, list(value.to_bytes(2, "little")))

    def finish(t):
        r = t.run()
        r["pass"] = r.pop("pass_")
        results.append(r)

    def packet(t, op, ident, data=()):
        t.commands += fw.write("_raw_buffer", [0xFE, op, ident, 0, *data] + [0xA5] * (28 - len(data)))
        t.commands += fw.write("_raw_hid_receive_PARM_2", [32]) + fw.call(
            "_raw_hid_receive", fw.address("_raw_buffer")
        )

    def cached(t, record):
        page = list(record) + [0x5A] * 12
        t.commands += [tap.linked.memory("rom", 0xDE80, page)]
        t.commands += (
            fw.write("_page_data", page)
            + fw.write_scalar("_cached_page", 0x780 // 64)
            + fw.write("_page_valid", [1])
        )

    # Changed QSID 21: success is exercised with target already in the simulated cache.
    for saved, target in ((0, 0x21), (0x21, 0)):
        t = fixture(f"qsid21-change-{saved:03x}-{target:03x}", saved)
        t.commands += fw.call("_ak820_magic_configure", saved | 0x800)
        cached(t, physical.record(magic=target))
        packet(t, 11, 21, [target & 255, target >> 8, 0, 0])
        state(t, "applied", target)
        t.check_memory("saved", "_ec_fixture_current", 29, [target & 255, target >> 8])
        finish(t)
    t = fixture("qsid21-unchanged-preserves-session", 0x21)
    t.commands += fw.call("_ak820_magic_configure", 0x821)
    packet(t, 11, 21, [0x21, 0, 0, 0])
    state(t, "unchanged", 0x821)
    finish(t)
    t = fixture("unrelated-write-preserves-session-and-saved-flags", 0x21)
    t.commands += fw.call("_ak820_magic_configure", 0x821)
    rec = physical.record(magic=0x21, oneshot=3)
    cached(t, rec)
    packet(t, 11, 5, [3])
    state(t, "session", 0x821)
    t.check_memory("oneshot-and-magic", "_ec_fixture_current", 22, [3, 5, 0, 200, 0, 0, 0, 0x21, 0])
    finish(t)
    t = fixture("classic-reset-clears-session", 0x21)
    t.commands += fw.call("_ak820_magic_configure", 0x821)
    cached(t, physical.record())
    packet(t, 12, 0)
    state(t, "reset", 0)
    finish(t)
    t = fixture("reject-bit11-saved")
    packet(t, 11, 21, [0, 8, 0, 0])
    t.check_memory("rejected", "_raw_buffer", 0, [255])
    state(t, "unchanged", 0)
    finish(t)
    # EXT_TAP and standalone EXT_DOWN deliver a press; EXT_UP is release only.
    for code in (0x7020, 0x7021, 0x7022):
        for initial in (0, 0x800):
            target = {0x7020: 0x800, 0x7021: 0, 0x7022: initial ^ 0x800}[code]
            for op in (5, 6, 7):
                t = fixture(f"macro-{op}-{code:04x}-{initial:04x}")
                t.commands += fw.call("_ak820_magic_configure", initial)
                t.macro([1, op, code & 255, code >> 8])
                state(t, "mode", target if op in (5, 6) else initial)
                finish(t)
    # Existing saved Caps/Ctrl and Grave/Escape options take priority.
    for saved, source, expected_mod, expected_key in ((1, 0x39, 1, 0), (0x20, 0x29, 0, 0x35)):
        t = fixture(f"priority-{saved:04x}", saved)
        t.map(key, source)
        t.commands += fw.call("_ak820_magic_configure", saved | 0x800)
        event(t, key, 1, 100)
        t.check("priority", tap.packet(expected_mod, *([expected_key] if expected_key else [])))
        event(t, key, 0, 110)
        t.check("release", tap.packet())
        finish(t)
    for initial in (0, 0x800):
        t = fixture(f"held-esc-toggle-{initial:04x}")
        t.commands += fw.call("_ak820_magic_configure", initial)
        event(t, key, 1, 100)
        t.check("down", tap.packet(0, 0x39 if initial else 0x29))
        event(t, magic, 1, 110)
        event(t, magic, 0, 120)
        event(t, key, 0, 130)
        t.check("released", tap.packet())
        event(t, other, 1, 140)
        t.check("next", tap.packet(0, 4))
        event(t, other, 0, 150)
        t.check("empty", tap.packet())
        finish(t)


def settings_cases(build, sim, output, results):
    """Model actual settings page commits, failures and reloads with both One Shot header values."""
    spec = importlib.util.spec_from_file_location("ec_storage", ROOT / "tests/ak820_classic_input/storage.py")
    storage = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(storage)
    for os_enabled in (False, True):
        for fault in (False, True):
            name = f"qsid-storage-oneshot-{int(os_enabled)}-fault-{int(fault)}"
            f = storage.iap.Fixture(build, sim, output, name, ie=0x80)
            try:
                header = storage.HEADER.copy()
                if not os_enabled:
                    header[5] &= ~4
                f.console.command(storage.memory("rom", storage.BASE, header))
                original = list(physical.record()) + [0x5A] * 12
                f.console.command(storage.memory("rom", 0xDE80, original))
                f.call("_eeprom_driver_init")
                f.call("_ak820_oneshot_init")
                f.call("_ak820_settings_init")
                f.write("_vial_unlocked", [1])
                storage.position(f, 1, 0x7020)
                storage.position(f, 2, 0x52A2)
                storage.press(f, 1, 100)
                assert f.symbol("_keymap_config", 2) == [0, 8]
                assert not f.operations and f.read("rom", storage.BASE, 64) == header
                if fault:
                    f.fault_at = 1
                reply = f.packet([0xFE, 11, 21, 0, 0x21, 0, 0, 0])
                assert f.operations and f.healthy() != fault
                if fault:
                    assert not f.ack() and len(f.operations) == 1
                    assert f.read("rom", 0xDE80, 64) == original
                    assert f.symbol("_keymap_config", 2) == [0, 8]
                else:
                    assert f.ack() and reply[0] == 0
                    expected = list(physical.record(magic=0x21)) + [0x5A] * 12
                    assert f.read("rom", 0xDE80, 64) == expected
                    assert f.symbol("_keymap_config", 2) == [0x21, 0]
                    before = len(f.operations)
                    storage.press(f, 1, 150)
                    assert f.symbol("_keymap_config", 2) == [0x21, 8]
                    f.call("_eeprom_driver_init")
                    f.call("_ak820_settings_init")
                    f.call("_ak820_oneshot_init")
                    assert f.symbol("_keymap_config", 2) == [0x21, 0]
                    storage.press(f, 2, 250)
                    assert f.symbol("_ak820_oneshot_mods", 1) == [2 if os_enabled else 0]
                    assert f.healthy() and before == len(f.operations)
                assert f.read("rom", storage.BASE, 64) == header
                results.append({"name": name, "pass": True, "simulated_operations": len(f.operations)})
            finally:
                f.close()


def run(build, sim, output, enabled):
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    if not __debug__ or not enabled:
        raise ValueError("Esc/Caps tests require --enabled with Python assertions")
    safety_path = build / "runtime-safety/summary.json"
    if not safety_path.is_file():
        safety_path = build / "safety.json"
    safety = json.loads(safety_path.read_text())
    paths = {
        "ihx_sha256": build / "ajazz_ak820_vial.ihx",
        "map_sha256": build / "ajazz_ak820_vial.map",
        "mem_sha256": build / "ajazz_ak820_vial.mem",
    }
    hashes = {k: sha(v) for k, v in paths.items()}
    if safety.get("passed") is not True or any(safety.get("identity", {}).get(k) != v for k, v in hashes.items()):
        raise ValueError("Safety report missing, failed, or does not identify this image")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Choose an empty output directory")
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xD700 for a in fw.code):
        raise ValueError("Image overlaps fixture")
    listing = (build / "dce/ak820_settings.rst").read_text()
    matches = re.findall(r"^\s*([0-9A-F]{6})\s+\d+\s+_current:\s*$", listing, re.M)
    if len(matches) != 1:
        raise ValueError("Settings current allocation ambiguous")
    current = int(matches[0], 16)
    a, b, dance, direct, key, other = sorted(physical.VALID)[:6]
    results = []

    def fixture(name, code):
        t = physical.Physical(fw, name)
        for p, c in ((a, 4), (b, 5), (dance, 0x5700), (direct, code), (key, 0x29), (other, 6)):
            t.map(p, c)
        rows = bytearray(80)
        rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8))
        t.commands += [tap.linked.memory("rom", 0xDD58, rows)] + fw.call("_ak820_combo_reload")
        t.commands += [
            tap.linked.memory(
                "rom", 0xDDC4, b"".join(x.to_bytes(2, "little") for x in (code, code, code, code, 20))
            )
        ]
        return t

    def event(t, pos, down, ms):
        t.commands += fw.write("_timer_count", list(ms.to_bytes(4, "little")))
        t.event(pos, down, ms)

    def tick(t, ms):
        t.commands += fw.write("_timer_count", list(ms.to_bytes(4, "little")))
        t.tick(ms)

    def down(t, route, ms, code):
        if route == "physical":
            event(t, direct, 1, ms)
        elif route == "combo":
            event(t, a, 1, ms - 1)
            event(t, b, 1, ms)
        elif route == "dance":
            event(t, dance, 1, ms - 21)
            tick(t, ms)
        else:
            t.encoder(int(route), code)
            event(t, (int(route), 0), 1, ms)

    def up(t, route, ms):
        if route == "physical":
            event(t, direct, 0, ms)
        elif route == "combo":
            event(t, a, 0, ms - 1)
            event(t, b, 0, ms)
        elif route == "dance":
            event(t, dance, 0, ms)
        else:
            event(t, (int(route), 0), 0, ms)

    def state(t, label, value):
        t.check_memory(label, "_keymap_config", 0, [value & 255, value >> 8])

    def finish(t):
        r = t.run()
        r["pass"] = r.pop("pass_")
        results.append(r)

    routes = ("physical", "combo", "dance", "252", "253")
    for route in routes:
        for code, initial, target in (
            (0x7020, 0, 0x800),
            (0x7020, 0x800, 0x800),
            (0x7021, 0x800, 0),
            (0x7021, 0, 0),
            (0x7022, 0, 0x800),
            (0x7022, 0x800, 0),
        ):
            t = fixture(f"{route}-{code:04x}-{initial:04x}", code)
            t.commands += fw.call("_ak820_magic_configure", initial)
            down(t, route, 100, code)
            state(t, "down", target)
            up(t, route, 110)
            state(t, "up", target)
            down(t, route, 150, code)
            target2 = (target ^ 0x800) if code == 0x7022 else target
            state(t, "second-down", target2)
            up(t, route, 160)
            state(t, "second-up", target2)
            # Session state must leave the QS v4 record and layer state untouched.
            t.commands += fw.dump("settings", "xram", current, 52)
            t.expected.append(("settings", "_fixture_settings", list(physical.record())))
            fw.symbols["_fixture_settings"] = current
            fw.symbol_spaces["_fixture_settings"] = "xram"
            t.check("selector", layer=0)
            finish(t)
    # Positive controls validate the same dispatcher and modifier-prefix fixture
    # using the existing Grave/Esc option.
    for keycode, usage, mod in ((0x29, 0x35, 0), (0x0129, 0x35, 1), (6, 6, 0)):
        t = fixture(f"control-{keycode:04x}", 0x7020)
        t.map(key, keycode)
        t.commands += fw.call("_ak820_magic_configure", 0x20)
        event(t, key, 1, 100)
        t.check("press", tap.packet(mod, usage))
        event(t, key, 0, 110)
        t.check("release", tap.packet())
        finish(t)
    for code, usage, mod in (
        (0x29, 0x39, 0),
        (0x39, 0x29, 0),
        (0x82, 0x29, 0),
        (6, 6, 0),
        (0x0129, 0x39, 1),
        (0x2129, 0x39, 0),
    ):
        t = fixture(f"remap-{code:04x}", 0x7020)
        t.map(key, code)
        down(t, "physical", 100, 0x7020)
        up(t, "physical", 110)
        event(t, key, 1, 150)
        if code == 0x2129:
            event(t, key, 0, 160)
            t.check("release", tap.packet())
        else:
            t.check("press", tap.packet(mod, usage))
            event(t, key, 0, 160)
            t.check("release", tap.packet())
        r = t.run()
        r["pass"] = r.pop("pass_")
        if code == 0x2129:
            r["pass"] &= tap.packet(0, usage) in r["hid_send_trace"]
        results.append(r)
    for command, low, keycode, expected, mod in ((0x7000, 1, 0x39, 0, 1), (0x700C, 32, 0x29, 0x35, 0)):
        t = fixture(f"precedence-{command:04x}", 0x7020)
        down(t, "physical", 100, 0x7020)
        up(t, "physical", 110)
        t.map(direct, command)
        down(t, "physical", 120, command)
        up(t, "physical", 130)
        state(t, "flags", 0x800 | low)
        t.map(key, keycode)
        event(t, key, 1, 150)
        t.check("press", tap.packet(mod, *([expected] if expected else [])))
        event(t, key, 0, 160)
        t.check("release", tap.packet())
        finish(t)
    session_cases(fw, current, results)
    settings_cases(build, sim, output, results)
    if any(sha(p) != hashes[k] for k, p in paths.items()):
        raise ValueError("Image changed during run")
    result = {
        "pass": all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashes["ihx_sha256"],
        "map_sha256": hashes["map_sha256"],
        "s51_sha256": sha(sim),
        "safety_sha256": sha(safety_path),
        "scope": "Offline linked C52 simulator; no hardware, USB or durable storage evidence",
        "physical_device_commands": 0,
        "hardware_validated": False,
        "tests": results,
    }
    (output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "pass": result["pass"],
                "cases": len(results),
                "failed": [r["name"] for r in results if not r["pass"]],
            }
        )
    )
    return result["pass"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("build", "sim", "output"):
        p.add_argument("--" + n, type=Path, required=True)
    p.add_argument("--enabled", action="store_true", required=True)
    x = p.parse_args()
    raise SystemExit(0 if run(x.build, x.sim, x.output, x.enabled) else 1)
