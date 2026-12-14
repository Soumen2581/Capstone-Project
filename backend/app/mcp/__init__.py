"""Model Context Protocol integration (Phase 2+).

The DAG engine remains the workflow scheduler. This package owns server registry
metadata, client lifecycle, and secure tool invocation for agents.
"""

from __future__ import annotations

from app.mcp.types import McpServerConfig, McpToolDescriptor, McpTransport

__all__ = [
    "McpServerConfig",
    "McpToolDescriptor",
    "McpTransport",
]
