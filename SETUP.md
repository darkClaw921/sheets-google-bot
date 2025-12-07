# Инструкция по настройке Google Sheets Bot

## Предварительные требования

1. **Python 3.12+**
2. **uv** - менеджер пакетов
3. **Docker** - для запуска MCP сервера
4. **Telegram Bot Token** - получить у [@BotFather](https://t.me/BotFather)
5. **OpenAI API Key** - получить на [platform.openai.com](https://platform.openai.com)
6. **Google Cloud Service Account** - для доступа к Google Sheets

## Шаг 1: Установка uv

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

## Шаг 2: Клонирование и установка зависимостей

```bash
# Переход в директорию проекта
cd sheets-google-bot

# Установка зависимостей
uv sync
```

## Шаг 3: Создание Telegram бота

1. Откройте [@BotFather](https://t.me/BotFather) в Telegram
2. Отправьте `/newbot`
3. Следуйте инструкциям для создания бота
4. Сохраните полученный токен

## Шаг 4: Получение OpenAI API Key

1. Зарегистрируйтесь на [platform.openai.com](https://platform.openai.com)
2. Перейдите в API Keys
3. Создайте новый ключ
4. Сохраните ключ (он показывается только один раз!)

## Шаг 5: Настройка Google Cloud для MCP сервера

Следуйте инструкциям в [mcp-google-sheets/README.md](mcp-google-sheets/README.md):

1. Создайте проект в Google Cloud Console
2. Включите Google Sheets API и Google Drive API
3. Создайте Service Account
4. Скачайте JSON ключ
5. Создайте папку в Google Drive и предоставьте доступ Service Account

## Шаг 6: Настройка переменных окружения

Создайте файл `.env` в корне проекта:

```env
# Telegram Bot
BOT_TOKEN=123456789:ABCdefGHIjklMNOpqrsTUVwxyz

# OpenAI
OPENAI_API_KEY=sk-proj-...
OPENAI_MODEL=gpt-4o-mini

# MCP Server
URL_SSE_MCP_GOOGLE_SHEETS=http://localhost:8000/sse
```

## Шаг 7: Настройка MCP сервера

```bash
cd mcp-google-sheets

# Создайте .env файл для MCP сервера
cat > .env << EOF
DRIVE_FOLDER_ID=your_google_drive_folder_id
SERVICE_ACCOUNT_PATH=/app/service-account.json
EOF

# Скопируйте JSON ключ Service Account
cp /path/to/your/service-account.json ./service-account.json
```

## Шаг 8: Запуск

### Вариант 1: Запуск всего через Docker

```bash
# В mcp-google-sheets/
docker-compose up -d
```

### Вариант 2: Запуск раздельно

**Терминал 1 - MCP сервер:**
```bash
cd mcp-google-sheets
docker-compose up
```

**Терминал 2 - Telegram бот:**
```bash
cd sheets-google-bot
uv run main.py
```

## Проверка работоспособности

1. Откройте вашего бота в Telegram
2. Отправьте `/start`
3. Попробуйте команду: "Покажи список моих таблиц"

Если всё настроено правильно, бот должен ответить списком таблиц или сообщением об отсутствии таблиц.

## Отладка

### Логи бота
Логи сохраняются в `logs/`:
- `bot_YYYY-MM-DD.log` - все события
- `errors_YYYY-MM-DD.log` - только ошибки

### Логи MCP сервера
```bash
cd mcp-google-sheets
docker-compose logs -f
```

### Типичные проблемы

**1. "Клиент не подключен к MCP серверу"**
- Проверьте что MCP сервер запущен: `docker ps`
- Проверьте URL в .env: `URL_SSE_MCP_GOOGLE_SHEETS`

**2. "Ошибка аутентификации OpenAI"**
- Проверьте API ключ в .env
- Проверьте наличие средств на счете OpenAI

**3. "Google Sheets API ошибка"**
- Проверьте что Service Account имеет доступ к папке
- Проверьте что API включены в Google Cloud

**4. "Бот не отвечает"**
- Проверьте токен бота
- Проверьте что бот запущен: `uv run main.py`
- Проверьте логи

## Дополнительная настройка

### Изменение модели OpenAI
В `.env`:
```env
OPENAI_MODEL=gpt-4o  # или другая модель
```

### Изменение уровня логирования
В `bot/logging_config.py` измените параметр `level` в функции `setup_logging()`:
```python
setup_logging(level="DEBUG")  # DEBUG, INFO, WARNING, ERROR
```

## Производственное развертывание

Для production рекомендуется:
1. Использовать systemd или supervisor для автозапуска
2. Настроить nginx как reverse proxy для MCP сервера
3. Использовать PostgreSQL для хранения состояний (если необходимо)
4. Настроить мониторинг и алерты

## Поддержка

Если возникли вопросы:
1. Проверьте логи
2. Убедитесь что все сервисы запущены
3. Проверьте переменные окружения
4. Изучите документацию MCP сервера
