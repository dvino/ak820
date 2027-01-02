Русский перевод: [Аудит и план работ](ru/MAXIMUM-FUNCTIONALITY-PLAN.md).

# Source audit and plan, 2026-12-26

This is the historical audit and work plan from 2026-12-26. Its findings and
planned steps describe that review, not the current beta.2 state. Current image
measurements are in [Compression results](MAXIMUM-FUNCTIONALITY-STATUS.md).

The starting revision was `61fc8c5a`. The catalog in the verified beta.5 ZIP
matches the tracked settings catalog byte for byte. Its SHA256 is
`83864a0276fb4892253f1897c95fafbd4a750ada211a6aa868b09d083d9e2a41`.

## Scope

The review covered the keyboard, USB and CH555 platform, input processing,
storage, Vial/VIA, installer, host tools, assembler passes, CI and release
contracts. It included syntax checks of 458 Python files and five shell
scripts, a broad static scan of 564 C/C++ and header files, and a second pass
over the 78 main and 81 maximal translation units preprocessed by SDCC.
The second pass stripped SDCC annotations and inline assembler. Its 16-bit
model cannot validate CH555 register access, memory spaces, interrupt entry
or assembly. Hardware address zero and omitted assembly returns produced
false positives. The review concentrates on project code, linked paths and
interfaces. Historical evidence and vendored sources were inventoried.

## Findings on the starting revision

| Area | Evidence and consequence | Required check |
| --- | --- | --- |
| QMK Settings | With an outer Raw HID batch, changing Combo Term from 40 to 55 ms published 55 before the first erase. An injected erase failure left 55 active. The transport withheld the reply. | Link settings to the actual NVM backend and fail persistence at each stage. |
| VIA reset | A memory fixture returned Combo output 0 after reset while the active table still contained 6. The Key Override path also omitted the reload. | Exercise both caches immediately after reset. |
| Interrupted reset | Failing the second target page and replaying the journal left keycodes 4 and 42 at opposite ends of the map. VIA still accepted the schema. | Fail closed across page boundaries. Never resume or silently repeat reset. |
| USB | In a non-NKRO build the MMIO model returned 32 input and two output bytes for the absent report. A suspend injected while waiting for the endpoint also allowed a transfer. | Check both descriptor variants, suspend, snapshots and deferred releases. |
| Tail sharing | Two modules with private XDATA labels of the same name shared a return sequence using the first module's address. The baseline image's observed immediate references resolved correctly. | Reject ambiguous and local operands, including immediates and aliases. Verify the defining module exports each shared symbol. |
| Update | The settings workflow consults cancellation again before restart, after a successful loader checksum. The public settings v3 gate blocks that path. | Allow cancellation before erase. Keep identity and backup checks through restart. Exercise the offline boundary. |
| Host writes | An explicitly empty verification tuple, intended for doubles, is also accepted without an injected application. | Reject that combination before selecting a device. |
| Build checks | Two test files outside the CI lint list have a missing type import and an implicit first-loop initialization. The beta.5 transition checks select beta.4.1. | Expand lint coverage. Admit only current exact images. Test missing and duplicate sources, changed manifests and wrong version tags. |

## Work plan recorded on 2026-12-26

1. Reproduce storage, reset, USB and compiler defects. Add failure cases before
   changing the implementation. Keep the installation checks in place.
2. Recover RAM from duplicate state and scratch buffers. Measure the complete
   linked image after changes to memory spaces, masks, constants, call lengths
   and shared code. Check selected assembly helpers against host models.
3. Add Tap Dance to `main` without removing the eight available modules.
   Then fit all 17 and reduce the release catalog to one configuration if
   the combined image passes the memory and input checks.
4. Check the exact startup path, foreground calls and all enabled interrupt
   handlers before regression testing. Cover remapping, both encoder
   directions, nested actions and flash failure models.
5. Regenerate the current-image catalogs, offline transition evidence and
   profile policy. Independently review code, instructions and evidence before
   committing. Validate the branch in Actions and rebuild from `main` after
   review and integration.

[Compression results](MAXIMUM-FUNCTIONALITY-STATUS.md) compare like-for-like
release builds and separate larger diagnostic builds. [Status](STATUS.md)
identifies the image and the limits of the checks.
