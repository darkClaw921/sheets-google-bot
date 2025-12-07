"""
Конфигурация бота.
Загрузка переменных окружения из .env файла.
"""

from pathlib import Path
from dotenv import load_dotenv
import os

# Загрузка переменных окружения
env_path = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=env_path)


class Config:
    """Класс конфигурации бота"""

    # Telegram Bot
    TELEGRAM_BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

    # Провайдер LLM
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai").lower()

    # OpenAI
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    # Gemini (OpenAI совместимый эндпоинт)
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
    GEMINI_BASE_URL: str = os.getenv(
        "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
    )

    # MCP Server
    MCP_SERVER_URL: str = os.getenv("URL_SSE_MCP_GOOGLE_SHEETS", "http://localhost:8000/sse")

    @classmethod
    def validate(cls) -> None:
        """Проверка наличия обязательных переменных"""
        if cls.LLM_PROVIDER not in {"openai", "gemini"}:
            raise ValueError("LLM_PROVIDER должен быть 'openai' или 'gemini'")

        if not cls.TELEGRAM_BOT_TOKEN:
            raise ValueError("BOT_TOKEN не установлен в .env файле")

        if cls.LLM_PROVIDER == "openai" and not cls.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY не установлен в .env файле")

        if cls.LLM_PROVIDER == "gemini" and not cls.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY не установлен в .env файле")


# Валидация конфигурации при импорте
Config.validate()
