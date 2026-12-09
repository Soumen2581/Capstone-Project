"""Harness inspection APIs — policies, snapshots, assigned tools."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status

from app.api.dependencies import OperatorDep, RegistryDep, SessionDep, SettingsDep
from app.harness.policy import policy_for_agent
from app.harness.snapshots import SNAPSHOT_STORE, HarnessSnapshot
from app.harness.types import ToolPermissionPolicy
from app.services import mcp_registry as mcp_registry

router = APIRouter(prefix="/harness", tags=["harness"])


@router.get("/policies/{agent_id}")
async def get_agent_harness_policy(
    agent_id: str,
    registry: RegistryDep,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> ToolPermissionPolicy:
    try:
        agent = await registry.get(agent_id)
    except Exception as exc:  # noqa: BLE001 — registry raises AgentNotFoundError
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="agent not found"
        ) from exc
    tools = []
    if settings.mcp_enabled:
        views = await mcp_registry.list_tools(session, operator.id)
        tools = [mcp_registry.tool_descriptor_from_view(view) for view in views]
    return policy_for_agent(agent, tools)


@router.get("/executions/{execution_key}")
async def get_harness_execution(execution_key: str) -> HarnessSnapshot:
    snap = SNAPSHOT_STORE.get(execution_key)
    if snap is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not found")
    return snap


@router.get("/executions")
async def list_harness_executions(
    task_id: str | None = Query(default=None),
    node_key: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[HarnessSnapshot]:
    return SNAPSHOT_STORE.find(task_id=task_id, node_key=node_key, agent_id=agent_id, limit=limit)


@router.get("/agents/{agent_id}/tools")
async def list_agent_harness_tools(
    agent_id: str,
    registry: RegistryDep,
    session: SessionDep,
    operator: OperatorDep,
    settings: SettingsDep,
) -> dict[str, object]:
    try:
        agent = await registry.get(agent_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="agent not found"
        ) from exc
    tools = []
    if settings.mcp_enabled:
        views = await mcp_registry.list_tools(session, operator.id)
        tools = [mcp_registry.tool_descriptor_from_view(view) for view in views]
    policy = policy_for_agent(agent, tools)
    assigned = [
        {
            "key": f"{tool.server_id}/{tool.name}",
            "server_id": tool.server_id,
            "name": tool.name,
            "description": tool.description,
            "allowed": policy.is_allowed(f"{tool.server_id}/{tool.name}"),
            "requires_approval": policy.requires_approval(f"{tool.server_id}/{tool.name}"),
            "read_only": tool.read_only,
        }
        for tool in tools
    ]
    return {
        "agent_id": agent.id,
        "harness_enabled": settings.harness_enabled,
        "policy": policy,
        "tools": assigned,
    }
