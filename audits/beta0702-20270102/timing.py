#!/usr/bin/env python3
"""Compare two qualified Main builds under the same C52 simulator, offline."""

from pathlib import Path
import json
import shutil
import sys
import tempfile

from cpu_inputs import ROOT, module_sources, parameters, require, sha, snapshot

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ak820-preserved-20270101"))
import run_layout as layout


def inputs():
    return module_sources(
        __file__,
        (layout.regression.REFERENCE / "measurements.json").relative_to(ROOT).as_posix(),
        layout.regression.rgb_usb.HELPER.relative_to(ROOT).as_posix(),
    )


def main():
    args = parameters(__doc__)
    out = args.output
    sim = args.sim
    before = inputs()
    with tempfile.TemporaryDirectory(prefix="ak820-timing-") as directory:
        left, right = (Path(directory) / n for n in ("control", "candidate"))
        snapshot(args.control, left, "beta1")
        snapshot(args.build, right, "beta2")
        result = layout.regression.timing(left, right, sim)
        require(
            result["faster"] + result["equal"] == 1377
            and not result["slower"]
            and result["frames"] == 303
            and len(result["vial_reads"]) == 24,
            "Unexpected scenario coverage or slower case",
        )
        require(before == inputs(), "Timing inputs changed during replay")
        out.mkdir(parents=True)
        shutil.copyfile(right / "rgb-usb/results.json", out / "timing.json")
        evidence = dict(
            source_sha256=before,
            timing_sha256=sha(out / "timing.json"),
            hardware_validated=False,
            physical_device_commands=0,
        )
        (out / "timing-inputs.json").write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    print("C52 cases", result["faster"], "faster,", result["equal"], "equal,", sha(out / "timing.json"))


if __name__ == "__main__":
    main()
