"""
Менеджер ожидающих подтверждения операций.
Хранит операции изменения данных до получения подтверждения от пользователя.
"""

from typing import Dict, Any, Optional
from loguru import logger


class PendingOperationsManager:
    """Менеджер для хранения операций, ожидающих подтверждения"""
    
    def __init__(self):
        """Инициализация менеджера"""
        # Структура: {user_id: {"tool_name": str, "arguments": dict, "description": str}}
        self._pending_operations: Dict[int, Dict[str, Any]] = {}
    
    def add_operation(
        self, 
        user_id: int, 
        tool_name: str, 
        arguments: Dict[str, Any],
        description: str,
        user_message: str = ""
    ) -> None:
        """
        Сохранить операцию для подтверждения
        
        Args:
            user_id: ID пользователя
            tool_name: Название MCP инструмента
            arguments: Аргументы для вызова инструмента
            description: Человекочитаемое описание операции
            user_message: Исходное сообщение пользователя
        """
        self._pending_operations[user_id] = {
            "tool_name": tool_name,
            "arguments": arguments,
            "description": description,
            "user_message": user_message
        }
        logger.info(f"Сохранена операция для пользователя {user_id}: {tool_name}")
    
    def get_operation(self, user_id: int) -> Optional[Dict[str, Any]]:
        """
        Получить ожидающую операцию для пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Данные операции или None если операций нет
        """
        return self._pending_operations.get(user_id)
    
    def remove_operation(self, user_id: int) -> None:
        """
        Удалить операцию (после подтверждения или отмены)
        
        Args:
            user_id: ID пользователя
        """
        if user_id in self._pending_operations:
            tool_name = self._pending_operations[user_id]["tool_name"]
            del self._pending_operations[user_id]
            logger.info(f"Удалена операция для пользователя {user_id}: {tool_name}")
    
    def has_pending_operation(self, user_id: int) -> bool:
        """
        Проверить наличие ожидающей операции
        
        Args:
            user_id: ID пользователя
            
        Returns:
            True если есть ожидающая операция
        """
        return user_id in self._pending_operations


# Singleton instance
_pending_operations_manager: Optional[PendingOperationsManager] = None


def get_pending_operations_manager() -> PendingOperationsManager:
    """
    Получить глобальный экземпляр PendingOperationsManager
    
    Returns:
        Экземпляр PendingOperationsManager
    """
    global _pending_operations_manager
    
    if _pending_operations_manager is None:
        _pending_operations_manager = PendingOperationsManager()
    
    return _pending_operations_manager

