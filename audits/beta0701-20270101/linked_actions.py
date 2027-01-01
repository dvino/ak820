"""Enumerate Combo, Tap Dance and Key Override codes on stable and beta C52."""
import hashlib
import json
from pathlib import Path
import sys

from extra import ROOT, config, emitted, require, sha

STABLE = "f3e8c497a798fae2c953a73a880b589edf70401cd07cb5a23fcffa872cd32786"
CANDIDATE = "812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b"

sys.path.insert(0, str(ROOT / 'audits/ak820-vialplus-20270101'))
import linked_domains as domains


def main(stable, current, out):
    out.mkdir()
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    pair = []
    for build, expected in ((stable, STABLE), (current, CANDIDATE)):
        identity = json.loads((build / 'runtime-stack.json').read_text())['identity']
        require(sha(build / 'ajazz_ak820_vial.ihx') == identity['ihx_sha256'] == expected, 'Wrong image')
        for path, digest in identity['listing_sha256'].items():
            require(sha(build / path) == digest, 'Wrong listing')
        pair.append(emitted.Firmware(build, sim, out / expected[:8]))
    rows = {}
    for override, name in enumerate(('combo_and_tap_dance', 'override_replacement')):
        before, after = [domains.collect(fw, override) for fw in pair]
        predicate = domains.release.generated_output_valid if not override else (
            lambda code: domains.release.output_valid(code, False))
        require(after == bytes(predicate(i) for i in range(65536)), 'Host codec differs')
        require(all(a <= b for a, b in zip(before, after)), 'Previously valid code removed')
        rows[name] = dict(cases_per_image=len(before), accepted=[sum(before), sum(after)],
                          added=sum(after)-sum(before), removed=0,
                          sha256=[hashlib.sha256(data).hexdigest() for data in (before, after)])
    report = dict(ihx=[STABLE, CANDIDATE], hardware_validated=False, runner=sha(Path(__file__)),
                  collector=sha(Path(domains.__file__)), simulator=sha(sim), tests=rows, passed=True)
    (out / 'linked-actions.json').write_bytes(config.canonical(report))
    print(rows)


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
