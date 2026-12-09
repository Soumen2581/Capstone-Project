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


_BLOCKED_HOSTS = frozenset(
    {
        "169.254.169.254",
        "metadata.google.internal",
        "metadata",
    }
)


def assert_http_endpoint(endpoint: str, *, allow_http_localhost: bool = True) -> str:
    cleaned = endpoint.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("MCP HTTP endpoint must be http(s)")
    if not parsed.netloc:
        raise ValueError("MCP HTTP endpoint is missing a host")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("MCP HTTP endpoint must not include credentials")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("MCP HTTP endpoint is missing a host")
    if host in _BLOCKED_HOSTS:
        raise ValueError("MCP HTTP endpoint host is not allowed")
    if parsed.scheme == "http" and (
        not allow_http_localhost or host not in {"localhost", "127.0.0.1", "mcp-demo"}
    ):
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
            nested_secrets = [str(k) for k in value if _SECRET_KEYS.search(str(k))]
            meta[key] = {
                "type": "object",
                "keys": sorted(str(k) for k in value)[:40],
                "redacted_keys": nested_secrets[:20],
            }
        else:
            meta[key] = {"type": type(value).__name__}
    return meta
