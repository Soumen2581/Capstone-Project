"""Workflows left running by a previous process are flagged at startup."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.enums import AgentRuntimeStatus, NodeStatus, TaskStatus, WorkflowStatus
from app.models.network import AgentPresenceRecord
from app.models.workflow import TaskRecord, WorkflowNodeRecord, WorkflowRecord
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.services.workflow_runner import INTERRUPTED_ERROR, WorkflowRunner, mark_interrupted_runs


async def _workflow(session: AsyncSession, status: WorkflowStatus) -> WorkflowRecord:
    task = TaskRecord(request="brief", status=TaskStatus.RUNNING, parameters={}, owner_id="op")
    session.add(task)
    await session.flush()
    workflow = WorkflowRecord(task_id=task.id, status=status, selection={}, owner_id="op")
    session.add(workflow)
    await session.flush()
    return workflow


async def test_stale_running_workflows_become_resumable_cancellations(
    seeded_session: AsyncSession,
) -> None:
    stale = await _workflow(seeded_session, WorkflowStatus.RUNNING)
    done = await _workflow(seeded_session, WorkflowStatus.COMPLETED)
    node = WorkflowNodeRecord(
        workflow_id=stale.id,
        node_key="main",
        agent_id="general-agent",
        objective="brief",
        parameters={},
        satisfies=[],
        status=NodeStatus.RUNNING,
        position=0,
    )
    presence = AgentPresenceRecord(agent_id="general-agent", status=AgentRuntimeStatus.WORKING)
    seeded_session.add_all([node, presence])
    await seeded_session.flush()

    assert await mark_interrupted_runs(seeded_session) == 1

    await seeded_session.refresh(stale)
    await seeded_session.refresh(done)
    await seeded_session.refresh(node)
    await seeded_session.refresh(presence)
    assert node.status == NodeStatus.CANCELLED
    assert presence.status == AgentRuntimeStatus.IDLE
    assert stale.status == WorkflowStatus.CANCELLED
    assert stale.error == INTERRUPTED_ERROR
    assert stale.completed_at is not None
    assert done.status == WorkflowStatus.COMPLETED


async def test_recovery_finishes_requested_cancellation_and_resets_presence(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    fake_provider: FakeProvider,
) -> None:
    async with session_factory() as session:
        workflow = await _workflow(session, WorkflowStatus.RUNNING)
        workflow.cancel_requested = True
        node = WorkflowNodeRecord(
            workflow_id=workflow.id,
            node_key="main",
            agent_id="general-agent",
            objective="brief",
            parameters={},
            satisfies=[],
            status=NodeStatus.RUNNING,
            position=0,
        )
        presence = AgentPresenceRecord(
            agent_id="general-agent",
            status=AgentRuntimeStatus.WORKING,
            current_task=str(workflow.task_id),
        )
        session.add_all([node, presence])
        await session.commit()
        workflow_id = workflow.id

    runner = WorkflowRunner(
        session_factory,
        ProviderRegistry([fake_provider]),
        settings,
    )
    assert await runner.recover_interrupted() == 0

    async with session_factory() as session:
        recovered = await session.get(WorkflowRecord, workflow_id)
        recovered_presence = await session.get(AgentPresenceRecord, "general-agent")
        assert recovered is not None
        assert recovered_presence is not None
        assert recovered.status == WorkflowStatus.CANCELLED
        assert recovered_presence.status == AgentRuntimeStatus.IDLE
        assert recovered_presence.current_task is None


async def test_resume_failure_updates_workflow_and_task_status(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    fake_provider: FakeProvider,
) -> None:
    async with session_factory() as session:
        workflow = await _workflow(session, WorkflowStatus.RUNNING)
        workflow.selection = {"generated": True}
        workflow.effective_budget_usd = 0.5
        session.add(
            WorkflowNodeRecord(
                workflow_id=workflow.id,
                node_key="legacy-generated",
                agent_id="gen-legacy",
                objective="brief",
                parameters={},
                satisfies=[],
                status=NodeStatus.RUNNING,
                position=0,
                agent_snapshot=None,
            )
        )
        await session.commit()
        workflow_id = workflow.id
        task_id = workflow.task_id

    runner = WorkflowRunner(
        session_factory,
        ProviderRegistry([fake_provider]),
        settings,
    )
    await runner._resume(workflow_id)

    async with session_factory() as session:
        failed_workflow = await session.get(WorkflowRecord, workflow_id)
        failed_task = await session.get(TaskRecord, task_id)
        assert failed_workflow is not None
        assert failed_task is not None
        assert failed_workflow.status == WorkflowStatus.FAILED
        assert failed_task.status == TaskStatus.FAILED
