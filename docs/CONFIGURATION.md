Русский перевод: [Настройка клавиатуры](ru/CONFIGURATION.md).

# Configure the keyboard

Use a compatible Vial client with this firmware. Close the OEM configurator
before connecting. The old `AK820-Vial-v2` OEM adapter uses a different protocol
and is not the configuration interface for this QMK/Vial firmware.

Stable release 0.6.0 remains the stable release. Beta v0.7.0-beta.2 uses the
single `main` profile with all 17 modules and settings record v4. It resets
settings and does not migrate them from 0.6.0 or earlier beta builds. Configure
it with a compatible Vial client. There is no standalone platform installer.
AK Configurator handles first installation and updates for compatible existing
Vial firmware; an OEM backup file is optional. See
[settings backup and restore](SETTINGS-BACKUP.md).

Select a key in Vial's keyboard picture and choose an action. Vial sends keymap and lighting changes to the keyboard as you make them. OEM recovery data and a Vial layout file serve different purposes; see [settings backup and restore](SETTINGS-BACKUP.md).

## Numeric commands in classic Vial

Vial 0.7.5 displays some actions as numbers. Select a key or action field,
choose **Any** and enter the code including `0x`. For example, `0x7C5C`
toggles One Shot. Vial displays the numeric code when it reads the layout.

| Action | Codes in the same order |
| --- | --- |
| One Shot on, off, toggle | `0x7C5A`, `0x7C5B`, `0x7C5C` |
| Key Override toggle, on, off | `0x7C5D`, `0x7C5E`, `0x7C5F` |
| Tapping Term print, increase, decrease | `0x7C70`, `0x7C71`, `0x7C72` |
| Escape/Caps Lock swap, normal, toggle | `0x7020`, `0x7021`, `0x7022` |

These commands work on physical keys and as Combo or Tap Dance outputs.
Escape/Caps Lock commands can also be assigned to either encoder direction or
used in macro Tap and Down actions. Macro Up only releases a key and does not
run these commands. See [GUI controls](GUI-CONTROL.md#escapecaps-lock-swap).
Key Override rows can match keyboard, system, consumer and Mouse Keys trigger
codes. See [Key Overrides](COMPACT-KEY-OVERRIDES.md) for rule limits.
The [four AK820 settings](QMK-SETTINGS.md) are outside the classic Vial
QMK Settings form and Vial layout files.

## Keys, layers and encoder

The keyboard has six editable layers, numbered 0–5. Assign actions separately
to clockwise and counter-clockwise encoder turns.

A transparent key (`KC_TRNS`)
uses the action on the next lower active layer. `KC_NO` blocks the key and sends
nothing. Keep a working layer-switch key on any layer you use, or you may have
no convenient way back.

Layer actions have different effects:

| Action | Effect |
| --- | --- |
| `MO(n)` | Hold to activate layer *n*; release removes this hold. |
| `TG(n)` | Toggle layer *n*; another hold or default layer can keep it active. |
| `TO(n)` | Make layer *n* the only toggled layer; held layers remain active. |
| `DF(n)` | Set layer *n* as the default layer. |
| `LM(n, mods)` | Hold for layer *n* and selected modifiers; release removes this hold. |
| `TT(n)` | Hold layer *n* while pressed. Repeated taps can lock or unlock it using the saved Tapping Toggle setting. |

Layer holds are independent: releasing one key or using `TO`/`TG` does not
cancel another held key. Default layers still apply.

For example, assign `MO(1)` to a thumb key on layer 0, then put navigation keys
on layer 1 and leave the rest transparent. Hold the thumb key to use navigation;
release it to return to layer 0. `TT(n)` is a hold action with a tap-toggle threshold. See [tap-hold
behavior](TAP-HOLD.md) for timing and related actions.

### Tri Layer

Assign `TL_LOWR` and `TL_UPPR` to hold layers 1 and 2. When both layers
are active, layer 3 also becomes active. For example, place configuration
actions on layer 3 and hold the two keys together to use them.

Releasing a key ends that key's hold. Another hold, a toggle or the default
layer can keep its layer active. Tri Layer continues to supply layer 3 as
long as both layers 1 and 2 are active.

### Encoder

Set the two turn directions and the push switch separately on each layer.
The built-in layout raises the volume clockwise and lowers it counterclockwise
on layer 0. On layer 1 (Fn), clockwise is fast forward and counterclockwise
is rewind. Installation starts with these defaults, regardless of earlier
encoder assignments.

## Key actions

Send actions such as volume, playback and track control to the computer.
The keyboard can report multiple simultaneous keys using NKRO.

Standard keyboard keys and modifiers send ordinary key presses. Consumer and
system actions send media controls such as volume, play/pause or next track,
and system controls such as sleep. The host must support the corresponding HID
control for it to have an effect.

The `main` profile supports both six-key rollover (6KRO) and NKRO reports. Assign
`NK_ON`, `NK_OFF` or `NK_TOGG` to switch the report mode for the current session.
Switching clears held keys and pending actions. The saved NKRO choice in QMK
Settings controls the mode after restart. In 6KRO mode, holding more than six
distinct ordinary keys replaces all six key slots with the HID ErrorRollOver
signal. Two sources that produce the same keycode count as one key.

### Magic keymap settings

Classic Vial QMK Settings provides ten saved Magic options. They swap Caps Lock
with Left Control, map Caps Lock to Control, swap left or right Alt with GUI,
disable GUI keys, swap Grave with Escape or backslash with Backspace, set the
saved NKRO mode, and swap left or right Control with GUI. Changing these
options clears held input before applying them. See [QMK Settings](QMK-SETTINGS.md)
for the fields.

## Caps Word

Caps Word keeps Shift active for letters and selected word characters.

Assign `CW_TOGG` to a key to turn Caps Word on or off. It makes letters uppercase.
Holding both left and right Shift activates Caps Word when the second Shift is
pressed. A quick double press of left Shift also activates it when the second
press begins less than 200 ms after the first press, with left Shift released
between presses. Holding one Shift, waiting too long, pressing another key or
clearing/unlocking the mode cancels the double-press sequence. These gestures
are included in the `main` release profile. Macro events, Repeat and non-matrix inputs
do not trigger them.
Digits, Backspace, Delete and underscore continue the mode; minus is sent as
underscore. Other ordinary keys that are not letters or listed word characters
end it. The mode also ends after five seconds without a key press. For example, type `user_name7` with
Caps Word on, then press Space to turn the mode off as the next word begins.

New settings default to Russian. The saved Caps Word language is an AK820
setting and is not shown in classic Vial QMK Settings. Assign `0x7e00`,
`0x7e01` or `0x7e02` to select English, select Russian or toggle the local
selection for the session. With language sync enabled, AK Configurator can
supply the active English or Russian layout even during a word.
The local choice takes effect again when the application releases
control or three seconds pass without an update. This works independently
of the OS light. It preserves saved settings, queued One Shot modifiers
and held actions. The keyboard does not change the computer's layout.
See [C, W and OS indicators](INDICATORS.md).

Russian rules add `х`, `ъ`, `ж`, `э`, `б`, `ю` and `ё` on `LBRC`, `RBRC`,
`SCLN`, `QUOT`, `COMM`, `DOT` and `GRV`. These positions act as letters for
Caps Word; punctuation output still follows the computer's layout. Minus
becomes underscore in both rule sets. Changing the local language ends active
Caps Word only when the selection differs and removes temporary Shift.
Selecting the current language preserves the active word and timer.

## Repeat and Alt Repeat

Repeat sends the last eligible key again.
Alternate Repeat sends the opposite key for supported key pairs.

Assign `QK_REPEAT_KEY` (the `QK_REP` alias) to repeat the last repeatable key.
The firmware remembers the modifiers held with that key, so pressing `Ctrl+F`
and then Repeat sends `Ctrl+F` again. Layer controls, modifiers by themselves,
Repeat and Alt Repeat do not replace the remembered key.

Assign `QK_ALT_REPEAT_KEY` (`QK_AREP`) for a related action. With no modifier or
only Shift, examples include `J`↔`K`, `H`↔`L`, `W`→`B`, `E`→`B` and `B`→`W`; with Ctrl, Alt or
GUI, examples include `F`↔`B`, `N`↔`P` and `A`↔`E`. Arrows, Home/End,
PageUp/PageDown, Backspace/Delete, brackets, volume and media-track keys also
have opposing pairs. The captured modifiers are applied to the alternate key.
If the last key has no defined alternate, Alt Repeat sends nothing.

Vial provides eight persistent Alt Repeat rules. A row can pair ordinary keys,
supported system, consumer or Mouse Keys usages, and modifier-prefixed actions.
Each row can match in one or both directions, restrict the held modifiers or
act as a default for other keys. Among matching source rules, the one with the
most required modifiers wins; ties use the first row. A default row can have
an empty source. An empty result on a matching row suppresses the built-in pair.

## Grave Escape

One key sends Grave or Escape according to the active modifier state.

Assign `QK_GESC` to use one key for Escape and Grave.
It sends Escape normally and Grave while Shift or GUI is held. The key released
is the same one selected when it was pressed. For example, tap it for Escape or
hold Shift and press it to send Shift+Grave. The resulting character depends
on the host keyboard layout. By default Alt and Ctrl do not change this choice.
The `main` release profile can change the Grave Escape override flags through
[QMK Settings](QMK-SETTINGS.md).

## Mod-Tap and Layer-Tap

A quick press sends the tap key; holding activates its modifier or layer action.

A short tap sends the tap key; holding activates its modifier or layer. The
window defaults to 200 ms; QSID 7 can set it from 0 to 10,000 ms. At zero,
the hold is selected at the next check. With the default options, pressing
another key does not immediately select hold: the keyboard waits for the
dual-role key to be released or for its timer to expire. See [Mod-Tap and
Layer-Tap](TAP-HOLD.md) for the other decision options and layer behavior.

## Space Cadet

Shift keys send a parenthesis or Enter when tapped and act as Shift when held.

Assign `SC_LSPO` for left Shift with `(` on tap, `SC_RSPC` for right Shift with
`)` on tap, `SC_SENT` for right Shift with Enter on tap, `SC_LCPO` or `SC_RCPC`
for left or right Control with parentheses, and `SC_LAPO` or `SC_RAPC` for left
or right Alt with parentheses. Parentheses use
Shift+9 and Shift+0; the resulting characters depend on the host layout. These
actions use the configurable 200 ms Tapping Term by default. A press followed
by release within the term sends the selected tap; an interruption by another
key selects hold. The beta.2 main image supports all seven codes
`0x7C18`–`0x7C1E` as generated Combo and Tap Dance outputs, including their
press and release behavior. Combo inputs remain limited to supported basic
keyboard, system, media and Mouse Keys codes. This is not the full QMK Space
Cadet engine. See [Build profiles](BUILD-PROFILES.md) for limits.

### NKRO control

Switch the keyboard report between 6KRO and NKRO for the current session.

Assign `NK_ON`, `NK_OFF` or `NK_TOGG` to a physical key. Switching clears held
keys and pending actions, and the selection is not saved across restart. The
`main` release profile includes NKRO control.

## One Shot

Tap a modifier key once, then tap a key to apply it to that keystroke.

Assign an `OSM(...)` action to a physical matrix key or either encoder direction,
tap and release it, then press a consuming matrix key or turn the encoder. The
queued modifier remains active through the consuming action's release. Several
queued OSM modifier sets combine. Paired OSM tap actions can arm or lock the
one-shot state, which times out if unused. If another OSM is pressed while a consuming
action is still held, it acts as a held modifier only and does not queue another
set. Matrix keys and both encoder directions can set or consume One Shot.
`OSL(layer)` is also supported for a one-shot layer. A tap selects the layer for
the next physical matrix key or encoder action. It can be held momentarily and
locked using the saved One Shot tap-toggle setting. The timeout applies to an
unused selection.

`OS_ON`, `OS_OFF` and `OS_TOGG` enable, disable or toggle One Shot. The enable
choice is saved across restart. Disabling clears queued or locked One Shot
state, while modifiers or layers already consumed by a held action remain until
that action is released.

Macro key-down/key-up commands hold and release OSM as an ordinary modifier.
They do not arm or lock the One Shot queue. A macro tap uses the paired OSM tap
behavior. QSID 6 sets the saved timeout from 0 to 60,000 ms; zero disables the
timeout. The timer starts or refreshes when an unused OSM key is released.

## Combos

Configure up to eight combinations, each with two to four input keys.

`CM_ON`, `CM_OFF` and `CM_TOGG` control Combos for the session from physical
keys; they start enabled after restart. Changing the actual state sends a
buffered key first, then clears pressed keys and any remaining macro playback.
Release held keys before pressing again. The saved slots do not change.

When all distinct inputs are pressed within the selected interval, the slot
sends its configured output instead of the input keys. The interval defaults to
40 ms; QSID 2 sets it from 0 to 10,000 ms. The first key may be delayed while
the firmware checks for its partners. Inputs may be supported keyboard, system,
media or Mouse Keys codes. Outputs include ordinary and modified keys,
supported controls, generated gesture actions and Caps Word toggle. For exact
limits and examples, see [Combos](COMBOS.md).
Modifiers, layer actions, macros, encoder events and other special actions
cannot be inputs.

## Macros

Store and edit 16 keyboard macros in Vial.

There are 16 macro slots with 4096 bytes of shared storage. Record or edit
macros in Vial's macro editor. A macro runs on the keyboard, so the Vial client
does not need to remain open. For each key press, include a matching release.
Macros can include key taps, held key-down/key-up commands, delays and text.
Text is limited to ASCII bytes; Unicode text is not supported. For example, a
Ctrl+C macro presses Ctrl, presses C, releases C, then releases Ctrl. Include
a release for each key-down that should not remain held. The 4096-byte limit is
shared by all slots, so long scripts leave less space for the others. For
optional OEM recovery and settings reports, see
[Settings backup and restore](SETTINGS-BACKUP.md).

The beta.2 main image supports macro-on-tap, layer-on-hold on physical matrix
keys. Enter its AK820 keycode in an editor that accepts numeric values; see
[Tap and hold](TAP-HOLD.md#macro-on-tap-layer-on-hold) for the formula, example
and limits.

Macro `EXT_TAP` supports the 50 extended controls beyond the backlight keys
and every action supported on an encoder, except Tap Dance codes `0x5700`–
`0x5707`. Ordinary Mod-Tap and Layer-Tap codes contribute only their low-byte
tap key. Space Cadet macro taps send the selected fixed chord (Shift+9,
Shift+0 or Enter). Record, stop and play controls ignore busy playback and do
not record themselves. Leader cannot start while it is running or pending.

## Caps and layer indicators

The dedicated **C** indicator lights when host Caps Lock or local Caps Word is
active. **W** lights when any layer above layer 0 is
active, including held, toggled or default layers. These indicators work
independently of key lighting. See [C, W and OS indicators](INDICATORS.md) and [Mac/PC mode](MAC-PC.md).

## Mouse keys

Assign `KC_MS_UP`, `KC_MS_DOWN`, `KC_MS_LEFT` or `KC_MS_RIGHT` to move the
pointer. `KC_MS_WH_*` scrolls, `KC_MS_BTN1` through `KC_MS_BTN8` hold mouse
buttons, and `KC_MS_ACCEL0` through `KC_MS_ACCEL2` change acceleration while
held. QMK Settings controls cursor and wheel delay, interval and acceleration.
See [Compact Mouse Keys](COMPACT-MOUSE-KEYS.md) for keycodes, defaults and
movement limits.

## Unlocking Vial

To unlock Vial, make a fresh physical hold of Escape and left Control together
for three seconds. This also releases keys the firmware still considers held.
Release both keys after the unlock. Lock Vial again when finished configuring.

## Lighting

In Vial, select solid color, breathing, color cycle, horizontal color cycle,
VialRGB Direct or Solid Reactive Simple. Color, brightness and speed are
global settings. Brightness is limited to 160.

- `BL_ON`, `BL_OFF` and `BL_TOGG` turn lighting on, off or toggle it.
- `BL_DOWN` and `BL_UP` adjust brightness in steps of 16.
- `BL_STEP` cycles through all six modes, including Direct.
- `BL_BRTG` switches breathing to solid color and any other mode to breathing.

Each of these controls acts once on press. Holding it does not repeat the action.

### Highlight active layers

With a built-in effect, hold Fn or activate another upper layer. The keyboard
shows the current assignments without a computer. For each key it checks
active layers from 5 down to 1, including the default layer. `KC_TRNS` lets
the next active layer decide the color. For example, if layer 3 is transparent
and layer 1 assigns volume up, the key is cyan.

| First assignment found | Light |
| --- | --- |
| System or media action, `0x00A5–0x00C2` | Cyan |
| Lighting control, `0x7800–0x7806` or `0x7820–0x7834` | Magenta |
| Disabled key, `KC_NO` | Off |
| Other assignment | White |
| All active upper layers are transparent | White at one eighth brightness |

Turning off key lighting or suspending USB hides the hints. The Vial unlock
animation takes priority. The separate [C, W and OS lights](INDICATORS.md)
continue to indicate status.

### Direct

In Direct mode the computer chooses all 82 colors. A compatible application can
read the active layers and update the palette itself. Without those updates the
stored colors stay the same when layers change. The palette lives in RAM and
is lost on restart. See [Direct palette](DIRECT.md) for the controls and protocol.

### Solid Reactive Simple

Press a key to light its LED. Each LED fades independently. Holding or
releasing the key does not change the fade time. Switching modes, turning
off the lights, suspending USB or reloading settings clears the effect.

| Speed | Fade time |
| --- | ---: |
| 0–63 | 2,048 ms |
| 64–127 | 1,024 ms |
| 128–191 | 512 ms |
| 192–255 | 256 ms |

## Limits

The available profiles and their limits are listed in
[Build profiles](BUILD-PROFILES.md). A Vial control alone does not add firmware
support. Before assigning an action, check that it is supported by the installed
firmware.

The `main` profile includes compact [Tap Dance](COMPACT-TAP-DANCE.md),
[Key Overrides](COMPACT-KEY-OVERRIDES.md) and [QMK Settings](QMK-SETTINGS.md).
The other source build configurations are documented in [Build profiles](BUILD-PROFILES.md).
