"""
Обработчики команд и сообщений бота.
"""

from aiogram import Router
from .start import router as start_router
from .message import router as message_router


def get_handlers_router() -> Router:
    """
    Получить главный роутер со всеми обработчиками
    
    Returns:
        Router с подключенными обработчиками
    """
    router = Router()
    
    # Подключаем роутеры в нужном порядке
    router.include_router(start_router)
    router.include_router(message_router)
    
    return router
