"""Phase 7 — upgrade hardening: MCP demo + FakeProvider + harness + security gates.

No Postgres / live LangSmith / live LLM required. Uses the ASGI demo MCP server and
scripted FakeProvider so CI stays hermetic.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.core.config import Settings
from app.domain.enums import Capability, ExecutionStatus
from app.harness.executor import HarnessedAgentExecutor
from app.harness.policy import assert_tool_permitted, policy_for_agent
from app.harness.snapshots import SNAPSHOT_STORE
from app.harness.tools import invoke_mcp_tool_with_policy
from app.mcp.http_client import McpHttpClient
from app.mcp.security import assert_http_endpoint, redact_arguments
from app.mcp.types import McpToolDescriptor
from app.observability.langsmith import build_langsmith_tracer
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition, AgentLimits, ModelPreference
from app.schemas.execution import AgentInput

_DEMO_DIR = Path(__file__).resolve().parents[2] / "services" / "mcp-demo"
sys.path.insert(0, str(_DEMO_DIR))
import server as demo_server  # noqa: E402
from server import app as demo_app  # noqa: E402


def _agent(*, tools: tuple[str, ...] = ("calculator_add",)) -> AgentDefinition:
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


@pytest.mark.asyncio
async def test_upgrade_path_mcp_demo_plus_fake_provider_harness(tmp_path: Path) -> None:
    """Real local MCP tools + mocked LLM attempt + harness snapshot + local trace."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "guide.md").write_text("Agent Mesh uses a DAG engine.\n", encoding="utf-8")
    demo_server.DOCS_ROOT = docs.resolve()

    transport = ASGITransport(app=demo_app)
    async with AsyncClient(transport=transport, base_url="http://mcp-demo") as http:
        client = McpHttpClient("http://mcp-demo")

        async def _rpc(method: str, params: dict[str, object] | None = None) -> object | None:
            payload: dict[str, object] = {"jsonrpc": "2.0", "id": 1, "method": method}
            if params is not None:
                payload["params"] = params
            response = await http.post("/mcp", json=payload)
            assert response.status_code == 200
            body = response.json()
            assert not body.get("error")
            return cast(object | None, body.get("result"))

        client._rpc = _rpc  # type: ignore[method-assign]
        await client.initialize()
        tools = await client.list_tools()
        assert {tool.name for tool in tools} >= {"calculator_add", "docs_search"}
        calc = await client.call_tool("calculator_add", {"a": 10, "b": 32})
        assert calc["structuredContent"]["sum"] == 42

    provider = FakeProvider()
    provider.queue_json({"answer": "DAG ok"})
    settings = Settings(
        _env_file=None,
        environment="test",
        harness_enabled=True,
        langchain_executor_enabled=False,
        langsmith_tracing=True,
        langsmith_api_key=SecretStr("phase7-test-key"),
    )
    tracer = build_langsmith_tracer(settings)
    executor = HarnessedAgentExecutor(
        ProviderRegistry([provider]),
        settings,
        mcp_tools=[
            McpToolDescriptor(
                server_id="mcp-demo",
                name="calculator_add",
                description="add",
                read_only=True,
            )
        ],
        tracer=tracer,
    )
    agent = _agent()
    task_id = uuid.uuid4()
    output = await executor.execute(
        agent,
        AgentInput(
            task_id=task_id,
            node_key="general",
            agent_id=agent.id,
            objective="Confirm the DAG path",
        ),
    )
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "DAG ok"}
    assert provider.requests

    snaps = SNAPSHOT_STORE.find(task_id=str(task_id), node_key="general")
    assert snaps and snaps[0].state.value == "completed"
    spans = tracer.recent_spans(limit=5)
    assert any(span.name == "harness.agent_attempt" for span in spans)


@pytest.mark.asyncio
async def test_harness_policy_blocks_before_registry_invoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _agent(tools=("calculator_add",))
    tools = [
        McpToolDescriptor(server_id="mcp-demo", name="calculator_add", read_only=True),
        McpToolDescriptor(
            server_id="mcp-demo",
            name="shell_exec",
            read_only=False,
            requires_approval=True,
        ),
    ]
    policy = policy_for_agent(agent, tools)
    assert_tool_permitted(policy, "mcp-demo/calculator_add")
    with pytest.raises(PermissionError):
        assert_tool_permitted(policy, "mcp-demo/shell_exec")

    session = MagicMock()
    settings = Settings(_env_file=None, environment="test", harness_enabled=True)
    monkeypatch.setattr(
        "app.harness.tools.EventLog",
        lambda _session: MagicMock(append=AsyncMock()),
    )
    with pytest.raises(PermissionError, match="not permitted|requires human approval"):
        await invoke_mcp_tool_with_policy(
            session,
            settings,
            owner_id="operator",
            agent=agent,
            server_id="mcp-demo",
            tool_name="shell_exec",
            arguments={},
            mcp_tools=tools,
        )


@pytest.mark.asyncio
async def test_harness_allows_permitted_tool_through_stub_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _agent(tools=("calculator_add",))
    tools = [
        McpToolDescriptor(server_id="mcp-demo", name="calculator_add", read_only=True),
    ]
    session = MagicMock()
    settings = Settings(_env_file=None, environment="test", harness_enabled=True)

    async def _invoke(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"structuredContent": {"sum": 7}}

    monkeypatch.setattr(
        "app.harness.tools.registry.invoke_tool",
        AsyncMock(side_effect=_invoke),
    )
    monkeypatch.setattr(
        "app.harness.tools.EventLog",
        lambda _session: MagicMock(append=AsyncMock()),
    )

    result = await invoke_mcp_tool_with_policy(
        session,
        settings,
        owner_id="operator",
        agent=agent,
        server_id="mcp-demo",
        tool_name="calculator_add",
        arguments={"a": 3, "b": 4},
        node_key="general",
        mcp_tools=tools,
    )
    assert result["structuredContent"]["sum"] == 7


def test_http_endpoint_hardening_rejects_ssrf_and_embedded_creds() -> None:
    assert assert_http_endpoint("https://tools.example.com/mcp").startswith("https://")
    with pytest.raises(ValueError, match="credentials"):
        assert_http_endpoint("https://user:pass@tools.example.com/mcp")
    with pytest.raises(ValueError, match="not allowed"):
        assert_http_endpoint("http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError, match="https"):
        assert_http_endpoint("http://evil.internal/mcp")
    with pytest.raises(ValueError, match="http\\(s\\)"):
        assert_http_endpoint("file:///etc/passwd")


def test_redact_nested_secret_keys() -> None:
    meta = redact_arguments(
        {
            "payload": {"api_key": "should-not-leak", "count": 2},
            "token": "abc",
        }
    )
    assert meta["token"] == {"redacted": True, "type": "str"}
    nested = meta["payload"]
    assert isinstance(nested, dict)
    assert "api_key" in nested["redacted_keys"]
    assert "should-not-leak" not in str(meta)
