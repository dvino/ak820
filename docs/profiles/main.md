[Русский перевод](../ru/profiles/main.md)

# main

The `main` image in 0.7.0-beta.2 includes all 17 modules. Installation
resets settings. In Vial, assign keys and both encoder directions for
each of the six layers. Main supports 6KRO and NKRO, GUI lock, Mac and
PC modes, Ctrl/GUI swap, Mouse Keys and Direct lighting.

## Key assignments

- Use Mod-Tap, Layer-Tap and Space Cadet for separate tap and hold actions.
  Mod-Tap and Layer-Tap wait for release or the 200 ms Tapping Term by default.
  Space Cadet selects hold when another key is pressed. Auto Shift starts
  disabled. Enable it with `AS_ON` or QMK Settings.
- Set up eight Combos of two to four keys, eight Tap Dance entries and eight Key Overrides. Each has a separate set of slots.
- Leader followed by a digit on either block, A–F or F1–F16 selects one of the 16 persistent Vial
  macros. The shared buffer holds 4 KiB. Dynamic Macros provide two temporary
  RAM recordings with 255 completed taps shared between them.
- Built-in lighting highlights assignments on active layers. In
  [Direct mode](../DIRECT.md) the computer controls the colors.
- The [C indicator](../INDICATORS.md) follows Caps Lock or Caps Word.
  W stays on while an upper layer is active. Otherwise it pulses when
  GUI is locked. OS normally shows Mac/PC mode. AK Configurator can
  supply the input language to Caps Word independently of this light.

The [feature catalog](../FEATURES.md) lists supported keycodes, combinations and limits. See [settings](../QMK-SETTINGS.md) for the adjustable timeouts.
