Русский перевод: [Комбинации клавиш](ru/COMBOS.md).

# Two-key Combos

A Combo lets two keys act as one shortcut: for example, press J and K almost
together to send Escape. There are eight slots. A result can also include a
modifier such as Ctrl, or toggle Caps Word (which capitalizes a word until it
ends). Combos are part of the base firmware and included in the `main` release
profile. A profile is a set of firmware features, not a keyboard layer. The source
configuration does not establish physical validation or installation.

Settings writes require explicit authorization. The pinned classic Vial GUI
v0.7.5 supports the eight standard settings for this image. See
[QMK Settings](QMK-SETTINGS.md) for the fields, compatibility limits and
Save/Reset behavior. Classic Save
writes all eight displayed values. It does not transfer the private Caps Word
language or Leader timeout. See [backup and restore](SETTINGS-BACKUP.md) for
write and recovery limits.

Pressing two configured keys within the selected interval sends one key or
modified key instead, for example J + K → Escape or F + D → Ctrl+C. The interval
defaults to 40 ms; QSID 2 can set it from 0 to 10,000 ms. At zero, the first
input expires at the first event or next check, so there is no Combo waiting
window. See [QMK Settings](QMK-SETTINGS.md) and [Status](STATUS.md) for release
and device state.

`CM_ON`, `CM_OFF` and `CM_TOGG` turn Combo
matching on, off or switch it for the current session. Assign one to a physical
key in Vial only when that write is authorized. Combos start enabled after restart. Changing the actual
state first sends any buffered pending key, then clears held actions across the
keyboard. Keep held keys released before pressing new keys; the eight saved
slots are unchanged.

## Configure in Vial

When settings writes are authorized, open the keyboard in Vial, open **Combos**
and select a slot. Choose two different input keys and a result, for example
J, K and Escape. Leave the third and fourth input fields at zero; an all-zero
slot is disabled. Read the slot back after saving it. If a value is confirmed
unsupported, choose a supported key or result instead. On timeout, storage error
or bad readback, stop; do not blindly retry, reset or restore. Then press the
two input keys within the interval to send the result.

Inputs must be ordinary keyboard keys from `KC_A` through `KC_EXSEL`. Outputs
can be ordinary keyboard keys, one of the eight modifier keys, or a modifier
combined with an ordinary key, or Caps Word (`CW_TOGG`). For example, A + S
can toggle Caps Word; the next matching Combo turns it off. Releasing the
input keys does not turn Caps Word off. Inputs cannot be modifiers such as Shift, dual-function keys (different
actions for tap and hold), macros, Repeat, knob turns or other special QMK
actions. Outputs cannot be macros, layer actions, dual-function keys, Repeat,
modified media or system keys, or reset. Unmodified media actions from
`KC_AUDIO_MUTE` through `KC_LAUNCHPAD` are supported. The Vial
editor may display choices that this firmware does not support.

The interval defaults to 40 ms for fresh or reset settings; saved settings can
differ. All slots share it. QSID 2 permits 0–10,000 ms. Three-key and four-key
Combos are not supported. Duplicate pairs are allowed; if a pair appears in
more than one slot, the lowest numbered slot takes priority.

## Key behavior

The first input is held for up to the configured interval while the firmware
waits for its pair. If the second key is pressed before that interval elapses,
both input keys are suppressed and the configured output is sent. Releasing either input releases the output;
the other input remains suppressed until it is released. A new Combo cannot
start while either input from the active Combo is still held. Successful outputs
bypass Auto Shift by default. An experimental compile-time opt-in for non-catalog
source builds can delay eligible outputs from completion of the pair; see
[Compact Auto Shift](COMPACT_AUTOSHIFT.md) for its limits and qualification status.

If the second key is not pressed in time, or another key or knob event arrives first,
the first key is sent directly, bypassing Auto Shift (holding it will not
produce its shifted form). Auto Shift for a failed Combo is deferred. At exactly the configured interval
the pair no longer matches. Releasing the first key quickly still sends its
press before its release. A Combo key is resolved on the active layer when it is pressed; a
layer change while it is waiting does not change that key. Other keys continue
to work while the firmware waits.

## Backups

Backups save all eight slots, including empty ones. Restoring a backup applies
all eight saved slots, so empty slots clear their matching target slots. Backup
compatibility is image-specific and does not authorize writes. See
[Settings backup and restore](SETTINGS-BACKUP.md) for supported source images,
validation and recovery steps.
