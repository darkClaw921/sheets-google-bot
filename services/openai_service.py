"""
OpenAI сервис для обработки естественного языка и вызова MCP инструментов.
Использует function calling для преобразования запросов пользователя в вызовы MCP.
"""

import json
from typing import Dict, Any, List, Optional
from loguru import logger
from config import Config
from services.llm_client_factory import build_async_llm_client
from services.mcp_client import MCPClient
from services.pending_operations import get_pending_operations_manager


class OpenAIService:
    """Сервис для работы с OpenAI и преобразования запросов в MCP вызовы"""
    
    # Операции, требующие подтверждения пользователя
    OPERATIONS_REQUIRING_CONFIRMATION = {
        "update_cells",
        "find_and_update_cell_by_search",
        "batch_update_cells",
        "add_rows",
        "add_columns",
        "update_cell_by_row",
        "create_sheet",
        "rename_sheet",
        "copy_sheet"
    }
    
    def __init__(self, mcp_client: MCPClient):
        """
        Инициализация сервиса
        
        Args:
            mcp_client: Экземпляр MCP клиента для вызова инструментов
        """
        self.client, self.model = build_async_llm_client()
        self.mcp_client = mcp_client
        self.tools: List[Dict[str, Any]] = []
        self.pending_ops_manager = get_pending_operations_manager()
        
    async def initialize(self) -> None:
        """Инициализация сервиса - загрузка доступных MCP инструментов"""
        try:
            logger.info("Загрузка доступных MCP инструментов")
            
            mcp_tools = await self.mcp_client.list_tools()
            
            # Преобразуем MCP инструменты в формат OpenAI functions
            self.tools = []
            for tool in mcp_tools:
                openai_tool = {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool["description"],
                        "parameters": tool["input_schema"]
                    }
                }
                self.tools.append(openai_tool)
            
            logger.success(f"Загружено {len(self.tools)} инструментов")
            
        except Exception as e:
            logger.error(f"Ошибка инициализации OpenAI сервиса: {e}")
            raise
    
    async def process_user_message(
        self, 
        user_id: int,
        user_message: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        conversation_manager: Optional[Any] = None
    ) -> str:
        """
        Обработка сообщения пользователя через OpenAI и выполнение MCP операций
        
        Args:
            user_id: ID пользователя
            user_message: Сообщение от пользователя
            conversation_history: История разговора (опционально)
            conversation_manager: Менеджер контекста для получения выбранной таблицы и листа (опционально)
            
        Returns:
            Ответ для пользователя
        """
        try:
            # Создаем локальную копию истории для текущего запроса
            # История уже содержит системное сообщение из ConversationManager
            messages = list(conversation_history) if conversation_history else []
            
            # Добавляем сообщение пользователя
            messages.append({
                "role": "user",
                "content": user_message
            })
            
            logger.debug(f"Отправка запроса в OpenAI с {len(self.tools)} инструментами")
            
            # Определяем требуется ли принудительный вызов инструмента
            # Проверяем ключевые слова операций в сообщении пользователя
            operation_keywords = [
                'повыс', 'увелич', 'уменьш', 'обнов', 'измен', 'постав', 
                'удал', 'добав', 'создай', 'скопир', 'переименуй',
                'найди и обнови', 'поменя', 'установ'
            ]
            user_msg_lower = user_message.lower()
            force_tool_use = any(keyword in user_msg_lower for keyword in operation_keywords)
            
            # Делаем запрос к OpenAI
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=self.tools,
                tool_choice="required" if force_tool_use else "auto"
            )
            
            assistant_message = response.choices[0].message
            
            # Проверяем, есть ли вызовы инструментов
            if assistant_message.tool_calls:
                logger.info(f"OpenAI вызвал {len(assistant_message.tool_calls)} инструментов")
                
                # Добавляем ответ ассистента в историю
                messages.append({
                    "role": "assistant",
                    "content": assistant_message.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": tc.type,
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments
                            }
                        }
                        for tc in assistant_message.tool_calls
                    ]
                })
                
                # Выполняем все вызовы инструментов
                for tool_call in assistant_message.tool_calls:
                    function_name = tool_call.function.name
                    function_args = json.loads(tool_call.function.arguments)
                    
                    logger.debug(f"Вызов MCP инструмента: {function_name}({function_args})")
                    
                    # Проверяем, требует ли операция подтверждения
                    if function_name in self.OPERATIONS_REQUIRING_CONFIRMATION:
                        logger.info(f"Операция {function_name} требует подтверждения пользователя")
                        
                        # Нормализуем аргументы для правильного форматирования описания
                        normalized_args = function_args.copy()
                        if function_name == "find_and_update_cell_by_search":
                            if "searched_value" in normalized_args and "search_value" not in normalized_args:
                                normalized_args["search_value"] = normalized_args.get("searched_value")
                            if "searched_column" in normalized_args and "search_column" not in normalized_args:
                                normalized_args["search_column"] = normalized_args.get("searched_column")
                        
                        # Формируем описание операции для пользователя
                        description = self._format_operation_description(function_name, normalized_args)
                        
                        # Сохраняем операцию для подтверждения вместе с исходным сообщением
                        self.pending_ops_manager.add_operation(
                            user_id=user_id,
                            tool_name=function_name,
                            arguments=function_args,  # Сохраняем оригинальные аргументы
                            description=description,
                            user_message=user_message
                        )
                        
                        # Возвращаем специальный ответ с запросом подтверждения
                        return json.dumps({
                            "_type": "confirmation_required",
                            "message": "Подтвердите выполнение операции:",
                            "description": description
                        }, ensure_ascii=False)
                    
                    # Вызываем MCP инструмент
                    try:
                        tool_result = await self.mcp_client.call_tool(
                            function_name, 
                            function_args
                        )
                        
                        # Специальная обработка для analyze_sheet_structure - возвращаем только markdown
                        if function_name == "analyze_sheet_structure":
                            # Парсим результат
                            if isinstance(tool_result, str):
                                try:
                                    parsed_result = json.loads(tool_result)
                                except:
                                    parsed_result = {"raw": tool_result}
                            else:
                                parsed_result = tool_result
                            
                            # Извлекаем markdown_table если есть
                            if isinstance(parsed_result, dict):
                                markdown_table = parsed_result.get("markdown_table", "")
                                if markdown_table:
                                    # Возвращаем только markdown таблицу напрямую пользователю
                                    # Добавляем в историю для контекста
                                    messages.append({
                                        "role": "tool",
                                        "tool_call_id": tool_call.id,
                                        "content": markdown_table
                                    })
                                    # Возвращаем markdown напрямую, минуя финальный запрос к OpenAI
                                    return markdown_table
                        
                        # Проверяем на множественные совпадения для find_and_update_cell_by_search
                        if function_name == "find_and_update_cell_by_search":
                            # Парсим результат если это строка
                            if isinstance(tool_result, str):
                                try:
                                    parsed_result = json.loads(tool_result)
                                except:
                                    parsed_result = {"raw": tool_result}
                            else:
                                parsed_result = tool_result
                            
                            # Если найдено несколько совпадений, возвращаем специальный формат
                            if isinstance(parsed_result, dict) and parsed_result.get("multiple_matches"):
                                # Сохраняем данные о множественных совпадениях для обработки в message handler
                                parsed_result["_needs_user_choice"] = True
                                parsed_result["_function_name"] = function_name
                                parsed_result["_function_args"] = function_args
                                
                                # Добавляем результат в историю
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": tool_call.id,
                                    "content": json.dumps(parsed_result, ensure_ascii=False)
                                })
                                
                                # Возвращаем специальный ответ с данными для кнопок
                                return json.dumps({
                                    "_type": "multiple_matches",
                                    "message": parsed_result.get("message", "Найдено несколько совпадений"),
                                    "matches": parsed_result.get("matches", []),
                                    "searched_value": parsed_result.get("searched_value"),
                                    "search_column": parsed_result.get("searched_column"),
                                    "update_column": parsed_result.get("update_column"),
                                    "new_value": function_args.get("new_value"),
                                    "spreadsheet_id": function_args.get("spreadsheet_id"),
                                    "sheet_name": function_args.get("sheet_name")
                                }, ensure_ascii=False)
                            else:
                                # Обычный результат - обновление выполнено
                                messages.append({
                                    "role": "tool",
                                    "tool_call_id": tool_call.id,
                                    "content": str(tool_result)
                                })
                        else:
                            # Для других инструментов - проверяем на ошибки связанные с листами
                            # Парсим результат если это строка
                            if isinstance(tool_result, str):
                                try:
                                    parsed_result = json.loads(tool_result)
                                except:
                                    parsed_result = {"raw": tool_result}
                            else:
                                parsed_result = tool_result
                            
                            # Проверяем наличие ошибки связанной с листом
                            if isinstance(parsed_result, dict) and parsed_result.get("error"):
                                error_str = str(parsed_result.get("error", "")).lower()
                                is_sheet_error = any(keyword in error_str for keyword in [
                                    "worksheet", "лист", "sheet", "not found", "не найден", 
                                    "не существует", "does not exist"
                                ])
                                
                                if is_sheet_error:
                                    # Пытаемся получить список листов для выбора
                                    try:
                                        spreadsheet_id = function_args.get("spreadsheet_id")
                                        if spreadsheet_id:
                                            list_sheets_result = await self.mcp_client.call_tool(
                                                "list_sheets",
                                                {"spreadsheet_id": spreadsheet_id}
                                            )
                                            
                                            if isinstance(list_sheets_result, str):
                                                try:
                                                    list_sheets_result = json.loads(list_sheets_result)
                                                except:
                                                    list_sheets_result = {"error": list_sheets_result}
                                            
                                            if isinstance(list_sheets_result, dict) and "sheets" in list_sheets_result:
                                                sheets = list_sheets_result.get("sheets", [])
                                                spreadsheet_title = list_sheets_result.get("spreadsheet_title", "")
                                                
                                                # Возвращаем специальный ответ для выбора листа
                                                return json.dumps({
                                                    "_type": "sheet_selection_required",
                                                    "message": f"Не удалось найти указанный лист в таблице '{spreadsheet_title}'. Пожалуйста, выберите нужный лист:",
                                                    "spreadsheet_id": spreadsheet_id,
                                                    "spreadsheet_title": spreadsheet_title,
                                                    "sheets": sheets,
                                                    "original_error": str(parsed_result.get("error")),
                                                    "function_name": function_name,
                                                    "function_args": function_args
                                                }, ensure_ascii=False)
                                    except Exception as list_error:
                                        logger.error(f"Ошибка при получении списка листов: {list_error}")
                            
                            # Обычная обработка результата
                            messages.append({
                                "role": "tool",
                                "tool_call_id": tool_call.id,
                                "content": str(tool_result)
                            })
                        
                    except Exception as e:
                        logger.error(f"Ошибка вызова инструмента {function_name}: {e}")
                        
                        # Проверяем, связана ли ошибка с листом таблицы
                        error_str = str(e).lower()
                        is_sheet_error = any(keyword in error_str for keyword in [
                            "worksheet", "лист", "sheet", "not found", "не найден", 
                            "не существует", "does not exist"
                        ])
                        
                        if is_sheet_error:
                            # Пытаемся получить список листов для выбора
                            try:
                                # Извлекаем spreadsheet_id из аргументов
                                spreadsheet_id = function_args.get("spreadsheet_id")
                                if spreadsheet_id:
                                    # Получаем список листов
                                    list_sheets_result = await self.mcp_client.call_tool(
                                        "list_sheets",
                                        {"spreadsheet_id": spreadsheet_id}
                                    )
                                    
                                    # Парсим результат
                                    if isinstance(list_sheets_result, str):
                                        try:
                                            list_sheets_result = json.loads(list_sheets_result)
                                        except:
                                            list_sheets_result = {"error": list_sheets_result}
                                    
                                    if isinstance(list_sheets_result, dict) and "sheets" in list_sheets_result:
                                        sheets = list_sheets_result.get("sheets", [])
                                        spreadsheet_title = list_sheets_result.get("spreadsheet_title", "")
                                        
                                        # Возвращаем специальный ответ для выбора листа
                                        return json.dumps({
                                            "_type": "sheet_selection_required",
                                            "message": f"Не удалось найти указанный лист в таблице '{spreadsheet_title}'. Пожалуйста, выберите нужный лист:",
                                            "spreadsheet_id": spreadsheet_id,
                                            "spreadsheet_title": spreadsheet_title,
                                            "sheets": sheets,
                                            "original_error": str(e),
                                            "function_name": function_name,
                                            "function_args": function_args
                                        }, ensure_ascii=False)
                            except Exception as list_error:
                                logger.error(f"Ошибка при получении списка листов: {list_error}")
                        
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": f"Ошибка: {str(e)}"
                        })
                
                # Получаем финальный ответ от OpenAI
                final_response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=messages
                )
                
                return final_response.choices[0].message.content or "Операция выполнена"
            
            else:
                # Если нет вызовов инструментов, проверяем - возможно это промежуточный ответ или JSON с параметрами
                content = assistant_message.content or "Не могу обработать запрос"
                
                # Проверяем, не является ли content JSON строкой с параметрами инструмента
                # Пытаемся найти JSON в тексте (может быть многострочный или с пробелами)
                parsed_json = None
                function_name = None
                function_args = {}
                
                try:
                    # Сначала пробуем распарсить весь content как JSON
                    parsed_json = json.loads(content.strip())
                except (json.JSONDecodeError, ValueError):
                    # Если не получилось, пытаемся найти JSON объект в тексте
                    # Ищем первую открывающую скобку и последнюю закрывающую
                    content_stripped = content.strip()
                    start_idx = content_stripped.find('{')
                    end_idx = content_stripped.rfind('}')
                    
                    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
                        try:
                            json_str = content_stripped[start_idx:end_idx + 1]
                            parsed_json = json.loads(json_str)
                            logger.debug(f"Найден JSON в тексте: {json_str[:100]}...")
                        except (json.JSONDecodeError, ValueError):
                            pass
                
                # Если удалось распарсить JSON, проверяем наличие ключевых полей для определения инструмента
                if parsed_json and isinstance(parsed_json, dict):
                    logger.debug(f"Распарсен JSON: {json.dumps(parsed_json, ensure_ascii=False)[:200]}...")
                    
                    # Сначала добавляем недостающие параметры из контекста пользователя
                    function_args_temp = parsed_json.copy()
                    if conversation_manager:
                        if "spreadsheet_id" not in function_args_temp or not function_args_temp.get("spreadsheet_id"):
                            selected_sheet = conversation_manager.get_selected_sheet(user_id)
                            if selected_sheet:
                                function_args_temp["spreadsheet_id"] = selected_sheet["id"]
                                logger.debug(f"Добавлен spreadsheet_id из контекста: {selected_sheet['id']}")
                        
                        if "sheet_name" not in function_args_temp or not function_args_temp.get("sheet_name"):
                            selected_list = conversation_manager.get_selected_list(user_id)
                            if selected_list:
                                function_args_temp["sheet_name"] = selected_list
                                logger.debug(f"Добавлен sheet_name из контекста: {selected_list}")
                    
                    # Определяем инструмент по наличию полей
                    # Проверяем на find_and_update_cell_by_search (самый частый случай)
                    # Нужны: spreadsheet_id, sheet_name, search_value/searched_value, new_value, column_letter/update_column
                    has_spreadsheet_id = "spreadsheet_id" in function_args_temp and function_args_temp.get("spreadsheet_id")
                    has_sheet_name = "sheet_name" in function_args_temp and function_args_temp.get("sheet_name")
                    has_search_value = "search_value" in function_args_temp or "searched_value" in function_args_temp
                    has_new_value = "new_value" in function_args_temp
                    has_column = "column_letter" in function_args_temp or "update_column" in function_args_temp or "column" in function_args_temp
                    
                    logger.debug(
                        f"Проверка параметров для find_and_update_cell_by_search: "
                        f"spreadsheet_id={has_spreadsheet_id}, sheet_name={has_sheet_name}, "
                        f"search_value={has_search_value}, new_value={has_new_value}, column={has_column}"
                    )
                    
                    if has_spreadsheet_id and has_sheet_name and has_search_value and has_new_value and has_column:
                        function_name = "find_and_update_cell_by_search"
                        function_args = function_args_temp.copy()
                        
                        # Нормализуем имена параметров
                        if "column_letter" in function_args:
                            function_args["update_column"] = function_args.pop("column_letter")
                        elif "column" in function_args and "update_column" not in function_args:
                            function_args["update_column"] = function_args.pop("column")
                        if "searched_value" in function_args and "search_value" not in function_args:
                            function_args["search_value"] = function_args.pop("searched_value")
                        if "searched_column" in function_args and "search_column" not in function_args:
                            function_args["search_column"] = function_args.pop("searched_column")
                    
                    # Проверяем на update_cells
                    elif has_spreadsheet_id and "range_name" in function_args_temp and "values" in function_args_temp:
                        function_name = "update_cells"
                        function_args = function_args_temp.copy()
                    
                    # Проверяем на add_rows
                    elif has_spreadsheet_id and "num_rows" in function_args_temp:
                        function_name = "add_rows"
                        function_args = function_args_temp.copy()
                    
                    # Проверяем на update_cell_by_row
                    elif has_spreadsheet_id and has_sheet_name and "row" in function_args_temp and has_new_value:
                        function_name = "update_cell_by_row"
                        function_args = function_args_temp.copy()
                        if "column_letter" in function_args and "update_column" not in function_args:
                            function_args["update_column"] = function_args.pop("column_letter")
                        elif "column" in function_args and "update_column" not in function_args:
                            function_args["update_column"] = function_args.pop("column")
                    
                    # Если определили инструмент, вызываем его
                    if function_name:
                        logger.info(f"Обнаружен JSON с параметрами инструмента {function_name}, автоматически вызываю инструмент")
                        logger.debug(f"Параметры: {json.dumps(function_args, ensure_ascii=False)}")
                        
                        # Проверяем, требует ли операция подтверждения
                        if function_name in self.OPERATIONS_REQUIRING_CONFIRMATION:
                            logger.info(f"Операция {function_name} требует подтверждения пользователя")
                            
                            normalized_args = function_args.copy()
                            if function_name == "find_and_update_cell_by_search":
                                if "searched_value" in normalized_args and "search_value" not in normalized_args:
                                    normalized_args["search_value"] = normalized_args.get("searched_value")
                                if "searched_column" in normalized_args and "search_column" not in normalized_args:
                                    normalized_args["search_column"] = normalized_args.get("searched_column")
                            
                            description = self._format_operation_description(function_name, normalized_args)
                            
                            self.pending_ops_manager.add_operation(
                                user_id=user_id,
                                tool_name=function_name,
                                arguments=function_args,
                                description=description,
                                user_message=user_message
                            )
                            
                            return json.dumps({
                                "_type": "confirmation_required",
                                "message": "Подтвердите выполнение операции:",
                                "description": description
                            }, ensure_ascii=False)
                        
                        # Если не требует подтверждения, вызываем напрямую
                        try:
                            tool_result = await self.mcp_client.call_tool(function_name, function_args)
                            
                            # Обрабатываем результат как обычно
                            if isinstance(tool_result, str):
                                try:
                                    parsed_result = json.loads(tool_result)
                                except:
                                    parsed_result = {"raw": tool_result}
                            else:
                                parsed_result = tool_result
                            
                            # Проверяем на множественные совпадения для find_and_update_cell_by_search
                            if function_name == "find_and_update_cell_by_search" and \
                               isinstance(parsed_result, dict) and parsed_result.get("multiple_matches"):
                                # Возвращаем специальный формат для обработки множественных совпадений
                                return json.dumps({
                                    "_type": "multiple_matches",
                                    "message": parsed_result.get("message", "Найдено несколько совпадений"),
                                    "matches": parsed_result.get("matches", []),
                                    "searched_value": parsed_result.get("searched_value") or function_args.get("search_value"),
                                    "search_column": parsed_result.get("searched_column") or function_args.get("search_column"),
                                    "update_column": parsed_result.get("update_column") or function_args.get("update_column"),
                                    "new_value": function_args.get("new_value"),
                                    "spreadsheet_id": function_args.get("spreadsheet_id"),
                                    "sheet_name": function_args.get("sheet_name")
                                }, ensure_ascii=False)
                            
                            if isinstance(parsed_result, dict) and parsed_result.get("success"):
                                return f"✅ Операция выполнена успешно: {parsed_result.get('message', '')}"
                            else:
                                error_msg = parsed_result.get("error", str(parsed_result)) if isinstance(parsed_result, dict) else str(parsed_result)
                                return f"❌ Ошибка: {error_msg}"
                            
                        except Exception as e:
                            logger.error(f"Ошибка вызова инструмента из JSON: {e}", exc_info=True)
                            return f"❌ Ошибка выполнения операции: {str(e)}"
                    else:
                        # JSON распознан, но инструмент не определен - проверяем, похоже ли это на параметры инструмента
                        # Если да, пытаемся повторно запросить вызов инструмента
                        has_tool_like_fields = (
                            "spreadsheet_id" in parsed_json or 
                            "search_value" in parsed_json or 
                            "searched_value" in parsed_json or
                            "column_letter" in parsed_json or
                            "update_column" in parsed_json or
                            "new_value" in parsed_json
                        )
                        
                        if has_tool_like_fields and force_tool_use:
                            logger.warning(
                                f"JSON распознан с полями инструмента, но инструмент не определен. "
                                f"Поля: {list(parsed_json.keys())}. Повторно запрашиваю вызов инструмента."
                            )
                            
                            # Повторяем запрос с усиленной инструкцией
                            retry_messages = messages.copy()
                            retry_messages.append({
                                "role": "assistant",
                                "content": content
                            })
                            retry_messages.append({
                                "role": "user",
                                "content": "НЕМЕДЛЕННО вызови нужный инструмент БЕЗ промежуточного текста и БЕЗ JSON. НЕ отвечай текстом или JSON - просто вызови инструмент через function calling."
                            })
                            
                            # Повторный запрос с обязательным вызовом инструмента
                            retry_response = await self.client.chat.completions.create(
                                model=self.model,
                                messages=retry_messages,
                                tools=self.tools,
                                tool_choice="required"
                            )
                            
                            retry_message = retry_response.choices[0].message
                            
                            if retry_message.tool_calls:
                                # Теперь есть вызов инструмента - обрабатываем его
                                logger.success("Повторный запрос успешно вызвал инструмент")
                                
                                # Обрабатываем вызов инструмента
                                for tool_call in retry_message.tool_calls:
                                    function_name = tool_call.function.name
                                    function_args = json.loads(tool_call.function.arguments)
                                    
                                    logger.debug(f"Вызов MCP инструмента (повторно): {function_name}({function_args})")
                                    
                                    # Проверяем, требует ли операция подтверждения
                                    if function_name in self.OPERATIONS_REQUIRING_CONFIRMATION:
                                        logger.info(f"Операция {function_name} требует подтверждения пользователя")
                                        
                                        normalized_args = function_args.copy()
                                        if function_name == "find_and_update_cell_by_search":
                                            if "searched_value" in normalized_args and "search_value" not in normalized_args:
                                                normalized_args["search_value"] = normalized_args.get("searched_value")
                                            if "searched_column" in normalized_args and "search_column" not in normalized_args:
                                                normalized_args["search_column"] = normalized_args.get("searched_column")
                                        
                                        description = self._format_operation_description(function_name, normalized_args)
                                        
                                        self.pending_ops_manager.add_operation(
                                            user_id=user_id,
                                            tool_name=function_name,
                                            arguments=function_args,
                                            description=description,
                                            user_message=user_message
                                        )
                                        
                                        return json.dumps({
                                            "_type": "confirmation_required",
                                            "message": "Подтвердите выполнение операции:",
                                            "description": description
                                        }, ensure_ascii=False)
                                
                                return "Операция готова к выполнению"
                            else:
                                logger.error("Повторный запрос также не вызвал инструмент")
                                return (
                                    f"⚠️ Не удалось автоматически выполнить операцию. "
                                    f"Пожалуйста, уточните запрос или используйте команду /clear_context для сброса контекста."
                                )
                
                # Проверяем, не является ли это JSON который не был распознан как параметры инструмента
                # Если content выглядит как JSON (содержит ключевые поля), но не был распознан, 
                # пытаемся повторно запросить вызов инструмента
                content_stripped = content.strip()
                looks_like_json = (
                    '{' in content_stripped and '}' in content_stripped and
                    ('spreadsheet_id' in content_stripped or 'search_value' in content_stripped or 
                     'searched_value' in content_stripped or 'column_letter' in content_stripped or
                     'update_column' in content_stripped or 'new_value' in content_stripped)
                )
                
                if looks_like_json and force_tool_use and not parsed_json:
                    logger.warning(
                        f"OpenAI вернул JSON который не был распознан как параметры инструмента: '{content[:200]}...'. "
                        f"Пользователь: {user_id}, сообщение: '{user_message[:50]}...'"
                    )
                    
                    # Повторяем запрос с усиленной инструкцией
                    logger.info("Повторная отправка с принудительным вызовом инструмента (JSON не распознан)")
                    
                    # Добавляем усиленную инструкцию в сообщения
                    retry_messages = messages.copy()
                    retry_messages.append({
                        "role": "assistant",
                        "content": content
                    })
                    retry_messages.append({
                        "role": "user",
                        "content": "НЕМЕДЛЕННО вызови нужный инструмент БЕЗ промежуточного текста и БЕЗ JSON. НЕ отвечай текстом или JSON - просто вызови инструмент через function calling."
                    })
                    
                    # Повторный запрос с обязательным вызовом инструмента
                    retry_response = await self.client.chat.completions.create(
                        model=self.model,
                        messages=retry_messages,
                        tools=self.tools,
                        tool_choice="required"
                    )
                    
                    retry_message = retry_response.choices[0].message
                    
                    if retry_message.tool_calls:
                        # Теперь есть вызов инструмента - обрабатываем его
                        logger.success("Повторный запрос успешно вызвал инструмент")
                        
                        # Обрабатываем вызов инструмента
                        for tool_call in retry_message.tool_calls:
                            function_name = tool_call.function.name
                            function_args = json.loads(tool_call.function.arguments)
                            
                            logger.debug(f"Вызов MCP инструмента (повторно): {function_name}({function_args})")
                            
                            # Проверяем, требует ли операция подтверждения
                            if function_name in self.OPERATIONS_REQUIRING_CONFIRMATION:
                                logger.info(f"Операция {function_name} требует подтверждения пользователя")
                                
                                normalized_args = function_args.copy()
                                if function_name == "find_and_update_cell_by_search":
                                    if "searched_value" in normalized_args and "search_value" not in normalized_args:
                                        normalized_args["search_value"] = normalized_args.get("searched_value")
                                    if "searched_column" in normalized_args and "search_column" not in normalized_args:
                                        normalized_args["search_column"] = normalized_args.get("searched_column")
                                
                                description = self._format_operation_description(function_name, normalized_args)
                                
                                self.pending_ops_manager.add_operation(
                                    user_id=user_id,
                                    tool_name=function_name,
                                    arguments=function_args,
                                    description=description,
                                    user_message=user_message
                                )
                                
                                return json.dumps({
                                    "_type": "confirmation_required",
                                    "message": "Подтвердите выполнение операции:",
                                    "description": description
                                }, ensure_ascii=False)
                        
                        return "Операция готова к выполнению"
                    else:
                        # Даже после повторного запроса не вызвал инструмент
                        logger.error("Повторный запрос также не вызвал инструмент")
                        return (
                            f"⚠️ Не удалось автоматически выполнить операцию. "
                            f"Пожалуйста, уточните запрос или используйте команду /clear_context для сброса контекста."
                        )
                
                # Проверяем, не является ли это промежуточным ответом вместо вызова инструмента
                # Список фраз-маркеров промежуточных ответов
                intermediate_phrases = [
                    "подожд", "сейчас", "выполн", "начну", "обновл", "делаю",
                    "использу", "приступ", "проверя", "ищу", "найду", "теперь",
                    "сначала", "провер", "посмотр", "давай", "для начала"
                ]
                
                content_lower = content.lower()
                is_intermediate = any(phrase in content_lower for phrase in intermediate_phrases)
                
                if is_intermediate and len(content) < 150 and force_tool_use:
                    # Это промежуточный ответ при операции которая должна вызвать инструмент
                    logger.warning(
                        f"OpenAI вернул промежуточный ответ вместо вызова инструмента: '{content}'. "
                        f"Пользователь: {user_id}, сообщение: '{user_message[:50]}...'"
                    )
                    
                    # Повторяем запрос с усиленной инструкцией
                    logger.info("Повторная отправка с принудительным вызовом инструмента")
                    
                    # Добавляем усиленную инструкцию в сообщения
                    retry_messages = messages.copy()
                    retry_messages.append({
                        "role": "assistant",
                        "content": content
                    })
                    retry_messages.append({
                        "role": "user",
                        "content": "НЕМЕДЛЕННО вызови нужный инструмент БЕЗ промежуточного текста. НЕ отвечай текстом - просто вызови инструмент."
                    })
                    
                    # Повторный запрос с обязательным вызовом инструмента
                    retry_response = await self.client.chat.completions.create(
                        model=self.model,
                        messages=retry_messages,
                        tools=self.tools,
                        tool_choice="required"
                    )
                    
                    retry_message = retry_response.choices[0].message
                    
                    if retry_message.tool_calls:
                        # Теперь есть вызов инструмента - обрабатываем его
                        logger.success("Повторный запрос успешно вызвал инструмент")
                        
                        # Рекурсивно вызываем обработку с новым сообщением
                        # Создаем временную историю для обработки вызова инструмента
                        temp_messages = retry_messages.copy()
                        temp_messages.append({
                            "role": "assistant",
                            "content": retry_message.content,
                            "tool_calls": [
                                {
                                    "id": tc.id,
                                    "type": tc.type,
                                    "function": {
                                        "name": tc.function.name,
                                        "arguments": tc.function.arguments
                                    }
                                }
                                for tc in retry_message.tool_calls
                            ]
                        })
                        
                        # Обрабатываем вызов инструмента
                        for tool_call in retry_message.tool_calls:
                            function_name = tool_call.function.name
                            function_args = json.loads(tool_call.function.arguments)
                            
                            logger.debug(f"Вызов MCP инструмента (повторно): {function_name}({function_args})")
                            
                            # Проверяем, требует ли операция подтверждения
                            if function_name in self.OPERATIONS_REQUIRING_CONFIRMATION:
                                logger.info(f"Операция {function_name} требует подтверждения пользователя")
                                
                                normalized_args = function_args.copy()
                                if function_name == "find_and_update_cell_by_search":
                                    if "searched_value" in normalized_args and "search_value" not in normalized_args:
                                        normalized_args["search_value"] = normalized_args.get("searched_value")
                                    if "searched_column" in normalized_args and "search_column" not in normalized_args:
                                        normalized_args["search_column"] = normalized_args.get("searched_column")
                                
                                description = self._format_operation_description(function_name, normalized_args)
                                
                                self.pending_ops_manager.add_operation(
                                    user_id=user_id,
                                    tool_name=function_name,
                                    arguments=function_args,
                                    description=description,
                                    user_message=user_message
                                )
                                
                                return json.dumps({
                                    "_type": "confirmation_required",
                                    "message": "Подтвердите выполнение операции:",
                                    "description": description
                                }, ensure_ascii=False)
                        
                        return "Операция готова к выполнению"
                    else:
                        # Даже после повторного запроса не вызвал инструмент
                        logger.error("Повторный запрос также не вызвал инструмент")
                        return (
                            f"⚠️ Не удалось автоматически выполнить операцию. "
                            f"Пожалуйста, уточните запрос или используйте команду /clear_context для сброса контекста."
                        )
                
                return content
            
        except Exception as e:
            logger.error(f"Ошибка обработки сообщения: {e}")
            return f"Произошла ошибка при обработке запроса: {str(e)}"
    
    async def get_available_tools_description(self) -> str:
        """
        Получить описание доступных инструментов для пользователя
        
        Returns:
            Текстовое описание инструментов
        """
        if not self.tools:
            return "Инструменты еще не загружены"
        
        descriptions = ["Доступные операции с таблицами:"]
        
        for tool in self.tools:
            func = tool["function"]
            descriptions.append(f"\n• {func['name']}: {func['description']}")
        
        return "\n".join(descriptions)
    
    def _format_operation_description(self, function_name: str, arguments: Dict[str, Any]) -> str:
        """
        Форматирование описания операции для пользователя
        
        Args:
            function_name: Название функции
            arguments: Аргументы функции
            
        Returns:
            Человекочитаемое описание операции
        """
        if function_name == "update_cells":
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            sheet = arguments.get("sheet_name", "листе")
            range_name = arguments.get("range_name", "диапазоне")
            values = arguments.get("values", [])
            return f"Обновить ячейки в {spreadsheet} на листе '{sheet}' в диапазоне {range_name} ({len(values)} строк)"
        
        elif function_name == "find_and_update_cell_by_search":
            # Проверяем оба варианта имени параметра
            searched_value = arguments.get("search_value") or arguments.get("searched_value", "значение")
            search_column = arguments.get("search_column") or arguments.get("searched_column", "столбце")
            update_column = arguments.get("update_column", "столбце")
            new_value = arguments.get("new_value", "новое значение")
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            sheet = arguments.get("sheet_name", "листе")
            return f"Найти '{searched_value}' в колонке {search_column} и обновить колонку {update_column} на '{new_value}' в таблице {spreadsheet} на листе '{sheet}'"
        
        elif function_name == "batch_update_cells":
            updates = arguments.get("updates", [])
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            return f"Пакетное обновление {len(updates)} диапазонов в {spreadsheet}"
        
        elif function_name == "add_rows":
            num_rows = arguments.get("num_rows", 1)
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            sheet = arguments.get("sheet_name", "листе")
            values = arguments.get("values", [])
            return f"Добавить {num_rows} строк в {spreadsheet} на листе '{sheet}'" + (f" с данными ({len(values)} строк)" if values else "")
        
        elif function_name == "add_columns":
            num_columns = arguments.get("num_columns", 1)
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            sheet = arguments.get("sheet_name", "листе")
            return f"Добавить {num_columns} столбцов в {spreadsheet} на листе '{sheet}'"
        
        elif function_name == "update_cell_by_row":
            row = arguments.get("row", 0)
            column = arguments.get("update_column", "столбце")
            new_value = arguments.get("new_value", "новое значение")
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            sheet = arguments.get("sheet_name", "листе")
            return f"Обновить строку {row}, столбец {column} на '{new_value}' в {spreadsheet} на листе '{sheet}'"
        
        elif function_name == "create_sheet":
            title = arguments.get("title", "новый лист")
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            return f"Создать новый лист '{title}' в {spreadsheet}"
        
        elif function_name == "rename_sheet":
            old_title = arguments.get("sheet_name", "лист")
            new_title = arguments.get("new_title", "новое название")
            spreadsheet = arguments.get("spreadsheet_id", "таблице")
            return f"Переименовать лист '{old_title}' в '{new_title}' в {spreadsheet}"
        
        elif function_name == "copy_sheet":
            source_sheet = arguments.get("source_sheet_name", "лист")
            source_spreadsheet = arguments.get("source_spreadsheet_id", "таблице")
            dest_spreadsheet = arguments.get("destination_spreadsheet_id", "другую таблицу")
            return f"Скопировать лист '{source_sheet}' из {source_spreadsheet} в {dest_spreadsheet}"
        
        else:
            return f"Операция: {function_name} с аргументами {json.dumps(arguments, ensure_ascii=False)}"
    
    async def execute_confirmed_operation(self, user_id: int) -> Dict[str, Any]:
        """
        Выполнить подтвержденную операцию
        
        Args:
            user_id: ID пользователя
            
        Returns:
            Словарь с результатом и исходным сообщением пользователя
            {
                "success": bool,
                "message": str,
                "user_message": str  # для добавления в историю
            }
        """
        operation = self.pending_ops_manager.get_operation(user_id)
        if not operation:
            return {
                "success": False,
                "message": "Нет ожидающих подтверждения операций",
                "user_message": ""
            }
        
        tool_name = operation["tool_name"]
        arguments = operation["arguments"].copy()  # Копируем чтобы не изменять оригинал
        user_message = operation.get("user_message", "")
        
        logger.info(f"Выполнение подтвержденной операции {tool_name} для пользователя {user_id}")
        logger.debug(f"Аргументы операции (до нормализации): {json.dumps(arguments, ensure_ascii=False, indent=2)}")
        
        # Нормализация аргументов для совместимости
        # OpenAI может передавать searched_value вместо search_value
        if tool_name == "find_and_update_cell_by_search":
            if "searched_value" in arguments and "search_value" not in arguments:
                arguments["search_value"] = arguments.pop("searched_value")
                logger.debug(f"Нормализован searched_value -> search_value: {arguments.get('search_value')}")
            if "searched_column" in arguments and "search_column" not in arguments:
                arguments["search_column"] = arguments.pop("searched_column")
                logger.debug(f"Нормализован searched_column -> search_column: {arguments.get('search_column')}")
        
        logger.debug(f"Аргументы операции (после нормализации): {json.dumps(arguments, ensure_ascii=False, indent=2)}")
        
        try:
            # Выполняем операцию
            result_raw = await self.mcp_client.call_tool(tool_name, arguments)
            
            logger.debug(f"Результат операции {tool_name}: {result_raw}")
            
            # Парсим результат (MCP возвращает строку JSON)
            result = None
            if isinstance(result_raw, str):
                try:
                    result = json.loads(result_raw)
                except json.JSONDecodeError:
                    # Если не JSON, используем как есть
                    result = {"raw": result_raw, "success": True}
            elif isinstance(result_raw, dict):
                result = result_raw
            else:
                result = {"raw": str(result_raw), "success": True}
            
            # Проверяем на множественные совпадения
            if isinstance(result, dict) and result.get("multiple_matches"):
                # НЕ удаляем операцию - она все еще ожидает выбора пользователя
                # Возвращаем специальный формат для обработки множественных совпадений
                return {
                    "success": False,
                    "message": json.dumps({
                        "_type": "multiple_matches",
                        "message": result.get("message", "Найдено несколько совпадений"),
                        "matches": result.get("matches", []),
                        "searched_value": result.get("searched_value") or arguments.get("search_value"),
                        "search_column": result.get("searched_column") or arguments.get("search_column"),
                        "update_column": result.get("update_column") or arguments.get("update_column"),
                        "new_value": arguments.get("new_value"),
                        "spreadsheet_id": arguments.get("spreadsheet_id"),
                        "sheet_name": arguments.get("sheet_name")
                    }, ensure_ascii=False),
                    "user_message": user_message
                }
            
            # Удаляем операцию из ожидающих только если нет множественных совпадений
            self.pending_ops_manager.remove_operation(user_id)
            
            # Формируем ответ
            if isinstance(result, dict):
                if result.get("success"):
                    # Формируем информативное сообщение
                    message_parts = ["✅ Операция успешно выполнена!"]
                    
                    # Добавляем детали если есть
                    if result.get("spreadsheet_title"):
                        message_parts.append(f"Таблица: {result.get('spreadsheet_title')}")
                    if result.get("sheet_title"):
                        message_parts.append(f"Лист: {result.get('sheet_title')}")
                    if result.get("message"):
                        message_parts.append(f"\n{result.get('message')}")
                    elif result.get("raw"):
                        message_parts.append(f"\n{result.get('raw')}")
                    
                    message = "\n".join(message_parts)
                else:
                    error_msg = result.get("error", str(result))
                    
                    # Проверяем, связана ли ошибка с листом таблицы
                    error_str = str(error_msg).lower()
                    is_sheet_error = any(keyword in error_str for keyword in [
                        "worksheet", "лист", "sheet", "not found", "не найден", 
                        "не существует", "does not exist"
                    ])
                    
                    if is_sheet_error:
                        # Пытаемся получить список листов для выбора
                        try:
                            spreadsheet_id = arguments.get("spreadsheet_id")
                            if spreadsheet_id:
                                list_sheets_result = await self.mcp_client.call_tool(
                                    "list_sheets",
                                    {"spreadsheet_id": spreadsheet_id}
                                )
                                
                                if isinstance(list_sheets_result, str):
                                    try:
                                        list_sheets_result = json.loads(list_sheets_result)
                                    except:
                                        list_sheets_result = {"error": list_sheets_result}
                                
                                if isinstance(list_sheets_result, dict) and "sheets" in list_sheets_result:
                                    sheets = list_sheets_result.get("sheets", [])
                                    spreadsheet_title = list_sheets_result.get("spreadsheet_title", "")
                                    
                                    # Возвращаем специальный ответ для выбора листа
                                    return {
                                        "success": False,
                                        "message": json.dumps({
                                            "_type": "sheet_selection_required",
                                            "message": f"Не удалось найти указанный лист в таблице '{spreadsheet_title}'. Пожалуйста, выберите нужный лист:",
                                            "spreadsheet_id": spreadsheet_id,
                                            "spreadsheet_title": spreadsheet_title,
                                            "sheets": sheets,
                                            "original_error": str(error_msg),
                                            "function_name": tool_name,
                                            "function_args": arguments
                                        }, ensure_ascii=False),
                                        "user_message": user_message
                                    }
                        except Exception as list_error:
                            logger.error(f"Ошибка при получении списка листов: {list_error}")
                    
                    # Если есть примерные значения, добавляем их в сообщение
                    if result.get("sample_values"):
                        sample_values = result.get("sample_values", [])
                        if sample_values:
                            error_msg += f"\n\nПримеры значений в колонке {result.get('searched_column', '')}: {', '.join(sample_values[:5])}"
                    
                    message = f"❌ Ошибка выполнения операции:\n\n{error_msg}"
            else:
                message = f"✅ Операция выполнена:\n{str(result)}"
            
            return {
                "success": True,
                "message": message,
                "user_message": user_message
            }
        
        except Exception as e:
            logger.error(f"Ошибка выполнения подтвержденной операции {tool_name}: {e}", exc_info=True)
            # Удаляем операцию даже в случае ошибки
            self.pending_ops_manager.remove_operation(user_id)
            
            error_message = f"❌ Произошла ошибка при выполнении операции:\n{str(e)}"
            if hasattr(e, '__cause__') and e.__cause__:
                error_message += f"\n\nДетали: {str(e.__cause__)}"
            
            return {
                "success": False,
                "message": error_message,
                "user_message": user_message
            }
