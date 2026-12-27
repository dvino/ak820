"""Replay observed Vial GUI exchanges through the linked AK820 packet handler."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

QMK = Path(__file__).resolve().parents[2] / "qmk-8051-ak820"
sys.path.insert(0, str(QMK / "util"))


def make_record(values):
    from ak820_extension_settings import settings_record

    return settings_record(values, version=3)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def layout(args, build, image_sha256):
    """Include the independent pinned Vial decoder and geometry test."""
    runner = QMK / "tests/ak820_definition/run.py"
    output = args.log_dir.resolve() / "definition"
    subprocess.run(
        [
            sys.executable,
            "-B",
            str(runner),
            "--gui",
            str(args.gui.resolve()),
            "--build-dir",
            str(build),
            "--output-dir",
            str(output),
            "--s51",
            str(args.s51.resolve()),
        ],
        check=True,
    )
    data = json.loads((output / "results.json").read_bytes())
    assert data["result"] == "PASS" and data["within_release_code_windows"]
    assert data["ihx_sha256"] == image_sha256 and data["runner_sha256"] == digest(
        runner
    )
    packets = data.pop("tests")
    assert packets and all(t["pass"] for t in packets)
    return {
        **data,
        "packet_cases": len(packets),
        "packet_cases_sha256": hashlib.sha256(
            json.dumps(packets, sort_keys=True).encode()
        ).hexdigest(),
    }


def replay(args, requests, records):
    """Run the captured packets through the board transport and NVM journal.

    The test controls register status and models flash commands in uCsim.
    The code under test is responsible for all record and journal updates.
    """
    build = args.build.resolve()
    gate = json.loads((build / "runtime-safety/summary.json").read_bytes())
    identity = gate["identity"]
    assert (
        gate["passed"]
        and gate["whole_program_stack_qualified"]
        and not gate["unresolved_roots"]
    )
    for ext in ("ihx", "map"):
        assert identity[ext + "_sha256"] == digest(build / ("ajazz_ak820_vial." + ext))
    assert gate["simulator_sha256"] == digest(args.s51)
    source = QMK / "tests/ak820_iap/run.py"
    spec = importlib.util.spec_from_file_location("iap", source)
    iap = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(iap)
    args.log_dir.mkdir(parents=True, exist_ok=False)
    definition = layout(args, build, identity["ihx_sha256"])
    assert requests and len(requests) == len(records)
    f = iap.Fixture(build, args.s51.resolve(), args.log_dir.resolve(), "gui-settings")
    try:
        assert max(f.fw.code) < 0xC700
        f.call("_ak820_settings_init")
        page = 0xC700 + 0x680
        neighbors = bytes(f.read("rom", page, 40))
        saved = bytes(f.read("rom", page + 40, 24))
        current = bytes(f.symbol("_current", 24))
        assert saved == bytes(24) and current == records[0]
        changes = 0
        for index, ((request, reply), record) in enumerate(zip(requests, records)):
            assert len(request) <= 32 and len(reply) == 32 and len(record) == 24
            count = len(f.operations)
            raw = bytes(f.packet(request))
            if (
                not f.ack()
                or raw != reply
                or bytes(f.read("xram", 0x10C0, 32)) != reply
            ):
                raise ValueError(
                    f"{index}: unexpected acknowledgment for {request.hex()}"
                )
            if current != record:
                assert request[1] in (11, 12) and not reply[0]
                changes += 1
                saved = record
            if (len(f.operations) > count) != (current != record):
                raise ValueError(
                    f"{index}: unexpected flash activity for {request.hex()}"
                )
            current = bytes(f.symbol("_current", 24))
            if current != record or bytes(f.read("rom", page, 64)) != neighbors + saved:
                raise ValueError(
                    f"{index}: settings or neighboring data differ for {request.hex()}"
                )
            if f.symbol("_storage_failed", 1) != [0] or f.symbol("_page_dirty", 1) != [
                0
            ]:
                raise ValueError(
                    f"{index}: storage fault or incomplete flush for {request.hex()}"
                )
        # Discard RAM state, then let the linked initializer validate the saved record.
        f.write("_current", [0] * 24)
        f.call("_eeprom_driver_init")
        f.call("_ak820_settings_init")
        assert bytes(f.symbol("_current", 24)) == records[-1] and f.healthy()
        operation_count = len(f.operations)
    finally:
        f.close()
    return {
        "result": "PASS",
        "definition": definition,
        "exchanges": len(records),
        "record_updates": changes,
        "simulated_flash_commands": operation_count,
        "record_after_reinit": records[-1].hex(),
        "image_sha256": identity["ihx_sha256"],
        "map_sha256": identity["map_sha256"],
        "simulator_sha256": digest(args.s51),
        "runner_sha256": {
            p.relative_to(QMK).as_posix(): digest(p)
            for p in (
                source,
                Path(iap.emitted.__file__),
                QMK / "util/ak820_extension_settings.py",
            )
        },
        "scope": "Linked C52 Raw HID task, 32-byte endpoint replies, RAM and settings page after every "
        "exchange, reinitialization. USB registers and flash commands are modeled. No live hardware.",
    }
