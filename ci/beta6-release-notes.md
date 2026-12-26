# AK820 v0.6.0-beta.6

One `main` profile combines all 17 modules. Tap Dance, Mouse Keys, NKRO,
GUI lock, Mac/PC mode, Ctrl/GUI swap, Space Cadet and Grave Escape can now
be used alongside Key Overrides, Auto Shift, Leader, both kinds of macros
and VialRGB Direct. Switching tasks no longer requires a different image.

Auto Shift starts disabled on a fresh setup or after reset. It no longer
delays ordinary typing by default. Combo inputs can still wait for the second
key. Use `AS_ON` to enable Auto Shift until restart. Its default hold interval
is 175 ms. Saving QMK Settings in standard Vial can also change the Caps Word
language.

Typing and volume changes no longer wait for USB on the first busy report.
If the computer stops reading, rapid changes can still merge. Switching
NKRO keeps pending releases on their original endpoint. Changing the USB
protocol or resuming from sleep clears both keyboard report formats.

When importing a native layout, missing Fn encoder assignments now use
the correct directions for fast forward and rewind.

A keymap reset refreshes Combos and Key Overrides immediately. An interrupted
reset leaves incomplete data unavailable. A failed settings save no longer
activates the unsaved value.

Earlier settings images are unsupported. Backup, export, restore and update
with settings transfer remain unavailable for version 3 settings. Keep the
original OEM recovery copy.
