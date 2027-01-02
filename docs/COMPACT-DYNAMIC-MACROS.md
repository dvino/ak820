Русский перевод: [Динамические макросы](ru/COMPACT-DYNAMIC-MACROS.md).

# Compact Dynamic Macros

Record and replay two temporary keyboard sequences.

The `main` profile has two temporary recording slots. They share RAM space for
up to 255 completed keyboard taps: either slot can use all 255, or the two
slots can divide the capacity. The 16 persistent Vial macros have separate
storage. Map `DM_REC1` or `DM_REC2` to start recording; starting again replaces
that slot. Press
`DM_RSTP` to stop, or `DM_PLY1` / `DM_PLY2` to stop and play a slot.

Recording captures ordinary keyboard usages from `0x04` through `0xA4` and the
effective modifiers for each key. A key is saved after its final release.
Unfinished keys are dropped when recording stops. Entries keep press order, but
playback sends consecutive taps with at least 10 ms between press/release
phases; original timing and held duration are not saved. When the shared
capacity is full, new key presses are ignored until recording stops.

Vial macros can start and stop recording or play either slot with the paired
controls `0x7C53`–`0x7C57` (`DM_REC1`, `DM_REC2`, `DM_RSTP`, `DM_PLY1`,
`DM_PLY2`). These controls use the same playback and busy guards as direct
control presses. Extended macro taps also support 50 additional controls, all
backlight controls and encoder actions other than Tap Dance. A paired modifier
tap queues One Shot;
standalone down and up edges keep the modifier held and do not alter the queue.

The slots are cleared when the keyboard restarts or loses power. They are not
stored in Vial macros or settings. Playback controls pressed while playback is
active are ignored.

Mouse, media and system keys, standalone modifiers, encoder output, Vial macro
output, generated Repeat/Alt Repeat, and synthetic Grave Escape or Space Cadet
outputs are not recorded. Layer and configuration actions are excluded. Nested
Vial macro key primitives pause playback. Physical modifiers combine with
recorded modifiers; a key already held by another input is skipped. Modifiers
are captured before the GUI output filter: a recorded Win/GUI modifier is
sent only while GUI output is enabled. Playback does not run Caps Word or
Auto Shift again.

This bounded feature is included in the `main` profile; it is not the full QMK
Dynamic Macro engine. The configured profile does not establish physical
validation or installation. See [Build profiles](BUILD-PROFILES.md) for source
build configurations and [Status](STATUS.md) for verification scope.
