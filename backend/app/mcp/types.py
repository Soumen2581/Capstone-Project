"""Shared MCP value objects — no SDK imports so Demo Mode stays light."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, SecretStr


class McpTransport(StrEnum):
    STDIO = "stdio"
    STREAMABLE_HTTP = "streamable_http"


class McpConnectionStatus(StrEnum):
    UNKNOWN = "unknown"
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"


class McpServerConfig(BaseModel):
    """Operator-facing server registration (secrets never serialised to clients)."""

    id: str
    name: str
    description: str = ""
    transport: McpTransport
    #: For STREAMABLE_HTTP — https URL only in production.
    endpoint: str | None = None
    #: For STDIO — argv[0] must match ``Settings.mcp_stdio_allowlist``.
    command: list[str] | None = None
    #: Bearer or other header secret; never returned by the API.
    auth_token: SecretStr | None = None
    enabled: bool = True
    connection_status: McpConnectionStatus = McpConnectionStatus.UNKNOWN
    health_detail: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class McpToolDescriptor(BaseModel):
    """Discovered tool schema exposed to the harness / capability layer."""

    server_id: str
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    read_only: bool = True
