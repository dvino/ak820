"""Shared paths and checks for the exact release image."""
import importlib.util
from pathlib import Path
import sys

QMK = Path(__file__).absolute().parents[2]
sys.path.insert(0, str(QMK.parent / 'tools'))
import configure_firmware as config
from build_capability_catalog import runtime_proof
from configure_firmware import load_json, require, sha

IMAGE = 'ajazz_ak820_vial.ihx'
spec = importlib.util.spec_from_file_location('lighting_emitted', QMK / 'tests/ak820_emitted/run.py')
emitted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(emitted)


def verify(build, identity, sim=None):
    """Match the configuration, machine bytes and retained stack listings."""
    report = load_json(build / 'configuration-report.json')
    require(report['identity'] == identity and identity['profile'] == 'main', 'Wrong build identity')
    require(sha(build / 'build-report.json') == identity['build_report_sha256'], 'Build report changed')
    for suffix in ('ihx', 'map', 'mem'):
        require(sha((build / IMAGE).with_suffix('.' + suffix)) == identity[suffix + '_sha256'],
                'Changed artifact: ' + suffix)
    if sim is None:
        return
    stack = load_json(build / 'runtime-stack.json')
    listings = stack['identity']['listing_sha256']
    require(listings, 'Missing listing hashes')
    for name, digest in listings.items():
        path = (build / name).resolve()
        require(path.is_relative_to(build.resolve()) and sha(path) == digest, 'Changed listing: ' + name)
    require(sim.name == 's51' and sim.parent.name == 'bin', 'Pass the pinned simulator')
    safety = load_json(build / 'runtime-safety/summary.json')
    require(report['runtime_analysis'] == safety and safety['passed'] is True, 'Wrong runtime analysis')
    runtime_proof(build, report, sim.parent.parent)
