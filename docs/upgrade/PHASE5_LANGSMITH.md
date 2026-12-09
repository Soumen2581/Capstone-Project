# Phase 5 — LangSmith tracing

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- Expanded `backend/app/observability/langsmith.py`
  - No-op tracer when `LANGSMITH_TRACING` is off or API key missing
  - Configured tracer: local span ring buffer + optional `langsmith.Client` egress
  - Sets LangSmith / LangChain env vars for auto-tracing when the LC path is used
- Harness wraps each agent attempt in `harness.agent_attempt` span (correlation:
  task / node / agent / run key)
- Offline eval dataset from builtin agents: `observability/eval_dataset.py`
- REST:
  - `GET /api/v1/observability/langsmith`
  - `GET /api/v1/observability/langsmith/spans`
  - `GET /api/v1/observability/eval-dataset`
- Lifespan registers the active tracer on app start
- Tests: `backend/tests/test_langsmith.py` (no live LangSmith network required)

## Behaviour

1. Tracing never changes DAG scheduling or provider ranking.
2. Missing `langsmith` SDK → local spans only (still inspectable via API).
3. Present SDK + valid key → `create_run` / `update_run` best-effort; failures are logged.
4. Demo Mode / CI stay green with defaults (`LANGSMITH_TRACING=false`).

## Enable locally

```bash
cd backend
pip install -r requirements-mcp.txt   # includes langsmith
# .env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=agent-office-local
```

## Next (Phase 6)

Frontend: Developer MCP management, Runs node/harness inspector, Settings observability
status + trace links.
