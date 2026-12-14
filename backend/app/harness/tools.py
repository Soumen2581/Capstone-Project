"""Harness-mediated MCP tool invocation with policy + approval gates."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.enums import NetworkEventType
from app.harness.policy import assert_tool_permitted, policy_for_agent
from app.harness.snapshots import SNAPSHOT_STORE
from app.mcp.types import McpToolDescriptor
from app.messaging.store import EventLog
from app.schemas.agent import AgentDefinition
from app.services import mcp_registry as registry

logger = get_logger(__name__)


async def invoke_mcp_tool_with_policy(
    session: AsyncSession,
    settings: Settings,
    *,
    owner_id: str,
    agent: AgentDefinition,
    server_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    workflow_id: uuid.UUID | None = None,
    node_key: str | None = None,
    mcp_tools: list[McpToolDescriptor] | None = None,
) -> dict[str, Any]:
    """Enforce harness policy before calling the MCP registry invoke path."""
    tools = mcp_tools
    if tools is None:
        views = await registry.list_tools(session, owner_id)
        tools = [registry.tool_descriptor_from_view(view) for view in views]

    policy = policy_for_agent(agent, tools)
    tool_key = f"{server_id}/{tool_name}"
    try:
        assert_tool_permitted(policy, tool_key)
    except PermissionError as exc:
        event = (
            NetworkEventType.TOOL_APPROVAL_REQUIRED
            if policy.requires_approval(tool_key)
            else NetworkEventType.TOOL_DENIED
        )
        await EventLog(session).append(
            event,
            actor_id=agent.id,
            workflow_id=workflow_id,
            payload={
                "server_id": server_id,
                "tool": tool_name,
                "agent_id": agent.id,
                "node_key": node_key,
                "reason": str(exc),
            },
        )
        raise

    # Budget: refuse when a snapshot already hit max_tool_calls for this node.
    if node_key is not None:
        recent = SNAPSHOT_STORE.find(agent_id=agent.id, node_key=node_key, limit=5)
        for snap in recent:
            if snap.tool_call_count >= policy.max_tool_calls:
                await EventLog(session).append(
                    NetworkEventType.TOOL_DENIED,
                    actor_id=agent.id,
                    workflow_id=workflow_id,
                    payload={
                        "server_id": server_id,
                        "tool": tool_name,
                        "reason": "max_tool_calls exceeded",
                        "max_tool_calls": policy.max_tool_calls,
                    },
                )
                raise PermissionError(
                    f"harness max_tool_calls ({policy.max_tool_calls}) exceeded for {node_key}"
                )

    result = await registry.invoke_tool(
        session,
        settings,
        owner_id,
        server_id,
        tool_name,
        registry.McpInvokeRequest(
            arguments=arguments,
            workflow_id=workflow_id,
            node_key=node_key,
            agent_id=agent.id,
        ),
    )
    await EventLog(session).append(
        NetworkEventType.TOOL_INVOKED,
        actor_id=agent.id,
        workflow_id=workflow_id,
        payload={
            "server_id": server_id,
            "tool": tool_name,
            "agent_id": agent.id,
            "node_key": node_key,
        },
    )
    if node_key is not None:
        for snap in SNAPSHOT_STORE.find(agent_id=agent.id, node_key=node_key, limit=1):
            snap.tool_call_count += 1
            SNAPSHOT_STORE.put(snap)
            break
    logger.info(
        "harness_tool_invoked",
        agent_id=agent.id,
        server_id=server_id,
        tool_name=tool_name,
        node_key=node_key,
    )
    return result
