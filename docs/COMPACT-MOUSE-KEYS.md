Русский перевод: [Управление мышью с клавиатуры](ru/COMPACT-MOUSE-KEYS.md).

# Compact Mouse Keys

Move the pointer, scroll or hold mouse buttons with keyboard keys. Assign the
keycodes to physical keys in Vial in a build that includes Mouse Keys.

| Action | Keycodes |
| --- | --- |
| Move the pointer | `KC_MS_UP`, `KC_MS_DOWN`, `KC_MS_LEFT`, `KC_MS_RIGHT` |
| Hold or release a mouse button | `KC_MS_BTN1` through `KC_MS_BTN8` |
| Scroll vertically | `KC_MS_WH_UP`, `KC_MS_WH_DOWN` |
| Scroll horizontally | `KC_MS_WH_LEFT`, `KC_MS_WH_RIGHT` |
| Temporarily change acceleration | `KC_MS_ACCEL0` through `KC_MS_ACCEL2` |

The first cursor or wheel movement is attempted immediately. While a direction
is held, the configured delay and interval control repeated reports. Cursor and
wheel speed increase over the configured acceleration time, up to their maximum
speed. The initial movement uses the base step. A held acceleration key changes
the speed scale temporarily. Pointer scaling and scroll distance depend on the
operating system and application.

The default wheel base step is one report unit and has no separate Vial field. Zero
delay or interval values run at the next task check. A zero step or speed
multiplier still produces a one-unit report because the movement is clamped to
the HID range. Zero acceleration time selects maximum speed on the first repeat.
Reported movement is capped at 127 units per axis.

These are the current default values. In the current `main` configuration, all
nine values can be changed in the Mouse keys section of
[QMK Settings](QMK-SETTINGS.md) in classic Vial.

| Setting | Default | Range |
| --- | ---: | ---: |
| Cursor movement delay | 10 ms | 0–10,000 ms |
| Cursor repeat interval | 20 ms | 0–10,000 ms |
| Cursor step | 8 report units | 0–1,000 |
| Maximum cursor speed | 10 | 0–1,000 |
| Cursor acceleration time | 30 repeat intervals | 0–1,000 |
| Wheel movement delay | 10 ms | 0–10,000 ms |
| Wheel repeat interval | 80 ms | 0–10,000 ms |
| Maximum wheel speed | 8 | 0–1,000 |
| Wheel acceleration time | 40 repeat intervals | 0–1,000 |

Opposing directions cancel on their axis. Perpendicular cursor or wheel
directions combine with their diagonal components scaled to keep the diagonal
speed close to the single-axis speed. Hold a mouse button while moving to drag.
Button changes and direction releases do not add movement. Pressing another
direction restarts the delay for its cursor or wheel group.

The implementation uses the existing HID mouse report and shared USB endpoint.
When that endpoint is busy, relative movement is dropped instead of queued for
a later burst. Button state is retried until accepted, including the final
release and the release caused by clearing keyboard state. A delayed task sends
at most one report per call.

Each Mouse Keys code tracks its active owners. If more than one physical key,
Combo or Tap Dance action holds the same code, releasing one owner does not
clear the action while another owner remains down. Combo and Tap Dance accept
the unmodified codes `0xCD`–`0xDF` (`KC_MS_UP`–`KC_MS_ACCEL2`) as outputs.

The guide describes source behavior. It does not establish physical operation
or qualification of a particular image.
