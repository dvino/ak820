English: [AK Configurator firmware interface](../../README.md).

# Интерфейс прошивки для AK Configurator

[AK Configurator](https://github.com/dvino/ak-configurator) разрабатывается
в отдельном репозитории. Здесь находятся каталоги прошивки, описания
модулей и протокол обмена с приложением.

Каталоги в репозитории описывают Main 0.7.0-beta.2 со схемой `0x082004`
и QS v4. Они не разрешают установку. Для установки нужны
[файлы выпуска](https://github.com/dvino/ak820/releases/tag/v0.7.0-beta.2).
Копия OEM необязательна. При установке настройки сбрасываются без переноса.

- [Идентификация образа, действия и сохранённые настройки](FIRMWARE-HANDOFF.md)
- [Каталог возможностей](CAPABILITY-CATALOG.md)
- [Direct и маска активных слоёв](../../../docs/ru/DIRECT.md)
- [Индикатор OS и язык Caps Word](OS-INDICATOR-PROTOCOL.md)
- [Установка](../../../docs/ru/INSTALL.md) и [ручные команды](../../../docs/ru/MANUAL.md)
- [Проверки и ограничения по оборудованию](../../../docs/ru/STATUS.md)
