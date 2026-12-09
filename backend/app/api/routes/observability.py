"""Observability status — LangSmith tracing + offline eval dataset."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.dependencies import SettingsDep
from app.observability.eval_dataset import eval_dataset_summary
from app.observability.langsmith import (
    ConfiguredLangsmithTracer,
    TraceSpan,
    build_langsmith_tracer,
    get_active_langsmith_tracer,
)

router = APIRouter(prefix="/observability", tags=["observability"])


class LangsmithStatus(BaseModel):
    enabled: bool
    tracing_flag: bool
    api_key_configured: bool
    project: str | None = None
    endpoint: str | None = None
    sdk_available: bool = False
    recent_span_count: int = 0


class TraceSpanView(BaseModel):
    name: str
    run_id: str
    started_at: str
    ended_at: str | None = None
    duration_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] | None = None
    error: str | None = None
    parent_run_id: str | None = None
    remote_run_id: str | None = None


def _span_view(span: TraceSpan) -> TraceSpanView:
    return TraceSpanView(
        name=span.name,
        run_id=span.run_id,
        started_at=span.started_at.isoformat(),
        ended_at=span.ended_at.isoformat() if span.ended_at else None,
        duration_ms=span.duration_ms,
        metadata=span.metadata,
        outputs=span.outputs,
        error=span.error,
        parent_run_id=span.parent_run_id,
        remote_run_id=span.remote_run_id,
    )


@router.get("/langsmith")
async def langsmith_status(settings: SettingsDep) -> LangsmithStatus:
    tracer = get_active_langsmith_tracer()
    if not tracer.enabled and settings.langsmith_tracing:
        # Lifespan may not have run in tests — build from settings.
        tracer = build_langsmith_tracer(settings)
    key_configured = (
        settings.langsmith_api_key is not None
        and bool(settings.langsmith_api_key.get_secret_value().strip())
    )
    sdk_available = False
    if isinstance(tracer, ConfiguredLangsmithTracer):
        sdk_available = tracer.sdk_available
    return LangsmithStatus(
        enabled=tracer.enabled,
        tracing_flag=settings.langsmith_tracing,
        api_key_configured=key_configured,
        project=tracer.project or settings.langsmith_project,
        endpoint=tracer.endpoint or settings.langsmith_endpoint,
        sdk_available=sdk_available,
        recent_span_count=len(tracer.recent_spans(limit=200)),
    )


@router.get("/langsmith/spans")
async def langsmith_recent_spans(
    settings: SettingsDep,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[TraceSpanView]:
    tracer = get_active_langsmith_tracer()
    if not tracer.enabled:
        tracer = build_langsmith_tracer(settings)
    return [_span_view(span) for span in tracer.recent_spans(limit=limit)]


@router.get("/eval-dataset")
async def offline_eval_dataset() -> dict[str, Any]:
    return eval_dataset_summary()
