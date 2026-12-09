"""Optional observability backends (LangSmith). Always safe when disabled."""

from __future__ import annotations

from app.observability.eval_dataset import build_offline_eval_examples, eval_dataset_summary
from app.observability.langsmith import (
    LangsmithTracer,
    build_langsmith_tracer,
    get_active_langsmith_tracer,
)

__all__ = [
    "LangsmithTracer",
    "build_langsmith_tracer",
    "build_offline_eval_examples",
    "eval_dataset_summary",
    "get_active_langsmith_tracer",
]
