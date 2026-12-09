"""MCP client manager factory — disabled unless ``MCP_ENABLED=true``."""

from __future__ import annotations

from typing import Any, Protocol

from app.core.config import Settings
from app.mcp.types import McpServerConfig, McpToolDescriptor


class McpClientManager(Protocol):
    async def connect(self, server: McpServerConfig) -> None: ...

    async def disconnect(self, server_id: str) -> None: ...

    async def discover_tools(self, server_id: str) -> list[McpToolDescriptor]: ...

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> Any: ...


class DisabledMcpClientManager:
    """No-op manager used when ``MCP_ENABLED=false``."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def connect(self, server: McpServerConfig) -> None:
        raise RuntimeError("MCP is disabled (set MCP_ENABLED=true)")

    async def disconnect(self, server_id: str) -> None:
        return None

    async def discover_tools(self, server_id: str) -> list[McpToolDescriptor]:
        return []

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        raise RuntimeError("MCP is disabled (set MCP_ENABLED=true)")


def build_mcp_client_manager(settings: Settings) -> McpClientManager:
    from app.mcp.manager import build_mcp_client_manager as _build

    return _build(settings)
