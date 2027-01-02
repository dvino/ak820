"""Bind the offline controller checks to the two qualified release inputs."""

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
QMK = ROOT / "qmk-8051-ak820"
sys.path[:0] = [str(ROOT / "tools/installer"), str(QMK / "util")]
from ak820_ci_authorization import symbols_sha256
from ak820_release_manifest import HOST_FILES

IMAGE = "ajazz_ak820_vial.ihx"
SYMBOLS = {
    "beta1": "48816658cc608937c3d1641336c8b531e391f4eca14fd32758333a0f1b0bc4cb",
    "beta2": "aee39a5ce27cf17801c02f4cb56753c7394d6c1f90c5fc7a06fb16fc818714e8",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sources(runner, *extra):
    """Hash the host bundle and the offline harness, including dynamic imports."""
    return module_sources(
        runner,
        "qmk-8051-ak820/tests/ak820_iap/run.py",
        "qmk-8051-ak820/tests/ak820_emitted/run.py",
        *HOST_FILES,
        *extra,
    )


def module_sources(runner, *extra):
    """Include the runner, imported local Python modules and named non-module inputs."""
    names = {
        Path(__file__).resolve().relative_to(ROOT).as_posix(),
        Path(runner).resolve().relative_to(ROOT).as_posix(),
        *extra,
    }
    for module in tuple(sys.modules.values()):
        filename = getattr(module, "__file__", None)
        if filename and Path(filename).suffix == ".py":
            source = Path(filename).resolve()
            if source.is_relative_to(ROOT) and not source.is_relative_to(QMK / ".venv"):
                names.add(source.relative_to(ROOT).as_posix())
    return {name: sha(ROOT / name) for name in sorted(names)}


def fixture():
    spec = importlib.util.spec_from_file_location("offline_iap", QMK / "tests/ak820_iap/run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parameters(description, *, control=True):
    parser = argparse.ArgumentParser(description=description)
    if control:
        parser.add_argument("--control", type=Path, required=True, help="Qualified beta.1 Main directory")
    parser.add_argument("--build", type=Path, required=True, help="Qualified beta.2 Main directory")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the results")
    parser.add_argument("--toolchain", type=Path, default=ROOT / "toolchains/sdcc-4.6.0")
    args = parser.parse_args()
    args.sim = args.toolchain.resolve() / "bin/s51"
    args.output = args.output.resolve()
    sources = (args.control, args.build) if control else (args.build,)
    require(__debug__ and sha(args.sim) == SIMULATOR, "Use the pinned simulator with Python assertions enabled")
    require(
        not args.output.exists() and all(not args.output.is_relative_to(b.resolve()) for b in sources),
        "Use a fresh output directory outside the builds",
    )
    return args


SIMULATOR = "61b7a6a84d3f5702c7e45df5b019cf0610d13f9d74046e69820291290d1e5cdd"
CONFIG = "16b5733f35c2863f6cb7f67c7fc738e83c787fd1755bc2ec6dba10adc19a6435"
CONTROL = "812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b"
CANDIDATE = "e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661"


def snapshot(source, dest, version):
    """Use only the artifacts authenticated by the completed build and safety check."""
    image, stack = {"beta1": (CONTROL, 170), "beta2": (CANDIDATE, 169)}[version]
    proof = json.loads((source / "runtime-safety/summary.json").read_bytes())
    identity = proof["identity"]
    require(
        proof["whole_program_stack_qualified"]
        and proof["passed"]
        and not proof["unresolved_roots"]
        and proof["stack_bound"] == stack
        and proof["stack_capacity"] == 176
        and proof["simulator_sha256"] == SIMULATOR
        and identity["profile"] == "main"
        and identity["configuration_sha256"] == CONFIG
        and identity["ihx_sha256"] == image,
        "Unexpected Main runtime evidence",
    )
    dest.mkdir()
    for key, name in (
        ("build_report", "build-report.json"),
        ("ihx", IMAGE),
        ("map", Path(IMAGE).with_suffix(".map")),
        ("mem", Path(IMAGE).with_suffix(".mem")),
    ):
        shutil.copyfile(source / name, dest / name)
        require(sha(dest / name) == identity[key + "_sha256"], "Build artifact changed: " + str(name))
    require(symbols_sha256(dest / "ajazz_ak820_vial.map") == SYMBOLS[version], "Unexpected symbol inventory")
    report = json.loads((dest / "build-report.json").read_bytes())
    listings = Counter(i["sha256"] for i in report["artifacts"] if i["path"].endswith(".rst"))
    require(listings, "No linked listings in the build report")
    for path in sorted((source / "dce").rglob("*.rst")):
        target = dest / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        listings[sha(target)] -= 1
    require(all(v == 0 for v in listings.values()), "Missing or unexpected relocated listing")
