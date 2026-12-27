[Русский перевод](../ru/profiles/main.md)

# main

Use the six layers to group actions by task. In Vial, select a layer and assign keys and both directions of the encoder. The same image includes 6KRO and NKRO, GUI lock, Mac/PC mode, Ctrl/GUI swap, Mouse Keys and Direct lighting.

## Key assignments

- Use Mod-Tap, Layer-Tap and Space Cadet for separate tap and hold actions.
  Mod-Tap and Layer-Tap wait for release or the 200 ms Tapping Term by default;
  Space Cadet selects hold when another key is pressed. Auto Shift starts
  disabled. Enable it with `AS_ON` or QMK Settings.
- Set up eight Combos of two to four keys, eight Tap Dance entries and eight Key Overrides. Each has a separate set of slots.
- Leader followed by a digit or A–F selects one of the 16 saved Vial macros.
  The shared buffer holds 4 KiB. Dynamic Macros provide two temporary
  recordings of up to 16 completed taps each.
- The C indicator follows Caps Lock or Caps Word. W shows an active upper layer and pulses during GUI lock. OS normally reflects Mac/PC mode. An application can override OS for up to three seconds after its last refresh.

The [feature catalog](../FEATURES.md) lists supported keycodes, combinations and limits. See [settings](../QMK-SETTINGS.md) for the adjustable timeouts.
