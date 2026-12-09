"""LangSmith tracing shim — no-op unless enabled and keyed.

When the optional ``langsmith`` package is installed, runs are forwarded to the
LangSmith API. A local ring buffer always records spans so Demo Mode / CI can
assert tracing behaviour without network egress.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_MAX_LOCAL_SPANS = 200


@dataclass
class TraceSpan:
    """One recorded attempt / tool span (local inspector + optional LangSmith)."""

    name: str
    run_id: str
    started_at: datetime
    metadata: dict[str, Any] = field(default_factory=dict)
    ended_at: datetime | None = None
    outputs: dict[str, Any] | None = None
    error: str | None = None
    parent_run_id: str | None = None
    remote_run_id: str | None = None

    @property
    def duration_ms(self) -> float | None:
        if self.ended_at is None:
            return None
        return (self.ended_at - self.started_at).total_seconds() * 1000


class TraceSpanHandle:
    def __init__(
        self,
        tracer: LangsmithTracer,
        span: TraceSpan,
        *,
        remote_client: Any | None = None,
    ) -> None:
        self._tracer = tracer
        self._span = span
        self._remote_client = remote_client
        self._closed = False

    @property
    def run_id(self) -> str:
        return self._span.run_id

    def end(
        self,
        *,
        outputs: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> TraceSpan:
        if self._closed:
            return self._span
        self._closed = True
        self._span.ended_at = datetime.now(UTC)
        self._span.outputs = outputs
        self._span.error = error
        self._tracer.record_span(self._span)
        if self._remote_client is not None and self._span.remote_run_id is not None:
            try:
                kwargs: dict[str, Any] = {
                    "run_id": self._span.remote_run_id,
                    "end_time": self._span.ended_at,
                }
                if error:
                    kwargs["error"] = error
                if outputs is not None:
                    kwargs["outputs"] = outputs
                self._remote_client.update_run(**kwargs)
            except Exception:  # noqa: BLE001 — tracing must never fail the agent
                logger.warning("langsmith_update_run_failed", run_id=self._span.run_id)
        return self._span


class LangsmithTracer(Protocol):
    @property
    def enabled(self) -> bool: ...

    @property
    def project(self) -> str | None: ...

    @property
    def endpoint(self) -> str | None: ...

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

    def start_span(
        self,
        name: str,
        *,
        inputs: dict[str, Any] | None = None,
        parent_run_id: str | None = None,
        **metadata: Any,
    ) -> TraceSpanHandle: ...

    def recent_spans(self, *, limit: int = 20) -> list[TraceSpan]: ...

    def record_span(self, span: TraceSpan) -> None: ...


class NoopLangsmithTracer:
    """Used when tracing is off or the API key is missing."""

    @property
    def enabled(self) -> bool:
        return False

    @property
    def project(self) -> str | None:
        return None

    @property
    def endpoint(self) -> str | None:
        return None

    def trace_metadata(self, **_: Any) -> dict[str, Any]:
        return {}

    def start_span(
        self,
        name: str,
        *,
        inputs: dict[str, Any] | None = None,  # noqa: ARG002 — protocol parity
        parent_run_id: str | None = None,
        **metadata: Any,
    ) -> TraceSpanHandle:
        span = TraceSpan(
            name=name,
            run_id=str(uuid.uuid4()),
            started_at=datetime.now(UTC),
            metadata=dict(metadata),
            parent_run_id=parent_run_id,
        )
        return TraceSpanHandle(self, span)

    def recent_spans(self, *, limit: int = 20) -> list[TraceSpan]:  # noqa: ARG002
        return []

    def record_span(self, span: TraceSpan) -> None:  # noqa: ARG002
        return None


class ConfiguredLangsmithTracer:
    """Local span buffer + optional LangSmith Client egress."""

    def __init__(
        self,
        settings: Settings,
        *,
        api_key: str,
        remote: bool | None = None,
    ) -> None:
        self._settings = settings
        self._project = settings.langsmith_project
        self._endpoint = settings.langsmith_endpoint.rstrip("/")
        self._api_key = api_key
        self._lock = threading.Lock()
        self._spans: deque[TraceSpan] = deque(maxlen=_MAX_LOCAL_SPANS)
        # Tests / Demo Mode keep local spans only — never mutate process env in a way
        # that would change subsequent ``Settings()`` reads of LANGSMITH_*.
        if remote is None:
            remote = settings.environment != "test"
        self._remote = remote
        self._client = self._try_build_client() if remote else None

    @property
    def enabled(self) -> bool:
        return True

    @property
    def project(self) -> str | None:
        return self._project

    @property
    def endpoint(self) -> str | None:
        return self._endpoint

    @property
    def sdk_available(self) -> bool:
        return self._client is not None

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

    def start_span(
        self,
        name: str,
        *,
        inputs: dict[str, Any] | None = None,
        parent_run_id: str | None = None,
        **metadata: Any,
    ) -> TraceSpanHandle:
        run_id = str(uuid.uuid4())
        known_keys = (
            "task_id",
            "workflow_id",
            "node_key",
            "agent_id",
            "run_id",
            "provider",
            "mcp_server",
            "tool_name",
        )
        known = {key: metadata.get(key) for key in known_keys}
        meta = self.trace_metadata(**known)
        for key, value in metadata.items():
            if key not in meta and value is not None:
                meta[key] = value
        span = TraceSpan(
            name=name,
            run_id=run_id,
            started_at=datetime.now(UTC),
            metadata=meta,
            parent_run_id=parent_run_id,
        )
        if self._client is not None:
            try:
                remote_id = uuid.UUID(run_id)
                self._client.create_run(
                    name=name,
                    inputs=inputs or {},
                    run_type="chain",
                    project_name=self._project,
                    run_id=remote_id,
                    extra={"metadata": meta},
                    start_time=span.started_at,
                )
                span.remote_run_id = str(remote_id)
            except Exception:  # noqa: BLE001
                logger.warning("langsmith_create_run_failed", name=name)
        return TraceSpanHandle(self, span, remote_client=self._client)

    def recent_spans(self, *, limit: int = 20) -> list[TraceSpan]:
        with self._lock:
            items = list(self._spans)
        return list(reversed(items[-limit:]))

    def record_span(self, span: TraceSpan) -> None:
        with self._lock:
            self._spans.append(span)

    def _try_build_client(self) -> Any | None:
        try:
            from langsmith import Client
        except ImportError:
            logger.info("langsmith_sdk_not_installed_local_spans_only")
            return None
        try:
            # auto_batch_tracing=False keeps unit/dev failures from spawning noisy
            # background multipart workers when the key is invalid.
            return Client(
                api_key=self._api_key,
                api_url=self._endpoint,
                auto_batch_tracing=False,
            )
        except TypeError:
            try:
                return Client(api_key=self._api_key, api_url=self._endpoint)
            except Exception:  # noqa: BLE001
                logger.warning("langsmith_client_init_failed")
                return None
        except Exception:  # noqa: BLE001
            logger.warning("langsmith_client_init_failed")
            return None

    def ensure_langchain_env(self) -> None:
        """Optionally export LangChain auto-trace vars for the LC executor path.

        Call explicitly from process startup when operators already set
        ``LANGSMITH_*`` in ``.env`` — this only fills gaps and never flips
        ``LANGSMITH_TRACING`` itself (that stays owned by Settings / .env).
        """
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        os.environ.setdefault("LANGCHAIN_API_KEY", self._api_key)
        os.environ.setdefault("LANGCHAIN_PROJECT", self._project)
        os.environ.setdefault("LANGCHAIN_ENDPOINT", self._endpoint)
        os.environ.setdefault("LANGSMITH_API_KEY", self._api_key)
        os.environ.setdefault("LANGSMITH_PROJECT", self._project)
        os.environ.setdefault("LANGSMITH_ENDPOINT", self._endpoint)


# Process-wide tracer for routes / inspector (set by build_langsmith_tracer).
_ACTIVE: LangsmithTracer = NoopLangsmithTracer()
_ACTIVE_LOCK = threading.Lock()


def get_active_langsmith_tracer() -> LangsmithTracer:
    with _ACTIVE_LOCK:
        return _ACTIVE


def set_active_langsmith_tracer(tracer: LangsmithTracer) -> None:
    global _ACTIVE
    with _ACTIVE_LOCK:
        _ACTIVE = tracer


def build_langsmith_tracer(settings: Settings) -> LangsmithTracer:
    key = (
        settings.langsmith_api_key.get_secret_value()
        if settings.langsmith_api_key is not None
        else ""
    )
    if not settings.langsmith_tracing or not key.strip():
        tracer: LangsmithTracer = NoopLangsmithTracer()
        set_active_langsmith_tracer(tracer)
        return tracer
    logger.info(
        "langsmith_tracing_enabled",
        project=settings.langsmith_project,
        endpoint=settings.langsmith_endpoint,
    )
    tracer = ConfiguredLangsmithTracer(settings, api_key=key.strip())
    if isinstance(tracer, ConfiguredLangsmithTracer) and settings.langchain_executor_enabled:
        tracer.ensure_langchain_env()
    set_active_langsmith_tracer(tracer)
    return tracer
