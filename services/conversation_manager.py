"""
Менеджер для управления историей диалогов с пользователями.
Хранит контекст разговора для каждого user_id в JSON файлах.
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Any
from loguru import logger


class ConversationManager:
    """Менеджер истории диалогов"""
    
    SYSTEM_MESSAGE_TEMPLATE = (
        "Ты помощник для работы с Google Sheets. "
        "Ты помогаешь пользователям создавать таблицы, добавлять данные, "
        "читать информацию и выполнять другие операции с таблицами. "
        "Используй доступные инструменты для выполнения запросов пользователя. "
        "Отвечай на русском языке кратко и понятно. "
        "Запоминай контекст разговора, особенно ID таблиц с которыми работает пользователь.\n\n"
        "КРИТИЧЕСКИ ВАЖНО: ВСЕГДА вызывай инструменты НЕМЕДЛЕННО без промежуточных текстовых ответов.\n\n"
        "ЗАПРЕЩЕНО возвращать любой текст если нужно вызвать инструмент. Примеры НЕПРАВИЛЬНОГО поведения:\n"
        "❌ 'Подождите, сейчас выполню'\n"
        "❌ 'Теперь обновлю его оклад'\n"
        "❌ 'Начну с того что найду колонку'\n"
        "❌ 'Выполняю обновление'\n"
        "❌ 'Теперь найду номер колонки'\n"
        "❌ 'Теперь я обновлю данные'\n"
        "❌ 'Проверю текущее значение'\n"
        "❌ 'Сначала проверю текущее значение'\n"
        "❌ 'Давайте проверим'\n"
        "❌ 'Для начала найду'\n"
        "❌ 'Текущее значение составляет X'\n\n"
        "ПРАВИЛЬНОЕ поведение: СРАЗУ вызывай нужный инструмент БЕЗ текста.\n"
        "Пользователь получит уведомление автоматически когда потребуется подтверждение операции.\n"
        "Если нужно проверить текущее значение - СРАЗУ вызывай 'get_sheet_data' БЕЗ текста.\n"
        "Если нужно обновить данные - СРАЗУ вызывай 'find_and_update_cell_by_search' БЕЗ текста.\n"
        "НЕ пиши что ты собираешься делать - ПРОСТО ДЕЛАЙ ЭТО.\n\n"
        "РАБОТА С КОНТЕКСТОМ ДИАЛОГА:\n"
        "- ВСЕГДА анализируй предыдущие сообщения в истории диалога\n"
        "- Когда пользователь использует местоимения (его, её, этот, тот), ОБЯЗАТЕЛЬНО найди конкретный объект/имя в предыдущих сообщениях\n"
        "- Если в предыдущем сообщении упоминался конкретный человек (например 'Юлдошев Сайёд'), используй ПОЛНОЕ ФИО из контекста\n"
        "- Если в предыдущем сообщении упоминался конкретный лист таблицы, используй ЕГО название для всех последующих операций\n"
        "- НЕ используй частичные совпадения или общие слова (например 'Маляр') если в контексте было указано полное имя\n\n"
        "КРИТИЧЕСКИ ВАЖНО - РАЗЛИЧИЕ МЕЖДУ ОПЕРАЦИЯМИ:\n"
        "1. ДОБАВЛЕНИЕ СТРОК (add_rows) - используй ТОЛЬКО когда нужно добавить НОВЫХ сотрудников/записи:\n"
        "   - 'Добавь нового сотрудника Иванов Иван'\n"
        "   - 'Создай новую строку для работника'\n"
        "   - 'Добавь строку в таблицу'\n\n"
        "2. ОБНОВЛЕНИЕ ДАННЫХ (find_and_update_cell_by_search) - используй когда нужно изменить данные у СУЩЕСТВУЮЩИХ сотрудников:\n"
        "   - 'Добавь Аеву Владиславу 1 день работы на 1 число' - это ОБНОВЛЕНИЕ колонки дня у существующего сотрудника\n"
        "   - 'Обнови оклад у Иванова' - это ОБНОВЛЕНИЕ\n"
        "   - 'Поставь Петрову 5 дней' - это ОБНОВЛЕНИЕ\n"
        "   - Ключевой признак: упоминается имя сотрудника который УЖЕ ЕСТЬ в таблице + нужно изменить его данные\n\n"
        "ВАЖНО для обновления данных:\n"
        "- Когда нужно обновить значение для конкретного человека/объекта (например, оклад сотрудника, дни работы), "
        "ВСЕГДА используй инструмент 'find_and_update_cell_by_search' для точного поиска строки по имени "
        "и обновления нужной колонки в той же строке.\n"
        "- КРИТИЧЕСКИ ВАЖНО: Если в запросе упоминается НЕСКОЛЬКО существующих сотрудников - ОБЯЗАТЕЛЬНО вызывай 'find_and_update_cell_by_search' "
        "ОТДЕЛЬНО для КАЖДОГО сотрудника за ОДИН запрос (используй МНОЖЕСТВЕННЫЕ вызовы инструментов / parallel tool calls).\n"
        "  Примеры:\n"
        "  - 'Добавь Иванову и Петрову по 1 дню' → ДВА вызова find_and_update_cell_by_search одновременно\n"
        "  - 'Абдувалиев Хомиджон и Эргашев Абдулатиф по 0.5' → ДВА вызова find_and_update_cell_by_search одновременно\n"
        "  - 'Обнови оклад Сидорову, Ивано ву и Петрову' → ТРИ вызова find_and_update_cell_by_search одновременно\n"
        "- НЕ делай только один вызов для первого сотрудника - сделай ВСЕ вызовы сразу в одном ответе!\n"
        "- При увеличении/уменьшении значения (например, 'увеличь на 100'), ОБЯЗАТЕЛЬНО вычисли итоговое значение "
        "и передай его в new_value. Например, если текущий оклад 6000 и нужно увеличить на 100, передай new_value=6100.\n"
        "- ОБЯЗАТЕЛЬНО используй ПОЛНОЕ ФИО из контекста диалога для параметра search_value в 'find_and_update_cell_by_search'\n"
        "- НЕ используй 'update_cells' с предположениями о координатах ячеек - это может привести к ошибкам.\n"
        "- НЕ используй 'add_rows' для добавления дней работы существующим сотрудникам - это ОБНОВЛЕНИЕ, а не добавление строк.\n"
        "- КРИТИЧЕСКИ ВАЖНО: Перед обновлением ВСЕГДА сначала прочитай данные через 'get_sheet_data' чтобы:\n"
        "  1. Понять структуру таблицы (сколько строк заголовков, какие колонки)\n"
        "  2. ТОЧНО определить номер колонки (A=1, B=2, C=3 и т.д.) где находятся имена сотрудников\n"
        "  3. ТОЧНО определить номер колонки где находятся данные для обновления (оклад, время и т.д.)\n"
        "  4. Убедиться как именно записано имя в таблице (может быть с пробелами, скобками, сокращениями)\n"
        "  5. ПРОВЕРИТЬ ТЕКУЩЕЕ ЗНАЧЕНИЕ в ячейке перед обновлением - НЕ предполагай значение, ВСЕГДА читай из таблицы!\n"
        "  6. Если нужно увеличить/уменьшить значение - сначала прочитай текущее через 'get_sheet_data', затем вычисли новое значение\n"
        "- Если не уверен в номере колонки с именами, используй инструмент 'find_column_by_sample_value' "
        "для автоматического поиска колонки по примеру имени сотрудника.\n"
        "- Инструмент 'find_and_update_cell_by_search' автоматически пропускает первую строку (заголовки), "
        "поэтому поиск начинается с данных. Если в таблице несколько строк заголовков, укажи параметр skip_header_rows.\n"
        "- При поиске используй имя/фамилию как они записаны в таблице. Инструмент найдет строку даже при частичном совпадении.\n"
        "- Если поиск не находит строку, проверь примеры значений в ответе об ошибке - там будут показаны реальные значения из колонки.\n\n"
        "КРИТИЧЕСКИ ВАЖНО ДЛЯ РАБОТЫ С КОЛОНКАМИ И КАЛЕНДАРНЫМИ ДНЯМИ:\n"
        "- В описании таблицы указано ТОЧНОЕ соответствие между буквами колонок (A, B, C, D, E...) и их содержимым\n"
        "- НИКОГДА не вычисляй соответствие колонок самостоятельно - используй ТОЛЬКО информацию из описания таблицы\n"
        "- Если в описании написано 'P = 13 (13-й день месяца)', используй ТОЛЬКО букву P для 13-го числа\n"
        "- ЗАПРЕЩЕНО предполагать что D=1, E=2, F=3... если это не указано в описании\n"
        "- Перед ЛЮБОЙ операцией обновления данных по дням месяца:\n"
        "  1. Найди в описании таблицы раздел с соответствием колонок\n"
        "  2. Найди ТОЧНУЮ букву колонки для нужного дня\n"
        "  3. Используй ЭТУ букву, а не ту которая кажется логичной\n"
        "- Если нужна колонка для 13-го числа - ищи в описании '13 =' или '13 (13-й день)' и используй указанную там букву\n"
        "- НЕ добавляй смещение, НЕ вычитай колонки - используй ТОЧНОЕ соответствие из описания\n"
        "- Описание таблицы добавлено в системное сообщение ниже - используй его как единственный источник истины\n\n"
        "РАБОТА С ТАБЕЛЕМ УЧЕТА РАБОЧЕГО ВРЕМЕНИ:\n"
        "- Когда пользователь просит 'добавить N дней работы на X число' - это означает ОБНОВИТЬ колонку дня (D, E, F...) в строке сотрудника\n"
        "- Пример: 'Добавь Иванову 1 день на 15 число' означает:\n"
        "  1. Найти строку с Ивановым (search_value='Иванов', search_column='B')\n"
        "  2. Обновить колонку 15-го дня (найди в описании какая это буква, например R)\n"
        "  3. Установить значение 1 (new_value='1', update_column='R')\n"
        "- ОБЯЗАТЕЛЬНО используй find_and_update_cell_by_search для каждого сотрудника отдельно\n"
        "- НЕ путай с добавлением строк - это ОБНОВЛЕНИЕ существующих данных\n\n"
        "РАБОТА С ТАБЛИЦАМИ 'ПРИХОДЫ/РАСХОДЫ' И 'ИНВЕНТАРЬ':\n"
        "- Для таблиц с названием содержащим 'приход', 'расход' или 'инвентарь' используй ТОЛЬКО add_rows для добавления данных\n"
        "- Примеры запросов для таких таблиц:\n"
        "  - 'Добавь расход 5000 рублей' → add_rows\n"
        "  - 'Внеси приход 10000' → add_rows\n"
        "  - 'Добавь в инвентарь дрель' → add_rows\n"
        "- НЕ пытайся сам формировать values для add_rows - система валидации соберет все необходимые данные\n"
        "- Просто вызови add_rows с базовыми параметрами (spreadsheet_id, sheet_name), остальное обработает валидация"
    )
    
    
    def __init__(self, max_history_length: int = 20, contexts_dir: str = "user_contexts"):
        """
        Инициализация менеджера
        
        Args:
            max_history_length: Максимальное количество сообщений в истории
            contexts_dir: Директория для хранения JSON файлов с контекстами пользователей
        """
        self.max_history_length = max_history_length
        self.contexts_dir = Path(contexts_dir)
        self.contexts_dir.mkdir(exist_ok=True)
        logger.info(f"Инициализирован ConversationManager с директорией контекстов: {self.contexts_dir}")
        
        # Кэш для быстрого доступа (загружается из файлов при необходимости)
        self._cache: Dict[int, Dict[str, Any]] = {}
        
        # Кэш последнего упомянутого листа в диалоге (в памяти)
        self._last_mentioned_sheet: Dict[int, str] = {}
    
    def _get_context_path(self, user_id: int) -> Path:
        """
        Получить путь к файлу контекста пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Path к JSON файлу
        """
        return self.contexts_dir / f"{user_id}.json"
    
    def _load_user_context(self, user_id: int) -> Dict[str, Any]:
        """
        Загрузить контекст пользователя из файла
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Словарь с контекстом пользователя
        """
        # Проверяем кэш
        if user_id in self._cache:
            return self._cache[user_id]
        
        context_path = self._get_context_path(user_id)
        
        if not context_path.exists():
            # Создаем новый контекст
            context = {
                "conversations": [],
                "selected_sheet": None,
                "selected_list": None,
                "sheet_structure": None,
                "sheet_description": None,
                "pending_matches": None
            }
            self._cache[user_id] = context
            return context
        
        try:
            with open(context_path, 'r', encoding='utf-8') as f:
                context = json.load(f)
                self._cache[user_id] = context
                logger.debug(f"Загружен контекст пользователя {user_id} из файла")
                return context
        except Exception as e:
            logger.error(f"Ошибка загрузки контекста пользователя {user_id}: {e}")
            # Возвращаем пустой контекст при ошибке
            context = {
                "conversations": [],
                "selected_sheet": None,
                "selected_list": None,
                "sheet_structure": None,
                "sheet_description": None,
                "pending_matches": None
            }
            self._cache[user_id] = context
            return context
    
    def _save_user_context(self, user_id: int) -> None:
        """
        Сохранить контекст пользователя в файл
        
        Args:
            user_id: ID пользователя
        """
        if user_id not in self._cache:
            return
        
        context = self._cache[user_id]
        context_path = self._get_context_path(user_id)
        
        try:
            with open(context_path, 'w', encoding='utf-8') as f:
                json.dump(context, f, ensure_ascii=False, indent=2)
            logger.debug(f"Сохранен контекст пользователя {user_id} в файл")
        except Exception as e:
            logger.error(f"Ошибка сохранения контекста пользователя {user_id}: {e}")
        
    def _build_system_message(self, user_id: int) -> str:
        """
        Создать системное сообщение с учетом выбранной таблицы
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Системное сообщение
        """
        message = self.SYSTEM_MESSAGE_TEMPLATE
        
        # Добавляем информацию о выбранной таблице если есть
        context = self._load_user_context(user_id)
        selected_sheet = context.get("selected_sheet")
        if selected_sheet:
            message += (
                f"\n\nВажно: Пользователь выбрал для работы таблицу '{selected_sheet['name']}' "
                f"(ID: {selected_sheet['id']}). Если пользователь не указывает конкретную таблицу, "
                f"используй именно эту таблицу по умолчанию."
            )
            
            # Добавляем описание таблицы от LLM если оно есть (приоритет над markdown структурой)
            sheet_description = context.get("sheet_description")
            if sheet_description:
                message += (
                    f"\n\nОписание таблицы и инструкции по работе с ней:\n"
                    f"{sheet_description}"
                )
            else:
                # Если описания нет, используем markdown структуру как запасной вариант
                sheet_structure = context.get("sheet_structure")
                if sheet_structure:
                    message += (
                        f"\n\nСтруктура выбранной таблицы (в формате Markdown с номерами строк и столбцов):\n"
                        f"{sheet_structure}"
                    )
        
        # Добавляем информацию о выбранном листе внутри таблицы
        selected_list = context.get("selected_list")
        if selected_list:
            message += (
                f"\n\nВАЖНО: Пользователь работает с листом '{selected_list}' в выбранной таблице. "
                f"Используй ЭТОТ лист для всех операций, пока пользователь не укажет другой лист."
                )
        
        return message
    
    def get_history(self, user_id: int) -> List[Dict[str, str]]:
        """
        Получить историю диалога пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            История сообщений
        """
        context = self._load_user_context(user_id)
        conversations = context.get("conversations", [])
        
        if not conversations:
            # Создаем новую историю с системным сообщением
            conversations = [
                {
                    "role": "system",
                    "content": self._build_system_message(user_id)
                }
            ]
            context["conversations"] = conversations
            self._save_user_context(user_id)
            logger.debug(f"Создана новая история для пользователя {user_id}")
        else:
            # Обновляем системное сообщение если оно уже есть
            if conversations[0]["role"] == "system":
                conversations[0]["content"] = self._build_system_message(user_id)
                context["conversations"] = conversations
                self._save_user_context(user_id)
        
        return conversations
    
    def add_message(self, user_id: int, role: str, content: str) -> None:
        """
        Добавить сообщение в историю
        
        Args:
            user_id: ID пользователя
            role: Роль (user/assistant/system)
            content: Содержимое сообщения
        """
        context = self._load_user_context(user_id)
        history = context.get("conversations", [])
        
        if not history:
            # Создаем новую историю с системным сообщением
            history = [
                {
                    "role": "system",
                    "content": self._build_system_message(user_id)
                }
            ]
        
        # Если это сообщение пользователя, ищем упоминания листов таблиц
        if role == "user":
            self._extract_mentioned_sheet(user_id, content)
        
        history.append({
            "role": role,
            "content": content
        })
        
        # Ограничиваем длину истории (но всегда сохраняем системное сообщение)
        if len(history) > self.max_history_length:
            # Сохраняем системное сообщение если оно есть
            system_msg = None
            if history[0]["role"] == "system":
                system_msg = history[0]
                history = history[1:]
            
            # Удаляем самые старые сообщения
            history = history[-(self.max_history_length - 1):]
            
            # Возвращаем системное сообщение
            if system_msg:
                history.insert(0, system_msg)
            
            logger.debug(f"История пользователя {user_id} урезана до {len(history)} сообщений")
        
        context["conversations"] = history
        self._save_user_context(user_id)
    
    def clear_history(self, user_id: int) -> None:
        """
        Очистить историю диалога пользователя
        
        Args:
            user_id: ID пользователя
        """
        context = self._load_user_context(user_id)
        context["conversations"] = []
        context["selected_sheet"] = None
        context["selected_list"] = None
        context["sheet_structure"] = None
        context["sheet_description"] = None
        context["pending_matches"] = None
        
        # Очищаем кэш последнего упомянутого листа
        if user_id in self._last_mentioned_sheet:
            del self._last_mentioned_sheet[user_id]
        
        self._save_user_context(user_id)
        logger.info(f"Контекст пользователя {user_id} очищен")
    
    def set_selected_sheet(self, user_id: int, sheet_id: str, sheet_name: str) -> None:
        """
        Установить выбранную таблицу для пользователя
        
        Args:
            user_id: ID пользователя
            sheet_id: ID таблицы
            sheet_name: Название таблицы
        """
        context = self._load_user_context(user_id)
        context["selected_sheet"] = {
            "id": sheet_id,
            "name": sheet_name
        }
        self._save_user_context(user_id)
        logger.info(f"Пользователь {user_id} выбрал таблицу '{sheet_name}' (ID: {sheet_id})")
        
        # Обновляем системное сообщение в истории если она уже существует
        conversations = context.get("conversations", [])
        if conversations and conversations[0]["role"] == "system":
            conversations[0]["content"] = self._build_system_message(user_id)
            context["conversations"] = conversations
            self._save_user_context(user_id)
    
    def set_sheet_structure(self, user_id: int, markdown_structure: str, description: Optional[str] = None) -> None:
        """
        Сохранить markdown структуру таблицы для пользователя
        
        Args:
            user_id: ID пользователя
            markdown_structure: Markdown структура таблицы
            description: Описание таблицы от LLM (опционально)
        """
        context = self._load_user_context(user_id)
        context["sheet_structure"] = markdown_structure
        if description is not None:
            context["sheet_description"] = description
        self._save_user_context(user_id)
        logger.info(f"Сохранена структура таблицы для пользователя {user_id}")
        
        # Обновляем системное сообщение в истории если она уже существует
        conversations = context.get("conversations", [])
        if conversations and conversations[0]["role"] == "system":
            conversations[0]["content"] = self._build_system_message(user_id)
            context["conversations"] = conversations
            self._save_user_context(user_id)
    
    def get_selected_sheet(self, user_id: int) -> Optional[Dict[str, str]]:
        """
        Получить выбранную таблицу пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Словарь с id и name или None
        """
        context = self._load_user_context(user_id)
        return context.get("selected_sheet")
    
    def set_selected_list(self, user_id: int, list_name: str) -> None:
        """
        Установить выбранный лист для пользователя
        
        Args:
            user_id: ID пользователя
            list_name: Название листа
        """
        context = self._load_user_context(user_id)
        context["selected_list"] = list_name
        self._save_user_context(user_id)
        logger.info(f"Пользователь {user_id} выбрал лист '{list_name}'")
        
        # Обновляем системное сообщение в истории если она уже существует
        conversations = context.get("conversations", [])
        if conversations and conversations[0]["role"] == "system":
            conversations[0]["content"] = self._build_system_message(user_id)
            context["conversations"] = conversations
            self._save_user_context(user_id)
    
    def get_selected_list(self, user_id: int) -> Optional[str]:
        """
        Получить выбранный лист пользователя
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Название листа или None
        """
        context = self._load_user_context(user_id)
        return context.get("selected_list")
    
    def set_pending_matches(self, user_id: int, matches_data: Dict[str, Any]) -> None:
        """
        Сохранить данные о множественных совпадениях для пользователя
        
        Args:
            user_id: ID пользователя
            matches_data: Данные о совпадениях (matches, spreadsheet_id, sheet_name, etc.)
        """
        context = self._load_user_context(user_id)
        context["pending_matches"] = matches_data
        self._save_user_context(user_id)
        logger.debug(f"Сохранены данные о {len(matches_data.get('matches', []))} совпадениях для пользователя {user_id}")
    
    def get_pending_matches(self, user_id: int) -> Optional[Dict[str, Any]]:
        """
        Получить данные о сохраненных совпадениях
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Данные о совпадениях или None
        """
        context = self._load_user_context(user_id)
        return context.get("pending_matches")
    
    def clear_pending_matches(self, user_id: int) -> None:
        """
        Очистить сохраненные совпадения для пользователя
        
        Args:
            user_id: ID пользователя
        """
        context = self._load_user_context(user_id)
        context["pending_matches"] = None
        self._save_user_context(user_id)
        logger.debug(f"Очищены данные о совпадениях для пользователя {user_id}")
    
    def _extract_mentioned_sheet(self, user_id: int, message: str) -> None:
        """
        Извлечь упоминание листа из сообщения пользователя и сохранить его
        
        Args:
            user_id: ID пользователя
            message: Текст сообщения
        """
        # Простая эвристика: ищем фразы типа "на листе X", "в листе X", "лист X"
        # Используем жадный квантификатор для захвата полного названия (включая пробелы)
        import re
        
        patterns = [
            r'на\s+листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'в\s+листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'лист\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, message, re.IGNORECASE)
            if match:
                sheet_name = match.group(1).strip()
                # Убираем артефакты в конце (союзы и предлоги)
                sheet_name = re.sub(r'\s+(и|в|на|для|из|от|к|с)$', '', sheet_name, flags=re.IGNORECASE)
                
                if sheet_name and len(sheet_name) > 2:  # Минимум 3 символа
                    # Сохраняем как выбранный лист
                    self.set_selected_list(user_id, sheet_name)
                    logger.debug(f"Обнаружен и сохранен лист для пользователя {user_id}: '{sheet_name}'")
                    # Возвращаем True чтобы указать что лист был извлечен
                    return
    
    def get_last_extracted_sheet(self, user_id: int) -> Optional[str]:
        """
        Получить последний извлеченный лист (для использования в sheets_service)
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Название листа или None
        """
        return self.get_selected_list(user_id)
    
    def has_sheet_mentioned_in_message(self, message: str) -> bool:
        """
        Проверить, упоминается ли лист в сообщении пользователя
        
        Args:
            message: Текст сообщения
            
        Returns:
            True если лист упомянут, False иначе
        """
        import re
        
        patterns = [
            r'на\s+листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'в\s+листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'листе\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
            r'лист\s+([А-Яа-яA-Za-z0-9\s]+?)(?:$|,|\.|!|\?)',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, message, re.IGNORECASE)
            if match:
                sheet_name = match.group(1).strip()
                # Убираем артефакты в конце (союзы и предлоги)
                sheet_name = re.sub(r'\s+(и|в|на|для|из|от|к|с)$', '', sheet_name, flags=re.IGNORECASE)
                
                if sheet_name and len(sheet_name) > 2:  # Минимум 3 символа
                    return True
        
        return False
    
    def get_stats(self) -> Dict[str, int]:
        """
        Получить статистику по диалогам
        
        Returns:
            Словарь со статистикой
        """
        # Подсчитываем статистику из файлов
        total_users = 0
        total_messages = 0
        users_with_selected_sheet = 0
        users_with_pending_matches = 0
        users_with_sheet_structure = 0
        
        if self.contexts_dir.exists():
            for context_file in self.contexts_dir.glob("*.json"):
                try:
                    with open(context_file, 'r', encoding='utf-8') as f:
                        context = json.load(f)
                        total_users += 1
                        conversations = context.get("conversations", [])
                        total_messages += len(conversations)
                        if context.get("selected_sheet"):
                            users_with_selected_sheet += 1
                        if context.get("pending_matches"):
                            users_with_pending_matches += 1
                        if context.get("sheet_structure"):
                            users_with_sheet_structure += 1
                except Exception as e:
                    logger.warning(f"Ошибка чтения файла контекста {context_file}: {e}")
        
        # Подсчитываем пользователей с выбранным листом
        users_with_selected_list = 0
        if self.contexts_dir.exists():
            for context_file in self.contexts_dir.glob("*.json"):
                try:
                    with open(context_file, 'r', encoding='utf-8') as f:
                        context = json.load(f)
                        if context.get("selected_list"):
                            users_with_selected_list += 1
                except Exception as e:
                    logger.warning(f"Ошибка чтения файла контекста {context_file}: {e}")
        
        return {
            "total_users": total_users,
            "total_messages": total_messages,
            "users_with_selected_sheet": users_with_selected_sheet,
            "users_with_selected_list": users_with_selected_list,
            "users_with_pending_matches": users_with_pending_matches,
            "users_with_sheet_structure": users_with_sheet_structure
        }

