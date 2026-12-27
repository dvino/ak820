# AK820 v0.6.0-beta.6

## English

One `main` profile combines all 17 modules. Tap Dance, Mouse Keys, NKRO,
GUI lock, Mac/PC mode, Ctrl/GUI swap, Space Cadet and Grave Escape can now
be used alongside Key Overrides, Auto Shift, Leader, both kinds of macros
and VialRGB Direct.

Auto Shift starts disabled on a fresh setup or after reset. Ordinary typing
no longer waits for Auto Shift. Combo keys can still wait for the second
key. Use `AS_ON` to enable Auto Shift until restart. The default hold
interval is 175 ms.

Typing and volume changes no longer wait for USB on the first busy report.
If the computer stops reading, rapid changes can still merge. Switching
NKRO keeps pending releases on their original endpoint. Changing the USB
protocol or resuming from sleep clears both keyboard report formats.

When importing a native layout, missing Fn encoder assignments now use
the correct directions for fast forward and rewind. Resetting the keymap
refreshes Combos and Key Overrides immediately. An interrupted reset leaves
incomplete data unavailable. A failed settings save no longer activates the
unsaved value.

Classic Vial now shows eight standard QMK settings. Saving the form,
resetting it or importing a layout preserves the Caps Word language and
Leader timeout. These two settings are specific to AK820. Auto Shift
supports the modifier, key group and repeat options in Vial. Tap Code
Delay affects macro taps and leaves Auto Shift typing uninterrupted.

Settings from earlier builds are unsupported. Version 3 still has no live
backup, export, restore or update with settings transfer. Keep the original
OEM recovery copy.

## Русский

Все 17 модулей собраны в одном профиле `main`. Tap Dance, Mouse Keys,
NKRO, блокировку GUI, режим Mac/PC, обмен Ctrl и GUI, Space Cadet и Grave
Escape теперь можно использовать вместе с Key Overrides, Auto Shift,
Leader, обоими видами макросов и VialRGB Direct.

При первой установке и после сброса Auto Shift выключен. При обычном наборе
больше нет задержки Auto Shift. У клавиш Combo может сохраняться
ожидание второй клавиши. Клавиша `AS_ON` включает Auto Shift до перезапуска.
Порог удержания по умолчанию — 175 мс.

Если USB занят, первое изменение при наборе или регулировке громкости
теперь ставится в очередь без ожидания. Если компьютер перестанет читать
данные, быстрые нажатия могут объединиться. При переключении NKRO отложенные
отпускания передаются через исходную конечную точку USB. При смене протокола
USB и выходе из сна сбрасываются оба формата отчётов клавиатуры.

При импорте штатной раскладки OEM исправлены направления перемотки, если
действия энкодера на слое Fn не заданы. Сброс раскладки сразу обновляет
Combo и Key Overrides. После прерванного сброса неполные данные остаются
недоступны. При ошибке сохранения новое значение настройки не применяется.

В классическом Vial доступны восемь стандартных настроек QMK. При сохранении,
сбросе на этой вкладке и импорте раскладки язык Caps Word и тайм-аут Leader
остаются прежними. Это отдельные настройки AK820. В Auto Shift работают
опции Vial для модификаторов, групп клавиш и повтора. Tap Code Delay задаёт
задержку нажатий в макросах и не замедляет набор с Auto Shift.

Перенос настроек из старых сборок не поддерживается. Для версии 3 недоступны
копирование настроек с клавиатуры, экспорт, восстановление и обновление с
переносом настроек. Сохраните исходную копию для восстановления OEM.
