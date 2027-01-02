Русский перевод: [Установка](ru/INSTALL.md).

# Installation

This beta is for the **wired AJAZZ AK820** with a VS11K28A controller
and the `SG-8976 VS11K28A RGB, Ver:01` PCB. Compare your board with the
[photos](../README.md#hardware-compatibility). The USB ID `320F:505B`
alone is insufficient. AK820 V2, Pro and Max use different hardware.

**Installation resets all settings**, including macros and lighting.
Keep another way to type available and use stable USB power. Connect
one AK820 and close other keyboard utilities. This firmware has only
been tested offline.

## AK Configurator

Choose an [AK Configurator release](https://github.com/dvino/ak-configurator/releases)
that lists firmware `0.7.0-beta.2`. It includes the Main image with all
17 modules. There is no need to download the firmware separately.

- **First installation** — select the factory keyboard and choose
  **Install firmware**. Choose **Save original firmware as…** to keep
  a personal copy, or **Continue without a copy**. Check the image
  and choose **Install and reset settings**. Factory firmware has no
  Vial unlock.
- **Update** — select **Update firmware** on a recognized Vial keyboard.
  **Save settings as…** creates a [report for manual setup](SETTINGS-BACKUP.md).
  You can skip it. Release Esc and left Ctrl. After choosing Update,
  follow the prompt and hold both keys together for three seconds
  to confirm the displayed image.

Cancel before erase if the target or checksum differs. Once erasing starts,
keep the keyboard connected until the application reports the result.
On failure, stop and check the device state. Do not retry automatically.
After a successful installation, [set up the keyboard](CONFIGURATION.md).

## OEM backup and recovery

A saved factory image is optional for both installation and updates.
To return to the original firmware, keep a complete copy from your own
keyboard. Store it privately and label it. The model, USB port and common
loader checksum cannot identify which keyboard a copy came from.
Recovery depends on access to a working loader and is not guaranteed.

## Without AK Configurator

The [manual guide](MANUAL.md) covers the tagged sources, download and
checksum checks, Python setup, optional backup, flashing and recovery on
Windows and Linux x86-64. The [firmware release](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.2)
contains `firmware-bundle.zip`, `SHA256SUMS` and three JSON catalogs for
applications. There are no separate installers.
