Русский перевод: [Планы](ru/ROADMAP.md).

# Roadmap

The current image and its limits are in [Status](STATUS.md).

## Classic Vial

- Follow the [offline settings check](QMK-SETTINGS.md) with a hardware test
  of reading, saving, reset and import in Vial. Compare the values after a
  restart, including Caps Word language and Leader timeout.
- Evaluate configurable hold modes while keeping ordinary key presses fast.

## Hardware

- Check scanning and debounce on the supported board. Verify remapped keys,
  both encoder directions, USB suspend and resume, and 6KRO/NKRO switching.
- Check Direct frame publication, color conversion, the W pulse during GUI
  lock and the priority of active and default layers.
- Test storage behavior on real hardware only with separate authorization,
  a verified recovery session, alternate input and stable power.

## Settings and companion

- Keep live backup, export, restore and update with settings transfer disabled
  until the exact image, getters, failure stops and durable storage are all
  qualified. The beta.7 source uses NVM schema `0x082004` and QMK Settings v4;
  settings from earlier AK820 versions are not migrated.
- Keep the [companion](https://github.com/dvino/ak-configurator) controls tied
  to the exact image and its capability catalog. Test incomplete Direct uploads
  without replacing the active palette.

## Memory

Before adding more controls, recover contiguous CODE space and increase the
stack margin. Recheck interrupt coverage, remapping and nested key actions on
each new linked image. Keep the six layers and 4 KiB macro buffer.
