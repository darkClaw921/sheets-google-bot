# MCP Google Sheets Server

MCP сервер для работы с Google Sheets через библиотеку gspread. Использует FastMCP для реализации Model Context Protocol.

## Возможности

### Инструменты (Tools)

- `list_all_spreadsheets` - список всех доступных таблиц
- `get_sheet_data` - получение данных из листа
- `get_sheet_formulas` - получение формул из ячеек
- `update_cells` - обновление ячеек
- `batch_update_cells` - пакетное обновление нескольких диапазонов
- `add_rows` - добавление строк
- `add_columns` - добавление колонок
- `list_sheets` - список листов в таблице
- `create_sheet` - создание нового листа
- `rename_sheet` - переименование листа
- `copy_sheet` - копирование листа между таблицами
- `get_multiple_sheet_data` - получение данных из нескольких диапазонов
- `get_multiple_spreadsheet_summary` - сводка по нескольким таблицам

### Ресурсы (Resources)

- `spreadsheet://{spreadsheet_id}/info` - информация о таблице

## Установка

Из корня проекта sheets-google-bot:

```bash
cd mcp-google-sheets
uv sync
```

## Настройка

Сервер использует service account для авторизации в Google Sheets. Файл `service-account.json` должен находиться в корне проекта (на уровень выше mcp-google-sheets).

## Запуск

### Вариант 1: SSE сервер (для Telegram бота)

```bash
cd mcp-google-sheets
uv run run.py
```

Сервер будет доступен на `http://localhost:8000/sse`

### Вариант 2: Через FastMCP CLI (stdio для Claude Desktop)

```bash
cd mcp-google-sheets
fastmcp run src/mcp_google_sheets/server.py
```

### Вариант 3: Через uvicorn (HTTP ASGI приложение)

Создайте файл `asgi_app.py`:
```python
from src.mcp_google_sheets.server import mcp

app = mcp.http_app()  # или mcp.sse_app() для SSE
```

Затем запустите:
```bash
uvicorn asgi_app:app --host 0.0.0.0 --port 8000
```

## Архитектура

- **FastMCP** - фреймворк для создания MCP серверов
- **gspread** - библиотека для работы с Google Sheets API v4
- **Service Account** - метод авторизации для серверных приложений

## Примечания

- Все таблицы должны быть расшарены для email сервисного аккаунта
- Сервер поддерживает как ID таблиц, так и их названия
- Для работы требуется активный Google Cloud проект с включенным Sheets API

