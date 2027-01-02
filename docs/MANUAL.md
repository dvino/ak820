Русский перевод: [Установка вручную](ru/MANUAL.md).

# Installing without AK Configurator

These commands are for the [wired AK820 with the supported PCB](../README.md#hardware-compatibility).
Use one keyboard at a time. Close Vial, AK Configurator and the OEM utility.
Keep another way to type available and use stable USB power.

**Installing or reinstalling Main resets the keymap, macros, lighting and
other settings.** The two save commands below are optional. Neither file is
needed to flash. This beta has only been checked offline.

## Get the files

1. Download the [source ZIP for v0.7.0-beta.2](https://github.com/dvino/ak820/archive/refs/tags/v0.7.0-beta.2.zip)
   and extract it to a writable folder.
2. From the [same release](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.2),
   save `firmware-bundle.zip` and `SHA256SUMS` next to `AK820.cmd` and
   `AK820.sh`. Leave the firmware ZIP intact. The three JSON catalogs are
   for applications and are not needed here.
3. Open a terminal in that folder. Use Python 3.10 or later. The checksum
   command checks the downloaded ZIP. The `verify` command checks the
   firmware, profile and approval against the tagged sources without
   opening USB. Stop if either check fails.

In Windows PowerShell, run

```powershell
$line = @(Get-Content .\SHA256SUMS | Where-Object { $_ -match '^[0-9a-f]{64}  firmware-bundle\.zip$' })
if ($line.Count -ne 1) { throw 'Expected one firmware checksum' }
if ((Get-FileHash .\firmware-bundle.zip -Algorithm SHA256).Hash -ne $line[0].Substring(0, 64)) { throw 'SHA256 mismatch' }
.\AK820.cmd verify --bundle firmware-bundle.zip
```

On Linux, run

```sh
grep -E '^[0-9a-f]{64}  firmware-bundle\.zip$' SHA256SUMS | sha256sum --check -
sh AK820.sh verify --bundle firmware-bundle.zip
```

## Prepare USB access

On Windows x86-64, make sure `python` starts 64-bit CPython 3.10–3.14.
[Prebuilt hidapi 0.15.0 packages](https://pypi.org/project/hidapi/0.15.0/#files)
are available for these versions. Run

```powershell
.\AK820.cmd setup
.\AK820.cmd diagnose
```

On Linux x86-64, install the Python venv module, Python headers, GCC and
the libudev development files. On Debian or Ubuntu these are
`python3-venv`, `python3-dev`, `gcc` and `libudev-dev`. Run

```sh
sh AK820.sh setup
sh AK820.sh udev --install
sh AK820.sh diagnose
```

`setup` installs `hidapi==0.15.0` in `.venv-ak820-installer` and needs
internet access. Linux uses the hidraw backend. The optional `udev --install`
step grants the local desktop user access to the application and loader.
Only this step uses `sudo`. Omit it if both are already accessible.
`diagnose` lists interfaces. It does not open the keyboard or verify its PCB.

## Save a copy if needed

**While the factory firmware is running**, use `backup-oem` to read it twice.
Choose a new, private folder. Keep all three files together. The full ROM
is `before-full-rom.bin` (65,536 bytes), the application is
`restore-native.bin` (51,136 bytes) and `images.json` contains their hashes.

```powershell
.\AK820.cmd backup-oem --output "$HOME\AK820-OEM"
```

```sh
sh AK820.sh backup-oem --output "$HOME/AK820-OEM"
```

**With permanent Vial 0.7.0-beta.1 or beta.2**, use `settings-report`
to save a reference for [recreating the settings](SETTINGS-BACKUP.md).
Choose a new filename. The JSON includes macro contents. Keep it private.

```powershell
.\AK820.cmd settings-report --output "$HOME\AK820-settings.json"
```

```sh
sh AK820.sh settings-report --output "$HOME/AK820-settings.json"
```

Neither command changes the firmware. A failed save ends that command.
Do not rely on partial files. If USB, storage or readback failed, stop and
establish the device state before any further operation.

## Install or update

Use the same command for the first installation, an update from permanent
0.7.0-beta.1 or a reinstall of permanent 0.7.0-beta.2.

```powershell
.\AK820.cmd flash --bundle firmware-bundle.zip
```

```sh
sh AK820.sh flash --bundle firmware-bundle.zip
```

Check the displayed version and ZIP checksum. The permanent application
with factory settings has SHA256
`48771df54503b3611dbea396d5b702b1c03b8a121dab3d8f0d65eae741906759`.
Press Enter without typing anything to cancel at the confirmation prompt.

- **Factory firmware** — type `yes` to authorize the first installation.
  No copy will be saved by `flash`.
- **Vial** — release Esc and left Ctrl, type `Update` and wait for the
  hold prompt. Then hold Esc and left Ctrl together for three seconds.
  This confirms the displayed image. Do not unlock or start the loader
  manually.

The command reads the connected keyboard again and writes only the application
area `0x2800–0xEFBF`. Cancel with Ctrl+C before erase. Once erasing starts,
leave the keyboard connected and wait for the restart. At the typing prompt,
switch to an English layout, type `ak820` on the AK820 and press Enter.
If typing fails, press Enter with another keyboard. Wait for the readback
result before changing any settings.

On an error, stop. Do not repeat the write, reset or restore automatically.
If the program cannot confirm the Vial lock, release both keys and check
the keyboard state. The original loader may still be accessible, but recovery
is not guaranteed.

## Restore a personal factory copy

Use this only if `diagnose` already shows one OEM loader and you have the
complete `backup-oem` folder from this keyboard. The command does not switch
a running application into the loader. Neither a USB port nor a matching
model identifies the original keyboard.

```powershell
.\AK820.cmd recover --session "$HOME\AK820-OEM"
```

```sh
sh AK820.sh recover --session "$HOME/AK820-OEM"
```

Check the recovery path and image checksum before typing `yes`. This erases
the installed application. After restart, complete the typing check and
wait for comparison of all 65,536 bytes. The recovery session and logs
under `host/runs` can include your full ROM. Keep them private.
