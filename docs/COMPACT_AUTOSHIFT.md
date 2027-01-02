Русский перевод: [Компактный Auto Shift](ru/COMPACT_AUTOSHIFT.md).

# Compact Auto Shift

Auto Shift starts **off** on a fresh install and after a QMK Settings reset.
An ordinary key can then send its press after debounce. A Combo or a key
with separate tap and hold actions can still wait for its own decision.

## Turning it on

In Vial, assign `AS_ON`, `AS_OFF` or `AS_TOGG` to a key, either encoder
direction, a Combo or a Tap Dance. These controls affect the current session. To keep Auto Shift enabled after a restart, open **QMK Settings
→ Auto Shift**, check **Enable** and save. Saving without changing any of the
seven checkboxes preserves the selection made by a key. See
[QMK Settings](QMK-SETTINGS.md) for reset, import and backup limits.

On a US layout, tap A for `a` or hold it for 175 ms for `A`. **Timeout**
(QSID 4) accepts 0–1,000 ms. Zero selects the shifted result on the next
check. Pressing another key before the threshold completes the first tap
before processing the next key.

## Options in Vial

All seven checkboxes start clear. They share QSID 3. The values in the
last column are the bits used in the [stored record](MODULE-STORAGE.md).

| Option | Effect when checked | Value |
| --- | --- | --- |
| Enable | Apply Auto Shift to eligible physical keys. | 1 |
| Enable for modifiers | Also apply it to modified keys. A held Shift stays active. | 2 |
| Do not Auto Shift special keys | Skip Tab, Minus through Slash, non-US Hash and non-US Backslash. | 4 |
| Do not Auto Shift numeric keys | Skip the top row from 1 through 0. | 8 |
| Do not Auto Shift alpha characters | Skip A–Z. | 16 |
| Enable keyrepeat | Allow a held shifted key to repeat and a quick second press to repeat a tap. | 32 |
| Disable keyrepeat when timeout is exceeded | Send a single shifted tap at timeout. With repeat enabled, press again quickly and hold to repeat that shifted tap. | 64 |

With only **Enable** selected, holding A produces one shifted tap. For an
ordinary repeat, enable keyrepeat, tap A, then press it again before
**Tapping Term** expires and hold. This interval starts at physical release
and defaults to 200 ms. The computer controls the repeat rate.

## Limits

- Direct physical keys in the three groups above and eligible basic outputs
  from successful Combos can start Auto Shift. Space, Enter, Backspace, arrows
  and function keys keep their ordinary behavior. With the modifier option off,
  shortcuts bypass the delay.
- One key can be pending or held by Auto Shift. While a shifted key repeats,
  its Shift also applies to other keys. Releasing it keeps any separately
  held Shift active. Caps Word, Repeat and Alternate Repeat see the emitted
  key.
- Combo inputs bypass Auto Shift. When Auto Shift is enabled, an eligible
  basic output from a successful Combo uses it. Earlier inputs replayed after
  an unsuccessful match bypass it. Tap Dance, macros, encoder actions and
  generated repeats also bypass Auto Shift.
- Unlike [Vial QMK](https://github.com/vial-kb/vial-qmk/blob/dd43959ae5c08d8a28d38a1acf7b04e86b14a344/quantum/process_keycode/process_auto_shift.c),
  this implementation skips **Tap Code Delay** for Auto Shift. A long
  macro delay will not pause the next physical key after an Auto Shift tap.
- The action chosen at press is retained through release. Clearing the
  keyboard, starting Vial unlock or changing NKRO cancels pending actions.
  `AS_UP` and `AS_DOWN` adjust the session timeout by 5 ms, clipped to
  0–1,000 ms. `AS_RPT` types the current timeout when Dynamic Macro is idle
  and printing is not blocked. Retro Shift and per-key callbacks are
  unsupported.
