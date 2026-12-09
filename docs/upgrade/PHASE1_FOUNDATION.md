# Phase 1 — Foundation (in progress)

Branch: `feature/mcp-agent-harness-langsmith`  
Base: `043c4e9` (includes Sutej PR #9)

## Delivered

- Feature flags on `Settings` / `.env.example`:
  - `MCP_ENABLED` (default false)
  - `MCP_STDIO_ALLOWLIST`, `MCP_TOOL_TIMEOUT_SECONDS`
  - `HARNESS_ENABLED` (default true)
  - `LANGCHAIN_EXECUTOR_ENABLED` (default false)
  - `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_ENDPOINT`
- Package skeletons (no DAG rewrite):
  - `backend/app/mcp/` — types + disabled client manager factory
  - `backend/app/harness/` — tool policy + bounded context assembly
  - `backend/app/observability/` — LangSmith noop / configured shim
- Optional deps file: `backend/requirements-mcp.txt`
  - Pins `mcp>=1.28,<2` (avoid `httpx2` clash with project `httpx`)
  - Notes LangChain `langchain[mcp]>=1.4` is **beta**; retired adapters not used
- Tests: `backend/tests/test_upgrade_foundation.py`

## Explicit non-goals this phase

- No Alembic tables yet
- No HTTP routes yet
- No `AgentExecutor` wrap yet
- No frontend yet
- No demo MCP server yet
- Dependencies not installed into the default Docker image

## Next (Phase 2)

MCP server registry persistence, SDK client (1.x), allowlisted stdio + streamable HTTP, local demo server, REST under `/api/v1/mcp/...`.
