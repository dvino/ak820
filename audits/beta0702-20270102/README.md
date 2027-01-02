# AK820 Main 0.7.0-beta.2

The checks use the linked firmware, the SDCC listings and offline models.
They do not access a keyboard. For installation, see the
[installation guide](../../docs/INSTALL.md).

## Image and memory

Main includes all 17 modules. The SHA256 of `ajazz_ak820_vial.ihx` is
`e81bac8484072147357e74580e96d12677b969545d7707f47c9a86106441e661`.
The code windows use 1,875 of 1,888 bytes and 42,704 of 42,708 bytes.
The remaining 13 and 4 bytes are in separate windows. The application uses
3,004 of 3,008 XRAM bytes. The data format is `0x082004`, QS v4.

Startup needs at most two stack bytes. The runtime bound is 169 of 176
bytes, including two for entry to main, 107 for foreground calls and
60 for interrupts. The build checks all enabled sources and permitted
nesting before the regression suites. The supplementary check covers
213 CPU instructions that access external data memory in interrupt
handlers, including indirect writes. It excludes CPU writes from these
handlers to the copy and zero-fill arguments at `0x046b..0x046e`.

## Peripheral assumptions

[peripherals.py](peripherals.py) checks the board and USB setup bytes
against the [register declarations](../../qmk-8051-ak820/lib/ch555/ch555.h).
It checks the LED buffer address at initialization and row wrap, the
16-row mask, four groups of eight reads per row, the USB mode and the
reset and interrupt paths. The declared LED frame is `0x0200..0x03ff`.
Device 0 uses `0x1000..0x10ff` with EP0 for control and EP1–3 for IN.
The declared pages for devices 1 and 2 and the hub are also outside
application XRAM.

The model assumes the LED controller reads its frame and the USB
controller confines transfers to the declared pages. It checks the code
that configures these peripherals. It cannot observe transfers performed
by the silicon, the electrical interface or the OEM interrupt wrappers
on a connected board.

## Reproduction

Run from the repository root with Python assertions enabled. Use the
[Main build](../../docs/BUILD.md) with its listings, configuration and
runtime safety reports. Adjust the build directory if necessary.

```sh
audit=audits/beta0702-20270102
export AK820_BUILD="$PWD/qmk-8051-ak820/.build/local/profiles/main"
out=$(mktemp -d)
python3 -B "$audit/check.py" --build "$AK820_BUILD" --output "$out/linked"
python3 -B -m unittest discover -s "$audit"
python3 -B "$audit/factory_boot.py" --build "$AK820_BUILD" --output "$out/boot"
```

[results.json](results.json) identifies the image, symbols, compiler,
configuration, memory map, audit sources and detailed reports. Absolute
paths may change the raw map. Each run compares the map against its own
build report and checks the symbol digest separately.

For the comparison, set `AK820_CONTROL` to the completed Main build from
`v0.7.0-beta.1`. Retain the control listings and runtime reports too.

```sh
python3 -B "$audit/timing.py" --control "$AK820_CONTROL" --build "$AK820_BUILD" --output "$out/timing"
python3 -B "$audit/update_protocol.py" --control "$AK820_CONTROL" --build "$AK820_BUILD" --output "$out/protocol"
```

The separate transport model needs a private verified 65,536-byte OEM
ROM file as the simulated keyboard's initial contents. Set `OEM_ROM` to
that file. This fixture is excluded from the repository and the release.
No backup file is required to install the firmware.

```sh
python3 -B "$audit/update_transport.py" --oem "$OEM_ROM" --control "$AK820_CONTROL" \
  --build "$AK820_BUILD" --output "$out/transport"
```

The retained transport report uses the linked build. Add
`--bundle /path/to/firmware-bundle.zip` and choose a new output directory
to check the approved ZIP as well.

## Results and limits

- [Factory boot](factory-boot.json) runs the C52 startup code, keyboard
  setup, initialization and six press/release pairs. The 6,144 initial
  settings bytes stayed unchanged. The model supplies the IAP interface.
- [Update protocol](update-protocol.json) exercises the linked beta.1 and
  beta.2 handlers. It checks the version, status and ROM read replies,
  cancellation, the three-second hold boundary and relocking.
- [Transport](update-transport.json) runs the manual update code against
  a simulated keyboard starting from OEM, beta.1 and beta.2. Each case
  wrote 799 blocks of 64 bytes and matched the full expected ROM on
  readback. The model denies access to a saved OEM session during the
  write. The settings report is removed before the update.
- [Loader stops](loader_stops.py) checks the order of the five commands
  and 799 data blocks. It simulates a short write and an I/O error at
  each of the 804 sends, 52 failures in four replies and three stops
  at the confirmation or guard checks. In all 1,663 cases the host
  closed the handle without another transfer. This does not show that
  a board can restart after an interrupted erase or write.
- [Timing](timing.json) records C52 machine cycles for both builds.
  Of 1,377 cases, 330 took fewer cycles and 1,047 took the same number.
  All 24 additional Vial reads took fewer cycles. The 303 compared RGB
  frame buffers matched. [Timing inputs](timing-inputs.json) identifies
  the scripts and reference data.
- [Trials](trials.json) records 21 linked experiments, including rejected
  variants. Rebuilding this table with `trials.py --experiments DIR
  --output FILE` requires the original experiment directories. The Main
  build and the checks above do not use them.

No check measures electrical behavior, USB latency, actual LED output
or retention across a power loss. The portable C tests cover the cases
implemented in their fixtures. The Main action lists come from the linked
8051 predicates and complete keycode sweeps.

## XRAM coverage

The foreground model follows calls and returns in 2,699 contexts.
It checks the lifetimes of direct references to 283 objects. The keyboard
report length has a separate byte at `0x0cec`. The other 282 objects
share 29 bytes at `0x0ced..0x0d09`. The macro event frame occupies
`0x0cdd..0x0ceb`. The checked placement has no live conflicts.
[computed.json](computed.json) covers the 45 changed computed accesses.

[inherited.json](inherited.json) lists 312 inherited instructions in
contexts where the address did not come from a tracked direct pointer.
The separate address analysis excludes overlap with `0x07e4..0x07e5`,
`0x0c78` and `0x0cdd..0x0d09` for 161 of them, including 115 of 148
writes. The other 151 sites, including 33 writes, still rely on caller
contracts. A wide address range in the report does not establish that
every address is reachable. Some helpers also have direct callers whose
accesses are checked separately.

The local checks include both calls that send the keyboard report,
the matrix row saved across callbacks and the USB input mirror. The
analysis treats four calls as overwriting every tracked register and
scratch byte. Only the values already pushed onto the stack survive.
This depends on the checked stack discipline and the absence of
unbounded indirect accesses to internal RAM.

The Tap Dance check assumes normal startup, serialized foreground
processing and intact storage for the pending pointer. Startup clears
`0x07e4..0x07e5`. The producer selects one of eight four-byte records
at `0x07c4..0x07e3`. The resolver and cancellation paths use or clear
the pointer. The checked IRQ code cannot enter those paths or overwrite the pointer.
The caller contracts must keep unrelated indirect writes within their
buffers. This is a separate limitation of the XRAM analysis. The stack
and interrupt checks have no unresolved roots.

## Кратко о проверке

В Main включены все 17 модулей. Свободно 13 и 4 байта в двух областях
кода и 4 байта XRAM. Расчётная граница стека с прерываниями составляет
169 из 176 байт. Для 33 из 148 унаследованных косвенных записей в XRAM
проверка опирается на корректные адреса и длины буферов у вызывающего
кода. Это ограничение анализа памяти. Проверены команды настройки USB и DMA
подсветки. Предполагается, что контроллеры используют указанные в карте
памяти буферы. Аппаратные передачи не измерялись.

В модели C52 из 1 377 сценариев по сравнению с beta.1 ускорились 330,
в остальных время не изменилось. Совпали все 303 кадра подсветки.
В модели загрузчика проверены установка с OEM, обновление с beta.1
и повторная установка beta.2 без сохранённой копии OEM. В 1 663 сценариях
сбоя или отмены программа закрыла соединение без дальнейших передач.
Возможность запуска после прерванной записи на устройстве не проверялась.
Проверок на физической клавиатуре не было. См. [сведения о выпуске](../../docs/ru/STATUS.md)
и [руководство по установке](../../docs/ru/INSTALL.md).
