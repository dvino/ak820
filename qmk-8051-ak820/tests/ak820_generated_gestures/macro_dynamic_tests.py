#!/usr/bin/env python3
"""Offline linked C52 tests for Vial extended dynamic macro controls."""

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("physical_model", ROOT / "tests/ak820_classic_input/run.py")
physical_model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(physical_model)
tap = physical_model.emitted
physical_model.VALID = {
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
    a, b = sorted(physical_model.VALID)[:2]
    results = []
    empty = tap.packet()

    def fixture(name):
        t = physical_model.Physical(fw, name)
        t.map(a, 4)
        t.map(b, 5)
        return t

    def event(t, pos, down, ms):
        t.event(pos, down, ms)

    def press(t, pos, ms):
        event(t, pos, True, ms)
        event(t, pos, False, ms + 1)

    def tick(t, ms):
        t.tick(ms)

    def ext(t, code, ms, op=5):
        t.commands += fw.clock(ms)
        t.macro([1, op, code & 255, code >> 8])

    def mem(t, label, symbol, value, offset=0):
        t.check_memory(label, symbol, offset, value)

    def finish(t):
        r = t.run()
        r["pass"] = r.pop("pass_")
        results.append(r)

    if enabled:
        for slot in (0, 1):
            rec, play = 0x7C53 + slot, 0x7C56 + slot
            lengths = [1, 0] if slot == 0 else [0, 1]
            offset = 508 if slot else 0
            t = fixture(f"ext-slot-{slot + 1}-record-stop-play")
            ext(t, rec, 20)
            press(t, a, 40)
            ext(t, 0x7C55, 60)
            mem(t, "length", "_dm_lengths", lengths)
            mem(t, "recorded", "_dm_taps", [4, 0], offset)
            ext(t, play, 100)
            tick(t, 120)
            t.check("down", tap.packet(0, 4))
            tick(t, 140)
            t.check("up", empty)
            tick(t, 160)
            mem(t, "idle", "_dm_play", [0])
            finish(t)

            t = fixture(f"ext-slot-{slot + 1}-incomplete-and-vial-output")
            ext(t, rec, 20)
            event(t, a, True, 40)
            press(t, b, 50)
            t.commands += fw.clock(65)
            t.macro([1, 1, 6])
            ext(t, 0x7C55, 80)
            event(t, a, False, 90)
            mem(t, "only-complete-physical", "_dm_lengths", lengths)
            mem(t, "completed", "_dm_taps", [5, 0], offset)
            ext(t, play, 110)
            tick(t, 130)
            t.check("only-b", tap.packet(0, 5))
            tick(t, 150)
            t.check("released", empty)
            finish(t)

            for control in range(0x7C53, 0x7C58):
                t = fixture(f"ext-slot-{slot + 1}-control-{control:04x}-during-play")
                ext(t, rec, 20)
                press(t, a, 40)
                ext(t, 0x7C55, 60)
                ext(t, play, 100)
                tick(t, 120)
                t.check("playing", tap.packet(0, 4))
                ext(t, control, 125)
                t.check("still-owned", tap.packet(0, 4))
                mem(t, "still-playing", "_dm_play", [slot + 1])
                mem(t, "not-recording", "_dm_record", [0])
                tick(t, 150)
                t.check("released", empty)
                tick(t, 170)
                mem(t, "retained", "_dm_lengths", lengths)
                finish(t)

            for first in (False, True):
                t = fixture(f"ext-slot-{slot + 1}-physical-owner-first-{int(first)}")
                ext(t, rec, 20)
                press(t, a, 40)
                ext(t, 0x7C55, 60)
                ext(t, play, 100)
                tick(t, 120)
                event(t, a, True, 125)
                if first:
                    event(t, a, False, 129)
                    t.check("macro-owner", tap.packet(0, 4))
                    tick(t, 150)
                    t.check("released", empty)
                else:
                    tick(t, 150)
                    t.check("physical-owner", tap.packet(0, 4))
                    event(t, a, False, 160)
                    t.check("released", empty)
                finish(t)

        for code in range(0x7C53, 0x7C58):
            for op in (6, 7):
                t = fixture(f"primitive-{op}-{code:04x}-ignored")
                ext(t, code, 20, op)
                mem(t, "not-recording", "_dm_record", [0])
                mem(t, "not-playing", "_dm_play", [0])
                mem(t, "empty-slots", "_dm_lengths", [0, 0])
                t.check("empty", empty)
                # A following physical tap must not be captured by an unpaired record.
                press(t, a, 40)
                ext(t, 0x7C55, 60)
                mem(t, "still-empty", "_dm_lengths", [0, 0])
                finish(t)

                t = fixture(f"primitive-{op}-{code:04x}-recording-and-playback")
                ext(t, 0x7C53, 20)
                press(t, a, 40)
                ext(t, code, 45, op)
                press(t, b, 60)
                ext(t, 0x7C55, 80)
                mem(t, "both-physical-taps", "_dm_lengths", [2, 0])
                mem(t, "tap-order", "_dm_taps", [4, 0, 5, 0])
                ext(t, 0x7C56, 100)
                tick(t, 120)
                t.check("playing", tap.packet(0, 4))
                ext(t, code, 125, op)
                t.check("still-owned", tap.packet(0, 4))
                mem(t, "still-playing", "_dm_play", [1])
                mem(t, "not-recording", "_dm_record", [0])
                tick(t, 150)
                t.check("first-up", empty)
                tick(t, 170)
                t.check("second-down", tap.packet(0, 5))
                tick(t, 190)
                t.check("second-up", empty)
                finish(t)

    payload = {
        "pass": bool(results) and all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256((build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
        "s51_sha256": hashlib.sha256(sim.read_bytes()).hexdigest(),
        "scope": "Offline linked C52 with simulator ROM fixtures; no hardware, USB, IRQ timing or durable storage evidence",
        "tests": results,
    }
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    return payload


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("build", "sim", "output"):
        p.add_argument("--" + name, type=Path, required=True)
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
