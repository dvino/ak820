Русский перевод: [Комбинации клавиш](ru/COMBOS.md).

# Combos

A Combo replaces two to four keys pressed together with a single action.
For example, set J and K as inputs and Escape as the output. Press J and K
together to send Escape. Press J alone to type J after the waiting period
or on release, whichever comes first.

## Configure in Vial

Open **Combos**, choose one of eight slots and assign up to four different
keys. Keyboard, system, media and Mouse Keys codes are supported
(`0x04`–`0xC2` and `0xCD`–`0xDF`). The order and empty fields do not
matter. A slot takes effect when it has at least two inputs and an output.
Clear all fields to empty the slot. Layer actions, modifiers, macros and
encoder turns cannot start a Combo.

All slots share one interval measured from the first press. The default is
40 ms. Set it in [QMK Settings](QMK-SETTINGS.md) under **Combo** (0–10,000 ms).
Zero leaves no waiting window. Assign `CM_ON`, `CM_OFF` or `CM_TOGG` to
control matching until restart. A change of state settles pending input and
clears held actions. Release held keys before typing again. Saved slots stay
unchanged. Combos start enabled.

## Outputs

Combo outputs use a defined subset of keycodes in the `main` profile.

- Keyboard, modifier and consumer or system keycodes, with supported QMK
  modifier prefixes. Mouse Keys keycodes from `KC_MS_UP` (`0xCD`) through
  `KC_MS_ACCEL2` (`0xDF`) are also accepted, with or without a modifier.
- Layer actions for layers 0–5, One Shot layer and modifier actions,
  `QK_LAYER_LOCK` and the Lower and Upper keys for Tri Layer.
- `BL_ON`, `BL_OFF`, `BL_TOGG`, `BL_DOWN`, `BL_UP`, `BL_STEP` and `BL_BRTG`.
  `BL_STEP` advances through the backlight modes, including Vial Direct.
  `BL_BRTG` switches between breathing and solid modes.
- Fourteen RGB actions. They take effect on release. Shift reverses paired
  adjustments.
- `AS_ON`, `AS_OFF` and `AS_TOGG` control Auto Shift for the session.
  `AS_UP` and `AS_DOWN` change its timeout by 5 ms, within 0–1,000 ms.
  `AS_RPT` types the timeout when Dynamic Macro is idle and printing is not
  blocked.
- Vial macro slots `M0`–`M15`, Dynamic Macro record, stop and play controls,
  Repeat and Alt Repeat, and 33 Magic commands. These include the on, off
  and toggle commands for NKRO and the Escape/Caps Lock swap.
- `OS_ON`, `OS_OFF` and `OS_TOGG` control One Shot. The three Key Override
  controls are also accepted.
- `DT_UP`, `DT_DOWN` and `DT_PRNT` adjust or type the current tapping term.
- `CM_ON`, `CM_OFF` and `CM_TOGG` control Combo recognition. Disabling it
  also disables the Combo that turned it off. Put `CM_ON` on a separate key.
- `GESC` chooses Escape or Grave on press. Leader starts the wait for a
  macro selector. See [Leader](COMPACT-LEADER.md).
- `CW_TOGG` toggles Caps Word. The English, Russian and toggle commands
  change the Caps Word rules. They do not switch the OS keyboard layout.
- `KC_NO` leaves the output field empty.

Vial can show more choices than the keyboard accepts. For example, a Combo
cannot start a Tap Dance. Macro playback is synchronous. A macro
with delays can stall input, and a macro cannot start another macro.

## Key behavior

If J+K and J+K+L are both defined, J+K waits while J+K+L is still possible.
The longest complete match wins. Equal matches use the lowest slot number.
A release, a nonmatching key, an encoder turn or the timeout settles the
pending keys. Any inputs beyond the chosen match are sent in order. With
no complete match, all buffered keys are sent normally.

Only one Combo is active at a time. Its output stays down until the last
matched key is released. For example, `MO(1)` keeps layer 1 active after the
first key goes up. One Shot actions use the generated press and release.
`MO` and `LM` hold their layer or modifier, while `TT` applies its tap series
rules. `PDF` saves the new default layer when its generated press is released.
Mouse Keys outputs share held state with other sources. The action remains
active until its final owner releases it.

When Auto Shift is enabled, an eligible basic key output from a successful
Combo enters Auto Shift. Auto Shift can finish a shifted tap when its timeout
expires before the last matched input is released. Combo ownership still ends
on that last release. Earlier inputs replayed after an unsuccessful match
bypass Auto Shift. Tap Dance, macro and encoder actions also bypass Auto Shift.
See [settings backup limits](SETTINGS-BACKUP.md) before changing versions.
