Русский перевод: [Сохранение настроек](ru/SETTINGS-BACKUP.md).

# Settings backup and restore

The beta.7 source has one profile, `main`, and targets NVM schema `0x082004`
with a QS v4 record. Live backup, export, restore and update with settings
transfer are disabled. The beta.7 target does not migrate settings from
earlier AK820 versions, including beta.6. There is no backward migration or
cross-version transfer.

If a later version allows transfer, updating will require a fresh settings
backup and exact source and target image checks. After selecting Update,
confirm the displayed image with a new three-second hold of Esc and left
Control. Cancellation is available before erase. A timeout, transport failure
or readback mismatch stops the operation without an automatic retry, restore
or reset.

## OEM recovery data

The initial OEM install reads and saves a fresh full OEM ROM in a personal
installation session before it prepares the candidate image. Keep the complete
session directory private and separate from the Python package. It is the
recovery source for the matching keyboard. Do not use settings export or a
settings backup as a replacement for these OEM files.

See [installation and OEM recovery](INSTALL.md#oem-recovery) for the package
setup, install confirmation, and recovery steps. Recovery requires the
keyboard to already be in its loader and is not guaranteed if the installed
application has failed.

## Exact image identity

Offline settings tools require the exact source and target image identities
and schema04/v4 records. Earlier images are unsupported. This offline check
does not enable live backup, export, restore or update with settings transfer,
even for a matching image.

The catalog in the tagged release lists the image for installation. It does
not authorize settings writes or establish that a restore works on hardware.
