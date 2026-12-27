Русский перевод: [Настройки QMK](ru/QMK-SETTINGS.md).

# QMK Settings in Vial

Open **QMK Settings** in classic Vial. The beta.6 `main` image exposes eight
standard settings. Some are groups of checkboxes. The form has 11 checkboxes
and six numeric fields. [Key assignments](CONFIGURATION.md) are separate.

## What the form controls

The table uses the [field names in Vial 0.7.5](https://github.com/vial-kb/vial-gui/blob/e42622c352b69eff523a467718db487ab9c9cbf2/src/main/resources/base/qmk_settings.json).
QSID is the setting number in the Vial protocol. Times are in milliseconds.

| Tab and field | QSID | Range | Default | Effect |
| --- | --- | --- | --- | --- |
| Grave Escape | 1 | Four checkboxes | All off | Force Escape for Alt, Control, GUI or Shift. See [Grave Escape](CONFIGURATION.md#grave-escape). |
| Combo · Time out period for combos | 2 | 0–10,000 | 40 | The second key must arrive before the interval ends. Zero leaves no time for a [Combo](COMBOS.md). |
| Auto Shift · Enable and options | 3 | Seven checkboxes | All off | Enable [Auto Shift](COMPACT_AUTOSHIFT.md), allow modifiers, exclude special keys, digits or letters, enable repeat or suppress it at timeout. |
| Auto Shift · Timeout | 4 | 0–1,000 | 175 | When Auto Shift is enabled, holding a key to the threshold adds Shift. Zero selects Shift at the next check. |
| One Shot Keys · Time (in ms) before the one shot key is released | 6 | 0–60,000 | 0 | Discard an unused modifier after this interval. Zero keeps it armed until use or cancellation. |
| Tap-Hold · Tapping Term | 7 | 0–10,000 | 200 | Time to choose between [tap and hold](TAP-HOLD.md). Zero selects hold on the next check. Also sets the quick repeat window for Auto Shift. |
| Tap-Hold · Tap Code Delay | 18 | 0–1,000 | 0 | Hold a generated macro tap before release. Large values slow macro playback. |
| Tap-Hold · Tap Hold Caps Delay | 19 | 0–1,000 | 80 | Hold a basic Caps Lock macro tap before release. |

## Save, Undo, Reset and import

- **Save** sends the entire visible form. Each change is stored separately.
  If a write fails, earlier changes may already be saved. Stop on an error.
  The [client](https://github.com/vial-kb/vial-gui/blob/e42622c352b69eff523a467718db487ab9c9cbf2/src/main/python/protocol/keyboard_comm.py)
  can show a requested value even when the keyboard rejected it.
- **Undo** discards edits in the form. It cannot reverse a completed write.
- **Reset** on this tab restores the eight defaults above and turns Auto Shift
  off. It preserves the saved Caps Word language, the current language selected
  by a key and the Leader timeout. A full factory reset also clears the two
  AK820 settings.
- **Layout import** can send settings the keyboard never advertised. Beta.6
  rejects unsupported numbers, including standard 22 and 23, without changing
  the two AK820 settings. Vial may omit the error. A layout file cannot
  transfer these two values.

`AS_ON`, `AS_OFF` and `AS_TOGG` select Auto Shift for the current session.
Saving other settings leaves that choice in effect if the Auto Shift checkboxes
are unchanged. Changing a checkbox in group 3 applies the group's saved state.

## Where behavior differs

- Vial numbers 22 and 23 mean **Permissive Hold** and **Hold On Other Key
  Press**. Neither option is available here. Pressing another key while
  Mod-Tap or Layer-Tap is pending selects hold. The remaining unsupported
  controls stay hidden.
- [Caps Word](CONFIGURATION.md#caps-word) defaults to Russian rules. Select
  English with `0x7e00`, Russian with `0x7e01`, or toggle with `0x7e02` for
  the session. These keys leave the computer's layout alone. The
  [Leader](COMPACT-LEADER.md) timeout defaults to 300 ms (1–1,000 ms).
  Both saved values use [separate AK820 commands](MODULE-STORAGE.md).
- Physical Auto Shift, Mod-Tap, Layer-Tap, Space Cadet and Tap Dance actions
  skip macro tap delays. An extended Vial macro tap uses field 18 even for
  Caps Lock. Separate macro Down and Up commands use neither delay.
  Combo inputs and outputs bypass Auto Shift. A held physical Shift remains
  active.
- The [project tools](SETTINGS-BACKUP.md) keep live backup, export, restore
  and update with settings transfer disabled for version 3. Beta.6 does not
  import settings from earlier AK820 builds.

The [offline check](https://github.com/dvino/ak820/blob/v0.6.0-beta.6/audits/beta6-density-20261226/gui-classic.json) used
the Vial 0.7.5 editor and protocol code with simulated transport and a CPU
model of the linked image. It covers the settings part of layout import.
Physical USB behavior and storage on a keyboard remain unverified.
