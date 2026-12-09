"""Detect optional LangChain packages without importing heavy modules at startup."""

from __future__ import annotations


def langchain_available() -> bool:
    try:
        import langchain_core  # noqa: F401
    except ImportError:
        return False
    return True


def langchain_mcp_available() -> bool:
    """Official ``langchain.mcp`` (beta, langchain>=1.4). Isolated from core path."""
    if not langchain_available():
        return False
    try:
        import langchain.mcp  # noqa: F401
    except ImportError:
        return False
    return True
