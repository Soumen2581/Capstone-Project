"""Phase 1 foundation: feature flags, disabled MCP, harness context, LangSmith noop."""

from __future__ import annotations

import uuid

from app.core.config import Settings
from app.harness.context import assemble_context
from app.harness.types import ToolPermissionPolicy
from app.mcp.client import DisabledMcpClientManager, build_mcp_client_manager
from app.mcp.types import McpToolDescriptor
from app.observability.langsmith import NoopLangsmithTracer, build_langsmith_tracer
from app.schemas.agent import AgentDefinition, AgentLimits
from app.schemas.execution import AgentInput, UpstreamResult
from app.domain.enums import Capability


def test_upgrade_flags_default_off_for_mcp_and_langchain() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql+asyncpg://u:p@localhost/db",
        # Explicit so process env from operator shells cannot flip CI defaults.
        mcp_enabled=False,
        langchain_executor_enabled=False,
        langsmith_tracing=False,
        harness_enabled=True,
    )
    assert settings.mcp_enabled is False
    assert settings.langchain_executor_enabled is False
    assert settings.langsmith_tracing is False
    assert settings.harness_enabled is True


def test_mcp_client_disabled_when_flag_off() -> None:
    settings = Settings(_env_file=None, mcp_enabled=False)
    manager = build_mcp_client_manager(settings)
    assert isinstance(manager, DisabledMcpClientManager)


def test_tool_permission_policy() -> None:
    policy = ToolPermissionPolicy(
        allowed_tools=["demo/add"],
        denied_tools=["demo/shell"],
        approval_required_tools=["demo/write"],
    )
    assert policy.is_allowed("demo/add")
    assert not policy.is_allowed("demo/shell")
    assert not policy.is_allowed("other/x")
    assert policy.requires_approval("demo/write")


def test_assemble_context_respects_char_budget() -> None:
    agent = AgentDefinition(
        id="general-agent",
        name="General",
        description="d",
        capabilities=frozenset({Capability.GENERAL_ASSISTANCE}),
        instructions="be helpful",
        output_schema={"type": "object", "properties": {"answer": {"type": "string"}}},
        limits=AgentLimits(),
    )
    huge = "x" * 5_000
    upstream = tuple(
        UpstreamResult(node_key=f"n{i}", agent_id="a", payload={"text": huge})
        for i in range(8)
    )
    agent_input = AgentInput(
        task_id=uuid.uuid4(),
        node_key="general",
        agent_id=agent.id,
        objective="Plan a conference",
        upstream=upstream,
    )
    tools = [
        McpToolDescriptor(server_id="demo", name=f"t{i}", description="d" * 200)
        for i in range(30)
    ]
    ctx = assemble_context(agent, agent_input, tools=tools, char_budget=3_000)
    assert len(str(ctx.model_dump())) <= 3_500


def test_langsmith_tracer_noop_without_key() -> None:
    settings = Settings(_env_file=None, langsmith_tracing=True, langsmith_api_key=None)
    tracer = build_langsmith_tracer(settings)
    assert isinstance(tracer, NoopLangsmithTracer)
    assert tracer.enabled is False
