#!/usr/bin/env python3
"""Offline linked C52 paired EXT_TAP ownership and TT history regression."""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("tap_emitted", ROOT / "tests/ak820_tapping/emitted.py")
tap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tap)


def run(build, sim, output, enabled):
    if not enabled:
        raise ValueError("These cases require the main action set")
    build, sim, output = (Path(p).resolve() for p in (build, sim, output))
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Choose a fresh output directory")
    fw = tap.linked.Firmware(build, sim, output)
    if any(0x2600 <= a < 0x2703 or a >= 0xD700 for a in fw.code):
        raise ValueError("Image overlaps simulator fixture")
    results = []
    a, b, d0, physical, shift, key, d1 = [(0, i) for i in range(7)]

    def fixture(name, combo=0x52C1, dance=0x52C1, second=0x52A2):
        t = tap.Trace(fw, name)
        for off, value, size in ((18, 500, 2), (22, 2, 1), (23, 2, 1), (25, 150, 2)):
            t.commands.append(
                tap.linked.memory("xram", fw.address("_current") + off, list(value.to_bytes(size, "little")))
            )
        t.commands += fw.write("_live_tapping", [200, 0])
        # Keep the physical releases and controls resolvable while TT layer 1 is active.
        for layer in (0, 1):
            for pos, code in (
                (a, 4),
                (b, 5),
                (d0, 0x5700),
                (physical, 0x52A2),
                (shift, 0xE1),
                (key, 7),
                (d1, 0x5701),
            ):
                t.map(pos, code, layer)
        table = bytes((4, 0, 5, 0, 0, 0, 0, 0, combo & 255, combo >> 8))
        t.commands += [tap.linked.memory("rom", 0xDD58, table)] + fw.call("_ak820_combo_reload")
        for slot, code in enumerate((dance, second)):
            data = b"".join(x.to_bytes(2, "little") for x in (code, code, code, code, 20))
            t.commands.append(tap.linked.memory("rom", 0xDDC4 + 10 * slot, data))
        return t

    def event(t, pos, pressed, ms):
        t.commands += fw.write("_timer_count", list((ms & 0xFFFFFFFF).to_bytes(4, "little")))
        t.event(pos, pressed, ms & 0xFFFF)

    def tick(t, ms):
        t.commands += fw.write("_timer_count", list((ms & 0xFFFFFFFF).to_bytes(4, "little")))
        t.tick(ms & 0xFFFF)
        t.commands += fw.call("_ak820_oneshot_tick")

    def down(t, owner, ms):
        if owner == "combo":
            event(t, a, 1, ms - 1)
            event(t, b, 1, ms)
        else:
            event(t, d0 if owner == "dance" else d1, 1, ms - 21)
            tick(t, ms)

    def up(t, owner, ms):
        if owner == "combo":
            event(t, a, 0, ms - 1)
            event(t, b, 0, ms)
        else:
            event(t, d0 if owner == "dance" else d1, 0, ms)

    def macro(t, code=0x52A1):
        t.macro([1, 5, code & 255, code >> 8])

    def consume(t, ms, mask, after, layer=None):
        event(t, key, 1, ms)
        t.check("consume-down", tap.packet(mask, 7), layer)
        event(t, key, 0, ms + 1)
        t.check("consume-up", tap.packet(after), layer)

    def finish(t):
        r = t.run()
        r["pass"] = r.pop("pass_")
        results.append(r)

    if enabled:
        for owner in ("combo", "dance"):
            # First tap leaves history, second is held; macro must retire history
            # without dropping its separate held XOR bit or creating a lock.
            t = fixture("tt-held-interrupted-" + owner)
            down(t, owner, 100)
            up(t, owner, 104)
            down(t, owner, 150)
            t.check("tt-held", tap.packet(), 2)
            macro(t)
            t.check("macro-queued-tt-held", tap.packet(1), 2)
            consume(t, 160, 1, 0, 2)
            up(t, owner, 170)
            t.check("tt-released", tap.packet(), 0)
            down(t, owner, 210)
            up(t, owner, 214)
            t.check("no-inherited-series", tap.packet(), 0)
            tick(t, 1000)
            t.check("no-stale-queue-or-lock", tap.packet(), 0)
            finish(t)

            for generated_code, held_mask in ((0x52A1, 1), (0x52A2, 2)):
                # Same and distinct modifier masks detect incorrect shared-slot release.
                t = fixture(
                    "osm-held-%s-%04x" % (owner, generated_code), combo=generated_code, dance=generated_code
                )
                down(t, owner, 100)
                t.check("owner-held", tap.packet(held_mask))
                macro(t)
                t.check("macro-queued", tap.packet(held_mask | 1))
                consume(t, 140, held_mask | 1, held_mask)
                up(t, owner, 150)
                t.check("real-release", tap.packet())
                tick(t, 1000)
                t.check("no-stale-lock", tap.packet())
                finish(t)

        # Two simultaneous generated slots, one TT and one OSM, survive the borrow.
        for tt_owner in ("combo", "dance"):
            t = fixture(
                "two-generated-" + tt_owner,
                combo=0x52C1 if tt_owner == "combo" else 0x52A2,
                dance=0x52A2 if tt_owner == "combo" else 0x52C1,
            )
            other = "dance" if tt_owner == "combo" else "combo"
            down(t, tt_owner, 100)
            down(t, other, 130)
            t.check("both-held", tap.packet(2), 2)
            macro(t, 0x52B1)
            t.check("both-and-queued", tap.packet(0x12), 2)
            consume(t, 160, 0x12, 2, 2)
            up(t, tt_owner, 170)
            t.check("osm-survives", tap.packet(2), 0)
            up(t, other, 180)
            t.check("released", tap.packet(), 0)
            tick(t, 1000)
            t.check("expired", tap.packet(), 0)
            finish(t)

        for control in ("physical-osm", "shift"):
            t = fixture("physical-control-" + control)
            pos = physical if control == "physical-osm" else shift
            event(t, pos, 1, 100)
            t.check("control-held", tap.packet(2))
            macro(t)
            t.check("both-held", tap.packet(3))
            consume(t, 130, 3, 2)
            event(t, pos, 0, 140)
            t.check("control-released", tap.packet())
            tick(t, 1000)
            t.check("no-stale", tap.packet())
            finish(t)
        t = fixture("ordinary-control")
        event(t, key, 1, 100)
        t.check("key-held", tap.packet(0, 7))
        macro(t)
        event(t, key, 0, 130)
        tick(t, 1000)
        t.check("no-stale", tap.packet())
        finish(t)

    payload = {
        "pass": all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256((build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
        "s51_sha256": hashlib.sha256(sim.read_bytes()).hexdigest(),
        "scope": "Linked C52 ROM fixtures; no hardware, transport, durable storage or IRQ timing",
        "tests": results,
    }
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--sim", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--enabled", action="store_true")
    args = p.parse_args()
    result = run(args.build, args.sim, args.output, args.enabled)
    print("PASS" if result["pass"] else "FAIL", len(result["tests"]), "cases")
    raise SystemExit(0 if result["pass"] else 1)
