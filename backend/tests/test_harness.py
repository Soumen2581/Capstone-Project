"""Phase 3 harness: policy, snapshots, executor wrap (no Postgres)."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import Settings
from app.domain.enums import Capability, ExecutionStatus
from app.harness.executor import HarnessedAgentExecutor, build_agent_executor
from app.harness.policy import assert_tool_permitted, policy_for_agent
from app.harness.snapshots import SNAPSHOT_STORE
from app.mcp.types import McpToolDescriptor
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition, AgentLimits, ModelPreference
from app.schemas.execution import AgentInput
from app.services.agent_executor import AgentExecutor


def _agent(*, tools: tuple[str, ...] = ()) -> AgentDefinition:
    return AgentDefinition(
        id="general-agent",
        name="General",
        description="helper",
        capabilities=frozenset({Capability.GENERAL_ASSISTANCE}),
        instructions="be helpful",
        output_schema={
            "type": "object",
            "properties": {"answer": {"type": "string"}},
            "required": ["answer"],
        },
        tools=tools,
        limits=AgentLimits(timeout_seconds=30, max_cost_usd=0.5),
        model_preference=ModelPreference(),
    )


def test_policy_allows_declared_mcp_tools_only() -> None:
    tools = [
        McpToolDescriptor(server_id="demo", name="calculator_add", description="add", read_only=True),
        McpToolDescriptor(
            server_id="demo",
            name="dangerous_write",
            description="write",
            read_only=False,
            requires_approval=True,
        ),
    ]
    policy = policy_for_agent(_agent(tools=("calculator_add",)), tools)
    assert policy.is_allowed("demo/calculator_add")
    assert not policy.is_allowed("demo/dangerous_write")
    assert_tool_permitted(policy, "demo/calculator_add")
    with pytest.raises(PermissionError):
        assert_tool_permitted(policy, "demo/dangerous_write")


def test_policy_defaults_to_read_only_when_agent_has_no_tools() -> None:
    tools = [
        McpToolDescriptor(server_id="demo", name="docs_search", read_only=True),
        McpToolDescriptor(server_id="demo", name="shell", read_only=False),
    ]
    policy = policy_for_agent(_agent(tools=()), tools)
    assert policy.is_allowed("demo/docs_search")
    assert not policy.is_allowed("demo/shell")


def test_approval_required_tools_block() -> None:
    tools = [
        McpToolDescriptor(
            server_id="demo",
            name="docs_search",
            read_only=True,
            requires_approval=True,
        )
    ]
    policy = policy_for_agent(_agent(tools=("docs_search",)), tools)
    with pytest.raises(PermissionError, match="requires human approval"):
        assert_tool_permitted(policy, "demo/docs_search")


def test_build_agent_executor_respects_harness_flag() -> None:
    providers = ProviderRegistry([FakeProvider()])
    plain = build_agent_executor(
        providers, Settings(_env_file=None, harness_enabled=False)
    )
    wrapped = build_agent_executor(
        providers, Settings(_env_file=None, harness_enabled=True)
    )
    assert type(plain) is AgentExecutor
    assert isinstance(wrapped, HarnessedAgentExecutor)


@pytest.mark.asyncio
async def test_harnessed_executor_records_snapshot() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "hello from harness"})
    providers = ProviderRegistry([provider])

    executor = HarnessedAgentExecutor(
        providers,
        Settings(_env_file=None, harness_enabled=True),
        mcp_tools=[
            McpToolDescriptor(server_id="demo", name="calculator_add", read_only=True)
        ],
    )
    agent = _agent(tools=("calculator_add",))
    agent_input = AgentInput(
        task_id=uuid.uuid4(),
        node_key="general",
        agent_id=agent.id,
        objective="Say hello",
    )
    output = await executor.execute(agent, agent_input)
    assert output.status is ExecutionStatus.SUCCEEDED
    snaps = SNAPSHOT_STORE.find(task_id=str(agent_input.task_id), node_key="general")
    assert snaps
    assert snaps[0].state.value == "completed"
    assert snaps[0].context_summary["agent_id"] == agent.id
    assert "calculator_add" in str(snaps[0].context_summary.get("tool_summaries"))
    assert provider.requests
