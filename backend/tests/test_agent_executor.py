"""Agent executor tests.

Every path an agent can take is covered here with a scripted provider: success, invalid
output, timeout, provider failure, budget refusal, and unroutable model. These are the
paths the workflow engine will make retry decisions from, so they must return data
rather than raise.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid

import pytest

from app.agents.builtin import SECURITY_AGENT
from app.domain.enums import Capability, ErrorKind, ExecutionStatus, ModelTrait
from app.providers.base import CompletionRequest, CompletionResponse, ModelSpec, estimate_tokens
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition, AgentLimits, ModelPreference
from app.schemas.execution import AgentInput, TokenUsage
from app.services.agent_executor import AgentExecutor, ExecutionContext

SIMPLE_SCHEMA: dict[str, object] = {
    "type": "object",
    "required": ["answer"],
    "properties": {"answer": {"type": "string"}, "score": {"type": "integer"}},
}


def simple_agent(**overrides: object) -> AgentDefinition:
    defaults: dict[str, object] = {
        "id": "simple-agent",
        "name": "Simple",
        "description": "A test agent.",
        "capabilities": frozenset({Capability.SUMMARISATION}),
        "instructions": "Answer the question.",
        "output_schema": SIMPLE_SCHEMA,
        "model_preference": ModelPreference(min_context_tokens=1_000),
    }
    defaults.update(overrides)
    return AgentDefinition(**defaults)


def input_for(agent: AgentDefinition, **overrides: object) -> AgentInput:
    defaults: dict[str, object] = {
        "task_id": uuid.uuid4(),
        "node_key": "main",
        "agent_id": agent.id,
        "objective": "What is the answer?",
    }
    defaults.update(overrides)
    return AgentInput(**defaults)


def executor_with(provider: FakeProvider) -> AgentExecutor:
    return AgentExecutor(ProviderRegistry([provider]))


# ---------------------------------------------------------------------------
# Success
# ---------------------------------------------------------------------------


async def test_valid_output_is_returned_as_a_payload() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "forty-two", "score": 42})
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "forty-two", "score": 42}
    assert output.error is None


async def test_success_records_usage_cost_and_latency() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok"})
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.usage.total_tokens > 0
    assert output.cost_usd > 0
    assert output.latency_ms >= 0
    assert output.provider == "fake"
    assert output.model is not None
    assert output.routing_reason  # why this model was chosen
    assert isinstance(output.routing_alternatives, tuple)
    assert len(output.model_calls) == 1
    assert output.model_calls[0].provider == output.provider
    assert output.model_calls[0].model == output.model
    assert output.model_calls[0].usage == output.usage
    assert output.model_calls[0].cost_usd == output.cost_usd


async def test_summary_is_extracted_when_the_agent_provides_one() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok", "summary": "Everything checks out."})
    agent = simple_agent(
        output_schema={
            "type": "object",
            "required": ["answer"],
            "properties": {"answer": {"type": "string"}, "summary": {"type": "string"}},
        }
    )

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.summary == "Everything checks out."


async def test_json_wrapped_in_a_code_fence_is_recovered() -> None:
    provider = FakeProvider(default_response='```json\n{"answer": "fenced"}\n```')
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    # Models wrap output in fences despite instructions; recovering is far cheaper than
    # burning a retry.
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "fenced"}


async def test_prompt_contains_the_objective_and_the_schema() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok"})
    agent = simple_agent()

    await executor_with(provider).execute(agent, input_for(agent, objective="Find the bug"))

    request = provider.requests[0]
    assert "Find the bug" in request.user_prompt
    assert "answer" in request.system_prompt
    assert agent.instructions in request.system_prompt


async def test_upstream_results_are_passed_as_structured_sections() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok"})
    agent = simple_agent()
    from app.schemas.execution import UpstreamResult

    await executor_with(provider).execute(
        agent,
        input_for(
            agent,
            upstream=(
                UpstreamResult(
                    node_key="security",
                    agent_id="security-agent",
                    payload={"findings": [{"severity": "high", "issue": "SQL injection"}]},
                ),
            ),
        ),
    )

    prompt = provider.requests[0].user_prompt
    assert "security-agent" in prompt
    assert "SQL injection" in prompt
    # No transcript: the hand-off carries the payload, not a conversation.
    assert "assistant:" not in prompt.lower()


async def test_feedback_is_labelled_for_the_agent() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok"})
    agent = simple_agent()

    await executor_with(provider).execute(
        agent, input_for(agent, attempt=2, feedback="test_login failed: null pointer")
    )

    prompt = provider.requests[0].user_prompt
    assert "Required corrections" in prompt
    assert "test_login failed" in prompt
    assert "attempt 2" in prompt


# ---------------------------------------------------------------------------
# Invalid output
# ---------------------------------------------------------------------------


async def test_non_json_output_is_invalid_not_an_exception() -> None:
    provider = FakeProvider(default_response="I'm afraid I can't do that.")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.INVALID_OUTPUT
    assert output.error is not None
    assert output.error.kind is ErrorKind.INVALID_OUTPUT
    # Retryable: a different sample from the same model may well conform.
    assert output.error.is_retryable is True


async def test_output_missing_a_required_field_is_invalid() -> None:
    # Every ranked model must misbehave, or fallback rescues the attempt.
    provider = FakeProvider(default_response=json.dumps({"score": 10}))
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.INVALID_OUTPUT
    assert output.error is not None
    assert "answer" in output.error.message


async def test_output_with_a_wrong_type_is_invalid() -> None:
    provider = FakeProvider(default_response=json.dumps({"answer": "ok", "score": "not-a-number"}))
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.INVALID_OUTPUT


async def test_invalid_output_still_records_the_spend() -> None:
    provider = FakeProvider(default_response="garbage")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    # The call was made and billed; pretending it was free would understate cost.
    assert output.cost_usd > 0


async def test_invalid_output_preserves_the_raw_text_for_debugging() -> None:
    provider = FakeProvider(default_response="total nonsense")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.error is not None
    assert output.error.details["raw_output"] == "total nonsense"


# ---------------------------------------------------------------------------
# Provider failures
# ---------------------------------------------------------------------------


async def test_provider_failure_is_returned_as_a_classified_error() -> None:
    provider = FakeProvider()
    provider.queue_failure(ErrorKind.PROVIDER_UNAVAILABLE, "upstream is down")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.FAILED
    assert output.error is not None
    assert output.error.kind is ErrorKind.PROVIDER_UNAVAILABLE
    assert output.error.is_retryable is True


async def test_authentication_failure_is_not_retryable() -> None:
    provider = FakeProvider()
    provider.queue_failure(ErrorKind.AUTHENTICATION, "bad key")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.error is not None
    assert output.error.is_retryable is False


async def test_unroutable_model_requirement_fails_without_a_call() -> None:
    provider = FakeProvider()
    agent = simple_agent(model_preference=ModelPreference(min_context_tokens=10_000_000))

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.FAILED
    assert output.error is not None
    assert output.error.kind is ErrorKind.PROVIDER_UNAVAILABLE
    assert output.error.is_retryable is False
    assert provider.requests == []


# ---------------------------------------------------------------------------
# Timeout
# ---------------------------------------------------------------------------


class SlowProvider(FakeProvider):
    """A provider that takes longer than the agent's timeout allows."""

    async def generate(self, request: CompletionRequest) -> CompletionResponse:
        await asyncio.sleep(5)
        return await super().generate(request)


async def test_timeout_is_enforced_by_the_executor() -> None:
    provider = SlowProvider()
    agent = simple_agent(limits=AgentLimits(timeout_seconds=0.05, max_cost_usd=1.0))

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.TIMED_OUT
    assert output.error is not None
    assert output.error.kind is ErrorKind.TIMEOUT
    # Retryable: a hung request often succeeds on a second attempt.
    assert output.error.is_retryable is True


# ---------------------------------------------------------------------------
# Cost ceilings
# ---------------------------------------------------------------------------


EXPENSIVE_MODEL = ModelSpec(
    id="fake:lavish",
    provider="fake",
    model_name="fake-lavish",
    traits=frozenset({ModelTrait.REASONING, ModelTrait.STRUCTURED_OUTPUT}),
    context_tokens=100_000,
    max_output_tokens=100_000,
    input_cost_per_million=500.0,
    output_cost_per_million=1_000.0,
)


async def test_agent_cost_ceiling_prevents_the_call() -> None:
    provider = FakeProvider(models=(EXPENSIVE_MODEL,))
    agent = simple_agent(
        limits=AgentLimits(timeout_seconds=30.0, max_cost_usd=0.01),
        model_preference=ModelPreference(min_context_tokens=1_000, max_output_tokens=100_000),
    )

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.BUDGET_EXCEEDED
    assert output.error is not None
    assert output.error.kind is ErrorKind.BUDGET_EXCEEDED
    assert output.error.is_retryable is False
    # Refusing before spending is the whole point.
    assert provider.requests == []
    assert output.cost_usd == 0.0


async def test_workflow_budget_ceiling_prevents_the_call() -> None:
    provider = FakeProvider()
    # The agent's own ceiling is generous; the workflow's remaining budget is what bites,
    # which is the case that stops a long workflow from overspending late in its run.
    agent = simple_agent(limits=AgentLimits(timeout_seconds=30.0, max_cost_usd=10.0))

    output = await executor_with(provider).execute(
        agent, input_for(agent), ExecutionContext(remaining_budget_usd=0.0000001)
    )

    assert output.status is ExecutionStatus.BUDGET_EXCEEDED
    assert output.error is not None
    assert "remaining budget" in output.error.message
    assert provider.requests == []


async def test_affordable_call_proceeds() -> None:
    provider = FakeProvider()
    provider.queue_json({"answer": "ok"})
    agent = simple_agent()

    output = await executor_with(provider).execute(
        agent, input_for(agent), ExecutionContext(remaining_budget_usd=50.0)
    )

    assert output.status is ExecutionStatus.SUCCEEDED


# ---------------------------------------------------------------------------
# A real built-in agent end to end
# ---------------------------------------------------------------------------


async def test_security_agent_accepts_an_empty_findings_list() -> None:
    """An empty result is a valid, meaningful answer, not a failure.

    The conditional-skip behaviour in Sprint 5 depends on this: "no vulnerabilities
    found" must validate so the workflow can decide to skip the coding agent.
    """
    provider = FakeProvider()
    provider.queue_json({"findings": [], "summary": "No issues found."})

    output = await executor_with(provider).execute(
        SECURITY_AGENT, input_for(SECURITY_AGENT, objective="Audit the repo")
    )

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload["findings"] == []


async def test_security_agent_rejects_a_finding_without_severity() -> None:
    provider = FakeProvider()
    provider.queue_json({"findings": [{"issue": "something vague"}]})

    output = await executor_with(provider).execute(
        SECURITY_AGENT, input_for(SECURITY_AGENT, objective="Audit the repo")
    )

    # Severity drives later branching, so a finding without it cannot be trusted.
    assert output.status is ExecutionStatus.INVALID_OUTPUT


async def test_security_agent_findings_round_trip() -> None:
    finding = {
        "severity": "high",
        "file": "auth.js",
        "issue": "SQL injection",
        "recommendation": "Use parameterized queries",
    }
    provider = FakeProvider()
    provider.queue_json({"findings": [finding]})

    output = await executor_with(provider).execute(
        SECURITY_AGENT, input_for(SECURITY_AGENT, objective="Audit the repo")
    )

    assert output.payload["findings"] == [finding]


def test_token_usage_cost_arithmetic() -> None:
    usage = TokenUsage(input_tokens=1_000_000, output_tokens=1_000_000)

    assert EXPENSIVE_MODEL.cost_for(usage) == pytest.approx(1_500.0)


async def test_scripted_response_can_depend_on_the_request() -> None:
    provider = FakeProvider()
    provider.queue_response(
        lambda request: json.dumps({"answer": request.user_prompt.splitlines()[1]})
    )
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent, objective="echo me"))

    assert output.payload == {"answer": "echo me"}


async def test_provider_unavailability_falls_back_to_the_next_model() -> None:
    from collections.abc import AsyncIterator

    from app.providers.base import (
        LLMProvider,
        ModelSpec,
        ProviderError,
    )
    from app.providers.registry import ProviderRegistry

    cheap = ModelSpec(
        id="down:cheap",
        provider="down",
        model_name="down-cheap",
        traits=frozenset({ModelTrait.STRUCTURED_OUTPUT, ModelTrait.FAST, ModelTrait.CHEAP}),
        context_tokens=32_000,
        max_output_tokens=1_024,
        input_cost_per_million=0.01,
        output_cost_per_million=0.01,
        typical_latency_ms=100,
    )

    class DownProvider(LLMProvider):
        name = "down"

        def get_model_capabilities(self) -> tuple[ModelSpec, ...]:
            return (cheap,)

        def estimate_cost(self, _request: CompletionRequest) -> float:
            return 0.001

        def validate_configuration(self) -> None:
            return None

        async def stream(self, _request: CompletionRequest) -> AsyncIterator[str]:
            for _ in ():
                yield ""

        async def generate(self, _request: CompletionRequest) -> CompletionResponse:
            raise ProviderError(
                ErrorKind.PROVIDER_UNAVAILABLE, "down for maintenance", provider=self.name
            )

    backup = FakeProvider()
    backup.queue_json({"answer": "from-backup"})
    agent = simple_agent()
    started = time.perf_counter()
    output = await AgentExecutor(ProviderRegistry([DownProvider(), backup])).execute(
        agent, input_for(agent)
    )
    elapsed = time.perf_counter() - started

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "from-backup"}
    assert output.provider == "fake"
    assert output.fallback_from_provider == "down"
    assert elapsed < 5.0, f"fallback took {elapsed:.3f}s; acceptance is within 5s"


async def test_http_503_tries_another_model_on_the_same_provider() -> None:
    """A model-capacity 503 must not discard the vendor's whole catalogue."""
    from app.providers.fake import FAKE_MODELS

    primary, alternate = FAKE_MODELS[1], FAKE_MODELS[0]
    provider = FakeProvider(models=(primary, alternate))
    provider.queue_failure(
        ErrorKind.PROVIDER_UNAVAILABLE,
        "model is overloaded",
        model_id=primary.id,
        status_code=503,
    )
    provider.queue_json({"answer": "from-alternate"}, model_id=alternate.id)
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "from-alternate"}
    assert [request.model.id for request in provider.requests] == [primary.id, alternate.id]
    assert output.fallback_from_provider == provider.name
    assert output.fallback_from_model == primary.id


async def test_billable_invalid_fallback_usage_is_included_in_final_output() -> None:
    from app.providers.fake import FAKE_MODELS

    primary, alternate = FAKE_MODELS[1], FAKE_MODELS[0]
    provider = FakeProvider(models=(primary, alternate))
    invalid_text = json.dumps({"score": 10})
    valid_text = json.dumps({"answer": "recovered"})
    provider.queue_response(invalid_text, model_id=primary.id)
    provider.queue_response(valid_text, model_id=alternate.id)
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    requests = provider.requests
    assert [request.model.id for request in requests] == [primary.id, alternate.id]
    usages = [
        TokenUsage(
            input_tokens=estimate_tokens(request.system_prompt + request.user_prompt),
            output_tokens=estimate_tokens(text),
        )
        for request, text in zip(requests, (invalid_text, valid_text), strict=True)
    ]
    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.usage == usages[0] + usages[1]
    assert output.cost_usd == pytest.approx(
        primary.cost_for(usages[0]) + alternate.cost_for(usages[1])
    )
    assert [call.model for call in output.model_calls] == [primary.id, alternate.id]
    assert [call.status for call in output.model_calls] == [
        ExecutionStatus.INVALID_OUTPUT,
        ExecutionStatus.SUCCEEDED,
    ]
    assert output.model_calls[0].usage == usages[0]
    assert output.model_calls[0].cost_usd == pytest.approx(primary.cost_for(usages[0]))
    assert output.model_calls[1].usage == usages[1]
    assert output.model_calls[1].cost_usd == pytest.approx(alternate.cost_for(usages[1]))
    assert output.model_calls[1].latency_ms < output.latency_ms


async def test_all_billable_fallback_failures_are_aggregated() -> None:
    provider = FakeProvider(default_response="not json")
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    expected_usage = TokenUsage()
    expected_cost = 0.0
    models = {model.id: model for model in provider.get_model_capabilities()}
    for request in provider.requests:
        usage = TokenUsage(
            input_tokens=estimate_tokens(request.system_prompt + request.user_prompt),
            output_tokens=estimate_tokens("not json"),
        )
        expected_usage += usage
        expected_cost += models[request.model.id].cost_for(usage)
    assert output.status is ExecutionStatus.INVALID_OUTPUT
    assert len(provider.requests) == len(models)
    assert output.usage == expected_usage
    assert output.cost_usd == pytest.approx(expected_cost)
    assert len(output.model_calls) == len(models)
    assert all(call.status is ExecutionStatus.INVALID_OUTPUT for call in output.model_calls)


@pytest.mark.parametrize("budget_scope", ["workflow", "agent"])
async def test_billable_fallback_spend_reduces_remaining_budget(budget_scope: str) -> None:
    from app.providers.fake import FAKE_MODELS

    primary, alternate = FAKE_MODELS[1], FAKE_MODELS[0]
    provider = FakeProvider(models=(primary, alternate))
    invalid_text = json.dumps({"score": 10})
    provider.queue_response(invalid_text, model_id=primary.id)
    provider.queue_json({"answer": "must not be called"}, model_id=alternate.id)
    base_agent = simple_agent()
    agent_input = input_for(base_agent)
    executor = executor_with(provider)
    primary_estimate = provider.estimate_cost(
        executor._build_request(base_agent, agent_input, primary)
    )
    alternate_estimate = provider.estimate_cost(
        executor._build_request(base_agent, agent_input, alternate)
    )
    # Both candidates fit this ceiling in isolation. Only accrued spend from the
    # invalid first response makes the second candidate ineligible.
    ceiling = max(primary_estimate, alternate_estimate)
    if budget_scope == "agent":
        agent = base_agent.model_copy(
            update={"limits": AgentLimits(max_cost_usd=ceiling, timeout_seconds=120.0)}
        )
        context = ExecutionContext()
    else:
        agent = base_agent
        context = ExecutionContext(remaining_budget_usd=ceiling)

    output = await executor.execute(agent, agent_input, context)

    assert len(provider.requests) == 1
    request = provider.requests[0]
    billed_usage = TokenUsage(
        input_tokens=estimate_tokens(request.system_prompt + request.user_prompt),
        output_tokens=estimate_tokens(invalid_text),
    )
    billed_cost = primary.cost_for(billed_usage)
    assert output.status is ExecutionStatus.BUDGET_EXCEEDED
    assert output.usage == billed_usage
    assert output.cost_usd == pytest.approx(billed_cost)
    assert output.error is not None
    assert output.error.details["accrued_cost_usd"] == pytest.approx(billed_cost)
    assert len(output.model_calls) == 1
    assert output.model_calls[0].model == primary.id
    assert output.model_calls[0].cost_usd == pytest.approx(billed_cost)


async def test_provider_status_code_is_preserved_for_routing() -> None:
    model = FakeProvider().get_model_capabilities()[0]
    provider = FakeProvider(models=(model,))
    provider.queue_failure(
        ErrorKind.PROVIDER_UNAVAILABLE,
        "model is overloaded",
        model_id=model.id,
        status_code=503,
    )
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.error is not None
    assert output.error.details["status_code"] == 503


async def test_rate_limit_skips_same_provider_models_and_uses_another_provider() -> None:
    """A project/key limit should not trigger another model on the same adapter."""

    class LimitedProvider(FakeProvider):
        name = "limited"

    limited = LimitedProvider()
    limited.queue_failure(
        ErrorKind.RATE_LIMITED,
        "project rate limit",
        status_code=429,
        retry_after_seconds=20.0,
    )
    backup = FakeProvider()
    backup.queue_json({"answer": "from-backup"})
    agent = simple_agent()

    output = await AgentExecutor(ProviderRegistry([limited, backup])).execute(
        agent, input_for(agent)
    )

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "from-backup"}
    assert output.provider == backup.name
    assert len(limited.requests) == 1
    assert len(backup.requests) == 1
    assert output.fallback_from_provider == limited.name
    assert output.fallback_from_model == limited.requests[0].model.id


async def test_provider_retry_after_is_preserved_for_workflow_backoff() -> None:
    model = FakeProvider().get_model_capabilities()[0]
    provider = FakeProvider(models=(model,))
    provider.queue_failure(
        ErrorKind.RATE_LIMITED,
        "slow down",
        model_id=model.id,
        status_code=429,
        retry_after_seconds=23.0,
    )
    agent = simple_agent()

    output = await executor_with(provider).execute(agent, input_for(agent))

    assert output.error is not None
    assert output.error.details == {"status_code": 429, "retry_after_seconds": 23.0}


async def test_hung_primary_hands_off_to_fallback_within_five_seconds() -> None:
    """US_09: a hanging primary must yield to the next model within the handoff window."""
    from collections.abc import AsyncIterator

    from app.providers.base import LLMProvider, ModelSpec, ProviderError
    from app.providers.registry import ProviderRegistry
    from app.services.agent_executor import FALLBACK_HANDOFF_SECONDS

    hung = ModelSpec(
        id="hung:slow",
        provider="hung",
        model_name="hung-slow",
        traits=frozenset({ModelTrait.STRUCTURED_OUTPUT, ModelTrait.FAST, ModelTrait.CHEAP}),
        context_tokens=32_000,
        max_output_tokens=1_024,
        input_cost_per_million=0.01,
        output_cost_per_million=0.01,
        typical_latency_ms=100,
    )

    class HungProvider(LLMProvider):
        name = "hung"

        def get_model_capabilities(self) -> tuple[ModelSpec, ...]:
            return (hung,)

        def estimate_cost(self, _request: CompletionRequest) -> float:
            return 0.001

        def validate_configuration(self) -> None:
            return None

        async def stream(self, _request: CompletionRequest) -> AsyncIterator[str]:
            for _ in ():
                yield ""

        async def generate(self, _request: CompletionRequest) -> CompletionResponse:
            await asyncio.sleep(FALLBACK_HANDOFF_SECONDS + 5)
            raise ProviderError(ErrorKind.TIMEOUT, "still hanging", provider=self.name)

    backup = FakeProvider()
    backup.queue_json({"answer": "rescued"})
    agent = simple_agent(limits=AgentLimits(timeout_seconds=60.0, max_cost_usd=1.0))

    started = time.perf_counter()
    output = await AgentExecutor(ProviderRegistry([HungProvider(), backup])).execute(
        agent, input_for(agent)
    )
    elapsed = time.perf_counter() - started

    assert output.status is ExecutionStatus.SUCCEEDED
    assert output.payload == {"answer": "rescued"}
    assert output.provider == "fake"
    assert output.fallback_from_provider == "hung"
    assert elapsed < FALLBACK_HANDOFF_SECONDS + 1.0, (
        f"handoff took {elapsed:.3f}s; expected within ~{FALLBACK_HANDOFF_SECONDS}s"
    )
