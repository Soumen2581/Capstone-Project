# Phase 3 — Agent execution harness

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- `HarnessedAgentExecutor` wraps `AgentExecutor` when `HARNESS_ENABLED=true` (default)
- Context assembly + tool policy attached per attempt
- Snapshot store for inspector APIs (`/api/v1/harness/executions`)
- Policy APIs: `/api/v1/harness/policies/{agent_id}`, `/agents/{id}/tools`
- MCP invoke with `agent_id` goes through harness ACL + approval gate
- Network events: `harness_initialized`, `harness_completed`, `tool_invoked`,
  `tool_denied`, `tool_approval_required`
- Factory / DI wire harness into DAG engine without replacing the scheduler
- Tests: `backend/tests/test_harness.py`

## Behaviour

1. DAG engine still decides *which* node runs and *when*.
2. Harness decides *how* the agent attempt is bounded (context, tools, budgets notes).
3. Sensitive MCP tools (`requires_approval`) return 403 until approved (existing
   workflow approval UI remains the human-in-the-loop surface for node gates).
4. Tool call counts are tracked on harness snapshots; excess calls are denied.

## Next (Phase 4)

Optional LangChain adapter behind `LANGCHAIN_EXECUTOR_ENABLED`, MCP tool adapters,
preserve provider fallback.
