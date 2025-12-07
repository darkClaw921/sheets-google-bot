"""
Обработчик текстовых сообщений.
"""

import json
from aiogram import Router, F
from aiogram.types import Message
from loguru import logger

from services.sheets_service import get_sheets_service
from bot.keyboards.inline import get_matches_keyboard, get_confirmation_keyboard, get_sheets_list_keyboard, get_template_selection_keyboard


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
        service = await get_sheets_service()
        
        # ПРИОРИТЕТ 1: Проверяем, ожидается ли уточнение данных для валидации
        from services.pending_operations import get_pending_operations_manager
        from services.validation_service import get_validation_service
        
        pending_ops = get_pending_operations_manager()
        if pending_ops.is_awaiting_clarification(user_id):
            logger.info(f"Пользователь {user_id} отвечает на уточняющие вопросы")
            
            # Получаем состояние валидации
            validation_state = pending_ops.get_validation_state(user_id)
            if validation_state:
                validation_service = get_validation_service()
                
                table_type = validation_state["table_type"]
                operation_type = validation_state["operation_type"]
                missing_fields = validation_state["missing_fields"]
                collected_data = validation_state["collected_data"]
                
                # Определяем правильные field_definitions в зависимости от типа таблицы
                if table_type == "income_expense":
                    if operation_type == "income":
                        field_definitions = validation_service.INCOME_REQUIRED_FIELDS
                    else:
                        field_definitions = validation_service.EXPENSE_REQUIRED_FIELDS
                elif table_type == "inventory":
                    field_definitions = validation_service.INVENTORY_REQUIRED_FIELDS
                else:
                    field_definitions = {}
                
                # Дополняем данные из ответа пользователя через LLM
                openai_service = service.openai_service
                if openai_service:
                    # Получаем исходное сообщение пользователя для контекста
                    original_user_message = validation_state.get("user_message", "")
                    
                    # Используем LLM для извлечения данных с контекстом
                    extracted_data = await openai_service.extract_field_values_from_clarification(
                        user_message=user_text,
                        missing_fields=missing_fields,
                        collected_data=collected_data,
                        field_definitions=field_definitions,
                        table_type=table_type,
                        operation_type=operation_type,
                        original_user_message=original_user_message
                    )
                    
                    # Объединяем с уже собранными данными
                    merged_data = collected_data.copy()
                    merged_data.update(extracted_data)
                    logger.info(
                        f"LLM извлек {len(extracted_data)} полей из ответа пользователя {user_id}"
                    )
                else:
                    # Fallback на старый метод если LLM недоступен
                    logger.warning("OpenAIService недоступен, используем fallback метод")
                merged_data = validation_service.merge_collected_data(
                    existing_data=collected_data,
                    new_message=user_text,
                    missing_fields=missing_fields,
                    field_definitions=field_definitions
                )
                
                # Обновляем собранные данные
                pending_ops.update_collected_data(user_id, merged_data)
                
                # Проверяем, все ли поля собраны
                still_missing = [field for field in missing_fields if field not in merged_data]
                
                if still_missing:
                    # Все еще не хватает данных - задаем дополнительные вопросы
                    pending_ops.update_missing_fields(user_id, still_missing)
                    
                    questions = validation_service.generate_clarification_questions(
                        table_type=table_type,
                        operation_type=operation_type,
                        missing_fields=still_missing
                    )
                    
                    await message.answer(f"⚠️ {questions}")
                    logger.info(f"Запрошены дополнительные данные у пользователя {user_id}")
                    return
                
                # Все данные собраны - можно запрашивать подтверждение
                logger.success(f"Все данные для валидации собраны для пользователя {user_id}")
                
                # Получаем операции
                operations = pending_ops.get_operations(user_id)
                if operations:
                    # Формируем описания операций
                    descriptions = []
                    for op in operations:
                        descriptions.append(f"• {op.get('description', 'Операция')}")
                    
                    full_description = "\n".join(descriptions)
                    
                    # Сбрасываем флаг awaiting_clarification
                    operation_data = pending_ops.get_operation(user_id)
                    if operation_data:
                        pending_ops.add_operations_batch(
                            user_id=user_id,
                            operations=operation_data["operations"],
                            user_message=operation_data["user_message"],
                            awaiting_clarification=False  # Валидация пройдена
                        )
                    
                    # Показываем кнопки подтверждения
                    message_text = (
                        f"⚠️ Подтвердите выполнение операции:\n\n"
                        f"{full_description}\n\n"
                        f"📋 Собранные данные:\n"
                    )
                    
                    # Добавляем собранные данные в описание
                    field_names = validation_service.FIELD_NAMES_RU
                    for field_key, field_value in merged_data.items():
                        field_name = field_names.get(field_key, field_key)
                        message_text += f"  • {field_name}: {field_value}\n"
                    
                    keyboard = get_confirmation_keyboard()
                    await message.answer(message_text, reply_markup=keyboard)
                    logger.info(f"Показаны кнопки подтверждения пользователю {user_id} после сбора данных")
                    return
        
        # ПРИОРИТЕТ 2: Проверяем намерение создания листа из шаблона
        
        # Проверяем фразы типа "добавь новый лист ..." или "создай лист ..."
        import re
        # Паттерн для поиска начала имени листа после слова "лист"
        # Обрабатываем варианты:
        # - "создай новый лист название"
        # - "создай новый лист с названием название"
        # - "добавь лист название"
        text_lower = user_text.lower()
        
        # Ищем позицию после "лист" или "новый лист"
        pattern_base = r'(?:добавь|создай|сделай|создать|добавить)\s+(?:новый\s+)?лист\s+'
        match_base = re.search(pattern_base, text_lower)
        
        if match_base:
            # Находим позицию после "лист "
            start_pos = match_base.end()
            remaining_text = user_text[start_pos:]  # Используем оригинальный текст для сохранения регистра
            
            # Убираем фразы типа "с названием", "названием", "именем" и т.д.
            skip_patterns = [
                r'^с\s+названием\s+',
                r'^названием\s+',
                r'^именем\s+',
                r'^под\s+названием\s+',
            ]
            
            new_sheet_name = remaining_text.strip()
            for pattern in skip_patterns:
                new_sheet_name = re.sub(pattern, '', new_sheet_name, flags=re.IGNORECASE).strip()
            
            if new_sheet_name:
                logger.info(f"Обнаружено намерение создания листа '{new_sheet_name}' для пользователя {user_id} (исходный текст: '{user_text}')")
                
                # Проверяем наличие выбранной таблицы
                selected_sheet = service.conversation_manager.get_selected_sheet(user_id)
                if not selected_sheet:
                    await message.answer(
                        "⚠️ Для создания листа из шаблона необходимо сначала выбрать таблицу.\n\n"
                        "Используйте кнопку '📊 Все доступные таблицы' для выбора."
                    )
                    return
                
                # Получаем список шаблонов
                template_response = await service.get_template_sheets(user_id, selected_sheet["id"], new_sheet_name)
            
            try:
                template_data = json.loads(template_response)
                if isinstance(template_data, dict) and template_data.get("_type") == "template_selection_required":
                    templates = template_data.get("templates", [])
                    spreadsheet_title = template_data.get("spreadsheet_title", "")
                    
                    # Сохраняем данные для последующего использования
                    service.conversation_manager.set_pending_matches(user_id, {
                        "template_selection": True,
                        "spreadsheet_id": selected_sheet["id"],
                        "spreadsheet_title": spreadsheet_title,
                        "new_sheet_name": new_sheet_name,
                        "templates": templates
                    })
                    
                    # Показываем клавиатуру выбора шаблона
                    message_text = (
                        f"📋 Выберите шаблон для создания листа '{new_sheet_name}':\n\n"
                        f"Таблица: <b>{spreadsheet_title}</b>"
                    )
                    keyboard = get_template_selection_keyboard(templates=templates, user_id=user_id)
                    
                    await message.answer(message_text, reply_markup=keyboard, parse_mode="HTML")
                    logger.info(f"Показаны шаблоны для выбора пользователю {user_id}")
                    return
            except (json.JSONDecodeError, KeyError):
                # Если это не JSON или ошибка, отправляем как обычный ответ
                await message.answer(template_response)
                return
        
        # Получаем сервис и обрабатываем запрос с учетом контекста пользователя
        response = await service.process_user_request(user_id, user_text)
        
        # Проверяем, требуется ли подтверждение или есть множественные совпадения
        response_data = None
        try:
            response_data = json.loads(response)
            logger.debug(f"Ответ успешно распарсен как JSON: {type(response_data)}")
        except (json.JSONDecodeError, ValueError) as e:
            logger.debug(f"Ответ не является валидным JSON, пытаемся найти JSON внутри: {e}")
            # Если ответ не является валидным JSON, проверяем, не содержит ли он JSON объект внутри
            import re
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', response, re.DOTALL)
            if json_match:
                try:
                    response_data = json.loads(json_match.group(0))
                    logger.debug(f"Найден и распарсен JSON объект внутри ответа")
                except (json.JSONDecodeError, ValueError) as e2:
                    logger.debug(f"Не удалось распарсить найденный JSON: {e2}")
                    response_data = None
            else:
                logger.debug("JSON объект не найден в ответе")
                response_data = None
        
        if response_data:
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
            
            # Проверка на запрос уточнения данных (валидация)
            if isinstance(response_data, dict) and response_data.get("_type") == "clarification_required":
                message_text = f"⚠️ {response_data.get('message', 'Требуется дополнительная информация')}"
                
                await message.answer(message_text)
                logger.info(f"Запрошены уточняющие данные у пользователя {user_id}")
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
                    
                    # Повторно проверяем ответ после ретрая
                    try:
                        retry_response_data = json.loads(response)
                        if isinstance(retry_response_data, dict) and retry_response_data.get("_type") == "clarification_required":
                            message_text = f"⚠️ {retry_response_data.get('message', 'Требуется дополнительная информация')}"
                            await message.answer(message_text)
                            logger.info(f"Запрошены уточняющие данные у пользователя {user_id} (после ретрая)")
                            return
                    except (json.JSONDecodeError, ValueError):
                        pass
        
        if not response_data:
            # Если ответ не является JSON, проверяем, не содержит ли он JSON объект с clarification_required
            import re
            # Ищем JSON объект с clarification_required (поддерживает многострочные и вложенные объекты)
            clarification_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*"_type"\s*:\s*"clarification_required"[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', response, re.DOTALL)
            if clarification_match:
                try:
                    clarification_data = json.loads(clarification_match.group(0))
                    if isinstance(clarification_data, dict) and clarification_data.get("_type") == "clarification_required":
                        message_text = f"⚠️ {clarification_data.get('message', 'Требуется дополнительная информация')}"
                        await message.answer(message_text)
                        logger.info(f"Запрошены уточняющие данные у пользователя {user_id} (из текста)")
                        return
                except (json.JSONDecodeError, ValueError) as e:
                    logger.debug(f"Не удалось распарсить clarification_required из текста: {e}")
                    # Если не удалось распарсить, проверяем наличие строки clarification_required в ответе
                    if '"clarification_required"' in response or "'clarification_required'" in response:
                        logger.warning(f"Обнаружен clarification_required в ответе, но не удалось распарсить JSON: {response[:200]}")
                        # Пытаемся извлечь message из текста напрямую
                        message_match = re.search(r'"message"\s*:\s*"([^"]+)"', response)
                        if message_match:
                            message_text = f"⚠️ {message_match.group(1)}"
                            await message.answer(message_text)
                            logger.info(f"Запрошены уточняющие данные у пользователя {user_id} (извлечено из текста)")
                            return
        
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
