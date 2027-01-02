#!/usr/bin/env python3
"""Replay three permanent installations with the source CLI and in-memory HID endpoints."""

from argparse import ArgumentParser
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

# Never import the real HID library, even if a test double is missing.
sys.modules["hid"] = None
from cpu_inputs import IMAGE, SYMBOLS, require, snapshot, sources
from ak820_ci_authorization import symbols_sha256
import firmware as fw
import test_firmware as model
import loader_stops
from firmware import pack, sha, transport, host


def load_build(directory, rom):
    image = directory / IMAGE
    data, symbols = image.read_bytes(), image.with_suffix(".map").read_bytes()
    item = fw.Firmware(image, sha(data), data, symbols)
    source = pack.parse_ihex_bytes(data)
    nvm = pack.factory_nvm(source, symbols)
    payload = pack.pack(source, pack.parse_symbols_bytes(symbols), rom, nvm, False)
    return item, rom[: pack.APP_START] + payload + rom[pack.APP_END :]


def exercise(name, source, target, expected):
    native = name == "native"
    board = model.Board(source, native)
    with ExitStack() as stack:
        stack.enter_context(redirect_stdout(io.StringIO()))
        for module in (host, transport, fw):
            stack.enter_context(patch.object(module, "time", board.clock))
        for module in (host, transport):
            stack.enter_context(patch.object(module, "hid_module", return_value=board))
        stack.enter_context(patch.object(host, "read_input", side_effect=["yes" if native else "Update", "ak820"]))
        if not native:
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "settings.json"
                fw.save_settings(board, p)
                blob = json.loads(p.read_bytes())
                assert blob["version"] == fw.SOURCES[sha(source[pack.APP_START : pack.CODE_END])]
                assert len(blob["settings"]["keys"]) == 498 and len(blob["settings"]["encoders"]) == 12
                assert not board.commands and not board.transitions and not board.calls
        # The report has gone away. Neither a saved report nor an OEM session is needed.
        stack.enter_context(patch.object(transport, "session_image", side_effect=AssertionError))
        stack.enter_context(patch.object(Path, "write_bytes", side_effect=PermissionError))
        stack.enter_context(patch.object(host, "operation_references", side_effect=AssertionError))
        fw.flash(target, board)
        assert board.rom == expected
        assert board.transitions == ["native" if native else "vial"]
        assert board.calls == ([] if native else ["lock", "start"])
        assert board.commands == [1, 2, 3, 4, 5]
        assert len(board.blocks) == 799 * 64 and board.blocks == expected[pack.APP_START : pack.APP_END]
        return {
            "readback": True,
            "report": not native,
            "commands": board.commands,
            "blocks": len(board.blocks) // 64,
            "vial_actions": board.calls,
            "transitions": board.transitions,
        }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--oem", type=Path, required=True, help="Local verified full OEM ROM, never copied to the report"
    )
    parser.add_argument("--control", type=Path, required=True, help="Qualified beta.1 Main directory")
    parser.add_argument("--build", type=Path, required=True, help="Qualified beta.2 Main directory")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the results")
    parser.add_argument("--bundle", type=Path, help="Also verify and use the exact approved firmware ZIP")
    opts = parser.parse_args()
    require(__debug__, "Keep Python assertions enabled")
    require(
        not opts.output.exists()
        and all(not opts.output.resolve().is_relative_to(p.resolve()) for p in (opts.control, opts.build)),
        "Use a fresh output directory outside the builds",
    )
    inputs = sources(__file__)
    rom = opts.oem.read_bytes()
    assert pack.validate_native(rom) in ("factory", "patched")
    with tempfile.TemporaryDirectory(prefix="ak820-transport-") as directory:
        root = Path(directory)
        snapshot(opts.control, root / "beta1", "beta1")
        snapshot(opts.build, root / "beta2", "beta2")
        before, beta1 = load_build(root / "beta1", rom)
        target, beta2 = load_build(root / "beta2", rom)
        if opts.bundle:
            shipped = fw.verify_bundle(opts.bundle)
            assert shipped.ihx == target.ihx
            (root / "bundle.map").write_bytes(shipped.map_bytes)
            assert symbols_sha256(root / "bundle.map") == SYMBOLS["beta2"]
            target = shipped
        assert pack.validate_update_source(beta1, fw.SOURCES) == fw.PREVIOUS_CODE
        assert pack.validate_update_source(beta2, fw.SOURCES) == fw.CURRENT_CODE
        assert sha(beta2[pack.APP_START : pack.APP_END]) == fw.RESET_PAYLOAD
        result = {
            "source_sha256": inputs,
            "target": sha(target.ihx),
            "symbols_sha256": SYMBOLS["beta2"],
            "bundle": target.digest if opts.bundle else None,
            "previous": sha(before.ihx),
            "previous_code": fw.PREVIOUS_CODE,
            "current_code": fw.CURRENT_CODE,
            "target_payload": fw.RESET_PAYLOAD,
            "target_nvm": sha(beta2[pack.NVM_START : pack.NVM_END]),
            "physical_device_commands": 0,
            "hardware_validated": False,
            "limitations": "In-memory HID transport, loader, readback and clock. No physical update or power-loss test.",
            "loader_transfer": loader_stops.check(
                transport, model.Clock, beta2[pack.APP_START : pack.APP_END], fw.RESET_PAYLOAD
            ),
            "cases": {
                name: exercise(name, source, target, beta2)
                for name, source in (("native", rom), ("previous", beta1), ("current", beta2))
            },
        }
        target.unchanged()
    assert sources(__file__) == inputs, "Source inputs changed during replay"
    opts.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    (opts.output / "results.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("All three installations matched the permanent image. No device access.")


if __name__ == "__main__":
    main()
