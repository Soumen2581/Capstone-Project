# Phase 2 — MCP infrastructure

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- Alembic `u19_mcp_registry`: `mcp_servers`, `mcp_tools`, `mcp_tool_invocations`
- ORM: `backend/app/models/mcp.py`
- HTTP MCP JSON-RPC client: `backend/app/mcp/http_client.py`
- Client manager + stdio allowlist gate: `backend/app/mcp/manager.py`, `security.py`
- Registry service: `backend/app/services/mcp_registry.py`
- REST (gated by `MCP_ENABLED`):
  - `GET/POST /api/v1/mcp/servers`
  - `GET /api/v1/mcp/servers/{id}`
  - `POST /api/v1/mcp/servers/{id}/connect`
  - `POST /api/v1/mcp/servers/{id}/discover`
  - `GET /api/v1/mcp/tools`
  - `POST /api/v1/mcp/servers/{id}/tools/{name}/invoke`
- Local demo MCP server: `services/mcp-demo/`
  - Tools: `calculator_add`, `docs_search`, `project_info`
  - Compose service `mcp-demo` on port `8100`
- Tests: `backend/tests/test_mcp_http.py`

## Local demo

```bash
# .env
MCP_ENABLED=true

docker compose up -d --build mcp-demo backend
# After login / operator auth:
curl -X POST http://localhost:8000/api/v1/mcp/servers \
  -H "Content-Type: application/json" -H "X-Operator-Id: operator" \
  -d '{"id":"local-demo","name":"Local demo","transport":"streamable_http","endpoint":"http://mcp-demo:8100"}'
curl -X POST http://localhost:8000/api/v1/mcp/servers/local-demo/connect \
  -H "X-Operator-Id: operator"
curl -X POST http://localhost:8000/api/v1/mcp/servers/local-demo/tools/calculator_add/invoke \
  -H "Content-Type: application/json" -H "X-Operator-Id: operator" \
  -d '{"arguments":{"a":2,"b":3}}'
```

From the host (not Docker network), use `http://localhost:8100` as the endpoint.

## Security notes

- Auth tokens encrypted at rest; never returned in API views
- Stdio refused unless basename is on `MCP_STDIO_ALLOWLIST`
- Non-local HTTP endpoints must be https in production
- Invocation audit stores redacted argument metadata only
- Tools marked `requires_approval` return 403 until harness approval (Phase 3)

## Next (Phase 3)

Wire harness tool ACLs into `AgentExecutor`, approval pause/resume, budget counters, and emit network events for tool calls.
