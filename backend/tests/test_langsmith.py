"""Phase 5 — LangSmith tracing shim + offline eval dataset (no network required)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.domain.enums import Capability, ExecutionStatus
from app.harness.executor import HarnessedAgentExecutor
from app.observability.eval_dataset import build_offline_eval_examples, eval_dataset_summary
from app.observability.langsmith import (
    ConfiguredLangsmithTracer,
    NoopLangsmithTracer,
    build_langsmith_tracer,
    get_active_langsmith_tracer,
    set_active_langsmith_tracer,
)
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


def test_langsmith_noop_without_key() -> None:
    settings = Settings(_env_file=None, langsmith_tracing=True, langsmith_api_key=None)
    tracer = build_langsmith_tracer(settings)
    assert isinstance(tracer, NoopLangsmithTracer)
    assert tracer.enabled is False
    assert get_active_langsmith_tracer() is tracer


def test_langsmith_configured_with_key_records_local_spans() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        langsmith_tracing=True,
        langsmith_api_key=SecretStr("test-key-not-real"),
        langsmith_project="unit-test-project",
    )
    tracer = build_langsmith_tracer(settings)
    assert isinstance(tracer, ConfiguredLangsmithTracer)
    assert tracer.enabled is True
    assert tracer.project == "unit-test-project"
    assert tracer.sdk_available is False  # remote disabled in test environment

    handle = tracer.start_span(
        "unit.span",
        inputs={"x": 1},
        task_id="task-1",
        node_key="general",
        agent_id="general-agent",
    )
    finished = handle.end(outputs={"ok": True})
    assert finished.error is None
    assert finished.outputs == {"ok": True}
    recent = tracer.recent_spans(limit=5)
    assert recent
    assert recent[0].name == "unit.span"
    assert recent[0].metadata.get("task_id") == "task-1"
    assert recent[0].metadata.get("langsmith_project") == "unit-test-project"


def test_offline_eval_dataset_from_builtins() -> None:
    examples = build_offline_eval_examples(limit=5)
    assert 1 <= len(examples) <= 5
    assert examples[0]["agent_id"]
    assert "schema" in examples[0]["reference_outputs"]
    summary = eval_dataset_summary()
    assert summary["example_count"] >= len(examples)
    assert summary["name"] == "agent-mesh-builtin-offline"


@pytest.mark.asyncio
async def test_harness_records_trace_span_when_langsmith_enabled() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "traced"})
    settings = Settings(
        _env_file=None,
        environment="test",
        harness_enabled=True,
        langsmith_tracing=True,
        langsmith_api_key=SecretStr("test-key-not-real"),
    )
    tracer = build_langsmith_tracer(settings)
    executor = HarnessedAgentExecutor(
        ProviderRegistry([provider]),
        settings,
        tracer=tracer,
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
    spans = tracer.recent_spans(limit=10)
    assert any(span.name == "harness.agent_attempt" for span in spans)
    attempt = next(span for span in spans if span.name == "harness.agent_attempt")
    assert attempt.outputs is not None
    assert attempt.outputs.get("succeeded") is True
    assert attempt.metadata.get("agent_id") == agent.id


@pytest.mark.asyncio
async def test_observability_routes_status_and_dataset() -> None:
    from httpx import ASGITransport, AsyncClient

    from app.main import create_app

    set_active_langsmith_tracer(NoopLangsmithTracer())
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql+asyncpg://u:p@localhost/db",
        auth_mode="off",
        seed_agents_on_startup=False,
        langsmith_tracing=False,
    )
    app = create_app(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        status = await client.get("/api/v1/observability/langsmith")
        assert status.status_code == 200
        body = status.json()
        assert body["enabled"] is False
        assert body["tracing_flag"] is False

        dataset = await client.get("/api/v1/observability/eval-dataset")
        assert dataset.status_code == 200
        assert dataset.json()["example_count"] >= 1

        spans = await client.get("/api/v1/observability/langsmith/spans")
        assert spans.status_code == 200
        assert spans.json() == []
