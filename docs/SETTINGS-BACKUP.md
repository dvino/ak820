Русский перевод: [Сохранение настроек](ru/SETTINGS-BACKUP.md).

# Settings backup and restore

Use [AK Configurator](https://github.com/dvino/ak-configurator/releases/tag/v0.1.0) to save and restore settings for the exact 0.6.0 (beta.7) Main firmware image. The firmware uses NVM schema `0x082004` and settings record v4.

Settings from earlier firmware cannot be transferred. Updating from beta.5 or beta.6 resets assignments, macros and lighting; save anything you need before updating. An installed beta.7 image is already the 0.6.0 firmware.

The Python installer supports installation from OEM firmware and OEM recovery, not live settings backup, restore or transfer.

## OEM recovery data

The initial install saves a full OEM ROM in a personal recovery session. Keep the entire session private and separate from the Python package. A settings backup or Vial layout file is not a substitute for the original OEM recovery data.

See [installation and OEM recovery](INSTALL.md#oem-recovery). Recovery requires a keyboard already in its loader.
