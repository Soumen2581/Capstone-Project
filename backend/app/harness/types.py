"""Harness value objects aligned with existing workflow / execution statuses."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class HarnessExecutionState(StrEnum):
    """Node-level harness lifecycle.

    Maps onto existing ``NodeStatus`` / ``ExecutionStatus`` rather than replacing them:
    CREATED/INITIALIZED ≈ waiting/ready, RUNNING ≈ running,
    WAITING_FOR_APPROVAL ≈ awaiting_approval, COMPLETED/FAILED/CANCELLED as today.
    """

    CREATED = "created"
    INITIALIZED = "initialized"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ToolPermissionPolicy(BaseModel):
    allowed_tools: list[str] = Field(default_factory=list)
    denied_tools: list[str] = Field(default_factory=list)
    read_only_tools: list[str] = Field(default_factory=list)
    approval_required_tools: list[str] = Field(default_factory=list)
    max_tool_calls: int = Field(default=20, ge=0, le=500)
    max_duration_seconds: float = Field(default=300.0, gt=0, le=3_600)

    def is_allowed(self, tool_name: str) -> bool:
        if tool_name in self.denied_tools:
            return False
        if not self.allowed_tools:
            return True
        return tool_name in self.allowed_tools

    def requires_approval(self, tool_name: str) -> bool:
        return tool_name in self.approval_required_tools
