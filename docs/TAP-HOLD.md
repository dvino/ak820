Русский перевод: [Mod-Tap и Layer-Tap](ru/TAP-HOLD.md).

# Mod-Tap and Layer-Tap

Assign `MT(MOD_LCTL, KC_ESC)` to a key. Tap it for Escape or hold it for
left Control. With `LT(1, KC_SPC)`, a tap sends Space and a hold activates
layer 1. Layers 0–5 are available.

## When a press becomes a hold

The default **Tapping Term** is 200 ms. Releasing the key before the deadline
sends the tap action. Reaching the deadline selects the hold action. A zero
term selects hold at the next check.

By default, pressing another key while the decision is pending waits for the
first release or the deadline. For example, press Ctrl-Tap-Escape, press C
and release Escape within the term. The keyboard sends Escape and C in order.
To use Ctrl+C immediately on the C press, enable **Hold On Other Key Press**.

Change the decision in [QMK Settings](QMK-SETTINGS.md).

| Option | Effect on physical Mod-Tap and Layer-Tap keys |
| --- | --- |
| Permissive Hold | Completing a press and release of another key while the first is down selects hold. |
| Hold On Other Key Press | Another press selects hold without waiting for its release. |
| Chordal Hold | A second press on the same hand selects tap first. Other pairs follow the remaining settings. Space and the encoder are neutral. |
| Retro Tapping | Releasing an unused hold sends the tap action. |
| Quick Tap Term | Tap and press the same key again within the interval to hold its tap action for system repeat. The default is 200 ms. |
| Flow Tap | During fast typing, matching letter, Space, semicolon, comma, period and slash keys resolve as taps on press. The effective interval is capped at 500 ms. Zero disables it. |

The hand split puts 6, Y, H and N on the right. Flow Tap skips shortcuts
with Control, GUI or left Alt. The keyboard tracks one pending decision and
buffers up to 16 later events. A full buffer resolves an undecided key
as a hold and processes the events in order. Ordinary keys outside a pending
gesture do not wait for this timer.

## Layers and One Shot

- `MO(n)` holds layer `n`. Releasing it leaves independent holds active.
- `TT(n)` inverts the layer while pressed. Five consecutive taps toggle it
  until toggled again. Change this count with **Tapping Toggle**. At zero,
  only the temporary inversion remains.
- `LLCK` locks the highest active layer. Use it again to unlock. Pressing
  `MO`, `LM` or `TT` for that layer also unlocks it. A separate hold can
  keep the layer active until released.
- `DF(n)` changes the default layer for this session. `PDF(n)` saves the
  default layer across restarts.

Tap `OSM(mods)` to queue modifiers or `OSL(n)` to select a layer for the next
eligible key or encoder turn. Hold the key to use it with another key.
Queued modifiers combine and stay active until the consuming key is released.
While that key is held, another `OSM` works only as a held modifier.

Five quick taps lock a One Shot modifier or layer. Tap it again to unlock.
**One Shot Keys** sets this count and the timeout for unused selections
(5,000 ms by default, zero for no expiry). Counts below two disable One Shot
locking. For `TT`, `OSM` and `OSL`, consecutive taps must fit both the
Tapping Term and Quick Tap Term. A zero Quick Tap Term prevents repeated
taps from forming a series.

`OS_ON`, `OS_OFF` and `OS_TOGG` save the enabled state. Disabling One Shot
clears queued and locked actions. Held actions still end on release, and
`OSM` and `OSL` work as momentary keys.

Combo and Tap Dance outputs support generated `OSM`, `OSL`, `MO`, `LM`, `TT`,
Layer Lock, Space Cadet, Grave Escape, Leader start, Combo controls, NKRO
controls, `PDF` and language commands. Generated OSM and OSL can queue One
Shot actions. Their holds follow the generated press and release. These are
gesture outputs; they do not make macro-generated events physical keys or
allow them to select a Leader macro.

Vial macros can also use paired `EXT_TAP` actions for OSM, OSL, TT, `PDF`, One
Shot controls, Combo controls, Dynamic Macro controls, Leader start and
language commands. A paired OSM tap can queue or lock a modifier. Separate
OSM DOWN and UP actions only hold and release a modifier. Separate OSL DOWN or
UP actions are unsupported. This support is specific to the AK820 profile and
does not establish full QMK semantics for other generated actions or sources.

## Space Cadet

| Key | Hold | Tap |
| --- | --- | --- |
| `SC_LSPO` / `SC_RSPC` | Left / right Shift | `(` / `)` |
| `SC_LCPO` / `SC_RCPC` | Left / right Control | `(` / `)` |
| `SC_LAPO` / `SC_RAPC` | Left / right Alt | `(` / `)` |
| `SC_SENT` | Right Shift | Enter |

Parentheses use Shift+9 and Shift+0. The characters depend on the host layout.
Space Cadet uses the Tapping Term and selects hold on another press.

## Macro on tap, layer on hold

For a physical matrix key, enter `0x40F0 + 0x100 × layer + slot` as a numeric
keycode. The layer is 0–5 and the macro slot is 0–15. For example, `0x41F0`
runs macro 0 on tap and holds layer 1 on a long press or another key press.
This AK820 extension shares the Tapping Term with Space Cadet.

A macro that generates an ordinary Mod-Tap or Layer-Tap sends its tap key.
A macro does not start a new physical tap-hold decision. An extended tap
(`EXT_TAP`) can queue a One Shot modifier or layer. Separate OSM down and
up commands press and release the modifier without queuing it.
