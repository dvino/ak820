#!/usr/bin/env python3
"""Offline linked C52 Space Cadet EXT_TAP ownership regressions.

run(build, sim, output, enabled) follows macro_aux_tests.py. Output must be empty.
"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("physical_model", ROOT / "tests/ak820_classic_input/run.py")
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)
tap = model.emitted
model.VALID = {
    tuple(k["matrix"])
    for k in json.loads((ROOT / "keyboards/ajazz/ak820/info.json").read_text())["layouts"]["LAYOUT"]["layout"]
}


def ext(code, op=5):
    return [1, op, code & 255, code >> 8]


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
    pos = sorted(model.VALID)[0]
    results = []
    for code in range(0x7C18, 0x7C1F):
        shift, usage = (0, 0x28) if code == 0x7C1E else (32, 0x27) if code & 1 else (2, 0x26)
        for owner in ("physical-mod", "physical-modded", "macro-modded"):
            for held in (2, 32):
                t = model.Physical(fw, f"cadet-{code:04x}-{owner}-{held:02x}")
                modcode = 0xE1 if held == 2 else 0xE5
                modded = 0x0204 if held == 2 else 0x1204
                key = () if owner == "physical-mod" else (4,)
                base = tap.packet(held, *key)
                # Shift is an independent existing owner; tap adds its own shift
                # only while producing the requested parenthesis. Enter adds none.
                during = tap.packet(held | shift, *key, usage)
                after_key = tap.packet(held | shift, *key)
                expected = [tap.packet(held)]
                if key:
                    expected.append(base)
                if shift and (held | shift) != held:
                    expected.append(after_key)
                expected.extend((during, after_key))
                if shift and (held | shift) != held:
                    expected.append(base)
                if key:
                    expected.append(tap.packet(held))
                expected.append(tap.packet())
                if owner.startswith("physical"):
                    t.map(pos, modcode if owner == "physical-mod" else modded)
                    t.event(pos, True, 50)
                    t.check("owner-before", base)
                    t.macro(ext(code))
                    t.check("owner-after", base)
                    t.event(pos, False, 70)
                else:
                    t.macro(ext(modded, 6) + ext(code) + ext(modded, 7))
                t.check("released", tap.packet())
                r = t.run()
                r["expected_hid_send_trace"] = expected
                r["pass_"] &= r["hid_send_trace"] == expected
                r["pass"] = r.pop("pass_")
                results.append(r)
    payload = {
        "pass": all(r["pass"] for r in results),
        "enabled": bool(enabled),
        "image_sha256": hashlib.sha256(fw.image.read_bytes()).hexdigest(),
        "map_sha256": hashlib.sha256((build / "ajazz_ak820_vial.map").read_bytes()).hexdigest(),
        "s51_sha256": hashlib.sha256(sim.read_bytes()).hexdigest(),
        "scope": "Offline linked C52 ROM fixtures; not hardware, USB, IRQ timing or durable storage",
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
