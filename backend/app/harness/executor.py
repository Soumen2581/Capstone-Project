"""Harness wrapper around ``AgentExecutor`` — does not schedule the DAG."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.enums import NetworkEventType
from app.harness.context import assemble_context, context_as_prompt_block
from app.harness.policy import policy_for_agent
from app.harness.snapshots import SNAPSHOT_STORE, HarnessSnapshot
from app.harness.types import HarnessExecutionState
from app.mcp.types import McpToolDescriptor
from app.observability.langsmith import LangsmithTracer, build_langsmith_tracer
from app.providers.base import LLMProvider, ModelSpec
from app.providers.registry import ProviderRegistry
from app.schemas.agent import AgentDefinition
from app.schemas.execution import AgentInput, AgentOutput
from app.services.agent_executor import AgentExecutor, ExecutionContext

logger = get_logger(__name__)


class HarnessedAgentExecutor(AgentExecutor):
    """Assemble context + tool policy, then delegate model calls to ``AgentExecutor``."""

    def __init__(
        self,
        providers: ProviderRegistry,
        settings: Settings,
        *,
        session: AsyncSession | None = None,
        mcp_tools: list[McpToolDescriptor] | None = None,
        tracer: LangsmithTracer | None = None,
    ) -> None:
        super().__init__(providers)
        self._settings = settings
        self._session = session
        self._mcp_tools = list(mcp_tools or [])
        self._tracer = tracer or build_langsmith_tracer(settings)

    def set_mcp_tools(self, tools: list[McpToolDescriptor]) -> None:
        self._mcp_tools = list(tools)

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
        """Prefer the optional LangChain path when the feature flag is on."""
        if self._settings.langchain_executor_enabled:
            from app.langchain_adapter.runtime import maybe_langchain_attempt

            langchain_output = await maybe_langchain_attempt(
                self,
                agent=agent,
                agent_input=agent_input,
                context=context,
                provider=provider,
                model=model,
                reason=reason,
                started_at=started_at,
                started=started,
                log=log,
                accrued_cost_usd=accrued_cost_usd,
                handoff_timeout_seconds=handoff_timeout_seconds,
            )
            if langchain_output is not None:
                return langchain_output
        return await super()._attempt(
            agent,
            agent_input,
            context,
            provider,
            model,
            reason,
            started_at,
            started,
            log,
            accrued_cost_usd=accrued_cost_usd,
            handoff_timeout_seconds=handoff_timeout_seconds,
        )

    async def execute(
        self,
        agent: AgentDefinition,
        agent_input: AgentInput,
        context: ExecutionContext | None = None,
    ) -> AgentOutput:
        if not self._settings.harness_enabled:
            return await super().execute(agent, agent_input, context)

        context = context or ExecutionContext()
        policy = policy_for_agent(agent, self._mcp_tools)
        assembled = assemble_context(
            agent,
            agent_input,
            tools=self._mcp_tools,
            policy=policy,
            remaining_budget_usd=context.remaining_budget_usd,
        )
        key = _snapshot_key(agent_input.task_id, agent_input.node_key, agent_input.attempt)
        snapshot = HarnessSnapshot(
            key=key,
            task_id=str(agent_input.task_id),
            node_key=agent_input.node_key,
            agent_id=agent.id,
            agent_name=agent.name,
            state=HarnessExecutionState.INITIALIZED,
            attempt=agent_input.attempt,
            context_summary=context_as_prompt_block(assembled),
            tool_policy=policy,
            retry_count=max(0, agent_input.attempt - 1),
        )
        SNAPSHOT_STORE.put(snapshot)
        await self._emit(
            NetworkEventType.HARNESS_INITIALIZED,
            actor_id=agent.id,
            payload={
                "task_id": str(agent_input.task_id),
                "node_key": agent_input.node_key,
                "attempt": agent_input.attempt,
                "capabilities": assembled.capabilities,
                "tool_count": len(policy.allowed_tools),
                "max_tool_calls": policy.max_tool_calls,
                "remaining_budget_usd": context.remaining_budget_usd,
            },
        )

        snapshot.state = HarnessExecutionState.RUNNING
        snapshot.updated_at = datetime.now(UTC)
        SNAPSHOT_STORE.put(snapshot)

        # Enrich context notes with a bounded harness annex (does not replace prompts).
        annex = _harness_annex(assembled.tool_summaries, policy.max_tool_calls)
        enriched_input = agent_input
        if annex:
            notes = (agent_input.context_notes or "").strip()
            merged = f"{notes}\n\n{annex}".strip() if notes else annex
            enriched_input = agent_input.model_copy(update={"context_notes": merged[:4_000]})

        span = self._tracer.start_span(
            "harness.agent_attempt",
            inputs={
                "objective": agent_input.objective,
                "node_key": agent_input.node_key,
                "attempt": agent_input.attempt,
            },
            task_id=str(agent_input.task_id),
            node_key=agent_input.node_key,
            agent_id=agent.id,
            run_id=key,
        )
        try:
            output = await super().execute(agent, enriched_input, context)
        except Exception as exc:
            span.end(error=str(exc))
            raise
        span.end(
            outputs={
                "status": output.status.value,
                "provider": output.provider,
                "model": output.model,
                "succeeded": output.succeeded,
                "error": output.error.message if output.error else None,
            }
        )

        snapshot.provider = output.provider
        snapshot.model = output.model
        snapshot.updated_at = datetime.now(UTC)
        if output.succeeded:
            snapshot.state = HarnessExecutionState.COMPLETED
            snapshot.error = None
        else:
            snapshot.state = HarnessExecutionState.FAILED
            snapshot.error = output.error.message if output.error else "failed"
        SNAPSHOT_STORE.put(snapshot)
        await self._emit(
            NetworkEventType.HARNESS_COMPLETED,
            actor_id=agent.id,
            payload={
                "task_id": str(agent_input.task_id),
                "node_key": agent_input.node_key,
                "attempt": agent_input.attempt,
                "status": snapshot.state.value,
                "provider": output.provider,
                "model": output.model,
                "error": snapshot.error,
                "trace_run_id": span.run_id if self._tracer.enabled else None,
            },
        )
        logger.info(
            "harness_execution_finished",
            agent_id=agent.id,
            node_key=agent_input.node_key,
            state=snapshot.state.value,
            provider=output.provider,
            model=output.model,
            trace_run_id=span.run_id if self._tracer.enabled else None,
        )
        return output

    async def _emit(
        self,
        event_type: NetworkEventType,
        *,
        actor_id: str | None,
        payload: dict[str, Any],
    ) -> None:
        if self._session is None:
            return
        try:
            from app.messaging.store import EventLog

            await EventLog(self._session).append(
                event_type,
                actor_id=actor_id,
                payload=payload,
            )
        except Exception:  # noqa: BLE001 — harness must not fail the agent run on telemetry
            logger.warning("harness_event_emit_failed", event_type=event_type.value)


def _snapshot_key(task_id: uuid.UUID, node_key: str, attempt: int) -> str:
    return f"{task_id}:{node_key}:{attempt}"


def _harness_annex(tool_summaries: list[str], max_tool_calls: int) -> str:
    if not tool_summaries:
        return (
            "# Harness\n"
            f"Tool calls are capped at {max_tool_calls}. No MCP tools are assigned."
        )
    lines = [
        "# Harness",
        f"Tool calls are capped at {max_tool_calls}. Assigned tools:",
        *[f"- {line}" for line in tool_summaries[:12]],
    ]
    return "\n".join(lines)


def build_agent_executor(
    providers: ProviderRegistry,
    settings: Settings,
    *,
    session: AsyncSession | None = None,
    mcp_tools: list[McpToolDescriptor] | None = None,
    tracer: LangsmithTracer | None = None,
) -> AgentExecutor:
    active_tracer = tracer or build_langsmith_tracer(settings)
    if settings.harness_enabled:
        return HarnessedAgentExecutor(
            providers,
            settings,
            session=session,
            mcp_tools=mcp_tools,
            tracer=active_tracer,
        )
    return AgentExecutor(providers)
