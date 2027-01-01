# AK820 stack and code placement

The [offline results](results.json) start from [0.7.0-beta.1](../../docs/STATUS.md).
The Rust optimizer and short transfers saved 471 bytes. At four calls the
code restored registers and then overwrote them with another restore before
use. Removing ten inner PUSH/POP pairs saved 40 bytes. Repeating placement
allowed 33 more short transfers. The linked image uses 44,008 bytes of CODE.
The stack bound fell from 170 to 164 of 176 bytes. XRAM usage stayed at 2,943 bytes.

Build [main](../../docs/BUILD.md) with the firmware sources from `v0.7.0-beta.1`
(`167a845a36d6`). Keep the bootstrap and final build directories in place.
Install Cargo and rustc. From the project root run the command below to
reproduce both links and the stack and interrupt checks. The release build is
unchanged. No physical keyboard was tested.

The C52 measurements and feature tests ran separately. The `evidence` field
in [results.json](results.json) identifies the local archive on the build
host. The paths in `checksums.reports` are relative to its `dead/` directory.
The archive is outside Git.

## Стек и размещение кода

В [опыте с версией 0.7.0-beta.1](results.json) оптимизатор на Rust и короткие
переходы сэкономили 471 байт. После четырёх вызовов код восстанавливал регистры
из стека дважды подряд. Удаление десяти лишних пар PUSH/POP дало 40 байт.
После повторной компоновки удалось укоротить ещё 33 перехода. Код занял
44 008 байт. Верхняя граница стека снизилась со 170 до 164 байт из 176.
Расход XRAM остался прежним, 2 943 байта.

Соберите [main](../../docs/ru/BUILD.md) из исходников прошивки `v0.7.0-beta.1`
(`167a845a36d6`). Оставьте каталоги промежуточной (`bootstrap`) и итоговой
сборок на месте. Установите Cargo и rustc. Команда из корня проекта повторяет
обе компоновки и проверки стека и прерываний. Сборка выпуска не менялась.
На клавиатуре проверок не было.

Замеры на модели C52 и проверки функций выполнялись отдельно. В поле
`evidence` файла [results.json](results.json) указан локальный архив
на машине сборки. Пути в `checksums.reports` отсчитываются от каталога
`dead/` в архиве. В Git архив не входит.

```sh
python3 -B audits/ak820-stack-layout-20270101/replay.py qmk-8051-ak820/.build/local/profiles/main
```
