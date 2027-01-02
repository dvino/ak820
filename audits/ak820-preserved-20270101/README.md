# Register saves and XRAM placement

[Русский текст](#сохранение-регистров-и-размещение-данных-в-xram)

The [comparison](results.json) starts with the [selected Vial checks](../ak820-vial-selection-20270101/README.md)
on the full `main` profile. The table shows occupied CODE, the number of short
calls and jumps, and the space left at the end of the main CODE window.

| Variant | CODE, bytes | ACALL and AJMP | Main free, bytes |
| --- | ---: | ---: | ---: |
| `bit-borrow` control | 43,814 | 919 | 755 |
| `xdata` | 43,805 | 922 | 764 |
| `preserved` | 43,655 | 950 | 914 |
| `combined` | **43,647** | 952 | **922** |

## Register saves

The [checker](preserved.py) looks for calls with matching runs of PUSH
and POP in the foreground modules. It follows both sides of branches,
direct calls, shared code and returns in the linked instructions. An
unrecognized instruction, a loop, access to the stack pointer or a
possible change to the register bank disqualifies the call. A move of the
return value before POP is allowed only if it preserves the saved registers.
An entry at the first PUSH moves to the call. Other entries inside the
sequence are rejected. The result must match the reviewed set of 12 sites.

| Caller | Sites | Removed register pairs |
| --- | ---: | ---: |
| `ak820_update_indicators` | 5 | 15 |
| `ak820_tap_dance_valid` | 3 | 6 |
| `process_caps_word` | 2 | 7 |
| `ak820_leader_process` | 1 | 3 |
| `commit_pending` | 1 | 1 |

The 32 pairs cost 128 bytes. Removing them leaves the maximum stack bound
unchanged. The [entry check](entry_guard.py) uses the linked stack and
startup reports. The listings cover every instruction reachable from
`main` and the three interrupt handlers. The 31 reachable instructions
without listings belong to startup. Their bytes, including the relocated
call to the SDCC startup hook, are checked against the image. Four computed
jumps in the listings use the stack analyzer's bounded dispatch patterns.

## XRAM

The [placement search](../ak820-xdata-20270101/placement_scan.py) first
checks 32 swaps of adjacent XSEG declarations. It then tries permutations
of disjoint groups of up to four private variables in source order. Each
group keeps its original span. The [recorded choices](../ak820-xdata-20270101/scan.json)
cover dynamic macros, Key Override and tapping. The [replay](../ak820-xdata-20270101/relocate_xdata.py)
checks all 23 changed DPTR loads and reruns the Rust optimizer. Shorter
loads save 289 bytes instead of 283 before code placement.

The [paired C52 tests](../ak820-xdata-20270101/trace_xdata.py) compare
the values at the old and new addresses and the keyboard reports. They
cover a pending report during macro playback, cancellation, modifier
changes in Key Override, a repeated tap and One Shot timing. They check
both bytes of the timing and keycode fields. The test covers those paths.
It cannot rule out every alias through a computed pointer.

## Linked result

The [driver](run_layout.py) searches code placement again for each variant.
The search scored 37,184 orders across three transfer graphs. In the
combined image the control order allowed 892 short calls and jumps. The
selected order allowed 952, up from 919 in the original control image.
The 167 bytes saved include 128 from register saves, six from shorter
data accesses and 33 from additional short calls and jumps. The search
is local. Reassembling the selected variant reproduced the IHX and C52
measurements.

The selected image and the control took the same number of cycles in
6,668 probes and 512 groups of 256 inputs. All 24 Vial reads returned the
expected packets. The eight Tap Dance reads saved 176 cycles in total.
The other 16 timings were unchanged. Of 1,377 measurements for keys, both
encoder directions and RGB/USB traffic, 306 took fewer cycles and 1,071
were unchanged. All 303 DMA frames matched.

The selected image passed 36 keyboard suites with 450 unit tests and 74
`main` suites. The action tests covered 681 cases and 1,470 codes each for
Combo and Tap Dance hold. The storage model accepted seven edits and
rejected 78.

All images use 2,943 of 3,008 XRAM bytes. The low CODE window has another
27 bytes free. The stack bound is 164 of 176 bytes, including a 60-byte
interrupt bound. This assumes the SDCC bank-0 calling convention, valid
memory accesses, the checked startup path and the reference interrupt
wrappers. The tests used the host and the C52 model. No keyboard was
accessed. The release build and the settings format are unchanged.

The [static scan](scout/census.py) found [27 calls immediately before a
return](scout/opportunities.json), seven places to consider copying a
short routine to the callers' page and eight loads of the next address
into DPTR. These candidates may overlap. The counts do not enter the
linked result.

## Сохранение регистров и размещение данных в XRAM

В [сравнении](results.json) используется полный профиль `main` с
[выбранными проверками Vial](../ak820-vial-selection-20270101/README.md).
В первой таблице указаны размер CODE, число коротких вызовов и переходов
и свободное место в конце основной области кода.

[Программа](preserved.py) ищет вызовы с парными последовательностями
PUSH и POP. По машинному коду она проверяет обе ветви условных переходов,
вложенные вызовы, общие участки кода и возвраты. Неизвестная инструкция,
цикл, обращение к указателю стека или возможная смена банка регистров
исключают вызов из отбора. Пересылка результата перед POP допускается,
если она не меняет сохраняемые регистры. Переход на первую инструкцию
PUSH переносится на вызов. Другие входы внутрь последовательности
запрещены. Найденные места должны совпасть с проверенным списком.

Для 12 вызовов из второй таблицы удалось убрать 32 пары инструкций,
занимавшие 128 байт. Верхняя граница стека осталась прежней.
[Проверка точек входа](entry_guard.py) использует отчёты о стеке и запуске.
В листингах есть все инструкции, достижимые из `main` и трёх обработчиков
прерываний. Вне листингов осталась 31 инструкция запуска. Их байты
проверяются по образу с учётом адреса подпрограммы запуска SDCC.
Для четырёх вычисляемых переходов проверяются допустимые адреса
по тем же правилам, что при оценке стека.

[Программа поиска](../ak820-xdata-20270101/placement_scan.py) сначала
проверяет 32 перестановки соседних переменных в XSEG. Затем она по порядку
перебирает варианты размещения в непересекающихся группах до четырёх
переменных. Каждая группа занимает прежний участок памяти.
[Выбранные перестановки](../ak820-xdata-20270101/scan.json) затрагивают
динамические макросы, Key Override и обработку нажатий.
[При повторной сборке](../ak820-xdata-20270101/relocate_xdata.py)
проверяются 23 изменившиеся загрузки адреса в DPTR. После перестановки
оптимизатор на Rust освобождает 289 байт вместо 283 до размещения кода.

[На модели C52](../ak820-xdata-20270101/trace_xdata.py) сравниваются
значения переменных по старым и новым адресам и отчёты клавиатуры.
Проверены ожидание отправки отчёта при воспроизведении макроса, отмена
воспроизведения, смена модификаторов в Key Override, повторное нажатие
и отсчёт времени One Shot. Для времени и кода клавиши проверяются оба
байта. Эти сценарии не исключают всех возможных обращений к тем же
ячейкам по вычисляемым адресам.

Для каждого варианта [программа](run_layout.py) заново подбирает порядок
секций кода. Для трёх графов переходов проверено 37 184 варианта.
При исходном порядке в совместной сборке удалось укоротить 892 вызова
и перехода, при выбранном — 952. В контрольном образе их было 919.
Всего освободилось 167 байт. Удаление лишних пар PUSH и POP дало 128,
более короткие обращения к данным — шесть, дополнительные короткие
вызовы и переходы — 33. Поиск локальный. Повторная сборка дала тот же образ IHX
и те же результаты замеров на C52.

В 6 668 отдельных замерах и 512 группах по 256 значений время совпало
с контрольным. При всех 24 чтениях Vial получены ожидаемые пакеты.
Восемь чтений Tap Dance заняли суммарно на 176 машинных циклов меньше,
время остальных 16 не изменилось. Из 1 377 замеров для клавиш, обоих
направлений энкодера, подсветки и обмена по USB в 306 случаях число
циклов уменьшилось, в 1 071 осталось прежним. Все 303 кадра DMA совпали.

Прошли 36 наборов проверок клавиатуры с 450 модульными тестами и 74
набора для профиля `main`. Для действий проверен 681 сценарий, а также
по 1 470 кодов для Combo и удержания Tap Dance. Модель хранилища приняла
семь изменений и отклонила 78.

Во всех сборках занято 2 943 из 3 008 байт XRAM. В нижней области кода
свободно ещё 27 байт. Для стека достаточно 164 из 176 байт, включая 60
байт на прерывания. Расчёт предполагает использование банка 0 по правилам
SDCC, корректные обращения к памяти, проверенный порядок запуска и
эталонные обёртки обработчиков прерываний. Проверки выполнены на компьютере
и модели C52. На клавиатуре этот вариант не проверялся. Сборка выпуска
и формат настроек не менялись.

[Поиск по машинному коду](scout/census.py) выявил [27 вызовов перед
возвратом](scout/opportunities.json), семь вариантов размещения копии
короткой подпрограммы на странице вызывающего кода и восемь загрузок
следующего адреса в DPTR. Эти варианты могут пересекаться. В результат
сборки они не входят.

## Replay / Повторение

First [run the selector](../ak820-vial-selection-20270101/README.md)
with `--full`. Keep both input directories. Run the following commands
from the repository root with a new output directory.

Сначала [повторите отбор](../ak820-vial-selection-20270101/README.md)
с параметром `--full`. Сохраните оба входных каталога. Команды выполняются
из корня проекта. Для результатов нужен новый каталог.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
build=qmk-8051-ak820/.build/local
export AK820_MAIN="$PWD/$build/profiles/main"
export AK820_OPT_BINARY="$PWD/$build/selection/cargo/release/ak820-opt"
audit=audits/ak820-preserved-20270101
xdata=audits/ak820-xdata-20270101
python3 -B "$audit/test_preserved.py"
python3 -B "$audit/test_entry_guard.py"
python3 -B "$xdata/test_placement_scan.py"
python3 -B "$xdata/test_relocate_xdata.py"
python3 -B "$audit/run_layout.py" "$AK820_MAIN" "$build/selection" "$build/layout" --full
python3 -B "$audit/scout/census.py" "$build/layout/combined" | cmp - "$audit/scout/opportunities.json"
```

The local archive `~/ak820-vial-selection-20270101/layout-evidence.tar.zst`
contains the build and test outputs. Paths in `witnesses` and `runtime_files`
start at the corresponding build directory, those in `regression_sha256` at
`combined/`. The control and its reports are in `selection-evidence.tar.zst`.

Сборки и результаты проверок сохранены локально в
`~/ak820-vial-selection-20270101/layout-evidence.tar.zst`. Пути в `witnesses`
и `runtime_files` отсчитываются от каталога соответствующей сборки,
в `regression_sha256` — от `combined/`. Контрольный образ и его отчёты
находятся в `selection-evidence.tar.zst`.
