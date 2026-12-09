"""Optional LangChain integration — never required for Demo Mode / CI.

Enable with ``LANGCHAIN_EXECUTOR_ENABLED=true`` and ``pip install -r requirements-mcp.txt``.
The existing DAG engine and ``ProviderRegistry`` remain the source of truth for
workflow order and model routing.
"""

from __future__ import annotations

from app.langchain_adapter.availability import langchain_available, langchain_mcp_available

__all__ = ["langchain_available", "langchain_mcp_available"]
