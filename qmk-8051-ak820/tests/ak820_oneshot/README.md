# Compact One Shot modifiers

`AK820_COMPACT_ONESHOT=yes` adds OSM without the upstream One Shot or tapping
engines. The `main` release enables this option. Tap an OSM key to arm its
modifiers for the next accepted key. Several queued OSM modifier sets combine. Hold OSM to use it as an
ordinary held modifier. Pressing another key while OSM is held prevents arming
when OSM is released.

The modifiers remain owned until the consuming key is released. Rolled ordinary
keys do not consume another slot. While that consuming key is down, a new OSM
acts as a held modifier and cannot arm a new set. This is the one-target limit.
Physical modifier owners remain independent. Clear/unlock cancels both pending
and consumed modifiers. Modifier and layer controls do not spend an armed set.

Matrix and encoder sources are supported. Repeat uses its existing retained
modifier state. OSL, locking and tap-toggle are unsupported. OSM from a
Vial macro acts as a held modifier and cannot queue a One Shot action.

With QMK Settings enabled, QSID 6 stores the One Shot timeout in milliseconds.
The default of zero keeps a queued modifier until use or cancellation. A value
from 1 to 60,000 expires the unused modifier at the first check at or after
the deadline. The 32-bit clock starts on release of the OSM key. Only the
timeout is persistent. Rebooting clears active modifiers.

Run the host and linked checks from the QMK directory. Set `BUILD` to a
qualified build of `main` and `S51` to its SDCC simulator.

```sh
python3 -B tests/ak820_tapping/run.py --oneshot --space-cadet --negative-controls
python3 -B tests/ak820_oneshot/linked.py \
  --build-dir "$BUILD" --s51 "$S51" --output-dir .build/osm-linked
python3 -B tests/ak820_settings/linked.py \
  --build-dir "$BUILD" --s51 "$S51" --output-dir .build/osm-settings
```

The host fixture checks modifier encodings, held chords, matching physical
owners, rolled keys, the busy fallback, cancellation, Repeat, Caps Word and
Combo output. It also runs 156 tap-hold traces, checks both timer wraps
and rejects a 16-bit timeout calculation. The linked One Shot fixture runs the
matrix, action and report pipeline. The linked settings fixture covers timeout
boundaries and a gap longer than 65,535 ms between checks. These tests do
not establish physical USB behavior, peripheral timing or interrupt safety.
