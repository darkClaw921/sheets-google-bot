"""
Менеджер ожидающих подтверждения операций.
Хранит операции изменения данных до получения подтверждения от пользователя.
"""

from typing import Dict, Any, Optional, List
from loguru import logger


class PendingOperationsManager:
    """Менеджер для хранения операций, ожидающих подтверждения"""
    
    def __init__(self):
        """Инициализация менеджера"""
        # Структура: {user_id: {
        #   "operations": List[dict],
        #   "user_message": str,
        #   "awaiting_clarification": bool,
        #   "missing_fields": List[str],
        #   "collected_data": dict,
        #   "table_type": str,
        #   "operation_type": str
        # }}
        # Каждая операция: {"tool_name": str, "arguments": dict, "description": str}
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
        Сохранить операцию для подтверждения (добавляет в список операций)
        
        Args:
            user_id: ID пользователя
            tool_name: Название MCP инструмента
            arguments: Аргументы для вызова инструмента
            description: Человекочитаемое описание операции
            user_message: Исходное сообщение пользователя
        """
        if user_id not in self._pending_operations:
            self._pending_operations[user_id] = {
                "operations": [],
                "user_message": user_message
            }
        
        self._pending_operations[user_id]["operations"].append({
            "tool_name": tool_name,
            "arguments": arguments,
            "description": description
        })
        
        operations_count = len(self._pending_operations[user_id]["operations"])
        logger.info(f"Добавлена операция для пользователя {user_id}: {tool_name} (всего операций: {operations_count})")
    
    def add_operations_batch(
        self,
        user_id: int,
        operations: List[Dict[str, Any]],
        user_message: str = "",
        awaiting_clarification: bool = False,
        missing_fields: Optional[List[str]] = None,
        collected_data: Optional[Dict[str, Any]] = None,
        table_type: Optional[str] = None,
        operation_type: Optional[str] = None
    ) -> None:
        """
        Сохранить пакет операций для подтверждения
        
        Args:
            user_id: ID пользователя
            operations: Список операций, каждая с полями tool_name, arguments, description
            user_message: Исходное сообщение пользователя
            awaiting_clarification: Флаг ожидания уточнения недостающих данных
            missing_fields: Список недостающих полей
            collected_data: Уже собранные данные
            table_type: Тип специальной таблицы
            operation_type: Тип операции (income/expense для таблиц приходов/расходов)
        """
        self._pending_operations[user_id] = {
            "operations": operations,
            "user_message": user_message,
            "awaiting_clarification": awaiting_clarification,
            "missing_fields": missing_fields or [],
            "collected_data": collected_data or {},
            "table_type": table_type,
            "operation_type": operation_type
        }
        logger.info(f"Сохранен пакет из {len(operations)} операций для пользователя {user_id}")
    
    def get_operations(self, user_id: int) -> Optional[List[Dict[str, Any]]]:
        """
        Получить список ожидающих операций для пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Список операций или None если операций нет
        """
        pending = self._pending_operations.get(user_id)
        if pending:
            return pending.get("operations", [])
        return None
    
    def get_operation(self, user_id: int) -> Optional[Dict[str, Any]]:
        """
        Получить данные ожидающих операций (для обратной совместимости)
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Данные с операциями или None если операций нет
        """
        return self._pending_operations.get(user_id)
    
    def remove_operation(self, user_id: int) -> None:
        """
        Удалить все операции пользователя (после подтверждения или отмены)
        
        Args:
            user_id: ID пользователя
        """
        if user_id in self._pending_operations:
            operations_count = len(self._pending_operations[user_id]["operations"])
            del self._pending_operations[user_id]
            logger.info(f"Удалены операции для пользователя {user_id} (было операций: {operations_count})")
    
    def has_pending_operation(self, user_id: int) -> bool:
        """
        Проверить наличие ожидающей операции
        
        Args:
            user_id: ID пользователя
            
        Returns:
            True если есть ожидающая операция
        """
        return user_id in self._pending_operations
    
    def is_awaiting_clarification(self, user_id: int) -> bool:
        """
        Проверить, ожидается ли уточнение данных
        
        Args:
            user_id: ID пользователя
            
        Returns:
            True если ожидается уточнение
        """
        pending = self._pending_operations.get(user_id)
        if pending:
            return pending.get("awaiting_clarification", False)
        return False
    
    def get_validation_state(self, user_id: int) -> Optional[Dict[str, Any]]:
        """
        Получить состояние валидации для пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Словарь с состоянием валидации или None
        """
        pending = self._pending_operations.get(user_id)
        if not pending:
            return None
        
        return {
            "missing_fields": pending.get("missing_fields", []),
            "collected_data": pending.get("collected_data", {}),
            "table_type": pending.get("table_type"),
            "operation_type": pending.get("operation_type"),
            "user_message": pending.get("user_message", "")
        }
    
    def update_collected_data(self, user_id: int, new_data: Dict[str, Any]) -> None:
        """
        Обновить собранные данные для пользователя
        
        Args:
            user_id: ID пользователя
            new_data: Новые данные для добавления
        """
        if user_id in self._pending_operations:
            collected = self._pending_operations[user_id].get("collected_data", {})
            collected.update(new_data)
            self._pending_operations[user_id]["collected_data"] = collected
            logger.info(f"Обновлены данные для пользователя {user_id}: добавлено {len(new_data)} полей")
    
    def update_missing_fields(self, user_id: int, missing_fields: List[str]) -> None:
        """
        Обновить список недостающих полей для пользователя
        
        Args:
            user_id: ID пользователя
            missing_fields: Новый список недостающих полей
        """
        if user_id in self._pending_operations:
            self._pending_operations[user_id]["missing_fields"] = missing_fields
            logger.info(f"Обновлен список недостающих полей для пользователя {user_id}: {missing_fields}")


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

