"""
Главный файл для запуска Telegram бота.
Бот работает с Google Sheets через MCP и использует OpenAI для обработки естественного языка.
"""

import asyncio
from aiogram import Bot, Dispatcher
from loguru import logger

from config import Config
from bot.logging_config import setup_logging
from bot.handlers import get_handlers_router
from bot.middlewares.logging import LoggingMiddleware
from services.sheets_service import get_sheets_service
from services.mcp_client import close_mcp_client


async def on_startup():
    """Действия при запуске бота"""
    logger.info("Запуск бота...")
    
    # Инициализация сервисов
    try:
        service = await get_sheets_service()
        logger.success("Сервисы успешно инициализированы")
    except Exception as e:
        logger.error(f"Ошибка инициализации сервисов: {e}")
        raise


async def on_shutdown():
    """Действия при остановке бота"""
    logger.info("Остановка бота...")
    
    # Закрываем соединения
    await close_mcp_client()
    
    logger.success("Бот остановлен")


async def main():
    """Главная функция запуска бота"""
    # Настройка логирования
    setup_logging(level="INFO")
    
    logger.info("=" * 50)
    logger.info("Инициализация Google Sheets Bot")
    logger.info("=" * 50)
    
    # Создаем бота и диспетчер
    bot = Bot(token=Config.TELEGRAM_BOT_TOKEN)
    dp = Dispatcher()
    
    # Подключаем middleware
    dp.update.middleware(LoggingMiddleware())
    
    # Подключаем роутеры
    dp.include_router(get_handlers_router())
    
    # Регистрируем startup/shutdown
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    
    try:
        logger.info("Начало polling...")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
        raise
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.warning("Бот остановлен пользователем")
    except Exception as e:
        logger.critical(f"Критическая ошибка при запуске: {e}")
        raise
