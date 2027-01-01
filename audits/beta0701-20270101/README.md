# AK820 v0.7.0-beta.1 offline checks

The [main build](configuration-report.json) has 17 modules. The linked IHX
SHA-256 is `812c84353b2756f1739bf905368555fb204f5fa1821d396c11d1138e93cef82b`.
The permanent CODE range `[0x2800,0xd700)` in the
[packing record](../beta0701-policy-20270101/packing-preflight.json) has
SHA-256 `653a3e11c7df702fe675c20e0b6f3240b8e215ceb5851f3fd543b6d719164f26`.
The separate capability hash covers only the two linked application windows.

The [runtime report](../beta0701-policy-20270101/profiles/main/runtime-summary.json)
bounds startup at two bytes and the main frame, foreground and interrupt
handlers together at 170 of 176 bytes. The base run passed 36 suites with
450 unit tests and no skips. All 74 additional profile suites passed.

The initial packaging rehearsal rejected the nested placement manifest.
The CI worker now checks the three placement hashes against the local files
and the build report. Tests cover a missing manifest, malformed entries,
a different profile and stale hashes. The [Vial test build](vial-build.json)
and the requalified build produced identical IHX and linked symbols. The
raw map files differ only in build directory names. The Vial form report
records the map of the first build.

## Classic Vial

Use [the offline test commands](../../docs/TESTING.md) and Vial GUI 0.7.5.
The [settings form](gui-classic.json) replays the client's packets on the
linked CPU model. Vial displayed 26 standard selectors. The model reproduced
1,836 exchanges and 1,690 successful form write acknowledgments. Reinitializing
storage recovered the final record after 68 changes. The [protocol session](vial-session.json) uses the upstream
Keyboard class, its keycode codec and a simulated USB transport. It reads
all six layers, models the two-key hold for three seconds, changes a key,
both encoder directions on every layer, the final row of each dynamic
table and a macro, then locks the device model. It compares exported layouts
after reinitializing storage. A separate RGB change is checked by immediate
readback. The session covers 319 exchanges.

[Exhaustive linked checks](linked-actions.json) compared each predicate over
all 65,536 inputs to stable 0.6.0. Combo and Tap Dance gained 1,583 output
codes and Key Override gained 278 replacements. Both retained every
previously accepted value. The new firmware and host predicates agreed.

The codec preserved 7,255 Combo and Tap Dance output values and 5,431 Key
Override replacements. Some appear as hexadecimal numbers. The [Any dialog
check](vial-any.json) enters all 24 supported controls in the `0x7c00` block.
This does not test the entire desktop UI or every possible layout import.
The four AK820 private settings remain outside Vial's settings form.

## Input and storage

- [Generated actions](extra.json) cover 681 cases with additional storage checks.
- [Modified system, media and mouse keys](sweep.json) cover 2,940 combinations.
- [Recording ownership](dm_owners.json) covers all eight combinations of slot,
  release order and stop timing at 255 taps. The recording observer receives
  the first press and final release of a shared usage. A second owner cannot
  complete a tap that is still held.
- The [settings](../beta0701-settings-final-20270101/settings-run.json) run passed
  251 tests. The [transition check](../beta0701-policy-20270101/transition-preflight.json)
  uses only the new image. There is no import from earlier releases.
- [NVM](nvm-powercut.log) and [macro](macro-powercut.log) power loss cases
  run in host models. The build commands are in the release workflow.

## Review and scope

The [placement](allocation.json) and [relocation](relocations.json) reports
cover temporary storage in the final image. See [measurements](performance.md)
for workloads and rejected variants. The register and XRAM recipes, input
ownership, extended actions, codecs, guides and release checks received
separate reviews. The timing command dispatcher handles `0x7c10`–`0x7c12`
under QMK Settings in the Dynamic Macro module. The Auto Shift switch
commands at `0x7c13`–`0x7c15` also require Auto Shift. Storage tables use
a ten-byte stride throughout. Both findings were checked against the code.

The [program review](../../ci/profiles/main/program-review.md) binds the
reviewed policy, image and symbols. The CI assembler checks a fresh build
against these values before catalog promotion. No physical keyboard, USB
timing, power interruption or live settings transfer was tested.
