"""
Обработчик текстовых сообщений.
"""

import json
from aiogram import Router, F
from aiogram.types import Message
from loguru import logger

from services.sheets_service import get_sheets_service
from bot.keyboards.inline import get_matches_keyboard, get_confirmation_keyboard, get_sheets_list_keyboard


router = Router()


@router.message(F.text)
async def handle_text_message(message: Message):
    """
    Обработчик текстовых сообщений
    
    Args:
        message: Текстовое сообщение от пользователя
    """
    user_text = message.text
    user_id = message.from_user.id
    
    logger.info(f"Обработка текста от {user_id}: {user_text[:50]}...")
    
    # Отправляем "печатает..."
    await message.bot.send_chat_action(
        chat_id=message.chat.id,
        action="typing"
    )
    
    try:
        # Получаем сервис и обрабатываем запрос с учетом контекста пользователя
        service = await get_sheets_service()
        response = await service.process_user_request(user_id, user_text)
        
        # Проверяем, требуется ли подтверждение или есть множественные совпадения
        try:
            response_data = json.loads(response)
            
            # Проверка на запрос подтверждения
            if isinstance(response_data, dict) and response_data.get("_type") == "confirmation_required":
                message_text = (
                    f"⚠️ {response_data.get('message', 'Подтвердите операцию')}\n\n"
                    f"{response_data.get('description', 'Операция изменит данные в таблице')}"
                )
                
                keyboard = get_confirmation_keyboard()
                
                await message.answer(message_text, reply_markup=keyboard)
                logger.info(f"Запрошено подтверждение операции для пользователя {user_id}")
                return
            
            # Проверка на множественные совпадения
            if isinstance(response_data, dict) and response_data.get("_type") == "multiple_matches":
                # Показываем кнопки с вариантами
                matches = response_data.get("matches", [])
                message_text = (
                    f"🔍 {response_data.get('message', 'Найдено несколько совпадений')}\n\n"
                    f"Пожалуйста, выберите нужный вариант:"
                )
                
                # Сохраняем данные о совпадениях в ConversationManager
                service.conversation_manager.set_pending_matches(user_id, {
                    "matches": matches,
                    "spreadsheet_id": response_data.get("spreadsheet_id", ""),
                    "sheet_name": response_data.get("sheet_name", ""),
                    "search_column": response_data.get("search_column", ""),
                    "update_column": response_data.get("update_column", ""),
                    "new_value": response_data.get("new_value")
                })
                
                keyboard = get_matches_keyboard(matches=matches, user_id=user_id)
                
                await message.answer(message_text, reply_markup=keyboard)
                logger.info(f"Показаны варианты выбора для пользователя {user_id}")
                return
            
            # Проверка на необходимость выбора листа
            if isinstance(response_data, dict) and response_data.get("_type") == "sheet_selection_required":
                # Показываем кнопки с листами для выбора
                sheets = response_data.get("sheets", [])
                spreadsheet_id = response_data.get("spreadsheet_id", "")
                spreadsheet_title = response_data.get("spreadsheet_title", "")
                message_text = (
                    f"⚠️ {response_data.get('message', 'Не удалось найти указанный лист')}\n\n"
                    f"Таблица: <b>{spreadsheet_title}</b>\n\n"
                    f"Выберите нужный лист:"
                )
                
                # Сохраняем данные о выборе листа (включая список листов и исходный запрос)
                service.conversation_manager.set_pending_matches(user_id, {
                    "sheet_selection": True,
                    "spreadsheet_id": spreadsheet_id,
                    "spreadsheet_title": spreadsheet_title,
                    "sheets": sheets,  # Сохраняем список листов
                    "user_message": user_text,  # Сохраняем исходный запрос пользователя
                    "function_name": response_data.get("function_name", ""),
                    "function_args": response_data.get("function_args", {}),
                    "original_error": response_data.get("original_error", "")
                })
                
                keyboard = get_sheets_list_keyboard(sheets=sheets, spreadsheet_id=spreadsheet_id, user_id=user_id)
                
                await message.answer(message_text, reply_markup=keyboard, parse_mode="HTML")
                logger.info(f"Показаны листы для выбора пользователю {user_id}")
                return

            # Если это JSON без _type, но похоже на параметры инструмента — просим LLM вызвать инструмент
            if isinstance(response_data, dict) and not response_data.get("_type"):
                has_tool_params = (
                    "spreadsheet_id" in response_data or
                    "search_value" in response_data or
                    "searched_value" in response_data or
                    "column_letter" in response_data or
                    "update_column" in response_data or
                    "range_name" in response_data
                )
                if has_tool_params:
                    logger.info("Обнаружен JSON с параметрами инструмента без _type, переотправляю запрос в LLM для корректного вызова инструмента")
                    # Подставляем недостающие обязательные поля из контекста перед повтором
                    if "spreadsheet_id" not in response_data or not response_data.get("spreadsheet_id"):
                        selected_sheet = service.conversation_manager.get_selected_sheet(user_id)
                        if selected_sheet:
                            response_data["spreadsheet_id"] = selected_sheet["id"]
                            logger.debug(f"Добавлен spreadsheet_id из контекста: {selected_sheet['id']}")
                    if "sheet_name" not in response_data or not response_data.get("sheet_name"):
                        selected_list = service.conversation_manager.get_selected_list(user_id)
                        if selected_list:
                            response_data["sheet_name"] = selected_list
                            logger.debug(f"Добавлен sheet_name из контекста: {selected_list}")
                    
                    retry_user_message = (
                        f"{user_text}\n\n"
                        "Вы вернули JSON с параметрами инструмента. "
                        "Вызови нужный инструмент через function calling без текста, с явными search_column/column_letter и обязательными spreadsheet_id и sheet_name."
                    )
                    retry_response = await service.process_user_request(user_id, retry_user_message)
                    
                    # Рекурсивно обрабатываем ответ повторно через тот же поток
                    try:
                        retry_data = json.loads(retry_response)
                        # Переприсвоим response_data и продолжим обработку ниже, если это спец-тип
                        if isinstance(retry_data, dict) and retry_data.get("_type"):
                            response_data = retry_data
                            response = retry_response
                            # Повторно пройдем проверки, чтобы показать клавиатуры/подтверждения
                            if response_data.get("_type") == "confirmation_required":
                                message_text = (
                                    f"⚠️ {response_data.get('message', 'Подтвердите операцию')}\n\n"
                                    f"{response_data.get('description', 'Операция изменит данные в таблице')}"
                                )
                                keyboard = get_confirmation_keyboard()
                                await message.answer(message_text, reply_markup=keyboard)
                                logger.info(f"Запрошено подтверждение операции для пользователя {user_id} (после ретрая)")
                                return
                            if response_data.get("_type") == "multiple_matches":
                                matches = response_data.get("matches", [])
                                message_text = (
                                    f"🔍 {response_data.get('message', 'Найдено несколько совпадений')}\n\n"
                                    f"Пожалуйста, выберите нужный вариант:"
                                )
                                service.conversation_manager.set_pending_matches(user_id, {
                                    "matches": matches,
                                    "spreadsheet_id": response_data.get("spreadsheet_id", ""),
                                    "sheet_name": response_data.get("sheet_name", ""),
                                    "search_column": response_data.get("search_column", ""),
                                    "update_column": response_data.get("update_column", ""),
                                    "new_value": response_data.get("new_value")
                                })
                                keyboard = get_matches_keyboard(matches=matches, user_id=user_id)
                                await message.answer(message_text, reply_markup=keyboard)
                                logger.info(f"Показаны варианты выбора для пользователя {user_id} (после ретрая)")
                                return
                            if response_data.get("_type") == "sheet_selection_required":
                                sheets = response_data.get("sheets", [])
                                spreadsheet_id = response_data.get("spreadsheet_id", "")
                                spreadsheet_title = response_data.get("spreadsheet_title", "")
                                message_text = (
                                    f"⚠️ {response_data.get('message', 'Не удалось найти указанный лист')}\n\n"
                                    f"Таблица: <b>{spreadsheet_title}</b>\n\n"
                                    f"Выберите нужный лист:"
                                )
                                service.conversation_manager.set_pending_matches(user_id, {
                                    "sheet_selection": True,
                                    "spreadsheet_id": spreadsheet_id,
                                    "spreadsheet_title": spreadsheet_title,
                                    "sheets": sheets,
                                    "user_message": retry_user_message,
                                    "function_name": response_data.get("function_name", ""),
                                    "function_args": response_data.get("function_args", {}),
                                    "original_error": response_data.get("original_error", "")
                                })
                                keyboard = get_sheets_list_keyboard(sheets=sheets, spreadsheet_id=spreadsheet_id, user_id=user_id)
                                await message.answer(message_text, reply_markup=keyboard, parse_mode="HTML")
                                logger.info(f"Показаны листы для выбора пользователю {user_id} (после ретрая)")
                                return
                    except (json.JSONDecodeError, ValueError, TypeError):
                        pass
                    
                    # Если не получилось распарсить спец-тип, отправляем ответ как есть
                    response = retry_response
        except (json.JSONDecodeError, KeyError):
            # Обычный текстовый ответ
            pass
        
        # Отправляем обычный ответ
        await message.answer(response)
        
        logger.success(f"Запрос от {user_id} успешно обработан")
        
    except Exception as e:
        logger.error(f"Ошибка обработки сообщения от {user_id}: {e}")
        
        error_message = (
            "😔 Произошла ошибка при обработке вашего запроса.\n"
            "Пожалуйста, попробуйте переформулировать или обратитесь к /start для помощи."
        )
        
        await message.answer(error_message)
