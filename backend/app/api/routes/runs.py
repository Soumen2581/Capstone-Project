"""Direct single-agent execution and workflow inspection."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.agents.registry import AgentNotFoundError
from app.api.dependencies import (
    AbuseGuardDep,
    AbuseStatusDep,
    OperatorDep,
    OrchestrationServiceDep,
    RepositoryDep,
    SingleAgentServiceDep,
    WorkflowRunnerDep,
)
from app.core.identity import OperatorIdentity
from app.domain.enums import WorkflowStatus
from app.messaging.store import EventLog
from app.models.network import NetworkEventRecord
from app.schemas.api import AgentRunResponse, NodeDecision, OperatorLimitsView, WorkflowView
from app.schemas.memory import NetworkEventView
from app.schemas.workflow import TaskRequest
from app.services.orchestration_service import (
    NodeControlError,
    OrchestrationResult,
    WorkflowNotResumableError,
)
from app.services.workflow_repository import WorkflowNotFoundError, WorkflowRepository
from app.services.workflow_runner import WorkflowRunner

router = APIRouter(tags=["runs"])

_TERMINAL_WORKFLOW_STATUSES = frozenset(
    {WorkflowStatus.COMPLETED, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
)
_EVENT_BATCH_SIZE = 100
_EVENT_POLL_SECONDS = 0.75
_EVENT_HEARTBEAT_SECONDS = 15.0


@router.get(
    "/me/limits",
    response_model=OperatorLimitsView,
    summary="Current operator rate limit and budget status",
)
async def my_limits(operator: OperatorDep, limits: AbuseStatusDep) -> OperatorLimitsView:
    return OperatorLimitsView(
        operator_id=operator.id,
        rate_limit=limits.rate.limit,
        rate_remaining=limits.rate.remaining,
        rate_reset_at=limits.rate.reset_at,
        budget_cap_usd=limits.budget.cap_usd,
        budget_spent_usd=limits.budget.spent_usd,
        budget_window_hours=limits.budget.window_hours,
    )


@router.post(
    "/agents/{agent_id}/run",
    response_model=AgentRunResponse,
    summary="Run one agent directly",
)
async def run_agent(
    agent_id: str,
    request: TaskRequest,
    service: SingleAgentServiceDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
) -> AgentRunResponse:
    """Execute a single named agent.

    Requires operator identity. Returns 200 even when the agent itself failed: the HTTP
    call succeeded, and the outcome — including a classified error — is in the body.
    """
    try:
        run = await service.run(agent_id, request, owner_id=operator.id)
    except AgentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"agent '{agent_id}' not found"
        ) from None

    return AgentRunResponse(workflow=WorkflowView.from_record(run.workflow), output=run.output)


@router.get("/workflows", response_model=list[WorkflowView], summary="List workflows")
async def list_workflows(
    repository: RepositoryDep,
    operator: OperatorDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[WorkflowView]:
    """List workflows owned by the calling operator."""
    records = await repository.list_workflows(limit=limit, owner_id=operator.id)
    # Execution detail is omitted from the list view: it is per-attempt data that only
    # matters once a specific workflow is opened.
    return [WorkflowView.from_record(record, include_executions=False) for record in records]


@router.get(
    "/workflows/{workflow_id}",
    response_model=WorkflowView,
    summary="Get one workflow with execution detail",
)
async def get_workflow(
    workflow_id: uuid.UUID, repository: RepositoryDep, operator: OperatorDep
) -> WorkflowView:
    try:
        record = await repository.get_workflow(workflow_id, owner_id=operator.id)
    except WorkflowNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"workflow '{workflow_id}' not found"
        ) from None
    return WorkflowView.from_record(record)


@router.get(
    "/workflows/{workflow_id}/events",
    summary="Stream durable workflow updates",
    response_class=StreamingResponse,
)
async def stream_workflow_events(
    workflow_id: uuid.UUID,
    request: Request,
    operator: OperatorDep,
    after: Annotated[
        uuid.UUID | None,
        Query(description="Resume after this persisted event id."),
    ] = None,
    last_event_id: Annotated[
        uuid.UUID | None,
        Header(alias="Last-Event-ID"),
    ] = None,
) -> StreamingResponse:
    """Stream an owned workflow as authenticated, replayable SSE.

    Supabase authentication arrives in a Bearer header, so browsers consume this with
    ``fetch`` rather than native ``EventSource``. Every database poll uses a fresh,
    short-lived session; an idle browser therefore does not reserve one of the small
    production connection pool's slots.
    """
    factory = request.app.state.session_factory
    async with factory() as session:
        try:
            await WorkflowRepository(session).get_workflow(workflow_id, owner_id=operator.id)
        except WorkflowNotFoundError:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"workflow '{workflow_id}' not found",
            ) from None

    return StreamingResponse(
        _workflow_event_stream(
            request,
            workflow_id=workflow_id,
            owner_id=operator.id,
            after_id=last_event_id or after,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _workflow_event_stream(
    request: Request,
    *,
    workflow_id: uuid.UUID,
    owner_id: str,
    after_id: uuid.UUID | None,
) -> AsyncIterator[str]:
    """Yield an authoritative snapshot, then persisted events, until terminal."""
    factory = request.app.state.session_factory
    cursor = after_id
    sent_snapshot = False
    last_snapshot_json: dict[str, object] | None = None
    last_heartbeat = time.monotonic()

    while True:
        if await request.is_disconnected():
            return

        frames: list[str] = []
        async with factory() as session:
            repository = WorkflowRepository(session)
            events = list(
                await EventLog(session).list_after(
                    workflow_id,
                    after_id=cursor,
                    limit=_EVENT_BATCH_SIZE,
                )
            )
            try:
                workflow = await repository.get_workflow(workflow_id, owner_id=owner_id)
            except WorkflowNotFoundError:
                # It was owned when the stream opened. If it disappears now, it was
                # deleted while connected; an event stream can only end, not change its
                # already-sent HTTP status.
                return

            terminal = WorkflowStatus(workflow.status) in _TERMINAL_WORKFLOW_STATUSES
            # Events are queried before the workflow so a terminal event cannot carry
            # an older running snapshot. If the terminal transaction committed between
            # those two reads, one final query catches its event before the stream
            # closes. Both statements run at READ COMMITTED in production.
            if terminal and len(events) < _EVENT_BATCH_SIZE:
                replay_cursor = events[-1].id if events else cursor
                events.extend(
                    await EventLog(session).list_after(
                        workflow_id,
                        after_id=replay_cursor,
                        limit=_EVENT_BATCH_SIZE - len(events),
                    )
                )

            snapshot = WorkflowView.from_record(workflow)
            snapshot_json = snapshot.model_dump(mode="json")
            snapshot_changed = snapshot_json != last_snapshot_json
            if not sent_snapshot or (snapshot_changed and not events):
                frames.append(
                    _sse_frame(
                        event="snapshot",
                        data={"event": None, "workflow": snapshot_json},
                    )
                )
                sent_snapshot = True

            for row in events:
                cursor = row.id
                frames.append(
                    _sse_frame(
                        event="workflow",
                        event_id=row.id,
                        data={
                            "event": _event_view(row).model_dump(mode="json"),
                            "workflow": snapshot_json,
                        },
                    )
                )
            if frames:
                last_snapshot_json = snapshot_json

        # Do not yield while the session context is open: a slow browser must never
        # reserve a managed-Postgres connection while network backpressure clears.
        for frame in frames:
            yield frame

        # Drain every persisted event before closing a terminal stream. A full batch
        # means more may remain, so loop immediately rather than sleeping.
        if len(events) >= _EVENT_BATCH_SIZE:
            continue
        if terminal:
            return

        now = time.monotonic()
        if now - last_heartbeat >= _EVENT_HEARTBEAT_SECONDS:
            yield ": keep-alive\n\n"
            last_heartbeat = now
        await asyncio.sleep(_EVENT_POLL_SECONDS)


def _event_view(row: NetworkEventRecord) -> NetworkEventView:
    return NetworkEventView(
        id=row.id,
        event_type=row.event_type,
        actor_id=row.actor_id,
        workflow_id=row.workflow_id,
        payload=dict(row.payload),
        created_at=row.created_at,
    )


def _sse_frame(
    *,
    event: str,
    data: dict[str, object],
    event_id: uuid.UUID | None = None,
) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    # Compact, single-line JSON means user content containing newlines remains valid
    # JSON without requiring one SSE `data:` prefix per rendered line.
    lines.append(f"data: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}")
    return "\n".join(lines) + "\n\n"


@router.get(
    "/workflows/{workflow_id}/thread",
    response_model=list[WorkflowView],
    summary="Get every turn in a workflow's conversation, oldest first",
)
async def get_thread(
    workflow_id: uuid.UUID, repository: RepositoryDep, operator: OperatorDep
) -> list[WorkflowView]:
    """Walk the ``parent_workflow_id`` chain so a client can render a whole conversation.

    Scoped to the calling operator; a turn owned by someone else simply ends the chain.
    """
    try:
        records = await repository.load_thread(workflow_id, owner_id=operator.id)
    except WorkflowNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"workflow '{workflow_id}' not found"
        ) from None
    # A chat thread is an inspection surface, not the lightweight sidebar list. Keep
    # attempt detail so historical turns retain the provider, model, token, fallback,
    # and cost provenance shown for the active turn.
    return [WorkflowView.from_record(record) for record in records]


@router.post(
    "/workflows/{workflow_id}/cancel",
    response_model=WorkflowView,
    summary="Ask a running workflow to stop",
)
async def cancel_workflow(
    workflow_id: uuid.UUID,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
) -> WorkflowView:
    """Request cancellation and return the workflow as it stands.

    Ownership is enforced. The response is not a promise that everything has stopped.
    """
    try:
        await repository.get_workflow(workflow_id, owner_id=operator.id)
        accepted = await repository.request_cancellation(workflow_id)
    except WorkflowNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"workflow '{workflow_id}' not found"
        ) from None

    if not accepted:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"workflow '{workflow_id}' has already finished",
        )
    await repository.commit()
    return WorkflowView.from_record(
        await repository.get_workflow(workflow_id, owner_id=operator.id)
    )


@router.post(
    "/workflows/{workflow_id}/resume",
    response_model=WorkflowView,
    summary="Continue a cancelled or interrupted workflow",
)
async def resume_workflow(
    workflow_id: uuid.UUID,
    request: Request,
    service: OrchestrationServiceDep,
    runner: WorkflowRunnerDep,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
    wait: Annotated[
        bool, Query(description="Wait for the workflow to finish instead of returning immediately.")
    ] = True,
) -> WorkflowView:
    """Pick up where the workflow left off, without re-running finished nodes."""
    try:
        record = await repository.get_workflow(workflow_id, owner_id=operator.id)
        if bool((record.selection or {}).get("generated")) and not record.nodes:
            # A server may have stopped while the background designer still owned this
            # empty shell. Resume recreates that job from its persisted task instead of
            # asking the normal planner to load a graph that does not exist yet.
            await repository.commit()
            runner.start_resume(workflow_id)
            if wait:
                await runner.wait_for(workflow_id, seconds=600.0)
                # The background runner commits through a different session. The
                # request-scoped session already loaded this shell with an empty
                # select-in relationship, so reusing it can return the stale empty graph
                # even after the run completes. Reload through a fresh identity map.
                async with request.app.state.session_factory() as refresh_session:
                    refreshed = await WorkflowRepository(refresh_session).get_workflow(
                        workflow_id, owner_id=operator.id
                    )
                    return WorkflowView.from_record(refreshed)
            return WorkflowView.from_record(record)
        if wait:
            result = await service.resume(workflow_id)
            return WorkflowView.from_record(result.workflow)

        if record.status == WorkflowStatus.COMPLETED:
            raise WorkflowNotResumableError(f"workflow '{workflow_id}' has already completed")
        runner.start_resume(workflow_id)
        return WorkflowView.from_record(record)
    except WorkflowNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"workflow '{workflow_id}' not found"
        ) from None
    except WorkflowNotResumableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/workflows/{workflow_id}/nodes/{node_key}/approve",
    response_model=WorkflowView,
    summary="Approve a node that is waiting on a human",
)
async def approve_node(
    workflow_id: uuid.UUID,
    node_key: str,
    service: OrchestrationServiceDep,
    runner: WorkflowRunnerDep,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
    decision: NodeDecision | None = None,
    wait: Annotated[
        bool, Query(description="Wait for the workflow to finish instead of returning immediately.")
    ] = True,
) -> WorkflowView:
    body = decision or NodeDecision()
    return await _control_node(
        workflow_id,
        runner,
        repository,
        operator,
        wait=wait,
        action=lambda continue_run: service.approve_node(
            workflow_id,
            node_key,
            decided_by=operator.id,
            reason=body.reason,
            continue_run=continue_run,
        ),
    )


@router.post(
    "/workflows/{workflow_id}/nodes/{node_key}/reject",
    response_model=WorkflowView,
    summary="Reject a node waiting on approval and skip its branch",
)
async def reject_node(
    workflow_id: uuid.UUID,
    node_key: str,
    service: OrchestrationServiceDep,
    runner: WorkflowRunnerDep,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
    decision: NodeDecision | None = None,
    wait: Annotated[
        bool, Query(description="Wait for the workflow to finish instead of returning immediately.")
    ] = True,
) -> WorkflowView:
    body = decision or NodeDecision()
    return await _control_node(
        workflow_id,
        runner,
        repository,
        operator,
        wait=wait,
        action=lambda continue_run: service.reject_node(
            workflow_id,
            node_key,
            decided_by=operator.id,
            reason=body.reason,
            continue_run=continue_run,
        ),
    )


@router.post(
    "/workflows/{workflow_id}/nodes/{node_key}/retry",
    response_model=WorkflowView,
    summary="Re-run a failed node and everything downstream of it",
)
async def retry_node(
    workflow_id: uuid.UUID,
    node_key: str,
    service: OrchestrationServiceDep,
    runner: WorkflowRunnerDep,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
    wait: Annotated[
        bool, Query(description="Wait for the workflow to finish instead of returning immediately.")
    ] = True,
) -> WorkflowView:
    return await _control_node(
        workflow_id,
        runner,
        repository,
        operator,
        wait=wait,
        action=lambda continue_run: service.retry_node(
            workflow_id, node_key, continue_run=continue_run
        ),
    )


@router.post(
    "/workflows/{workflow_id}/nodes/{node_key}/skip",
    response_model=WorkflowView,
    summary="Skip a node that has not completed",
)
async def skip_node(
    workflow_id: uuid.UUID,
    node_key: str,
    service: OrchestrationServiceDep,
    runner: WorkflowRunnerDep,
    repository: RepositoryDep,
    operator: OperatorDep,
    _limits: AbuseGuardDep,
    decision: NodeDecision | None = None,
    wait: Annotated[
        bool, Query(description="Wait for the workflow to finish instead of returning immediately.")
    ] = True,
) -> WorkflowView:
    body = decision or NodeDecision()
    return await _control_node(
        workflow_id,
        runner,
        repository,
        operator,
        wait=wait,
        action=lambda continue_run: service.skip_node(
            workflow_id, node_key, reason=body.reason, continue_run=continue_run
        ),
    )


async def _control_node(
    workflow_id: uuid.UUID,
    runner: WorkflowRunner,
    repository: WorkflowRepository,
    operator: OperatorIdentity,
    *,
    wait: bool,
    action: Callable[[bool], Awaitable[OrchestrationResult]],
) -> WorkflowView:
    """Apply a node control after verifying the caller owns the workflow."""
    try:
        await repository.get_workflow(workflow_id, owner_id=operator.id)
        result = await action(wait)
    except WorkflowNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"workflow '{workflow_id}' not found"
        ) from None
    except NodeControlError as exc:
        detail = str(exc)
        code = status.HTTP_404_NOT_FOUND if "not found" in detail else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail=detail) from exc
    except WorkflowNotResumableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if wait:
        return WorkflowView.from_record(result.workflow)

    runner.start_resume(workflow_id)
    return WorkflowView.from_record(
        await repository.get_workflow(workflow_id, owner_id=operator.id)
    )
