Русский перевод: [Результаты сжатия](ru/MAXIMUM-FUNCTIONALITY-STATUS.md).

# Compression results

The beta.6 candidate fits all 17 selectable modules in `main`. Compared with
the beta.5 `main` rebuilt from `61fc8c5a`, nine additional modules cost 73
linked CODE bytes in total after optimization. Ordinary XRAM use fell by
21 bytes. Both builds used SDCC 4.6.0 build 16555.

| Linked image | Beta.5 main | Beta.6 main |
| --- | ---: | ---: |
| Selectable modules | 8 | 17 |
| Low CODE | 1,883 | 1,882 |
| Main CODE | 38,522 | 38,596 |
| Occupied CODE | 40,405 | 40,478 |
| Trailing CODE bytes, low / main | 5 / 90 | 6 / 16 |
| Ordinary XRAM out of 3,008 | 2,963 | 2,942 |
| Static internal RAM | 73 | 85 |
| Foreground + main entry + IRQs | 103 + 2 + 60 | 104 + 2 + 60 |
| Stack bound / capacity | 165 / 183 | 166 / 171 |
| Stack margin | 18 | 5 |

The nine additions are Tap Dance, Mouse Keys, NKRO reports and controls,
GUI lock, Ctrl/GUI swap, Mac/PC mode, Space Cadet and Grave Escape.
The [machine comparison](../audits/beta6-density-20261226/comparison.json)
records both image identities. Run
`python3 audits/beta6-density-20261226/compare.py BASELINE_DIR CANDIDATE_DIR`
with the two qualified build directories to reproduce it.

## What changed

- Tap Dance stores the slot number in the high three bits of each physical
  key's existing state. Leader tracks owners with a bitmap. Journal recovery
  and foreground writes use the same header buffer at different times.
- The board reads both encoder signals from one port sample. Internal event
  and buffer pointers carry the SDCC memory space. Predicates can return in
  carry. The One Shot release owner is saved on the stack across nested
  Repeat and macro dispatch.
- The compact keymap, USB descriptors, Vial data and selected constants use
  low CODE. Moving the macro code to main CODE exposes shared sequences to
  the optimizer. Short transfers are checked after placement.
- Selected 8051 helpers handle byte copies, clearing, modifier ownership and
  Direct color adjustment. CPU tests check register preservation and compare
  the observable state with the expected result.
- Settings take effect after a successful flush. A reset invalidates the
  schema before rewriting the map, then restores it after all pages succeed.
  Combo and Key Override tables are reloaded. In the memory model, grouping
  writes by page reduced erase attempts for a populated reset from 228 to 128.

- Auto Shift starts disabled. One Shot skips the owner scan until a modifier
  needs it. Uniform lighting modes reuse a color across a batch. Direct
  frame publication keeps the same LED slots and DMA transfer sequence.
- Each keyboard report format keeps its own pending state. Input and USB
  work are compared in [Input measurements](INPUT-TIMING.md), including
  a full queue with no host reads.

## Diagnostic builds

Before optimization, an enlarged seed with the eight beta.5 modules and
Tap Dance used 42,687 CODE and 3,120 XRAM bytes. With all 17 modules it used
45,328 and 3,275 bytes. These seeds had larger linker windows and omitted final
passes. They cannot be installed or used to estimate final savings.

See the [source audit](MAXIMUM-FUNCTIONALITY-PLAN.md), [memory limits](RESOURCE-BUDGET.md)
and [verification status](STATUS.md).
