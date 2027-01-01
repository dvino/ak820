# AK820 Vial action checks

[Русский текст](#проверка-действий-vial)

The [generator](generate.py) reads the action rules from the settings codec.
It emits [8051 assembly](ak820_vial_actions.asm) for Combo and Tap Dance
outputs and for ten-byte Key Override entries. The [comparison](comparison.json)
starts from `v0.7.0-beta.1` and repeats the [stack and placement experiment](../ak820-stack-layout-20270101/README.md)
before changing either routine. The release build is unchanged.

| Variant | CODE, bytes | Short transfers | Saved vs. control, bytes |
| --- | ---: | ---: | ---: |
| `beta` · 0.7.0-beta.1 | 44,552 | 601 | — |
| `control` · stack and placement | 44,008 | 822 | 0 |
| `matrix` · shared lookup | 43,982 | 812 | 26 |
| `override` · Key Override only | 43,932 | 829 | 76 |
| `ranges` · both routines | 43,882 | 854 | 126 |
| `folded` · reuse the high byte after subtraction | 43,892 | 842 | 116 |
| `unit` · same instructions in a separate module | 43,822 | 912 | 186 |

The 9 × 15 matrix took 34 bytes, the two class lookups took 88 and the
instructions took 111. Reading the tables slowed both checks. In `unit`,
range tests take 122 and 54 bytes. Before placement the two routines saved
96 bytes. Placing the module independently allowed 90 more short calls and
jumps than the control. The linked image has 747 contiguous bytes free in
the main window and 27 in the low window. XRAM usage is 2,943 of 3,008
bytes. The stack bound is 164 of 176 bytes including interrupts.

Omitting one MOV shortened `ranges` by two bytes but cost 12 short
transfers. The resulting `folded` image grew by ten bytes. Its two routines
have the same machine code as `unit`. With the other 59 objects in the
same order as `unit`, the placement model scored 3,540 ways to place the
routines separately. None exceeded 912 short transfers. These were model
predictions, with one linked image for the joint module.

Each linked image runs both 65,536-value checks on the C52 model. Results
must match portable C, the settings codec and beta.1. The replay also
checks all trigger words and option bytes separately, rows crossing a page
boundary, register preservation and stack balance. It selects the smallest
image with a net saving, no higher stack bound and no slower 256-input
batch than the control. Batch timings include the test loop.

For `unit` the complete Key Override replacement sweep took 3,429,433
C52 machine cycles, down from 10,295,708. The Combo and Tap Dance sweep
took 2,668,225, down from 2,735,885. All 24 simulated Vial reads returned
the expected 32 bytes. Fifteen used fewer cycles and nine were unchanged.
All 1,377 key, encoder and RGB/USB timings matched the control. These
measurements do not establish physical keyboard latency.

The selected image passed 36 keyboard and 74 `main` suites. The action
checks covered 681 cases plus 1,470 codes each for Combo and Tap Dance
hold. The storage model accepted seven edits and rejected 78. The replay
writes an image-specific configuration report for the RGB and Combo tests.
The experimental image is not approved for installation.

## Проверка действий Vial

[Генератор](generate.py) берёт правила проверки из модуля настроек и выдаёт
[код на ассемблере 8051](ak820_vial_actions.asm). Первая функция проверяет
результат Combo и Tap Dance, вторая — десятибайтную запись Key Override.
Перед [сравнением](comparison.json) повторяется [оптимизация стека и размещения кода](../ak820-stack-layout-20270101/README.md)
на исходниках `v0.7.0-beta.1`. Контрольный образ занимает 44 008 байт.
В таблице выше указаны размер кода после компоновки, число коротких вызовов
и переходов и выигрыш в байтах относительно контрольного образа.

Матрица 9 × 15 заняла 34 байта, две таблицы для выбора строки и столбца
ещё 88, инструкции — 111. Чтение таблиц замедлило обе проверки.
При проверке диапазонов в отдельном модуле (`unit`) функции заняли 122 и
54 байта. До размещения кода удалось освободить 96 байт. При компоновке
удалось укоротить ещё 90 вызовов и переходов относительно контрольного
образа. В основной области свободно 747 байт подряд, в нижней — 27.
Занято 2 943 из 3 008 байт XRAM. Для стека с учётом прерываний достаточно
164 из 176 байт.

Удаление одной инструкции MOV из варианта `ranges` сэкономило два байта,
но коротких вызовов и переходов стало на 12 меньше. Итоговый образ
`folded` вырос на десять байт. Машинный код обеих функций в нём совпадает
с `unit`. Для раздельного размещения функций модель компоновщика оценила
3 540 вариантов при неизменном порядке остальных 59 модулей. Максимум
составил 912 коротких вызовов и переходов. Для этих расчётов отдельные
образы не собирались.

Для каждого образа на модели C52 перебираются все 65 536 кодов в каждой
из двух проверок. Результаты сверяются с кодом на C, модулем настроек
и beta.1. Отдельно проверяются все коды запуска и значения байта опций
Key Override, записи на границе страниц, сохранность регистров и баланс
стека. Выбирается наименьший образ, в котором удалось сократить код,
сохранить или уменьшить границу стека и не замедлить ни одну группу из
256 значений относительно контрольного образа. В замер входит цикл перебора.

Для `unit` полный перебор замен Key Override занял 3 429 433 машинных
цикла C52 вместо 10 295 708. Для Combo и Tap Dance понадобилось 2 668 225
циклов вместо 2 735 885. Во всех 24 ответах Vial совпали все 32 байта.
В 15 случаях число циклов уменьшилось, в девяти осталось прежним.
Все 1 377 замеров для клавиши, энкодера, подсветки и USB совпали с
контрольными. Задержка на клавиатуре не измерялась.

Выбранный образ прошёл 36 наборов проверок клавиатуры и 74 набора для
профиля `main`. Для действий проверен 681 сценарий. Дополнительно
проверено по 1 470 кодов для Combo и удержания Tap Dance. Модель памяти
приняла семь изменений настроек и отклонила 78. Для тестов RGB и Combo
формируется отчёт о конфигурации с хешами проверяемой сборки.
Экспериментальный образ не предназначен для установки.

## Replay / Повторение

Build [main](../../docs/BUILD.md) and leave its bootstrap and final
directories in place. Install rustc, Cargo and a C compiler. Run the
commands below from the repository root with a new output directory
outside `main`. The first command prints the standalone assembly.
The last writes `comparison.json` and runs the full offline suites on
the selected image. No device is required.

Соберите [main](../../docs/ru/BUILD.md). Оставьте промежуточную и итоговую
сборки на месте. Установите rustc, Cargo и компилятор C. Команды выполняются
из корня проекта. Для результатов нужен новый каталог вне `main`.
Первая команда выводит ассемблерный код. Последняя записывает
`comparison.json` и запускает полный набор проверок выбранного образа.
Клавиатура не требуется. Сборка выпуска не менялась.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
python3 -B audits/ak820-actions-20270101/generate.py
python3 -B audits/ak820-actions-20270101/test_generator.py
python3 -B audits/ak820-actions-20270101/run.py \
  qmk-8051-ak820/.build/local/profiles/main \
  qmk-8051-ak820/.build/local/actions --full
```

The local archive `~/ak820-vial-actions-20270101/offline-evidence.tar.zst`
contains the replay output. The `regression_sha256` paths in
[comparison.json](comparison.json) are relative to `unit/`. The
`measurements` hashes cover `measurements/<variant>/checks.json`.
The archive and its checksums are outside Git.

Результаты прогона сохранены локально в
`~/ak820-vial-actions-20270101/offline-evidence.tar.zst`. Пути в
`regression_sha256` отсчитываются от `unit/`. В `measurements` указаны хеши
файлов `measurements/<вариант>/checks.json`. Архив и его контрольные суммы
в Git не входят.
