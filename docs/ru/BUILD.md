English source of truth: [Build](../BUILD.md).

# Сборка прошивки

Сборка выполняется в Linux x86-64 или Ubuntu WSL с Python 3.11+, Make и GCC.
SDCC 4.6 и LUFA — закреплённые зависимости, устанавливаемые вне Git. Из корня
репозитория установите их и создайте окружение QMK.

```sh
python3 tools/install_sdcc46_toolchain.py
python3 tools/install_lufa_dependency.py --fetch
python3 -m venv qmk-8051-ak820/.venv
qmk-8051-ak820/.venv/bin/python -m pip install -r qmk-8051-ak820/requirements-ak820-build.txt
```

Для сборки нужны новые каталоги. Скрипт собирает вспомогательный образ,
проверяет обработчики прерываний и использует результаты при сборке и
проверке основного образа. Готовые файлы находятся в
`qmk-8051-ak820/.build/local/profiles/main/`.

```sh
python3 tools/build_ci_profiles.py --profile main \
  --toolchain toolchains/sdcc-4.6.0 \
  --qmk-bin qmk-8051-ak820/.venv/bin/qmk \
  --python qmk-8051-ak820/.venv/bin/python \
  --bootstrap-root qmk-8051-ak820/.build/local/bootstrap \
  --builds-root qmk-8051-ak820/.build/local/profiles \
  --report qmk-8051-ak820/.build/local/ci-builds.json
```

`main` — единственный профиль выпуска, в котором доступны все 17 выбираемых
модулей. Другие составы остаются для сравнений при разработке и не
квалифицируют образ для выпуска. См. [Профили сборки](BUILD-PROFILES.md).

Для каждой попытки используйте новый каталог сборки. В отчёте указаны
компилятор и исходные входы, команды, размещение памяти, связанные артефакты и
`hardware_validated: false`. Проверяйте занятый объём памяти по отчёту. IHX
содержит связанное приложение. Полный образ создаётся при одобренной упаковке.
Упаковка и допуск к выпуску — отдельные этапы CI. Измерения и состояние
доказательств приведены в
[описании CI и выпусков](CI.md) и [статусе](STATUS.md).

Контракт настроек действует для точного текущего образа. Совпадение схемы или
имени профиля само по себе не подтверждает совместимость настроек. Каталог
установщика должен закреплять идентификатор образа и разрешённые переходы.

Не запускайте сборки одновременно в одном дереве исходников. Make использует
общие генерируемые файлы. Локальная сборка или квалификация не подтверждает
физическую работу клавиатуры и не разрешает запись в устройство.

Для проверки размещения XRAM после обычной сборки выполните следующую
команду из корня проекта. Она повторяет компоновку без совмещения переменных
во временном каталоге и сверяет адреса, переходы и контрольные суммы.
Промежуточный образ использует виртуальные адреса и не запускается.

```sh
python3 -B audits/beta0701-20270101/replay.py qmk-8051-ak820/.build/local/profiles/main
```

## Исходники для экспериментов

Дальше описаны исследования на базе версии 0.6.0 (`4a8f0604`). Для их
повторения возьмите отдельную копию этих исходников, добавьте из текущей
версии каталоги `tools/ak820-opt`, `tools/ak820-sdcc` и `audits/ak820-*-20270101`.
Выполните начальные шаги сборки в этой копии. Для сборки 0.7.0-beta.1
достаточно раздела выше.

## Проверка оптимизатора 8051

После сборки `main` можно отдельно проверить [оптимизатор на Rust](OPTIMIZATION-RESEARCH.md).
Понадобятся Cargo и rustc. Проверено с Rust 1.99.1. Установочные пакеты не создаются.
Выполните из корня проекта в окружении сборки QMK.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
base=qmk-8051-ak820/.build/local/profiles/main
out=qmk-8051-ak820/.build/local/opt
python3 -B tools/ak820-opt/experiment.py "$base" "$out" &&
python3 -B tools/ak820-opt/compare.py "$base" "$out"
```

Для каждого запуска выбирайте новый каталог `out`. Первый скрипт собирает
оптимизатор без сети, повторно компонует прошивку и проверяет стек и прерывания.
Во втором скрипте выполняются тесты и сравнивается время ввода в модели.
Проверьте `passed` в `safety.json` и `profile-tests/results.json`.

## Проверка патча SDCC

Нужны окружение сборки выше, Cargo, Bash, G++, Flex, Bison, Gawk,
`patch`, `bzip2` и заголовки Boost и GMP. Скачайте `sdcc-src-4.6.0.tar.bz2`
из [каталога SDCC 4.6.0](https://sourceforge.net/projects/sdcc/files/sdcc/4.6.0/).
Скрипт проверяет SHA-256 архива и собирает два компилятора MCS51 в отдельном
каталоге. Ассемблер, компоновщик, библиотеки и симулятор берутся из штатного
комплекта. Для каждого запуска нужны новые каталоги `cc` и `out` без пробелов.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
cc="$HOME/ak820-sdcc-test"
out=qmk-8051-ak820/.build/sdcc-test
bash tools/ak820-sdcc/build.sh "$HOME/Downloads/sdcc-src-4.6.0.tar.bz2" "$cc" &&
python3 -B tools/ak820-sdcc/probe.py "$cc" &&
bash tools/ak820-sdcc/regress.sh "$cc" &&
python3 -B tools/ak820-sdcc/groups.py "$cc" > "$cc/groups.json" &&
python3 -B tools/ak820-sdcc/layout.py "$cc" > "$cc/layout.json" &&
python3 -B tools/ak820-sdcc/measure.py "$cc" "$out" &&
python3 -B tools/ak820-opt/compare.py "$out/stock/rust" "$out/patched/rust"
```

После проверки генератора кода на отдельных примерах и тестах SDCC
собирается профиль `main`. У каждого компилятора своя предварительная
сборка для анализа прерываний. Для обоих образов после оптимизации на Rust
проверяются запуск, стек и прерывания. Результаты сравнения записываются
в `$out/patched/rust/profile-tests/results.json`. [Эксперимент](OPTIMIZATION-RESEARCH.md)
не меняет штатный компилятор и не создаёт пакет для установки.

## Проверка распределителя регистров

Используйте исходный архив SDCC и окружение из предыдущего раздела.
Потребуются новые каталоги `cc` и `out`. Сначала собираются исходный
компилятор и версия с изменённым генератором кода. Затем к изменённому
генератору добавляется патч распределителя регистров и правило для результата `OR`. Оба патча применяются
только в каталоге `cc`.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
cc="$HOME/ak820-sdcc-allocator"
out=qmk-8051-ak820/.build/allocator-test
bash tools/ak820-sdcc/build.sh "$HOME/Downloads/sdcc-src-4.6.0.tar.bz2" "$cc" &&
bash tools/ak820-sdcc/allocator.sh "$cc" &&
python3 -B tools/ak820-sdcc/probe.py "$cc" --allocator > "$cc/probe.json" &&
bash tools/ak820-sdcc/regress.sh "$cc" --allocator &&
python3 -B tools/ak820-sdcc/groups.py "$cc" --allocator > "$cc/groups.json" &&
python3 -B tools/ak820-sdcc/measure.py "$cc" "$out/base" &&
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$out/base/patched/rust" "$out/trial" &&
python3 -B tools/ak820-sdcc/slots.py "$out/base/patched/rust" "$out/trial/rust" > "$cc/slots.json" &&
python3 -B tools/ak820-opt/compare.py "$out/base/patched/rust" "$out/trial/rust" &&
audit=audits/ak820-ralloc-20270101 &&
python3 -B "$audit/rgb_usb.py" "$out/base/patched/rust" "$out/trial/rust" "$cc/mixed" &&
python3 -B "$audit/backlog.py" "$out/base/patched/rust" "$out/trial/rust" "$cc/repeat" &&
python3 -B qmk-8051-ak820/tests/ak820_rgb/run.py --output "$cc/host-rgb.json" &&
python3 -B qmk-8051-ak820/tests/ak820_usb/run.py --os-indicators --mac-pc --gui-lock
```

За основу берётся проверенный образ на 43 451 байт CODE. В обоих случаях
после компиляции применяется один и тот же оптимизатор на Rust. Перед сборкой
прошивки `allocator.py` повторно проверяет передачу аргументов и расширение
знаковых значений. Проверьте поле `passed` в файлах `safety.json` и
`profile-tests/results.json` в каталоге `$out/trial/rust`.
В `$cc/mixed/rgb-usb.json` записаны замеры ввода, подсветки и USB.
В `$cc/repeat/backlog.json` видна потеря промежуточного отпускания при
долгой задержке чтения USB. Для этой проверки ожидается одинаковое
поведение обеих сборок. Все проверки выполняются без устройства.

## Проверка ассемблерных изменений

Используйте отдельную копию исходников с экспериментальными инструментами
и отчётами. Сначала выполните проверку распределителя из предыдущего раздела.
Сохраните значения переменных. Временные патчи меняют исходники прошивки
и проверку вызовов общих процедур. Каждая проверка принимает только свой
список из 29 переходов и сверяет их байты после компоновки. Последние
команды отменяют патчи. При ошибке сохраните логи и удалите тестовую копию.

```sh
set -eu
n=audits/ak820-asm-20270101
audit=audits/ak820-ralloc-20270101
base="$out/base/patched/rust"
ref="$out/trial/rust"
asm="$out/asm/rust"
tails="$out/tails/rust"
fixed="$out/copy-fixed/rust"
final="$out/final/rust"
python3 -B "$n/survey.py" "$ref" > "$cc/allocator-survey.json"
git apply "$n/foreground.patch"
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$base" "$out/asm"
python3 -B "$n/survey.py" "$asm" > "$cc/asm-survey.json"
python3 -B tools/ak820-opt/compare.py "$base" "$asm"
python3 -B "$n/tails.py" "$asm" "$tails"
git apply "$n/tail-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$tails"
python3 -B "$n/ledger.py" "$base" "$tails" "$cc/ledger.json"
git apply -R "$n/tail-check.patch"
git apply "$n/light.patch" "$n/copy.patch"
python3 -B tools/ak820-sdcc/allocator.py "$cc/allocator" "$base" "$out/copy"
python3 -B "$n/compact.py" "$base" "$tails" "$out/copy/rust" "$fixed" --final
git apply "$n/last-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$fixed"
git apply -R "$n/last-check.patch"
python3 -B "$n/saves.py" "$base" "$fixed" "$cc/saves.json"
python3 -B "$n/trim.py" "$base" "$tails" "$out/copy/rust" "$fixed" "$final"
python3 -B "$n/reads.py" "$base" "$fixed" "$final" "$cc/reads"
git apply "$n/save-check.patch"
python3 -B tools/ak820-opt/compare.py "$base" "$final"
python3 -B "$n/ledger.py" "$base" "$final" "$cc/final-ledger.json"
python3 -B "$n/helpers.py" "$base" "$final" "$cc/helper-tests"
python3 -B "$n/paths.py" "$base" "$ref" "$final" "$cc/paths"
python3 -B "$n/linked-angle.py" "$base" "$tails" "$final" "$cc/pulse"
python3 -B "$audit/rgb_usb.py" "$base" "$final" "$cc/final-mixed"
python3 -B "$audit/backlog.py" "$base" "$final" "$cc/final-repeat"
python3 -B qmk-8051-ak820/tests/ak820_rgb/run.py --output "$cc/final-rgb.json"
python3 -B qmk-8051-ak820/tests/ak820_usb/run.py --os-indicators --mac-pc --gui-lock
git apply -R "$n/save-check.patch" "$n/copy.patch" "$n/light.patch"
git apply -R "$n/foreground.patch"
```

Сборки с сокращённым драйвером рассчитаны только на конкретные образы
`main` из [отчёта](../../audits/ak820-asm-20270101/summary.json).
После компоновки `compact.py` сверяет обращения к драйверу, подключённые
объекты библиотек и хеш образа. Отдельно применять изменения драйвера
и удаления неиспользуемого кода нельзя. Для промежуточного образа на
43 063 байта пропустите `copy.patch` и `--final`, замените `last-check.patch`
на `tight-check.patch` и выберите новые каталоги для результатов. После
сравнения `$fixed` остановитесь и отмените применённые патчи.

## Проверка журнала и заводской раскладки

После проверки ассемблерных изменений сохраните каталоги компилятора
и обеих контрольных сборок. Выполните команды из корня той же тестовой
копии после отмены предыдущих патчей. Нужна утилита `patch`.
Сценарий меняет исходники в этой копии и оставляет их для проверки.

```sh
set -eu
next=audits/ak820-next-20270101
compiler=$(realpath "$cc/allocator")
generator=$(realpath "$base")
parent=$(realpath "$final")
bash "$next/replay.sh" "$compiler" "$generator" "$parent"
bash "$next/qualify.sh" "$generator" "$parent"
```

Сборка и отчёты находятся в `qmk-8051-ak820/.build/next04/`.
Сценарий сверяет хеш IHX, запуск, стек и прерывания до запуска регрессий.
Файл `delta.json` содержит сравнение с образом на 42 980 байт.
Проверка числа операций записи запускается на отдельной копии теста
контроллера. Устройство не требуется.

## Проверка действий Vial

Сохраните пути к компилятору и контрольным сборкам из предыдущего шага.
До смены каталога определите абсолютный путь к образу на 42 705 байт.
Укажите в `fresh_copy` корень новой тестовой копии проекта с теми же
зависимостями и исходными файлами QMK и тестов. Сценарий применит в ней
все три набора патчей и оставит исходники и отчёты для проверки.
Клавиатура не нужна.

```sh
set -eu
control=$(realpath qmk-8051-ak820/.build/next04/output/rust)
cd "$fresh_copy"
plus=audits/ak820-vialplus-20270101
bash "$plus/replay.sh" "$compiler" "$generator" "$control"
bash "$plus/qualify.sh" "$generator" "$control"
```

В каталоге `qmk-8051-ak820/.build/plus07/` образ находится в `output/rust/`,
а сравнение двух экспериментов — в `delta.json`.
[Результаты](OPTIMIZATION-RESEARCH.md#действия-vial-и-запись-макросов)
относятся только к этому экспериментальному образу main. Каталог выпуска
и установщик по-прежнему рассчитаны на прежний набор действий.

## Размещение в XRAM

Сохраните сборку Vial с предыдущего шага целиком, включая
`plus07/final/parameter-spills-context.json`. В `fresh_copy` укажите другую
временную копию проекта с теми же зависимостями и исходниками QMK без
изменений. В `generator` оставьте абсолютный путь к контрольной сборке
на 43 451 байт. Выполните команды из корня проекта со сборкой Vial.

```sh
set -eu
vial_parent=$(realpath qmk-8051-ak820/.build/plus07/output/rust)
cd "$fresh_copy"
ram=audits/ak820-xram-20270101
bash "$ram/replay.sh" "$generator" "$vial_parent"
bash "$ram/qualify.sh" "$generator" "$vial_parent"
```

Первый сценарий применяет патчи эксперимента, использует ассемблерный код
сборки Vial и через `link.py` проверяет время жизни каждого байта.
После каждой компоновки проверяются запуск, стек и прерывания.
В каталоге `qmk-8051-ak820/.build/ram09/` карта памяти находится в
`output/rust/allocation.json`, итоговая прошивка — в `placed/rust/`,
а [результаты проверки адресов](OPTIMIZATION-RESEARCH.md#размещение-в-xram) —
в `audit.json`. Второй сценарий запускает офлайн-проверки и записывает
сравнение времени выполнения в `delta.json`.

## Новые действия Vial

Начните в корне проекта после проверки XRAM. Сохраните абсолютные пути
в `generator` и `vial_parent`. Укажите в `fresh_copy` путь к ещё одной
временной копии проекта с исходным кодом QMK без изменений, инструментами
проекта и каталогами предыдущих экспериментов. Нужны GNU patch и те же
зависимости для работы офлайн.

```sh
set -eu
ram_parent=$(realpath qmk-8051-ak820/.build/ram09/placed/rust)
cd "$fresh_copy"
more=audits/ak820-vialmore-20270101
build=qmk-8051-ak820/.build/more01
bash "$more/replay.sh" "$generator" "$vial_parent"
bash "$more/qualify.sh" "$generator" "$ram_parent"
python3 -B "$more/sweep.py" "$generator" "$(realpath "$build/placed/rust")" "$build/sweep" --jobs 6
```

Первый сценарий сверяет исходный ассемблерный код, добавляет обработку
новых действий и повторяет размещение в XRAM. После каждой компоновки
проверяются запуск, стек и прерывания. Второй сценарий сравнивает
прошивку с результатом предыдущего эксперимента. Последняя команда
проверяет каждое новое сочетание модификаторов и системных клавиш,
мультимедиа или мыши через Combo и Tap Dance. См. [результаты](OPTIMIZATION-RESEARCH.md#новые-действия-vial).
Чтобы сравнить две чистые копии после первого сценария, передайте
абсолютные пути к их корневым каталогам и путь для отчёта командой
`python3 -B "$more/reproduce.py" "$first_root" "$second_root" "$report"`.

## Опубликованные исходники

Для опубликованного выпуска используйте чистую копию его точного тега и
инструкции из этого тега. Не смешивайте одобренный пакет с исходниками или
файлами установщика другого commit. Одна сборка исходников не создаёт одобренный
пакет выпуска.
