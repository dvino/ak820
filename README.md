Русский перевод: [README на русском](docs/ru/README.md).

# QMK and Vial for AJAZZ AK820

![AJAZZ AK820 QMK / Vial firmware banner](docs/images/banner.webp)

This project brings QMK and Vial to the **wired AJAZZ AK820 with a VS11K28A / CH555-like 8051 controller**, USB `320F:505B`. AK820 V2, Pro and Max use different hardware and are not supported.

Set up keys, layers, the encoder and macros in Vial. After that, the keyboard works without a desktop app running in the background. The port keeps the keyboard's original loader and stores settings in the keyboard.

## Hardware Compatibility

| Model | Microcontroller | Support |
| --- | --- | --- |
| AJAZZ AK820 (wired) | VS11K28A | Supported |
| AJAZZ AK820 V2 | Different platform | No |
| AJAZZ AK820 Pro | Different platform | No |
| AJAZZ AK820 Max | Different platform | No |

USB ID `320F:505B` and the AK820 name alone cannot confirm compatibility. Check the controller and PCB revision against the photos below before installing firmware.

Keep the original recovery files and read [stock firmware recovery](docs/INSTALL.md#oem-recovery).

<a href="docs/images/pcb-markings.webp"><img src="docs/images/pcb-markings.webp" alt="PCB markings: SG-8976 VS11K28A RGB, Ver:01" width="320"></a>

<details>
<summary>PCB and controller photos</summary>

![PCB](docs/images/pcb.webp)

![VS11K28A](docs/images/controller.webp)

</details>

## Features

The beta.7 configuration has one [main profile](docs/profiles/main.md) with
all 17 modules. Tap Dance, Mouse Keys, NKRO and GUI lock can be used with Key
Overrides, Auto Shift, Leader and VialRGB Direct in the same image.

Auto Shift starts disabled. Use `AS_ON` to enable it until restart or save
your preference in Vial. The default hold interval is 175 ms.

Classic Vial provides 26 standard [QMK Settings](docs/QMK-SETTINGS.md)
selectors. Four private AK820 settings control Caps Word language, Leader
timeout, the saved default layer and One Shot enable. They are outside the
classic QMK Settings form.

- Set up six layers and assign both directions of the encoder on each layer.
- Use eight Combos of two to four keys, eight Tap Dance entries and eight Key Overrides.
  Mod-Tap, Layer-Tap and Space Cadet distinguish a tap from a hold.
- Save 16 Vial macros in a 4 KiB buffer. Use Leader to call a macro, or
  assign a macro to a tap and a layer to a hold. Two Dynamic Macros can
  record temporary sequences without a computer.
- Switch between 6KRO and NKRO, lock GUI, swap Ctrl and GUI, or select Mac
  or PC mode. Mouse Keys move the pointer and scroll.
- Use Caps Word, One Shot, Repeat, Alt Repeat, Grave Escape and Tri Layer.
  [QMK Settings](docs/QMK-SETTINGS.md) lists the adjustable timings.
- Choose built-in effects or set all 82 colors with
  [VialRGB Direct](docs/DIRECT.md). Direct colors are kept in RAM.

The [feature catalog](docs/FEATURES.md) lists the limits of each function.
The [indicator guide](docs/INDICATORS.md) explains the C, W and OS lights.

## Disclaimer

The source code, firmware and tools are provided **“as is”, without warranties**
of any kind. Use, modification, flashing and recovery are performed at the
user's own risk. The user is responsible for checking hardware compatibility,
keeping backups and any resulting damage, an unusable device or loss of data.

To the extent permitted by applicable law, the authors and contributors are
not liable for damage or losses caused by using or being unable to use this
project. See sections 15–17 of the [LICENSE](https://github.com/dvino/ak820/blob/main/LICENSE).

## Get started

Check the hardware photos above. An incompatible image can leave the keyboard
unusable. Keep the original OEM recovery files.

Once published, download the Windows or Linux x86_64 package and its checksum from
[beta.7](https://github.com/dvino/ak820/releases/tag/v0.6.0-beta.7).
For a build from a branch, use the
[GitHub Actions instructions](docs/INSTALL.md#branch-builds-in-github-actions).
Follow the [installation guide](docs/INSTALL.md) to verify and extract the
archive. Earlier settings images are unsupported. Read the
[settings limits](docs/SETTINGS-BACKUP.md) before planning an update.

See [Configuration](docs/CONFIGURATION.md) to remap the keys and encoder.
[Status](docs/STATUS.md) records the measurements and remaining hardware checks.

## Documentation and contributions

[Documentation](https://github.com/dvino/ak820/blob/main/docs/INDEX.md) ·
[Build](https://github.com/dvino/ak820/blob/main/docs/BUILD.md) ·
[Testing](https://github.com/dvino/ak820/blob/main/docs/TESTING.md) ·
[Source audit and plan](https://github.com/dvino/ak820/blob/main/docs/MAXIMUM-FUNCTIONALITY-PLAN.md) ·
[Compression results](https://github.com/dvino/ak820/blob/main/docs/MAXIMUM-FUNCTIONALITY-STATUS.md) ·
[Contributing](https://github.com/dvino/ak820/blob/main/CONTRIBUTING.md)

The companion application is developed separately in
[AK Configurator](https://github.com/dvino/ak-configurator).
English documentation is authoritative. Original project code and
contributions are GPL-3.0-only. Third-party components retain their own
licenses. See [licensing](https://github.com/dvino/ak820/blob/main/docs/LICENSING.md)
and [LICENSE](https://github.com/dvino/ak820/blob/main/LICENSE).
