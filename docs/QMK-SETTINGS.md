Русский перевод: [Настройки QMK](ru/QMK-SETTINGS.md).

# QMK Settings in Vial

Open **QMK Settings** in classic Vial. The current `main` configuration uses
QMK Settings v4 and implements the standard selectors exposed by Vial 0.7.5,
except selector 8. QSID is the setting number in the Vial protocol. Times are
in milliseconds. [Key assignments](CONFIGURATION.md) are separate. Field names
and selector numbers follow the [Vial 0.7.5 settings definition](https://github.com/vial-kb/vial-gui/blob/e42622c352b69eff523a467718db487ab9c9cbf2/src/main/resources/base/qmk_settings.json).

## Standard settings

| Tab and field | QSID | Range | Default | Effect |
| --- | ---: | --- | --- | --- |
| Grave Escape · four modifier options | 1 | Four checkboxes | All off | Send Escape when Alt, Control, GUI or Shift is held. |
| Combo · Time out period for combos | 2 | 0–10,000 | 40 | Maximum interval for the keys of a [Combo](COMBOS.md). |
| Auto Shift · seven options | 3 | Seven checkboxes | All off | Includes Enable, modifiers, key exclusions and repeat behavior. Auto Shift is off by default. |
| Auto Shift · Timeout | 4 | 0–1,000 | 175 | Hold threshold before Auto Shift adds Shift. |
| One Shot Keys · tap toggle count | 5 | 0–50 | 5 | Quick taps to lock a One Shot modifier or layer. Values 0 and 1 disable locking. |
| One Shot Keys · timeout | 6 | 0–60,000 | 5,000 | Time before an unused one-shot key is released. Zero disables the timeout. |
| Tap-Hold · Tapping Term | 7 | 0–10,000 | 200 | Time to decide between tap and hold. |
| Mouse keys · movement delay | 9 | 0–10,000 | 10 | Delay before repeated cursor movement. The first movement is immediate. |
| Mouse keys · cursor interval | 10 | 0–10,000 | 20 | Interval between repeated cursor reports. |
| Mouse keys · cursor step | 11 | 0–1,000 | 8 | Base cursor movement per report. |
| Mouse keys · maximum cursor speed | 12 | 0–1,000 | 10 | Cursor speed multiplier at the end of acceleration. |
| Mouse keys · cursor acceleration time | 13 | 0–1,000 | 30 | Repeat intervals to reach maximum cursor speed. |
| Mouse keys · wheel delay | 14 | 0–10,000 | 10 | Delay before repeated wheel movement. The first movement is immediate. |
| Mouse keys · wheel interval | 15 | 0–10,000 | 80 | Interval between repeated wheel reports. |
| Mouse keys · maximum wheel speed | 16 | 0–1,000 | 8 | Wheel speed multiplier at the end of acceleration. |
| Mouse keys · wheel acceleration time | 17 | 0–1,000 | 40 | Repeat intervals to reach maximum wheel speed. |
| Tap-Hold · Tap Code Delay | 18 | 0–1,000 | 0 | Hold a generated macro tap before release. |
| Tap-Hold · Tap Hold Caps Delay | 19 | 0–1,000 | 80 | Hold a basic Caps Lock macro tap before release. |
| Tap-Hold · Tapping Toggle | 20 | 0–100 | 5 | Consecutive taps of `TT(n)` to toggle a layer. Zero leaves only temporary inversion. |
| Magic · ten keymap options | 21 | Ten checkboxes | All off | Saved bits 0–9 swap Caps Lock and Left Control, treat Caps Lock as Control, swap left or right Alt and GUI, disable GUI keys, swap grave and Escape or backslash and Backspace, enable NKRO, and swap left or right Control and GUI. The session-only Escape/Caps Lock swap is not a QSID 21 option. |
| Tap-Hold · Permissive Hold | 22 | Checkbox | Off | Select hold if another key is pressed and released while the first is down. |
| Tap-Hold · Hold On Other Key Press | 23 | Checkbox | Off | Select hold as soon as another key goes down. |
| Tap-Hold · Retro Tapping | 24 | Checkbox | Off | Send the tap action when an unused hold ends. |
| Tap-Hold · Quick Tap Term | 25 | 0–10,000 | 200 | Interval for a repeated tap or a series of taps. Zero disables the series. |
| Tap-Hold · Chordal Hold | 26 | Checkbox | Off | Treat an overlap on the same hand as a tap. |
| Tap-Hold · Flow Tap | 27 | 0–10,000 | 0 | Select taps immediately during typing. Zero disables Flow Tap. The effective limit is 500 ms. |

Vial 0.7.5 shows 44 controls for 26 standard selectors. The keyboard uses
the separate [Tap-Hold](TAP-HOLD.md) selectors 22–27. The older packed
selector 8 would duplicate several controls and is not advertised.
Standard settings use the `FE` command prefix. Four private AK820 settings
use `FD` selectors 22–25: Caps Word language, Leader timeout, saved default
layer and One Shot enable. Selectors 22 and 23 are stored in the QMK Settings
record; 24 and 25 are stored in the NVM header outside that record and its
CRC. Classic Vial does not show these private values or transfer them in
layout files. Their protocol fields and storage are described in
[Module settings storage](MODULE-STORAGE.md).

## Save, Undo and Reset

- **Save** sends each visible setting. Writes are stored one at a time. If one
  fails, earlier writes may already be stored. Stop on an error. Vial can show
  a requested value even when the keyboard rejected it.
- **Undo** discards edits that have not been sent. It cannot reverse a write.
- **Reset** (`FE 0C`) restores the standard defaults in the table, including
  the Magic fields, and turns Auto Shift off. It preserves all four private
  AK820 settings. VIA's separate keymap reset (`VIA 06`) restores the saved
  default layer and enables One Shot after a successful storage write.
- A layout import can send standard selectors directly. Unsupported selectors
  are rejected. The `FD` AK820-only values are not transferred by layout files.

The Escape/Caps Lock swap lasts for the session. QSID 21 has no saved bit
for this swap. Changing QSID 21, using **Reset** or restarting the keyboard
clears it. Writing the same QSID 21 value or changing another field preserves
the swap.

`AS_ON`, `AS_OFF` and `AS_TOGG` select Auto Shift for the current session.
Saving other settings leaves that choice in effect if the Auto Shift options
are unchanged. Changing an option in group 3 applies its saved Enable state.

Physical Auto Shift, Mod-Tap, Layer-Tap, Space Cadet and Tap Dance actions skip
macro tap delays. An extended Vial macro Tap uses field 18, including for Caps
Lock. Separate macro Down and Up commands use neither delay.

When Auto Shift is enabled, an eligible basic key sent by a successful
[Combo](COMBOS.md) can acquire Shift. Combo inputs bypass Auto Shift, even
when replayed after a failed match. A held physical Shift remains active.

The table describes source behavior. It does not establish USB behavior,
physical operation or qualification of a particular image.
