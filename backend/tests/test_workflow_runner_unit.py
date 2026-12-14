"""Small runner invariants that do not require PostgreSQL."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from contextlib import suppress

from app.services.workflow_runner import WorkflowRunner


async def test_duplicate_runner_start_closes_unused_coroutine() -> None:
    runner = WorkflowRunner.__new__(WorkflowRunner)
    runner._tasks = {}
    started = asyncio.Event()
    release = asyncio.Event()

    async def work() -> None:
        started.set()
        await release.wait()

    workflow_id = uuid.uuid4()
    runner._spawn(workflow_id, work())
    await started.wait()
    active = runner._tasks[workflow_id]

    duplicate = work()
    runner._spawn(workflow_id, duplicate)

    assert inspect.getcoroutinestate(duplicate) == inspect.CORO_CLOSED
    active.cancel()
    with suppress(asyncio.CancelledError):
        await active
