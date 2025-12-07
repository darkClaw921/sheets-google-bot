"""
Фабрика для создания AsyncOpenAI клиента с учетом выбранного провайдера LLM.
Поддерживаются openai и gemini (через OpenAI-совместимый endpoint Gemini API).
"""

from typing import Tuple
from openai import AsyncOpenAI
from config import Config


def build_async_llm_client() -> Tuple[AsyncOpenAI, str]:
    """
    Вернуть настроенный AsyncOpenAI клиент и модель в зависимости от LLM_PROVIDER.
    """
    if Config.LLM_PROVIDER == "gemini":
        base_url = Config.GEMINI_BASE_URL
        if not base_url.endswith("/"):
            base_url = f"{base_url}/"

        client = AsyncOpenAI(
            api_key=Config.GEMINI_API_KEY,
            base_url=base_url,
        )
        return client, Config.GEMINI_MODEL

    client = AsyncOpenAI(api_key=Config.OPENAI_API_KEY)
    return client, Config.OPENAI_MODEL
