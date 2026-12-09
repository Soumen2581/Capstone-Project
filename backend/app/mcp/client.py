"""MCP client manager protocol — concrete SDK wiring lands in Phase 2."""

from __future__ import annotations

from typing import Any, Protocol

from app.core.config import Settings
from app.mcp.types import McpServerConfig, McpToolDescriptor


class McpClientManager(Protocol):
    """Connect, discover, invoke — never shells out outside the allowlist."""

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
    """Factory kept import-safe: SDK-backed manager is selected only when enabled."""
    if not settings.mcp_enabled:
        return DisabledMcpClientManager(settings)
    # Phase 2: return SdkMcpClientManager(settings)
    return DisabledMcpClientManager(settings)
