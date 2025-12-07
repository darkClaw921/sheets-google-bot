"""
Middleware для логирования событий бота.
"""

from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import Message, Update
from loguru import logger


class LoggingMiddleware(BaseMiddleware):
    """Middleware для логирования входящих сообщений"""
    
    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: Dict[str, Any]
    ) -> Any:
        """
        Обработка события
        
        Args:
            handler: Следующий обработчик
            event: Событие Update
            data: Данные события
            
        Returns:
            Результат обработки
        """
        # Логируем входящее событие
        if event.message:
            user = event.message.from_user
            text = event.message.text or "[не текст]"
            logger.info(
                f"Сообщение от {user.full_name} (ID: {user.id}): {text[:50]}..."
            )
        
        # Вызываем следующий обработчик
        try:
            result = await handler(event, data)
            return result
        except Exception as e:
            logger.error(f"Ошибка в обработчике: {e}")
            raise
