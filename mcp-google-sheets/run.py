"""Скрипт для запуска MCP сервера в режиме SSE."""

from src.mcp_google_sheets.server import mcp
from loguru import logger

if __name__ == "__main__":
    logger.info("Запуск MCP Google Sheets сервера на http://localhost:8000/sse")
    
    # Запуск FastMCP сервера в режиме SSE
    # SSE эндпоинт будет доступен на /sse
    mcp.run(transport="sse", host="0.0.0.0", port=8000)

