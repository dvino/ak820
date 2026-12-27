#!/usr/bin/env python3
"""Exercise Vial's settings form against the host C and optionally replay on C52.

Pass --gui pointing at a vial-gui v0.7.5 checkout or a directory containing
the four pinned settings files and kle_serial.py for the linked layout test.
Requires PyQt5 and a host C compiler. The USB sender
and storage calls are simulated. No live device or network access is needed.
"""

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types

VIAL_COMMIT = "e42622c352b69eff523a467718db487ab9c9cbf2"  # v0.7.5
GUI_PATHS = {
    "qmk_settings.py": "src/main/python/editor/qmk_settings.py",
    "qmk_settings.json": "src/main/resources/base/qmk_settings.json",
    "keyboard_comm.py": "src/main/python/protocol/keyboard_comm.py",
    "constants.py": "src/main/python/protocol/constants.py",
}
PINS = {
    "qmk_settings.py": (
        "2597bdd331a099e13434506dc578601f10aed960",
        "63f6d197cc74e3f0e4c2b103793aa2feff3df76728cd2511be15efa1a01fa092",
    ),
    "qmk_settings.json": (
        "631cf0e5f29167ec2b5a71d0b8b59b8e15cf913b",
        "5b8bf8644915613847b8bfb99bdcbcb5eff018d95aef5c03d2a1b61062ef08a8",
    ),
    "keyboard_comm.py": (
        "12b785f6adf2b23239288d3bfd4f43e4e2ada2a9",
        "d71b73a6217c5d12a05ff0cd3c85ea06b8f9df798cfb5f1a783207af4623ecdb",
    ),
    "constants.py": (
        "1312a1cd2486d68c771ff8a939f2fd9641f174e1",
        "e944a87d6bf508aaefbe0bc29f9d95dfd8ada5fc4bce28d45bf0cd794f9e86f4",
    ),
}
IDS = set(range(1, 28)) - {8}
WIDTHS = {q: (4 if q == 21 else 1 if q in (1, 3, 5, 20, 22, 23, 24, 26) else 2) for q in IDS}
ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gui", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--s51", type=Path)
    parser.add_argument("--log-dir", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("This test requires Python assertions")
    if any((args.build, args.s51, args.log_dir)) and not all(
        (args.build, args.s51, args.log_dir)
    ):
        parser.error("Use --build, --s51 and --log-dir together")
    paths = {
        name: args.gui / (relative if (args.gui / "src").is_dir() else name)
        for name, relative in GUI_PATHS.items()
    }
    files = {name: path.read_bytes() for name, path in paths.items()}
    for name, (blob, sha) in PINS.items():
        data = files[name]
        if (
            hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            != blob
            or hashlib.sha256(data).hexdigest() != sha
        ):
            raise ValueError(f"Unexpected Vial source file {name}")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.dont_write_bytecode = True
    from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
    from PyQt5.QtWidgets import QApplication, QVBoxLayout, QWidget, QMessageBox

    # Keep Qt alive for the entire form test.
    _app = QApplication.instance() or QApplication([])

    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        sys.modules[name] = m

    def load(name, file):
        m = types.ModuleType(name)
        m.__file__ = str(paths[file])
        m.__package__ = name.rpartition(".")[0]
        sys.modules[name] = m
        exec(compile(files[file], m.__file__, "exec"), m.__dict__)
        return m

    class BasicEditor(QVBoxLayout):
        def __init__(self):
            super().__init__()
            self.device = None

        def rebuild(self, device):
            self.device = device

        def widget(self):
            return self.parentWidget()

    class VialKeyboard:
        def __init__(self, keyboard):
            self.keyboard = keyboard

    module("editor", __path__=[])
    module("protocol", __path__=[])
    module("editor.basic_editor", BasicEditor=BasicEditor)
    module("vial_device", VialKeyboard=VialKeyboard)
    module(
        "util",
        tr=lambda context, text: text,
        MSG_LEN=32,
        hid_send=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("HID disabled")),
    )
    module("keycodes", __path__=[])
    module(
        "keycodes.keycodes",
        RESET_KEYCODE=0,
        Keycode=object,
        recreate_keyboard_keycodes=lambda *a: None,
    )
    module("kle_serial", Serial=object)
    module("unlocker", Unlocker=object)
    for name, cls in [
        ("alt_repeat_key", "ProtocolAltRepeatKey"),
        ("combo", "ProtocolCombo"),
        ("dynamic", "ProtocolDynamic"),
        ("key_override", "ProtocolKeyOverride"),
        ("macro", "ProtocolMacro"),
        ("tap_dance", "ProtocolTapDance"),
    ]:
        module("protocol." + name, **{cls: type(cls, (), {})})
    load("protocol.constants", "constants.py")
    settings = load("editor.qmk_settings", "qmk_settings.py")
    comm = load("protocol.keyboard_comm", "keyboard_comm.py")

    class Context:
        def get_resource(self, name):
            return str(paths[name])

    settings.QmkSettings.initialize(Context())
    board = ROOT / "qmk-8051-ak820/keyboards/ajazz/ak820"
    with tempfile.TemporaryDirectory(prefix="ak820-gui-") as tmp:
        lib = Path(tmp) / "fixture.so"
        subprocess.run(
            [
                "cc",
                "-std=c11",
                "-O1",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-shared",
                "-fPIC",
                "-DAK820_QMK_SETTINGS",
                "-DAK820_COMPACT_MOUSEKEY",
                "-DAK820_COMPACT_AUTOSHIFT",
                "-DAK820_COMPACT_ONESHOT",
                "-DCAPS_WORD_ENABLE",
                "-DAK820_COMPACT_LEADER",
                "-I",
                str(board),
                str(HERE / "gui-fixture.c"),
                str(board / "ak820_settings.c"),
                str(board / "ak820_crc.c"),
                "-o",
                str(lib),
            ],
            check=True,
        )
        c = ctypes.CDLL(str(lib))
        ptr = ctypes.POINTER(ctypes.c_uint8)
        for name in (
            "fixture_start",
            "fixture_session",
            "ak820_settings_query",
            "ak820_settings_init",
        ):
            getattr(c, name).restype = None
        for name in (
            "fixture_clears",
            "fixture_writes",
            "fixture_applied",
            "fixture_applications",
        ):
            getattr(c, name).restype = ctypes.c_uint
        c.fixture_session.argtypes = [ctypes.c_uint8]
        c.ak820_settings_reset.argtypes = [ctypes.c_bool]
        c.ak820_settings_reset.restype = ctypes.c_int8
        c.fixture_start()
        c.fixture_access.argtypes = [
            ctypes.c_uint,
            ctypes.c_uint,
            ptr,
            ptr,
            ctypes.c_uint,
        ]
        c.ak820_settings_query.argtypes = [ctypes.c_uint16, ptr, ctypes.c_uint8]
        requests = []

        def access(prefix, qsid, value=None):
            b = (ctypes.c_uint8 * 32)()
            if value is not None:
                for i, x in enumerate(value):
                    b[i] = x
            rc = c.fixture_access(
                prefix,
                qsid,
                b if value is None else None,
                b if value is not None else None,
                32,
            )
            return rc, bytes(b)

        def get(qsid, private=False):
            rc, b = access(0xFD if private else 0xFE, qsid)
            assert rc == 0
            return int.from_bytes(b[: (1 if qsid == 22 else 2) if private else WIDTHS[qsid]], "little")

        from gui_linked import make_record

        records = []

        def exchange(request):
            prefix, op = request[:2]
            assert prefix == 0xFE or (prefix == 0xFD and op == 11)
            out = bytearray(request.ljust(32, b"\0"))
            qsid = int.from_bytes(request[2:4], "little")
            if op == 9:
                assert len(request) == 4
                b = (ctypes.c_uint8 * 32)()
                c.ak820_settings_query(qsid, b, 32)
                out[:] = b
            elif op == 10:
                assert len(request) == 4
                rc, b = access(prefix, qsid)
                assert rc == 0
                out[0] = 0
                out[1 : 1 + WIDTHS[qsid]] = b[: WIDTHS[qsid]]
            elif op == 11:
                width = (1 if qsid == 22 else 2) if prefix == 0xFD else WIDTHS.get(qsid, 1)
                assert len(request) == 4 + width
                rc, _ = access(prefix, qsid, request[4:])
                out[0] = rc & 255
            elif op == 12:
                assert len(request) == 2
                out[0] = c.ak820_settings_reset(False) & 255
                assert not out[0]
            else:
                raise AssertionError(request.hex())
            requests.append((request, bytes(out)))
            records.append(make_record({**{str(q): get(q) for q in WIDTHS}, "ak820_22": get(22, True), "ak820_23": get(23, True)}))
            return bytes(out)

        def send(dev, request, **kwargs):
            assert request[0] == 0xFE
            return exchange(bytes(request))

        keyboard = comm.Keyboard(None, usb_send=send)
        keyboard.vial_protocol = 6
        keyboard.reload_settings()
        host = QWidget()
        widget = settings.QmkSettings()
        host.setLayout(widget)
        widget.rebuild(VialKeyboard(keyboard))
        fields = [f for tab in widget.tabs for f in tab]
        assert keyboard.supported_settings == IDS == {f.qsid for f in fields}
        assert all(reply[0] == 0 for req, reply in requests if req[1] == 10)
        # Exercise every checkbox independently, saving all fields each time.
        checkbox_count = 0
        for f in fields:
            if hasattr(f, "checkbox"):
                checkbox_count += 1
                before = get(f.qsid)
                f.checkbox.setChecked(not f.checkbox.isChecked())
                assert widget.btn_save.isEnabled()
                widget.save_settings()
                assert get(f.qsid) == before ^ (1 << f.qsid_bit)
        # Both endpoints of every numeric control, with fresh C readback after init.
        endpoints = {}
        for f in fields:
            if hasattr(f, "spinbox"):
                endpoints[str(f.qsid)] = [f.spinbox.minimum(), f.spinbox.maximum()]
                for val in endpoints[str(f.qsid)]:
                    f.spinbox.setValue(val)
                    widget.save_settings()
                    c.ak820_settings_init()
                    assert get(f.qsid) == val
        c.ak820_settings_init()
        assert all(get(q) == v for q, v in widget.prepare_settings().items())
        widget.reload_settings()
        fields = [f for tab in widget.tabs for f in tab]
        f = next(f for f in fields if hasattr(f, "spinbox"))
        old_value = get(f.qsid)
        f.spinbox.setValue(
            f.spinbox.minimum()
            if old_value != f.spinbox.minimum()
            else f.spinbox.maximum()
        )
        assert widget.btn_undo.isEnabled()
        before = c.fixture_writes()
        widget.reload_settings()
        assert c.fixture_writes() == before and get(f.qsid) == old_value
        # GUI Save writes every field; unchanged flags must preserve session override.
        c.fixture_session(42)
        apps = c.fixture_applications()
        writes = c.fixture_writes()
        widget.save_settings()
        assert (
            c.fixture_applied() == 42
            and c.fixture_applications() == apps
            and c.fixture_writes() == writes
        )
        flag = next(
            f
            for tab in widget.tabs
            for f in tab
            if f.qsid == 3 and hasattr(f, "checkbox")
        )
        flag.checkbox.setChecked(not flag.checkbox.isChecked())
        widget.save_settings()
        assert c.fixture_applied() == get(3) and c.fixture_applications() == apps + 1
        assert access(0xFD, 1, b"\x01")[0] != 0 and access(0xFE, 8, b"\x00")[0] != 0
        assert exchange(bytes((0xFD, 11, 22, 0, 0)))[0] == 0
        assert exchange(bytes((0xFD, 11, 23, 0)) + (333).to_bytes(2, "little"))[0] == 0
        c.ak820_settings_init()
        assert (get(22, True), get(23, True)) == (0, 333)
        old = QMessageBox.question
        QMessageBox.question = lambda *a, **k: QMessageBox.Yes
        try:
            widget.reset_settings()
        finally:
            QMessageBox.question = old
        c.ak820_settings_init()
        assert (get(22, True), get(23, True)) == (0, 333)
        from ak820_extension_settings import settings_record, decode_settings
        defaults = decode_settings(settings_record(version=4, default_leader=333), version=4)
        assert {str(q): get(q) for q in IDS} == {str(q): defaults[str(q)] for q in IDS}
        for name in (
            "set_layout_options",
            "restore_macros",
            "restore_tap_dance",
            "restore_combo",
            "restore_key_override",
            "restore_alt_repeat_key",
        ):
            setattr(keyboard, name, lambda *a: None)
        start = len(requests)
        keyboard.restore_layout(
            json.dumps(
                {
                    "layout": [],
                    "encoder_layout": [],
                    "layout_options": 0,
                    "settings": {"7": 777, "22": 1, "23": 1},
                }
            ).encode()
        )
        sent = requests[start:]
        assert [int.from_bytes(r[2:4], "little") for r, _ in sent] == [7, 22, 23]
        assert [reply[0] for _, reply in sent] == [0, 0, 0]
        c.ak820_settings_init()
        assert (get(7), get(22), get(23), get(22, True), get(23, True)) == (777, 1, 1, 0, 333)
        # All GUI saves must acknowledge every classic setting, with no silent failures.
        successful_sets = [
            (r, reply) for r, reply in requests[:start] if r[:2] == bytes((0xFE, 11))
        ]
        assert checkbox_count == 25 and len(endpoints) == 19
        assert all(
            reply[0] == 0 for _, reply in successful_sets
        )
        assert {int.from_bytes(r[2:4], "little") for r, _ in successful_sets} == IDS
        assert c.fixture_clears() == c.fixture_writes()
        assert not any(
            n == "hid" or n.startswith("hid.") or n == "usb" or n.startswith("usb.")
            for n in sys.modules
        )
        report = {
            "result": "PASS",
            "gui_commit": VIAL_COMMIT,
            "pyqt": PYQT_VERSION_STR,
            "qt": QT_VERSION_STR,
            "gui_sha256": {k: v[1] for k, v in PINS.items()},
            "discovered_and_displayed": sorted(IDS),
            "checkboxes_individually_toggled": checkbox_count,
            "integer_endpoints": endpoints,
            "private_after_reset_and_import": {"22": get(22, True), "23": get(23, True)},
            "restore_accepted": [7, 22, 23],
            "requests": len(requests),
            "private_sets": 2,
            "exchange_sha256": hashlib.sha256(
                b"".join(r.ljust(32, b"\0") + reply for r, reply in requests)
            ).hexdigest(),
            "successful_form_set_acks": len(successful_sets),
            "production_sha256": {
                name: hashlib.sha256((board / name).read_bytes()).hexdigest()
                for name in (
                    "ak820_settings.c",
                    "ak820_settings.h",
                    "ak820_leader_timeout.h",
                    "ak820_crc.c",
                    "ak820_crc.h",
                )
            },
            "scope": "Vial editor and protocol methods with simulated transport, host C and in-memory storage. Only the settings portion of layout import is exercised.",
        }
        report["fixture_sha256"] = {
            name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            for name in ("gui-classic.py", "gui_linked.py", "gui-fixture.c")
        }
        if args.build:
            from gui_linked import replay

            report["linked"] = replay(args, requests, records)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
