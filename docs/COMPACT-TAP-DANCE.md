Русский перевод: [Tap Dance](ru/COMPACT-TAP-DANCE.md).

# Compact Tap Dance

Assign `TD(0)` through `TD(7)` to physical keys. In Vial, set the four
actions and the tapping term for each entry. Each press restarts that
entry’s timer. The default is 200 ms. Vial 0.7.5 accepts 0–10,000 ms and
the keyboard accepts 0–32,767 ms. The timer expires when elapsed time
exceeds the setting. With zero, the first later timer tick ends the wait.
The global Tapping Term does not override the entry.

| Gesture | Result | If the action is empty |
| --- | --- | --- |
| Tap once | Tap after the interval | Nothing |
| Hold | Hold until release | Hold the tap action |
| Tap twice | Double Tap after the interval | Send two single taps |
| Tap and hold | Tap Hold until release | Tap once, then hold the hold action or the tap action |
| Press a third time | Send three single taps immediately | Nothing if Tap is empty |
| Each further press in the same series | Send one single tap immediately | Nothing if Tap is empty |

A different key ends a pending single or double gesture before that key
is processed. An interrupted single becomes a tap, an interrupted double
becomes two taps. If the last press is still down, the last output stays
down until release.

The [available outputs](COMBOS.md#outputs) are shared with Combo, including
modifier-prefixed system, consumer and Mouse Keys actions, RGB actions and
the supported macro and session controls. Generated outputs also include
`OSM`, `OSL`, `TT`, Layer Lock, Space Cadet, Grave Escape, Leader start, Combo
and NKRO controls, `PDF` and language commands. Generated One Shot actions can
queue a modifier or layer. A generated Leader action starts the wait, but a
macro selector must still be a basic physical matrix key.
For example, set Tap to Space and Hold to `MO(1)` for a temporary layer.
To use the Mod-Tap and Layer-Tap interruption settings instead, assign
[Layer-Tap](TAP-HOLD.md) directly.

Only one gesture can wait at a time. Resolved holds from different entries
can overlap. One entry cannot be held by two physical keys at once. The
keyboard reads the entry at the start of the gesture. Each encoder direction counts as a separate source. One step selects Tap
and two quick steps in the same direction select Double Tap. A turn
has no sustained hold. A generated macro event cannot start a dance. These
outputs use gesture ownership and do not turn macro events into physical
inputs.
