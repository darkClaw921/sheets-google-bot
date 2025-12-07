"""
Высокоуровневый сервис для работы с Google Sheets.
Объединяет MCP клиент и OpenAI сервис для обработки запросов пользователя.
"""

from typing import Optional
from loguru import logger
from config import Config
from services.llm_client_factory import build_async_llm_client
from services.mcp_client import MCPClient, get_mcp_client
from services.openai_service import OpenAIService
from services.conversation_manager import ConversationManager


class SheetsService:
    """Высокоуровневый сервис для работы с таблицами"""
    
    def __init__(self):
        """Инициализация сервиса"""
        self.mcp_client: Optional[MCPClient] = None
        self.openai_service: Optional[OpenAIService] = None
        self.conversation_manager = ConversationManager(max_history_length=20)
        self.llm_client, self.model = build_async_llm_client()
        self._initialized = False
    
    async def initialize(self) -> None:
        """Инициализация всех компонентов сервиса"""
        if self._initialized:
            logger.warning("SheetsService уже инициализирован")
            return
        
        try:
            logger.info("Инициализация SheetsService")
            
            # Получаем MCP клиент
            self.mcp_client = await get_mcp_client()
            
            # Создаем и инициализируем OpenAI сервис
            self.openai_service = OpenAIService(self.mcp_client, self.conversation_manager)
            await self.openai_service.initialize()
            
            self._initialized = True
            logger.success("SheetsService успешно инициализирован")
            
        except Exception as e:
            logger.error(f"Ошибка инициализации SheetsService: {e}")
            raise
    
    async def process_user_request(self, user_id: int, user_message: str, skip_user_message_save: bool = False) -> str:
        """
        Обработка запроса пользователя с учетом истории диалога
        
        Args:
            user_id: ID пользователя
            user_message: Текст запроса от пользователя
            skip_user_message_save: Если True, не сохраняет сообщение пользователя (уже сохранено ранее)
            
        Returns:
            Ответ для пользователя
        """
        if not self._initialized:
            raise RuntimeError("SheetsService не инициализирован. Вызовите initialize() сначала")
        
        logger.info(f"Обработка запроса от {user_id}: {user_message[:50]}...")
        
        try:
            # Проверяем, требуется ли выбор листа перед обработкой запроса
            if await self._check_if_sheet_selection_needed(user_id, user_message):
                logger.info(f"Требуется выбор листа для пользователя {user_id}, получаем список листов")
                
                selected_sheet = self.conversation_manager.get_selected_sheet(user_id)
                if selected_sheet:
                    # Получаем список листов через MCP
                    import json
                    list_result = await self.mcp_client.call_tool(
                        "list_sheets",
                        {"spreadsheet_id": selected_sheet["id"]}
                    )
                    
                    # Парсим результат
                    if isinstance(list_result, str):
                        try:
                            list_result = json.loads(list_result)
                        except:
                            list_result = {"error": list_result}
                    
                    if isinstance(list_result, dict) and "sheets" in list_result:
                        sheets = list_result.get("sheets", [])
                        spreadsheet_title = list_result.get("spreadsheet_title", "")
                        
                        # Сохраняем исходный запрос пользователя и список листов для выполнения после выбора листа
                        self.conversation_manager.set_pending_matches(user_id, {
                            "sheet_selection": True,
                            "spreadsheet_id": selected_sheet["id"],
                            "spreadsheet_title": spreadsheet_title,
                            "sheets": sheets,  # Сохраняем список листов
                            "user_message": user_message  # Сохраняем исходный запрос
                        })
                        
                        # Возвращаем специальный ответ для выбора листа
                        return json.dumps({
                            "_type": "sheet_selection_required",
                            "message": f"Для выполнения операции требуется выбрать лист в таблице '{spreadsheet_title}'. Пожалуйста, выберите нужный лист:",
                            "spreadsheet_id": selected_sheet["id"],
                            "spreadsheet_title": spreadsheet_title,
                            "sheets": sheets
                        }, ensure_ascii=False)
                    else:
                        logger.error(f"Не удалось получить список листов: {list_result}")
                        return "Ошибка при получении списка листов таблицы"
            
            # Получаем текущий выбранный лист до обработки сообщения
            old_selected_list = self.conversation_manager.get_selected_list(user_id)
            
            # Получаем историю диалога пользователя
            conversation_history = self.conversation_manager.get_history(user_id)
            
            # Обрабатываем запрос с учетом контекста
            response = await self.openai_service.process_user_message(
                user_id=user_id,
                user_message=user_message,
                conversation_history=conversation_history,
                conversation_manager=self.conversation_manager
            )
            
            # Проверяем тип ответа перед добавлением в историю
            try:
                import json
                response_data = json.loads(response)
                if isinstance(response_data, dict):
                    response_type = response_data.get("_type")
                    if response_type in ["confirmation_required", "multiple_matches", "sheet_selection_required", "clarification_required"]:
                        # Для этих типов ответов не добавляем сообщения в историю сейчас
                        # Добавим после подтверждения/выбора/уточнения
                        return response
            except (json.JSONDecodeError, ValueError):
                # Обычный текстовый ответ
                pass
            
            # Добавляем сообщение пользователя ВСЕГДА (если не специальный тип ответа и не пропущено сохранение)
            if not skip_user_message_save:
                self.conversation_manager.add_message(user_id, "user", user_message)
            
            # Добавляем ответ ассистента в историю
            self.conversation_manager.add_message(user_id, "assistant", response)
            
            # Проверяем, изменился ли выбранный лист после обработки сообщения
            new_selected_list = self.conversation_manager.get_selected_list(user_id)
            if new_selected_list and new_selected_list != old_selected_list:
                # Лист изменился - обновляем структуру
                logger.info(f"Обнаружен новый лист '{new_selected_list}', обновляем структуру")
                await self.update_sheet_structure_for_selected_list(user_id)
            
            return response
            
        except Exception as e:
            logger.error(f"Ошибка обработки запроса: {e}")
            return f"Произошла ошибка: {str(e)}"
    
    async def get_capabilities(self) -> str:
        """
        Получить описание возможностей бота
        
        Returns:
            Текстовое описание возможностей
        """
        if not self._initialized:
            return "Сервис не инициализирован"
        
        return await self.openai_service.get_available_tools_description()
    
    def clear_user_context(self, user_id: int) -> None:
        """
        Очистить контекст диалога пользователя
        
        Args:
            user_id: ID пользователя
        """
        self.conversation_manager.clear_history(user_id)
        logger.info(f"Контекст пользователя {user_id} очищен")
    
    async def execute_confirmed_operation(self, user_id: int) -> str:
        """
        Выполнить подтвержденную пользователем операцию
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Результат выполнения операции
        """
        if not self._initialized:
            raise RuntimeError("SheetsService не инициализирован")
        
        result = await self.openai_service.execute_confirmed_operation(user_id)
        
        # Проверяем, есть ли множественные совпадения или требуется выбор листа
        try:
            import json
            message_text = result.get("message", "")
            if isinstance(message_text, str):
                try:
                    response_data = json.loads(message_text)
                    if isinstance(response_data, dict):
                        response_type = response_data.get("_type")
                        if response_type == "multiple_matches":
                            # Для множественных совпадений сохраняем только сообщение пользователя
                            # Результат выбора сохраним после выбора варианта
                            if result.get("user_message"):
                                self.conversation_manager.add_message(user_id, "user", result["user_message"])
                            return message_text
                        elif response_type == "sheet_selection_required":
                            # Для выбора листа сохраняем данные в pending_matches
                            self.conversation_manager.set_pending_matches(user_id, {
                                "sheet_selection": True,
                                "spreadsheet_id": response_data.get("spreadsheet_id", ""),
                                "spreadsheet_title": response_data.get("spreadsheet_title", ""),
                                "function_name": response_data.get("function_name", ""),
                                "function_args": response_data.get("function_args", {}),
                                "original_error": response_data.get("original_error", "")
                            })
                            # Сохраняем сообщение пользователя если есть
                            if result.get("user_message"):
                                self.conversation_manager.add_message(user_id, "user", result["user_message"])
                            return message_text
                except (json.JSONDecodeError, KeyError):
                    pass
        except Exception:
            pass
        
        # Сообщение пользователя уже было сохранено в process_user_request
        # Добавляем только результат операции в историю
        self.conversation_manager.add_message(user_id, "assistant", result["message"])
        
        return result["message"]
    
    def cancel_pending_operation(self, user_id: int) -> str:
        """
        Отменить ожидающую операцию
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Сообщение об отмене
        """
        from services.pending_operations import get_pending_operations_manager
        
        pending_ops = get_pending_operations_manager()
        if pending_ops.has_pending_operation(user_id):
            pending_ops.remove_operation(user_id)
            logger.info(f"Операция отменена пользователем {user_id}")
            return "❌ Операция отменена"
        else:
            return "Нет ожидающих операций"
    
    async def _check_if_sheet_selection_needed(self, user_id: int, user_message: str) -> bool:
        """
        Проверить, требуется ли выбор листа для выполнения запроса пользователя
        
        Args:
            user_id: ID пользователя
            user_message: Текст запроса пользователя
            
        Returns:
            True если требуется выбор листа, False иначе
        """
        # Проверка 1: Есть ли выбранная таблица?
        selected_sheet = self.conversation_manager.get_selected_sheet(user_id)
        if not selected_sheet:
            logger.debug(f"Нет выбранной таблицы для пользователя {user_id}, пропускаем проверку листа")
            return False
        
        # Проверка 2: Есть ли уже выбранный лист?
        selected_list = self.conversation_manager.get_selected_list(user_id)
        if selected_list:
            logger.debug(f"Лист уже выбран для пользователя {user_id}: '{selected_list}', пропускаем проверку")
            return False
        
        # Проверка 3: Указан ли лист в запросе?
        if self.conversation_manager.has_sheet_mentioned_in_message(user_message):
            logger.debug(f"Лист указан в запросе пользователя {user_id}, пропускаем проверку")
            return False
        
        # Проверка 4: Используем LLM для классификации намерения
        logger.info(f"Проверка через LLM: требуется ли выбор листа для запроса пользователя {user_id}")
        
        try:
            classification_prompt = (
                "Ты помощник для определения, требуется ли для выполнения запроса пользователя указание конкретного листа таблицы Google Sheets.\n\n"
                "Твоя задача: определить, нужен ли для выполнения запроса конкретный лист таблицы.\n\n"
                "Примеры запросов, которые ТРЕБУЮТ указания листа:\n"
                "- 'Обнови оклад сотрудника'\n"
                "- 'Измени данные в таблице'\n"
                "- 'Добавь строку с данными'\n"
                "- 'Найди и обнови значение'\n\n"
                "Примеры запросов, которые НЕ ТРЕБУЮТ указания листа:\n"
                "- 'Покажи список таблиц'\n"
                "- 'Какие таблицы доступны'\n"
                "- 'Покажи все доступные таблицы'\n"
                "- 'Создай новую таблицу'\n\n"
                "Важно: Если запрос предполагает работу с данными внутри таблицы (добавление, обновление, изменение, поиск данных), то требуется лист.\n"
                "Если запрос только о списке таблиц или создании новой таблицы, лист не требуется.\n\n"
                "Отвечай ТОЛЬКО 'yes' или 'no', без дополнительных объяснений.\n\n"
                f"Запрос пользователя: {user_message}\n\n"
                "Требуется ли для выполнения этого запроса указание конкретного листа таблицы?"
            )
            
            response = await self.llm_client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": classification_prompt
                    }
                ],
                temperature=0.1,
                max_tokens=10
            )
            
            answer = response.choices[0].message.content.strip().lower()
            result = answer == "yes" or answer.startswith("yes")
            
            logger.info(f"LLM классификация для пользователя {user_id}: '{answer}' -> требуется лист: {result}")
            return result
            
        except Exception as e:
            logger.error(f"Ошибка при классификации через LLM: {e}")
            # В случае ошибки возвращаем False, чтобы не блокировать выполнение
            return False
    
    async def update_sheet_structure_for_selected_list(self, user_id: int) -> None:
        """
        Обновить структуру выбранного листа для пользователя
        
        Args:
            user_id: ID пользователя
        """
        try:
            selected_sheet = self.conversation_manager.get_selected_sheet(user_id)
            selected_list = self.conversation_manager.get_selected_list(user_id)
            
            if not selected_sheet or not selected_list:
                logger.warning(f"Не удалось обновить структуру: нет выбранной таблицы или листа")
                return
            
            logger.info(f"Обновление структуры листа '{selected_list}' в таблице '{selected_sheet['name']}'")
            
            # Вызываем analyze_sheet_structure через MCP
            import json
            result = await self.mcp_client.call_tool(
                "analyze_sheet_structure",
                {
                    "spreadsheet_id": selected_sheet["id"],
                    "sheet_name": selected_list
                }
            )
            
            # Парсим результат
            if isinstance(result, str):
                try:
                    parsed_result = json.loads(result)
                except:
                    parsed_result = {"raw": result}
            else:
                parsed_result = result
            
            # Извлекаем markdown структуру
            if isinstance(parsed_result, dict):
                markdown_table = parsed_result.get("markdown_table", "")
                if markdown_table:
                    # Получаем описание таблицы от LLM
                    description = await self._get_sheet_description_from_llm(markdown_table)
                    
                    # Сохраняем структуру вместе с описанием
                    self.conversation_manager.set_sheet_structure(user_id, markdown_table, description)
                    
                    logger.success(f"Структура листа '{selected_list}' успешно обновлена")
                else:
                    logger.warning(f"Не удалось получить markdown структуру из результата")
            
        except Exception as e:
            logger.error(f"Ошибка обновления структуры листа: {e}")
    
    async def get_template_sheets(self, user_id: int, spreadsheet_id: str, new_sheet_name: str) -> str:
        """
        Получить список листов-шаблонов в таблице (где в названии есть слово "шаблон")
        
        Args:
            user_id: ID пользователя
            spreadsheet_id: ID таблицы
            new_sheet_name: Имя для нового листа
            
        Returns:
            JSON строка с типом template_selection_required или сообщение об ошибке
        """
        try:
            logger.info(f"Поиск шаблонов в таблице {spreadsheet_id} для пользователя {user_id}")
            
            # Получаем список всех листов
            import json
            list_result = await self.mcp_client.call_tool(
                "list_sheets",
                {"spreadsheet_id": spreadsheet_id}
            )
            
            if isinstance(list_result, str):
                try:
                    list_result = json.loads(list_result)
                except:
                    list_result = {"error": list_result}
            
            if isinstance(list_result, dict) and "sheets" in list_result:
                sheets = list_result.get("sheets", [])
                spreadsheet_title = list_result.get("spreadsheet_title", "")
                
                # Фильтруем листы, где в названии есть слово "шаблон" (без учета регистра)
                templates = []
                for sheet in sheets:
                    sheet_title = sheet.get("title", "")
                    if "шаблон" in sheet_title.lower():
                        templates.append(sheet)
                
                if not templates:
                    return "❌ В таблице не найдено листов-шаблонов (листы с словом 'шаблон' в названии)."
                
                # Если только один шаблон, сразу копируем
                if len(templates) == 1:
                    template = templates[0]
                    return await self.create_sheet_from_template(
                        user_id=user_id,
                        spreadsheet_id=spreadsheet_id,
                        template_sheet_name=template.get("title", ""),
                        new_sheet_name=new_sheet_name
                    )
                
                # Если несколько шаблонов, возвращаем список для выбора
                return json.dumps({
                    "_type": "template_selection_required",
                    "message": "Найдено несколько шаблонов",
                    "spreadsheet_id": spreadsheet_id,
                    "spreadsheet_title": spreadsheet_title,
                    "templates": templates
                }, ensure_ascii=False)
            else:
                logger.error(f"Не удалось получить список листов: {list_result}")
                return "Ошибка при получении списка листов таблицы"
                
        except Exception as e:
            logger.error(f"Ошибка при поиске шаблонов: {e}")
            return f"Произошла ошибка: {str(e)}"
    
    async def create_sheet_from_template(
        self,
        user_id: int,
        spreadsheet_id: str,
        template_sheet_name: str,
        new_sheet_name: str
    ) -> str:
        """
        Создать новый лист из шаблона (копировать и переименовать)
        
        Args:
            user_id: ID пользователя
            spreadsheet_id: ID таблицы
            template_sheet_name: Название листа-шаблона
            new_sheet_name: Название для нового листа
            
        Returns:
            Сообщение о результате операции
        """
        try:
            logger.info(
                f"Создание листа '{new_sheet_name}' из шаблона '{template_sheet_name}' "
                f"в таблице {spreadsheet_id} для пользователя {user_id}"
            )
            
            # Копируем лист в той же таблице
            copy_result = await self.mcp_client.call_tool(
                "copy_sheet",
                {
                    "source_spreadsheet_id": spreadsheet_id,
                    "source_sheet_name": template_sheet_name,
                    "dest_spreadsheet_id": spreadsheet_id
                }
            )
            
            import json
            if isinstance(copy_result, str):
                try:
                    copy_result = json.loads(copy_result)
                except:
                    copy_result = {"error": copy_result}
            
            if isinstance(copy_result, dict) and copy_result.get("success"):
                # Получаем ID скопированного листа
                copied_sheet_id = copy_result.get("copied_sheet_id")
                
                # Получаем список листов чтобы найти имя скопированного листа
                list_result = await self.mcp_client.call_tool(
                    "list_sheets",
                    {"spreadsheet_id": spreadsheet_id}
                )
                
                if isinstance(list_result, str):
                    try:
                        list_result = json.loads(list_result)
                    except:
                        list_result = {}
                
                copied_sheet_name = None
                if isinstance(list_result, dict) and "sheets" in list_result:
                    sheets = list_result.get("sheets", [])
                    for sheet in sheets:
                        # Сравниваем ID листа (может быть строкой или числом)
                        sheet_id = sheet.get("id")
                        if str(sheet_id) == str(copied_sheet_id):
                            copied_sheet_name = sheet.get("title", "")
                            break
                
                if not copied_sheet_name:
                    # Пробуем стандартное имя "Копия {template_sheet_name}"
                    copied_sheet_name = f"Копия {template_sheet_name}"
                
                # Переименовываем скопированный лист
                rename_result = await self.mcp_client.call_tool(
                    "rename_sheet",
                    {
                        "spreadsheet_id": spreadsheet_id,
                        "old_sheet_name": copied_sheet_name,
                        "new_sheet_name": new_sheet_name
                    }
                )
                
                if isinstance(rename_result, str):
                    try:
                        rename_result = json.loads(rename_result)
                    except:
                        rename_result = {"error": rename_result}
                
                if isinstance(rename_result, dict) and rename_result.get("success"):
                    logger.success(
                        f"Лист '{new_sheet_name}' успешно создан из шаблона '{template_sheet_name}' "
                        f"для пользователя {user_id}"
                    )
                    return (
                        f"✅ Лист '{new_sheet_name}' успешно создан из шаблона '{template_sheet_name}'!\n\n"
                        f"Таблица: {copy_result.get('dest_spreadsheet', '')}"
                    )
                else:
                    error_msg = rename_result.get("error", "Неизвестная ошибка")
                    logger.error(f"Ошибка переименования листа: {error_msg}")
                    return f"❌ Лист скопирован, но не удалось переименовать: {error_msg}"
            else:
                error_msg = copy_result.get("error", "Неизвестная ошибка")
                logger.error(f"Ошибка копирования листа: {error_msg}")
                return f"❌ Ошибка при копировании шаблона: {error_msg}"
                
        except Exception as e:
            logger.error(f"Ошибка при создании листа из шаблона: {e}")
            return f"Произошла ошибка: {str(e)}"
    
    async def _get_sheet_description_from_llm(self, markdown_structure: str) -> Optional[str]:
        """
        Получить описание таблицы от LLM на основе markdown структуры
        
        Args:
            markdown_structure: Markdown структура таблицы
            
        Returns:
            Описание таблицы от LLM или None в случае ошибки
        """
        try:
            logger.info("Запрос описания таблицы от LLM")
            description_prompt = (
                "Вот структура таблицы в формате Markdown с номерами строк и столбцов. "
                "Твоя задача - полностью описать эту таблицу и дать детальные инструкции по работе с ней.\n\n"
                "КРИТИЧЕСКИ ВАЖНО: Внимательно проанализируй строку с заголовками (обычно это строка 4 или строка с названиями колонок). "
                "Определи ТОЧНОЕ соответствие между буквами колонок (A, B, C, D...) и их содержимым из заголовков.\n\n"
                "ОБЯЗАТЕЛЬНО включи в описание:\n"
                "1. Назначение таблицы - для чего она используется\n"
                "2. Структура данных - ДЕТАЛЬНО опиши каждую колонку:\n"
                "   - Найди строку с заголовками (обычно строка 4)\n"
                "   - Для КАЖДОЙ колонки укажи ТОЧНОЕ соответствие: буква колонки (A, B, C...) = содержимое из заголовка\n"
                "   - Если есть колонки с календарными днями (1, 2, 3... 31), ОБЯЗАТЕЛЬНО создай ПОЛНЫЙ список соответствий:\n"
                "     * Формат: **X** = Y (Y-й день месяца), где X - буква колонки, Y - номер дня\n"
                "     * Пример правильного описания:\n"
                "       - **D** = 1 (1-й день месяца)\n"
                "       - **E** = 2 (2-й день месяца)\n"
                "       - **F** = 3 (3-й день месяца)\n"
                "       ...\n"
                "       - **O** = 12 (12-й день месяца)\n"
                "       - **P** = 13 (13-й день месяца)\n"
                "       - **Q** = 14 (14-й день месяца)\n"
                "       ...\n"
                "       - **AH** = 31 (31-й день месяца)\n"
                "     * КРИТИЧЕСКИ ВАЖНО: НЕ предполагай соответствие - смотри на РЕАЛЬНЫЕ заголовки в markdown таблице!\n"
                "     * Найди в таблице строку с заголовками где написаны цифры дней (1, 2, 3...)\n"
                "     * Посчитай ТОЧНО какой букве соответствует какой день, учитывая ВСЕ предыдущие колонки\n"
                "   - Укажи типы данных в каждой колонке\n"
                "3. Ключевые колонки - какие колонки используются для поиска и идентификации записей (например, ФИО, ID, название)\n"
                "4. Правила работы с данными:\n"
                "   - Как и куда добавлять новые данные (в какую колонку, в какую строку)\n"
                "   - Как обновлять существующие данные (по каким колонкам искать запись, какие колонки обновлять)\n"
                "   - Для обновления данных по календарным дням: укажи инструкции со ССЫЛКОЙ на созданный выше список соответствий\n"
                "   - Формат данных для каждой колонки (числа, текст, даты, формулы)\n"
                "   - Особенности заполнения (обязательные поля, допустимые значения)\n"
                "5. Примеры операций - как правильно добавлять, обновлять и искать данные с указанием ТОЧНЫХ букв колонок\n"
                "6. Важные замечания - что нужно учитывать при работе с таблицей\n\n"
                "Будь максимально конкретным и детальным. Создай ПОЛНЫЙ список соответствий для ВСЕХ календарных дней (от 1 до 31). "
                "НЕ пропускай дни, НЕ используй '...' вместо полного списка - укажи ВСЕ дни явно!\n\n"
                f"{markdown_structure}"
            )
            
            description_response = await self.llm_client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Ты эксперт по анализу структуры таблиц Google Sheets. "
                            "Твоя задача - детально описать таблицу, объяснить назначение каждой колонки, "
                            "дать четкие инструкции по работе с данными.\n\n"
                            "КРИТИЧЕСКИ ВАЖНО:\n"
                            "- Внимательно анализируй строку с заголовками (могут быть несколько строк с заголовками где угодно)\n"
                            "- Определяй ТОЧНОЕ соответствие между буквами колонок (A, B, C...) и их содержимым из заголовков\n"
                            "- Для календарных дней (1, 2, 3... 31) создавай ПОЛНЫЙ список соответствий для ВСЕХ 31 дней\n"
                            "- НЕ используй многоточие '...' - выпиши ВСЕ дни от 1 до 31 с их буквами колонок\n"
                            "- НЕ предполагай что дни начинаются с колонки A - анализируй заголовки!\n"
                            "- Если перед днями есть другие колонки (№, ФИО, Оклад и т.д.), учитывай их при определении соответствия\n"
                            "- Пример правильного описания: '**P** = 13 (13-й день месяца)' - четко, однозначно, без вариантов\n"
                            "- Важно: другой бот будет использовать твое описание для определения колонок, поэтому оно должно быть:\n"
                            "  * ПОЛНЫМ (все 31 день если есть)\n"
                            "  * ТОЧНЫМ (точные буквы без ошибок)\n"
                            "  * ОДНОЗНАЧНЫМ (нет двусмысленностей)\n"
                            "  * СТРУКТУРИРОВАННЫМ (четкий формат для каждого дня)\n"
                            "Будь максимально конкретным и точным. Указывай точные буквы колонок для каждого поля."
                        )
                    },
                    {
                        "role": "user",
                        "content": description_prompt
                    }
                ],
                temperature=0.1,
                max_tokens=4500
            )
            
            description = description_response.choices[0].message.content.strip()
            logger.success("Получено описание таблицы от LLM")
            return description
        except Exception as e:
            logger.error(f"Ошибка получения описания от LLM: {e}")
            return None


# Singleton instance
_sheets_service: Optional[SheetsService] = None


async def get_sheets_service() -> SheetsService:
    """
    Получить глобальный экземпляр SheetsService
    
    Returns:
        Экземпляр SheetsService
    """
    global _sheets_service
    
    if _sheets_service is None:
        _sheets_service = SheetsService()
        await _sheets_service.initialize()
    
    return _sheets_service
