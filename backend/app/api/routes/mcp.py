"""MCP server registry and tool APIs."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from app.api.dependencies import OperatorDep, SessionDep, SettingsDep
from app.services import mcp_registry as registry

router = APIRouter(prefix="/mcp", tags=["mcp"])


def _require_mcp(settings: SettingsDep) -> None:
    if not settings.mcp_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MCP is disabled (set MCP_ENABLED=true)",
        )


@router.get("/servers")
async def list_mcp_servers(
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> list[registry.McpServerView]:
    _require_mcp(settings)
    return await registry.list_servers(session, operator.id)


@router.post("/servers", status_code=status.HTTP_201_CREATED)
async def create_mcp_server(
    body: registry.McpServerCreate,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> registry.McpServerView:
    _require_mcp(settings)
    try:
        return await registry.create_server(session, settings, operator.id, body)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc


@router.get("/servers/{server_id}")
async def get_mcp_server(
    server_id: str,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> registry.McpServerView:
    _require_mcp(settings)
    rows = await registry.list_servers(session, operator.id)
    for row in rows:
        if row.id == server_id:
            return row
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="MCP server not found")


@router.post("/servers/{server_id}/connect")
async def connect_mcp_server(
    server_id: str,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> registry.McpServerView:
    """Connect and discover tools in one step (also available via /discover)."""
    _require_mcp(settings)
    try:
        return await registry.connect_and_discover(session, settings, operator.id, server_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found") from exc
    except Exception as exc:  # noqa: BLE001 — surface connect errors to the operator
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc)[:500],
        ) from exc


@router.post("/servers/{server_id}/discover")
async def discover_mcp_tools(
    server_id: str,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> registry.McpServerView:
    return await connect_mcp_server(server_id, session, operator, settings)


@router.get("/tools")
async def list_mcp_tools(
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
    server_id: str | None = Query(default=None),
) -> list[registry.McpToolView]:
    _require_mcp(settings)
    return await registry.list_tools(session, operator.id, server_id=server_id)


@router.post("/servers/{server_id}/tools/{tool_name}/invoke")
async def invoke_mcp_tool(
    server_id: str,
    tool_name: str,
    body: registry.McpInvokeRequest,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> dict[str, object]:
    _require_mcp(settings)
    try:
        if body.agent_id and settings.harness_enabled:
            from app.agents.registry import DatabaseAgentRegistry
            from app.harness.tools import invoke_mcp_tool_with_policy

            try:
                agent = await DatabaseAgentRegistry(session).get(body.agent_id)
            except Exception as exc:  # noqa: BLE001 — AgentNotFoundError
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="agent not found"
                ) from exc
            return await invoke_mcp_tool_with_policy(
                session,
                settings,
                owner_id=operator.id,
                agent=agent,
                server_id=server_id,
                tool_name=tool_name,
                arguments=body.arguments,
                workflow_id=body.workflow_id,
                node_key=body.node_key,
            )
        return await registry.invoke_tool(
            session, settings, operator.id, server_id, tool_name, body
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc)[:500],
        ) from exc
