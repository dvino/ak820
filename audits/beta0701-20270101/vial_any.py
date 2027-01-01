"""Check Vial 0.7.5 numeric actions in the actual offscreen Any dialog."""
import json
import os
from pathlib import Path
import subprocess
import sys
import types

from extra import sha

HERE = Path(__file__).resolve().parent


def check(checkout):
    session = json.loads((HERE / "vial-session.json").read_text())
    assert __debug__ and session["passed"]
    assert session["runner_sha256"] == sha(HERE / "vial_session.py")
    assert session["vial_gui_commit"] == subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip()
    assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=checkout)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.modules["hidproxy"] = types.SimpleNamespace(hid=None)
    sys.path.insert(0, str(checkout / "src/main/python"))
    from PyQt5.QtWidgets import QApplication
    app = QApplication([])
    from protocol.keyboard_comm import Keyboard
    from keycodes.keycodes import Keycode, recreate_keyboard_keycodes
    from any_keycode_dialog import AnyKeycodeDialog
    import simpleeval

    assert sha(Path(simpleeval.__file__)) == session['simpleeval_sha256']
    keyboard = Keyboard(None)
    keyboard.vial_protocol = session['vial']
    keyboard.layers = session['layers']
    keyboard.macro_count = session['macros']
    keyboard.tap_dance_count = session['slots_per_table']
    keyboard.supported_features = {'caps_word', 'layer_lock', 'persistent_default_layer', 'repeat_key'}
    recreate_keyboard_keycodes(keyboard)
    result = {}
    for value, label in session['controls'].items():
        dialog = AnyKeycodeDialog("KC_NO")
        dialog.txt_entry.setText(value.upper().replace("0X", "0x"))
        app.processEvents()
        assert Keycode.deserialize(dialog.value, reraise=True) == int(value, 16)
        assert Keycode.serialize(int(value, 16)) == label
        result[value] = dialog.value
        dialog.close()
    assert len(result) == 24
    return dict(passed=True, entered=result, session_sha256=sha(HERE / "vial-session.json"),
                runner_sha256=sha(Path(__file__)), hardware_validated=False)


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1]).resolve()), indent=2))
