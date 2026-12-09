"""In-process harness snapshots for the inspector API (not a second source of truth)."""

from __future__ import annotations

from collections import OrderedDict
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from pydantic import BaseModel, Field

from app.harness.types import HarnessExecutionState, ToolPermissionPolicy


class HarnessSnapshot(BaseModel):
    key: str
    task_id: str
    node_key: str
    agent_id: str
    agent_name: str
    state: HarnessExecutionState
    attempt: int = 1
    provider: str | None = None
    model: str | None = None
    context_summary: dict[str, Any] = Field(default_factory=dict)
    tool_policy: ToolPermissionPolicy = Field(default_factory=ToolPermissionPolicy)
    tool_call_count: int = 0
    retry_count: int = 0
    error: str | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class HarnessSnapshotStore:
    """Bounded LRU of recent harness executions for operator inspection."""

    def __init__(self, capacity: int = 256) -> None:
        self._capacity = capacity
        self._items: OrderedDict[str, HarnessSnapshot] = OrderedDict()
        self._lock = Lock()

    def put(self, snapshot: HarnessSnapshot) -> None:
        with self._lock:
            self._items[snapshot.key] = snapshot
            self._items.move_to_end(snapshot.key)
            while len(self._items) > self._capacity:
                self._items.popitem(last=False)

    def get(self, key: str) -> HarnessSnapshot | None:
        with self._lock:
            item = self._items.get(key)
            if item is not None:
                self._items.move_to_end(key)
            return item

    def find(
        self,
        *,
        task_id: str | None = None,
        node_key: str | None = None,
        agent_id: str | None = None,
        limit: int = 20,
    ) -> list[HarnessSnapshot]:
        with self._lock:
            values = list(reversed(self._items.values()))
        out: list[HarnessSnapshot] = []
        for item in values:
            if task_id and item.task_id != task_id:
                continue
            if node_key and item.node_key != node_key:
                continue
            if agent_id and item.agent_id != agent_id:
                continue
            out.append(item)
            if len(out) >= limit:
                break
        return out


SNAPSHOT_STORE = HarnessSnapshotStore()
