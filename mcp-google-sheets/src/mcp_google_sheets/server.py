"""MCP сервер для работы с Google Sheets через gspread."""

import gspread
from pathlib import Path
from typing import Any
from fastmcp import FastMCP
from loguru import logger

# Инициализация FastMCP сервера
mcp = FastMCP(name="GoogleSheetsServer")

# Путь к service account файлу (относительно корня проекта)
SERVICE_ACCOUNT_PATH = Path(__file__).parent.parent.parent.parent / "service-account.json"

# Глобальная переменная для gspread клиента
gc: gspread.Client | None = None


def get_gspread_client() -> gspread.Client:
    """Получить или создать gspread клиент."""
    global gc
    if gc is None:
        logger.info(f"Инициализация gspread клиента с {SERVICE_ACCOUNT_PATH}")
        gc = gspread.service_account(filename=str(SERVICE_ACCOUNT_PATH))
    return gc


def find_worksheet_by_name(spreadsheet: gspread.Spreadsheet, sheet_name: str):
    """
    Найти лист по названию с поддержкой частичного совпадения.
    Сначала пытается точное совпадение, затем ищет по частичному совпадению.
    
    Args:
        spreadsheet: Объект таблицы gspread
        sheet_name: Название листа для поиска
        
    Returns:
        Объект Worksheet или None если не найден
    """
    if not sheet_name:
        return spreadsheet.sheet1
    
    # Сначала пытаемся точное совпадение
    try:
        return spreadsheet.worksheet(sheet_name)
    except gspread.exceptions.WorksheetNotFound:
        pass
    
    # Если точное совпадение не найдено, ищем по частичному совпадению
    sheet_name_lower = sheet_name.lower().strip()
    worksheets = spreadsheet.worksheets()
    
    # Ищем точное совпадение без учета регистра
    for ws in worksheets:
        if ws.title.lower().strip() == sheet_name_lower:
            logger.info(f"Найден лист '{ws.title}' по точному совпадению (без учета регистра) для запроса '{sheet_name}'")
            return ws
    
    # Ищем частичное совпадение (название листа содержит запрос или наоборот)
    for ws in worksheets:
        ws_title_lower = ws.title.lower().strip()
        if sheet_name_lower in ws_title_lower or ws_title_lower in sheet_name_lower:
            logger.info(f"Найден лист '{ws.title}' по частичному совпадению для запроса '{sheet_name}'")
            return ws
    
    # Если ничего не найдено, возвращаем None
    logger.warning(f"Лист с названием '{sheet_name}' не найден. Доступные листы: {[ws.title for ws in worksheets]}")
    return None


@mcp.tool()
def list_all_spreadsheets() -> dict[str, Any]:
    """
    Получить список всех доступных таблиц для сервисного аккаунта.
    
    Returns:
        Словарь со списком таблиц, каждая содержит id, title и url.
    """
    try:
        client = get_gspread_client()
        spreadsheets = client.openall()
        
        result = []
        for sheet in spreadsheets:
            result.append({
                "id": sheet.id,
                "title": sheet.title,
                "url": sheet.url
            })
        
        logger.info(f"Найдено {len(result)} таблиц")
        return {"spreadsheets": result, "count": len(result)}
    except Exception as e:
        logger.error(f"Ошибка при получении списка таблиц: {e}")
        return {"error": str(e), "spreadsheets": []}


@mcp.tool()
def get_sheet_data(spreadsheet_id: str, sheet_name: str = "", range_name: str = "") -> dict[str, Any]:
    """
    Получить данные из листа таблицы.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа (опционально, по умолчанию первый лист)
        range_name: Диапазон ячеек в формате A1 (опционально, например "A1:D10")
        
    Returns:
        Словарь с данными листа
    """
    try:
        client = get_gspread_client()
        
        # Открываем таблицу по ID или названию
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        # Выбираем лист с поддержкой частичного совпадения
        worksheet = find_worksheet_by_name(spreadsheet, sheet_name)
        if worksheet is None:
            available_sheets = [ws.title for ws in spreadsheet.worksheets()]
            return {
                "error": f"Лист '{sheet_name}' не найден в таблице '{spreadsheet.title}'. Доступные листы: {', '.join(available_sheets)}",
                "available_sheets": available_sheets
            }
        
        # Получаем данные
        if range_name:
            data = worksheet.get(range_name)
        else:
            data = worksheet.get_all_values()
        
        logger.info(f"Получены данные из {spreadsheet.title}/{worksheet.title}")
        return {
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "data": data,
            "rows": len(data),
            "columns": len(data[0]) if data else 0
        }
    except Exception as e:
        logger.error(f"Ошибка при получении данных: {e}")
        return {"error": str(e)}


@mcp.tool()
def get_sheet_formulas(spreadsheet_id: str, sheet_name: str = "", range_name: str = "") -> dict[str, Any]:
    """
    Получить формулы из ячеек листа.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа (опционально)
        range_name: Диапазон ячеек в формате A1 (опционально)
        
    Returns:
        Словарь с формулами
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        if sheet_name:
            worksheet = spreadsheet.worksheet(sheet_name)
        else:
            worksheet = spreadsheet.sheet1
        
        # Получаем формулы через batch_get с параметром valueRenderOption
        if range_name:
            formulas = worksheet.get(range_name, value_render_option='FORMULA')
        else:
            formulas = worksheet.get_all_values(value_render_option='FORMULA')
        
        logger.info(f"Получены формулы из {spreadsheet.title}/{worksheet.title}")
        return {
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "formulas": formulas
        }
    except Exception as e:
        logger.error(f"Ошибка при получении формул: {e}")
        return {"error": str(e)}


@mcp.tool()
def update_cells(spreadsheet_id: str, sheet_name: str, range_name: str, values: list[list[Any]]) -> dict[str, Any]:
    """
    Обновить ячейки в таблице.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        range_name: Диапазон ячеек в формате A1 (например "A1:B2")
        values: Двумерный массив значений для записи
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = find_worksheet_by_name(spreadsheet, sheet_name)
        if worksheet is None:
            available_sheets = [ws.title for ws in spreadsheet.worksheets()]
            return {
                "error": f"Лист '{sheet_name}' не найден в таблице '{spreadsheet.title}'. Доступные листы: {', '.join(available_sheets)}",
                "available_sheets": available_sheets,
                "success": False
            }
        worksheet.update(range_name, values)
        
        logger.info(f"Обновлены ячейки {range_name} в {spreadsheet.title}/{worksheet.title}")
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "range": range_name,
            "updated_cells": len(values) * len(values[0]) if values else 0
        }
    except Exception as e:
        logger.error(f"Ошибка при обновлении ячеек: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def batch_update_cells(spreadsheet_id: str, sheet_name: str, updates: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Пакетное обновление нескольких диапазонов ячеек.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        updates: Список словарей с ключами "range" и "values"
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(sheet_name)
        
        # Подготовка данных для batch_update
        data = []
        for update in updates:
            data.append({
                'range': update['range'],
                'values': update['values']
            })
        
        worksheet.batch_update(data)
        
        logger.info(f"Выполнено пакетное обновление {len(updates)} диапазонов в {spreadsheet.title}/{worksheet.title}")
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "updated_ranges": len(updates)
        }
    except Exception as e:
        logger.error(f"Ошибка при пакетном обновлении: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def add_rows(spreadsheet_id: str, sheet_name: str, rows: list[list[Any]], start_row: int | None = None) -> dict[str, Any]:
    """
    Добавить строки в таблицу.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        rows: Список строк для добавления
        start_row: Номер строки для вставки (опционально, если None - добавляется в конец)
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(sheet_name)
        
        if start_row is not None:
            # Вставка в определенную позицию
            worksheet.insert_rows(rows, row=start_row)
            logger.info(f"Вставлено {len(rows)} строк начиная с {start_row}")
        else:
            # Добавление в конец
            worksheet.append_rows(rows)
            logger.info(f"Добавлено {len(rows)} строк в конец")
        
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "rows_added": len(rows)
        }
    except Exception as e:
        logger.error(f"Ошибка при добавлении строк: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def add_columns(spreadsheet_id: str, sheet_name: str, column_count: int, start_column: int | None = None) -> dict[str, Any]:
    """
    Добавить колонки в таблицу.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        column_count: Количество колонок для добавления
        start_column: Индекс колонки для вставки (опционально, если None - добавляется в конец)
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(sheet_name)
        
        if start_column is not None:
            worksheet.insert_cols(col=start_column, number=column_count)
        else:
            # Добавление в конец
            current_cols = worksheet.col_count
            worksheet.add_cols(column_count)
        
        logger.info(f"Добавлено {column_count} колонок в {spreadsheet.title}/{worksheet.title}")
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "columns_added": column_count
        }
    except Exception as e:
        logger.error(f"Ошибка при добавлении колонок: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def list_sheets(spreadsheet_id: str) -> dict[str, Any]:
    """
    Получить список всех листов в таблице.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        
    Returns:
        Список листов с их свойствами
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheets = spreadsheet.worksheets()
        
        result = []
        for ws in worksheets:
            result.append({
                "id": ws.id,
                "title": ws.title,
                "index": ws.index,
                "row_count": ws.row_count,
                "col_count": ws.col_count
            })
        
        logger.info(f"Найдено {len(result)} листов в таблице {spreadsheet.title}")
        return {
            "spreadsheet_title": spreadsheet.title,
            "spreadsheet_id": spreadsheet.id,
            "sheets": result,
            "count": len(result)
        }
    except Exception as e:
        logger.error(f"Ошибка при получении списка листов: {e}")
        return {"error": str(e)}


@mcp.tool()
def create_sheet(spreadsheet_id: str, sheet_name: str, rows: int = 100, cols: int = 26) -> dict[str, Any]:
    """
    Создать новый лист в таблице.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название нового листа
        rows: Количество строк (по умолчанию 100)
        cols: Количество колонок (по умолчанию 26)
        
    Returns:
        Информация о созданном листе
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.add_worksheet(title=sheet_name, rows=rows, cols=cols)
        
        logger.info(f"Создан лист {sheet_name} в таблице {spreadsheet.title}")
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "sheet_id": worksheet.id,
            "rows": rows,
            "cols": cols
        }
    except Exception as e:
        logger.error(f"Ошибка при создании листа: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def rename_sheet(spreadsheet_id: str, old_sheet_name: str, new_sheet_name: str) -> dict[str, Any]:
    """
    Переименовать лист в таблице.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        old_sheet_name: Текущее название листа
        new_sheet_name: Новое название листа
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(old_sheet_name)
        worksheet.update_title(new_sheet_name)
        
        logger.info(f"Лист {old_sheet_name} переименован в {new_sheet_name}")
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "old_name": old_sheet_name,
            "new_name": new_sheet_name
        }
    except Exception as e:
        logger.error(f"Ошибка при переименовании листа: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def copy_sheet(source_spreadsheet_id: str, source_sheet_name: str, dest_spreadsheet_id: str) -> dict[str, Any]:
    """
    Скопировать лист из одной таблицы в другую.
    
    Args:
        source_spreadsheet_id: ID исходной таблицы
        source_sheet_name: Название листа для копирования
        dest_spreadsheet_id: ID целевой таблицы
        
    Returns:
        Информация о скопированном листе
    """
    try:
        client = get_gspread_client()
        
        try:
            source_spreadsheet = client.open_by_key(source_spreadsheet_id)
        except Exception:
            source_spreadsheet = client.open(source_spreadsheet_id)
        
        try:
            dest_spreadsheet = client.open_by_key(dest_spreadsheet_id)
        except Exception:
            dest_spreadsheet = client.open(dest_spreadsheet_id)
        
        source_worksheet = source_spreadsheet.worksheet(source_sheet_name)
        
        # Копирование листа
        copied_worksheet = source_worksheet.copy_to(dest_spreadsheet.id)
        
        logger.info(f"Лист {source_sheet_name} скопирован из {source_spreadsheet.title} в {dest_spreadsheet.title}")
        return {
            "success": True,
            "source_spreadsheet": source_spreadsheet.title,
            "dest_spreadsheet": dest_spreadsheet.title,
            "copied_sheet_id": copied_worksheet['sheetId']
        }
    except Exception as e:
        logger.error(f"Ошибка при копировании листа: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def get_multiple_sheet_data(spreadsheet_id: str, ranges: list[str]) -> dict[str, Any]:
    """
    Получить данные из нескольких диапазонов за один запрос.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        ranges: Список диапазонов в формате "SheetName!A1:B10"
        
    Returns:
        Данные из всех диапазонов
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        # Используем batch_get для получения нескольких диапазонов
        result_data = spreadsheet.batch_get(ranges)
        
        results = []
        for i, data in enumerate(result_data):
            results.append({
                "range": ranges[i],
                "data": data,
                "rows": len(data),
                "columns": len(data[0]) if data else 0
            })
        
        logger.info(f"Получены данные из {len(ranges)} диапазонов")
        return {
            "spreadsheet_title": spreadsheet.title,
            "ranges": results,
            "count": len(results)
        }
    except Exception as e:
        logger.error(f"Ошибка при получении данных из диапазонов: {e}")
        return {"error": str(e)}


@mcp.tool()
def get_multiple_spreadsheet_summary(spreadsheet_ids: list[str]) -> dict[str, Any]:
    """
    Получить сводку по нескольким таблицам.
    
    Args:
        spreadsheet_ids: Список ID таблиц
        
    Returns:
        Сводная информация по всем таблицам
    """
    try:
        client = get_gspread_client()
        
        summaries = []
        for spreadsheet_id in spreadsheet_ids:
            try:
                spreadsheet = client.open_by_key(spreadsheet_id)
                worksheets = spreadsheet.worksheets()
                
                summaries.append({
                    "id": spreadsheet.id,
                    "title": spreadsheet.title,
                    "url": spreadsheet.url,
                    "sheet_count": len(worksheets),
                    "sheets": [{"title": ws.title, "rows": ws.row_count, "cols": ws.col_count} for ws in worksheets]
                })
            except Exception as e:
                logger.warning(f"Не удалось получить данные для таблицы {spreadsheet_id}: {e}")
                summaries.append({
                    "id": spreadsheet_id,
                    "error": str(e)
                })
        
        logger.info(f"Получена сводка по {len(summaries)} таблицам")
        return {
            "spreadsheets": summaries,
            "count": len(summaries)
        }
    except Exception as e:
        logger.error(f"Ошибка при получении сводки: {e}")
        return {"error": str(e)}


@mcp.resource("spreadsheet://{spreadsheet_id}/info")
def get_spreadsheet_info(spreadsheet_id: str) -> dict[str, Any]:
    """
    Получить информацию о таблице (resource).
    
    Args:
        spreadsheet_id: ID таблицы
        
    Returns:
        Информация о таблице
    """
    try:
        client = get_gspread_client()
        spreadsheet = client.open_by_key(spreadsheet_id)
        worksheets = spreadsheet.worksheets()
        
        return {
            "id": spreadsheet.id,
            "title": spreadsheet.title,
            "url": spreadsheet.url,
            "locale": spreadsheet.locale,
            "timezone": spreadsheet.timezone,
            "sheets": [
                {
                    "id": ws.id,
                    "title": ws.title,
                    "index": ws.index,
                    "rows": ws.row_count,
                    "cols": ws.col_count
                }
                for ws in worksheets
            ]
        }
    except Exception as e:
        logger.error(f"Ошибка при получении информации о таблице: {e}")
        return {"error": str(e)}


@mcp.tool()
def analyze_sheet_structure(
    spreadsheet_id: str,
    sheet_name: str = "",
    max_rows: int = 50,
    max_columns: int = 38,
    header_rows: int = 1
) -> dict[str, Any]:
    """
    Проанализировать структуру листа таблицы и вернуть её в формате Markdown.
    Возвращает таблицу с номерами строк и столбцов в формате Markdown.
    Полезно для понимания структуры таблицы перед выполнением операций.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа (опционально, по умолчанию первый лист)
        max_rows: Максимальное количество строк для анализа (по умолчанию 50)
        max_columns: Максимальное количество колонок для анализа (по умолчанию 38)
        header_rows: Количество строк заголовков (по умолчанию 1)
        
    Returns:
        Словарь с markdown таблицей:
        - markdown_table: таблица в формате Markdown с номерами строк и столбцов (основной результат)
        - success: статус выполнения
    """
    try:
        client = get_gspread_client()
        
        # Открываем таблицу
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        # Выбираем лист с поддержкой частичного совпадения
        worksheet = find_worksheet_by_name(spreadsheet, sheet_name)
        if worksheet is None:
            available_sheets = [ws.title for ws in spreadsheet.worksheets()]
            return {
                "error": f"Лист '{sheet_name}' не найден в таблице '{spreadsheet.title}'. Доступные листы: {', '.join(available_sheets)}",
                "success": False,
                "markdown_table": f"Ошибка при анализе структуры листа: {sheet_name}",
                "available_sheets": available_sheets
            }
        
        # Получаем данные
        all_data = worksheet.get_all_values()
        
        if not all_data:
            return {
                "error": "Лист пуст",
                "success": False,
                "markdown_table": "Лист пуст"
            }
        
        # Ограничиваем количество строк для анализа
        rows_to_analyze = min(max_rows + header_rows, len(all_data))
        data_to_analyze = all_data[:rows_to_analyze]
        
        # Определяем количество колонок (ограничиваем max_columns)
        max_cols_in_data = max(len(row) for row in data_to_analyze) if data_to_analyze else 0
        max_cols = min(max_columns, max_cols_in_data)
        
        # Нормализуем данные - дополняем строки до одинаковой длины
        normalized_data = []
        for row in data_to_analyze:
            normalized_row = list(row) + [''] * (max_cols - len(row))
            normalized_data.append(normalized_row[:max_cols])
        
        # Формируем Markdown таблицу
        markdown_lines = []
        
        # Заголовок с информацией о таблице
        total_rows_in_sheet = len(all_data)
        total_cols_in_sheet = max(len(row) for row in all_data) if all_data else 0
        markdown_lines.append(f"# Структура листа '{worksheet.title}' в таблице '{spreadsheet.title}'\n")
        if total_rows_in_sheet > max_rows or total_cols_in_sheet > max_cols:
            markdown_lines.append(f"**Всего в таблице:** {total_rows_in_sheet} строк, {total_cols_in_sheet} колонок | **Показано:** {len(data_to_analyze)} строк, {max_cols} колонок\n")
        else:
            markdown_lines.append(f"**Строк:** {total_rows_in_sheet} | **Колонок:** {total_cols_in_sheet}\n")
        
        # Создаем заголовок таблицы с номерами столбцов
        # Первая колонка - номера строк, затем буквы столбцов, затем данные
        header_row = ["Строка"]
        for col_idx in range(max_cols):
            col_letter = chr(65 + col_idx) if col_idx < 26 else f"{chr(65 + (col_idx // 26) - 1)}{chr(65 + (col_idx % 26))}"
            header_row.append(f"{col_letter}")
        
        # Добавляем заголовок таблицы
        markdown_lines.append("| " + " | ".join(header_row) + " |")
        markdown_lines.append("|" + "|".join(["---"] * (max_cols + 1)) + "|")
        
        # Добавляем строки данных
        for row_idx, row_data in enumerate(normalized_data, start=1):
            # Формируем строку: номер строки + данные
            row_cells = [str(row_idx)] + [str(cell) if cell else "" for cell in row_data]
            # Экранируем символы pipe в данных
            row_cells = [cell.replace("|", "\\|") for cell in row_cells]
            markdown_lines.append("| " + " | ".join(row_cells) + " |")
        
        markdown_table = "\n".join(markdown_lines)
        
        logger.info(f"Проанализирована структура листа {spreadsheet.title}/{worksheet.title} ({len(data_to_analyze)} строк, {max_cols} колонок)")
        
        return {
            "success": True,
            "markdown_table": markdown_table
        }
        
    except Exception as e:
        logger.error(f"Ошибка при анализе структуры листа: {e}", exc_info=True)
        return {
            "error": str(e),
            "success": False,
            "markdown_table": f"Ошибка при анализе структуры листа: {str(e)}"
        }


@mcp.tool()
def find_and_update_cell_by_search(
    spreadsheet_id: str,
    sheet_name: str,
    search_value: str,
    search_column: str | int,
    update_column: str | int,
    new_value: Any,
    exact_match: bool = False,
    skip_header_rows: int = 1
) -> dict[str, Any]:
    """
    Найти строку по значению в указанной колонке и обновить ячейку в другой колонке той же строки.
    Полезно для обновления данных конкретного сотрудника, товара и т.д.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        search_value: Значение для поиска (например, имя сотрудника "Эрматов Асроржон")
        search_column: Колонка для поиска (буква "A" или номер 1)
        update_column: Колонка для обновления (буква "B" или номер 2)
        new_value: Новое значение для записи
        exact_match: Если True - точное совпадение, если False - частичное (по умолчанию False)
        skip_header_rows: Количество строк заголовков для пропуска (по умолчанию 1)
        
    Returns:
        Результат операции с информацией о найденной и обновленной ячейке
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        # Выбираем лист с поддержкой частичного совпадения
        worksheet = find_worksheet_by_name(spreadsheet, sheet_name)
        if worksheet is None:
            available_sheets = [ws.title for ws in spreadsheet.worksheets()]
            return {
                "error": f"Лист '{sheet_name}' не найден в таблице '{spreadsheet.title}'. Доступные листы: {', '.join(available_sheets)}",
                "available_sheets": available_sheets,
                "success": False
            }
        
        # Получаем все данные листа
        all_data = worksheet.get_all_values()
        
        if not all_data:
            return {"error": "Лист пуст", "success": False}
        
        # Преобразуем колонку в номер (если буква)
        def column_to_number(col: str | int) -> int:
            if isinstance(col, int):
                return col
            col = col.upper()
            result = 0
            for char in col:
                result = result * 26 + (ord(char) - ord('A') + 1)
            return result
        
        search_col_num = column_to_number(search_column)
        update_col_num = column_to_number(update_column)
        
        # Ищем все совпадения (пропускаем строки заголовков)
        found_matches = []
        
        logger.debug(f"Поиск '{search_value}' в колонке {search_column}, пропуская {skip_header_rows} строк заголовков")
        
        # Начинаем поиск после строк заголовков
        for idx, row in enumerate(all_data, start=1):
            # Пропускаем строки заголовков
            if idx <= skip_header_rows:
                continue
                
            if len(row) >= search_col_num:
                cell_value = str(row[search_col_num - 1]).strip()
                search_val = str(search_value).strip()
                
                # Пропускаем пустые ячейки
                if not cell_value:
                    continue
                
                is_match = False
                
                if exact_match:
                    if cell_value == search_val:
                        is_match = True
                else:
                    # Улучшенное частичное совпадение:
                    # 1. Проверяем что поисковое значение содержится в ячейке (основной случай)
                    # 2. Или ячейка начинается с поискового значения
                    # 3. Или поисковое значение начинается с ячейки (для сокращений)
                    cell_lower = cell_value.lower()
                    search_lower = search_val.lower()
                    
                    # Улучшенный алгоритм поиска:
                    # 1. Разбиваем поисковое значение на слова
                    search_words_all = [w.strip() for w in search_lower.split() if w.strip()]
                    
                    # 2. Фильтруем слова в скобках - они слишком общие для основного поиска
                    # Например "(сборка)", "(маляр)" встречаются у многих записей
                    search_words = []
                    words_in_brackets = []
                    for word in search_words_all:
                        if word.startswith('(') or word.endswith(')'):
                            words_in_brackets.append(word.strip('()'))
                        else:
                            search_words.append(word)
                    
                    # 3. Проверяем совпадение по ключевым словам (фамилия, имя)
                    # ТРЕБУЕМ совпадения минимум по фамилии
                    if len(search_words) >= 1:
                        first_word = search_words[0]  # Обычно фамилия
                        
                        # Проверяем что первое слово - это НАЧАЛО слова в ячейке, а не подстрока
                        # "Аев" должен находить "Аев Владислав", но НЕ "Мусаев Магомед"
                        first_word_found = False
                        for cell_word in cell_lower.split():
                            if cell_word.startswith(first_word):
                                first_word_found = True
                                break
                        
                        if first_word_found:
                            # Фамилия найдена, проверяем имя если есть
                            if len(search_words) >= 2:
                                second_word = search_words[1]
                                # Проверяем что второе слово (имя) тоже присутствует
                                second_word_found = False
                                for cell_word in cell_lower.split():
                                    if cell_word.startswith(second_word):
                                        second_word_found = True
                                        break
                                
                                if second_word_found:
                                    is_match = True
                                # Если имя не найдено точно, но фамилия совпала - это все равно вероятное совпадение
                                # НО только если в ячейке нет других похожих имен
                                elif second_word in cell_lower:
                                    is_match = True
                            else:
                                # Если только фамилия указана - считаем совпадением
                                is_match = True
                    
                    # 4. Обратный случай: ячейка содержится в поисковом значении (для полных имен)
                    if not is_match and cell_lower in search_lower:
                        is_match = True
                    
                    # 5. Дополнительная проверка слов в скобках ТОЛЬКО если основной поиск уже нашел совпадение
                    # Это нужно чтобы отфильтровать ложные совпадения
                    if is_match and words_in_brackets:
                        # Проверяем что слова в скобках тоже присутствуют
                        for bracket_word in words_in_brackets:
                            if bracket_word not in cell_lower:
                                # Слово из скобок не найдено - это может быть другая запись
                                # Например искали "Аев (сборка)", а нашли "Аев (маляр)"
                                # Пока оставляем is_match = True, так как основное имя совпало
                                pass
                
                if is_match:
                    # Получаем значение из колонки обновления для отображения
                    current_value = None
                    if len(row) >= update_col_num:
                        current_value = row[update_col_num - 1]
                    
                    found_matches.append({
                        "row": idx,
                        "index": idx - 1,
                        "search_cell_value": cell_value,
                        "update_cell_value": current_value,
                        "full_row_data": row[:min(5, len(row))]  # Первые 5 колонок для контекста
                    })
                    logger.debug(f"Совпадение найдено в строке {idx}: '{cell_value}'")
        
        # Если не найдено ни одного совпадения - возвращаем более подробную информацию для отладки
        if not found_matches:
            # Показываем примеры значений из колонки поиска для помощи
            sample_values = []
            for idx, row in enumerate(all_data[skip_header_rows:skip_header_rows+10], start=skip_header_rows+1):
                if len(row) >= search_col_num:
                    cell_val = str(row[search_col_num - 1]).strip()
                    if cell_val:
                        sample_values.append(f"Строка {idx}: '{cell_val}'")
            
            error_msg = (
                f"Не найдена строка со значением '{search_value}' в колонке {search_column}. "
                f"Примеры значений в этой колонке: {', '.join(sample_values[:5])}"
            )
            
            return {
                "error": error_msg,
                "success": False,
                "searched_value": search_value,
                "searched_column": search_column,
                "sample_values": sample_values[:10]
            }
        
        # Если найдено несколько совпадений - возвращаем список для выбора
        if len(found_matches) > 1:
            return {
                "success": False,
                "multiple_matches": True,
                "matches_count": len(found_matches),
                "matches": found_matches,
                "searched_value": search_value,
                "searched_column": search_column,
                "update_column": update_column,
                "message": f"Найдено {len(found_matches)} совпадений. Необходимо выбрать конкретный вариант."
            }
        
        # Если найдено одно совпадение - используем его
        found_match = found_matches[0]
        found_row = found_match["row"]
        found_index = found_match["index"]
        
        # Преобразуем номер колонки обратно в букву для A1 нотации
        def number_to_column(n: int) -> str:
            result = ""
            while n > 0:
                n -= 1
                result = chr(65 + (n % 26)) + result
                n //= 26
            return result
        
        update_cell = f"{number_to_column(update_col_num)}{found_row}"
        
        # Обновляем ячейку
        worksheet.update(update_cell, [[new_value]])
        
        # Получаем старое значение для отчета
        old_value = None
        if len(all_data[found_index]) >= update_col_num:
            old_value = all_data[found_index][update_col_num - 1]
        
        logger.info(
            f"Найдена и обновлена ячейка {update_cell} в {spreadsheet.title}/{worksheet.title}. "
            f"Поиск: '{search_value}' в колонке {search_column}, строка {found_row}. "
            f"Старое значение: {old_value}, новое: {new_value}"
        )
        
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "found_row": found_row,
            "search_column": search_column,
            "update_column": update_column,
            "update_cell": update_cell,
            "old_value": old_value,
            "new_value": new_value,
            "searched_value": search_value
        }
        
    except Exception as e:
        logger.error(f"Ошибка при поиске и обновлении ячейки: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def update_cell_by_row(
    spreadsheet_id: str,
    sheet_name: str,
    row_number: int,
    update_column: str | int,
    new_value: Any
) -> dict[str, Any]:
    """
    Обновить ячейку в конкретной строке по номеру строки.
    Используется после выбора пользователем варианта из множественных совпадений.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        row_number: Номер строки для обновления
        update_column: Колонка для обновления (буква "B" или номер 2)
        new_value: Новое значение для записи
        
    Returns:
        Результат операции
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(sheet_name)
        
        # Преобразуем колонку в номер (если буква)
        def column_to_number(col: str | int) -> int:
            if isinstance(col, int):
                return col
            col = col.upper()
            result = 0
            for char in col:
                result = result * 26 + (ord(char) - ord('A') + 1)
            return result
        
        update_col_num = column_to_number(update_column)
        
        # Преобразуем номер колонки обратно в букву для A1 нотации
        def number_to_column(n: int) -> str:
            result = ""
            while n > 0:
                n -= 1
                result = chr(65 + (n % 26)) + result
                n //= 26
            return result
        
        update_cell = f"{number_to_column(update_col_num)}{row_number}"
        
        # Получаем старое значение
        old_value = None
        try:
            old_value = worksheet.acell(update_cell).value
        except:
            pass
        
        # Обновляем ячейку
        worksheet.update(update_cell, [[new_value]])
        
        logger.info(
            f"Обновлена ячейка {update_cell} в {spreadsheet.title}/{worksheet.title}. "
            f"Строка {row_number}, колонка {update_column}. "
            f"Старое значение: {old_value}, новое: {new_value}"
        )
        
        return {
            "success": True,
            "spreadsheet_title": spreadsheet.title,
            "sheet_title": worksheet.title,
            "row_number": row_number,
            "update_column": update_column,
            "update_cell": update_cell,
            "old_value": old_value,
            "new_value": new_value
        }
        
    except Exception as e:
        logger.error(f"Ошибка при обновлении ячейки по строке: {e}")
        return {"error": str(e), "success": False}


@mcp.tool()
def find_column_by_sample_value(
    spreadsheet_id: str,
    sheet_name: str,
    sample_value: str,
    skip_header_rows: int = 1
) -> dict[str, Any]:
    """
    Найти колонку, содержащую указанное значение (например, имя сотрудника).
    Полезно для определения правильной колонки перед обновлением данных.
    
    Args:
        spreadsheet_id: ID таблицы или её название
        sheet_name: Название листа
        sample_value: Примерное значение для поиска (например, "Эрматов" или "Эрматов Асроржон")
        skip_header_rows: Количество строк заголовков для пропуска (по умолчанию 1)
        
    Returns:
        Информация о найденной колонке и примерах значений
    """
    try:
        client = get_gspread_client()
        
        try:
            spreadsheet = client.open_by_key(spreadsheet_id)
        except Exception:
            spreadsheet = client.open(spreadsheet_id)
        
        worksheet = spreadsheet.worksheet(sheet_name)
        all_data = worksheet.get_all_values()
        
        if not all_data:
            return {"error": "Лист пуст", "success": False}
        
        sample_lower = str(sample_value).lower().strip()
        sample_words = [w.strip() for w in sample_lower.split() if w.strip()]
        
        # Ищем в первых 10 колонках
        found_columns = []
        
        for col_idx in range(min(10, len(all_data[0]) if all_data else 0)):
            col_letter = chr(65 + col_idx)  # A, B, C, ...
            matches = []
            
            # Проверяем значения в этой колонке (пропуская заголовки)
            for row_idx, row in enumerate(all_data[skip_header_rows:skip_header_rows+20], start=skip_header_rows+1):
                if len(row) > col_idx:
                    cell_value = str(row[col_idx]).strip()
                    if cell_value:
                        cell_lower = cell_value.lower()
                        
                        # Проверяем совпадение
                        is_match = False
                        if sample_lower in cell_lower or cell_lower in sample_lower:
                            is_match = True
                        elif sample_words:
                            # Проверяем совпадение по словам
                            for word in sample_words:
                                if len(word) > 3 and word in cell_lower:
                                    is_match = True
                                    break
                        
                        if is_match:
                            matches.append({
                                "row": row_idx,
                                "value": cell_value
                            })
            
            if matches:
                found_columns.append({
                    "column": col_letter,
                    "column_number": col_idx + 1,
                    "matches": matches[:5]  # Первые 5 совпадений
                })
        
        if found_columns:
            # Возвращаем колонку с наибольшим количеством совпадений
            best_column = max(found_columns, key=lambda x: len(x["matches"]))
            
            return {
                "success": True,
                "spreadsheet_title": spreadsheet.title,
                "sheet_title": worksheet.title,
                "found_column": best_column["column"],
                "column_number": best_column["column_number"],
                "matches": best_column["matches"],
                "all_found_columns": found_columns
            }
        else:
            return {
                "success": False,
                "error": f"Не найдена колонка со значением '{sample_value}'",
                "searched_value": sample_value
            }
        
    except Exception as e:
        logger.error(f"Ошибка при поиске колонки: {e}")
        return {"error": str(e), "success": False}


if __name__ == "__main__":
    # Запуск сервера
    logger.info("Запуск MCP сервера для Google Sheets")
    mcp.run()

