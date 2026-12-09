"""Build tool permission policies from agent declarations + MCP tool catalogue."""

from __future__ import annotations

from app.harness.types import ToolPermissionPolicy
from app.mcp.types import McpToolDescriptor
from app.schemas.agent import AgentDefinition


def policy_for_agent(
    agent: AgentDefinition,
    mcp_tools: list[McpToolDescriptor] | None = None,
) -> ToolPermissionPolicy:
    """Derive an allowlist from the agent and discovered MCP tools.

    - If the agent declares ``tools``, only matching MCP tool names (or
      ``server/name`` keys) are allowed.
    - If the agent declares no tools and MCP tools exist, only read-only MCP tools
      are allowed by default (no unrestricted write tools).
    - Declarative agent ``tools`` entries that are not MCP tools remain listed so
      future non-MCP tool runtimes can honour them.
    """
    mcp_tools = mcp_tools or []
    declared = set(agent.tools)
    allowed: list[str] = []
    denied: list[str] = []
    read_only: list[str] = []
    approval: list[str] = []

    for tool in mcp_tools:
        key = f"{tool.server_id}/{tool.name}"
        if declared and tool.name not in declared and key not in declared:
            denied.append(key)
            continue
        if not declared and not tool.read_only:
            denied.append(key)
            continue
        allowed.append(key)
        if tool.read_only:
            read_only.append(key)
        if tool.requires_approval:
            approval.append(key)

    for name in declared:
        if "/" not in name and not any(t.name == name for t in mcp_tools):
            allowed.append(name)

    return ToolPermissionPolicy(
        allowed_tools=allowed,
        denied_tools=denied,
        read_only_tools=read_only,
        approval_required_tools=approval,
        max_tool_calls=max(5, min(50, int(20))),
        max_duration_seconds=float(agent.limits.timeout_seconds),
    )


def assert_tool_permitted(policy: ToolPermissionPolicy, tool_key: str) -> None:
    if not policy.is_allowed(tool_key):
        raise PermissionError(f"tool {tool_key!r} is not permitted by harness policy")
    if policy.requires_approval(tool_key):
        raise PermissionError(
            f"tool {tool_key!r} requires human approval before invocation"
        )
