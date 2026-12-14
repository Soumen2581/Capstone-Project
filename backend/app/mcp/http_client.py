"""MCP JSON-RPC client over Streamable HTTP (single-request POSTs).

Speaks ``initialize``, ``tools/list``, and ``tools/call`` against servers that
implement the same methods (including ``services/mcp-demo``). Credentials are sent
as Bearer tokens when configured and never logged.
"""

from __future__ import annotations

import contextlib
import itertools
from typing import Any

import httpx

from app.mcp.types import McpToolDescriptor

_PROTOCOL_VERSION = "2024-11-05"
_counter = itertools.count(1)


class McpHttpError(RuntimeError):
    pass


class McpHttpClient:
    def __init__(
        self,
        endpoint: str,
        *,
        auth_token: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._auth_token = auth_token
        self._timeout = timeout_seconds
        self._initialized = False

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        return headers

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": next(_counter),
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                f"{self._endpoint}/mcp",
                json=payload,
                headers=self._headers(),
            )
        if response.status_code >= 400:
            raise McpHttpError(f"MCP HTTP {response.status_code}: {response.text[:300]}")
        body = response.json()
        if "error" in body and body["error"]:
            err = body["error"]
            message = err.get("message") if isinstance(err, dict) else str(err)
            raise McpHttpError(f"MCP RPC error: {message}")
        return body.get("result")

    async def initialize(self) -> None:
        await self._rpc(
            "initialize",
            {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "agent-mesh", "version": "0.2.0"},
            },
        )
        # Notification — ignore failures from servers that do not ack.
        with contextlib.suppress(McpHttpError):
            await self._rpc("notifications/initialized", {})
        self._initialized = True

    async def list_tools(self) -> list[McpToolDescriptor]:
        if not self._initialized:
            await self.initialize()
        result = await self._rpc("tools/list", {})
        tools_raw: list[Any] = []
        if isinstance(result, dict):
            raw = result.get("tools") or []
            tools_raw = list(raw) if isinstance(raw, list) else []
        out: list[McpToolDescriptor] = []
        for item in tools_raw:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            schema = item.get("inputSchema") or item.get("input_schema") or {}
            if not isinstance(schema, dict):
                schema = {}
            out.append(
                McpToolDescriptor(
                    server_id="",  # filled by caller
                    name=str(item["name"]),
                    description=str(item.get("description") or ""),
                    input_schema=dict(schema),
                    requires_approval=bool(item.get("requiresApproval") or False),
                    read_only=bool(item.get("readOnlyHint", True)),
                )
            )
        return out

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if not self._initialized:
            await self.initialize()
        return await self._rpc("tools/call", {"name": name, "arguments": arguments})
