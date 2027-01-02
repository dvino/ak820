Русский перевод: [Клавиши Win/GUI](ru/GUI-CONTROL.md).

# GUI controls

Temporarily suppress or restore GUI modifier output.

It starts off and lasts until restart.


GUI lock is included in the `main` profile.

While GUI lock is on, W pulses through a 2000 ms brightness cycle. Turning the
lock off stops the pulse. An active or default layer above 0 takes priority and
lights W steadily. C and OS remain independent.

| Keycode | Action |
| --- | --- |
| `GU_OFF` | Suppress the left and right GUI modifier bits in keyboard reports. |
| `GU_ON` | Allow both GUI modifiers again. |
| `GU_TOGG` | Toggle between those states. |

GUI is the Windows key on Windows and usually Super/Meta on Linux. The change
applies on press; releasing the control does not change its state. It lasts
until restart, which enables GUI again. It is not saved to flash.

The three controls preserve queued One Shot modifiers and Repeat history.

Turning GUI off immediately releases its bits in the report while preserving
other keys and modifiers. Physical, encoded, One Shot and generated modifiers
use the same output mask. Their internal owners remain intact. Turning GUI on
while a GUI key remains held exposes that held modifier immediately; release
it first if that is unwanted.

A held GUI key still counts as a modifier inside Auto Shift, so it bypasses
the Auto Shift delay even while GUI output is disabled. Dynamic Macros also
retain the recorded GUI modifier; this filter controls whether it is sent.

A clear, NKRO switch or suspend cleanup releases its ordinary owners and keeps
the selected GUI mask. GUI lock does not enable other Magic actions or
persistent QMK Settings.

## Ctrl/GUI swap

Swap left and right Ctrl and GUI output mappings for the session.


The `main` profile also includes three Ctrl/GUI mapping keycodes in Vial:

| Keycode | Action |
| --- | --- |
| `CG_SWAP` (`0x701b`) | Swap left Ctrl with left GUI and right Ctrl with right GUI. |
| `CG_NORM` (`0x701c`) | Restore the normal mapping. |
| `CG_TOGG` (`0x701d`) | Toggle between normal and swapped mappings. |

The mapping is applied to output before GUI lock filters GUI bits. Internal
modifier owners are preserved, so changing the mapping does not discard held
modifiers. The selection lasts until reboot and is not saved. It does not add
persistent Magic settings.

## Escape/Caps Lock swap

Swap the Escape and Caps Lock output keys for the current session.

| Keycode | Action |
| --- | --- |
| `EC_SWAP` (`0x7020`) | Swap Escape and Caps Lock. |
| `EC_NORM` (`0x7021`) | Restore their normal mapping. |
| `EC_TOGG` (`0x7022`) | Toggle the mapping. |

This setting is not saved. It remains active across unchanged QSID 21 writes
and writes to other settings. A changed QSID 21 value, classic QMK Settings
Reset or keyboard reinitialization applies the saved QSID 21 value and clears
the session swap. QSID 21 still contains its ten saved options in bits 0–9.

The saved Caps Lock/Control options and Grave/Escape option take priority over
this session swap. The swap also remaps the locking Caps Lock keycode.
Assign these commands to a matrix key or encoder direction, or use them as a
macro Tap/Down action, Combo output or Tap Dance output. A macro Up action only
releases a key and does not run the swap command.
