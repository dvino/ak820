#!/usr/bin/env python3
"""Boot the linked image with the packed default NVM and exercise the factory keymap."""

import hashlib
import json
from pathlib import Path
import tempfile

from cpu_inputs import SYMBOLS, QMK, fixture, parameters, snapshot, sources
import pack_ak820 as pack

iap = fixture()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(B, S, O):
    report = {
        "pass": False,
        "physical_device_commands": 0,
        "hardware_validated": False,
        "runner_sha256": sha(Path(__file__).read_bytes()),
        "scope": "Generic C52 CRT plus linked keyboard_setup, keyboard_init and action_exec; modeled IAP, direct physical key events; no OEM ROM, physical device, real interrupts, USB or persistence.",
    }
    f = None
    try:
        image = B / "ajazz_ak820_vial.ihx"
        mapfile = B / "ajazz_ak820_vial.map"
        report.update(
            image_sha256=sha(image.read_bytes()),
            symbols_sha256=SYMBOLS["beta2"],
            packer_sha256=sha((QMK / "util/pack_ak820.py").read_bytes()),
            s51_sha256=sha(S.read_bytes()),
        )
        assert report["image_sha256"] == "e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661"
        code = pack.read_ihex(image)
        nvm = pack.factory_nvm(code, mapfile.read_bytes())
        report["factory_nvm_sha256"] = sha(nvm)
        report["nvm_length"] = len(nvm)
        assert report["factory_nvm_sha256"] == "0efc1eac05120e49850912cbd13e618391d401302cd571a30f5416c9612db8af"
        (O / "factory.bin").write_bytes(nvm)
        f = iap.Fixture(B, S, O, "factory", ie=0)
        # Restart the CRT after installing the full factory fixture; no linked code overlaps it.
        f.console.command(
            [iap.emitted.memory("rom", pack.NVM_START + i, nvm[i : i + 32]) for i in range(0, len(nvm), 32)]
        )
        f.operations.clear()
        f.status_reads.clear()
        f.console.command(f"run {f.fw.address('__sdcc_gsinit_startup'):#x} {f.fw.address('_main'):#x}")

        def snapshot(name):
            actual = bytes(f.read("rom", pack.NVM_START, len(nvm)))
            (O / (name + ".bin")).write_bytes(actual)
            report[name] = {
                "sha256": sha(actual),
                "changed_bytes": sum(a != b for a, b in zip(nvm, actual)),
                "operations": list(f.operations),
            }
            assert actual == nvm, name + " differs"
            assert not f.operations, name + " issued modeled flash operation"

        snapshot("after_crt")
        for name in ("_keyboard_setup", "_keyboard_init"):
            f.call(name)
            snapshot("after" + name)
        # synthetic USB completion, as used by existing action harness.
        f.call("_host_set_driver", f.fw.address("_ch555_usb_stack_driver"))
        f.write("_USB_EnumStatus", [1])
        f.write("_D0UsbConfig", [1])
        # Resolve physical matrix positions from factory layer 0 (big-endian QMK keycodes).
        positions = []
        for key in (4, 14, 37, 31, 39, 40):
            matches = [
                (i // 8, i % 8)
                for i in range(128)
                if int.from_bytes(nvm[pack.KEYMAP_ADDR + i * 2 : pack.KEYMAP_ADDR + i * 2 + 2], "big") == key
            ]
            assert len(matches) == 1, (key, matches)
            positions.append(matches[0])
        report["key_positions"] = positions
        report["key_reports"] = []
        report_symbol = next(
            (x for x in f.fw.symbols if x.startswith("_send_keyboard_report_projected_")),
            "_actual_keyboard_report",
        )
        for index, (row, col) in enumerate(positions):
            for down in (1, 0):
                t = 100 + index * 100 + (0 if down else 20)
                f.console.command(f.fw.clock(t))
                f.console.command("fill xram 0x2201 0x2203 0x12")
                f.write("_action_exec_PARM_1", [col, row, t & 255, t >> 8, 1, down])
                f.call("_action_exec")
                observed = f.symbol(report_symbol, 8)
                key = (4, 14, 37, 31, 39, 40)[index]
                report["key_reports"].append({"key": key, "down": down, "report": observed})
                assert observed == ([0, 0, key, 0, 0, 0, 0, 0] if down else [0] * 8), (key, down, observed)
        snapshot("after_typing")
        report["pass"] = True
    finally:
        if f is not None:
            report["operations"] = f.operations
            report["status_reads"] = len(f.status_reads)
            f.close()
    return report


def main():
    args = parameters(__doc__, control=False)
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    inputs = sources(__file__)
    with tempfile.TemporaryDirectory(prefix="ak820-boot-") as directory:
        build = Path(directory) / "beta2"
        snapshot(args.build, build, "beta2")
        report = run(build, args.sim, args.output)
    assert inputs == sources(__file__), "Boot input set changed during replay"
    report["source_sha256"] = inputs
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Default NVM and factory key reports passed. No device access.")


if __name__ == "__main__":
    main()
