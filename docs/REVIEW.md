Русский перевод: [Независимое ревью](ru/REVIEW.md).

# Independent reviews

## 0.7.0-beta.2 · 2027-01-02

Independent review covered the Main program, memory use, settings,
installation and publication. The [program review](../ci/profiles/main/program-review.md)
identifies the image and policy. The [offline checks](../audits/beta0702-20270102/README.md)
list the assumptions about peripheral transfers and inherited memory accesses.

| Finding | Correction and check |
| --- | --- |
| A Vial macro started by Tap Dance or Combo could overwrite the current physical event. | The firmware saves and restores the 15-byte event frame around nested dispatch. [C52 cases](../qmk-8051-ak820/tests/ak820_generated_gestures/macro_frame_tests.py) cover both sources and cancellation. |
| An extra report during a Key Override could overwrite the length of the NKRO report. | The length now has a separate byte at `0x0cec`. [Report tests](../qmk-8051-ak820/tests/ak820_generated_actions/report_span_tests.py) check 6KRO and NKRO, both release orders and the cached report. |
| CPU memory instructions alone cannot establish the transfer ranges of the LED and USB controllers. | The [peripheral check](../audits/beta0702-20270102/peripherals.py) also checks the setup instructions and declared ranges. Actual controller behavior remains untested. |
| The publication rehearsal changed the input catalog and invalidated its checksums for the next job. | The rehearsal uses a temporary copy. The [catalog tests](../ci/test_beta41_catalog.py) repeat the operation and verify the original files. |
| The Combo and QMK Settings guides disagreed on Auto Shift. | The linked Main image shifted the eligible output of a successful Combo. The replayed input of a failed Combo bypassed Auto Shift. Both guides now describe this behavior. |

These results do not establish the state of a connected keyboard. See
[Status](STATUS.md) for test limits.

## Earlier reviews

The following findings apply to their respective images.

On 2027-01-01, review of 0.7.0-beta.1 checked a full Dynamic Macro buffer. When
two keys share a usage, the tap finishes only after both are released. [Eight
linked C52 cases](../audits/beta0701-20270101/dm_owners.json) passed across both
slots and both release orders. See [Status](STATUS.md) for physical validation
limits.

## Beta.7 review

| Finding | Correction and check |
| --- | --- |
| A failed lighting save could leave a replacement key pressed. | A storage fault cancels the override. The foreground refreshes the keyboard report. The model includes an independent owner of the same key. |
| Releasing either of two keys assigned to the same mouse action stopped the action. | Each of the 19 actions has an owner count. Tests cover release, cancellation and a fresh press. |
| The initial storage fix exceeded the CODE limit. | The revised 8051 Key Override implementation leaves 374 bytes before settings in the [linked image](MAXIMUM-FUNCTIONALITY-STATUS.md). |

Independent inspection of linked code covered parameter passing and saved
registers in the mouse, encoder, Key Override and Alt Repeat paths. The review
covered all 15 orders of distinct interrupt sources. In this image `magic()`
calls the eight-byte lighting reset during startup. Both four-byte updates
share one page transaction. A caller outside the batch could persist only
one half.

## Beta.6 source review, 2026-12-26

Independent reviews covered keyboard events, storage, USB, RGB, compiler
passes, the installer, package creation, CI and both sets of user guides.
The [image comparison](../audits/beta6-density-20261226/comparison.json)
matches the linked beta.5 and beta.6 builds. The checks below cover source
and offline models. They do not establish device behavior.

| Finding | Correction and check |
| --- | --- |
| Standard Vial assigns 22 and 23 to Tap-Hold settings. Import can send them without discovery. | Move Caps Word language and Leader timeout to separate commands. Reject both standard selectors. The [offline replay](../audits/beta6-density-20261226/gui-classic.json) checks full-form Save, Reset and import. |
| Saving unchanged Auto Shift flags could replace a session selection. | Preserve it on a no-op Save. Reset turns Auto Shift off and preserves the Caps Word language. |
| A prior tap could be mistaken for a recent one after a long idle and timer wrap. | Expire repeat history on idle ticks using the 32-bit clock. Test 16-bit and 32-bit wrap, long holds and quick repeat after release. |
| Restore used only the fields listed by Vial. | The offline model checks discovery before any writes and includes AK820 fields from the exact image catalog. Failure on either private value stops restore. |
| The definition test depended on a removed client. | Use hash-checked Vial 0.7.5 sources and include both packet paths in the regression suite. Exercise invalid lengths and high page bits. |
| Module descriptions still listed ten standard fields, the old Combo range and no One Shot timeout. | Use the `main` configuration, separate eight Vial fields from two AK820 settings, and correct the limits in both languages. The documentation audit checks the catalog against the source. |
| The One Shot fixture moved the clock backwards on low-word rollover. A separate Auto Shift test expected a held key after interruption. | Exercise both timer wraps and a full missed low word. Reject a truncated elapsed time. Include the generated-input test in qualification and check the interrupted tap, physical release and next press. |
| The catalog named a tap helper absent from the image. | Measure basic and extended taps, Caps Lock and Down/Up pairs on the CPU model. Physical Auto Shift taps take the same number of clocks at zero and maximum macro tap delay. |
| The standalone guides linked to files missing from individual release downloads. | Pin both language links and the settings guide to the release tag. Keep the offline path in the instructions. |
| A branch package can already list an installable profile. | Separate the profile list from the release authorization flags and match both image hashes. |
| The installation guide covered branch downloads only and described all companion catalogs as read-only. | Separate release downloads from Actions, verify each archive against its own checksum and check the tagged catalog against the exact image. |
| The indicator test could read a later write to the interrupt-enable register as an earlier result. | Use the shared reader for each marked dump. The linked on/off case now passes and a missing sample fails even when the next write is present. |
| Auto Shift delayed ordinary input on a fresh setup. | Set QSID 3 to zero by default. Check fresh settings, reset, saved preferences and explicit activation. The desktop handoff now uses the same default. Combos and hold actions keep their own timing. |
| The first 17-module build scanned every One Shot owner on a normal key event and converted the same color repeatedly. | Scan for unused One Shot owners only after a new press of the modifier. Reuse one color per batch in three uniform modes. Check simultaneous owners, cancel and reuse, frame changes, all 82 pixels and reactive fade boundaries. |
| Changing NKRO or the USB protocol with an occupied FIFO could strand a held key or leave old bitmap bits. | Keep a pending state per format, clear the whole bitmap and consume the reset flag atomically. Exercise both directions with a busy endpoint, including a change before foreground cleanup. |
| A later shared report could overtake a pending Ctrl release. The first busy release could also stall scanning. | Defer the first busy report and drain older shared state before accepting new actions. Check keyboard, system, consumer and mouse releases, 1,004 completion cases and timeout replacement. |
| The first assembly copy trial left correct FIFO bytes but corrupted the report length. | Restore caller register saves with a normal C declaration. All 12 linked staging cases that failed now pass. Check both interrupt states, all report types and adjacent memory. |
| Missing OEM Fn encoder entries took the opposite direction's action. | Keep the compiled clockwise, counterclockwise order and convert the byte order of each keycode. The import test covers factory defaults, either or both missing slots, and explicit assignments. |
| A nested Repeat or macro call could reuse the One Shot source byte. | Save the byte on the 8051 stack across dispatch. The linked nested macro case checks modifier ownership through release. The stack bound includes the save. |
| A relocated immediate could pass the short-call comparison without a check against both symbol addresses. | Verify each encoded value in its own layout. Unresolved expressions must have identical bytes. Changed operands and forged relocations are rejected. |
| Intermediate builds lost modifier registers or debounce changes. | Preserve the registers in the assembly helper and branch directly on the debounce result. Recheck both on the CPU model. |
| The package builder accepted another beta tag. The initial check did not require a complete set of settings sources. | Require the selected tag and check the complete current source set before packing. Test a wrong tag, missing sources and mismatched identities. |
| The publication checksum list included paths available only inside the catalog archive. | Compute the list from the files staged for publication. A fixture with 15 files and the checksum list passed. Altering the ZIP caused verification to fail. |
| The recovery path was ambiguous. Some web requirements still described obsolete installers. | Specify the printed `permanent-session` directory in both languages and document the Python packages. The synthetic session returned the exact recovery bytes. Its parent was rejected. |
| The two initial installation images contained a v2 record. The host and the keyboard also disagreed about the Caps Word default. | Verify v3 in both packed images, read the Leader timeout from the linked image and test the Russian default and saved English selection. |
| Readback verification accepted old settings, and macro comparison assumed schema02. The capability catalog listed obsolete sources. | Match schema and settings version to the current image. Check v1/v2 rejection, reset records, the published macro length and the exported source list. |
| The archive builder could publish stale module limits and settings metadata. | Compare the fields with the approved configuration, source limits and linked Leader marker. Tests reject six catalog changes and a mismatched timeout. |
| Pre-write race tests used a previous settings format. | Run all eight cases against an offline v3 image and its verified backup. No setter reaches the simulated transport after a backup change or a lock. |
| Development profiles could look up a historical review. | Refuse profiles outside the release catalog before reading their review files. Retire the separate one-off tool pinned to the October RC6 build. |
| The companion requirements allowed an update after a backup failure or with only a button click. The user guide blurred the distinction between a Vial layout and an OEM recovery copy. | Require a fresh verified copy and a new three-second Esc and left Ctrl hold after Update. Distinguish initial installation, settings export and OEM recovery in both languages. |

The corrections were reviewed again. See the [audit and work plan](MAXIMUM-FUNCTIONALITY-PLAN.md)
and [compression results](MAXIMUM-FUNCTIONALITY-STATUS.md).

## Earlier reviews

| Scope | Evidence |
| --- | --- |
| Beta.3 release | [Release acceptance](../audits/beta3-direct-20261026/release-acceptance-firmware-20261027.md) and [independent firmware review](../audits/beta3-direct-20261026/firmware-final-review.md). |
| Nine-profile beta preparation | [Catalog, optimization, documentation and contract review](../audits/rc6/beta-catalog-20261024/README.md). |
| Alpha.3 release | [Release qualification](../audits/rc6/alpha3-release-20261024/review.md) and [independent program review](../audits/rc6/alpha3-release-20261024/program-review.md). |
| Alpha.3 installation | [Device result](../audits/rc6/alpha3-release-20261024/device-result.json). |
| Earlier stack, IRQ and Ctrl/GUI work | [Technical report and review records](../audits/rc6/runtime-stack-20261024/README.md). |
| Previous compact-feature source | [Review](../audits/rc6/compact-runtime-20261024/review.md) and [acceptance](../audits/rc6/compact-runtime-20261024/acceptance.md). |
| Runtime stack and IRQ proof | [Exact-image technical report](../audits/rc6/runtime-stack-20261024/README.md). |
| Repository cleanup | [Retained evidence and checks](../audits/rc6/cleanup-20261024.md). |

Host and CPU results apply to the checked source and images. They do not prove
physical behavior. Exact-image runtime proof covers its measured startup,
foreground and IRQ paths; release qualification remains a separate review.
Neither source review nor runtime proof authorizes installation or device writes.
