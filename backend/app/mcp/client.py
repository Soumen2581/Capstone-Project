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

    async def connect(self, server: McpServerConfig) -> None:  # noqa: ARG002
        raise RuntimeError("MCP is disabled (set MCP_ENABLED=true)")

    async def disconnect(self, server_id: str) -> None:  # noqa: ARG002
        return None

    async def discover_tools(self, server_id: str) -> list[McpToolDescriptor]:  # noqa: ARG002
        return []

    async def call_tool(
        self,
        server_id: str,  # noqa: ARG002
        tool_name: str,  # noqa: ARG002
        arguments: dict[str, Any],  # noqa: ARG002
        *,
        timeout_seconds: float | None = None,  # noqa: ARG002
    ) -> Any:
        raise RuntimeError("MCP is disabled (set MCP_ENABLED=true)")


def build_mcp_client_manager(settings: Settings) -> McpClientManager:
    from app.mcp.manager import build_mcp_client_manager as _build

    return _build(settings)
