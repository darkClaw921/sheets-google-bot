"""
Сервис валидации для специальных таблиц (Приходы/расходы, Инвентарь).
Проверяет наличие обязательных полей и генерирует уточняющие вопросы.
"""

import re
from typing import Dict, Any, List, Optional, Tuple
from loguru import logger


class ValidationService:
    """Сервис валидации обязательных полей для специальных таблиц"""
    
    # Определение обязательных полей для разных типов операций
    INCOME_REQUIRED_FIELDS = {
        "дата": ["дата", "date"],
        "сумма_нал": ["сумма нал", "наличные", "наличными", "нал"],
        "сумма_бн": ["сумма б/н", "безнал", "безналичная", "б/н", "бн"],
        "примечание": ["примечание", "примечания", "комментарий"]
    }
    
    EXPENSE_REQUIRED_FIELDS = {
        "дата": ["дата", "date"],
        "сумма_нал": ["сумма нал", "наличные", "наличными", "нал"],
        "сумма_бн": ["сумма б/н", "безнал", "безналичная", "б/н", "бн"],
        "назначение": ["назначение", "цель", "на что"],
        "примечание": ["примечание", "примечания", "комментарий"]
    }
    
    INVENTORY_REQUIRED_FIELDS = {
        "объект": ["объект", "адрес", "место"],
        "ответственный": ["ответственный", "фио", "имя", "кто"],
        "инструмент": ["инструмент", "название", "что", "наименование"],
        "дата_передачи": ["дата передачи", "дата", "когда"],
        "статус": ["статус", "состояние", "работает"]
    }
    
    # Человекочитаемые названия полей для вопросов
    FIELD_NAMES_RU = {
        "дата": "Дата",
        "сумма_нал": "Сумма наличными",
        "сумма_бн": "Сумма безналичная",
        "примечание": "Примечание",
        "назначение": "Назначение",
        "объект": "Объект (адрес)",
        "ответственный": "Ответственный (ФИО)",
        "инструмент": "Инструмент (название)",
        "дата_передачи": "Дата передачи",
        "статус": "Статус (рабочий / не работает)"
    }
    
    def detect_table_type(self, sheet_name: str, spreadsheet_name: str = "") -> Optional[str]:
        """
        Определить тип специальной таблицы по названию листа или таблицы
        
        Args:
            sheet_name: Название листа
            spreadsheet_name: Название таблицы
            
        Returns:
            Тип таблицы: "income_expense", "inventory" или None
        """
        combined_name = f"{spreadsheet_name} {sheet_name}".lower()
        
        if any(keyword in combined_name for keyword in ["приход", "расход"]):
            logger.debug(f"Обнаружена таблица типа 'Приходы/расходы': {combined_name}")
            return "income_expense"
        
        if "инвентарь" in combined_name:
            logger.debug(f"Обнаружена таблица типа 'Инвентарь': {combined_name}")
            return "inventory"
        
        return None
    
    def detect_operation_type(self, user_message: str, function_name: str) -> Optional[str]:
        """
        Определить тип операции (приход/расход) из сообщения пользователя
        
        Args:
            user_message: Сообщение пользователя
            function_name: Название вызываемой функции
            
        Returns:
            Тип операции: "income", "expense" или None
        """
        message_lower = user_message.lower()
        
        # Явные указания на тип операции
        if "расход" in message_lower:
            return "expense"
        if "приход" in message_lower:
            return "income"
        
        # Если операция добавления строк, пытаемся определить по контексту
        if function_name == "add_rows":
            # Ключевые слова расхода
            expense_keywords = ["оплата", "зарплата", "выдано", "потрачено", "заплатил", "купил", "расход"]
            # Ключевые слова прихода
            income_keywords = ["получен", "поступил", "внесен", "приход", "доход"]
            
            has_expense = any(keyword in message_lower for keyword in expense_keywords)
            has_income = any(keyword in message_lower for keyword in income_keywords)
            
            if has_expense and not has_income:
                return "expense"
            if has_income and not has_expense:
                return "income"
        
        # Если не удалось определить, возвращаем None (потребуется уточнение)
        return None
    
    def validate_income_expense_operation(
        self,
        operation_type: Optional[str],
        arguments: Dict[str, Any],
        user_message: str
    ) -> Tuple[bool, List[str], Dict[str, Any]]:
        """
        Валидация операции для таблицы приходов/расходов
        
        Args:
            operation_type: Тип операции ("income" или "expense")
            arguments: Аргументы операции
            user_message: Исходное сообщение пользователя
            
        Returns:
            Кортеж (валидна, список недостающих полей, собранные данные)
        """
        # Если тип операции не определен, это само по себе недостающее поле
        if not operation_type:
            logger.warning("Тип операции (приход/расход) не определен")
            return (False, ["тип_операции"], {})
        
        # Выбираем набор обязательных полей
        required_fields = (
            self.EXPENSE_REQUIRED_FIELDS if operation_type == "expense" 
            else self.INCOME_REQUIRED_FIELDS
        )
        
        # Извлекаем значения полей из сообщения пользователя
        collected_data = self._extract_values_from_message(user_message, required_fields)
        
        # Также проверяем аргументы функции (могут содержать данные из values)
        if "values" in arguments and isinstance(arguments["values"], list):
            # Пытаемся извлечь данные из values (массив строк для add_rows)
            for row in arguments["values"]:
                if isinstance(row, list):
                    # Анализируем структуру строки
                    pass  # TODO: можно добавить парсинг структурированных данных
        
        # Определяем недостающие поля
        missing_fields = [
            field_key for field_key in required_fields.keys() 
            if field_key not in collected_data
        ]
        
        is_valid = len(missing_fields) == 0
        
        logger.info(
            f"Валидация операции '{operation_type}': "
            f"найдено полей {len(collected_data)}/{len(required_fields)}, "
            f"недостает: {missing_fields}"
        )
        
        return (is_valid, missing_fields, collected_data)
    
    def validate_inventory_operation(
        self,
        arguments: Dict[str, Any],
        user_message: str
    ) -> Tuple[bool, List[str], Dict[str, Any]]:
        """
        Валидация операции для таблицы инвентаря
        
        Args:
            arguments: Аргументы операции
            user_message: Исходное сообщение пользователя
            
        Returns:
            Кортеж (валидна, список недостающих полей, собранные данные)
        """
        required_fields = self.INVENTORY_REQUIRED_FIELDS
        
        # Извлекаем значения полей из сообщения пользователя
        collected_data = self._extract_values_from_message(user_message, required_fields)
        
        # Определяем недостающие поля
        missing_fields = [
            field_key for field_key in required_fields.keys() 
            if field_key not in collected_data
        ]
        
        is_valid = len(missing_fields) == 0
        
        logger.info(
            f"Валидация инвентаря: "
            f"найдено полей {len(collected_data)}/{len(required_fields)}, "
            f"недостает: {missing_fields}"
        )
        
        return (is_valid, missing_fields, collected_data)
    
    def generate_clarification_questions(
        self,
        table_type: str,
        operation_type: Optional[str],
        missing_fields: List[str]
    ) -> str:
        """
        Генерировать уточняющие вопросы для недостающих полей
        
        Args:
            table_type: Тип таблицы ("income_expense" или "inventory")
            operation_type: Тип операции ("income", "expense" или None)
            missing_fields: Список недостающих полей
            
        Returns:
            Текст с вопросами
        """
        if not missing_fields:
            return ""
        
        # Специальная обработка если не определен тип операции
        if "тип_операции" in missing_fields:
            return (
                "Для продолжения уточните тип операции:\n"
                "• Это приход или расход?"
            )
        
        # Формируем заголовок в зависимости от типа
        if table_type == "income_expense":
            operation_name = "прихода" if operation_type == "income" else "расхода"
            header = f"Для добавления {operation_name} нужны дополнительные данные:"
        else:
            header = "Для добавления в инвентарь нужны дополнительные данные:"
        
        # Формируем список недостающих полей
        questions = [header]
        for field_key in missing_fields:
            field_name = self.FIELD_NAMES_RU.get(field_key, field_key)
            questions.append(f"• {field_name}")
        
        return "\n".join(questions)
    
    def _extract_values_from_message(
        self,
        message: str,
        field_definitions: Dict[str, List[str]]
    ) -> Dict[str, str]:
        """
        Извлечь значения полей из текста сообщения
        
        Args:
            message: Текст сообщения
            field_definitions: Определения полей с ключевыми словами
            
        Returns:
            Словарь с найденными значениями полей
        """
        message_lower = message.lower()
        collected_data = {}
        
        # СПЕЦИАЛЬНАЯ ОБРАБОТКА: Извлекаем дату, суммы и другие значения через умные паттерны
        # Дата в формате DD.MM или DD.MM.YY или DD.MM.YYYY
        date_match = re.search(r'\b(\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)\b', message)
        if date_match and "дата" in field_definitions:
            collected_data["дата"] = date_match.group(1)
            logger.debug(f"Извлечена дата из паттерна: {date_match.group(1)}")
        
        # Дата передачи (для инвентаря) - то же самое
        if date_match and "дата_передачи" in field_definitions:
            collected_data["дата_передачи"] = date_match.group(1)
            logger.debug(f"Извлечена дата передачи из паттерна: {date_match.group(1)}")
        
        # Сумма (числа с руб/рублей)
        money_pattern = r'(\d+(?:[.,]\d+)?)\s*(?:руб|рубл|₽|р\b)'
        money_matches = list(re.finditer(money_pattern, message_lower))
        
        if money_matches and len(money_matches) == 1:
            # Одна сумма найдена - неясно нал или безнал, оставляем для уточнения
            # Но сохраняем как подсказку
            amount = money_matches[0].group(1).replace(',', '.')
            logger.debug(f"Найдена одна сумма: {amount} (требуется уточнение нал/безнал)")
        elif money_matches and len(money_matches) >= 2:
            # Несколько сумм - пытаемся понять какая нал, какая безнал
            amounts = [m.group(1).replace(',', '.') for m in money_matches]
            # Первая - нал, вторая - безнал (по умолчанию)
            if "сумма_нал" in field_definitions:
                collected_data["сумма_нал"] = amounts[0]
                logger.debug(f"Извлечена сумма нал: {amounts[0]}")
            if "сумма_бн" in field_definitions and len(amounts) > 1:
                collected_data["сумма_бн"] = amounts[1]
                logger.debug(f"Извлечена сумма б/н: {amounts[1]}")
        
        # Назначение - извлекаем из контекста "за X" или "на X"
        if "назначение" in field_definitions:
            purpose_patterns = [
                r'(?:за|на)\s+([а-яё\s]+?)(?:\s|$|,|\.)',
                r'назначение[:\s]+([а-яё\s]+?)(?:\s|$|,|\.)',
            ]
            for pattern in purpose_patterns:
                match = re.search(pattern, message_lower)
                if match:
                    purpose = match.group(1).strip()
                    if len(purpose) > 2:  # Минимум 3 символа
                        collected_data["назначение"] = purpose
                        logger.debug(f"Извлечено назначение: {purpose}")
                        break
        
        # Примечание - то же что и назначение для расходов, или отдельно
        if "примечание" in field_definitions:
            # Если назначение уже найдено, используем его и для примечания
            if "назначение" in collected_data:
                collected_data["примечание"] = collected_data["назначение"]
                logger.debug(f"Примечание = назначение: {collected_data['назначение']}")
            else:
                # Ищем "за X" или просто последнее слово/фразу
                note_patterns = [
                    r'примечание[:\s]+(.+?)(?:\s|$)',
                    r'(?:за|на)\s+([а-яё\s]+?)(?:\s|$|,|\.)',
                ]
                for pattern in note_patterns:
                    match = re.search(pattern, message_lower)
                    if match:
                        note = match.group(1).strip()
                        if len(note) > 2:
                            collected_data["примечание"] = note
                            logger.debug(f"Извлечено примечание: {note}")
                            break
        
        # Статус (для инвентаря)
        if "статус" in field_definitions:
            if "работа" in message_lower or "рабочий" in message_lower:
                collected_data["статус"] = "рабочий"
                logger.debug("Извлечен статус: рабочий")
            elif "не работает" in message_lower or "неисправен" in message_lower or "сломан" in message_lower:
                collected_data["статус"] = "не работает"
                logger.debug("Извлечен статус: не работает")
        
        # Инструмент (для инвентаря) - последнее существительное или указанное явно
        if "инструмент" in field_definitions:
            tool_patterns = [
                r'инструмент[:\s]+([а-яё\s]+?)(?:\s|$|,|\.)',
                r'добавь\s+(?:в\s+инвентарь\s+)?([а-яё]+)',  # "добавь дрель"
            ]
            for pattern in tool_patterns:
                match = re.search(pattern, message_lower)
                if match:
                    tool_name = match.group(1).strip()
                    if len(tool_name) > 2:
                        collected_data["инструмент"] = tool_name
                        logger.debug(f"Извлечен инструмент: {tool_name}")
                        break
        
        # Обработка остальных полей через ключевые слова (как раньше)
        for field_key, keywords in field_definitions.items():
            # Пропускаем поля, которые уже обработаны
            if field_key in collected_data:
                continue
            
            # Пытаемся найти значение для каждого поля
            value = self._extract_field_value(message, message_lower, keywords)
            if value:
                collected_data[field_key] = value
                logger.debug(f"Извлечено поле '{field_key}': {value}")
        
        return collected_data
    
    def _extract_field_value(
        self,
        message: str,
        message_lower: str,
        keywords: List[str]
    ) -> Optional[str]:
        """
        Извлечь значение конкретного поля по ключевым словам
        
        Args:
            message: Исходный текст (с сохранением регистра)
            message_lower: Текст в нижнем регистре
            keywords: Список ключевых слов для поиска
            
        Returns:
            Найденное значение или None
        """
        for keyword in keywords:
            # Ищем паттерн: "ключевое_слово: значение" или "ключевое_слово значение"
            patterns = [
                rf"{re.escape(keyword)}\s*[:=]\s*([^\n,;]+)",  # "дата: 07.12.2024"
                rf"{re.escape(keyword)}\s+([^\n,;]+)",  # "дата 07.12.2024"
            ]
            
            for pattern in patterns:
                match = re.search(pattern, message_lower, re.IGNORECASE)
                if match:
                    # Извлекаем значение из исходного сообщения (с регистром)
                    start_pos = match.start(1)
                    end_pos = match.end(1)
                    value = message[start_pos:end_pos].strip()
                    
                    # Убираем trailing запятые, точки с запятой
                    value = re.sub(r'[,;]+$', '', value).strip()
                    
                    if value:
                        return value
        
        return None
    
    def merge_collected_data(
        self,
        existing_data: Dict[str, Any],
        new_message: str,
        missing_fields: List[str],
        field_definitions: Dict[str, List[str]]
    ) -> Dict[str, Any]:
        """
        Дополнить существующие данные новыми из сообщения пользователя
        
        Args:
            existing_data: Уже собранные данные
            new_message: Новое сообщение от пользователя
            missing_fields: Список недостающих полей
            field_definitions: Определения полей
            
        Returns:
            Обновленный словарь данных
        """
        # Фильтруем только недостающие поля
        relevant_fields = {
            k: v for k, v in field_definitions.items() 
            if k in missing_fields
        }
        
        # Извлекаем новые данные
        new_data = self._extract_values_from_message(new_message, relevant_fields)
        
        # Объединяем с существующими
        merged = existing_data.copy()
        merged.update(new_data)
        
        logger.info(f"Дополнено данных: {len(new_data)} новых полей")
        return merged


# Singleton instance
_validation_service: Optional[ValidationService] = None


def get_validation_service() -> ValidationService:
    """
    Получить глобальный экземпляр ValidationService
    
    Returns:
        Экземпляр ValidationService
    """
    global _validation_service
    
    if _validation_service is None:
        _validation_service = ValidationService()
        logger.info("Инициализирован ValidationService")
    
    return _validation_service
