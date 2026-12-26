Русский перевод: [Компактный Auto Shift](ru/COMPACT_AUTOSHIFT.md).

# Compact Auto Shift

Auto Shift starts disabled in `main` (QSID 3 = 0). An ordinary key such as
A can send its press after debounce without waiting for release. Keys assigned
to a Combo can still wait for the other key.

With Auto Shift enabled, tap A for `a` or hold it for 175 ms for `A` on a US
layout. The computer's layout determines the character. The hold interval is
configurable. A reset restores 175 ms and turns Auto Shift off. To enable it
until restart, use `AS_ON`. Before changing the saved setting, read the
[standard Vial compatibility warning](QMK-SETTINGS.md).

## Using Vial

Open your keyboard in Vial. You can assign `AS_ON`, `AS_OFF` or `AS_TOGG` to a
physical key to turn Auto Shift on, off or switch it until restart, while the
selected categories remain unchanged. `AS_ON`, `AS_OFF` and `AS_TOGG` do not change the
saved preference. These mappings require a settings write.

QMK Settings entry 3 stores whether Auto Shift starts enabled and which categories
are excluded. Its value adds the desired flags, with enabled 1 and exclusions
for punctuation 4, digits 8 or letters 16.
Default 0 means disabled. Set 1 to enable it with no
exclusions. For example, 9 enables it but excludes digits. A successful change
applies immediately and persists after restart. Entry 4 sets the interval from
1 to 1000 ms. `AS_UP`,
`AS_DOWN` and `AS_RPT` are not supported.

Settings writes require explicit authorization; compatibility alone does not
authorize them. On affected firmware, avoid standard Vial QMK Settings Save and Reset until the client and
exact image are confirmed compatible: saving an unrelated value can change the
Caps Word language. See [QMK Settings](QMK-SETTINGS.md) and
[backup and restore](SETTINGS-BACKUP.md) for details and recovery limits.

## Keys and timing

The engine accepts direct physical basic keys: A–Z, 1–0, Minus through Slash
(including the non-US hash key), and the non-US backslash key. It does not delay
Space, Enter, Tab, Backspace, navigation keys, function keys or modifiers.
The host keyboard layout determines the printed characters.

A release before the configured interval sends an ordinary press and release. At
the interval or later,
the engine holds the key with left Shift until its physical release. The host
can repeat that held shifted key. A different press before the threshold sends
the pending key without adding Shift, before processing the new key. Its
physical release still releases the original key.

Only one key can be processed by Auto Shift at a time. Other keys work
immediately while it remains down, but cannot start another Auto Shift decision.
The added Shift affects other keys pressed while that key is held. Releasing it
removes its added Shift, but a physical Shift or another held modifier remains.

Existing modifiers bypass the delay. These include held Shift, Ctrl, Alt and
GUI (Windows or Command), and a One Shot modifier waiting for the next key. A real Shift press
that interrupts a pending key is processed after the pending ordinary press.
Caps Word still processes the emitted key. Repeat and Alternate Repeat remember
the automatically added Shift.

## Other actions

In the firmware source in this tree, failed Combo inputs bypass Auto Shift.
Routing them through Auto Shift is deferred after a candidate main image overflowed
its CODE window by 156 bytes; this deferral has not been shown to fit. Successful
Combo outputs bypass Auto Shift by default. An experimental,
non-catalog source build can define `AK820_COMBO_AUTOSHIFT` with compact Combo,
Auto Shift and tapping enabled. For an eligible successful output, timing starts
when the second input completes the pair; the first input release ends the output.
Disabled or filtered Auto Shift, active modifiers, a busy owner and ineligible
outputs retain the immediate Combo path. This is a compile-time opt-in, not a
persistent setting or release profile option. Standard profile names and build
metadata alone do not identify an image built with this define. The opt-in has
host tests only and still needs exact-image stack, interrupt and regression
qualification.

Mod-Tap, Layer-Tap and Space Cadet taps also bypass Auto Shift. Encoder actions,
macros and generated Repeat actions are immediate.

The key action selected when pressed is retained through release. Changing a mapping or layer
while the key is pending or held cannot change its eventual release. Clearing
the keyboard, starting Vial unlock or switching the NKRO mode cancels the owner;
subsequent ticks and releases cannot revive it. `AS_OFF` prevents new decisions
and preserves an already emitted key until its physical release. An interrupted
pending key is resolved before the physical control key changes the mode.

This is a bounded board feature. It does not enable upstream QMK Auto Shift,
Retro Shift, per-key callbacks or repeat-on-second-tap. The timing and report-wide Shift behavior follow the
relevant concepts in the [QMK Auto Shift documentation](https://docs.qmk.fm/features/auto_shift).
