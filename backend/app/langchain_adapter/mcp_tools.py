"""Adapt MCP tool descriptors into LangChain ``StructuredTool`` instances.

Uses hand-rolled StructuredTool wrappers so we do not depend on the
``langchain.mcp`` beta adapter. The beta path remains available via
``try_langchain_mcp_session_tools`` for experiments.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field, create_model

from app.mcp.types import McpToolDescriptor

ToolCaller = Callable[[str, str, dict[str, Any]], Awaitable[dict[str, Any]]]


def mcp_descriptors_to_langchain_tools(
    descriptors: list[McpToolDescriptor],
    *,
    call_tool: ToolCaller,
) -> list[Any]:
    """Build LangChain tools that invoke ``call_tool(server_id, tool_name, args)``."""
    from langchain_core.tools import StructuredTool

    tools: list[Any] = []
    for descriptor in descriptors:
        args_schema = _schema_to_pydantic(descriptor.name, descriptor.input_schema)
        server_id = descriptor.server_id
        tool_name = descriptor.name

        async def _arun(
            _server_id: str = server_id,
            _tool_name: str = tool_name,
            **kwargs: Any,
        ) -> str:
            result = await call_tool(_server_id, _tool_name, dict(kwargs))
            return json.dumps(result, default=str)

        def _run(
            _server_id: str = server_id,
            _tool_name: str = tool_name,
            **kwargs: Any,
        ) -> str:
            import asyncio

            result = asyncio.run(call_tool(_server_id, _tool_name, dict(kwargs)))
            return json.dumps(result, default=str)

        tool = StructuredTool.from_function(
            name=_safe_tool_name(descriptor.server_id, descriptor.name),
            description=descriptor.description or descriptor.name,
            func=_run,
            coroutine=_arun,
            args_schema=args_schema,
        )
        tools.append(tool)
    return tools


def try_langchain_mcp_session_tools(session: Any) -> list[Any] | None:
    """Optional beta: ``langchain.mcp`` adapters when the package is installed.

    Returns ``None`` when the beta module is unavailable so callers can fall back
    to ``mcp_descriptors_to_langchain_tools``.
    """
    try:
        from langchain.mcp import convert_mcp_tool_to_langchain_tool  # type: ignore[attr-defined]
    except ImportError:
        return None
    try:
        converted = convert_mcp_tool_to_langchain_tool(session)
    except Exception:  # noqa: BLE001 — beta API surface varies by patch
        return None
    if converted is None:
        return None
    if isinstance(converted, list):
        return converted
    return [converted]


def _safe_tool_name(server_id: str, tool_name: str) -> str:
    raw = f"{server_id}__{tool_name}"
    cleaned = "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in raw)
    return cleaned[:64]


def _schema_to_pydantic(tool_name: str, input_schema: dict[str, Any]) -> type[BaseModel]:
    properties = input_schema.get("properties") or {}
    required = set(input_schema.get("required") or [])
    fields: dict[str, Any] = {}
    for key, prop in properties.items():
        annotation: Any = Any
        typ = (prop or {}).get("type")
        if typ == "string":
            annotation = str
        elif typ == "integer":
            annotation = int
        elif typ == "number":
            annotation = float
        elif typ == "boolean":
            annotation = bool
        elif typ == "object":
            annotation = dict
        elif typ == "array":
            annotation = list
        default = ... if key in required else None
        fields[key] = (
            annotation | None,
            Field(default=default, description=(prop or {}).get("description")),
        )
    model_name = f"{_safe_tool_name('mcp', tool_name)}_Args"
    if not fields:
        return create_model(model_name)
    return create_model(model_name, **fields)
