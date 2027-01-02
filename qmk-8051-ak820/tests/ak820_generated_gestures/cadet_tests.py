#!/usr/bin/env python3
"""Offline C52 generated Space Cadet regression. No hardware access."""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("cadet_physical", ROOT / "tests/ak820_classic_input/run.py")
physical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical)
tap = physical.emitted
physical.VALID = {
    tuple(k["matrix"])
    for k in json.loads((ROOT / "keyboards/ajazz/ak820/info.json").read_text())["layouts"]["LAYOUT"]["layout"]
}


def run(build, sim, output, enabled):
    if not enabled:
        raise ValueError("These cases require the main action set")
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Choose an empty output directory")
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xD700 for a in fw.code):
        raise ValueError("Image overlaps simulator fixture")
    a, b, d0, d1, mod, other = sorted(physical.VALID)[:6]
    results = []

    def fixture(name, code):
        t = physical.Physical(fw, name)
        for pos, key in ((a, 4), (b, 5), (d0, 0x5700), (d1, 0x5701), (mod, 0xE1), (other, 6)):
            t.map(pos, key)
        rows = bytearray(80)
        rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, code & 255, code >> 8))
        t.commands += [tap.linked.memory("rom", 0xDD58, rows)] + fw.call("_ak820_combo_reload")
        dance = b"".join(x.to_bytes(2, "little") for x in (code,) * 4 + (20,))
        for slot in (0, 1):
            t.commands += [tap.linked.memory("rom", 0xDDC4 + 10 * slot, dance)]
        return t

    def event(t, pos, down, ms):
        t.event(pos, down, ms & 0xFFFFFFFF)

    def tick(t, ms):
        t.tick(ms & 0xFFFFFFFF)

    def down(t, route, ms):
        if route == "combo":
            event(t, a, 1, ms - 1)
            event(t, b, 1, ms)
        else:
            event(t, d0 if route == "td0" else d1, 1, ms - 21)
            tick(t, ms)

    def up(t, route, ms):
        if route == "combo":
            event(t, a, 0, ms - 1)
            event(t, b, 0, ms)
        else:
            event(t, d0 if route == "td0" else d1, 0, ms)

    def finish(t, pulse=None, forbidden=()):
        r = t.run()
        r["pass"] = r.pop("pass_")
        # Observe the actual host-send callback, including transient down/up reports.
        trace = r["hid_send_trace"]

        def contains(p):
            return list(p) in trace

        if pulse is not None:
            r["pulse_expected"] = pulse
            r["pulse_seen"] = contains(pulse)
            r["pass"] &= r["pulse_seen"]
        r["forbidden_usages"] = list(forbidden)
        r["forbidden_seen"] = any(any(k in x[2:] for k in forbidden) for x in trace)
        r["pass"] &= not r["forbidden_seen"]
        results.append(r)

    if enabled:
        for route in ("combo", "td0"):
            # Positive controls ensure the physical trigger and callback work.
            t = fixture(route + "-basic-control", 0x29)
            down(t, route, 100)
            t.check("down", tap.packet(0, 0x29))
            up(t, route, 110)
            t.check("up", tap.packet())
            finish(t)
            for i, hold in enumerate((1, 16, 2, 32, 4, 64, 32)):
                code = 0x7C18 + i
                usage, shift = (0x28, 0) if i == 6 else (0x27, 32) if i % 2 else (0x26, 2)
                for base in (100, 65531, 0xFFFFFFFB):
                    t = fixture(f"{route}-{code:04x}-tap-{base}", code)
                    down(t, route, base)
                    t.check("immediate-hold", tap.packet(hold))
                    up(t, route, base + 10)
                    t.check("released", tap.packet())
                    finish(t, tap.packet(shift, usage))
                for elapsed in (199, 200):
                    t = fixture(f"{route}-{code:04x}-threshold-{elapsed}", code)
                    down(t, route, 100)
                    t.check("hold", tap.packet(hold))
                    up(t, route, 100 + elapsed)
                    t.check("released", tap.packet())
                    finish(
                        t, tap.packet(shift, usage) if elapsed == 199 else None, () if elapsed == 199 else (usage,)
                    )
            t = fixture(route + "-interrupted", 0x7C18)
            down(t, route, 100)
            event(t, other, 1, 110)
            t.check("hold-and-key", tap.packet(1, 6))
            event(t, other, 0, 111)
            t.check("hold-remains", tap.packet(1))
            up(t, route, 120)
            t.check("released", tap.packet())
            finish(t, forbidden=(0x26,))
            t = fixture(route + "-clear", 0x7C18)
            down(t, route, 100)
            t.commands += fw.call("_clear_keyboard")
            t.check("cleared", tap.packet())
            up(t, route, 110)
            t.check("stale-release", tap.packet())
            finish(t, forbidden=(0x26,))
            t = fixture(route + "-preheld-modifier", 0x7C1A)
            event(t, mod, 1, 70)
            down(t, route, 100)
            up(t, route, 110)
            t.check("physical-owner-remains", tap.packet(2))
            event(t, mod, 0, 120)
            t.check("released", tap.packet())
            finish(t, tap.packet(2, 0x26))
            t = fixture(route + "-remap-held", 0x7C18)
            down(t, route, 100)
            if route == "combo":
                # Change only simulated storage. A real Combo Set clears the
                # active owner before reloading the shared scratch row.
                rows = bytearray(80)
                rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, 0x1C, 0x7C))
                t.commands += [tap.linked.memory("rom", 0xDD58, rows)]
            else:
                data = b"".join(x.to_bytes(2, "little") for x in (0x7C1C,) * 4 + (20,))
                t.commands += [tap.linked.memory("rom", 0xDDC4, data)]
            up(t, route, 310)
            t.check("original-released", tap.packet())
            finish(t, forbidden=(0x26,))
        for first, second in (("td0", "td1"), ("combo", "td0")):
            t = fixture(f"overlap-{first}-{second}", 0x7C18)
            down(t, first, 100)
            down(t, second, 140)
            t.check("both-held", tap.packet(1))
            up(t, first, 310)
            t.check("second-held", tap.packet(1))
            up(t, second, 350)
            t.check("both-released", tap.packet())
            finish(t, forbidden=(0x26,))
        # A+B wins while waiting for A+B+X or A+B+C+X. Extra input
        # can arrive before the dispatcher emits the deferred press.
        for mode in ("unmatched", "nonbasic", "suffix", "released", "tick", "encoder", "modtap"):
            t = fixture("deferred-combo-" + mode, 0x7C18)
            rows = bytearray(80)
            rows[:10] = bytes((4, 0, 5, 0, 0, 0, 0, 0, 0x18, 0x7C))
            rows[10:20] = bytes(
                (4, 0, 5, 0, 6 if mode == "suffix" else 7, 0, 7 if mode == "suffix" else 0, 0, 0x29, 0)
            )
            t.commands += [tap.linked.memory("rom", 0xDD58, rows)] + fw.call("_ak820_combo_reload")
            down(t, "combo", 100)
            t.check("waiting", tap.packet())
            if mode == "unmatched":
                event(t, other, 1, 111)
                t.check("modified", tap.packet(1, 6))
                event(t, other, 0, 112)
            elif mode == "nonbasic":
                event(t, mod, 1, 110)
                t.check("modded", tap.packet(3))
                event(t, mod, 0, 111)
            elif mode == "suffix":
                event(t, other, 1, 111)
                t.check("still-waiting", tap.packet())
                tick(t, 142)
                t.check("replayed", tap.packet(1, 6))
                event(t, other, 0, 145)
            elif mode == "encoder":
                t.encoder(253, 6)
                event(t, (253, 0), 1, 110)
                t.check("wheel", tap.packet(1, 6))
                event(t, (253, 0), 0, 111)
            elif mode == "modtap":
                t.map(other, 0x2108)
                event(t, other, 1, 110)
                event(t, other, 0, 111)
            elif mode == "tick":
                tick(t, 142)
                t.check("settled", tap.packet(1))
            up(t, "combo", 150)
            t.check("up", tap.packet())
            if mode in ("released", "tick"):
                finish(t, tap.packet(2, 0x26))
            else:
                finish(t, forbidden=(0x26,))
        for first, second in (("td0", "td1"), ("combo", "td0"), ("td0", "combo")):
            for latest in (False, True):
                t = fixture(f"overlap-quick-{first}-{second}-{int(latest)}", 0x7C18)
                down(t, first, 100)
                down(t, second, 145)
                t.check("both-held", tap.packet(1))
                up(t, second if latest else first, 158)
                t.check("one-held", tap.packet(1))
                up(t, first if latest else second, 165)
                t.check("both-up", tap.packet())
                # Only the later activation may tap. An earlier Ctrl
                # reference can still be down during that pulse.
                finish(t, tap.packet(3 if latest else 2, 0x26))
                event_count = sum(0x26 in report[2:] for report in results[-1]["hid_send_trace"])
                results[-1]["tap_reports"] = event_count
                results[-1]["pass"] &= event_count == 1
        t = fixture("waiting-dance-resolved-before-next-event", 0x7C18)
        event(t, d0, 1, 70)
        event(t, d0, 0, 71)
        event(t, other, 1, 80)
        t.check("next-key", tap.packet(0, 6))
        event(t, other, 0, 81)
        finish(t, tap.packet(2, 0x26))
        for route in ("combo", "td0"):
            for start in (100, 0xFFFFFFFB):
                t = fixture(f"long-{route}-{start}", 0x7C1E)
                down(t, route, start)
                t.check("right-shift", tap.packet(32))
                up(t, route, start + 65539)
                t.check("released", tap.packet())
                finish(t, forbidden=(0x28,))
        # Check both release orders. A physical Space Cadet is a normal
        # tap-hold key. Let it resolve to a hold before the second press.
        for first in ("physical", "td0"):
            for latest in (False, True):
                t = fixture(f"physical-mixed-{first}-{int(latest)}", 0x7C18)
                t.map(other, 0x7C18)
                if first == "physical":
                    event(t, other, 1, 100)
                    tick(t, 310)
                    t.check("held", tap.packet(1))
                    down(t, "td0", 360)
                else:
                    down(t, "td0", 290)
                    event(t, other, 1, 310)
                sc_first = (first == "td0") != latest
                if sc_first:
                    up(t, "td0", 365)
                    event(t, other, 0, 380)
                else:
                    event(t, other, 0, 365)
                    up(t, "td0", 380)
                t.check("up", tap.packet())
                mask = 3 if latest else 2
                finish(t, tap.packet(mask, 0x26))
                n = sum(0x26 in h[2:] for h in results[-1]["hid_send_trace"])
                results[-1]["tap_reports"] = n
                results[-1]["pass"] &= n == 1
        for kind, other_code, mods, layer in (("osm", 0x52A4, 4, 0), ("tt", 0x52C1, 0, 2)):
            for first in ("td0", "td1"):
                for latest in (False, True):
                    second = "td1" if first == "td0" else "td0"
                    t = fixture(f"mixed-{kind}-{first}-{int(latest)}", 0x7C18)
                    t.map(d0, 1, 1)
                    t.map(d1, 1, 1)
                    dance = b"".join(x.to_bytes(2, "little") for x in (other_code,) * 4 + (20,))
                    t.commands += [tap.linked.memory("rom", 0xDDCE, dance)]
                    down(t, first, 100)
                    down(t, second, 145)
                    t.check("held", tap.packet(1 | mods), layer=layer)
                    # Hold both for a full term so TT and OSM have no tap.
                    left = second if latest else first
                    right = first if latest else second
                    up(t, left, 400)
                    t.check(
                        "one-held", tap.packet(1 if right == "td0" else mods), layer=layer if right == "td1" else 0
                    )
                    up(t, right, 415)
                    t.check("up", tap.packet(), layer=0)
                    finish(t, forbidden=(0x26,))
    payload = {
        "pass": bool(results) and all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256((build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
        "s51_sha256": hashlib.sha256(sim.read_bytes()).hexdigest(),
        "scope": "Offline C52 physical ingress and host-send callback with simulator fixtures; no device, transport, IRQ timing or durable storage evidence",
        "tests": results,
    }
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("build", "sim", "output"):
        p.add_argument("--" + arg, type=Path, required=True)
    p.add_argument("--enabled", action="store_true")
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print(
        json.dumps(
            {
                "pass": result["pass"],
                "cases": len(result["tests"]),
                "failed": [r["name"] for r in result["tests"] if not r["pass"]],
            }
        )
    )
    raise SystemExit(not result["pass"])
