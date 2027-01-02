Русский перевод: [Исследования оптимизации](ru/OPTIMIZATION-RESEARCH.md).

# Optimization research

## Build 0.7.0-beta.2

The [Main image](STATUS.md) uses 44,579 bytes of CODE, 27 more than
beta.1. With the earlier feature set, the smallest checked build used
43,553 bytes, saving 999. Adding the two modes of layer lighting to that
build took 47 bytes after linking. The 47 bytes measure the change in
the whole image, including changes to call distances.

| Selected step | CODE bytes | XRAM bytes | Stack bound |
| --- | ---: | ---: | ---: |
| 0.7.0-beta.1 | 44,552 | 2,943 | 170 |
| Shared helpers and mask tables | 43,553 | 2,943 | 164 |
| Built-in layer hints and the Direct layer mask | 43,600 | 2,943 | 164 |
| Additional actions and preservation of nested macro events | 44,527 | 3,003 | 166 |
| Shorter branches, one mode table, LED coordinates and new placement | 44,206 | 3,003 | 166 |
| Space Cadet for Combo and Tap Dance | 44,394 | 3,004 | 169 |
| Caps Word language sync and extended macro controls | 44,398 | 3,004 | 169 |
| More Vial actions, including One Shot modifiers in macros | 44,546 | 3,004 | 169 |
| Temporary Esc and Caps Lock swap | 44,579 | 3,004 | 169 |

Sizes come from [separate linked experiments](../audits/beta0702-20270102/trials.json).
The rows include the effect of code placement. Adding the changes in isolation
gives a different result. Only the last row identifies the beta.2 program.

### Sharing code on the 8051

The renderer keeps the active layer mask for one frame. It reuses the
existing key lookup and LED output code. The PC reads the mask through
an optional field of the Direct status packet. Neither path needs a second
palette. A common table translates lighting modes in both directions and
answers the supported-mode query. The LED row follows from the board slot
with two exceptions. This replaces a second table of 82 coordinates.

The optimizer can invert a conditional branch and reuse a nearby return,
a jump to the same destination or a direct short branch. The isolated test
changed 92 branches. After the mode table changed, 91 remained applicable.
Moving two equal-sized helpers freed another four bytes. The final image
uses 909 short transfers. The assembler checks the original instruction
sequences and the build verifies each relocation.

Routing some calls through existing long jumps saved 103 bytes on the
44,527-byte control. It also slowed 314 of 1,377 measurements by up to
26 machine cycles. A restricted version still slowed 42 measurements.
Neither version was used. The first 44,579-byte Esc and Caps Lock build
also increased two Vial read times. Reordering two keycode checks removed
both increases without changing the size.

### Limits

The 8051 executes shared native routines. The saved macros keep their
existing Vial bytecode. A general interpreter would need a decoder, state
and timing checks for each new path. No saving is attributed to that idea.
A Combo or Tap Dance result cannot start a second Mod-Tap or Layer-Tap
decision. The original tap-hold actions still work on the matrix. The old
aggregate tap-hold selector does not match the individual Vial settings.

The [linked checks](../audits/beta0702-20270102/README.md) include a
comparison with beta.1 in the C52 model. In 1,377 measurements, 330 took
fewer cycles and 1,047 were unchanged. All 24 Vial reads were faster.
The 303 DMA frames in the common scenarios matched byte for byte.
Layer changes have their own tests. The measurements do not establish
physical key latency.

## Build 0.7.0-beta.1 and subsequent experiments

These are historical results from 2027-01-01 and 2027-01-02. The trials
below left the published beta.1 image unchanged.

The [beta.1 main profile](../audits/beta0701-20270101/README.md) used 44,552 bytes of CODE and 2,943 bytes
of XRAM. The main and low CODE windows have 17 and 27 bytes free. The
stack bound is 170 of 176 bytes including all three interrupt sources.

The build uses stock SDCC 4.6.0 and applies the reviewed register assignments
to matching modules. Before sharing, [283 temporary objects](../audits/beta0701-20270101/allocation.json)
occupy 456 bytes. Sharing storage across disjoint lifetimes reduces that
to 29 bytes. The [relocation check](../audits/beta0701-20270101/relocations.json)
covers 2,356 changed operands. See [Build](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md) for the replay command.

The [8051 model](../audits/beta0701-20270101/measurements.json) exercises
a key and both encoder directions during USB traffic and LED frame updates.
Of 1,377 measurements against 0.6.0, 318 used fewer cycles and 1,059 were
unchanged. Physical keyboard latency remains unmeasured.

The [stack and placement experiment](../audits/ak820-stack-layout-20270101/README.md)
reduced CODE to 44,008 bytes. Generating the [Vial action checks](../audits/ak820-actions-20270101/README.md)
in a separate assembly module saved another 186 bytes. The experimental
image has 747 contiguous bytes free in the main window.

[Comparing twelve pairs of generated checks](../audits/ak820-vial-selection-20270101/README.md)
reduced CODE to 43,814 bytes. Seven bytes came from moving code sections
and one from the checks. The main window has 755 contiguous bytes free.
The C52 model caught a one-cycle slowdown on three codes in one of the
alternatives. The total for the whole group had improved.

[Checking which registers callees preserve and moving private XRAM variables](../audits/ak820-preserved-20270101/README.md)
saved another 167 bytes after code placement. The experimental image uses
43,647 bytes of CODE, 905 fewer than beta.1. The main window has 922
contiguous bytes free and the low window has 27. XRAM usage stayed at
2,943 bytes and the stack bound at 164 of 176 bytes. These results cover
the host and the C52 model.

[Sharing helpers and mask tables](../audits/ak820-outlined-20270102/README.md)
saved another 94 bytes after placement. The experimental image uses 43,553
bytes of CODE, 999 fewer than beta.1. The main window has 1,016 contiguous
bytes free. The low window, XRAM usage and stack bound are unchanged.
All 24 Vial reads took fewer cycles in the C52 model.

The experiments below start with the 0.6.0 source (`4a8f0604`). Each
section reports the sizes and limits of its own experimental build.

## Rust optimizer for the 8051, 2027-01-01

The [offline experiment](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#test-the-8051-optimizer) saved **462 bytes**
on the 0.6.0 `main` profile. The release build is unchanged. The experiment
keeps all 17 modules and the settings layout.

| Linked result | 0.6.0 | Experiment |
| --- | ---: | ---: |
| Occupied CODE, bytes | 44,216 | 43,754 |
| Contiguous space at end of main window, bytes | 374 | 836 |
| Ordinary XRAM, bytes | 3,007 / 3,008 | 3,007 / 3,008 |
| Static internal RAM, bytes | 80 | 80 |
| Stack bound, bytes | 167 / 176 | 167 / 176 |

[The optimizer](../tools/ak820-opt/src/main.rs) reads the linked bytes of
eligible foreground functions and matches them to assembly listings. This
covers SDCC output from `action_exec` in C and inline assembly in `layers`.
The driver starts a new window at each known entry. A conditional branch
allows reasoning along its fallthrough path. Calls, unknown instructions
and possible pointer writes invalidate the saved value.

- 149 pointer loads were shortened to 107 `INC DPTR`, 30 `DEC DPL` and 12
  `NOP` instructions, saving 268 bytes. Two register copies also became faster.
- The [page solver](../tools/ak820-opt/src/pages.rs) selected 904 short transfers
  in the original order. Moving three code-only objects raised this to 924,
  against 730 in the release. The additional 194 bytes include the placement
  gain. The object search makes one pass and can miss better orders.
- The [build report](../audits/ak820-opt-20270101/build-report.json) records
  edits in 28 modules. The [final link](../audits/ak820-opt-20270101/short-calls.json)
  verified 5,884 edges. The [stack check](../audits/ak820-opt-20270101/safety.json)
  also covers startup. The foreground stack bound is 105 bytes, plus 2 bytes
  for entry into `main` and 60 for the three interrupt sources. The resulting IHX SHA-256 is
  `09925ce663a7b090f641e27c211140cb2d894387aa2863ba08ac6e3bf1c1d954`.

All [79 offline checks](../audits/ak820-opt-20270101/tests.json) passed, including
the optimizer tests and 74 `main` profile checks. Detailed results cover
[81 input scenarios](../audits/ak820-opt-20270101/classic-input/results.json)
and [USB report streams](../audits/ak820-opt-20270101/stream/stream.json).
The full release workflow was not run.

The C52 model reported fewer machine cycles in 88 of 135 comparisons, with
47 unchanged. From input to EP1, factory A press went from 8,826 to 8,822
cycles and release from 7,525 to 7,522. Encoder delivery took 8,924 cycles
clockwise and 8,930 counterclockwise, down four in each direction.
The [baseline](../audits/ak820-opt-20270101/baseline/latency.json) and
[experiment](../audits/ak820-opt-20270101/optimized/latency.json) use simulated
peripherals without asynchronous interrupts or host scheduling. Unmeasured
paths and physical timing remain unverified.

Sorting endpoints once per page cut median [solver time](../audits/ak820-opt-20270101/bench.json)
from 10.36 to 3.31 ms over 80 pairs on a fixed earlier input. This measures
one host process including launch. Both versions selected the same 904 sites.

A separate [Tap-Hold queue trial](../audits/ak820-opt-20270101/queue/latency.json)
saved 24 bytes of XRAM but added 271 bytes of CODE and 38–40 cycles on
ordinary key and encoder delivery. Its [81 input cases](../audits/ak820-opt-20270101/queue/classic-input.json)
passed. Broader testing stopped after the slowdown. The queue change was excluded.

### SDCC and other optimizers

The [stable Linux release](https://sourceforge.net/projects/sdcc/files/sdcc-linux-amd64/)
is 4.6.0. The [December 31 snapshot](https://sourceforge.net/projects/sdcc/files/snapshot_builds/amd64-unknown-linux2.5/)
identifies itself as 4.6.8 #17717. Each compiler received the same preprocessed
input and flags. The 4.6.0 assembler was used for both. All 81 baseline objects
reproduced their original section sizes. The snapshot built 80 unchanged inputs.
Their combined CSEG grew from 59,100 to 59,130 bytes. These are object sizes
before dead code removal and linking. See [measurements](../audits/ak820-opt-20270101/sdcc.json).

The macro handler used fewer XRAM reloads. CSEG shrank by 24 bytes there, by
23 in `quantum/action` and by 14 in Tap-Hold. The RGB and host modules gained
92 and 53 bytes respectively. Each gained a call to `memcpy`. Enabling
`--strictaliasing` on the snapshot changed no section sizes in the 80 objects.

The snapshot rejected three USB string initializers with error 47. Changing
the element type of `UnicodeString[]` from `uint16_t` to `unsigned int` in the
frozen input reproduced the original manufacturer, product and serial bytes
with both compilers. This probe did not change the USB source. No snapshot
image was linked. The release compiler stays pinned.

One useful register copy from the snapshot also works with the
[extra rules](../audits/ak820-opt-20270101/local.peep) for 4.6.0.
After `MOV Rn,A`, use `MOV B,A` in place of `MOV B,Rn`. The two
[matching sites](../audits/ak820-opt-20270101/extra.json) in Tap-Hold and RGB
keep the same size. The listing cost falls from 24 to 12 clocks per copy.
The experiment checks this rule independently in the relocated code.

- [SDCC #490](https://sourceforge.net/p/sdcc/patches/490/) discusses tracking DPTR
  across symbol offsets. [SDCC #504](https://sourceforge.net/p/sdcc/patches/504/)
  covers instruction rules and live flags. Both were open proposals when checked.
- [Keil LX51](https://www.keil.com/products/c51/lx51.asp) describes arranging
  segments for short calls and jumps. The experiment implements a limited search
  over objects that do not allocate data or startup code.
- [MDL](https://github.com/santiontanon/mdlz80optimizer) (Z80, Apache-2.0) combines
  pattern matching and search. [DeiMOS](https://github.com/Aransentin/DeiMOS)
  (6502, EUPL-1.2) explores instruction sequences. Both need new instruction
  semantics for this controller. [i8051](https://github.com/mmastrac/i8051)
  (Rust, MIT) is a possible second CPU model. No third-party code was imported.

## SDCC backend for the 8051, 2027-01-01

The [patch](../tools/ak820-sdcc/sdcc-4.6.0.patch) freed **303 more bytes**
after Rust optimization. Both compilers were built from the same SDCC 4.6.0
archive. The unmodified compiler reproduced the original IHX byte for byte
both before and after the Rust pass. The [build procedure](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#test-the-sdcc-patch)
leaves the release tools unchanged.
A second build in another directory reproduced all six IHX files.
SDCC embeds its installation path, so the report records separate hashes
for the compiler binaries from each build.

| Linked `main` image | SDCC 4.6.0 | With the patch |
| --- | ---: | ---: |
| CODE before the Rust pass, bytes | 44,216 | 43,815 |
| CODE after the Rust pass, bytes | 43,754 | 43,451 |
| Free at the end of the main window, bytes | 836 | 1,118 |
| Free at the end of the low window, bytes | 6 | 27 |
| Ordinary XRAM, bytes | 3,007 / 3,008 | 3,006 / 3,008 |
| Stack bound, bytes | 167 / 176 | 167 / 176 |

The MCS51 generator can receive a first argument directly into the register
allocated for its only copy. It can also reuse the accumulator immediately
after a byte store or test both bytes of a word already in registers.
These rules require the large model and size optimization. They exclude
volatile, atomic and absolute objects. The initial byte and word changes
alone interfered with a later pass that removes parameter stores. That
trial **added** 22 bytes. With direct argument handling the patch saves
401 bytes before Rust. Rust then saves 364 instead of 462, giving a
combined saving of 765 bytes over 0.6.0.

The [linked image](../audits/ak820-sdcc-20270101/build-report.json) retains
all 17 modules and the settings layout. The [stack bound](../audits/ak820-sdcc-20270101/safety.json)
includes 105 bytes for foreground calls, 2 for entry into `main` and 60 for
three interrupt sources. [Relinking](../audits/ak820-sdcc-20270101/short-calls.json)
verified 5,855 control-flow edges. The IHX SHA-256 is
`691d35c129aba0b7c732e6f13ed350b2b7e9f360457a269c62d61b11d41f1597`.

Both compilers passed the same 30,222 checks in 6,369 SDCC test cases.
[Five of the 2,015 groups](../audits/ak820-sdcc-20270101/groups.json) used 12 to 72 more simulator ticks with the patch.
A [layout check](../audits/ak820-sdcc-20270101/layout.json) reserved the
saved space at the end of each affected test object's code section. All five
programs then took exactly the original number of ticks with the patched
instructions. No such space was reserved in the firmware.
[Focused checks](../audits/ak820-sdcc-20270101/probe.json) cover byte inputs
from 0 to 255, word boundaries and observable reads.

All [79 offline checks](../audits/ak820-sdcc-20270101/tests.json) passed.
Compared with the Rust-only image, 88 of 135 C52 measurements took fewer
machine cycles and 47 were unchanged. Time to EP1 for A fell from 8,822
to 8,785 cycles on press and from 7,522 to 7,492 on release. Both encoder
directions took 18 fewer cycles. The [summary](../audits/ak820-sdcc-20270101/summary.json)
records both SDCC runs and the firmware comparisons. These measurements
exclude host scheduling, asynchronous interrupts and physical keyboard tests.

## MCS51 register allocation, 2027-01-01

The [experimental build](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#test-the-register-allocator) saves another
**237 bytes of CODE and 118 bytes of XRAM** with all 17 modules and settings
layout `0x082004`. The control uses the previous SDCC generator patch. Both
builds use the same Rust optimizer.

| Linked result, bytes | Generator | Generator and allocator |
| --- | ---: | ---: |
| CODE before the Rust pass | 43,815 | 43,570 |
| CODE after the Rust pass | 43,451 | 43,214 |
| Contiguous space at end of main window | 1,118 | 1,355 |
| Free space in low window | 27 | 27 |
| Ordinary XRAM in use | 3,006 / 3,008 | 2,888 / 3,008 |

The [patch](../tools/ak820-sdcc/ralloc-4.6.0.patch) gives the register allocator
a temporary for the first byte or word argument when all reads are in the entry
block. A single immediate copy can use its existing destination. The normal
allocator decides when to spill. Volatile arguments, address use, inline
assembly and reentrant functions are excluded. The [linked map comparison](../audits/ak820-ralloc-20270101/slots.json)
accounts for 66 one-byte and 26 two-byte allocations removed from XRAM.

An early attempt left an address flag on a scalar. Sign extension failed and
the SDCC suite reported 269 failures. The [focused checks](../audits/ak820-ralloc-20270101/probe.json)
now run before each firmware build in this experiment. The final compiler
passed all [30,222 SDCC checks](../audits/ak820-ralloc-20270101/groups.json).
The [stack bound](../audits/ak820-ralloc-20270101/safety.json) remains 167 of
176 bytes, including 2 for entry into `main`, 105 for foreground calls and
60 for interrupts. Startup needs 2 bytes. The [interrupt model](../audits/ak820-ralloc-20270101/irq/results.json)
checks 15 orders of timer, LED and USB interrupts.

### RGB and USB under load

The 43,213-byte trial passed the original timing checks but [added four cycles](../audits/ak820-ralloc-20270101/rejected/rgb-usb.json)
to Direct commit. Outlining had moved two instructions in `direct_flags`
into a shared function. A second SDCC rule uses register `ORL` and restores
the accumulator. Both local sequences take six bytes and five machine cycles.
The new sequence avoids the extra call and return. The linked image grew
by one byte and commit returned to 9,556 cycles.

The [combined test](../audits/ak820-ralloc-20270101/rgb-usb.json) checks A
and both volume directions with six effects and a separate Direct upload.
It keeps the RAW reply on EP3 pending while EP1 or EP2 sends a release.
All 303 pairs of 512-byte LED buffer snapshots matched, including every row
during publication. Of 1,377 cycle counts, 66 fell and the rest were unchanged.
Reactive lighting had the longest sampled path from the second encoder
transition to EP2, down from 11,422 to 11,344 cycles counterclockwise.

The [repeat test](../audits/ak820-ralloc-20270101/backlog.json) also shows
an existing limit. A pending release survives one busy endpoint. If the host
still has not read the press when the same input repeats and the bounded wait
expires, the new press replaces that release. Both images can merge two
presses into one on EP1 or two volume commands into one on EP2. The last
release was delivered after the endpoint became available.

All 79 offline checks passed. In the original 135 comparisons, 25 were
faster and 110 unchanged. A press reached EP1 in 8,712 instead of 8,785
cycles and release in 7,425 instead of 7,492. The six measured intervals
with interrupts masked during USB staging were unchanged. The longest
was 1,267 cycles for NKRO. The [summary](../audits/ak820-ralloc-20270101/summary.json) and
[offline tests](../audits/ak820-ralloc-20270101/tests.json) cover the exact
linked image. The C52 model uses synthetic clocks and endpoint completions.
Interleaved calls do not measure real interrupt timing, LED flicker or USB
latency on a host. No device or release compiler was changed.

## Assembly and linked code, 2027-01-01

The [offline build](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#test-the-assembly-changes) retains all 17 modules
and settings layout `0x082004`. The [final image](../audits/ak820-asm-20270101/final/build-report.json)
uses **42,980 bytes of CODE**. This saves 471 bytes from the generator control
and 1,236 from 0.6.0. The main window has 1,589 consecutive bytes left.
A separate 27 bytes remain in the low window. Ordinary XRAM has 125 bytes free.

| Build with Rust pass | CODE | XRAM | Short transfers |
| --- | ---: | ---: | ---: |
| Allocator | 43,214 | 2,888 | 893 |
| Copy, Leader and USB | 43,181 | 2,888 | 894 |
| Same build with tail jumps | 43,148 | 2,888 | 898 |
| Tail jumps, pulse and unused functions removed | 43,063 | 2,883 | 848 |
| Copy stops advancing after the last byte | 43,065 | 2,883 | 848 |
| Redundant register saves removed | 42,980 | 2,883 | 777 |

The [first patch](../audits/ak820-asm-20270101/foreground.patch) keeps the
changed flag in carry and advances both pointers in registers. Leader uses one
suppression byte per matrix row. USB staging compares the FIFO address against
the EP3 boundary before incrementing it. Only EP1 and EP2 update the input
snapshot. The three routines went from 57, 321 and 65 bytes to 50, 300 and 61
respectively in the first link. Placement changes the totals at each step.

The [survey](../audits/ak820-asm-20270101/asm.json) found 53 calls immediately
followed by a return. The [tail pass](../audits/ak820-asm-20270101/tails.py)
excluded 19 sites at the first check and five more in the Vial dispatcher
with computed jumps. At 29 sites the outlined routine now returns directly to
the original caller. In the first link this removed 29 returns and allowed
four additional short transfers. After the copy correction the tail pass cost 19 short transfers,
leaving a net saving of 10 bytes from the 43,075-byte parent.

### Driver and lighting

The [earlier image](../audits/ak820-asm-20270101/ledger.json) has 269 bytes
of listed instructions outside the startup, main and interrupt traces. They
include 68 bytes in HOME and 75 in functions with computed branches. These
addresses were kept. The [compact trial](../audits/ak820-asm-20270101/light.patch)
removes two unused USB callback bodies and three console functions. The USB
driver object still marks initialization. This port uses direct calls and
mouse keys use `ak820_usb_try_send`. The [check](../audits/ak820-asm-20270101/final-roots.json)
requires the same five removed functions, absence of the driver getter,
reviewed driver references and the five startup library members. A new
driver-table consumer or a different runtime requires a fresh review.

For the W indicator, the quotient of phase divided by 128 gives a starting
point for division by 125. Three times that quotient is added to the low
seven bits. A multiply by 131 with rounding bias 9 gives the exact remaining
fraction over the bounded input range. Skipping the correction for phases
below 128 avoids a slowdown in the first 125 phases. The routine shrank from
48 to 42 bytes. [All 2,000 phases](../audits/ak820-asm-20270101/final/linked-angle.json)
matched the reference and preserved R0–R7. The same C52 fixture took 85–90
cycles instead of 87–297, including setup and observation.

### Register preservation

The [analysis](../audits/ak820-asm-20270101/saves.json) covered 164 matching
`PUSH` and `POP` pairs around 78 calls. The callees left the saved register
untouched in 49 cases. Six saves were kept because another path could enter
at that instruction and four because the caller had computed jumps.
[Removing the other 39 pairs](../audits/ak820-asm-20270101/trim.py)
saved 156 bytes before relaxation. Losing 71 short transfers left a net
saving of 85 bytes.

A [second check](../audits/ak820-asm-20270101/final/reads.json) matched 618
callee instructions, operands and successors between images. Four `MOVC`
instructions read fixed settings addresses. The model checked two data
patterns at all 6,144 offsets, three invalid offsets, 480 Key Override
cases and 16 deactivations. The model supplied synthetic settings.

### Timing and coverage

The smaller intermediate build moved the 16-byte `matrix` from `0x08ed`
to `0x08f0`. Updating the destination after its final byte now crossed a page.
This added one cycle in 12 input measurements and 14 mixed measurements
relative to the 43,148-byte image. The [two-byte correction](../audits/ak820-asm-20270101/copy.patch)
moves both increments to the start of the next iteration. All 510 nonempty
[copy cases](../audits/ak820-asm-20270101/final/paths.json) saved six or seven
cycles relative to the intermediate build. The same test covers zero length,
540 Leader cases and 180 USB cases, including page crossings and both initial
interrupt states.

The [summary](../audits/ak820-asm-20270101/summary.json) compares each build
with its control and its predecessor. All [79 offline checks](../audits/ak820-asm-20270101/final/tests.json)
passed. Of the 135 timings, 103 were faster and 32 unchanged. A press
reached EP1 in 8,385 instead of 8,785 cycles and release in 7,143 instead
of 7,492. With NKRO, the interval with interrupts masked during USB staging
fell from 1,267 to 1,138 cycles. The [helper check](../audits/ak820-asm-20270101/final/helpers.json)
covers 214 shared routines, 1,481 replacements and 16 initial states per
routine. It compares called and inline execution separately from the checks
for tail-jump targets.

In the [combined model](../audits/ak820-asm-20270101/final/rgb-usb.json), 366
of 1,377 timings improved over the generator and 1,011 were unchanged.
All 303 pairs of LED buffer snapshots matched. Direct commit fell from 9,556
to 8,465 cycles. With reactive lighting the second counterclockwise encoder
transition reached EP2 in 11,192 instead of 11,422. The [USB queue limit](../audits/ak820-asm-20270101/final/backlog.json)
under a prolonged host stall remains.

The [stack bound](../audits/ak820-asm-20270101/final/safety.json) is 167 of
176 bytes including interrupts. Startup needs two bytes. The [final ledger](../audits/ak820-asm-20270101/save-ledger.json)
accounts for 21,657 listed instructions occupying 40,685 bytes, 2,236 bytes
in assembler data directives and 59 in startup code across the linked image.
The 81 assembly modules include 3,977 instruction bytes in USB, 3,900 in
tapping and 2,488 in dynamic keymaps. The same image hash was obtained on a
second link. No device, release build or default toolchain was changed.

## Key Override, factory keymap and NVM journal

The [next experiment](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#reproduce-the-journal-and-keymap-experiment)
on 2027-01-01 saved **275 bytes of CODE and 10 bytes of XRAM** against
the 42,980-byte image. All 17 modules and settings layout `0x082004` remain.
The [link report](../audits/ak820-next-20270101/final/build-report.json) and
[repeat build](../audits/ak820-next-20270101/repeat/build-report.json) give the same IHX SHA-256,
`9fd8fb374ed5ba33bcc044d14e54ae9f036e1ada996bed57fce8ca0831103365`.

| Resource | Previous | New |
| --- | ---: | ---: |
| CODE, bytes | 42,980 | 42,705 |
| Consecutive bytes free in main CODE | 1,589 | 1,864 |
| XRAM of 3,008 bytes | 2,883 | 2,873 |
| Stack bound of 176 bytes | 167 | 167 |

The low window still has 27 separate bytes free. The [stack bound](../audits/ak820-next-20270101/final/safety.json)
includes two bytes for entry into main, 105 for foreground calls and 60 for
interrupts. The separate startup bound is two bytes. All 15 ordered combinations
of timer, LED and USB interrupts passed the [CPU checks](../audits/ak820-next-20270101/final/irq/results.json).
The [listing](../audits/ak820-next-20270101/ledger.json) accounts for 40,410 instruction bytes, 2,236
data bytes and 59 startup bytes. Savings include changes in short transfers.

Key Override checks active rules on layer changes. Without a modifier edge,
it skips the search for another rule. All [112 transitions](../audits/ak820-next-20270101/final/focus.json)
ran faster. A held trigger without an active rule took 37 instead of 339
C52 machine cycles. The [mask test](../audits/ak820-next-20270101/final/masks.json) compared 131,072
combinations per image on layer 5 with no forbidden modifiers.

Factory reset reads each packed class once. The same 1,537 EEPROM updates
include the invalid marker followed by 768 keycodes in address order.
Up to the first encoder setter, the CPU model took 161,871 instead of
336,994 cycles with a logging hook in place of EEPROM updates. This does
not measure flash time. The [VIA reset model](../audits/ak820-next-20270101/final/journal.json) used
the actual linked EEPROM path and checked all six layers and both encoder
directions per layer.

Each dirty page now needs four erases and four block programs. The previous
image used 11–14 commands in total. The [patch](../audits/ak820-next-20270101/firmware.patch) keeps
the full erase checks and programs the metadata with a zero marker. All
nine header bytes are checked before and after the separate commit. The
[host models](../audits/ak820-next-20270101/host.txt) interrupted block operations at individual bits
in several orders, including the read/merge commit and recovery. They covered
58,368 journal and 65,536 macro upload cuts. The [linked tests](../audits/ak820-next-20270101/final/iap.json)
and additional fault injections used modeled status and flash contents.

A first variant slowed down modifier changes with no trigger. A second
moved the last Direct chunk across an XRAM page boundary, adding one cycle.
Using B for the brightness loop counter avoids saving R7. All [1,256 uploads
and retries](../audits/ak820-next-20270101/final/paths.json) ran faster. The [comparison](../audits/ak820-next-20270101/delta.json)
against 42,980 bytes found 32 faster paths out of 135 and 114 out of 1,377
interleaved samples. The rest were unchanged. All 303 DMA snapshots matched.
The [79 checks](../audits/ak820-next-20270101/final/tests.json) passed. Their raw timing columns use
the earlier 43,451-byte generator control. The comparison checks the common
control first and then compares the two experimental columns.

The [USB timeout case](../audits/ak820-next-20270101/final/backlog.json) still allows two presses to
merge when a pending release is replaced. No hardware flash, physical power
cut, actual interrupt timing or host USB latency was tested. The release
compiler and the published firmware are unchanged.

## Vial actions and recording

The 2027-01-01 [experiment](../audits/ak820-vialplus-20270101/firmware.patch) keeps all 17 main
modules. Two [builds](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#reproduce-the-vial-action-experiment) produced
the same IHX with SHA-256 `b783d63e1aa90b15598f4071be77895f7a3610fea2ce7768e575735118ed5c1d`.
The memory reports match. Only the source paths differ in the linker maps.

| Resource | Previous | With Vial changes |
| --- | ---: | ---: |
| CODE, bytes | 42,705 | 43,658 |
| Consecutive bytes free in main CODE | 1,864 | 911 |
| XRAM of 3,008 bytes | 2,873 | 3,005 |
| Stack bound of 176 bytes | 167 | 167 |

The low window still has 27 separate bytes free. The [stack bound](../audits/ak820-vialplus-20270101/final/safety.json)
includes 2 bytes at main entry, 105 for foreground calls and 60 for interrupts.
Startup takes at most 2 bytes. All 15 ordered combinations of timer, LED and
USB interrupts passed the [CPU checks](../audits/ak820-vialplus-20270101/final/irq/results.json).

### What changed

The reference is the Vial dispatcher in `quantum/vial.c` and the QMK handlers
in `quantum/process_keycode/` in this tree. Vial already sends 16-bit actions.
The eight rows per table and the ten-byte records for `FE 0D` stay the same.

- Combo and all four Tap Dance outputs accept 79 more codes. These include
  M0–M15, the 27 session Magic commands, system power, sleep and wake, the
  three Key Override controls and 30 modifier combinations including Meh
  and Hyper. The NKRO switches and nested dances remain excluded.
  Macro playback is synchronous. A macro with delays can stall input.
  A macro cannot start another macro.
- Key Override accepts the same 30 combinations and eight single modifiers
  as replacements. They change the modifier byte. The trigger rules and
  GUI lock still apply.
- The two Dynamic Macro slots share space from opposite ends as in
  `process_dynamic_macro.c`. They hold **88 taps in total** in RAM, up from
  16 per slot. A 12-tap recording leaves 76 for the other slot. One slot
  can use all 88. When full, further presses are ignored. Incomplete presses
  take space until recording stops. The stored data are usages `0x04–0xA4`
  and effective modifiers. Hold times and separate release events are lost.
  The 16 editable Vial macros are separate.
- On physical keys, `DT_UP` and `DT_DOWN` change the tapping term in steps
  of 5 ms within 0–10,000 ms. `AS_UP` and `AS_DOWN` adjust Auto Shift
  within 0–1,000 ms. The limits prevent wraparound. These changes last
  until restart, reset of QMK settings or a new saved value for that field.
  Vial reads the saved values. Saving the same value preserves the adjustment.
- `DT_PRNT` and `AS_RPT` type the current values as decimal digits.
  This requires a layout with unshifted digits. Printing skips active recording,
  playback, held keys, modifiers and active overrides. It waits for a free
  USB endpoint, queues the release in the same step and stops on a new press.

### Evidence and limits

The [linked predicates](../audits/ak820-vialplus-20270101/final/linked-domains.json) matched the
[portable checks](../audits/ak820-vialplus-20270101/domains.json) for all 65,536 values per field.
Including the empty code, the shared output set grew from 5,672 to 5,751
and the replacement set from 5,153 to 5,191. The [action tests](../audits/ak820-vialplus-20270101/final/features.json)
cover 262 cases, four additional USB scenarios and three storage runs.
The latter used simulated flash. The [bitmap checks](../audits/ak820-vialplus-20270101/final/bitmap.json)
cover 352 release and 704 stop cases across both slots.

An [earlier recording loop](../audits/ak820-vialplus-20270101/rejected/recording4.json) slowed down
overlapping presses. The 8051 routines now skip groups of eight completed
taps and compact unfinished recordings in place. All [422 measured events](../audits/ak820-vialplus-20270101/final/recording.json)
in six 16-key sequences took fewer cycles. The horizontal wave reads the
packed X coordinate directly to avoid a call to the multiplication helper.

All [79 offline checks](../audits/ak820-vialplus-20270101/final/tests.json) passed. The
[comparison](../audits/ak820-vialplus-20270101/delta.json) uses the 42,705-byte image after checking
the common 43,451-byte control. In the C52 model 42 of 135 input and other
profile samples, 267 of 1,377 interleaved samples and all four busy USB
cases ran faster. The rest were unchanged. All 303 DMA snapshots matched.
A USB timeout can still merge consecutive presses. No hardware, real USB
timing, power loss or desktop client was tested.

The experiment keeps schema
`0x082004`, but the 0.6.0 tools can reject the new codes. Keep these records
out of release backups and imports. This experiment leaves the installer,
configurator and release firmware unchanged.

## XRAM allocation

The 2027-01-01 experiment uses the [Vial image](#vial-actions-and-recording)
as its control. Both images have the same 17 modules, Vial actions, two
recording slots and 88 taps in total. The settings schema stays at `0x082004`.

| main | Vial control | Shared XRAM |
| --- | ---: | ---: |
| XRAM used out of 3,008 bytes | 3,005 | 2,589 |
| Contiguous XRAM free | 3 | 419 |
| CODE used | 43,658 | 43,621 |
| Contiguous main CODE free | 911 | 948 |
| Low CODE free | 27 | 27 |
| Stack bound out of 176 bytes | 167 | 167 |

The [memory map](../audits/ak820-xram-20270101/frozen/allocation.json) covers all 563 declarations.
The compiler gave 117 parameters and 159 local variables separate addresses
even when their values were never needed at the same time. They now occupy
31 bytes at `0x0BEB–0x0C09` instead of 447. The last occupied XRAM byte is
`0x0E5C`. The 64 bytes below `0x0440` remain reserved.

### How the addresses were checked

The [analysis](../audits/ak820-xram-20270101/flow.py) follows writes and reads one byte at a time
through branches, calls and returns. Each write invalidates other values
at the same address. An unresolved read before a write stops the build.
Keeping the same set of variables live for entire functions took 118 bytes.
The new layout reaches the 31-byte lower bound for the selected groups and
their conflict graph. Other representations or different code could give a
different bound.

Interrupt data, persistent state and objects whose address can escape stay
separate. The check covers all four computed jumps, five bounded pointer
loops and 149 optimized pointer steps. It assumes valid accesses through
computed pointers. The [audit](../audits/ak820-xram-20270101/audit.json) checks 7,153 pairs of logical
bytes sharing storage and rejects a deliberately conflicting layout.
The proof is tied to this compiler output. A new build with different
assembly needs a new review.

The [first link](../audits/ak820-xram-20270101/frozen/build-report.json) keeps instruction addresses
fixed. Only XRAM operands and the startup clear length change. Moving
the declarations lets the Rust optimizer rearrange more code. The
[second link](../audits/ak820-xram-20270101/final/build-report.json) uses 883 short calls and jumps,
up from 846. The [stack bound](../audits/ak820-xram-20270101/final/safety.json) includes 2 bytes at
main entry, 105 for foreground calls and 60 for interrupts. Startup before
main needs at most 2 bytes. The [interrupt checks](../audits/ak820-xram-20270101/final/irq/results.json)
cover 15 orderings of timer, lighting and USB interrupts.

### Timing and regressions

Two early layouts added a cycle to [36 Direct uploads](../audits/ak820-xram-20270101/rejected/direct.json)
or [66 NKRO transfers](../audits/ak820-xram-20270101/rejected/nkro.json). Both Direct frames and both
USB buffers now fit within individual 256-byte pages. A separate [flash
test](../audits/ak820-xram-20270101/final/iap.json) also caught reuse of the page pointer between calls.
Its address now stays distinct from the erase and program temporaries.

All [79 offline checks](../audits/ak820-xram-20270101/final/tests.json) passed. Compared with the Vial
control, [six of 1,377 mixed samples](../audits/ak820-xram-20270101/delta.json) improved by one or two
C52 cycles. The other mixed samples, 135 profile samples, four busy USB
cases and [422 recording events](../audits/ak820-xram-20270101/final/recording.json) were unchanged.
Of [3,366 focused samples](../audits/ak820-xram-20270101/final/paths.json), 36 Direct uploads were one
cycle faster and the rest were unchanged. Overwriting the shared bytes with
`0x55` or `0xAA` before each main protocol and housekeeping task left all
[21 mixed scenarios and 303 DMA snapshots](../audits/ak820-xram-20270101/final/stress.json) unchanged.

[Replay instructions](https://github.com/dvino/ak820/blob/v0.7.0-beta.1/docs/BUILD.md#xram-allocation) reproduce IHX SHA-256
`6ccd3216a867916e93c1297ae03506d1e722c13ddeefcdeb009a33964dd310a9`.
These results cover the linked image and offline models. USB timeouts
can still merge presses. Physical timing, flash endurance, power loss and
desktop compatibility remain untested. The release firmware is unchanged.

## More Vial actions

The 2027-01-01 experiment adds 34 bytes to the [previous main image](#xram-allocation).
All 17 modules and both Dynamic Macro slots remain available. The slots
still share space for 88 taps. The keys, lighting and settings in the
released firmware are unchanged.

### Assignments

Combo and all four Tap Dance fields now accept the following actions.

- A modifier prefix on a system, media or Mouse Keys action. For example,
  `0x01D1` holds left Ctrl and mouse button 1. The 30 prefixes and 49 usages
  give 1,470 combinations.
- Fourteen RGB actions, from toggle to rainbow. They take effect on release.
  Holding Shift reverses the paired adjustments, including mode and speed.
- Record, stop and play Dynamic Macro slots 1 and 2. Repeat and Alt Repeat
  use the previous action. The six Auto Shift and tapping term controls
  adjust or type the current values as on [physical keys](#vial-actions-and-recording).
  These six controls and the five recording controls also work directly on
  either encoder direction.

Key Override now combines a modifier prefix with a modifier key. For
example, `0x01E6` holds left Ctrl and right Alt. Repeated bits count once.
The 30 prefixes and eight keys add 240 replacement codes. Only one trigger
can own an override at a time. A second eligible key does not start a second
override. These changes do not expand trigger types or add nested dances.

The firmware still uses ten-byte rows and schema `0x082004`. The release
settings tools have the earlier list of valid actions. This experiment
does not qualify them or the configurator for the new assignments.

### Size and checks

| main | Previous | With added actions |
| --- | ---: | ---: |
| CODE used, bytes | 43,621 | 43,655 |
| Contiguous main CODE free | 948 | 914 |
| Low CODE free | 27 | 27 |
| XRAM used out of 3,008 | 2,589 | 2,589 |
| Stack bound out of 176 | 167 | 167 |

The [assembly pass](../audits/ak820-vialmore-20270101/actions.py) edits the SDCC output before the Rust
optimizer selects short transfers. The [C patch](../audits/ak820-vialmore-20270101/firmware.patch) describes
the same behavior for the host checks. The [two clean builds](../audits/ak820-vialmore-20270101/reproduction.json)
use the assembly pass. Their IHX and MEM files match at each of three stages.
The maps match after replacing the project root. Final IHX SHA-256 is
`6c6a173aeb64a9dd7126a7e81b1100a8578ece11a637bc7eabe01e51a34636a0`.

The [address check](../audits/ak820-vialmore-20270101/audit.json) covers 7,153 pairs sharing physical bytes.
The [stack bound](../audits/ak820-vialmore-20270101/final/safety.json) includes 2 bytes at main entry,
105 for foreground calls and 60 for interrupts. Startup needs at most
2 bytes. The [CPU model](../audits/ak820-vialmore-20270101/final/irq/results.json) checked all 15 orders
of timer, LED and USB interrupts.

The [linked validators](../audits/ak820-vialmore-20270101/final/linked-domains.json) matched the expected
sets for all 65,536 values in each field. Including the empty action, Combo
and Tap Dance accept 7,248 codes, up from 5,751. Key Override accepts
5,431 replacements, up from 5,191. Both gesture engines ran [all 1,470
modified usages](../audits/ak820-vialmore-20270101/final/sweep.json). The [611 action cases](../audits/ak820-vialmore-20270101/final/extra.json)
also cover concurrent holds, lighting, both encoder directions and repeated
actions. Five simulated Vial writes survived storage initialization and
readback. All 54 invalid edits left flash unchanged.

The [79 offline checks](../audits/ak820-vialmore-20270101/final/tests.json) passed. Of [135 profile timings,
1,377 mixed timings and four busy endpoint cases](../audits/ak820-vialmore-20270101/delta.json), 62 were
faster. One ordinary key went from 7,112 to 7,009 cycles on press and
5,917 to 5,814 on release. The [94 physical key samples](../audits/ak820-vialmore-20270101/final/physical.json)
include 68 faster results. Of [422 recording events](../audits/ak820-vialmore-20270101/final/recording.json),
192 were faster. The [3,366 Direct, Leader and buffer samples](../audits/ak820-vialmore-20270101/final/paths.json) and
[112 override transitions](../audits/ak820-vialmore-20270101/final/focus.json) were unchanged. No measured
path slowed down. These are C52 model cycles. The keyboard, USB host
timing and flash durability have not been tested on hardware.

## Research from 2026

Primary sources checked online on 2026-10-25. Ideas are separated from measured
firmware savings; the current result remains in [Status](MAXIMUM-FUNCTIONALITY-STATUS.md).

| Direction | Source and applicability | Next action or result |
| --- | --- | --- |
| Address spaces and memory model | [SDCC manual, sections 3.5, 3.15](https://sdcc.sourceforge.net/doc/sdccman.pdf): large-model locals and parameters use XDATA; named address spaces can reduce access cost. Mixing independently compiled memory models is unsupported. | Existing typed XDATA interfaces stay. A small/medium-model migration needs a coherent ABI and allocation design; it is not a safe per-file flag change. |
| Register allocation tuning | The same manual says `--max-allocs-per-node` does not affect MCS51. | Excluded as a size experiment for this target. |
| Return and frame optimization | The same manual documents `--peep-return` and `--fomit-frame-pointer`. Return optimization defaults depend on debug mode; frame omission concerns eligible frames. | Inspect effective emitted code before counting any saving. The current build already requests code-size optimization. |
| Global register knowledge | [Keil REGFILE](https://www.keil.com/support/man/docs/c51/c51_regfile.asp) provides program-wide knowledge of registers used by external functions. | Prototype exact clobber analysis on immutable SDCC assembly. Remove saves only after proving the callee preserves that register on all paths; indirect calls, aliases and register-bank changes must fail closed. This is a proposed pass, not an SDCC option already enabled. |
| Common exits and blocks | [Keil optimizer description](https://www.keil.com/product/brochures/c51_v6.pdf) describes common tails and block packing. | Exact module-local return-tail sharing is implemented experimentally. Current full-image gain is 207 bytes after linking and short-call placement. |
| QMK size guidance | [QMK AVR size guide](https://docs.qmk.fm/squeezing_avr) recommends LTO, narrower layer state and feature removal. | Eight-bit layer state is already present. AVR/GCC LTO cannot be assumed to work in this SDCC port; feature removal does not satisfy this task. |
| 8051-port dead-code tools | [Original QMK8051 port](https://github.com/vuhuycan/qmk-8051) points to assembly-level dead-code removal and notes the XDATA/stack costs. | This build already removes unreachable functions and outlines shared sequences. Published size claims from another keyboard are not estimates for this image. |
| Alternative compiler | [SDCC developer's historical comparison](https://sourceforge.net/p/sdcc/mailman/message/36359114/) found different sizes for SDCC, Keil and Raisonance on one Dhrystone configuration in 2018. [Keil evaluation limits](https://www2.keil.com/limits) cap C51 at 2 KiB. | A compiler comparison remains a possible separate porting experiment. The historical benchmark does not predict this firmware's gain; the evaluation tool cannot link this image. |

Register-preservation and bytecode experiments must include their adapters,
interpreter or helper costs. No percentage from a vendor example is counted as
saved firmware bytes. No device operations or compiler purchase are implied.

## New compiler check

The [MCS51 peephole discussion](https://sourceforge.net/p/sdcc/patches/466/?page=4)
records register-tracking changes after the pinned release. The official
[2026-10-21 snapshot](https://sourceforge.net/projects/sdcc/files/snapshot_builds/amd64-unknown-linux2.5/)
was downloaded separately: SDCC 4.6.4, revision 17055; archive SHA256
`406fd1ed7261e9e026fbd3fe21d9c6cebcc456ebd0ec250f967bb530d3871697`.

Eight actual translation units were compiled with identical board flags under
4.6.0 and the snapshot. Their combined raw CSEG shrank by only 36 bytes: USB 2,
action 7, dynamic keymap 2, VIA 16, NVM 4, tapping 5; Vial and settings unchanged.
This precedes dead-code removal and outlining, so it is not a complete-image gain.
The pinned production toolchain remains unchanged. New register-bank aliases
and runtime helpers would require fresh optimizer, ABI and stack qualification
before a whole-image toolchain migration.

Raising the exact outliner helper cap from 200 to 400 or 1000 was also screened
on the immutable current input. Both select 210 helpers with 3344 nominal saved
bytes, versus 3327 at 200. A fresh complete image with cap 400 saved 34 CODE bytes against the same
register-trimmed source at cap 200 (experiments 12/13). The 17-byte screening
figure is a different object-level metric and is not added to that linked delta.

## Paged-memory screen

The same eight translation units were separately screened under SDCC medium
model. USB and settings compiled, saving 61 and 13 raw CODE bytes while
allocating 35 and 18 PSEG bytes. Six units failed on implicit PDATA objects
passed to explicitly typed XDATA APIs. The NVM shift-width warnings also occur
in the large-model control: they concern the byte-sized cache index and are not
evidence of a new pointer-width defect.
This is evidence against a flag-only conversion, not proof that a coherent
medium-model design cannot work. No mixed-model image was linked or accepted.
The official manual requires the same model for all project files and linking.
A coherent redesign must also qualify the 256-byte PDATA page, hardware page
register, all parameter consumers and the existing assembly ABIs.

A bounded coherent medium-model copy was then made to compile all eight units
with explicit XDATA annotations for escaped objects and aggregate parameters.
Raw CSEG fell by 1080 bytes; including 36 extra GSINIT bytes gives 1044. Mapping
current retained function names gives an estimated 819 CSEG-byte reduction,
not a linked-image result. Raw PSEG is 404/256; the current-retention estimate
is 377 bytes, still 121 over the page before other files. PSEG is non-overlay.
The board writes P2=0xff and its custom CRT deliberately avoids unverified
short-MOVX paging. Hardware paging and deliberate page placement therefore
remain prerequisites. The experiment is retained externally as
`ak820-medium-feasibility`; the production large-model ABI remains unchanged.

## Optimizer-switch screen

Twelve current production units were compiled separately with the same maximal
flags under pinned SDCC 4.6.0. Controls were compared with `--nogcse`,
`--noinduction`, `--noloopreverse` and all three together. No variant reduced
raw CODE/CONST/XINIT totals in any unit. Loop reversal made no size difference;
disabling common-subexpression or induction optimization usually added code.
For example USB CSEG grew by 766 or 278 bytes respectively. The existing
per-file `noinvariant` pragmas were retained in this screen. No switch was
adopted, and no linked-image saving is claimed. Commands, source/object hashes
and all 60 object results are retained externally in `ak820-optimizer-screen`.
This screen follows the optimizer option semantics in the
[official SDCC manual](https://sdcc.sourceforge.net/doc/sdccman.pdf).

## Allocator and return-peephole screen on image 20

Twelve retained translation units were selected from image 20 by original ASM
size. All baseline compilations reproduced their original ASM hashes from the
same frozen preprocessed inputs. With pinned SDCC 4.6.0,
`--max-allocs-per-node 10000`, `--max-allocs-per-node 100000` and explicit
`--peep-return` produced identical noncomment ASM in all 36 runs. Assembled
CSEG, DSEG, XSEG and PSEG sizes did not change. No option was adopted and no
linked saving is claimed. Exact inputs, tool hashes, timings and section sizes
are retained externally in `ak820-allocator-sweep20/REPORT.md` and
`ak820-allocator-sweep20/results/results.json`. The screen does not establish
results for the unmeasured units.

## Compiler metadata capture

The spill proof reads SDCC's syntax tree (AST) from stdout. Diagnostics from
stderr are retained in a separate file. Both logs are included in the capture
hashes. Merging the streams can insert a warning inside an AST function header
and cause a missing-function rejection. Source, type, compiler ASM and postlink
checks remain mandatory. A changed capture tool requires fresh builds and
exact-image qualification.
