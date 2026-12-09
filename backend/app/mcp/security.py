"""MCP security gates — allowlists, URL checks, argument redaction."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.config import Settings

_SECRET_KEYS = re.compile(
    r"(secret|token|password|api[_-]?key|authorization|credential)", re.IGNORECASE
)


def assert_stdio_allowed(command: list[str], settings: Settings) -> None:
    if not command:
        raise ValueError("stdio MCP server requires a non-empty command")
    if not settings.mcp_stdio_allowlist:
        raise ValueError(
            "stdio MCP transports are disabled until MCP_STDIO_ALLOWLIST is configured"
        )
    basename = Path(command[0]).name
    allowed = {item.strip() for item in settings.mcp_stdio_allowlist if item.strip()}
    if basename not in allowed:
        raise ValueError(
            f"stdio executable {basename!r} is not in MCP_STDIO_ALLOWLIST "
            f"({', '.join(sorted(allowed))})"
        )


def assert_http_endpoint(endpoint: str, *, allow_http_localhost: bool = True) -> str:
    cleaned = endpoint.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("MCP HTTP endpoint must be http(s)")
    if not parsed.netloc:
        raise ValueError("MCP HTTP endpoint is missing a host")
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http":
        if not allow_http_localhost or host not in {"localhost", "127.0.0.1", "mcp-demo"}:
            raise ValueError("Non-local MCP HTTP endpoints must use https")
    return cleaned.rstrip("/")


def redact_arguments(arguments: dict[str, Any]) -> dict[str, object]:
    """Store shapes / key names for audit — never secret values."""
    meta: dict[str, object] = {}
    for key, value in arguments.items():
        if _SECRET_KEYS.search(key):
            meta[key] = {"redacted": True, "type": type(value).__name__}
        elif isinstance(value, (str, int, float, bool)) or value is None:
            if isinstance(value, str) and len(value) > 120:
                meta[key] = {"type": "str", "length": len(value)}
            else:
                meta[key] = value
        elif isinstance(value, list):
            meta[key] = {"type": "list", "length": len(value)}
        elif isinstance(value, dict):
            meta[key] = {"type": "object", "keys": sorted(str(k) for k in value)[:40]}
        else:
            meta[key] = {"type": type(value).__name__}
    return meta
