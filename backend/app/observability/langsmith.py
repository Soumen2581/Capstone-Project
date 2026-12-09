"""LangSmith tracing shim — no-op unless enabled and keyed."""

from __future__ import annotations

from typing import Any, Protocol

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class LangsmithTracer(Protocol):
    @property
    def enabled(self) -> bool: ...

    def trace_metadata(
        self,
        *,
        task_id: str | None = None,
        workflow_id: str | None = None,
        node_key: str | None = None,
        agent_id: str | None = None,
        run_id: str | None = None,
        provider: str | None = None,
        mcp_server: str | None = None,
        tool_name: str | None = None,
    ) -> dict[str, Any]: ...


class NoopLangsmithTracer:
    """Used when tracing is off or the API key is missing."""

    @property
    def enabled(self) -> bool:
        return False

    def trace_metadata(self, **_: Any) -> dict[str, Any]:
        return {}


class ConfiguredLangsmithTracer:
    """Records correlation metadata; SDK wiring attaches in Phase 5."""

    def __init__(self, settings: Settings) -> None:
        self._project = settings.langsmith_project
        self._endpoint = settings.langsmith_endpoint

    @property
    def enabled(self) -> bool:
        return True

    def trace_metadata(
        self,
        *,
        task_id: str | None = None,
        workflow_id: str | None = None,
        node_key: str | None = None,
        agent_id: str | None = None,
        run_id: str | None = None,
        provider: str | None = None,
        mcp_server: str | None = None,
        tool_name: str | None = None,
    ) -> dict[str, Any]:
        meta = {
            "langsmith_project": self._project,
            "langsmith_endpoint": self._endpoint,
            "task_id": task_id,
            "workflow_id": workflow_id,
            "node_key": node_key,
            "agent_id": agent_id,
            "run_id": run_id,
            "provider": provider,
            "mcp_server": mcp_server,
            "tool_name": tool_name,
        }
        return {k: v for k, v in meta.items() if v is not None}


def build_langsmith_tracer(settings: Settings) -> LangsmithTracer:
    key = (
        settings.langsmith_api_key.get_secret_value()
        if settings.langsmith_api_key is not None
        else ""
    )
    if not settings.langsmith_tracing or not key.strip():
        return NoopLangsmithTracer()
    logger.info(
        "langsmith_tracing_enabled",
        project=settings.langsmith_project,
        endpoint=settings.langsmith_endpoint,
    )
    return ConfiguredLangsmithTracer(settings)
