"""Run a classic vial-gui v0.7.5 protocol session using a simulated USB endpoint.
Use a clean upstream checkout with PyQt5 and the simpleeval revision from its
requirements. No HID library or attached keyboard is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types

from extra import ROOT, config, iap, sha, verify

VIAL = "e42622c352b69eff523a467718db487ab9c9cbf2"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("vial_gui", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build = args.build.resolve()
    identity = verify(build)
    path = args.vial_gui.resolve()
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip() == VIAL
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=path)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.modules["hidproxy"] = types.SimpleNamespace(hid=None)
    sys.path.insert(0, str(path / "src/main/python"))
    from PyQt5.QtWidgets import QApplication
    app = QApplication([])
    from protocol.keyboard_comm import Keyboard
    from protocol.key_override import KeyOverrideEntry
    from protocol.alt_repeat_key import AltRepeatKeyEntry
    from editor.qmk_settings import QmkSettings
    from keycodes.keycodes import Keycode
    import simpleeval

    def resource(name):
        return str(path / "src/main/resources/base" / name)

    QmkSettings.initialize(types.SimpleNamespace(get_resource=resource))
    output = args.output.resolve()
    output.mkdir(parents=True)
    sim = config.validate_tools(ROOT / 'toolchains/sdcc-4.6.0') / 'bin/s51'
    fixture = iap.Fixture(build, sim, output, "classic-vial")
    exchanges = []

    def send(dev, request, **kwargs):
        assert dev is None and len(request) <= 32 and len(exchanges) < 1500
        data = bytes(fixture.packet(request))
        assert fixture.ack() and len(data) == 32
        assert data == bytes(fixture.read("xram", 0x10c0, 32))
        exchanges.append(request.ljust(32, b"\x00") + data)
        return data

    def connect():
        k = Keyboard(None, usb_send=send)
        k.reload()
        k.check_protocol_version()
        assert len(k.layout) == 498 and len(k.encoder_layout) == 12 and k.layers == 6
        assert (k.macro_count, k.macro_memory) == (16, 4096)
        assert k.tap_dance_count == k.combo_count == k.key_override_count == k.alt_repeat_key_count == 8
        assert set(k.settings) == set(range(1, 28)) - {8}
        return k

    try:
        k = connect()
        print("Read", len(exchanges), k.via_protocol, k.vial_protocol, k.rgb_supported_effects, flush=True)
        assert not fixture.operations
        assert not k.get_unlock_status()
        chord = k.get_unlock_keys()
        assert len(chord) == 2
        k.unlock_start()
        matrix = [0] * k.rows
        for row, col in chord:
            matrix[row] |= 1 << col
        fixture.write("_matrix", matrix)
        for ms in (100, 3099, 3100):
            fixture.console.command(fixture.fw.clock(ms))
            fixture.call("_vial_unlock_task")
            state = k.unlock_poll()
            assert bool(state[0]) == (ms == 3100), (ms, state)
        fixture.write("_matrix", [0] * k.rows)
        assert k.get_unlock_status()
        code = Keycode.serialize
        from ak820_extension_settings import generated_output_valid, output_valid
        domains = {}
        for name, valid in (("combo_and_tap_dance", generated_output_valid),
                            ("key_override", lambda value: output_valid(value, False))):
            values = [i for i in range(65536) if valid(i)]
            assert all(Keycode.deserialize(code(i)) == i for i in values)
            domains[name] = dict(round_trips=len(values),
                                 numeric=sum(code(i).startswith("0x") for i in values))
        controls = {hex(i): code(i) for i in range(0x7c00, 0x7c80) if generated_output_valid(i)}
        assert k.lighting_vialrgb and 1 in k.rgb_supported_effects
        k.set_vialrgb_mode(1)
        k.set_vialrgb_speed(72)
        k.set_vialrgb_color(42, 211, 109)
        k.reload_rgb()
        assert (k.rgb_mode, k.rgb_speed, k.rgb_hsv) == (1, 72, (42, 211, 109)), (
            k.rgb_mode, k.rgb_speed, k.rgb_hsv)
        position = next(key for key, value in k.layout.items() if key[0] == 0 and value != code(4))
        k.set_key(*position, code(4))
        for layer in range(6):
            for direction in (0, 1):
                k.set_encoder(layer, 0, direction, code(0x7c13 + direction))
        k.combo_set(7, tuple(map(code, (0xa5, 0xa8, 0xcd, 0xdf, 0x7c7b))))
        k.tap_dance_set(7, (*map(code, (0x1a8, 0x2cd, 0x7c5a, 0x7c15)), 215))
        k.key_override_set(7, KeyOverrideEntry((code(4), code(0x1e6), 63, 2, 0, 0, 1)))
        k.alt_repeat_key_set(7, AltRepeatKeyEntry((code(0x1a8), code(0x2cd), 0, 1)))
        k.set_macro(b"AK820" + bytes(16))
        k.lock()
        assert not k.get_unlock_status()
        saved = k.save_layout()
        print("Saved", len(exchanges), len(saved), flush=True)
        fixture.call("_eeprom_driver_init")
        fixture.call("_ak820_settings_init")
        loaded = connect()
        assert loaded.layout[position] == code(4)
        assert loaded.encoder_layout == k.encoder_layout
        assert loaded.macro == k.macro
        before, after = map(json.loads, (saved, loaded.save_layout()))
        for key in before:
            assert before[key] == after[key], (key, before[key], after[key])
        assert saved == loaded.save_layout() and fixture.healthy()
        report = dict(identity, hardware_validated=False, physical_device_commands=0,
                      scope="Linked C52 with simulated USB, storage and initial keymap. Vial protocol classes, no physical unlock or application shell.",
                      vial_gui_commit=VIAL, simpleeval_sha256=sha(Path(simpleeval.__file__)),
                      runner_sha256=sha(Path(__file__)), simulator_sha256=sha(sim),
                      keycode_codec=domains, controls=controls, rgb_readback=[k.rgb_mode, k.rgb_speed, *k.rgb_hsv],
                      via=k.via_protocol, vial=k.vial_protocol, layers=k.layers, keys=len(k.layout),
                      encoder_assignments=len(k.encoder_layout), settings=sorted(k.settings),
                      slots_per_table=8, macros=k.macro_count, macro_bytes=k.macro_memory,
                      simulated_unlock_chord=chord, rgb_effects=sorted(k.rgb_supported_effects), remapped=list(position),
                      exchanges=len(exchanges), simulated_flash_commands=len(fixture.operations),
                      exchange_sha256=hashlib.sha256(b''.join(exchanges)).hexdigest(),
                      saved_layout_sha256=hashlib.sha256(saved).hexdigest(),
                      readback_equal=True, passed=True)
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print("PASS", len(exchanges))
    finally:
        fixture.close()


if __name__ == "__main__":
    main()
