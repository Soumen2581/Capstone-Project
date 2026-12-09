"""MCP HTTP JSON-RPC client + demo server tools (no Postgres required)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import cast

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.mcp.http_client import McpHttpClient
from app.mcp.security import assert_http_endpoint, assert_stdio_allowed, redact_arguments

# Import demo server from services/mcp-demo without installing a package.
_DEMO_DIR = Path(__file__).resolve().parents[2] / "services" / "mcp-demo"
sys.path.insert(0, str(_DEMO_DIR))
from server import app as demo_app  # noqa: E402


@pytest.mark.asyncio
async def test_demo_mcp_initialize_list_and_calculator(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "readme.md").write_text(
        "# Agent Mesh\nDAG orchestration lives here.\n", encoding="utf-8"
    )

    # Point the demo server at the temp docs root for this process.
    import server as demo_server

    demo_server.DOCS_ROOT = docs.resolve()

    transport = ASGITransport(app=demo_app)
    async with AsyncClient(transport=transport, base_url="http://mcp-demo") as http:
        health = await http.get("/healthz")
        assert health.status_code == 200

        # Drive the same paths the production client uses, via ASGI.
        client = McpHttpClient("http://mcp-demo")
        # Monkeypatch the client's POST to use our ASGI client.
        original_rpc = client._rpc

        async def _rpc(method: str, params: dict[str, object] | None = None) -> object | None:
            payload: dict[str, object] = {"jsonrpc": "2.0", "id": 1, "method": method}
            if params is not None:
                payload["params"] = params
            response = await http.post("/mcp", json=payload)
            assert response.status_code == 200
            body = response.json()
            assert "error" not in body or not body["error"]
            return cast(object | None, body.get("result"))

        client._rpc = _rpc  # type: ignore[method-assign]
        await client.initialize()
        tools = await client.list_tools()
        names = {tool.name for tool in tools}
        assert {"calculator_add", "docs_search", "project_info"} <= names

        calc = await client.call_tool("calculator_add", {"a": 2, "b": 3})
        assert calc["structuredContent"]["sum"] == 5

        search = await client.call_tool("docs_search", {"query": "DAG", "limit": 3})
        assert search["structuredContent"]["matches"]
        assert "DAG" in search["structuredContent"]["matches"][0]["snippet"]

        info = await client.call_tool("project_info", {})
        assert info["structuredContent"]["product"] == "Agent Mesh"

        # keep a reference so the monkeypatch is intentional
        assert original_rpc is not None


def test_stdio_allowlist_enforced() -> None:
    settings = Settings(_env_file=None, mcp_stdio_allowlist=["python"])
    assert_stdio_allowed(["python", "server.py"], settings)
    with pytest.raises(ValueError, match="not in MCP_STDIO_ALLOWLIST"):
        assert_stdio_allowed(["bash", "-c", "rm -rf /"], settings)
    with pytest.raises(ValueError, match="disabled"):
        assert_stdio_allowed(["python"], Settings(_env_file=None, mcp_stdio_allowlist=[]))


def test_http_endpoint_localhost_http_allowed() -> None:
    assert assert_http_endpoint("http://mcp-demo:8100").endswith("mcp-demo:8100")
    with pytest.raises(ValueError):
        assert_http_endpoint("http://evil.example.com", allow_http_localhost=True)


def test_redact_arguments_hides_secrets() -> None:
    meta = redact_arguments(
        {"api_key": "super-secret", "a": 1, "note": "x" * 200, "nested": {"k": 1}}
    )
    assert meta["api_key"] == {"redacted": True, "type": "str"}
    assert meta["a"] == 1
    note = meta["note"]
    nested = meta["nested"]
    assert isinstance(note, dict)
    assert isinstance(nested, dict)
    assert note["length"] == 200
    assert nested["type"] == "object"
