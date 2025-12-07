"""
Inline клавиатуры для бота.
"""

from typing import List, Dict, Any
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def get_help_keyboard() -> InlineKeyboardMarkup:
    """
    Клавиатура с кнопками помощи
    
    Returns:
        Inline клавиатура
    """
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Все доступные таблицы",
                    callback_data="list_all_spreadsheets"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Возможности",
                    callback_data="capabilities"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❓ Примеры запросов",
                    callback_data="examples"
                )
            ]
        ]
    )
    return keyboard


def get_spreadsheets_keyboard(spreadsheets: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """
    Клавиатура со списком таблиц для выбора
    
    Args:
        spreadsheets: Список таблиц с полями 'id' и 'name'
    
    Returns:
        Inline клавиатура с кнопками таблиц
    """
    buttons = []
    
    # Создаем кнопки для каждой таблицы (максимум 20, чтобы не перегружать)
    for idx, sheet in enumerate(spreadsheets[:20]):
        sheet_name = sheet.get('name', 'Без названия')
        sheet_id = sheet.get('id', '')
        
        # Ограничиваем длину названия для кнопки
        if len(sheet_name) > 40:
            sheet_name = sheet_name[:37] + '...'
        
        buttons.append([
            InlineKeyboardButton(
                text=f"📄 {sheet_name}",
                callback_data=f"select_sheet:{sheet_id}"
            )
        ])
    
    # Если таблиц больше 20, добавляем информацию
    if len(spreadsheets) > 20:
        buttons.append([
            InlineKeyboardButton(
                text=f"ℹ️ Показано {len(buttons)} из {len(spreadsheets)} таблиц",
                callback_data="info_more_sheets"
            )
        ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    return keyboard


def get_matches_keyboard(matches: List[Dict[str, Any]], user_id: int) -> InlineKeyboardMarkup:
    """
    Клавиатура с вариантами совпадений для выбора
    
    Args:
        matches: Список найденных совпадений
        user_id: ID пользователя (используется для формирования короткого callback_data)
    
    Returns:
        Inline клавиатура с кнопками вариантов
    """
    buttons = []
    
    for idx, match in enumerate(matches[:10]):  # Максимум 10 вариантов
        row = match.get("row", 0)
        search_cell = match.get("search_cell_value", "")
        update_cell = match.get("update_cell_value", "")
        
        # Формируем текст кнопки
        button_text = f"Строка {row}: {search_cell}"
        if update_cell:
            button_text += f" (текущее: {update_cell})"
        
        # Ограничиваем длину
        if len(button_text) > 50:
            button_text = button_text[:47] + "..."
        
        # Короткий callback_data - только user_id и индекс совпадения
        # Данные хранятся в ConversationManager
        callback_data = f"match:{user_id}:{idx}"
        
        buttons.append([
            InlineKeyboardButton(
                text=button_text,
                callback_data=callback_data
            )
        ])
    
    if len(matches) > 10:
        buttons.append([
            InlineKeyboardButton(
                text=f"ℹ️ Показано 10 из {len(matches)} вариантов",
                callback_data="info_more_matches"
            )
        ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    return keyboard


def get_confirmation_keyboard() -> InlineKeyboardMarkup:
    """
    Клавиатура для подтверждения операции
    
    Returns:
        Inline клавиатура с кнопками подтверждения и отмены
    """
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Одобрить",
                    callback_data="confirm_operation"
                ),
                InlineKeyboardButton(
                    text="❌ Отмена",
                    callback_data="cancel_operation"
                )
            ]
        ]
    )
    return keyboard


def get_sheets_list_keyboard(sheets: List[Dict[str, Any]], spreadsheet_id: str, user_id: int) -> InlineKeyboardMarkup:
    """
    Клавиатура со списком листов таблицы для выбора
    
    Args:
        sheets: Список листов с полями 'title' и 'id'
        spreadsheet_id: ID таблицы
        user_id: ID пользователя (для формирования короткого callback_data)
    
    Returns:
        Inline клавиатура с кнопками листов
    """
    buttons = []
    
    # Создаем кнопки для каждого листа (максимум 20, чтобы не перегружать)
    for idx, sheet in enumerate(sheets[:20]):
        sheet_name = sheet.get('title', 'Без названия')
        
        # Ограничиваем длину названия для кнопки
        if len(sheet_name) > 40:
            sheet_name = sheet_name[:37] + '...'
        
        # Используем короткий callback_data: user_id:sheet_index
        # Данные о листах хранятся в ConversationManager
        callback_data = f"select_list:{user_id}:{idx}"
        
        buttons.append([
            InlineKeyboardButton(
                text=f"📄 {sheet_name}",
                callback_data=callback_data
            )
        ])
    
    # Если листов больше 20, добавляем информацию
    if len(sheets) > 20:
        buttons.append([
            InlineKeyboardButton(
                text=f"ℹ️ Показано {len(buttons)} из {len(sheets)} листов",
                callback_data="info_more_lists"
            )
        ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    return keyboard


def get_template_selection_keyboard(templates: List[Dict[str, Any]], user_id: int) -> InlineKeyboardMarkup:
    """
    Клавиатура со списком шаблонов для выбора
    
    Args:
        templates: Список листов-шаблонов с полями 'title' и 'id'
        user_id: ID пользователя (для формирования короткого callback_data)
    
    Returns:
        Inline клавиатура с кнопками шаблонов
    """
    buttons = []
    
    # Создаем кнопки для каждого шаблона (максимум 20)
    for idx, template in enumerate(templates[:20]):
        template_name = template.get("title", "Без названия")
        
        # Ограничиваем длину названия для кнопки
        if len(template_name) > 40:
            template_name = template_name[:37] + '...'
        
        # Используем короткий callback_data: user_id:template_index
        # Данные о шаблонах хранятся в ConversationManager
        callback_data = f"select_template:{user_id}:{idx}"
        
        buttons.append([
            InlineKeyboardButton(
                text=f"📋 {template_name}",
                callback_data=callback_data
            )
        ])
    
    # Если шаблонов больше 20, добавляем информацию
    if len(templates) > 20:
        buttons.append([
            InlineKeyboardButton(
                text=f"ℹ️ Показано {len(buttons)} из {len(templates)} шаблонов",
                callback_data="info_more_templates"
            )
        ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    return keyboard
