"""
MCP клиент для работы с Google Sheets через SSE.
Использует mcp.client для подключения к MCP серверу.
"""

import asyncio
from typing import Any, Dict, List, Optional
from loguru import logger
from mcp import ClientSession
from mcp.client.sse import sse_client
from config import Config


class MCPClient:
    """Клиент для работы с MCP сервером Google Sheets"""
    
    def __init__(self, url: str = None):
        """
        Инициализация клиента
        
        Args:
            url: URL MCP сервера (по умолчанию из Config)
        """
        self.url = url or Config.MCP_SERVER_URL
        self.session: Optional[ClientSession] = None
        self._context_manager = None
        self._streams = None
        
    async def connect(self) -> None:
        """Подключение к MCP серверу"""
        try:
            logger.info(f"Подключение к MCP серверу: {self.url}")
            
            # Создаем соединение через SSE
            self._context_manager = sse_client(self.url)
            self._streams = await self._context_manager.__aenter__()
            read_stream, write_stream = self._streams
            
            # Создаем сессию
            self.session = ClientSession(read_stream, write_stream)
            await self.session.__aenter__()
            
            # Инициализируем соединение
            await self.session.initialize()
            
            logger.success("Успешно подключено к MCP серверу")
            
        except Exception as e:
            logger.error(f"Ошибка подключения к MCP серверу: {e}")
            raise
    
    async def disconnect(self) -> None:
        """Отключение от MCP сервера"""
        try:
            if self.session:
                await self.session.__aexit__(None, None, None)
                self.session = None
            
            if self._context_manager:
                await self._context_manager.__aexit__(None, None, None)
                self._context_manager = None
                self._streams = None
            
            logger.info("Отключено от MCP сервера")
            
        except Exception as e:
            logger.warning(f"Ошибка при отключении: {e}")
    
    async def list_tools(self) -> List[Dict[str, Any]]:
        """
        Получить список доступных инструментов
        
        Returns:
            Список инструментов с их описанием
        """
        if not self.session:
            raise RuntimeError("Клиент не подключен. Вызовите connect() сначала")
        
        try:
            result = await self.session.list_tools()
            tools = []
            for tool in result.tools:
                tools.append({
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.inputSchema
                })
            return tools
            
        except Exception as e:
            logger.error(f"Ошибка получения списка инструментов: {e}")
            raise
    
    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """
        Вызов инструмента MCP
        
        Args:
            tool_name: Имя инструмента
            arguments: Аргументы для инструмента
            
        Returns:
            Результат выполнения инструмента
        """
        if not self.session:
            raise RuntimeError("Клиент не подключен. Вызовите connect() сначала")
        
        try:
            logger.debug(f"Вызов инструмента: {tool_name} с аргументами: {arguments}")
            
            result = await self.session.call_tool(tool_name, arguments=arguments)
            
            # Извлекаем содержимое результата
            if result.content:
                content = result.content[0]
                if hasattr(content, 'text'):
                    return content.text
                return str(content)
            
            return None
            
        except Exception as e:
            logger.error(f"Ошибка вызова инструмента {tool_name}: {e}")
            raise
    
    async def __aenter__(self):
        """Async context manager entry"""
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.disconnect()


# Singleton instance для использования в боте
_mcp_client: Optional[MCPClient] = None


async def get_mcp_client() -> MCPClient:
    """
    Получить глобальный экземпляр MCP клиента
    
    Returns:
        Экземпляр MCPClient
    """
    global _mcp_client
    
    if _mcp_client is None:
        _mcp_client = MCPClient()
        await _mcp_client.connect()
    
    return _mcp_client


async def close_mcp_client() -> None:
    """Закрыть глобальный экземпляр MCP клиента"""
    global _mcp_client
    
    if _mcp_client:
        await _mcp_client.disconnect()
        _mcp_client = None
