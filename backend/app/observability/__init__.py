"""Optional observability backends (LangSmith). Always safe when disabled."""

from __future__ import annotations

from app.observability.langsmith import LangsmithTracer, build_langsmith_tracer

__all__ = ["LangsmithTracer", "build_langsmith_tracer"]
