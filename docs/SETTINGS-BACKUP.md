Русский перевод: [Сохранение настроек](ru/SETTINGS-BACKUP.md).

# Settings backup and restore

Use a compatible [AK Configurator](https://github.com/dvino/ak-configurator/releases) release with the catalog for this exact 0.7.0-beta.1 image. The NVM schema is `0x082004` and the settings record is v4.

Installation resets assignments, macros and lighting. Settings from 0.6.0 and earlier cannot be transferred. Record the settings you need before installation.

The Python installer supports installation from OEM firmware and OEM recovery, not live settings backup, restore or transfer.

## OEM recovery data

The initial install saves a full OEM ROM in a personal recovery session. Keep the entire session private and separate from the Python package. A settings backup or Vial layout file is not a substitute for the original OEM recovery data.

See [installation and OEM recovery](INSTALL.md#oem-recovery). Recovery requires a keyboard already in its loader.
