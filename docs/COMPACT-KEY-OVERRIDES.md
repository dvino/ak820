Русский перевод: [Key Overrides](ru/COMPACT-KEY-OVERRIDES.md).

# Key Overrides

Replace a key when the modifiers and layer match. A regular key assigned to
either direction of the encoder can also trigger a rule.

The `main` profile has eight Key Override rows in Vial. Each row uses a 16-bit layer mask and sets a trigger, replacement, required and forbidden modifiers, modifiers to suppress, and activation options. For example, Shift + Backspace can send Delete. An incomplete row has no effect until it contains a valid trigger and an enabled activation option on an available layer.

## Supported settings

A trigger can be a keyboard, system, consumer or Mouse Keys code from
`0x04`–`0xC2` or `0xCD`–`0xDF`. A replacement can be an ordinary key, a
modifier key or a modifier-prefixed key such as
`LSFT(KC_A)` or `LCTL(RALT)`. Repeated modifier bits count once. `KC_NO`
suppresses the trigger. Select one or more layers. All 16 layer bits
round-trip through Vial. Only layers 0–5 exist on the keyboard. If both sides
of a required modifier are selected, either side satisfies it.

All six Vial options are supported. An override can activate on trigger press, required modifier press or forbidden modifier release. It can require any selected modifier, suppress trigger re-registration, or remain active when another key is pressed. The first matching enabled row wins. Layer changes can deactivate an override but do not activate one by themselves.

Only one physical trigger is captured at a time. Other keys work normally. A second non-modifier key ends the replacement unless the row keeps it active. The original trigger returns until release unless the row suppresses re-registration. `KO_ON`, `KO_OFF` and `KO_TOGG` control the feature until restart.

Vial can save a row while it is being edited. A row without a nonzero
trigger, enabled activation or available layer stays inactive. Trigger zero is
accepted as an empty row. An all-zero row clears the slot. The image accepts
only the trigger ranges above and the supported replacement codes, including
modifier-prefixed ordinary keys. It rejects unsupported codes and the reserved
option bit.
