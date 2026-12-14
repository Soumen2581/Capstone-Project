"""Optional LangChain attempt path — preserves AgentExecutor ranking / validation."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from app.core.logging import get_logger
from app.domain.enums import ErrorKind, ExecutionStatus
from app.langchain_adapter.availability import langchain_available
from app.langchain_adapter.provider_chat import build_langchain_chat_model, usage_from_ai_message
from app.providers.base import CompletionResponse, LLMProvider, ModelSpec, ProviderError
from app.schemas.agent import AgentDefinition
from app.schemas.execution import AgentInput, AgentOutput, ExecutionError, TokenUsage
from app.services.agent_executor import AgentExecutor, ExecutionContext

logger = get_logger(__name__)


async def maybe_langchain_attempt(
    executor: AgentExecutor,
    *,
    agent: AgentDefinition,
    agent_input: AgentInput,
    context: ExecutionContext,
    provider: LLMProvider,
    model: ModelSpec,
    reason: str,
    started_at: datetime,
    started: float,
    log: Any,
    accrued_cost_usd: float = 0.0,
    handoff_timeout_seconds: float | None = None,
) -> AgentOutput | None:
    """Run one attempt via LangChain chat model, or return ``None`` to fall back.

    Returns ``None`` when LangChain packages are missing so the harness can use the
    normal ``AgentExecutor._attempt`` path without failing Demo Mode / CI.
    """
    if not langchain_available():
        log.info("langchain_unavailable_falling_back", provider=provider.name, model=model.id)
        return None

    request = executor._build_request(agent, agent_input, model)
    estimate = provider.estimate_cost(request)
    if (
        budget_error := executor._check_budget(
            agent,
            context,
            estimate,
            accrued_cost_usd=accrued_cost_usd,
        )
    ) is not None:
        log.warning(
            "langchain_budget_check_failed",
            estimated_cost_usd=round(estimate, 6),
            provider=provider.name,
            model=model.id,
        )
        return executor._failure(agent, agent_input, budget_error, started_at, started)

    call_started_at = datetime.now(UTC)
    call_started = time.perf_counter()
    call_timeout = agent.limits.timeout_seconds
    if handoff_timeout_seconds is not None:
        call_timeout = min(call_timeout, handoff_timeout_seconds)

    log.info(
        "langchain_agent_execution_started",
        provider=provider.name,
        model=model.id,
        routing_reason=reason,
        estimated_cost_usd=round(estimate, 6),
        call_timeout_seconds=call_timeout,
    )

    try:
        from langchain_core.messages import HumanMessage, SystemMessage

        chat = build_langchain_chat_model(
            provider,
            model,
            temperature=request.temperature,
            max_tokens=request.max_output_tokens,
            response_schema=request.response_schema,
            timeout_seconds=request.timeout_seconds,
        )

        async def _invoke() -> Any:
            return await chat.ainvoke(
                [
                    SystemMessage(content=request.system_prompt),
                    HumanMessage(content=request.user_prompt),
                ]
            )

        ai_message = await asyncio.wait_for(_invoke(), timeout=call_timeout)
    except TimeoutError:
        log.warning("langchain_agent_execution_timed_out", timeout_seconds=call_timeout)
        return executor._failure(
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
            "langchain_provider_call_failed",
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
        return executor._failure(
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
    except ImportError:
        log.info("langchain_import_failed_falling_back")
        return None
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — surface as provider failure, keep DAG alive
        log.warning("langchain_attempt_failed", error=str(exc), error_type=type(exc).__name__)
        return executor._failure(
            agent,
            agent_input,
            ExecutionError(
                kind=ErrorKind.UNKNOWN,
                message=f"langchain attempt failed: {exc}",
                provider=provider.name,
                retryable=True,
            ),
            call_started_at,
            call_started,
            provider=provider.name,
            model=model.id,
        )

    text = ai_message.content if isinstance(ai_message.content, str) else str(ai_message.content)
    usage = usage_from_ai_message(ai_message)
    if usage.input_tokens == 0 and usage.output_tokens == 0:
        # Adapter always stamps usage; if missing, keep a non-zero placeholder for billing trails.
        usage = TokenUsage(
            input_tokens=max(1, len(request.system_prompt + request.user_prompt) // 4),
            output_tokens=max(1, len(text) // 4),
        )

    response = CompletionResponse(
        text=text,
        usage=usage,
        model=model.id,
        provider=provider.name,
        finish_reason=(ai_message.response_metadata or {}).get("finish_reason"),
        latency_ms=(time.perf_counter() - call_started) * 1000,
        raw_metadata={"langchain": True, "routing_reason": reason},
    )
    return executor._validate(
        agent,
        agent_input,
        response,
        model,
        call_started_at,
        call_started,
    )
