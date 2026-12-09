"""Persist MCP servers/tools and drive connect / discover / invoke."""

from __future__ import annotations

import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.mcp.client import McpClientManager, build_mcp_client_manager
from app.mcp.security import assert_http_endpoint, assert_stdio_allowed, redact_arguments
from app.mcp.types import (
    McpConnectionStatus,
    McpServerConfig,
    McpToolDescriptor,
    McpTransport,
)
from app.models.mcp import McpServerRecord, McpToolInvocationRecord, McpToolRecord
from app.services.provider_connections import decrypt_secret, encrypt_secret

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")


class McpServerCreate(BaseModel):
    id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    transport: McpTransport
    endpoint: str | None = None
    command: list[str] = Field(default_factory=list)
    auth_token: SecretStr | None = None
    enabled: bool = True


class McpServerView(BaseModel):
    id: str
    name: str
    description: str
    transport: str
    endpoint: str | None
    command: list[str]
    enabled: bool
    connection_status: str
    health_detail: str | None
    has_auth_token: bool
    tool_count: int = 0
    last_discovered_at: datetime | None = None


class McpToolView(BaseModel):
    server_id: str
    name: str
    description: str
    input_schema: dict[str, object]
    requires_approval: bool
    read_only: bool
    enabled: bool


class McpInvokeRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    workflow_id: uuid.UUID | None = None
    node_key: str | None = None
    agent_id: str | None = None


def _validate_id(value: str) -> str:
    cleaned = value.strip().lower()
    if not _ID_RE.fullmatch(cleaned):
        raise ValueError(
            "server id must be 2–64 chars of lowercase letters, digits, _ or -"
        )
    return cleaned


def _to_config(row: McpServerRecord, settings: Settings) -> McpServerConfig:
    token = None
    if row.encrypted_auth_token:
        token = SecretStr(decrypt_secret(settings, row.encrypted_auth_token))
    command = [str(item) for item in (row.command or [])]
    return McpServerConfig(
        id=row.id,
        name=row.name,
        description=row.description,
        transport=McpTransport(row.transport),
        endpoint=row.endpoint,
        command=command,
        auth_token=token,
        enabled=row.enabled,
        connection_status=McpConnectionStatus(row.connection_status),
        health_detail=row.health_detail,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _view(row: McpServerRecord, tool_count: int = 0) -> McpServerView:
    return McpServerView(
        id=row.id,
        name=row.name,
        description=row.description,
        transport=row.transport,
        endpoint=row.endpoint,
        command=[str(item) for item in (row.command or [])],
        enabled=row.enabled,
        connection_status=row.connection_status,
        health_detail=row.health_detail,
        has_auth_token=bool(row.encrypted_auth_token),
        tool_count=tool_count,
        last_discovered_at=row.last_discovered_at,
    )


async def list_servers(session: AsyncSession, owner_id: str) -> list[McpServerView]:
    rows = (
        await session.execute(
            select(McpServerRecord).where(McpServerRecord.owner_id == owner_id)
        )
    ).scalars().all()
    views: list[McpServerView] = []
    for row in rows:
        count = len(
            (
                await session.execute(
                    select(McpToolRecord).where(McpToolRecord.server_id == row.id)
                )
            )
            .scalars()
            .all()
        )
        views.append(_view(row, count))
    return views


async def get_server(
    session: AsyncSession, owner_id: str, server_id: str
) -> McpServerRecord | None:
    return (
        await session.execute(
            select(McpServerRecord).where(
                McpServerRecord.id == server_id,
                McpServerRecord.owner_id == owner_id,
            )
        )
    ).scalar_one_or_none()


async def create_server(
    session: AsyncSession,
    settings: Settings,
    owner_id: str,
    body: McpServerCreate,
) -> McpServerView:
    if not settings.mcp_enabled:
        raise RuntimeError("MCP is disabled (set MCP_ENABLED=true)")
    server_id = _validate_id(body.id)
    existing = await session.get(McpServerRecord, server_id)
    if existing is not None:
        raise ValueError(f"MCP server {server_id!r} already exists")

    if body.transport == McpTransport.STDIO:
        assert_stdio_allowed(body.command, settings)
        endpoint = None
        command = list(body.command)
    else:
        if not body.endpoint:
            raise ValueError("endpoint is required for streamable_http")
        endpoint = assert_http_endpoint(
            body.endpoint,
            allow_http_localhost=not settings.is_production,
        )
        command = []

    encrypted = None
    if body.auth_token is not None and body.auth_token.get_secret_value().strip():
        encrypted = encrypt_secret(settings, body.auth_token.get_secret_value().strip())

    row = McpServerRecord(
        id=server_id,
        name=body.name.strip(),
        description=body.description.strip(),
        transport=body.transport.value,
        endpoint=endpoint,
        command=command,
        encrypted_auth_token=encrypted,
        enabled=body.enabled,
        connection_status=McpConnectionStatus.UNKNOWN.value,
        owner_id=owner_id,
    )
    session.add(row)
    await session.flush()
    return _view(row, 0)


async def connect_and_discover(
    session: AsyncSession,
    settings: Settings,
    owner_id: str,
    server_id: str,
    manager: McpClientManager | None = None,
) -> McpServerView:
    row = await get_server(session, owner_id, server_id)
    if row is None:
        raise LookupError(server_id)
    if not row.enabled:
        raise RuntimeError("MCP server is disabled")

    manager = manager or build_mcp_client_manager(settings)
    config = _to_config(row, settings)
    try:
        await manager.connect(config)
        tools = await manager.discover_tools(server_id)
        row.connection_status = McpConnectionStatus.CONNECTED.value
        row.health_detail = f"discovered {len(tools)} tool(s)"
        row.last_discovered_at = datetime.now(UTC)
    except Exception as exc:  # noqa: BLE001 — persist failure detail for operators
        row.connection_status = McpConnectionStatus.ERROR.value
        row.health_detail = str(exc)[:500]
        await session.flush()
        raise

    await session.execute(delete(McpToolRecord).where(McpToolRecord.server_id == server_id))
    for tool in tools:
        session.add(
            McpToolRecord(
                server_id=server_id,
                name=tool.name,
                description=tool.description,
                input_schema=tool.input_schema,
                requires_approval=tool.requires_approval,
                read_only=tool.read_only,
                enabled=True,
            )
        )
    await session.flush()
    return _view(row, len(tools))


async def list_tools(
    session: AsyncSession, owner_id: str, server_id: str | None = None
) -> list[McpToolView]:
    servers = (
        await session.execute(
            select(McpServerRecord.id).where(McpServerRecord.owner_id == owner_id)
        )
    ).scalars().all()
    owned = set(servers)
    stmt = select(McpToolRecord)
    if server_id:
        if server_id not in owned:
            return []
        stmt = stmt.where(McpToolRecord.server_id == server_id)
    else:
        if not owned:
            return []
        stmt = stmt.where(McpToolRecord.server_id.in_(owned))
    rows = (await session.execute(stmt)).scalars().all()
    return [
        McpToolView(
            server_id=row.server_id,
            name=row.name,
            description=row.description,
            input_schema=dict(row.input_schema or {}),
            requires_approval=row.requires_approval,
            read_only=row.read_only,
            enabled=row.enabled,
        )
        for row in rows
    ]


async def invoke_tool(
    session: AsyncSession,
    settings: Settings,
    owner_id: str,
    server_id: str,
    tool_name: str,
    body: McpInvokeRequest,
    manager: McpClientManager | None = None,
) -> dict[str, Any]:
    row = await get_server(session, owner_id, server_id)
    if row is None:
        raise LookupError(server_id)
    tool = (
        await session.execute(
            select(McpToolRecord).where(
                McpToolRecord.server_id == server_id,
                McpToolRecord.name == tool_name,
            )
        )
    ).scalar_one_or_none()
    if tool is None or not tool.enabled:
        raise LookupError(f"{server_id}/{tool_name}")
    if tool.requires_approval:
        raise PermissionError(
            f"tool {tool_name!r} requires human approval before invocation"
        )

    manager = manager or build_mcp_client_manager(settings)
    # Ensure connected for this process.
    try:
        await manager.connect(_to_config(row, settings))
    except Exception:
        # connect may fail if already connected depending on manager; try discover path
        if row.connection_status != McpConnectionStatus.CONNECTED.value:
            raise

    started = time.perf_counter()
    status = "succeeded"
    error = None
    result: Any = None
    try:
        result = await manager.call_tool(
            server_id,
            tool_name,
            body.arguments,
            timeout_seconds=settings.mcp_tool_timeout_seconds,
        )
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        error = str(exc)[:500]
        raise
    finally:
        session.add(
            McpToolInvocationRecord(
                server_id=server_id,
                tool_name=tool_name,
                operator_id=owner_id,
                workflow_id=body.workflow_id,
                node_key=body.node_key,
                agent_id=body.agent_id,
                status=status,
                error=error,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                arguments_meta=redact_arguments(body.arguments),
            )
        )
        await session.flush()

    return {"server_id": server_id, "tool": tool_name, "result": result}


def tool_descriptor_from_view(view: McpToolView) -> McpToolDescriptor:
    return McpToolDescriptor(
        server_id=view.server_id,
        name=view.name,
        description=view.description,
        input_schema=view.input_schema,
        requires_approval=view.requires_approval,
        read_only=view.read_only,
    )
