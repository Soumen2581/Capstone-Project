"""Concrete MCP client manager with HTTP transport + stdio allowlist gate."""

from __future__ import annotations

import time
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger
from app.mcp.http_client import McpHttpClient, McpHttpError
from app.mcp.security import assert_http_endpoint, assert_stdio_allowed
from app.mcp.types import (
    McpConnectionStatus,
    McpServerConfig,
    McpToolDescriptor,
    McpTransport,
)

logger = get_logger(__name__)


class SdkMcpClientManager:
    """Connect / discover / invoke. Stdio requires allowlist; HTTP uses JSON-RPC MCP."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._clients: dict[str, McpHttpClient] = {}
        self._status: dict[str, McpConnectionStatus] = {}

    async def connect(self, server: McpServerConfig) -> None:
        if server.transport == McpTransport.STDIO:
            assert_stdio_allowed(list(server.command or []), self._settings)
            # Official stdio SDK path is optional; refuse until installed + wired.
            try:
                import mcp  # noqa: F401
            except ImportError as exc:
                raise RuntimeError(
                    "stdio MCP requires the optional `mcp` package "
                    "(pip install -r requirements-mcp.txt)"
                ) from exc
            raise RuntimeError(
                "stdio MCP connect is reserved for the SDK adapter; "
                "register the local demo server with transport=streamable_http"
            )

        if server.transport != McpTransport.STREAMABLE_HTTP:
            raise ValueError(f"unsupported MCP transport: {server.transport}")
        if not server.endpoint:
            raise ValueError("streamable_http MCP server requires endpoint")
        endpoint = assert_http_endpoint(
            server.endpoint,
            allow_http_localhost=not self._settings.is_production,
        )
        token = (
            server.auth_token.get_secret_value() if server.auth_token is not None else None
        )
        client = McpHttpClient(
            endpoint,
            auth_token=token,
            timeout_seconds=self._settings.mcp_tool_timeout_seconds,
        )
        self._status[server.id] = McpConnectionStatus.CONNECTING
        try:
            await client.initialize()
        except Exception:
            self._status[server.id] = McpConnectionStatus.ERROR
            raise
        self._clients[server.id] = client
        self._status[server.id] = McpConnectionStatus.CONNECTED
        logger.info("mcp_connected", server_id=server.id, transport=server.transport.value)

    async def disconnect(self, server_id: str) -> None:
        self._clients.pop(server_id, None)
        self._status[server_id] = McpConnectionStatus.DISCONNECTED

    async def discover_tools(self, server_id: str) -> list[McpToolDescriptor]:
        client = self._clients.get(server_id)
        if client is None:
            raise RuntimeError(f"MCP server {server_id!r} is not connected")
        tools = await client.list_tools()
        return [
            tool.model_copy(update={"server_id": server_id})
            for tool in tools
        ]

    async def call_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        client = self._clients.get(server_id)
        if client is None:
            raise RuntimeError(f"MCP server {server_id!r} is not connected")
        started = time.perf_counter()
        try:
            if timeout_seconds is not None:
                client._timeout = timeout_seconds  # noqa: SLF001 — call-scoped override
            result = await client.call_tool(tool_name, arguments)
        except McpHttpError:
            logger.warning(
                "mcp_tool_failed",
                server_id=server_id,
                tool_name=tool_name,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
            )
            raise
        logger.info(
            "mcp_tool_succeeded",
            server_id=server_id,
            tool_name=tool_name,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        return result

    def connection_status(self, server_id: str) -> McpConnectionStatus:
        return self._status.get(server_id, McpConnectionStatus.UNKNOWN)


def build_mcp_client_manager(settings: Settings) -> SdkMcpClientManager | Any:
    from app.mcp.client import DisabledMcpClientManager

    if not settings.mcp_enabled:
        return DisabledMcpClientManager(settings)
    return SdkMcpClientManager(settings)
