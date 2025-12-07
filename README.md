# Google Sheets Telegram Bot

Telegram бот для работы с Google Sheets через Model Context Protocol (MCP). Использует LLM-провайдер (OpenAI или Gemini через OpenAI-совместимый endpoint) для обработки запросов на естественном языке.

## Возможности

- 📊 Создание новых таблиц
- 📝 Добавление и обновление данных
- 📖 Чтение информации из таблиц
- 🔍 Список всех таблиц
- 💬 Работа через естественный язык (русский/английский)
- 🤖 Умный анализ запросов через OpenAI

## Архитектура

Бот построен на следующих технологиях:
- **aiogram 3.x** - асинхронный фреймворк для Telegram
- **LLM OpenAI/Gemini** - обработка естественного языка и function calling
- **MCP (Model Context Protocol)** - стандартизированный протокол для работы с контекстом
- **loguru** - продвинутое логирование

## Установка и запуск

### 1. Установка зависимостей

Проект использует `uv` как менеджер зависимостей:

```bash
# Установка всех зависимостей
uv sync
```

### 2. Настройка переменных окружения

Создайте файл `.env` в корне проекта:

```env
BOT_TOKEN=ваш_токен_telegram_бота
LLM_PROVIDER=openai  # или gemini

# OpenAI (если выбран openai)
OPENAI_API_KEY=ваш_ключ_openai
OPENAI_MODEL=gpt-4o-mini

# Gemini (если выбран gemini)
GEMINI_API_KEY=ваш_ключ_gemini
GEMINI_MODEL=gemini-1.5-flash
# при необходимости можно переопределить endpoint:
# GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
URL_SSE_MCP_GOOGLE_SHEETS=http://localhost:8000/sse
```

### 3. Запуск MCP сервера Google Sheets

В отдельном терминале:

```bash
cd mcp-google-sheets
docker-compose up
```

MCP сервер будет доступен на `http://localhost:8000/sse`

### 4. Запуск бота

```bash
uv run main.py
```

## Использование

### Примеры запросов

После запуска бота отправьте `/start` и попробуйте следующие запросы:

**Создание таблиц:**
- "Создай таблицу 'Бюджет 2024'"
- "Создай новую таблицу для учета расходов"

**Просмотр таблиц:**
- "Покажи список моих таблиц"
- "Какие у меня есть таблицы?"

**Добавление данных:**
- "Добавь в таблицу строку с данными: товар - яблоки, цена - 100"
- "Добавь данные в первую таблицу"

**Чтение данных:**
- "Покажи данные из таблицы [ID]"
- "Прочитай содержимое листа Sheet1"

## Структура проекта

```
├── main.py                 # Точка входа
├── config.py              # Конфигурация
├── bot/                   # Telegram бот
│   ├── handlers/         # Обработчики команд
│   ├── middlewares/      # Middleware
│   └── keyboards/        # Клавиатуры
├── services/             # Бизнес-логика
│   ├── mcp_client.py    # MCP клиент
│   ├── openai_service.py # OpenAI интеграция
│   └── sheets_service.py # Высокоуровневый сервис
└── mcp-google-sheets/   # MCP сервер
```

Подробнее см. [architecture.md](architecture.md)

## Добавление зависимостей

```bash
uv add <package>
```

## Логи

Логи сохраняются в директории `logs/`:
- `bot_YYYY-MM-DD.log` - общие логи
- `errors_YYYY-MM-DD.log` - только ошибки

## Требования

- Python 3.12+
- Docker (для MCP сервера)
- Telegram Bot Token
- OpenAI API Key
- Google Cloud Service Account (для MCP сервера)

## MCP сервер

MCP сервер предоставляет следующие инструменты:
- `list_spreadsheets` - список таблиц
- `create_spreadsheet` - создание таблицы
- `get_sheet_data` - чтение данных
- `update_cells` - обновление ячеек
- `add_rows` - добавление строк
- И другие...

См. [mcp-google-sheets/README.md](mcp-google-sheets/README.md) для подробностей