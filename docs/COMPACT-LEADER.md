Русский перевод: [Компактный Leader](ru/COMPACT-LEADER.md).

# Compact Leader

Press Leader, then one selector within 300 ms by default to run a Vial macro.

Changing assignments or macros requires an authorized settings write. See [settings
backup](SETTINGS-BACKUP.md) and [write-failure limits](QMK-SETTINGS.md).

Leader is included in the `main` release profile. Assign
`QK_LEAD` to a physical key in Vial and edit the desired macro in Vial. For
example, press and release Leader, then press `1` within 300 ms to run macro
slot `0`. The two keys do not type their usual characters; the macro runs on
the next idle matrix tick.

| Selector | Vial macro slot |
| --- | --- |
| `1` through `9` | `0` through `8` |
| `0` | `9` |
| `A` through `F` | `10` through `15` |
| `F1` through `F16` | `0` through `15` |
| Keypad `1` through `9` | `0` through `8` |
| Keypad `0` | `9` |

Selectors use basic keycodes on the active layer. Shift and Caps Word do not
change the mapping. Encoded modifier keys, tap-hold keys and Space Cadet keys
are not selectors. The Leader timeout uses selector 23 in the
[separate AK820 settings](MODULE-STORAGE.md). The default is 300 ms and
the range is 1–1,000 ms. Classic Vial hides this field. Saving or resetting
[QMK Settings](QMK-SETTINGS.md) and importing a layout leave the timeout
unchanged.

For a source build, `AK820_LEADER_TIMEOUT` sets the default at compile time. Its
range is 1–1000 ms. For a direct QMK Make build, pass e.g.
`EXTRAFLAGS=-DAK820_LEADER_TIMEOUT=500`; a bare Make variable of that name does
not set the C define. The release builder does not expose this compile-time
default. A changed image is a development image and needs its own exact-image
qualification before installation.

## Cancellation and held keys

Pressing another ordinary nonmodifier keyboard key, including Escape, consumes
that key and cancels the sequence. Modifier keys and other controls cancel the
sequence and perform their normal action. At the configured timeout the
sequence expires; the next key acts normally.
A new, released-and-pressed Leader prefix restarts the timeout. Duplicate
presses of a held prefix do not restart it. Only one macro can wait for an idle
tick; additional prefix presses while it waits are consumed and ignored.

Keys held before Leader keep their normal release. Leader consumes the release
of each prefix or selector whose press it consumed, even after a layer change.
Clearing the keyboard, changing NKRO mode or starting Vial unlock cancels the
sequence and any macro waiting to run. Held keys must be released before they
can act again after that cancellation.

## Other features

A physical `QK_LEAD` key starts the sequence. A `QK_LEAD` action generated
by Combo, Tap Dance, a Vial macro `EXT_TAP` or an encoder action can also start
it. The selector must be a basic physical matrix key; an encoder turn,
generated action, macro output or Repeat output cannot select a macro. Prefix
and selector keys bypass Combo, Repeat, Caps Word and One Shot processing.
Any earlier buffered Combo input is resolved before the prefix starts.
Existing tap-hold handling resolves a prior pending hold before admitting the
prefix.

A queued One Shot modifier remains queued until the next ordinary consuming
key. Leader controls do not consume it. Macro output follows the existing Vial
macro rules: effective held or queued modifiers can affect that output, and
normal macro actions can change Caps Word or Repeat state. The existing Vial
interpreter runs synchronously once dispatched; this feature adds no second
macro engine or output queue.

Device timing and physical behavior require separate validation; host and linked CPU tests do not establish them.
