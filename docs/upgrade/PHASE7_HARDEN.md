# Phase 7 — Harden + docs rollup

Branch: `feature/mcp-agent-harness-langsmith`

## Delivered

- Integration coverage: `backend/tests/test_upgrade_hardening.py`
  - Real local demo MCP (ASGI) calculator tool
  - FakeProvider harness attempt + snapshot
  - LangSmith local span (no network)
  - Harness ACL deny before registry invoke
  - Harness allow path with stubbed registry
- Security hardening in `app/mcp/security.py`
  - Reject URL-embedded credentials
  - Block cloud metadata hosts
  - Nested secret key names recorded under `redacted_keys` (values never stored)
- Docs rollup: [README.md](README.md) phase index + enable notes
- Developer setup pointer for upgrade flags

## Security review checklist

| Control | Status |
|---------|--------|
| MCP disabled by default (`MCP_ENABLED=false`) | OK |
| Stdio refused until allowlist configured | OK |
| Non-local HTTP MCP requires HTTPS | OK |
| Metadata / link-local hosts blocked | OK |
| Endpoint credentials in URL rejected | OK |
| Tool invoke arguments redacted for audit | OK |
| Sensitive MCP tools require harness approval | OK |
| LangSmith no-op without flag + key | OK |
| Optional deps not in default image | OK (`requirements-mcp.txt`) |
| Secrets never returned by MCP demo `project_info` | OK |

## Explicit non-goals

- No push to `origin` / course remote from this phase
- No live LangSmith or paid LLM calls in CI
- No LangGraph rewrite of the DAG

## Upgrade complete

Phases 0–7 are implemented on this branch. Remaining operator work: review PR, run
compose with `mcp-demo` if desired, and push only after explicit approval.
