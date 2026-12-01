# Репозитории, использованные при обновлении

| Репозиторий | Что применено в скилле |
| --- | --- |
| [SergeySklyarov/Kompas3D-MCP](https://github.com/SergeySklyarov/Kompas3D-MCP/tree/d228d65) | Проверка параметров после вызова API и независимое измерение результата перестроения, а также область измерения для многотельной модели. [Заметки по API и измерениям](https://github.com/SergeySklyarov/Kompas3D-MCP/blob/d228d65/docs/04_KOMPAS_API_NOTES.md) |
| [semyyon/kompas3d-mcp](https://github.com/semyyon/kompas3d-mcp/tree/28ce290) | Связь между назначением детали, размером, источником и проекционным видом перед оформлением чертежа. [Инструмент для таблицы размеров и замысла детали](https://github.com/semyyon/kompas3d-mcp/blob/28ce290/tools/intent_table.py) |
| [noki1928/kompas-mcp](https://github.com/noki1928/kompas-mcp/tree/9ebbd00) | Чтение вложенных компонентов и проверка ссылок рабочей копии сборки. [Обход сборки](https://github.com/noki1928/kompas-mcp/blob/9ebbd00/assembly.py) |
| [nikitamamay/KompasAPI-01](https://github.com/nikitamamay/KompasAPI-01/tree/e62bdf2) | Сверка свойств и индексируемых методов в Python перед сопоставлением с SDK АСКОН. [Описание интерфейсов Python](https://github.com/nikitamamay/KompasAPI-01/blob/e62bdf2/KompasAPI_01/KompasAPI7.pyi) |
| [IsWaFF/kompas3d-skill](https://github.com/IsWaFF/kompas3d-skill/tree/52a320d) | Изучен как отдельный маршрут для Python API `ksapi` v25. Применимость интерфейсов и способ подключения уточняйте по версии и платформе. [Описание среды и ограничений](https://github.com/IsWaFF/kompas3d-skill/blob/52a320d/README.md) |

Скрипты скилла реализованы самостоятельно с использованием SDK АСКОН и существующего подключения через pywin32. Для запуска новых инструментов достаточно уже описанной [настройки Windows](.agents/skills/kompas-3d/references/windows-connection.md).
