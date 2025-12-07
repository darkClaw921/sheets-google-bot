"""
Конфигурация логирования через loguru.
"""

import sys
from pathlib import Path
from loguru import logger


def setup_logging(level: str = "INFO") -> None:
    """
    Настройка логирования через loguru
    
    Args:
        level: Уровень логирования (DEBUG, INFO, WARNING, ERROR)
    """
    # Удаляем дефолтный handler
    logger.remove()
    
    # Добавляем handler для консоли с красивым форматированием
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=level,
        colorize=True
    )
    
    # Создаем директорию для логов
    logs_dir = Path(__file__).parent.parent / "logs"
    logs_dir.mkdir(exist_ok=True)
    
    # Добавляем handler для файла с ротацией
    logger.add(
        logs_dir / "bot_{time:YYYY-MM-DD}.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="DEBUG",  # В файл пишем всё
        rotation="00:00",  # Ротация каждый день
        retention="7 days",  # Храним 7 дней
        compression="zip",  # Сжимаем старые логи
        encoding="utf-8"
    )
    
    # Добавляем handler для ошибок в отдельный файл
    logger.add(
        logs_dir / "errors_{time:YYYY-MM-DD}.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="ERROR",
        rotation="00:00",
        retention="30 days",  # Ошибки храним дольше
        compression="zip",
        encoding="utf-8"
    )
    
    logger.info("Логирование настроено")
