Русский перевод: [Интерфейс прошивки для AK Configurator](docs/ru/README.md).

# AK Configurator firmware interface

[AK Configurator](https://github.com/dvino/ak-configurator) is a separate
project. This directory contains firmware catalogs, module descriptions
and the protocol used by the application.

The checked-in catalogs describe Main 0.7.0-beta.2, schema `0x082004`,
QS v4. They do not authorize an installation. For installation, use the
[release files](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.2).
An OEM backup is optional. Installation resets settings without migration.

- [Image identity, actions and saved settings](docs/FIRMWARE-HANDOFF.md)
- [Capability catalog](docs/CAPABILITY-CATALOG.md)
- [Direct and the active layer mask](../docs/DIRECT.md)
- [OS indicator and Caps Word language](docs/OS-INDICATOR-PROTOCOL.md)
- [Installation](../docs/INSTALL.md) and [manual commands](../docs/MANUAL.md)
- [Verification results and hardware limits](../docs/STATUS.md)
