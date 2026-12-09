# Phase 6 — Frontend inspector surfaces

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- **Developer tools** (`tab=build`): `McpServersPanel`
  - List / register streamable HTTP MCP servers
  - Connect & discover tools
  - Clear banner when `MCP_ENABLED` is false (503)
- **Runs** (`WorkflowProgress` advanced details): `HarnessNodeInspector`
  - Loads `/api/v1/harness/executions?task_id=&node_key=`
  - Shows harness state, tool budget, allowed tools, context summary
- **Settings**: `ObservabilityPanel`
  - LangSmith flag / key / SDK status
  - Recent local spans
  - Project deep link when tracing is active
- Client types + API helpers in `frontend/lib/types.ts` and `frontend/lib/api.ts`

## Behaviour

1. MCP panel is read-only safe when MCP is disabled — no fake servers invented.
2. Harness inspector is opt-in via the existing “Advanced details” toggle on Runs.
3. Observability panel never requires a browser-side LangSmith key; status comes from the API.

## Next (Phase 7)

Harden: E2E with local MCP + FakeProvider, security pass, docs rollup.
