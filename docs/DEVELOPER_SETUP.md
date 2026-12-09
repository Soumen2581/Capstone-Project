# Developer Setup Guide

## Supported path (recommended)

```bash
git clone https://github.com/Sutej12/agent-mesh.git
cd agent-mesh
cp .env.example .env
# Fill in the Supabase project, publishable key, and database connection values.
docker compose up --build
```

| URL | Service |
|-----|---------|
| http://localhost:3000 | Frontend |
| http://localhost:3000/office | Operator office |
| http://localhost:8000/docs | OpenAPI (non-production) |
| http://localhost:8000/healthz | Liveness |
| http://localhost:8000/readyz | Readiness (Supabase Postgres + Redis) |

## Quality gates

```bash
make install   # local venv + npm ci (optional if using containers only)
make check     # lint + typecheck + pytest (host)
make e2e-ci    # Demo Mode compose + Playwright
cd frontend && npm run test:e2e -- e2e/phase6.spec.ts  # a11y, themes, widths, long content, budgets
cd frontend && npm run capture:screenshots             # deterministic light/dark product images
```

The automated responsive gate exercises Chromium at 1440, 1024, 720, 480, and 390
CSS pixels. Before a public release, also complete the physical-device checks listed in
[`KNOWN_ISSUES_AND_CARRY_FORWARD.md`](KNOWN_ISSUES_AND_CARRY_FORWARD.md).

Normal `docker compose up` uses Supabase and does not start PostgreSQL locally. The
Playwright/CI overlay retains an isolated PostgreSQL container for hermetic tests:

```bash
docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d postgres
make test-docker
```

## Branches

- `main` — releasable line used by this personal repo
- `develop` — integration branch (created for CS 691 MAIN/DEVELOP organization)
- `feature/mcp-agent-harness-langsmith` — optional MCP / harness / LangChain / LangSmith upgrade (see [`docs/upgrade/README.md`](upgrade/README.md))

Do not push to the course remote `htmw/F2026-T2-Phoenix` from this finalization workflow.

## Optional upgrade flags (MCP / harness / LangSmith)

Defaults keep Demo Mode and CI unchanged. Enable locally only when needed:

| Variable | Default | Notes |
|----------|---------|-------|
| `MCP_ENABLED` | `false` | Registry + `/api/v1/mcp/*` |
| `MCP_STDIO_ALLOWLIST` | empty | Stdio transports refused until set |
| `HARNESS_ENABLED` | `true` | Context / tool ACL around agent attempts |
| `LANGCHAIN_EXECUTOR_ENABLED` | `false` | Needs `pip install -r backend/requirements-mcp.txt` |
| `LANGSMITH_TRACING` | `false` | Needs API key; otherwise no-op |

Compose service `mcp-demo` listens on `:8100` for a local streamable-HTTP MCP server.

## Technical paper

Not part of this repository’s authored content. Owner supplies separately — see [`MISSING_SUBMISSION_FILES.md`](../MISSING_SUBMISSION_FILES.md).
