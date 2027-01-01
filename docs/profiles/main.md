[Русский перевод](../ru/profiles/main.md)

# main

Beta v0.7.0-beta.1 uses the `main` profile with all 17 modules. It is a clean reset: settings from stable 0.6.0 and earlier beta builds are not migrated. Use the six layers to group actions by task. In Vial, select a layer and assign keys and both directions of the encoder. The image includes 6KRO and NKRO, GUI lock, Mac/PC mode, Ctrl/GUI swap, Mouse Keys and Direct lighting.

## Key assignments

- Use Mod-Tap, Layer-Tap and Space Cadet for separate tap and hold actions.
  Mod-Tap and Layer-Tap wait for release or the 200 ms Tapping Term by default;
  Space Cadet selects hold when another key is pressed. Auto Shift starts
  disabled. Enable it with `AS_ON` or QMK Settings.
- Set up eight Combos of two to four keys, eight Tap Dance entries and eight Key Overrides. Each has a separate set of slots.
- Leader followed by a digit on either block, A–F or F1–F16 selects one of the 16 persistent Vial
  macros. The shared buffer holds 4 KiB. Dynamic Macros provide two temporary
  RAM recordings with 255 completed taps shared between them.
- The C indicator follows Caps Lock or Caps Word. W shows an active upper layer and pulses during GUI lock. OS normally reflects Mac/PC mode. An application can override OS for up to three seconds after its last refresh.

The [feature catalog](../FEATURES.md) lists supported keycodes, combinations and limits. See [settings](../QMK-SETTINGS.md) for the adjustable timeouts.
