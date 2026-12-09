# MCP + Agent Harness + LangChain + LangSmith — Phase 0 Audit

**Date:** 2026-12-08 (America/New_York)  
**Base commit audited:** `043c4e9` (`origin/master` — includes PR #9)  
**Personal repo:** https://github.com/Soumen2581/Capstone-Project  
**Course remote (read-only):** https://github.com/htmw/F2026-T2-Phoenix  
**Status:** Audit complete. Implementation delivered on `feature/mcp-agent-harness-langsmith` (Phases 0–7). See [README.md](README.md).

---

## Working-tree safety note (pre-branch)

At audit start, local `master` was **behind** `origin/master` by PR #9. Fast-forwarded safely to `043c4e9`.

**Uncommitted / untracked (preserved, not deleted):**

| Path | Note |
|------|------|
| `MISSING_SUBMISSION_FILES 2.md` | macOS duplicate junk |
| `docs/ARCHITECTURE_COMPARISON 2.md` | duplicate |
| `docs/AUDIT_CHECKLIST_SPRINT0-2 2.md` | duplicate |
| `frontend/components/marketing/SectionAmbient 2.tsx` | duplicate |
| `frontend/e2e/auth 2.ts` | duplicate |
| `frontend/public/brand/agent-mesh-logo-wiki 2.png` | duplicate |

No stash entries. No force-push / reset / branch deletes performed.

**Remote branch not previously on local tip:** `origin/sutej12/agent-mesh-upgrades` (merged via PR #9).

---

## 1. Existing architecture

**Style:** Modular monolith (ADR 0002). Next.js frontend + FastAPI backend + PostgreSQL (source of truth) + Redis (ephemeral queues / rate limits / cache). Optional Prometheus + Grafana under compose profile `observability`.

| Layer | Location | Role |
|-------|----------|------|
| HTTP API | `backend/app/api/` | Routers, middleware, DI — no business logic |
| Config / logging / identity | `backend/app/core/` | Settings, structlog, JWT/session, Supabase auth (PR #9) |
| Domain vocabulary | `backend/app/domain/enums.py` | Capabilities, statuses, error taxonomy |
| Schemas | `backend/app/schemas/` | Pydantic contracts |
| ORM | `backend/app/models/` | Workflows, nodes, edges, executions, users, providers, network |
| Agents | `backend/app/agents/` | Builtin definitions, registry, enrollment, seed |
| Providers | `backend/app/providers/` | `LLMProvider` + OpenAI-compatible + Anthropic + Fake |
| Orchestration | `backend/app/orchestration/` | Capability analysis, selection, planner, team designer |
| DAG engine | `backend/app/workflows/` | Engine, conditions, synthesis |
| Services | `backend/app/services/` | Executor, runner, repository, routing policy, hive, collaboration |
| Messaging | `backend/app/messaging/` | Bus + decision / event store |
| Frontend office | `frontend/app/office/page.tsx` | Tasks / Runs / Agents / Billing / Settings + advanced Build & Activity |
| Compose | `docker-compose.yml` | postgres `:5432`, redis `:6379`, backend `:8000`, frontend `:3000` |

**Auth (current):** Operator header + JWT session cookie/token; email/password register/login; Google ID token path; **Supabase auth** added in PR #9 (`supabase_auth.py`, frontend `lib/supabase/*`, `/auth/callback`).

**Deploy:** Local Docker; Render blueprint (`render.yaml`); ops notes in `docs/operations/render.md`.

---

## 2. Existing features

- Capability-based specialist selection and DAG planning (`POST /api/v1/tasks`)
- Parallel / sequential / conditional DAG execution with skip-as-success
- Retries with classified errors; cancel / resume; node approval gates
- Continuous Command/Tasks chat with thread history and synthesis
- Manual **Workflow builder** (Build / Developer tools) with preview + run
- **Runs** tab with DAG visualization + SSE event stream (`/workflows/{id}/events`)
- Agent roster, enrollment, generative teams (durable generated agents — u15)
- Provider Settings connections (encrypted at rest), routing policy, Free Only
- Usage & billing UI (`UsageBillingPanel`) + cost summaries
- Effective workflow budget (u16); ordered network/workflow events (u17)
- Execution `model_calls` JSONB provenance for fallback routing (u18)
- Marketing site with auth-aware CTAs (Open workspace vs Sign up)
- CI: ruff/mypy/pytest, frontend lint/typecheck/build, Docker build, gitleaks, Playwright smoke (+ phase e2e)

---

## 3. Contributor and commit summary

Approximate `git shortlog -sn --all` (personal + history):

| Author | Commits (approx) | Focus |
|--------|------------------|--------|
| Soumen Nageshkar | ~474 | Core platform, Sprint 2–3, auth/signup, docs/wiki, CI, personal master |
| Sutej12 | ~31 | Workflow events streaming, billing/UX rebuild, Supabase, synthesis quality, PR #9 |
| Dhwani Dobariya | ~12 | Product-site auth CTAs, sidebar collapse / theme placement (PR #7/#8) |
| AniRath020697 / Aniruddha Rath | ~7 | Earlier collaborative contributions |
| Gurjot Singh | ~6 | Earlier collaborative contributions |
| Puneet Tulsiani | ~3 | Earlier collaborative contributions |
| jadhavom37 | ~3 | Earlier collaborative contributions |

**Important:** Do not treat “current branch only” as the full product. Course remote and older personal branches (`sprint-2-implementation`, `sprint-3-us09-us11`, `Frontend`, `product-site`, `sutej12/agent-mesh-upgrades`) carried work that is now largely on `master` via merges.

---

## 4. Merged PR summary (GitHub)

| PR | Title | Author | Merged | Notes |
|----|-------|--------|--------|-------|
| #1 | Sprint 2: DAG builder, data analyst, login, tests | Soumen2581 | 2026-11-04 | Core DAG UI + tests |
| #2 | Fix Sprint 2 Build-tab e2e | Soumen2581 | 2026-11-04 | CI stability |
| #3–#6 | Sprint 3 us09 us11 | Soumen2581 | 2026-11-21 | Iterative Sprint 3 merges |
| #7 | Remove LogIn/SignIn once logged in | DhwaniDobariya | 2026-11-24 | Marketing auth-aware CTAs |
| #8 | Sidebar functioning | DhwaniDobariya | 2026-11-24 | Sidebar + theme placement |
| #9 | Agent Mesh workflow, billing, UX upgrades | Sutej12 | 2026-12-08 | **Must preserve** — events SSE, billing, Supabase, u15–u18, UX IA |

`gh` CLI was unauthenticated in this environment; PR list retrieved via Cursor GitHub tools.

**Open issues:** Not enumerated (CLI unauthenticated). No MCP/LangSmith issues assumed present.

---

## 5. Existing DAG execution flow

```
User brief (Tasks / Command or Build)
  → orchestration_service / tasks API
  → capability_analysis (+ optional clarification)
  → selection (registry match) / optional team_designer
  → planner → WorkflowPlan {nodes, edges}
  → workflow_repository persist
  → workflow_runner + workflows/engine
       · dependency-driven batches
       · AgentExecutor per node (provider rank + fallback)
       · conditions / skip / approval / retry / cancel
       · collaboration / hive feedback loops
  → synthesis → final_result
  → network_events (sequenced) streamed to UI via SSE
```

**UI inspection today:**

- `WorkflowProgress` / DAG surface (`data-testid="workflow-dag"`)
- `WorkflowBuilder` for manual agent order
- Runs event stream (`useWorkflowStream`)
- Node approval APIs already exist under runs/workflows

**Harness-adjacent pieces already present (reuse, do not duplicate):**

- `AgentExecutor` + `ExecutionContext` (budget remainder)
- `RetryPolicy` / `AgentLimits` on agent definitions
- `NodeStatus.AWAITING_APPROVAL` / workflow awaiting approval
- `executions.model_calls` for provider provenance
- Decision log / network events for audit trail

---

## 6. Current AI provider architecture

- Catalogue-driven `ProviderRegistry.rank_models` (ADR 0005)
- Shared OpenAI-compatible HTTP adapter; separate Anthropic adapter; Fake for demo
- Env keys + Settings-encrypted connections (`provider_connections`)
- Routing strategies: Auto / One / Mixed; blocked models; Free Only
- Executor fallback on unavailable / timeout / rate-limit only
- **No LangChain, LangGraph, or LangSmith dependencies** in `requirements.txt`
- **No MCP SDK** or tool-discovery layer; agent `tools=` tuples are declarative metadata (e.g. `web_search`), not a live tool runtime

---

## 7. Existing observability

| Mechanism | Status |
|-----------|--------|
| structlog + `X-Request-ID` | Production-ready |
| Prometheus `/metrics` + Grafana dashboards | Compose optional |
| Workflow / network event SSE | PR #9 — durable, sequenced |
| `executions.model_calls` | PR #9 — provider call provenance |
| Web vitals route | Frontend |
| LangSmith / OTel distributed traces | **Absent** |
| Offline eval harness | **Absent** (synthesis quality tests exist as unit tests) |

---

## 8. Missing capabilities (vs upgrade goals)

1. MCP server registry, client manager, tool discovery, secure invocation
2. First-class agent execution harness (context assembly, tool ACLs, budgets as policy objects)
3. LangChain model/tool adapters (optional path beside existing providers)
4. LangGraph **only** inside agent execution — **not** a second workflow engine
5. LangSmith optional tracing + evaluation datasets
6. Frontend: MCP management, harness inspector, per-DAG-node tool/trace inspection
7. Local demo MCP server (calculator / docs search / read-only project info)
8. Feature flags / env for MCP + LangSmith without breaking offline Demo Mode

---

## 9. Integration opportunities (preserve existing seams)

| Seam | Hook | Why |
|------|------|-----|
| `AgentExecutor.execute` | Wrap with harness lifecycle + optional LangChain path | Single node execution choke point; engine stays DAG owner |
| `AgentDefinition.tools` / permissions | Map to MCP tool allowlists | Already declarative |
| `ProviderRegistry` | LangChain chat-model adapter behind same selection | Keep fallback + Free Only |
| `network_events` / runs SSE | Emit harness + tool invocation events | UI already streams |
| `executions.model_calls` | Extend or sibling `tool_invocations` table | Provenance pattern exists |
| Approval APIs | Gate sensitive MCP tools | Status enum already supports awaiting approval |
| Settings / Developer nav | New MCP + Observability panels | IA already splits primary vs advanced |
| Compose | Add `mcp-demo` service (stdio or HTTP) | Keep ports; no replace postgres/redis |

---

## 10. Potential breaking changes

| Risk | Mitigation |
|------|------------|
| Competing LangGraph workflow vs existing DAG | LangGraph **never** schedules workflow nodes; DAG engine remains SoT |
| New deps (mcp, langchain*, langsmith) inflate image / CI | Optional extras or guarded imports; Demo Mode without keys |
| Migration collisions (heads) | Single linear Alembic chain after u18; no duplicate files |
| Auth dual-path (JWT vs Supabase) regressions | Extend, don’t remove PR #9 auth |
| Frontend IA rename (Command→Tasks) breaks e2e testids | Keep stable `data-testid`s (`tab-command`, etc.) |
| Exposing MCP secrets to browser | Server-only credentials; redacted API responses |
| Arbitrary MCP stdio commands | Allowlist + admin-only registration; no agent-spawned shells |
| Capability mis-routing (“dependencies” → security audit) | Separate issue; harness won’t fix planner NLP — document demo briefs |

---

## 11. Recommended implementation sequence

1. **Phase 0 (this doc)** — complete  
2. **Phase 1 — Foundation**  
   - Feature flags: `MCP_ENABLED`, `LANGCHAIN_EXECUTOR`, `LANGSMITH_TRACING`  
   - Interfaces under `backend/app/mcp/`, `backend/app/harness/`, `backend/app/observability/`  
   - `.env.example` LangSmith + MCP vars; optional deps file or extras  
3. **Phase 2 — MCP**  
   - Models + Alembic (servers, tools, invocations)  
   - Client manager (stdio + streamable HTTP)  
   - Local demo MCP server + compose wiring  
   - API routes under `/api/v1/mcp/...`  
4. **Phase 3 — Harness**  
   - Context assembly + tool policy around `AgentExecutor`  
   - Lifecycle events into existing statuses / network_events  
   - Approval bridge for sensitive tools; reuse retry/resume  
5. **Phase 4 — LangChain**  
   - Adapter behind flag; MCP tools via current official integration  
   - Pin versions after checking current docs; isolate beta APIs  
6. **Phase 5 — LangSmith**  
   - Optional tracing; correlation IDs = task/workflow/node/agent  
   - Offline eval dataset from existing examples  
7. **Phase 6 — Frontend**  
   - Developer: MCP management; Runs: node inspector; Settings: observability  
8. **Phase 7 — Harden**  
   - E2E with real local MCP + mocked LLM; security review; docs  

**Branch for implementation:** `feature/mcp-agent-harness-langsmith` off `043c4e9`.

---

## Proposed architecture (post-audit summary)

```
Frontend (Office)
  Tasks / Runs(DAG+SSE) / Agents / Billing / Settings
  + Developer: MCP servers, Harness inspector, Trace links
        │
        ▼
FastAPI
  existing routes + /mcp/* + /harness/* + /observability/*
        │
  Orchestration → Planner → WorkflowPlan (UNCHANGED SoT)
        │
  Workflow Engine (UNCHANGED scheduler)
        │
  Agent Harness ──► AgentExecutor ──► ProviderRegistry (existing)
                 └─► optional LangChain adapter
                 └─► MCP Client Manager → allowlisted servers/tools
        │
  Postgres (workflows, executions, mcp_*, tool_invocations)
  Redis (existing)
  LangSmith (optional egress)
```

---

## Files expected to be created (later phases)

- `docs/upgrade/MCP_HARNESS_AUDIT.md` (this file)
- `backend/app/mcp/` (registry, client, security, schemas)
- `backend/app/harness/` (context, policy, lifecycle)
- `backend/app/observability/langsmith.py` (+ eval)
- `backend/app/api/routes/mcp.py`, `harness.py`, `observability.py`
- Alembic migrations after `u18_execution_model_calls`
- `services/mcp-demo/` or `backend/mcp_servers/demo/` local server
- Frontend panels under Settings / Developer / Runs node drawer
- Tests under `backend/tests/test_mcp_*.py`, `test_harness_*.py`, e2e MCP smoke

## Files expected to be modified (later phases)

- `backend/app/services/agent_executor.py` (harness wrap; optional LC path)
- `backend/app/main.py` (router registration)
- `backend/app/core/config.py`, `.env.example`
- `backend/requirements.txt` or `requirements-mcp.txt`
- `docker-compose.yml` (demo MCP service)
- `frontend/components/AppShell.tsx`, `SettingsPanel.tsx`, Runs/DAG components
- `frontend/lib/api.ts`, `lib/types.ts`
- Docs: README / DEVELOPER_SETUP / wiki Home (additive)

## Dependency changes (planned, not yet pinned)

Evaluate and pin after live docs check:

- Official Python MCP SDK
- Compatible LangChain core + MCP integration package (current, not outdated adapters)
- `langsmith` (optional)
- Avoid pulling unused LangGraph workflow stacks if a thin agent loop suffices

## Risks and compatibility concerns

- Preserve PR #9 UX IA and SSE contracts.
- Keep FakeProvider / Demo Mode green in CI without MCP or LangSmith.
- Never log MCP or provider secrets.
- One Alembic head; delete accidental `* 2.py` duplicates before migrate.
- Do not push to `origin` without explicit approval.

---

## Appendix — Key module paths

- Engine: `backend/app/workflows/engine.py`
- Executor: `backend/app/services/agent_executor.py`
- Orchestration: `backend/app/services/orchestration_service.py`
- Planner: `backend/app/orchestration/planner.py`
- Providers: `backend/app/providers/registry.py`
- Runs/SSE: `backend/app/api/routes/runs.py`
- Frontend office: `frontend/app/office/page.tsx`
- DAG UI: `frontend/components/WorkflowProgress.tsx`, `WorkflowBuilder.tsx`
- Stream hook: `frontend/hooks/useWorkflowStream.ts`
- ADRs: `docs/adr/0001`–`0009`
- Audit checklist: `docs/AUDIT_CHECKLIST_SPRINT0-2.md`
- UX plan (Sutej): `docs/UX_REBUILD_PLAN.md`, `PRODUCT.md`, `DESIGN.md`
