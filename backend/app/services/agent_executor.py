"""Executing a single agent attempt.

One attempt in, one ``AgentOutput`` out. Failures are returned as outcomes carrying a
classified error rather than raised, because the caller — the workflow engine — must
decide whether to retry, skip, replace, or escalate, and that decision needs data, not
an exception.

Retry loops, conditional branching, and scheduling live in the workflow engine. This
module deliberately knows nothing about graphs.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.core.logging import get_logger
from app.domain.enums import ErrorKind, ExecutionStatus
from app.providers.base import (
    CompletionRequest,
    CompletionResponse,
    ImageInput,
    LLMProvider,
    ModelSpec,
    ProviderError,
)
from app.providers.registry import NoSuitableModelError, ProviderRegistry
from app.schemas.agent import AgentDefinition
from app.schemas.execution import AgentInput, AgentOutput, ExecutionError, ModelCall, TokenUsage
from app.services.output_validation import validate_agent_input, validate_agent_output
from app.services.prompting import build_system_prompt, build_user_prompt

logger = get_logger(__name__)

# US_09: when another ranked model remains, abandon a hung/slow primary within this
# window so fallback can start. The final candidate keeps the agent's full timeout.
FALLBACK_HANDOFF_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """Limits imposed by the caller on top of the agent's own limits."""

    #: Remaining budget for the whole workflow, if one was set.
    remaining_budget_usd: float | None = None


class AgentExecutor:
    def __init__(self, providers: ProviderRegistry) -> None:
        self._providers = providers

    async def execute(
        self,
        agent: AgentDefinition,
        agent_input: AgentInput,
        context: ExecutionContext | None = None,
    ) -> AgentOutput:
        context = context or ExecutionContext()
        started_at = datetime.now(UTC)
        started = time.perf_counter()

        log = logger.bind(
            agent_id=agent.id,
            node_key=agent_input.node_key,
            task_id=str(agent_input.task_id),
            attempt=agent_input.attempt,
        )

        input_outcome = validate_agent_input(_input_document(agent_input), agent.input_schema)
        if not input_outcome.valid:
            log.warning(
                "agent_input_invalid",
                validation_error=input_outcome.error,
                fields=list(input_outcome.fields),
            )
            return self._failure(
                agent,
                agent_input,
                ExecutionError(
                    kind=ErrorKind.INVALID_REQUEST,
                    message=input_outcome.error or "input failed schema validation",
                    retryable=False,
                    details={"fields": list(input_outcome.fields)},
                ),
                started_at,
                started,
            )

        try:
            ranked = self._providers.rank_models(agent.model_preference)
        except NoSuitableModelError as exc:
            log.warning("model_selection_failed", error=str(exc))
            return self._failure(
                agent,
                agent_input,
                ExecutionError(
                    kind=ErrorKind.PROVIDER_UNAVAILABLE, message=str(exc), retryable=False
                ),
                started_at,
                started,
            )

        last_error: AgentOutput | None = None
        skipped_providers: set[str] = set()
        prior_provider: str | None = None
        prior_model: str | None = None
        billed_usage = TokenUsage()
        billed_cost_usd = 0.0
        model_calls: list[ModelCall] = []
        for index, decision in enumerate(ranked):
            provider, model = decision.provider, decision.model
            if provider.name in skipped_providers:
                continue
            has_fallback = any(
                item.provider.name not in skipped_providers for item in ranked[index + 1 :]
            )
            output = await self._attempt(
                agent,
                agent_input,
                context,
                provider,
                model,
                decision.reason,
                started_at,
                started,
                log,
                accrued_cost_usd=billed_cost_usd,
                handoff_timeout_seconds=FALLBACK_HANDOFF_SECONDS if has_fallback else None,
            )
            # Provider/transport failures normally have no usage, but malformed model
            # output was still generated and billed. One outer workflow attempt is
            # persisted as one ExecutionRecord, so carry every candidate's billable
            # usage into the final returned output instead of losing fallback spend.
            billed_usage += output.usage
            billed_cost_usd += output.cost_usd
            if output.provider is not None and output.model is not None:
                model_calls.append(_model_call(output, routing_reason=decision.reason))
            alternatives = tuple(
                item.model.id
                for item in ranked[index + 1 : index + 6]
                if item.provider.name not in skipped_providers
            )
            annotated = output.model_copy(
                update={
                    "routing_reason": decision.reason,
                    "routing_alternatives": alternatives,
                    "fallback_from_provider": prior_provider,
                    "fallback_from_model": prior_model,
                    "model_calls": tuple(model_calls),
                    "usage": billed_usage,
                    "cost_usd": billed_cost_usd,
                    # Candidate outputs carry call-local latency. The outer output is
                    # the routed attempt and therefore retains end-to-end latency.
                    "latency_ms": (time.perf_counter() - started) * 1000,
                    "started_at": started_at,
                    "completed_at": datetime.now(UTC),
                }
            )
            if annotated.succeeded:
                return annotated
            last_error = annotated
            if not _can_fallback(annotated):
                return annotated
            # Provider-wide failures skip every remaining model on that adapter.
            # A 503 is deliberately *not* treated as provider-wide: vendors such as
            # Gemini use it when one model is overloaded, so another model on the same
            # API/key can still succeed. Transport failures and other 5xx responses
            # continue to hand off directly to another provider.
            if annotated.error is not None and _failure_blocks_provider(annotated.error):
                skipped_providers.add(provider.name)
            nxt = next(
                (
                    item
                    for item in ranked[index + 1 :]
                    if item.provider.name not in skipped_providers
                ),
                None,
            )
            if nxt is None:
                return annotated
            prior_provider, prior_model = provider.name, model.id
            log.warning(
                "provider_fallback",
                from_provider=provider.name,
                from_model=model.id,
                to_provider=nxt.provider.name,
                to_model=nxt.model.id,
                error_kind=annotated.error.kind.value if annotated.error else None,
            )

        return last_error or self._failure(
            agent,
            agent_input,
            ExecutionError(kind=ErrorKind.UNKNOWN, message="no provider produced a result"),
            started_at,
            started,
        )

    async def _attempt(
        self,
        agent: AgentDefinition,
        agent_input: AgentInput,
        context: ExecutionContext,
        provider: LLMProvider,
        model: ModelSpec,
        reason: str,
        started_at: datetime,
        started: float,
        log: Any,
        *,
        accrued_cost_usd: float = 0.0,
        handoff_timeout_seconds: float | None = None,
    ) -> AgentOutput:
        request = self._build_request(agent, agent_input, model)

        estimate = provider.estimate_cost(request)
        if (
            budget_error := self._check_budget(
                agent,
                context,
                estimate,
                accrued_cost_usd=accrued_cost_usd,
            )
        ) is not None:
            log.warning(
                "budget_check_failed",
                estimated_cost_usd=round(estimate, 6),
                agent_limit_usd=agent.limits.max_cost_usd,
                provider=provider.name,
                model=model.id,
            )
            return self._failure(agent, agent_input, budget_error, started_at, started)

        call_started_at = datetime.now(UTC)
        call_started = time.perf_counter()

        call_timeout = agent.limits.timeout_seconds
        if handoff_timeout_seconds is not None:
            call_timeout = min(call_timeout, handoff_timeout_seconds)

        log.info(
            "agent_execution_started",
            provider=provider.name,
            model=model.id,
            routing_reason=reason,
            estimated_cost_usd=round(estimate, 6),
            call_timeout_seconds=call_timeout,
            fallback_handoff=handoff_timeout_seconds is not None,
        )

        try:
            response = await asyncio.wait_for(provider.generate(request), timeout=call_timeout)
        except TimeoutError:
            log.warning("agent_execution_timed_out", timeout_seconds=call_timeout)
            return self._failure(
                agent,
                agent_input,
                ExecutionError(
                    kind=ErrorKind.TIMEOUT,
                    message=f"agent exceeded {call_timeout}s",
                    provider=provider.name,
                    retryable=True,
                ),
                call_started_at,
                call_started,
                provider=provider.name,
                model=model.id,
                status=ExecutionStatus.TIMED_OUT,
            )
        except ProviderError as exc:
            log.warning(
                "provider_call_failed",
                provider=provider.name,
                model=model.id,
                error_kind=exc.kind.value,
                retryable=exc.is_retryable,
            )
            details: dict[str, object] = {}
            if exc.status_code is not None:
                details["status_code"] = exc.status_code
            if exc.retry_after_seconds is not None:
                details["retry_after_seconds"] = exc.retry_after_seconds
            return self._failure(
                agent,
                agent_input,
                ExecutionError(
                    kind=exc.kind,
                    message=exc.message,
                    retryable=exc.is_retryable,
                    provider=exc.provider,
                    details=details,
                ),
                call_started_at,
                call_started,
                provider=provider.name,
                model=model.id,
            )
        except asyncio.CancelledError:
            log.info("agent_execution_cancelled")
            raise

        return self._validate(
            agent,
            agent_input,
            response,
            model,
            call_started_at,
            call_started,
        )

    # ---- internals ---------------------------------------------------------

    def _build_request(
        self, agent: AgentDefinition, agent_input: AgentInput, model: ModelSpec
    ) -> CompletionRequest:
        preference = agent.model_preference
        return CompletionRequest(
            model=model,
            system_prompt=build_system_prompt(agent),
            user_prompt=build_user_prompt(agent_input),
            max_output_tokens=min(preference.max_output_tokens, model.max_output_tokens),
            temperature=preference.temperature,
            response_schema=agent.output_schema,
            timeout_seconds=agent.limits.timeout_seconds,
            images=tuple(
                ImageInput(media_type=attachment.content_type, data=attachment.data)
                for attachment in agent_input.attachments
                if attachment.kind == "image" and attachment.data is not None
            ),
        )

    @staticmethod
    def _check_budget(
        agent: AgentDefinition,
        context: ExecutionContext,
        estimate: float,
        *,
        accrued_cost_usd: float = 0.0,
    ) -> ExecutionError | None:
        cumulative_estimate = accrued_cost_usd + estimate
        details: dict[str, object] = {
            "estimated_cost_usd": estimate,
            "accrued_cost_usd": accrued_cost_usd,
            "cumulative_estimate_usd": cumulative_estimate,
        }
        if cumulative_estimate > agent.limits.max_cost_usd:
            return ExecutionError(
                kind=ErrorKind.BUDGET_EXCEEDED,
                message=(
                    f"estimated cumulative cost ${cumulative_estimate:.4f} exceeds "
                    "the agent's limit of "
                    f"${agent.limits.max_cost_usd:.2f}"
                ),
                retryable=False,
                details=details,
            )
        if (
            context.remaining_budget_usd is not None
            and cumulative_estimate > context.remaining_budget_usd
        ):
            return ExecutionError(
                kind=ErrorKind.BUDGET_EXCEEDED,
                message=(
                    f"estimated cumulative cost ${cumulative_estimate:.4f} exceeds "
                    "the workflow's remaining "
                    f"budget of ${context.remaining_budget_usd:.4f}"
                ),
                retryable=False,
                details=details,
            )
        return None

    def _validate(
        self,
        agent: AgentDefinition,
        agent_input: AgentInput,
        response: CompletionResponse,
        model: ModelSpec,
        started_at: datetime,
        started: float,
    ) -> AgentOutput:
        outcome = validate_agent_output(response.text, agent.output_schema)
        cost = model.cost_for(response.usage)
        latency_ms = (time.perf_counter() - started) * 1000
        bound = logger.bind(agent_id=agent.id, node_key=agent_input.node_key)

        if not outcome.valid:
            # Malformed output is a normal failure mode of a non-deterministic system.
            # It is retryable, and the raw text is preserved for debugging.
            bound.warning(
                "agent_output_invalid",
                provider=response.provider,
                model=model.id,
                validation_error=outcome.error,
                fields=list(outcome.fields),
                cost_usd=round(cost, 6),
            )
            return AgentOutput(
                agent_id=agent.id,
                node_key=agent_input.node_key,
                status=ExecutionStatus.INVALID_OUTPUT,
                payload=outcome.payload,
                provider=response.provider,
                model=model.id,
                usage=response.usage,
                cost_usd=cost,
                latency_ms=latency_ms,
                attempt=agent_input.attempt,
                error=ExecutionError(
                    kind=ErrorKind.INVALID_OUTPUT,
                    message=outcome.error or "output failed schema validation",
                    provider=response.provider,
                    details={"raw_output": response.text[:2_000]},
                ),
                started_at=started_at,
                completed_at=datetime.now(UTC),
            )

        bound.info(
            "agent_execution_completed",
            provider=response.provider,
            model=model.id,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            cost_usd=round(cost, 6),
            latency_ms=round(latency_ms, 2),
            recovered_from_fence=outcome.recovered_from_fence,
        )
        return AgentOutput(
            agent_id=agent.id,
            node_key=agent_input.node_key,
            status=ExecutionStatus.SUCCEEDED,
            payload=outcome.payload,
            summary=_extract_summary(outcome.payload),
            provider=response.provider,
            model=model.id,
            usage=response.usage,
            cost_usd=cost,
            latency_ms=latency_ms,
            attempt=agent_input.attempt,
            started_at=started_at,
            completed_at=datetime.now(UTC),
        )

    @staticmethod
    def _failure(
        agent: AgentDefinition,
        agent_input: AgentInput,
        error: ExecutionError,
        started_at: datetime,
        started: float,
        *,
        provider: str | None = None,
        model: str | None = None,
        status: ExecutionStatus = ExecutionStatus.FAILED,
    ) -> AgentOutput:
        if error.kind is ErrorKind.BUDGET_EXCEEDED:
            status = ExecutionStatus.BUDGET_EXCEEDED
        return AgentOutput(
            agent_id=agent.id,
            node_key=agent_input.node_key,
            status=status,
            provider=provider,
            model=model,
            usage=TokenUsage(),
            cost_usd=0.0,
            latency_ms=(time.perf_counter() - started) * 1000,
            attempt=agent_input.attempt,
            error=error,
            started_at=started_at,
            completed_at=datetime.now(UTC),
        )


def _model_call(output: AgentOutput, *, routing_reason: str) -> ModelCall:
    """Project one call-local outcome into its durable attribution record."""
    if output.provider is None or output.model is None:  # pragma: no cover - caller guards
        raise ValueError("a model call requires provider and model provenance")
    return ModelCall(
        provider=output.provider,
        model=output.model,
        status=output.status,
        routing_reason=routing_reason,
        usage=output.usage,
        cost_usd=output.cost_usd,
        latency_ms=output.latency_ms,
        error_kind=output.error.kind if output.error else None,
        error_message=output.error.message if output.error else None,
    )


def _can_fallback(output: AgentOutput) -> bool:
    """Whether another ranked model might succeed where this one did not.

    Hard stops: authentication (same key fails across that vendor's catalogue) and
    budget / cancel. Rate limits remain eligible for fallback because a different
    provider may still serve the request; ``_failure_blocks_provider`` prevents trying
    more models on the already-limited provider.
    """
    if output.error is None:
        return False
    return output.error.kind not in {
        ErrorKind.AUTHENTICATION,
        ErrorKind.BUDGET_EXCEEDED,
        ErrorKind.CANCELLED,
        ErrorKind.INVALID_REQUEST,
    }


def _failure_blocks_provider(error: ExecutionError) -> bool:
    """Whether the failure makes every other model on this provider unusable.

    Authentication and rate limits generally apply to the credential/project, so another
    model on the same provider would only add load; another provider remains eligible.
    A transport failure has no HTTP status and is adapter-wide. Most upstream 5xx
    responses are treated the same way. HTTP 503 is the important exception: several
    model APIs use it for model-specific capacity pressure, so the next catalogue model
    is a useful fallback before abandoning the provider entirely.
    """
    if error.kind in {ErrorKind.AUTHENTICATION, ErrorKind.RATE_LIMITED}:
        return True
    if error.kind is not ErrorKind.PROVIDER_UNAVAILABLE:
        return False
    return error.details.get("status_code") != 503


def _input_document(agent_input: AgentInput) -> dict[str, object]:
    """Project ``AgentInput`` into the JSON document ``input_schema`` describes."""
    return {
        "objective": agent_input.objective,
        "parameters": dict(agent_input.parameters),
        "upstream": [
            {
                "node_key": item.node_key,
                "agent_id": item.agent_id,
                "payload": dict(item.payload),
            }
            for item in agent_input.upstream
        ],
        "feedback": agent_input.feedback,
        "context_notes": agent_input.context_notes,
    }


def _extract_summary(payload: dict[str, object]) -> str | None:
    """Pull a short human-readable line out of a payload, if the agent provided one."""
    for key in ("summary", "assessment", "rationale", "document"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:500]
    return None
