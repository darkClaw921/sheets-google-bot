"""
Обработчик команды /start.
"""

import json
from aiogram import Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery
from aiogram.filters.callback_data import CallbackData
from loguru import logger

from bot.keyboards.inline import get_help_keyboard, get_spreadsheets_keyboard
from services.sheets_service import get_sheets_service
from services.mcp_client import get_mcp_client


router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    """
    Обработчик команды /start
    
    Args:
        message: Сообщение от пользователя
    """
    logger.info(f"Пользователь {message.from_user.id} запустил бота")
    
    welcome_text = (
        f"👋 Привет, {message.from_user.first_name}!\n\n"
        "Я бот для работы с Google Sheets. Я помогу тебе:\n"
        "• Создавать новые таблицы\n"
        "• Добавлять и изменять данные\n"
        "• Читать информацию из таблиц\n"
        "• Выполнять другие операции\n\n"
        "Просто напиши мне что нужно сделать на обычном языке, "
        "и я выполню операцию!\n\n"
        "Например:\n"
        "• Создай таблицу 'Продажи'\n"
        "• Покажи список моих таблиц\n"
        "• Добавь в таблицу строку с данными...\n\n"
        "💡 Я запоминаю контекст разговора! Если упомянул таблицу, "
        "можешь продолжать работать с ней без повторного указания ID.\n\n"
        "Команды:\n"
        "/clear_context - очистить контекст диалога"
    )
    
    await message.answer(
        welcome_text,
        reply_markup=get_help_keyboard()
    )


@router.message(Command("clear_context"))
async def cmd_clear_context(message: Message):
    """
    Обработчик команды /clear_context - очистка истории диалога
    
    Args:
        message: Сообщение от пользователя
    """
    user_id = message.from_user.id
    logger.info(f"Пользователь {user_id} запросил очистку контекста")
    
    try:
        service = await get_sheets_service()
        service.clear_user_context(user_id)
        
        await message.answer(
            "🗑 Контекст диалога очищен!\n\n"
            "Теперь я не помню предыдущий разговор и буду работать с новым контекстом."
        )
        
    except Exception as e:
        logger.error(f"Ошибка очистки контекста для {user_id}: {e}")
        await message.answer("Произошла ошибка при очистке контекста")


@router.callback_query(lambda c: c.data == "list_all_spreadsheets")
async def list_all_spreadsheets(callback: CallbackQuery):
    """
    Показать все доступные таблицы с кнопками для выбора
    
    Args:
        callback: Callback query
    """
    try:
        await callback.answer()
        await callback.message.answer("🔍 Ищу все доступные таблицы...")
        
        user_id = callback.from_user.id
        service = await get_sheets_service()
        
        # Получаем MCP клиент и вызываем напрямую list_all_spreadsheets
        from services.mcp_client import get_mcp_client
        mcp_client = await get_mcp_client()
        
        result = await mcp_client.call_tool("list_all_spreadsheets", {})
        
        logger.debug(f"Результат от MCP: {result}")
        
        # Парсим результат
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except json.JSONDecodeError as e:
                logger.error(f"Ошибка парсинга JSON: {e}, raw result: {result}")
                await callback.message.answer("😔 Ошибка обработки ответа от сервера")
                return
        
        # Проверяем наличие spreadsheets в результате
        if "spreadsheets" in result:
            spreadsheets = result["spreadsheets"]
            
            # Нормализуем данные: MCP сервер возвращает "title", а клавиатура ожидает "name"
            normalized_spreadsheets = []
            for sheet in spreadsheets:
                normalized_spreadsheets.append({
                    "id": sheet.get("id", ""),
                    "name": sheet.get("title", sheet.get("name", "Без названия")),
                    "url": sheet.get("url", "")
                })
            
            if len(normalized_spreadsheets) == 0:
                await callback.message.answer(
                    "📭 У вас пока нет доступных таблиц.\n\n"
                    "Попросите меня создать новую таблицу!"
                )
                return
            
            # Формируем сообщение со списком
            message_text = f"📊 Найдено таблиц: {len(normalized_spreadsheets)}\n\n"
            message_text += "Выберите таблицу для работы:"
            
            # Создаем клавиатуру с кнопками таблиц
            keyboard = get_spreadsheets_keyboard(normalized_spreadsheets)
            
            await callback.message.answer(message_text, reply_markup=keyboard)
        elif "error" in result:
            error_msg = result.get("error", "Неизвестная ошибка")
            logger.error(f"Ошибка от MCP сервера: {error_msg}")
            await callback.message.answer(f"😔 Ошибка: {error_msg}")
        else:
            logger.error(f"Неожиданный формат ответа: {result}")
            await callback.message.answer(f"😔 Ошибка: Неожиданный формат ответа от сервера")
        
    except Exception as e:
        logger.error(f"Ошибка получения списка таблиц: {e}")
        await callback.message.answer(
            "😔 Произошла ошибка при получении списка таблиц"
        )


@router.callback_query(lambda c: c.data.startswith("select_sheet:"))
async def select_spreadsheet(callback: CallbackQuery):
    """
    Обработчик выбора конкретной таблицы
    
    Args:
        callback: Callback query
    """
    try:
        # Извлекаем ID таблицы из callback_data
        sheet_id = callback.data.split(":", 1)[1]
        user_id = callback.from_user.id
        
        await callback.answer("✅ Таблица выбрана!")
        
        # Получаем информацию о таблице
        from services.mcp_client import get_mcp_client
        mcp_client = await get_mcp_client()
        
        # Используем list_sheets для получения названия таблицы
        result = await mcp_client.call_tool("list_sheets", {"spreadsheet_id": sheet_id})
        
        logger.debug(f"Результат list_sheets: {result}")
        
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except json.JSONDecodeError as e:
                logger.error(f"Ошибка парсинга JSON в select_spreadsheet: {e}")
                result = {}
        
        sheet_name = "Таблица"
        if "spreadsheet_title" in result:
            sheet_name = result.get("spreadsheet_title", sheet_name)
        elif "error" in result:
            logger.warning(f"Ошибка получения информации о таблице: {result.get('error')}")
            # Используем ID как название, если не удалось получить название
            sheet_name = f"Таблица ({sheet_id[:8]}...)"
        
        # Сохраняем выбранную таблицу в контекст пользователя
        service = await get_sheets_service()
        service.conversation_manager.set_selected_sheet(user_id, sheet_id, sheet_name)
        
        await callback.message.answer(
            f"✅ Вы выбрали таблицу: <b>{sheet_name}</b>\n\n"
            f"ID: <code>{sheet_id}</code>\n\n"
            f"Теперь все запросы будут применяться к этой таблице, "
            f"если вы не укажете другую.\n\n"
            f"Что хотите сделать с этой таблицей?",
            parse_mode="HTML"
        )
        
    except Exception as e:
        logger.error(f"Ошибка выбора таблицы: {e}")
        await callback.answer("❌ Ошибка при выборе таблицы", show_alert=True)


@router.callback_query(lambda c: c.data == "info_more_sheets")
async def info_more_sheets(callback: CallbackQuery):
    """
    Информация о том, что показаны не все таблицы
    
    Args:
        callback: Callback query
    """
    await callback.answer(
        "Показаны первые 20 таблиц. Для работы с другими таблицами "
        "укажите ID или название в сообщении.",
        show_alert=True
    )


@router.callback_query(lambda c: c.data.startswith("match:"))
async def select_match_and_update(callback: CallbackQuery):
    """
    Обработчик выбора конкретного варианта совпадения и обновления
    
    Args:
        callback: Callback query с короткими данными: user_id:match_index
    """
    try:
        await callback.answer("⏳ Обновляю данные...")
        
        # Парсим данные из callback_data
        parts = callback.data.split(":")
        if len(parts) < 3:
            await callback.message.answer("❌ Ошибка: неверный формат данных")
            return
        
        user_id = int(parts[1])
        match_index = int(parts[2])
        
        # Проверяем что это тот же пользователь
        if user_id != callback.from_user.id:
            await callback.answer("❌ Эта кнопка не для вас", show_alert=True)
            return
        
        # Получаем сохраненные данные о совпадениях
        service = await get_sheets_service()
        pending_data = service.conversation_manager.get_pending_matches(user_id)
        
        if not pending_data:
            await callback.message.answer(
                "❌ Данные о совпадениях устарели. Пожалуйста, повторите запрос."
            )
            return
        
        matches = pending_data.get("matches", [])
        if match_index >= len(matches):
            await callback.message.answer("❌ Неверный индекс совпадения")
            return
        
        selected_match = matches[match_index]
        row_number = selected_match.get("row")
        
        spreadsheet_id = pending_data.get("spreadsheet_id")
        sheet_name = pending_data.get("sheet_name")
        update_column = pending_data.get("update_column")
        new_value = pending_data.get("new_value")
        
        # Вызываем инструмент для обновления
        from services.mcp_client import get_mcp_client
        mcp_client = await get_mcp_client()
        
        result = await mcp_client.call_tool(
            "update_cell_by_row",
            {
                "spreadsheet_id": spreadsheet_id,
                "sheet_name": sheet_name,
                "row_number": row_number,
                "update_column": update_column,
                "new_value": new_value
            }
        )
        
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except:
                result = {"raw": result}
        
        if isinstance(result, dict) and result.get("success"):
            old_value = result.get("old_value", "не указано")
            success_message = (
                f"✅ Данные успешно обновлены!\n\n"
                f"📊 Таблица: {result.get('spreadsheet_title', '')}\n"
                f"📄 Лист: {result.get('sheet_title', '')}\n"
                f"📍 Ячейка: {result.get('update_cell', '')}\n"
                f"📝 Старое значение: {old_value}\n"
                f"✨ Новое значение: {result.get('new_value', '')}"
            )
            
            await callback.message.answer(success_message)
            
            # Сохраняем результат в историю диалога
            # Получаем исходное сообщение пользователя из pending_operations если есть
            from services.pending_operations import get_pending_operations_manager
            pending_ops = get_pending_operations_manager()
            operation = pending_ops.get_operation(user_id)
            
            if operation:
                # Сохраняем исходное сообщение пользователя
                user_message = operation.get("user_message", "")
                if user_message:
                    service.conversation_manager.add_message(user_id, "user", user_message)
                
                # Удаляем операцию после успешного выполнения
                pending_ops.remove_operation(user_id)
            
            # Сохраняем результат операции
            service.conversation_manager.add_message(user_id, "assistant", success_message)
            
            # Очищаем сохраненные данные о совпадениях
            service.conversation_manager.clear_pending_matches(user_id)
        else:
            error_msg = result.get("error", "Неизвестная ошибка") if isinstance(result, dict) else str(result)
            await callback.message.answer(f"❌ Ошибка при обновлении: {error_msg}")
        
    except Exception as e:
        logger.error(f"Ошибка выбора варианта: {e}")
        await callback.answer("❌ Ошибка при обновлении данных", show_alert=True)


@router.callback_query(lambda c: c.data == "info_more_matches")
async def info_more_matches(callback: CallbackQuery):
    """
    Информация о том, что показаны не все варианты совпадений
    
    Args:
        callback: Callback query
    """
    await callback.answer(
        "Показаны первые 10 вариантов. Уточните поисковый запрос для более точного результата.",
        show_alert=True
    )


@router.callback_query(lambda c: c.data.startswith("select_list:"))
async def select_sheet_list(callback: CallbackQuery):
    """
    Обработчик выбора конкретного листа из списка
    
    Args:
        callback: Callback query с данными: user_id:sheet_index
    """
    try:
        await callback.answer("⏳ Выполняю операцию с выбранным листом...")
        
        # Парсим данные из callback_data
        parts = callback.data.split(":")
        if len(parts) < 3:
            await callback.message.answer("❌ Ошибка: неверный формат данных")
            return
        
        callback_user_id = int(parts[1])
        sheet_index = int(parts[2])
        user_id = callback.from_user.id
        
        # Проверяем что это тот же пользователь
        if callback_user_id != user_id:
            await callback.answer("❌ Эта кнопка не для вас", show_alert=True)
            return
        
        # Получаем сохраненные данные о выборе листа
        service = await get_sheets_service()
        pending_data = service.conversation_manager.get_pending_matches(user_id)
        
        if not pending_data or not pending_data.get("sheet_selection"):
            await callback.message.answer("❌ Данные о выборе листа устарели. Пожалуйста, повторите запрос.")
            return
        
        # Получаем список листов из сохраненных данных
        sheets = pending_data.get("sheets", [])
        if sheet_index >= len(sheets):
            await callback.message.answer("❌ Неверный индекс листа")
            return
        
        selected_sheet = sheets[sheet_index]
        sheet_name = selected_sheet.get("title", "")
        spreadsheet_id = pending_data.get("spreadsheet_id", "")
        
        logger.info(f"Пользователь {user_id} выбрал лист '{sheet_name}' (индекс {sheet_index}) в таблице {spreadsheet_id}")
        
        # Сохраняем выбранный лист в контекст
        service.conversation_manager.set_selected_list(user_id, sheet_name)
        
        # Отправляем сообщение об анализе
        await callback.message.answer("⏳ Анализирую структуру листа таблицы...")
        
        # Обновляем структуру выбранного листа
        await service.update_sheet_structure_for_selected_list(user_id)
        
        if pending_data.get("sheet_selection"):
            # Проверяем, есть ли сохраненный запрос пользователя для выполнения
            user_message = pending_data.get("user_message")
            
            if user_message:
                # Есть исходный запрос пользователя - выполняем его с выбранным листом
                logger.info(f"Выполняем исходный запрос пользователя {user_id} с выбранным листом '{sheet_name}'")
                
                # Сохраняем сообщение пользователя в историю ПЕРЕД обработкой
                service.conversation_manager.add_message(user_id, "user", user_message)
                
                # Очищаем сохраненные данные перед выполнением запроса
                service.conversation_manager.clear_pending_matches(user_id)
                
                # Выполняем исходный запрос пользователя (теперь с выбранным листом)
                # Указываем skip_user_message_save=True, так как сообщение уже сохранено выше
                try:
                    result = await service.process_user_request(user_id, user_message, skip_user_message_save=True)
                    
                    # Проверяем тип ответа и обрабатываем специальные форматы
                    try:
                        import json
                        result_data = json.loads(result)
                        
                        # Проверка на запрос подтверждения
                        if isinstance(result_data, dict) and result_data.get("_type") == "confirmation_required":
                            from bot.keyboards.inline import get_confirmation_keyboard
                            message_text = (
                                f"⚠️ {result_data.get('message', 'Подтвердите операцию')}\n\n"
                                f"{result_data.get('description', 'Операция изменит данные в таблице')}"
                            )
                            keyboard = get_confirmation_keyboard()
                            await callback.message.answer(message_text, reply_markup=keyboard)
                            # Сохраняем ответ ассистента в историю
                            service.conversation_manager.add_message(user_id, "assistant", message_text)
                            logger.info(f"Запрошено подтверждение операции для пользователя {user_id}")
                            return
                        
                        # Проверка на множественные совпадения
                        if isinstance(result_data, dict) and result_data.get("_type") == "multiple_matches":
                            from bot.keyboards.inline import get_matches_keyboard
                            matches = result_data.get("matches", [])
                            message_text = (
                                f"🔍 {result_data.get('message', 'Найдено несколько совпадений')}\n\n"
                                f"Пожалуйста, выберите нужный вариант:"
                            )
                            
                            # Сохраняем данные о совпадениях
                            service.conversation_manager.set_pending_matches(user_id, {
                                "matches": matches,
                                "spreadsheet_id": result_data.get("spreadsheet_id", ""),
                                "sheet_name": result_data.get("sheet_name", ""),
                                "search_column": result_data.get("search_column", ""),
                                "update_column": result_data.get("update_column", ""),
                                "new_value": result_data.get("new_value")
                            })
                            
                            keyboard = get_matches_keyboard(matches=matches, user_id=user_id)
                            await callback.message.answer(message_text, reply_markup=keyboard)
                            # Сохраняем ответ ассистента в историю
                            service.conversation_manager.add_message(user_id, "assistant", message_text)
                            logger.info(f"Показаны варианты выбора для пользователя {user_id}")
                            return
                        
                        # Проверка на необходимость выбора листа (не должно произойти, но на всякий случай)
                        if isinstance(result_data, dict) and result_data.get("_type") == "sheet_selection_required":
                            await callback.message.answer("❌ Произошла ошибка при выполнении запроса")
                            return
                        
                        # Если это JSON с параметрами инструмента (без _type), автоматически вызываем инструмент
                        if isinstance(result_data, dict) and not result_data.get("_type"):
                            # Проверяем, похоже ли это на параметры инструмента
                            has_tool_params = (
                                "spreadsheet_id" in result_data or 
                                "search_value" in result_data or 
                                "searched_value" in result_data or
                                "column_letter" in result_data or
                                "update_column" in result_data
                            )
                            if has_tool_params:
                                logger.info(
                                    f"Обнаружен JSON с параметрами инструмента, автоматически вызываю инструмент: {result[:200]}... "
                                    f"Пользователь: {user_id}"
                                )
                                
                                # Сохраняем ответ ассистента (JSON с параметрами) в историю перед автоматическим вызовом
                                service.conversation_manager.add_message(user_id, "assistant", result)
                                
                                # Определяем инструмент по параметрам
                                function_name = None
                                function_args = result_data.copy()
                                
                                # Сначала добавляем недостающие параметры из контекста пользователя
                                if "spreadsheet_id" not in function_args or not function_args.get("spreadsheet_id"):
                                    selected_sheet = service.conversation_manager.get_selected_sheet(user_id)
                                    if selected_sheet:
                                        function_args["spreadsheet_id"] = selected_sheet["id"]
                                        logger.debug(f"Добавлен spreadsheet_id из контекста: {selected_sheet['id']}")
                                
                                if "sheet_name" not in function_args or not function_args.get("sheet_name"):
                                    selected_list = service.conversation_manager.get_selected_list(user_id)
                                    if selected_list:
                                        function_args["sheet_name"] = selected_list
                                        logger.debug(f"Добавлен sheet_name из контекста: {selected_list}")
                                
                                # Проверяем на find_and_update_cell_by_search
                                # Ключевые поля: search_value/searched_value, new_value, column_letter/update_column/column
                                has_search_value = "search_value" in function_args or "searched_value" in function_args
                                has_new_value = "new_value" in function_args
                                has_column = "column_letter" in function_args or "update_column" in function_args or "column" in function_args
                                has_spreadsheet_id = "spreadsheet_id" in function_args and function_args.get("spreadsheet_id")
                                has_sheet_name = "sheet_name" in function_args and function_args.get("sheet_name")
                                
                                if has_search_value and has_new_value and has_column and has_spreadsheet_id and has_sheet_name:
                                    function_name = "find_and_update_cell_by_search"
                                    # Нормализуем параметры
                                    if "column_letter" in function_args:
                                        function_args["update_column"] = function_args.pop("column_letter")
                                    elif "column" in function_args and "update_column" not in function_args:
                                        function_args["update_column"] = function_args.pop("column")
                                    if "searched_value" in function_args and "search_value" not in function_args:
                                        function_args["search_value"] = function_args.pop("searched_value")
                                    if "searched_column" in function_args and "search_column" not in function_args:
                                        function_args["search_column"] = function_args.pop("searched_column")
                                
                                # Проверяем на update_cells
                                elif has_spreadsheet_id and "range_name" in function_args and "values" in function_args:
                                    function_name = "update_cells"
                                
                                # Проверяем на add_rows
                                elif has_spreadsheet_id and "num_rows" in function_args:
                                    function_name = "add_rows"
                                
                                # Проверяем на update_cell_by_row
                                elif has_spreadsheet_id and has_sheet_name and "row" in function_args and has_new_value:
                                    function_name = "update_cell_by_row"
                                    if "column_letter" in function_args and "update_column" not in function_args:
                                        function_args["update_column"] = function_args.pop("column_letter")
                                    elif "column" in function_args and "update_column" not in function_args:
                                        function_args["update_column"] = function_args.pop("column")
                                
                                # Если определили инструмент, вызываем его автоматически
                                if function_name:
                                    # Проверяем наличие обязательных параметров перед вызовом
                                    if "spreadsheet_id" not in function_args or not function_args.get("spreadsheet_id"):
                                        logger.error(f"Не удалось определить spreadsheet_id для инструмента {function_name}")
                                        await callback.message.answer(
                                            "❌ Ошибка: не указана таблица. Пожалуйста, выберите таблицу сначала."
                                        )
                                        return
                                    
                                    if "sheet_name" not in function_args or not function_args.get("sheet_name"):
                                        logger.error(f"Не удалось определить sheet_name для инструмента {function_name}")
                                        await callback.message.answer(
                                            "❌ Ошибка: не указан лист. Пожалуйста, выберите лист сначала."
                                        )
                                        return
                                    if function_name == "find_and_update_cell_by_search":
                                        # search_column обязателен и зависит от конкретной таблицы/листа — требуем явное указание
                                        if "search_column" not in function_args or not function_args.get("search_column"):
                                            logger.warning("Нет search_column при авто-вызове find_and_update_cell_by_search, переотправляю запрос в LLM")
                                            # Повторно отправляем запрос в LLM с пометкой об отсутствии search_column,
                                            # чтобы он сам сформировал корректный вызов инструмента
                                            retry_user_message = (
                                                f"{user_message}\n\n"
                                                "Нет search_column при авто-вызове find_and_update_cell_by_search,"
                                                " повтори вызов инструмента с явной search_column."
                                            )
                                            # Сохраняем retry сообщение пользователя перед обработкой
                                            service.conversation_manager.add_message(user_id, "user", retry_user_message)
                                            retry_result = await service.process_user_request(user_id, retry_user_message, skip_user_message_save=True)
                                            try:
                                                import json
                                                retry_data = json.loads(retry_result)
                                                if isinstance(retry_data, dict):
                                                    rtype = retry_data.get("_type")
                                                    if rtype == "confirmation_required":
                                                        from bot.keyboards.inline import get_confirmation_keyboard
                                                        msg = (
                                                            f"⚠️ {retry_data.get('message', 'Подтвердите операцию')}\n\n"
                                                            f"{retry_data.get('description', 'Операция изменит данные в таблице')}"
                                                        )
                                                        await callback.message.answer(msg, reply_markup=get_confirmation_keyboard())
                                                        # Сохраняем ответ ассистента в историю
                                                        service.conversation_manager.add_message(user_id, "assistant", msg)
                                                        return
                                                    if rtype == "multiple_matches":
                                                        from bot.keyboards.inline import get_matches_keyboard
                                                        matches = retry_data.get("matches", [])
                                                        msg = (
                                                            f"🔍 {retry_data.get('message', 'Найдено несколько совпадений')}\n\n"
                                                            f"Пожалуйста, выберите нужный вариант:"
                                                        )
                                                        service.conversation_manager.set_pending_matches(user_id, {
                                                            "matches": matches,
                                                            "spreadsheet_id": retry_data.get("spreadsheet_id", ""),
                                                            "sheet_name": retry_data.get("sheet_name", ""),
                                                            "search_column": retry_data.get("search_column", ""),
                                                            "update_column": retry_data.get("update_column", ""),
                                                            "new_value": retry_data.get("new_value")
                                                        })
                                                        await callback.message.answer(msg, reply_markup=get_matches_keyboard(matches=matches, user_id=user_id))
                                                        # Сохраняем ответ ассистента в историю
                                                        service.conversation_manager.add_message(user_id, "assistant", msg)
                                                        return
                                                    if rtype == "sheet_selection_required":
                                                        sheets = retry_data.get("sheets", [])
                                                        spreadsheet_id = retry_data.get("spreadsheet_id", "")
                                                        spreadsheet_title = retry_data.get("spreadsheet_title", "")
                                                        msg = (
                                                            f"⚠️ {retry_data.get('message', 'Не удалось найти указанный лист')}\n\n"
                                                            f"Таблица: <b>{spreadsheet_title}</b>\n\n"
                                                            f"Выберите нужный лист:"
                                                        )
                                                        service.conversation_manager.set_pending_matches(user_id, {
                                                            "sheet_selection": True,
                                                            "spreadsheet_id": spreadsheet_id,
                                                            "spreadsheet_title": spreadsheet_title,
                                                            "sheets": sheets,
                                                            "user_message": retry_user_message,
                                                            "function_name": retry_data.get("function_name", ""),
                                                            "function_args": retry_data.get("function_args", {}),
                                                            "original_error": retry_data.get("original_error", "")
                                                        })
                                                        from bot.keyboards.inline import get_sheets_list_keyboard
                                                        await callback.message.answer(msg, reply_markup=get_sheets_list_keyboard(sheets=sheets, spreadsheet_id=spreadsheet_id, user_id=user_id), parse_mode="HTML")
                                                        return
                                            except (json.JSONDecodeError, ValueError, TypeError):
                                                pass
                                            await callback.message.answer(retry_result)
                                            # Сохраняем ответ ассистента в историю
                                            service.conversation_manager.add_message(user_id, "assistant", retry_result)
                                            return
                                    
                                    logger.info(f"Автоматически вызываю инструмент {function_name} с параметрами: {function_args}")
                                    
                                    try:
                                        # Получаем MCP клиент
                                        mcp_client = await get_mcp_client()
                                        
                                        # Вызываем инструмент
                                        tool_result = await mcp_client.call_tool(function_name, function_args)
                                        
                                        # Парсим результат
                                        if isinstance(tool_result, str):
                                            try:
                                                parsed_result = json.loads(tool_result)
                                            except:
                                                parsed_result = {"raw": tool_result}
                                        else:
                                            parsed_result = tool_result
                                        
                                        # Обрабатываем множественные совпадения для find_and_update_cell_by_search
                                        if function_name == "find_and_update_cell_by_search" and \
                                           isinstance(parsed_result, dict) and parsed_result.get("multiple_matches"):
                                            # Сохраняем данные о совпадениях
                                            service.conversation_manager.set_pending_matches(user_id, {
                                                "matches": parsed_result.get("matches", []),
                                                "spreadsheet_id": function_args.get("spreadsheet_id", ""),
                                                "sheet_name": function_args.get("sheet_name", ""),
                                                "search_column": parsed_result.get("searched_column") or function_args.get("search_column", ""),
                                                "update_column": parsed_result.get("update_column") or function_args.get("update_column", ""),
                                                "new_value": function_args.get("new_value")
                                            })
                                            
                                            from bot.keyboards.inline import get_matches_keyboard
                                            matches = parsed_result.get("matches", [])
                                            message_text = (
                                                f"🔍 {parsed_result.get('message', 'Найдено несколько совпадений')}\n\n"
                                                f"Пожалуйста, выберите нужный вариант:"
                                            )
                                            keyboard = get_matches_keyboard(matches=matches, user_id=user_id)
                                            await callback.message.answer(message_text, reply_markup=keyboard)
                                            # Сохраняем ответ ассистента в историю
                                            service.conversation_manager.add_message(user_id, "assistant", message_text)
                                            logger.info(f"Показаны варианты выбора для пользователя {user_id}")
                                            return
                                        
                                        # Обрабатываем успешный результат
                                        if isinstance(parsed_result, dict) and parsed_result.get("success"):
                                            success_message = (
                                                f"✅ Операция успешно выполнена!\n\n"
                                                f"📊 Таблица: {parsed_result.get('spreadsheet_title', '')}\n"
                                                f"📄 Лист: {parsed_result.get('sheet_title', function_args.get('sheet_name', ''))}\n"
                                            )
                                            
                                            if parsed_result.get("message"):
                                                success_message += f"\n{parsed_result.get('message')}"
                                            
                                            await callback.message.answer(success_message)
                                            
                                            # Сохраняем результат в историю
                                            # Сообщение пользователя уже сохранено выше перед вызовом process_user_request
                                            service.conversation_manager.add_message(user_id, "assistant", success_message)
                                            return
                                        else:
                                            # Ошибка выполнения
                                            error_msg = parsed_result.get("error", str(parsed_result)) if isinstance(parsed_result, dict) else str(parsed_result)
                                            error_message = f"❌ Ошибка выполнения операции: {error_msg}"
                                            await callback.message.answer(error_message)
                                            # Сохраняем сообщение об ошибке в историю
                                            service.conversation_manager.add_message(user_id, "assistant", error_message)
                                            return
                                    
                                    except Exception as e:
                                        logger.error(f"Ошибка автоматического вызова инструмента {function_name}: {e}", exc_info=True)
                                        await callback.message.answer(
                                            f"❌ Ошибка при автоматическом выполнении операции: {str(e)}"
                                        )
                                        return
                                else:
                                    # Не удалось определить инструмент
                                    logger.warning(
                                        f"Не удалось определить инструмент по параметрам: {list(result_data.keys())}"
                                    )
                                    await callback.message.answer(
                                        "⚠️ Не удалось автоматически определить операцию. "
                                        "Пожалуйста, попробуйте переформулировать запрос."
                                    )
                                    return
                    
                    except (json.JSONDecodeError, ValueError):
                        # Не JSON, продолжаем обычную обработку
                        pass
                    
                    # Отправляем обычный текстовый ответ пользователю
                    await callback.message.answer(result)
                    # Сохраняем ответ ассистента в историю
                    service.conversation_manager.add_message(user_id, "assistant", result)
                    
                except Exception as e:
                    logger.error(f"Ошибка выполнения запроса с выбранным листом: {e}")
                    await callback.message.answer(f"❌ Ошибка при выполнении запроса: {str(e)}")
            else:
                # Есть сохраненная операция с function_name и function_args (старый формат)
                function_name = pending_data.get("function_name", "")
                function_args = pending_data.get("function_args", {})
                
                if function_name and function_args:
                    # Обновляем sheet_name в аргументах
                    function_args["sheet_name"] = sheet_name
                    function_args["spreadsheet_id"] = spreadsheet_id
                    
                    # Выполняем операцию через MCP
                    mcp_client = await get_mcp_client()
                    
                    try:
                        result = await mcp_client.call_tool(function_name, function_args)
                        
                        # Парсим результат
                        if isinstance(result, str):
                            try:
                                result = json.loads(result)
                            except:
                                result = {"raw": result}
                        
                        if isinstance(result, dict) and result.get("success"):
                            success_message = (
                                f"✅ Операция успешно выполнена!\n\n"
                                f"📊 Таблица: {result.get('spreadsheet_title', '')}\n"
                                f"📄 Лист: {result.get('sheet_title', sheet_name)}\n"
                            )
                            
                            if result.get("message"):
                                success_message += f"\n{result.get('message')}"
                            
                            await callback.message.answer(success_message)
                            
                            # Сохраняем результат в историю
                            service.conversation_manager.add_message(user_id, "assistant", success_message)
                        else:
                            error_msg = result.get("error", "Неизвестная ошибка") if isinstance(result, dict) else str(result)
                            await callback.message.answer(f"❌ Ошибка при выполнении операции: {error_msg}")
                        
                    except Exception as e:
                        logger.error(f"Ошибка выполнения операции с выбранным листом: {e}")
                        await callback.message.answer(f"❌ Ошибка при выполнении операции: {str(e)}")
                
                # Очищаем сохраненные данные о выборе листа
                service.conversation_manager.clear_pending_matches(user_id)
        else:
            # Просто сохраняем выбор листа (нет сохраненной операции)
            await callback.message.answer(
                f"✅ Выбран лист: <b>{sheet_name}</b>\n\n"
                f"Теперь все операции будут применяться к этому листу.",
                parse_mode="HTML"
            )
            
            # Сохраняем сообщение в историю
            service.conversation_manager.add_message(
                user_id, 
                "assistant", 
                f"Выбран лист: {sheet_name}"
            )
        
    except Exception as e:
        logger.error(f"Ошибка выбора листа: {e}")
        await callback.answer("❌ Ошибка при выборе листа", show_alert=True)


@router.callback_query(lambda c: c.data == "info_more_lists")
async def info_more_lists(callback: CallbackQuery):
    """
    Информация о том, что показаны не все листы
    
    Args:
        callback: Callback query
    """
    await callback.answer(
        "Показаны первые 20 листов. Укажите название листа в сообщении для работы с другими листами.",
        show_alert=True
    )


@router.callback_query(lambda c: c.data.startswith("select_template:"))
async def select_template(callback: CallbackQuery):
    """
    Обработчик выбора шаблона для создания нового листа
    
    Args:
        callback: Callback query с данными: user_id:template_index
    """
    try:
        await callback.answer("⏳ Создаю лист из шаблона...")
        
        # Парсим данные из callback_data
        parts = callback.data.split(":")
        if len(parts) < 3:
            await callback.message.answer("❌ Ошибка: неверный формат данных")
            return
        
        callback_user_id = int(parts[1])
        template_index = int(parts[2])
        user_id = callback.from_user.id
        
        # Проверяем что это тот же пользователь
        if callback_user_id != user_id:
            await callback.answer("❌ Эта кнопка не для вас", show_alert=True)
            return
        
        # Получаем сохраненные данные о выборе шаблона
        service = await get_sheets_service()
        pending_data = service.conversation_manager.get_pending_matches(user_id)
        
        if not pending_data or not pending_data.get("template_selection"):
            await callback.message.answer("❌ Данные о выборе шаблона устарели. Пожалуйста, повторите запрос.")
            return
        
        # Получаем список шаблонов из сохраненных данных
        templates = pending_data.get("templates", [])
        if template_index >= len(templates):
            await callback.message.answer("❌ Неверный индекс шаблона")
            return
        
        selected_template = templates[template_index]
        template_name = selected_template.get("title", "")
        spreadsheet_id = pending_data.get("spreadsheet_id", "")
        new_sheet_name = pending_data.get("new_sheet_name", "")
        
        if not new_sheet_name:
            await callback.message.answer("❌ Не указано имя для нового листа")
            return
        
        logger.info(
            f"Пользователь {user_id} выбрал шаблон '{template_name}' "
            f"для создания листа '{new_sheet_name}' в таблице {spreadsheet_id}"
        )
        
        # Создаем лист из шаблона
        result = await service.create_sheet_from_template(
            user_id=user_id,
            spreadsheet_id=spreadsheet_id,
            template_sheet_name=template_name,
            new_sheet_name=new_sheet_name
        )
        
        # Очищаем сохраненные данные
        service.conversation_manager.clear_pending_matches(user_id)
        
        # Отправляем результат
        await callback.message.answer(result)
        
        # Сохраняем в историю диалога
        service.conversation_manager.add_message(user_id, "user", f"Создать лист '{new_sheet_name}' из шаблона '{template_name}'")
        service.conversation_manager.add_message(user_id, "assistant", result)
        
    except Exception as e:
        logger.error(f"Ошибка выбора шаблона: {e}")
        await callback.answer("❌ Ошибка при создании листа из шаблона", show_alert=True)


@router.callback_query(lambda c: c.data == "info_more_templates")
async def info_more_templates(callback: CallbackQuery):
    """
    Информация о том, что показаны не все шаблоны
    
    Args:
        callback: Callback query
    """
    await callback.answer(
        "Показаны первые 20 шаблонов. Укажите название шаблона в сообщении для работы с другими шаблонами.",
        show_alert=True
    )


@router.callback_query(lambda c: c.data == "capabilities")
async def show_capabilities(callback: CallbackQuery):
    """
    Показать возможности бота
    
    Args:
        callback: Callback query
    """
    try:
        service = await get_sheets_service()
        capabilities = await service.get_capabilities()
        
        # Ограничиваем длину сообщения (Telegram лимит ~4096 символов)
        if len(capabilities) > 4000:
            # Разбиваем на части
            capabilities_short = (
                "📚 Основные возможности:\n\n"
                "🔹 Управление таблицами:\n"
                "  • list_spreadsheets - список таблиц в папке\n"
                "  • get_all_available_spreadsheets - все доступные таблицы\n"
                "  • create_spreadsheet - создать таблицу\n\n"
                "🔹 Работа с данными:\n"
                "  • get_sheet_data - прочитать данные\n"
                "  • update_cells - обновить ячейки\n"
                "  • add_rows - добавить строки\n\n"
                "🔹 Управление листами:\n"
                "  • list_sheets - список листов\n"
                "  • create_sheet - создать лист\n\n"
                "И еще 8+ инструментов для работы с таблицами!\n\n"
                "💡 Используй кнопку '📊 Все доступные таблицы' чтобы увидеть свои таблицы"
            )
            await callback.message.answer(capabilities_short)
        else:
            await callback.message.answer(capabilities)
        
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Ошибка получения возможностей: {e}")
        await callback.message.answer(
            "Произошла ошибка при загрузке возможностей"
        )
        await callback.answer()


@router.callback_query(lambda c: c.data == "examples")
async def show_examples(callback: CallbackQuery):
    """
    Показать примеры запросов
    
    Args:
        callback: Callback query
    """
    examples_text = (
        "📝 Примеры запросов:\n\n"
        "1. Работа с таблицами:\n"
        "   • Создай таблицу 'Бюджет 2024'\n"
        "   • Покажи список моих таблиц\n"
        "   • Какие таблицы тебе доступны?\n"
        "   • Создай новый лист 'Январь' в таблице Бюджет\n\n"
        "2. Чтение данных:\n"
        "   • Покажи данные из таблицы [ID]\n"
        "   • Прочитай ячейки A1:B10 из листа 'Январь'\n\n"
        "3. Добавление данных:\n"
        "   • Добавь строку с данными: товар - яблоки, цена - 100\n"
        "   • Добавь в таблицу данные из списка...\n\n"
        "4. Обновление:\n"
        "   • Обнови ячейку A1 значением 'Привет'\n"
        "   • Измени данные в диапазоне B2:C5\n\n"
        "💡 Используй кнопку '📊 Все доступные таблицы' для быстрого просмотра!\n\n"
        "Просто опиши что нужно сделать, и я разберусь! 🚀"
    )
    
    await callback.message.answer(examples_text)
    await callback.answer()


@router.callback_query(lambda c: c.data == "confirm_operation")
async def confirm_operation(callback: CallbackQuery):
    """
    Обработчик подтверждения операции
    
    Args:
        callback: Callback query
    """
    try:
        await callback.answer()
        user_id = callback.from_user.id
        
        logger.info(f"Пользователь {user_id} подтвердил выполнение операции")
        
        await callback.message.edit_text(
            callback.message.text + "\n\n⏳ Выполняю операцию..."
        )
        
        try:
            service = await get_sheets_service()
            result = await service.execute_confirmed_operation(user_id)
            
            logger.debug(f"Результат выполнения операции для {user_id}: {result}")
            
            # Проверяем, есть ли множественные совпадения или требуется выбор листа
            try:
                import json
                message_text = result
                response_data = None
                if isinstance(result, str):
                    try:
                        response_data = json.loads(result)
                    except (json.JSONDecodeError, TypeError, ValueError):
                        response_data = None
                elif isinstance(result, dict):
                    response_data = result
                
                if isinstance(response_data, dict):
                    response_type = response_data.get("_type")
                    
                    if response_type == "multiple_matches":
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
                        from bot.keyboards.inline import get_matches_keyboard
                        keyboard = get_matches_keyboard(matches=matches, user_id=user_id)
                        await callback.message.answer(message_text, reply_markup=keyboard)
                        logger.info(f"Показаны варианты выбора для пользователя {user_id} после подтверждения")
                        return
                    
                    if response_type == "sheet_selection_required":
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
                            "function_name": response_data.get("function_name", ""),
                            "function_args": response_data.get("function_args", {}),
                            "original_error": response_data.get("original_error", "")
                        })
                        from bot.keyboards.inline import get_sheets_list_keyboard
                        service.conversation_manager.set_pending_matches(user_id, {
                            "sheet_selection": True,
                            "spreadsheet_id": spreadsheet_id,
                            "spreadsheet_title": spreadsheet_title,
                            "sheets": sheets,
                            "function_name": response_data.get("function_name", ""),
                            "function_args": response_data.get("function_args", {}),
                            "original_error": response_data.get("original_error", "")
                        })
                        keyboard = get_sheets_list_keyboard(sheets=sheets, spreadsheet_id=spreadsheet_id, user_id=user_id)
                        await callback.message.answer(message_text, reply_markup=keyboard, parse_mode="HTML")
                        logger.info(f"Показаны листы для выбора пользователю {user_id} после подтверждения")
                        return
                    
                    # Успешный результат после подтверждения
                    if response_data.get("success") and response_data.get("message"):
                        message_text = response_data["message"]
                        await callback.message.answer(message_text)
                        # Сохраняем в историю
                        service.conversation_manager.add_message(user_id, "assistant", message_text)
                        return
            except Exception as e:
                logger.warning(f"Ошибка проверки специальных типов ответов: {e}")
            
            await callback.message.answer(result if isinstance(result, str) else str(result))
            # Сохраняем ответ ассистента в историю
            service.conversation_manager.add_message(user_id, "assistant", result if isinstance(result, str) else str(result))
        except Exception as e:
            logger.error(f"Ошибка при выполнении подтвержденной операции: {e}", exc_info=True)
            await callback.message.answer(f"❌ Ошибка при выполнении операции: {str(e)}")
        
    except Exception as e:
        logger.error(f"Ошибка при подтверждении операции: {e}")
        await callback.message.answer(f"❌ Ошибка: {str(e)}")


@router.callback_query(lambda c: c.data == "cancel_operation")
async def cancel_operation(callback: CallbackQuery):
    """
    Обработчик отмены операции
    
    Args:
        callback: Callback query
    """
    try:
        await callback.answer()
        user_id = callback.from_user.id
        
        logger.info(f"Пользователь {user_id} отменил операцию")
        
        service = await get_sheets_service()
        result = service.cancel_pending_operation(user_id)
        
        await callback.message.edit_text(
            callback.message.text + "\n\n" + result
        )
        
    except Exception as e:
        logger.error(f"Ошибка при отмене операции: {e}")
        await callback.message.answer(f"❌ Ошибка: {str(e)}")
