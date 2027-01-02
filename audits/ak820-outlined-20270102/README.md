# Sharing 8051 helpers and bit masks

[Русский текст](#общий-код-и-таблицы-масок)

The [comparison](results.json) starts with the [register and XRAM
experiment](../ak820-preserved-20270101/README.md) on the full `main`
profile. The last column is the free space at the end of the main CODE
window. All sizes are in bytes.

| Variant | CODE | ACALL and AJMP | Main free |
| --- | ---: | ---: | ---: |
| `combined` control | 43,647 | 952 | 922 |
| `masks` | 43,623 | 952 | 946 |
| `tails` | 43,624 | 953 | 945 |
| `increments` | 43,635 | 952 | 934 |
| `together` | 43,588 | 953 | 981 |
| `shared` | **43,553** | 943 | **1,016** |

The first three changes are independent. The fourth row after the control
combines them. The last also reuses matching ends of longer helpers.

* [Three eight-byte tables](mask_data.py) match bytes 4 through 11 of the
  19-byte mouse mask table. Their symbols now point there. The [checks](mask_bounds.py)
  cover symbol exports, references, index bounds and branches into the
  readers. Leader uses the checked column in R1 instead of reading it again.
* At [22 sites](tail_calls.py), a jump replaces a call immediately followed
  by RET. The helper returns directly to the caller. The Vial routines
  that address data relative to the program counter are excluded.
* [Six loads](helper_dptr.py) in five helpers set DPTR to the next address.
  INC DPTR saves two bytes each. The [inline check](preimages.py) assembles
  the equivalent edits at all 15 original sites, checks 1,462 ordinary
  calls against the 213 helpers and checks the 22 tail jumps separately.
* [Eight helpers](suffix.py) match complete instruction sequences through
  RET at the ends of other helpers. Reusing these sequences saves 45 bytes.
  The entry at the start of CSEG stays in place.

The [driver](run_helpers.py) evaluated 64,413 placement trials across five
variants. The direct changes saved 103 bytes. Nine fewer short transfers
left a net saving of 94 bytes, or 999 bytes from 0.7.0-beta.1. A second
assembly and link reproduced the selected IHX. This local search does
not establish a global minimum.

All 6,668 predicate probes took the same number of cycles as the control.
The 24 Vial reads saved two to four cycles each. In the C52 comparison
of keys, both encoder directions and RGB/USB traffic, 309 of 1,377 timings
improved and 1,068 stayed the same. All 303 DMA frames matched. The
selected image passed 36 keyboard suites with 450 unit tests and 74
`main` suites.

The low CODE window has 27 bytes free. XRAM usage is 2,943 of 3,008 bytes.
The stack bound is 164 of 176 bytes, including 60 for interrupts. These
checks assume valid accesses, the SDCC bank-0 calling convention, the
checked startup path and the reference interrupt wrappers. The reference
inventory cannot rule out arbitrary addresses synthesized at runtime.
The tests ran on the host and the C52 model. No keyboard was accessed.

## Общий код и таблицы масок

В [сравнении](results.json) используется полный профиль `main` после
[проверки регистров и перестановки данных в XRAM](../ak820-preserved-20270101/README.md).
В таблице выше указаны размер CODE в байтах, число коротких вызовов
и переходов и свободное место в конце основной области кода.

* [Три таблицы по восемь байт](mask_data.py) совпадают с байтами с 4-го
  по 11-й в таблице масок мыши, если считать с нуля. Вместо копий
  используются ссылки на этот участок. [Проверены](mask_bounds.py)
  внешние символы, обращения, границы индексов и переходы внутри кода
  чтения. Leader использует уже проверенный номер столбца из R1.
* В [22 местах](tail_calls.py) вызов с последующим RET заменён переходом.
  Подпрограмма возвращает управление сразу вызывающему коду. Участки Vial
  с адресацией относительно счётчика команд исключены.
* В пяти подпрограммах [шесть загрузок](helper_dptr.py) следующего адреса
  заменены на INC DPTR. Каждая замена освобождает два байта.
  [Проверка](preimages.py) повторяет замены в 15 исходных участках до
  выделения общего кода, сверяет 1 462 вызова с 213 подпрограммами
  и отдельно проверяет 22 перехода.
* [Восемь подпрограмм](suffix.py) целиком совпали с концовками других,
  включая RET. Удаление копий освободило 45 байт. Точка входа в начале
  CSEG осталась на месте.

Вариант `together` объединяет первые три изменения, `shared` — все четыре.
[Поиск](run_helpers.py) проверил 64 413 вариантов размещения для пяти
сборок. Изменения освободили 103 байта. Коротких вызовов и переходов
стало на девять меньше. В итоге удалось сэкономить 94 байта относительно
контрольной сборки и 999 байт относительно 0.7.0-beta.1. Повторная сборка
дала тот же IHX. Локальный поиск не гарантирует минимально возможный размер.

Время 6 668 проверок кодов не изменилось. Все 24 чтения через Vial
стали быстрее на два–четыре машинных цикла. На модели C52 проверялись
клавиши, оба направления энкодера и обмен по USB при работающей подсветке.
В 309 из 1 377 измерений потребовалось меньше циклов, в 1 068 — столько же.
Все 303 кадра DMA совпали. Прошли 36 наборов проверок клавиатуры с 450
модульными тестами и 74 набора для профиля `main`.

В нижней области кода свободно ещё 27 байт. В XRAM занято 2 943 из
3 008 байт. Для стека достаточно 164 из 176 байт, включая 60 байт на
прерывания. Расчёт предполагает корректные обращения к памяти, банк 0
по правилам SDCC, проверенный порядок запуска и эталонные обёртки
прерываний. Проверка ссылок не исключает произвольные адреса, вычисляемые
при выполнении программы. Испытания проведены на компьютере и модели C52.
Клавиатуру не подключали.

## Replay / Повторная проверка

Use the source revision of this experiment, the original `main` build and
the complete `layout` output. The driver checks the entire control record,
including hashes of files containing build paths. A build at another path
can produce the same IHX and different evidence. Restore the original
inputs at their recorded paths for an exact replay. Use a fresh output.

Нужны исходники этого эксперимента, исходная сборка `main` и полный
результат `layout`. Проверяется весь контрольный отчёт, включая хеши
файлов с путями сборки. Другой путь может дать тот же IHX и другие
отчёты. Для точного повтора входные каталоги восстанавливаются по исходным
путям. Выходной каталог должен быть новым.

```sh
export PATH="$PWD/qmk-8051-ak820/.venv/bin:$PATH"
build=qmk-8051-ak820/.build
audit=audits/ak820-outlined-20270102
layout="$build/va-layout-replay-0102"
export AK820_MAIN="$PWD/$build/va-input-0101/profiles/main"
export AK820_OUTLINE_CONTROL="$PWD/$layout/combined"
export PYTHONPATH="$PWD/audits/ak820-preserved-20270101:$PWD/$audit"
python3 -B -m unittest discover -s "$audit"
python3 -B "$audit/run_helpers.py" "$AK820_MAIN" "$layout" "$build/helpers-replay" --full
```

Local evidence in `~/ak820-vial-selection-20270101/` includes
`layout-evidence.tar.zst` and `helpers-evidence.tar.zst`. The latter
contains the five variants, repeated link, inline listings and test logs.

В локальном каталоге `~/ak820-vial-selection-20270101/` сохранены архивы
`layout-evidence.tar.zst` и `helpers-evidence.tar.zst`. Во втором архиве
находятся пять вариантов сборки, повторная компоновка, листинги исходных
участков кода и протоколы проверок.
