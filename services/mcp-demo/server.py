"""Local MCP demo server — real tools over MCP JSON-RPC HTTP.

Tools:
1. calculator_add — arithmetic
2. docs_search — substring search under /docs (read-only)
3. project_info — safe project metadata

Run: ``uvicorn server:app --host 0.0.0.0 --port 8100``
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

APP_NAME = "agent-mesh-mcp-demo"
PROTOCOL_VERSION = "2024-11-05"
DOCS_ROOT = Path(os.environ.get("MCP_DEMO_DOCS_ROOT", "/docs")).resolve()
REPO_NAME = os.environ.get("MCP_DEMO_REPO_NAME", "Capstone-Project")

app = FastAPI(title=APP_NAME, docs_url="/docs-ui", redoc_url=None)


def _ok(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _err(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_list() -> list[dict[str, Any]]:
    return [
        {
            "name": "calculator_add",
            "description": "Add two numbers and return the sum.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "a": {"type": "number"},
                    "b": {"type": "number"},
                },
                "required": ["a", "b"],
            },
            "readOnlyHint": True,
        },
        {
            "name": "docs_search",
            "description": "Search project documentation files for a query string (read-only).",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 2},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
                },
                "required": ["query"],
            },
            "readOnlyHint": True,
        },
        {
            "name": "project_info",
            "description": "Return safe, read-only project metadata for demos.",
            "inputSchema": {"type": "object", "properties": {}},
            "readOnlyHint": True,
        },
    ]


def _calculator_add(arguments: dict[str, Any]) -> dict[str, Any]:
    a = float(arguments.get("a"))
    b = float(arguments.get("b"))
    return {"sum": a + b, "a": a, "b": b}


def _docs_search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query") or "").strip()
    limit = int(arguments.get("limit") or 5)
    limit = max(1, min(limit, 20))
    if len(query) < 2:
        raise ValueError("query must be at least 2 characters")
    if not DOCS_ROOT.exists():
        return {"matches": [], "root": str(DOCS_ROOT), "note": "docs root missing"}

    pattern = re.compile(re.escape(query), re.IGNORECASE)
    matches: list[dict[str, Any]] = []
    for path in sorted(DOCS_ROOT.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".md", ".txt", ".rst"}:
            continue
        try:
            # Keep paths inside the docs root (no escape).
            path.resolve().relative_to(DOCS_ROOT)
        except ValueError:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for index, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                matches.append(
                    {
                        "path": str(path.relative_to(DOCS_ROOT)),
                        "line": index,
                        "snippet": line.strip()[:240],
                    }
                )
                if len(matches) >= limit:
                    return {"query": query, "matches": matches}
    return {"query": query, "matches": matches}


def _project_info(_arguments: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": REPO_NAME,
        "product": "Agent Mesh",
        "docs_root": str(DOCS_ROOT),
        "mcp_tools": [tool["name"] for tool in _tool_list()],
        "note": "Read-only demo metadata — no secrets included.",
    }


_HANDLERS = {
    "calculator_add": _calculator_add,
    "docs_search": _docs_search,
    "project_info": _project_info,
}


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok", "app": APP_NAME}


@app.post("/mcp")
async def mcp_rpc(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse(_err(None, -32700, "parse error"), status_code=400)

    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        params = {}

    if method == "initialize":
        return JSONResponse(
            _ok(
                req_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": APP_NAME, "version": "1.0.0"},
                },
            )
        )
    if method in {"notifications/initialized", "initialized"}:
        return JSONResponse(_ok(req_id, {}))
    if method == "tools/list":
        return JSONResponse(_ok(req_id, {"tools": _tool_list()}))
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return JSONResponse(_err(req_id, -32602, "arguments must be an object"))
        handler = _HANDLERS.get(name)
        if handler is None:
            return JSONResponse(_err(req_id, -32601, f"unknown tool: {name}"))
        try:
            result = handler(arguments)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse(_err(req_id, -32000, str(exc)[:300]))
        return JSONResponse(
            _ok(
                req_id,
                {
                    "content": [{"type": "text", "text": str(result)}],
                    "structuredContent": result,
                    "isError": False,
                },
            )
        )

    return JSONResponse(_err(req_id, -32601, f"method not found: {method}"))
