"""Durable answers to operator questions about cost and reliability.

The five questions this product has to answer without a spreadsheet: what did workflows
cost, which agent was slowest, how often did we retry, which provider is failing, and
how many tokens did we spend. All of that is already on ``executions``; this module
aggregates it.
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ExecutionStatus
from app.models.workflow import ExecutionRecord, WorkflowNodeRecord, WorkflowRecord


class MetricsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def summary(self, owner_id: str) -> dict[str, object]:
        totals = await self._session.execute(
            select(
                func.coalesce(func.sum(ExecutionRecord.cost_usd), 0.0),
                func.coalesce(func.sum(ExecutionRecord.input_tokens), 0),
                func.coalesce(func.sum(ExecutionRecord.output_tokens), 0),
                func.count(ExecutionRecord.id),
            )
            .select_from(ExecutionRecord)
            .join(WorkflowNodeRecord, ExecutionRecord.node_id == WorkflowNodeRecord.id)
            .join(WorkflowRecord, WorkflowNodeRecord.workflow_id == WorkflowRecord.id)
            .where(WorkflowRecord.owner_id == owner_id)
        )
        cost, input_tokens, output_tokens, attempts = totals.one()

        workflow_count = (
            await self._session.scalar(
                select(func.count(WorkflowRecord.id)).where(WorkflowRecord.owner_id == owner_id)
            )
            or 0
        )

        slowest_row = (
            await self._session.execute(
                select(
                    WorkflowNodeRecord.agent_id,
                    WorkflowNodeRecord.node_key,
                    ExecutionRecord.latency_ms,
                    WorkflowNodeRecord.workflow_id,
                    ExecutionRecord.provider_id,
                    ExecutionRecord.model_id,
                )
                .join(WorkflowNodeRecord, ExecutionRecord.node_id == WorkflowNodeRecord.id)
                .join(WorkflowRecord, WorkflowNodeRecord.workflow_id == WorkflowRecord.id)
                .where(WorkflowRecord.owner_id == owner_id)
                .order_by(ExecutionRecord.latency_ms.desc())
                .limit(1)
            )
        ).first()

        retry_rows = (
            await self._session.execute(
                select(WorkflowNodeRecord.agent_id, func.count(ExecutionRecord.id))
                .join(WorkflowNodeRecord, ExecutionRecord.node_id == WorkflowNodeRecord.id)
                .join(WorkflowRecord, WorkflowNodeRecord.workflow_id == WorkflowRecord.id)
                .where(
                    ExecutionRecord.attempt > 1,
                    WorkflowRecord.owner_id == owner_id,
                )
                .group_by(WorkflowNodeRecord.agent_id)
            )
        ).all()

        provider_rows = (
            await self._session.execute(
                select(
                    ExecutionRecord.model_calls,
                    ExecutionRecord.provider_id,
                    ExecutionRecord.status,
                )
                .join(WorkflowNodeRecord, ExecutionRecord.node_id == WorkflowNodeRecord.id)
                .join(WorkflowRecord, WorkflowNodeRecord.workflow_id == WorkflowRecord.id)
                .where(WorkflowRecord.owner_id == owner_id)
            )
        ).all()

        failing_providers: Counter[str] = Counter()
        for model_calls, provider_id, execution_status in provider_rows:
            if model_calls:
                for call in model_calls:
                    provider = call.get("provider") if isinstance(call, dict) else None
                    call_status = call.get("status") if isinstance(call, dict) else None
                    if isinstance(provider, str) and call_status != ExecutionStatus.SUCCEEDED.value:
                        failing_providers[provider] += 1
            elif provider_id and execution_status != ExecutionStatus.SUCCEEDED:
                # Rows written before model-call attribution was introduced retain
                # their legacy outer-attempt semantics.
                failing_providers[provider_id] += 1

        slowest: dict[str, object] | None = None
        if slowest_row is not None:
            slowest = {
                "agent_id": slowest_row.agent_id,
                "node_key": slowest_row.node_key,
                "latency_ms": float(slowest_row.latency_ms),
                "workflow_id": str(slowest_row.workflow_id),
                "provider": slowest_row.provider_id,
                "model": slowest_row.model_id,
            }

        return {
            "workflow_count": int(workflow_count),
            "attempt_count": int(attempts),
            "total_cost_usd": round(float(cost), 6),
            "token_totals": {
                "input": int(input_tokens),
                "output": int(output_tokens),
                "total": int(input_tokens) + int(output_tokens),
            },
            "slowest_agent": slowest,
            "retry_counts": {agent_id: int(count) for agent_id, count in retry_rows},
            "failing_providers": dict(failing_providers),
        }
