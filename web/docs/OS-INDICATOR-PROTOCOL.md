Русский перевод: [Протокол индикатора OS и языка Caps Word](ru/OS-INDICATOR-PROTOCOL.md).

# OS indicator and Caps Word language

In Main 0.7.0-beta.2, `FD 02` lets an application set the OS indicator and
the input language used by Caps Word. The two options are independent.
A language change applies to the next key, even within a word. It does
not turn Caps Word on, change the system layout or overwrite the saved
language. C and W keep their usual functions.

Check the exact firmware identity before sending this command. VID and PID
alone do not establish support. Use one 32-byte Raw HID request at a time.
The command neither unlocks Vial nor starts or flushes a settings
transaction. It cannot clear a storage fault or confirm another command.

## Request

All offsets start at byte zero. Numbers in the packet tables are hexadecimal.

| Byte | Version 1 | Version 2 |
| --- | --- | --- |
| 0–1 | `FD 02` | `FD 02` |
| 2 | `01` | `02` |
| 3 | `00` GET or `01` SET | `00` GET or `01` SET |
| 4 | OS mode | OS mode plus language offset |
| 5 | `00` | `A8` |
| 6–31 | All zero | All zero |

The OS modes are `00` for normal Mac/PC behavior, `01` for off, `02` for on
and `03` for breathing. Version 2 adds `00` for the keyboard's local
language selection, `04` for English or `08` for Russian. For example, `FD 02 02 01 09 A8`
followed by 26 zeros selects Russian and turns OS off. Values above `0B`
are invalid.

GET requires byte 4 to be zero. It reads the current state without
extending it. SET replaces both selections. A zero value releases both.
A version 1 SET always restores local language selection. A version 1 GET
reports only the OS mode and preserves both selections.

## Reply

| Byte | Meaning |
| --- | --- |
| 0–1 | `FD 02` |
| 2 | Request version, or `01` for an unknown version or wrong marker |
| 3 | `00` accepted, `01` malformed, `02` unavailable |
| 4 | Current selection in the reply version's format |
| 5 | `A8` |
| 6–7 | `B8 0B`, 3,000 ms, little endian |
| 8–9 | `00 10`, 4,096 ms, little endian |
| 10–31 | All zero |

An invalid version 2 request with a correct marker receives a version 2
error. A rejected request leaves the previous selection and its deadline
unchanged. Normal OS mode can light the indicator in Mac mode.

SET requires the same pending Raw HID request, configured and awake USB and
no Vial unlock in progress. The firmware checks these conditions and sets
the timestamp and value with interrupts masked, then restores the previous
mask. A timeout does not confirm success. Stop on a timeout or inconsistent
reply. Check the version, marker, status, value, durations and reserved bytes.

## Timing and fallback

Send SET once a second while either option is active. Both selections
expire three seconds after the last accepted SET. USB reset, reconfiguration,
suspend and Vial unlock also cancel them. For an unknown layout, remove
the language offset. On exit, release both selections. Pause communication
while another operation owns the keyboard.

The firmware uses a 32-bit millisecond clock and latches expiry so a
16-bit wrap cannot revive an earlier value. It assumes the foreground runs
at least once per full 32-bit wrap, about 49.7 days. USB suspend blanks the
indicators. Otherwise a temporary OS mode takes priority over Mac/PC state.
Breathing uses a 4,096 ms triangle with 16 ms steps and levels 0–254. A
refresh preserves the phase. Continuous light uses level 255.

OS uses component 3 of slot 79 at DMA index `0x13F`. W uses component 1 at
`0x13D`. Intensity at `0x13C` is full when either is active. Component 2
is untouched. C uses slot 71.

The [linked tests](../../qmk-8051-ak820/tests/ak820_os_indicators/) cover
both protocol versions and language selection on the CPU model. Physical
brightness, USB latency and system layout detection need separate checks.
