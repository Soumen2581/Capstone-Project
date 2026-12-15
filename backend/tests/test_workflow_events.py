"""Durable replay and authenticated workflow event streaming."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import runs
from app.api.routes.runs import _sse_frame, _workflow_event_stream, resume_workflow
from app.domain.enums import NetworkEventType, TaskStatus, WorkflowStatus
from app.messaging.store import EventLog
from app.models.workflow import TaskRecord, WorkflowRecord
from app.schemas.api import WorkflowView


def test_sse_frame_keeps_json_on_one_data_line() -> None:
    frame = _sse_frame(
        event="snapshot",
        data={"event": None, "workflow": {"answer": "line one\nline two — ✓"}},
    )

    lines = frame.splitlines()
    assert lines[0] == "event: snapshot"
    assert len([line for line in lines if line.startswith("data: ")]) == 1
    payload = json.loads(lines[1][6:])
    assert payload["workflow"]["answer"] == "line one\nline two — ✓"


class _SessionContext:
    def __init__(self, factory: _SessionFactory) -> None:
        self.factory = factory

    async def __aenter__(self) -> object:
        self.factory.open = True
        return object()

    async def __aexit__(self, *_args: object) -> None:
        self.factory.open = False


class _SessionFactory:
    def __init__(self) -> None:
        self.open = False

    def __call__(self) -> _SessionContext:
        return _SessionContext(self)


class _ConnectedRequest:
    def __init__(self, factory: _SessionFactory) -> None:
        self.app = SimpleNamespace(state=SimpleNamespace(session_factory=factory))

    async def is_disconnected(self) -> bool:
        return False


class _Snapshot:
    def __init__(self, status: str) -> None:
        self.status = status

    def model_dump(self, *, mode: str) -> dict[str, object]:
        assert mode == "json"
        return {"id": "workflow-id", "status": self.status}


async def test_stream_closes_session_before_yield_and_terminal_event_is_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workflow_id = uuid.uuid4()
    event_id = uuid.uuid4()
    event = SimpleNamespace(
        id=event_id,
        event_type=NetworkEventType.WORKFLOW_COMPLETED,
        actor_id=None,
        workflow_id=workflow_id,
        payload={},
        created_at=datetime.now(UTC),
    )

    class FakeRepository:
        def __init__(self, _session: object) -> None:
            pass

        async def get_workflow(self, *_args: object, **_kwargs: object) -> object:
            return SimpleNamespace(status=WorkflowStatus.COMPLETED)

    class FakeEventLog:
        calls = 0

        def __init__(self, _session: object) -> None:
            pass

        async def list_after(self, *_args: object, **_kwargs: object) -> list[object]:
            # Simulate the terminal transaction committing between the first event
            # query and the subsequent authoritative workflow read.
            FakeEventLog.calls += 1
            return [] if FakeEventLog.calls == 1 else [event]

    monkeypatch.setattr(runs, "WorkflowRepository", FakeRepository)
    monkeypatch.setattr(runs, "EventLog", FakeEventLog)
    monkeypatch.setattr(WorkflowView, "from_record", lambda record: _Snapshot(record.status))

    factory = _SessionFactory()
    request = _ConnectedRequest(factory)
    stream = _workflow_event_stream(
        request,  # type: ignore[arg-type]
        workflow_id=workflow_id,
        owner_id="test-operator",
        after_id=None,
    )

    snapshot_frame = await anext(stream)
    assert factory.open is False
    event_frame = await anext(stream)
    assert factory.open is False
    assert 'event_type":"workflow_completed' in event_frame
    event_payload = json.loads(
        next(line[6:] for line in event_frame.splitlines() if line.startswith("data: "))
    )
    assert event_payload["workflow"]["status"] == "completed"
    assert "event: snapshot" in snapshot_frame
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


async def test_waiting_for_empty_generated_resume_uses_fresh_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workflow_id = uuid.uuid4()
    stale = SimpleNamespace(
        id=workflow_id,
        status=WorkflowStatus.CANCELLED,
        selection={"generated": True},
        nodes=[],
    )
    refreshed = SimpleNamespace(
        id=workflow_id,
        status=WorkflowStatus.COMPLETED,
        selection={"generated": True},
        nodes=[object()],
    )

    class StaleRepository:
        async def get_workflow(self, *_args: object, **_kwargs: object) -> object:
            return stale

        async def commit(self) -> None:
            return None

    class FreshRepository:
        def __init__(self, _session: object) -> None:
            pass

        async def get_workflow(self, *_args: object, **_kwargs: object) -> object:
            return refreshed

    class Runner:
        started = False

        def start_resume(self, resumed_id: uuid.UUID) -> None:
            assert resumed_id == workflow_id
            self.started = True

        async def wait_for(self, waited_id: uuid.UUID, *, seconds: float) -> bool:
            assert waited_id == workflow_id
            assert seconds == 600.0
            return True

    monkeypatch.setattr(runs, "WorkflowRepository", FreshRepository)
    monkeypatch.setattr(WorkflowView, "from_record", lambda record: record)
    factory = _SessionFactory()
    request = _ConnectedRequest(factory)
    runner = Runner()

    result = await resume_workflow(
        workflow_id,
        request,  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        runner,  # type: ignore[arg-type]
        StaleRepository(),  # type: ignore[arg-type]
        SimpleNamespace(id="test-operator"),  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        wait=True,
    )

    assert runner.started is True
    assert cast(object, result) is refreshed
    assert factory.open is False


async def _terminal_workflow(
    session: AsyncSession, *, owner_id: str = "test-operator"
) -> WorkflowRecord:
    task = TaskRecord(
        request="prepare a market brief",
        status=TaskStatus.COMPLETED,
        parameters={},
        owner_id=owner_id,
    )
    session.add(task)
    await session.flush()
    workflow = WorkflowRecord(
        task_id=task.id,
        status=WorkflowStatus.COMPLETED,
        selection={"generated": True},
        owner_id=owner_id,
    )
    session.add(workflow)
    await session.flush()
    return workflow


async def test_event_log_replays_after_cursor_in_stable_order(
    session: AsyncSession,
) -> None:
    workflow = await _terminal_workflow(session)
    events = EventLog(session)
    await events.append(NetworkEventType.WORKFLOW_CREATED, workflow_id=workflow.id)
    await events.append(NetworkEventType.TEAM_DESIGN_STARTED, workflow_id=workflow.id)
    await events.append(NetworkEventType.WORKFLOW_COMPLETED, workflow_id=workflow.id)
    await session.commit()

    replay = list(await events.list_after(workflow.id))
    assert [row.sequence for row in replay] == sorted(row.sequence for row in replay)
    assert [row.event_type for row in replay] == [
        NetworkEventType.WORKFLOW_CREATED,
        NetworkEventType.TEAM_DESIGN_STARTED,
        NetworkEventType.WORKFLOW_COMPLETED,
    ]

    tail = list(await events.list_after(workflow.id, after_id=replay[0].id))
    assert [row.id for row in tail] == [row.id for row in replay[1:]]


async def test_event_writers_are_serialized_in_commit_visible_order(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as setup:
        workflow = await _terminal_workflow(setup)
        await setup.commit()
        workflow_id = workflow.id

    async with session_factory() as first, session_factory() as second:
        await EventLog(first).append(
            NetworkEventType.WORKFLOW_CREATED,
            workflow_id=workflow_id,
        )

        async def append_second() -> None:
            await EventLog(second).append(
                NetworkEventType.WORKFLOW_COMPLETED,
                workflow_id=workflow_id,
            )
            await second.commit()

        second_write = asyncio.create_task(append_second())
        await asyncio.sleep(0.05)
        assert not second_write.done()
        await first.commit()
        await asyncio.wait_for(second_write, timeout=2.0)

    async with session_factory() as replay_session:
        replay = await EventLog(replay_session).list_after(workflow_id)
        assert [event.event_type for event in replay] == [
            NetworkEventType.WORKFLOW_CREATED,
            NetworkEventType.WORKFLOW_COMPLETED,
        ]


async def test_terminal_event_stream_sends_snapshot_and_replay(
    db_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        workflow = await _terminal_workflow(session)
        events = EventLog(session)
        await events.append(
            NetworkEventType.WORKFLOW_CREATED,
            workflow_id=workflow.id,
            payload={"stage": "designing_team"},
        )
        await events.append(NetworkEventType.WORKFLOW_COMPLETED, workflow_id=workflow.id)
        await session.commit()
        workflow_id = workflow.id

    response = await db_client.get(f"/api/v1/workflows/{workflow_id}/events")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = [frame for frame in response.text.split("\n\n") if frame]
    assert frames[0].startswith("event: snapshot\n")
    snapshot = json.loads(
        next(line[6:] for line in frames[0].splitlines() if line.startswith("data: "))
    )
    assert snapshot["event"] is None
    assert snapshot["workflow"]["id"] == str(workflow_id)
    assert snapshot["workflow"]["status"] == "completed"

    event_frames = [frame for frame in frames if frame.startswith("id: ")]
    assert len(event_frames) == 2
    assert all("\nevent: workflow\n" in frame for frame in event_frames)
    payloads = [
        json.loads(next(line[6:] for line in frame.splitlines() if line.startswith("data: ")))
        for frame in event_frames
    ]
    assert {payload["event"]["event_type"] for payload in payloads} == {
        "workflow_created",
        "workflow_completed",
    }


async def test_event_stream_honours_after_cursor_and_ownership(
    db_client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        workflow = await _terminal_workflow(session)
        events = EventLog(session)
        await events.append(NetworkEventType.WORKFLOW_CREATED, workflow_id=workflow.id)
        replay_from = (await events.list_after(workflow.id))[0].id
        await events.append(NetworkEventType.WORKFLOW_COMPLETED, workflow_id=workflow.id)
        foreign = await _terminal_workflow(session, owner_id="someone-else")
        await session.commit()
        workflow_id = workflow.id
        foreign_id = foreign.id

    response = await db_client.get(
        f"/api/v1/workflows/{workflow_id}/events",
        params={"after": str(replay_from)},
    )
    assert response.status_code == 200, response.text
    assert 'event_type":"workflow_created' not in response.text
    assert 'event_type":"workflow_completed' in response.text

    denied = await db_client.get(f"/api/v1/workflows/{foreign_id}/events")
    assert denied.status_code == 404
