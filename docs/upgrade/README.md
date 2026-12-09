# MCP + Agent Harness + LangChain + LangSmith upgrade

Personal-repo upgrade on branch `feature/mcp-agent-harness-langsmith`.  
Course remote (`htmw/F2026-T2-Phoenix`) stays read-only — do not push there.

## Phase index

| Phase | Doc | Status |
|-------|-----|--------|
| 0 Audit | [MCP_HARNESS_AUDIT.md](MCP_HARNESS_AUDIT.md) | Done |
| 1 Foundation | [PHASE1_FOUNDATION.md](PHASE1_FOUNDATION.md) | Done |
| 2 MCP | [PHASE2_MCP.md](PHASE2_MCP.md) | Done |
| 3 Harness | [PHASE3_HARNESS.md](PHASE3_HARNESS.md) | Done |
| 4 LangChain | [PHASE4_LANGCHAIN.md](PHASE4_LANGCHAIN.md) | Done |
| 5 LangSmith | [PHASE5_LANGSMITH.md](PHASE5_LANGSMITH.md) | Done |
| 6 Frontend | [PHASE6_FRONTEND.md](PHASE6_FRONTEND.md) | Done |
| 7 Harden | [PHASE7_HARDEN.md](PHASE7_HARDEN.md) | Done |

## Quick enable (local)

```bash
# backend/.env (or root .env consumed by compose)
MCP_ENABLED=true
MCP_STDIO_ALLOWLIST=python
HARNESS_ENABLED=true
LANGCHAIN_EXECUTOR_ENABLED=false   # optional; needs requirements-mcp.txt
LANGSMITH_TRACING=false            # set true + LANGSMITH_API_KEY to emit traces

# optional packages (Demo Mode / CI stay lean without these)
cd backend && pip install -r requirements-mcp.txt

# demo MCP server (compose service mcp-demo on :8100)
docker compose up mcp-demo
```

## Invariants

1. Workflow DAG engine remains the only scheduler.
2. `ProviderRegistry` + FakeProvider Demo Mode stay green without MCP/LangSmith.
3. Never log MCP/provider secrets (`redact_arguments`).
4. Stdio MCP requires `MCP_STDIO_ALLOWLIST`; remote HTTP MCP requires HTTPS.
5. Do not push this branch without explicit approval.

## Tests

```bash
cd backend
.venv/bin/python -m pytest \
  tests/test_upgrade_foundation.py \
  tests/test_mcp_http.py \
  tests/test_harness.py \
  tests/test_langchain_adapter.py \
  tests/test_langsmith.py \
  tests/test_upgrade_hardening.py \
  -q --no-cov
```
