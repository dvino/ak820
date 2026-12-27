# AK820 v0.6.0-beta.7

## English

- Vial 0.7.5 now shows 44 controls for 26 standard QMK settings. Adjust how
  Mod-Tap and Layer-Tap respond to overlapping presses and rapid repeats.
  Tap-Hold can buffer 16 events while a key is undecided.
  Space Cadet keys send a bracket on tap and act as modifiers on hold.
- Toggle a layer with repeated taps (`TT`), lock the highest active layer
  (`LLCK`) or save the default layer (`PDF`). One Shot can apply a layer
  or modifiers to the next key.
- Combos accept two to four keys. Set up eight custom Alt Repeat rules.
  Both encoder directions support Tap Dance and Key Overrides.
- Adjust mouse acceleration in Vial. Combo and Tap Dance can trigger Mouse Keys.
  When several keys hold the same mouse action, it stays active until the last
  one is released.
- Fixed a stuck Key Override after a failed lighting settings save.

The 16 saved macros now share **4 KiB instead of 8 KiB**. Settings from
earlier images cannot be transferred. Installation from stock firmware is
supported. Update with settings transfer is unavailable.

## Русский

- В Vial 0.7.5 доступны 44 элемента управления для 26 стандартных настроек
  QMK. Можно настроить поведение Mod-Tap и Layer-Tap при перекрытии и быстром
  повторе нажатий. Пока Tap-Hold выбирает между нажатием и удержанием,
  в очереди сохраняется до 16 событий. Клавиши Space Cadet при коротком нажатии вводят скобку,
  при удержании работают как модификаторы.
- Несколько нажатий переключают слой (`TT`). Можно зафиксировать верхний
  активный слой (`LLCK`) или сохранить основной слой (`PDF`). One Shot
  применяет слой или модификаторы к следующей клавише.
- В Combo можно объединить от двух до четырёх клавиш. Для Alt Repeat доступны
  восемь своих правил. Оба направления вращения энкодера поддерживают Tap Dance
  и Key Overrides.
- В Vial настраивается ускорение мыши. Действия Mouse Keys можно назначать
  на Combo и Tap Dance. Если одно действие назначено на несколько клавиш,
  оно продолжается до отпускания последней из них.
- Исправлено залипание подменённой клавиши при ошибке сохранения подсветки.

Общий объём памяти для 16 макросов уменьшился **с 8 до 4 КиБ**. Доступна
установка со штатной микропрограммы. Обновление с переносом настроек
из прежних версий недоступно.
