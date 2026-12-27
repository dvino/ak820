Русский перевод: [Комбинации клавиш](ru/COMBOS.md).

# Combos

A Combo replaces two to four keys pressed together with a single action.
For example, set J and K as inputs and Escape as the output. Press J and K
together to send Escape. Press J alone to type J after the waiting period
or on release, whichever comes first.

## Configure in Vial

Open **Combos**, choose one of eight slots and assign up to four different
ordinary keys (`KC_A` through `KC_EXSEL`). The order and empty fields do not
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

Combo and [Tap Dance](COMPACT-TAP-DANCE.md) accept the same actions.

- An ordinary key or a modifier, optionally with a QMK modifier prefix.
- A consumer key from `KC_AUDIO_MUTE` to `KC_LAUNCHPAD` without a prefix.
- Any unmodified Mouse Keys keycode from `KC_MS_UP` (`0xCD`) through
  `KC_MS_ACCEL2` (`0xDF`), including cursor, button, wheel and acceleration
  actions.
- `CW_TOGG` to toggle Caps Word.
- `MO`, `LM`, `TO`, `TG` or `DF` for layers 0–5.
- `KC_NO` to leave the field empty.

Other special actions, including nested dances and macros, are rejected.
Vial can show more choices than the keyboard accepts.

## Key behavior

If J+K and J+K+L are both defined, J+K waits while J+K+L is still possible.
The longest complete match wins. Equal matches use the lowest slot number.
A release, a nonmatching key, an encoder turn or the timeout settles the
pending keys. Any inputs beyond the chosen match are sent in order. With
no complete match, all buffered keys are sent normally.

Only one Combo is active at a time. Its output stays down until the last
matched key is released. For example, `MO(1)` keeps layer 1 active after
the first key goes up. Mouse Keys outputs share held state with other sources:
the action remains active until its final owner releases it. Combo inputs and
generated outputs bypass Auto Shift.
See [settings backup limits](SETTINGS-BACKUP.md) before changing versions.
