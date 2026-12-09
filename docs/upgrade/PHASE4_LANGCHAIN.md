# Phase 4 — Optional LangChain adapters

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- `backend/app/langchain_adapter/` — optional imports only; Demo Mode / CI stay lean
  - `availability.py` — `langchain_available()` / `langchain_mcp_available()`
  - `provider_chat.py` — `ProviderBackedChatModel` delegates to existing `LLMProvider`
  - `mcp_tools.py` — MCP descriptors → LangChain `StructuredTool` (no beta required)
  - `runtime.py` — single-attempt LangChain path used by the harness
- Harness wiring: when `LANGCHAIN_EXECUTOR_ENABLED=true`, `HarnessedAgentExecutor._attempt`
  tries the LangChain path first and falls back to `AgentExecutor._attempt` if packages
  are missing
- Beta `langchain.mcp` kept isolated behind `try_langchain_mcp_session_tools`
- Tests: `backend/tests/test_langchain_adapter.py` (LC-specific cases skip when absent)

## Behaviour

1. DAG engine still schedules nodes; providers still rank / fall back.
2. LangChain is an **attempt adapter**, not a workflow engine replacement.
3. Flag off (default) → identical to Phase 3 harness behaviour.
4. Flag on + packages missing → silent fallback to the normal provider generate path.
5. Flag on + `pip install -r requirements-mcp.txt` → generate goes through the
   provider-backed ChatModel, then the same output validation as before.

## Enable locally

```bash
cd backend
pip install -r requirements-mcp.txt
# .env
LANGCHAIN_EXECUTOR_ENABLED=true
HARNESS_ENABLED=true
```

## Explicit non-goals this phase

- No LangGraph / DAG rewrite
- No mandatory LangChain dependency in the default image
- No frontend changes (Phase 6)
- No LangSmith tracing activation (Phase 5)

## Next (Phase 5)

LangSmith tracing shim behind `LANGSMITH_TRACING` + API key; wrap attempt spans without
changing execution semantics.
