Русский перевод: [Разработка](ru/DEVELOPMENT.md).

# Development

The maintained firmware target is `qmk-8051-ak820/keyboards/ajazz/ak820/`,
using `keymaps/vial`. The QMK tree contains the AK820 port and required shared
code. The release profile `main` contains all 17 selectable modules.

| Area | Source |
| --- | --- |
| Matrix, encoder and OEM hardware glue | `ak820_board.c`, `matrix.c` |
| Startup, flash and settings journal | `ak820_startup.c`, `ak820_flash.c`, `ak820_nvm.c` |
| Macros and RGB | `ak820_macro.c`, `ak820_rgb.c`; C/W outputs in [Indicators](INDICATORS.md) |
| Tap-hold, Repeat and Alt Repeat | `ak820_tapping.c`, `ak820_tapping.h`; behavior in [Tap-hold](TAP-HOLD.md) |
| Combos of two to four keys | `ak820_combo.c`, `ak820_combo.h`; behavior in [Combos](COMBOS.md) |
| Build and authenticated 8051 assembly | `qmk-8051-ak820/util/`, `qmk-8051-ak820/util/main_8051/` |
| Manual firmware CLI | `AK820.cmd`, `AK820.sh`, `tools/installer/firmware.py` |
| Legacy host and fixture tests | `tools/installer/`, `qmk-8051-ak820/tests/ak820_*` |

AK Configurator is a separate project:
[github.com/dvino/ak-configurator](https://github.com/dvino/ak-configurator).
`tools/installer/` is not the Configurator; it holds `firmware.py` for the
source-only manual CLI and legacy host/test code. Release assets do not include a
standalone installer, OEM image or runtime. OEM backup is optional and is not
needed to install or update custom firmware. See [Manual](MANUAL.md).

For `main`, the build applies authenticated assembly edits in
`qmk-8051-ak820/util/main_8051/*.inc` and replays target-specific transformations
from `ak820_main_layout.py`, `ak820_compact.py`, `ak820_main_asm.py` and
`ak820_frozen_order.py`. The build source is authoritative for their order;
[Build](BUILD.md) summarizes it. These edits are part of the final 8051 image.
Portable C tests cover only behavior represented by their C fixtures. They do
not cover the full target assembly or qualify a linked image.

Read `AGENTS.md` before editing. Update English and Russian documentation when
behavior, commands, formats, sizes, addresses, APIs or limits change. Keep
README and [Status](STATUS.md) current, put future work in [Roadmap](ROADMAP.md),
and regenerate affected machine reports. Keep source, linked application,
release package and installed firmware distinct. Report source, build, host,
CPU and device evidence at their actual level; a pass at one level does not
prove another. Every new feature or profile must pass exact-image stack and
interrupt checks before full regression.

Offline and read-only checks do not authorize device writes. Each hardware
flash needs explicit confirmation. Before commit, an independent reviewer
checks code, documentation and evidence; resolve findings and repeat affected
checks. Preserve bootloader and protected ROM boundaries and private user data.

For licensing, see [LICENSE](../LICENSE) and [QMK LICENSE](../qmk-8051-ak820/LICENSE).
Upstream files retain their original notices.
