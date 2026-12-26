Русский перевод: [Планы](ru/ROADMAP.md).

# Roadmap

The current image and its limits are in [Status](STATUS.md).

## Standard Vial after the latency work

- Compare setting IDs, widths, units, defaults and ranges against the
  standard Vial GUI and Vial QMK. Keep standard meanings for all shared IDs.
- Resolve the conflict between Permissive Hold and Caps Word language at
  ID 22. Check the Leader timeout at ID 23 and keep board-specific controls
  separate from standard fields.
- Exercise discovery, reading, saving the whole form, reset and layout import
  with the standard client in an offline model. Changing one setting must
  preserve the others. Recheck both encoder directions and feature limits.
  Record the client versions tested and any unsupported fields.

## Hardware

- Check scanning and debounce on the supported board. Verify remapped keys,
  both encoder directions, USB suspend and resume, and 6KRO/NKRO switching.
- Check Direct frame publication, color conversion, the W pulse during GUI
  lock and the priority of active and default layers.
- Test storage behavior on real hardware only with separate authorization,
  a verified recovery session, alternate input and stable power.

## Settings and companion

- Verify version 3 snapshots against settings getters, including Leader timeout,
  before enabling backup or export. Check failure stops and durable storage
  separately before enabling restore or transfer.
- Keep the [companion](https://github.com/dvino/ak-configurator) controls tied
  to the exact image and its capability catalog. Test incomplete Direct uploads
  without replacing the active palette.

## Memory

Before adding more controls, recover contiguous CODE space and increase the
stack margin. Recheck interrupt coverage, remapping and nested key actions on
each new linked image. Keep the six layers and 8 KiB macro buffer.
