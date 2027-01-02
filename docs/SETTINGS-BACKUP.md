Русский перевод: [Копии и настройки](ru/SETTINGS-BACKUP.md).

# Backups and settings

Installing 0.7.0-beta.2 resets settings, even from beta.1. You can install
or update without saving anything. The keyboard is read again for each
operation. A file saved earlier cannot confirm the current device state.

| What you want to keep | When to save it | How to use it |
| --- | --- | --- |
| Original firmware and factory settings | While the OEM application still runs | Keep a personal copy for [recovery](INSTALL.md#oem-backup-and-recovery) |
| Saved Vial assignments, macros and settings | Before replacing permanent 0.7.0-beta.1 or beta.2 | Use the JSON report to [recreate the setup](CONFIGURATION.md) |
| Direct palette | Before restarting or disconnecting power | Use a compatible application to [read the current palette](DIRECT.md) |

AK Configurator offers to save a copy before installation or a report before
a reset. To do this separately, use `backup-oem` or `settings-report`
in the [manual guide](MANUAL.md). The report includes all six layers,
both encoder directions, Combo, Tap Dance, Key Overrides, Alt Repeat,
saved lighting and QMK settings. It cannot be imported automatically.
The temporary Direct palette and Dynamic Macro recordings are lost when
the keyboard restarts.

Backups and reports can contain the text of macros. Keep them private.
A failed or partial copy cannot be used for recovery.
