# Selecting Vial action checks by linked size

[Русский текст](#выбор-проверок-vial-по-размеру-образа)

The [generator](choices.py) uses the [same action rules](../ak820-actions-20270101/README.md)
as the earlier `unit` image. It combines four ways to check Combo and Tap
Dance outputs with three ways to check a Key Override row. Each cell below
shows occupied CODE in bytes after linking the full `main` profile. The
control occupies 43,822 bytes. All 12 new links have 919 short calls and
jumps, up from 912.

| Output / Key Override | `stock` | `borrow` | `skip` |
| --- | ---: | ---: | ---: |
| `stock` | 43,815 | 43,815 | 43,819 |
| `carry` | 43,815 | 43,815 | 43,819 |
| `mask` · slower on three codes | 43,814 | 43,814 | 43,818 |
| `bit` | 43,814 | **43,814** | 43,818 |

The [search](search.rs) moves nine of 60 code sections. It tries 12
starting orders and up to four passes per transfer graph. The four graphs
account for 49,284 orders scored in total. This is a local search. Each
candidate gets the best of the orders found for any graph and the control
order. The [linker driver](relax.py) checks the selected instructions,
relocated control flow, stack, startup and interrupts on each actual link.

The [selector](select_actions.py) requires a smaller image, no higher stack
bound and no slowdown in any timed group of 256 inputs, individual
[probe](probes.py) or Vial read. Each image was checked over all 65,536
output codes and all 65,536 replacement codes on the C52 model. Results
had to match the settings codec, portable C and beta.1. Trigger words
and option bytes were checked separately. Batch totals hid a one-cycle
loss in `mask` at 0x7c71 through 0x7c73 with either incoming carry. All
three `mask` combinations were rejected.

Among equal sizes the lower total for 24 Vial reads wins, followed by
the lower total for both sweeps. The [selected assembly](ak820_vial_actions.asm)
uses bit 3 of the reversed low byte to distinguish the last two ranges
on page 0x7c. The Key Override check returns with carry already clear on
rejection. The two routines occupy 121 and 54 bytes. Seven bytes came
from placement and one from the code. A second link reproduced the image
and the measurements. The `skip` version of the row check saves cycles
on valid rows but costs four bytes.

Of 6,668 individual probes, 3,284 were one machine cycle faster and the
rest were unchanged. All 24 reads returned the expected packets, seven
in fewer cycles. All 1,377 key, encoder and RGB/USB timings matched the
control, as did 303 DMA frames. The selected image passed 36 keyboard
suites with 450 unit tests and 74 `main` suites. The action checks covered
681 cases and 1,470 codes each for Combo and Tap Dance hold. The storage
model accepted seven edits and rejected 78.

The main CODE window has 755 contiguous bytes free and the low window
has 27. XRAM usage is 2,943 of 3,008 bytes. The stack bound including
interrupts is 164 of 176 bytes. These are offline results. Physical
keyboard latency was not measured. The release build is unchanged.

## Выбор проверок Vial по размеру образа

[Генератор](choices.py) использует [те же правила](../ak820-actions-20270101/README.md),
что и в предыдущем эксперименте. Для проверки результата Combo и Tap Dance
есть четыре варианта, для записи Key Override — три. В таблице выше указан
размер CODE в байтах после компоновки полного профиля `main`. Контрольный
образ `unit` занимает 43 822 байта. Во всех 12 новых образах удалось
укоротить 919 вызовов и переходов вместо 912.

[Программа поиска](search.rs) меняет порядок девяти из 60 секций кода.
Для каждого из четырёх графов переходов она начинает с 12 вариантов
размещения и делает до четырёх проходов. Всего проверено 49 284 порядка
размещения с учётом всех графов. Поиск локальный, лучшего результата
среди всех возможных перестановок он не гарантирует. Для каждой пары
функций сравниваются исходный порядок и лучшие варианты со всех четырёх
графов. После [компоновки](relax.py) каждого образа проверяются инструкции,
адреса переходов, стек, запуск и прерывания.

[Для отбора](select_actions.py) размер образа должен уменьшиться, а оценка
стека не должна вырасти. Проверяется время каждой группы из 256 значений,
каждого [отдельного замера](probes.py) и каждого чтения Vial. На модели C52
проверены все 65 536 кодов результата и все 65 536 кодов замены. Результаты
совпали с модулем настроек, реализацией на C и beta.1. Отдельно проверены
все коды срабатывания и значения байта настроек. Суммарное время группы
скрывало замедление на один машинный цикл для кодов от 0x7c71 до 0x7c73
при обоих начальных значениях флага переноса. Поэтому все три варианта
с `mask` исключены.

При одинаковом размере сначала сравнивается время 24 чтений Vial, затем
общее время двух полных переборов. В [выбранном варианте](ak820_vial_actions.asm)
последние два диапазона на странице 0x7c различаются по биту 3 разности
между 123 и младшим байтом. При отклонении записи Key Override флаг
переноса уже сброшен. Функции занимают 121 и 54 байта. Новый порядок
секций дал семь байт, изменение кода — ещё один. Повторная компоновка
дала тот же образ и те же результаты замеров. Вариант `skip` проверяет
допустимые записи быстрее, но занимает на четыре байта больше.

Из 6 668 отдельных замеров в 3 284 случаях сэкономлен один машинный цикл,
остальные результаты не изменились. Все 24 чтения Vial вернули ожидаемые
данные, семь из них выполнились быстрее. Совпали все 1 377 замеров для
клавиши, обоих направлений энкодера, подсветки и USB, а также 303 кадра
DMA. Пройдены 36 наборов проверок клавиатуры с 450 модульными тестами
и 74 набора профиля `main`. Проверен 681 сценарий действий и по 1 470
кодов для Combo и удержания Tap Dance. Модель памяти настроек приняла
семь изменений и отклонила 78.

В основной области кода свободно 755 байт подряд, в нижней — 27. Занято
2 943 из 3 008 байт XRAM. Для стека с учётом прерываний достаточно 164
из 176 байт. Задержка на физической клавиатуре не измерялась. Сборка
выпуска не менялась.

## Replay / Повторение

Build [main](../../docs/BUILD.md) and keep its intermediate files. Install
rustc, Cargo and a C compiler. Run from the repository root with a fresh
output directory. The last command writes [selection.json](selection.json)
and runs the full offline suites on the winner.

Соберите [main](../../docs/ru/BUILD.md) и сохраните промежуточные файлы.
Потребуются rustc, Cargo и компилятор C. Команды выполняются из корня
проекта. Каталог для результатов должен быть новым. Последняя команда
записывает [selection.json](selection.json) и полностью проверяет выбранный
образ на компьютере.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
audit=audits/ak820-vial-selection-20270101
build=qmk-8051-ak820/.build/local
python3 -B "$audit/test_selection.py"
python3 -B "$audit/choices.py" bit-borrow | cmp - "$audit/ak820_vial_actions.asm"
python3 -B "$audit/select_actions.py" "$build/profiles/main" "$build/selection" --full
```

The local archive `~/ak820-vial-selection-20270101/selection-evidence.tar.zst`
contains the build and test outputs. Paths in `witnesses` are relative
to the corresponding build directory, those in `regression_sha256` to
`bit-borrow/`. The archive and its checksums are outside Git.

Сборки и результаты проверок сохранены локально в
`~/ak820-vial-selection-20270101/selection-evidence.tar.zst`. Пути в
`witnesses` отсчитываются от каталога соответствующей сборки, в
`regression_sha256` — от `bit-borrow/`. Архив и контрольные суммы в Git
не входят.
