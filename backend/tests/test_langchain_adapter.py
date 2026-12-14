"""Phase 4 — optional LangChain adapters (packages may be absent in Demo Mode / CI)."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import Settings
from app.domain.enums import Capability, ExecutionStatus
from app.harness.executor import HarnessedAgentExecutor
from app.langchain_adapter.availability import langchain_available, langchain_mcp_available
from app.mcp.types import McpToolDescriptor
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition, AgentLimits, ModelPreference
from app.schemas.execution import AgentInput


def _agent() -> AgentDefinition:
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
        limits=AgentLimits(timeout_seconds=30, max_cost_usd=0.5),
        model_preference=ModelPreference(),
    )


def test_langchain_availability_helpers_are_safe() -> None:
    assert isinstance(langchain_available(), bool)
    assert isinstance(langchain_mcp_available(), bool)
    if not langchain_available():
        assert langchain_mcp_available() is False


@pytest.mark.asyncio
async def test_harness_langchain_flag_still_reaches_provider() -> None:
    """Flag on must succeed whether LangChain is installed (adapter) or not (fallback)."""
    provider = FakeProvider()
    provider.queue_json({"answer": "fallback-ok"})
    executor = HarnessedAgentExecutor(
        ProviderRegistry([provider]),
        Settings(_env_file=None, harness_enabled=True, langchain_executor_enabled=True),
    )
    agent = _agent()
    output = await executor.execute(
        agent,
        AgentInput(
            task_id=uuid.uuid4(),
            node_key="general",
            agent_id=agent.id,
            objective="Say hello",
        ),
    )
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "fallback-ok"}
    assert provider.requests  # FakeProvider still served the call


@pytest.mark.asyncio
async def test_langchain_flag_off_uses_normal_attempt() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "direct"})
    executor = HarnessedAgentExecutor(
        ProviderRegistry([provider]),
        Settings(_env_file=None, harness_enabled=True, langchain_executor_enabled=False),
    )
    agent = _agent()
    output = await executor.execute(
        agent,
        AgentInput(
            task_id=uuid.uuid4(),
            node_key="general",
            agent_id=agent.id,
            objective="Say hello",
        ),
    )
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "direct"}


@pytest.mark.skipif(not langchain_available(), reason="langchain_core not installed")
@pytest.mark.asyncio
async def test_provider_backed_chat_model_delegates_to_fake_provider() -> None:
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.langchain_adapter.provider_chat import build_langchain_chat_model

    provider = FakeProvider()
    provider.queue_json({"answer": "via-langchain"})
    model = provider.get_model_capabilities()[0]
    chat = build_langchain_chat_model(provider, model)
    result = await chat.ainvoke(
        [
            SystemMessage(content="You are a test double."),
            HumanMessage(content='Return {"answer":"via-langchain"}'),
        ]
    )
    assert "via-langchain" in str(result.content)
    assert provider.requests
    assert result.response_metadata["provider"] == "fake"


@pytest.mark.skipif(not langchain_available(), reason="langchain_core not installed")
@pytest.mark.asyncio
async def test_harness_langchain_path_succeeds_when_installed() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "lc-path"})
    executor = HarnessedAgentExecutor(
        ProviderRegistry([provider]),
        Settings(_env_file=None, harness_enabled=True, langchain_executor_enabled=True),
    )
    agent = _agent()
    output = await executor.execute(
        agent,
        AgentInput(
            task_id=uuid.uuid4(),
            node_key="general",
            agent_id=agent.id,
            objective="Say hello",
        ),
    )
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "lc-path"}


@pytest.mark.skipif(not langchain_available(), reason="langchain_core not installed")
@pytest.mark.asyncio
async def test_mcp_descriptors_become_langchain_tools() -> None:
    from app.langchain_adapter.mcp_tools import mcp_descriptors_to_langchain_tools

    calls: list[tuple[str, str, dict[str, object]]] = []

    async def call_tool(
        server_id: str, tool_name: str, arguments: dict[str, object]
    ) -> dict[str, object]:
        calls.append((server_id, tool_name, arguments))
        a = arguments.get("a", 0)
        b = arguments.get("b", 0)
        assert isinstance(a, (int, float))
        assert isinstance(b, (int, float))
        return {"sum": a + b}

    tools = mcp_descriptors_to_langchain_tools(
        [
            McpToolDescriptor(
                server_id="demo",
                name="calculator_add",
                description="Add two numbers",
                input_schema={
                    "type": "object",
                    "properties": {
                        "a": {"type": "number"},
                        "b": {"type": "number"},
                    },
                    "required": ["a", "b"],
                },
                read_only=True,
            )
        ],
        call_tool=call_tool,
    )
    assert len(tools) == 1
    assert tools[0].name == "demo__calculator_add"
    result = await tools[0].ainvoke({"a": 2, "b": 3})
    assert '"sum": 5' in result or '"sum":5' in result.replace(" ", "")
    assert calls == [("demo", "calculator_add", {"a": 2, "b": 3})]
