# AK820 main, 2027-01-01

Target 17 modules with expanded actions and recording capacity. Keep the
physical memory map and bound the whole stack. Check input, USB and LED
work together on the linked 8051 model. Host timing cannot measure CH555
latency. The host is Linux x86-64 on an AMD EPYC 7302P. The target uses
SDCC 4.6.0 #16555, large model, size optimization. No physical counters
or keyboard are involved.

## Diagnostic links

With 248 taps and expanded Alt Repeat, stock main used 44,955 CODE and
3,464 XDATA bytes after short calls, exceeding both windows. The first
trial placed virtual XDATA at 0x3000 and collided with CODE symbol values
in the relocation checker. A separate 0xe000–0xefff analysis window kept
that check intact. Replaying only the foreground allocator substitutions
reduced the same diagnostic to 44,457 and 3,347 bytes. No diagnostic
image is executable on this board.

## XDATA placement

Of 456 eligible bytes, whole-function placement needs 115. The linked
data flow predicts 29 for the same temporary objects. With seven bytes
for page alignment, expect 2,927 bytes in use and unchanged instruction
addresses. Reject changes to any opcode, control transfer or immediate
other than verified XDATA relocations and the startup clear loop. Test
real page placement with both USB buffers and both RGB frames.
For deterministic CPU tests use repeated identical inputs, compare raw
outputs and cycle counts individually. One extra simulated tick matters.

## Combo input range

The 248-tap candidate c08626bd passed stack, startup, all interrupt
checks and the linked Combo suite. The first regression run stopped
on three host fixtures (old package folder, incomplete test source tree
and superseded journal header). Compare its linked execution against
49 additional legal Combo inputs. Predict under 64 bytes added CODE
and no XDATA growth. Existing ordinary keys should take the first
range check unchanged. Recheck standalone media and mouse events on
timeout and unmatched replay. Keep encoder turns outside Combo inputs.

## Release candidate

The 49 new Combo inputs added 20 CODE bytes and no XDATA to the 248-tap
image. All 1,377 event measurements were unchanged. The last feature pass
added 26 Leader selectors, seven more taps, Auto Shift on both encoder
directions and seven generated controls for Combo and Tap Dance. Total
cost from the 248-tap Combo candidate is 80 CODE and 16 XDATA bytes.

Dispatching all four One Shot and Layer Lock controls through the physical
layer engine exceeded the stack limit. The foreground alone reached 119
bytes. A shared press handler avoids the physical source slot and reduces
that bound to 108. A first assembly implementation in the Leader module
prevented parameter spill removal. It added 21 cycles to 42 samples.
Moving the selector to the input decoders restored the spill proof.
The final run matches the earlier 248-tap Combo candidate in all samples.
Against 0.6.0 it saves 56,805 of 1,724,110 modeled cycles over the selected
events. The repeated runs produced the same counts and 303 LED frames per
image. These samples do not predict latency for unmeasured workloads.

The unshared link uses 3,362 XDATA bytes. The final placement uses 2,943,
including eight padding bytes. The two USB buffers start at 0x09a7 and
0x09c7. The RGB frames start at 0x0d0a and 0x0e00. The event, startup
and interrupt proofs use the final image. The diagnostic only supplies
addresses, instruction sequences and data flow for the offline comparison.
