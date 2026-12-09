"""Context assembly for a single agent attempt (size-bounded)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.harness.types import ToolPermissionPolicy
from app.mcp.types import McpToolDescriptor
from app.schemas.agent import AgentDefinition
from app.schemas.execution import AgentInput


class AssembledContext(BaseModel):
    """Filtered context handed to the model / optional LangChain path."""

    task_objective: str
    agent_id: str
    agent_name: str
    capabilities: list[str] = Field(default_factory=list)
    tool_summaries: list[str] = Field(default_factory=list)
    upstream_summaries: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    char_budget: int = 12_000


def assemble_context(
    agent: AgentDefinition,
    agent_input: AgentInput,
    *,
    tools: list[McpToolDescriptor] | None = None,
    policy: ToolPermissionPolicy | None = None,
    remaining_budget_usd: float | None = None,
    char_budget: int = 12_000,
) -> AssembledContext:
    """Build a bounded context — never dump the whole application state."""
    tools = tools or []
    policy = policy or ToolPermissionPolicy()
    allowed = [t for t in tools if policy.is_allowed(f"{t.server_id}/{t.name}")]

    tool_summaries: list[str] = []
    for tool in allowed[:40]:
        line = f"{tool.server_id}/{tool.name}: {tool.description}".strip()
        tool_summaries.append(line[:240])

    upstream_summaries: list[str] = []
    for item in agent_input.upstream[:12]:
        snippet = str(item.payload)[:400]
        upstream_summaries.append(f"{item.node_key} ({item.agent_id}): {snippet}")

    constraints = [
        f"max_tool_calls={policy.max_tool_calls}",
        f"max_duration_seconds={policy.max_duration_seconds}",
    ]
    if remaining_budget_usd is not None:
        constraints.append(f"remaining_budget_usd={remaining_budget_usd}")

    ctx = AssembledContext(
        task_objective=agent_input.objective[:2_000],
        agent_id=agent.id,
        agent_name=agent.name,
        capabilities=sorted(c.value for c in agent.capabilities),
        tool_summaries=tool_summaries,
        upstream_summaries=upstream_summaries,
        constraints=constraints,
        char_budget=char_budget,
    )
    return _truncate(ctx, char_budget)


def _truncate(ctx: AssembledContext, budget: int) -> AssembledContext:
    blob = ctx.model_dump()
    encoded = str(blob)
    if len(encoded) <= budget:
        return ctx
    # Drop oldest upstream first, then tools.
    while len(str(ctx.model_dump())) > budget and ctx.upstream_summaries:
        ctx.upstream_summaries.pop(0)
    while len(str(ctx.model_dump())) > budget and ctx.tool_summaries:
        ctx.tool_summaries.pop()
    return ctx


def context_as_prompt_block(ctx: AssembledContext) -> dict[str, Any]:
    """Compact dict suitable for logging (no secrets) or prompt annexes."""
    return ctx.model_dump()
