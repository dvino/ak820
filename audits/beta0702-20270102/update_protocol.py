#!/usr/bin/env python3
"""Exercise the actual Vial read, cancellation and three-second unlock commands under C52."""

import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from cpu_inputs import SYMBOLS, fixture, parameters, sha, snapshot, sources
import firmware

iap = fixture()


class App(firmware.UpdateSession):
    def __init__(self, f):
        self.f = f
        self.native = False
        self.pending = False
        self.in_sync = True
        self.descriptor = {"path": b"offline"}

    def raw(self, p):
        assert len(p) == 32
        r = bytes(self.f.packet(p))
        assert self.f.ack()
        return r


def run(name, build, sim, O):
    f = iap.Fixture(build, sim, O, name)
    app = App(f)
    try:
        # Synthetic ROM contents span the protected factory area and both ends of a 27-byte read.
        pattern = bytes((i * 37 + 11) & 255 for i in range(128))
        f.console.command(iap.emitted.memory("rom", 0xEF80, list(pattern)))
        assert app.rom(0xEF80, len(pattern)) == pattern
        assert app.rom(0xEFFA, 6) == pattern[122:128]
        assert app.rom(0x2800, 54) == bytes(f.read("rom", 0x2800, 54))
        firmware.check_status(app)
        status = firmware.diagnostic.decode_status(app.raw(bytes([0xFD, 1]) + bytes(30)))
        assert app.raw(bytes([1]) + bytes(31))[:3] == bytes([1, 0, 9])
        ident = app.raw(bytes([0xFE, 0]) + bytes(30))
        assert ident[:13] == bytes.fromhex("06000000" + firmware.settings.UID + "01")
        app.vial_unlock_command(8)
        assert app.vial_unlock_status() == (0, 0)
        app.vial_unlock_command(6)
        assert app.vial_unlock_status() == (0, 1)
        active = firmware.diagnostic.decode_status(app.raw(bytes([0xFD, 1]) + bytes(30)))
        assert active["vial_unlock_in_progress"]
        try:
            firmware.check_status(app)
        except ValueError as exc:
            assert str(exc) == "Storage fault, busy storage or active unlock"
        else:
            raise AssertionError("active unlock accepted by check_status")
        assert app.vial_unlock_status(poll=True) == (0, 1, 30)
        app.pending = True
        with patch.object(firmware.host, "require_state"):
            app.cancel_unlock(None)
        assert not app.pending and app.vial_unlock_status() == (0, 0)
        app.vial_unlock_command(6)
        assert app.vial_unlock_status() == (0, 1)
        matrix = [0] * 6
        matrix[0] = (1 << 0) | (1 << 5)
        f.write("_matrix", matrix)
        for ms in (100, 3099, 3100):
            f.console.command(f.fw.clock(ms))
            f.call("_vial_unlock_task")
            state = app.vial_unlock_status(poll=True)
            assert state == ((1, 0, 0) if ms == 3100 else ((0, 1, 30) if ms == 100 else (0, 1, 1))), (ms, state)
        app.pending = True
        with patch.object(firmware.host, "require_state"):
            app.cancel_unlock(None)
        assert not app.pending and app.vial_unlock_status() == (0, 0)
        assert not f.operations
        return {
            "passed": True,
            "ihx_sha256": sha(f.fw.image),
            "symbols_sha256": SYMBOLS[name],
            "rom_pattern_sha256": hashlib.sha256(pattern).hexdigest(),
            "status": status,
            "identity_hex": ident.hex(),
            "simulated_iap_operations": len(f.operations),
        }
    finally:
        f.close()


def main():
    args = parameters(__doc__)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    report = {
        "results": {},
        "source_sha256": sources(__file__),
        "runner_sha256": sha(__file__),
        "simulator_sha256": sha(args.sim),
        "physical_device_commands": 0,
        "hardware_validated": False,
        "limitations": "C52 model of RAM, ROM, matrix and USB endpoint only. No loader transition, persistence, real USB, interrupt timing or full ROM snapshot.",
    }
    with tempfile.TemporaryDirectory(prefix="ak820-protocol-") as directory:
        for name, source in (("beta1", args.control), ("beta2", args.build)):
            build = Path(directory) / name
            snapshot(source, build, name)
            report["results"][name] = run(name, build, args.sim, args.output)
    assert report["source_sha256"] == sources(__file__), "Protocol input set changed during replay"
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Both linked firmware versions passed. No device access.")


if __name__ == "__main__":
    main()
