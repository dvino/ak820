#!/usr/bin/env python3
"""Summarize retained offline experiments from 2027-01-02. No firmware or device access is needed for replay of the release tests."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "qmk-8051-ak820/util"))
from pack_ak820 import read_ihex
from cpu_inputs import module_sources, sha

# These are the experiment directory names in the preserved build tree.
TRIALS = {
    "helper-final-0102/shared": "shared helpers before layer lighting",
    "helper-verified-0102/shared": "shared helpers with the final replay guards",
    "rgb-scalar-0102": "lighting with separate color code",
    "rgb-shared-0102": "lighting with slower shared code",
    "rgb-fast-0102": "lighting with shared output",
    "rgb-mix-0102": "shared output and compact layer lookup",
    "event-c-0102": "additional actions and macro event preservation",
    "vm-control1-0102": "relink control for branch and table comparisons",
    "vm-via2-0102": "indirect routing through existing long jumps",
    "vm-via3-0102": "restrict indirect routing to less frequent sites",
    "vm-cond2-0102": "invert guarded conditional branches",
    "vm-geometry1-0102": "derive LED row coordinates",
    "vm-response1-0102": "compact supported-mode response",
    "vm-modes2-0102": "common mode table, response and coordinates",
    "vm-mix1-0102": "combine branch, mode and coordinate changes",
    "vm-swap2-0102": "exchange two equal-sized helpers",
    "vm-sc6-0102": "generated Space Cadet actions",
    "vm-lease2-0102": "temporary Caps Word language and macro controls",
    "vm-osm2-0102": "extended Vial actions including One Shot modifiers",
    "vm-ec2-0102": "Esc and Caps Lock swap with slower Vial reads",
    "vm-ec3-0102": "Esc and Caps Lock swap with reordered tests",
}


def read(path):
    return json.loads(path.read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def measure(path):
    data = read(path)
    pairs = [tuple(pair) for case in data["cases"].values() for pair in case["cycles"].values()]
    reads = list(data["vial_reads"].values())
    slower = [b - a for a, b in pairs if a < b]
    faster = sum(a > b for a, b in pairs)
    equal = sum(a == b for a, b in pairs)
    require(
        len(pairs) == 1377
        and len(reads) == 24
        and data["frames"] == 303
        and faster == data["faster"]
        and equal == data["equal"]
        and len(slower) == len(data["slower"]),
        "Unexpected model coverage",
    )
    return dict(
        control=data["images"][0],
        candidate=data["images"][1],
        raw_sha256=sha256(path.read_bytes()).hexdigest(),
        faster=faster,
        equal=equal,
        slower=len(slower),
        largest_increase=max(slower, default=0),
        vial_faster=sum(a > b for a, b in reads),
        vial_equal=sum(a == b for a, b in reads),
        vial_increases=sorted(b - a for a, b in reads if a < b),
    )


def trial_inputs(path):
    names = (
        "ajazz_ak820_vial.ihx",
        "safety.json",
        "short-calls.json",
        "build-report.json",
        "rgb-usb/results.json",
        "pairs.json",
    )
    return {name: sha(path / name) for name in names if (path / name).is_file()}


def trial(path, description):
    inputs = trial_inputs(path)
    image = path / "ajazz_ak820_vial.ihx"
    binary = read_ihex(image)
    digest = sha256(image.read_bytes()).hexdigest()
    proof = read(path / "safety.json")
    calls = read(path / "short-calls.json")
    report = read(path / "build-report.json")
    require(
        proof["passed"]
        and proof["whole_program_stack_qualified"]
        and proof["unresolved_roots"] == []
        and not proof["physical_device_commands"]
        and not proof["hardware_validated"]
        and proof["identity"]["ihx_sha256"]
        == report["identity"]["ihx_sha256"]
        == calls["final_image_sha256"]
        == digest,
        "Invalid experimental identity or runtime result",
    )
    require(
        calls["final_occupied_bytes"] == len(binary) == calls["baseline_occupied_bytes"] - calls["saved_bytes"],
        "Byte count disagrees with linked image",
    )
    row = dict(
        experiment=description,
        ihx_sha256=digest,
        code=len(binary),
        stack=proof["stack_bound"],
        xram=report["resources"]["xram"]["bytes"],
        short_transfers=calls["saved_bytes"],
    )
    timing = path / "rgb-usb/results.json"
    if timing.exists():
        row["timing"] = measure(timing)
        require(row["timing"]["candidate"] == digest, "Timing belongs to another image")
    if (path / "pairs.json").is_file():
        row["changed_branches"] = len(read(path / "pairs.json"))
    require(inputs == trial_inputs(path), "Experiment files changed during replay")
    row["inputs_sha256"] = inputs
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiments", type=Path, required=True, help="Directory with retained experimental builds"
    )
    parser.add_argument("--output", type=Path, required=True, help="New JSON file")
    args = parser.parse_args()
    before = module_sources(__file__)
    results = [trial(args.experiments / ("va-" + name), description) for name, description in TRIALS.items()]
    require(before == module_sources(__file__), "Summary sources changed during replay")
    data = dict(
        format="ak820-size-trials-1",
        source_sha256=before,
        release_approved=False,
        hardware_validated=False,
        physical_device_commands=0,
        timing_unit="C52 machine cycles",
        experiments=results,
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
