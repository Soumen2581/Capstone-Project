# Agent Mesh UX rebuild plan

## Product direction

Agent Mesh should feel like a collaborative mission-control surface: the operator gives a task to a purpose-built team, sees who was selected and what they are doing, then receives one coherent result. The existing navy, periwinkle, and mint visual system remains the product foundation.

The rebuild is intentionally phased so each release is usable, testable, and reversible.

## Phase 1 — Tasks foundation

Status: implemented and verified on 2026-11-30.

Goals:

- Make Tasks, Runs, Agents, and Settings the primary information architecture.
- Move the workflow builder and agent activity into Developer tools.
- Standardize New task, Recent tasks, Run details, and related language.
- Make the fresh-task composer the focal action.
- Explain the bespoke-team model accurately: up to three specialists plus a synthesizer.
- Show one honest, indeterminate Creating your team state while the synchronous endpoint is running.
- Reveal actual agents, statuses, duration, and cost only after the backend returns them.
- Improve keyboard, screen-reader, collapsed-navigation, and mobile behavior.

Exit checks:

- Fresh tasks always use the generative endpoint.
- No bespoke-team toggle or irrelevant fixed-roster controls appear for a fresh task.
- No named agents, percentages, or staged progress are invented while the request is pending.
- The submitted brief remains visible and duplicate submission/navigation is blocked during the request.
- Existing Build, Messages, and run-control capabilities remain reachable.
- Typecheck, lint, production build, and targeted browser tests pass.

Validation completed:

- Frontend typecheck, lint, and production build.
- Five Tasks-shell browser checks covering navigation, logout, completed runs, the delayed team-creation state, mobile Escape/focus return, and horizontal overflow.
- Backend lint and type checking.
- Generative-team unit coverage for explicit generated-team provenance; database-backed cases remain conditional on the local test PostgreSQL service.

## Phase 2 — Durable live orchestration

Status: implemented and verified on 2026-12-01.

Goals:

- Persist generated team definitions so they survive process boundaries.
- Change generative submission from a synchronous request into a durable background run.
- Return a workflow ID immediately and stream authoritative status updates with SSE.
- Show team design, execution, handoffs, and synthesis from real backend events.
- Support cancellation as soon as a workflow ID exists.

Exit checks:

- Refreshing or reconnecting does not lose a generated team or live run.
- Every live status shown in the UI maps to a persisted backend event.
- Cancellation, provider failure, and stream reconnection are covered by integration tests.

Delivered:

- Generative submission now commits and returns an empty, cancellable workflow shell before team design begins.
- Generated agent definitions, the resolved budget, workflow graph, lifecycle events, and ordered replay cursor are persisted in Postgres.
- Authenticated SSE sends an authoritative snapshot, replays missed events, reconnects from the last cursor, and falls back to polling after bounded failures.
- The Tasks and Runs views show honest design, execution, reconnection, stopping, failure, and completion states from backend data.
- Active workflow IDs live in the URL, so refresh and direct reopening restore the thread and run details.
- Startup recovery requeues pending/running work, respects committed cancellation, and rebuilds generated agents from their saved definitions.

Validation completed:

- Frontend typecheck, lint, and production build.
- Ten browser checks covering task creation, durable team design, cancellation during design, ordered stream reconnection, reload/follow-up, Runs, Developer tools, login, and mobile overflow.
- Backend lint, type checking, one Alembic head, and the complete local test suite: 338 passed; 223 PostgreSQL-backed cases were skipped because the optional local test database was not running.
- New PostgreSQL-backed cases cover shell creation, generated-agent restoration, provider failure replay, effective-budget restoration, startup recovery, migration shape, cancellation, and event ordering; they run when the test database is available.

Deployment boundary:

- Recovery currently assumes one active API runner, matching the existing single-instance Render deployment. Before horizontal scaling, add a database lease or external job queue and disable `RECOVER_INTERRUPTED_WORKFLOWS` on competing API replicas.
- Cancellation is cooperative: an already in-flight provider request finishes or times out before the workflow reaches its final cancelled state.

## Phase 3 — Runs and recovery

Status: deferred at the operator's request on 2026-12-02.

The existing Runs surface remains available, but no additional recovery-center work is in scope for the current release.

Goals:

- Turn Runs into the operational history and recovery center.
- Add useful status filters, search, duration/cost summaries, and recent failures.
- Make retry, skip, cancel, approval, and resume actions easy to find.
- Translate provider responses such as 429 and 503 into clear causes and recovery steps.
- Preserve the original task and offer retry without retyping.

Exit checks:

- Operators can identify and recover a failed run without opening raw developer details.
- Destructive controls require confirmation where appropriate.
- Error, empty, loading, partial, and stale-data states are covered.

## Phase 4 — Providers and workspace settings

Status: implemented and verified on 2026-12-02.

Goals:

- Replace the settings card wall with a compact readiness overview and provider table.
- Separate everyday provider setup from routing policy and advanced model controls.
- Show credential source, last verification, model availability, and actionable health.
- Add clear save/disconnect confirmations and secure-key handling copy.

Exit checks:

- A new operator can connect a provider and run a first task without documentation.
- Provider readiness and failure reasons are understandable at a glance.

Delivered:

- A compact AI-readiness summary shows live providers, model availability, providers needing attention, and the active routing preference.
- Provider connections now use a scan-friendly table with credential source, model count, last verification, actionable health, and row-level feedback.
- Connect, replace, and two-step disconnect controls stay with the provider they affect; server-managed credentials cannot be disconnected from the browser.
- Workspace identity, appearance, cost preference, routing order, blocked models, and agent model pins are separated into everyday and advanced sections.
- Loading, API failure, empty, and mobile states are explicit and preserve existing connections.

Validation completed:

- Frontend typecheck and lint.
- Browser coverage for provider readiness, credential-source behavior, disconnect confirmation, API error recovery, and 390-pixel horizontal overflow.
- Desktop visual review in the running application.

## Phase 5 — Agents and developer tools

Status: implemented and verified on 2026-12-02.

Goals:

- Build a searchable, filterable agent roster with a keyboard-accessible details drawer.
- Make capabilities, model bindings, current work, and artifacts easier to scan.
- Consolidate the workflow builder and raw agent messages under Developer tools.
- Keep implementation detail out of the primary task journey.

Exit checks:

- Agent details work with keyboard and screen readers, including focus return.
- Developer surfaces remain powerful without competing with the main task flow.

Delivered:

- The primary Agents view is now a searchable, status-filterable, capability-filterable directory with inline status, current work, model binding, and enable controls.
- Agent details open in a native modal drawer with overview, capabilities, current work, model, artifacts, memory, and operational metadata.
- The drawer supports Escape, modal focus containment, backdrop close, accessible labelling, and focus return to the triggering row.
- Custom agent enrollment moved into a secondary disclosure under Developer tools; the workflow builder remains the main developer surface.
- Raw message and JSON-oriented detail were removed from the primary agent journey.

Validation completed:

- Browser coverage for directory search and filters, drawer semantics, Escape, focus return, and developer-tool enrollment placement.
- Existing office smoke coverage and the mocked Sprint 2 developer-surface checks remain green.
- Desktop visual review in the running application.

## Phase 6 — Product hardening and polish

Status: implemented and verified on 2026-12-03.

Goals:

- Complete responsive layouts at 1440, 1024, 720, 480, and 390 pixel widths.
- Verify both light and dark themes, contrast, focus, reduced motion, and long-content behavior.
- Add performance telemetry and reduce unnecessary polling/render work.
- Refresh product screenshots and user-facing documentation.

Exit checks:

- Core journeys meet accessibility and responsive acceptance tests.
- Screenshots and docs match the shipped interface.
- Performance budgets and regression checks run in CI.

Delivered:

- A deterministic Playwright gate covers serious/critical axe findings, light and dark themes, required widths, long multilingual content, reduced motion, and browser resource/DOM/request budgets.
- Product screenshot capture uses the existing Playwright runtime, repository-relative paths, deterministic demo data, and current Tasks, Agents, and Settings terminology.
- CI runs Phase 6 checks explicitly and retains an HTML Playwright report for every run.
- Workspace polling now pauses when the tab is hidden, avoids overlapping requests, and only runs on surfaces that use live office presence.
- Landing-page reveals and network motion no longer ship GSAP or Framer Motion; CSS, SVG, and Intersection Observer provide the same progressive experience, pause off-screen work, and stop automatic changes within five seconds.
- Core Web Vitals are sampled and collected through a small, stream-bounded, log-capped endpoint that excludes URLs, task content, authentication data, and element details.
- Keyboard workflow reordering, menu focus return, safe-area spacing, touch targets, long-identifier wrapping, and reduced-motion behavior were hardened.
- Stored light mode now survives hydration correctly instead of being overwritten by the server-side dark default.
- Current dark and light documentation captures and the product-site workspace tour were regenerated from the final production build.
- Automated viewport checks do not replace the pending physical iPhone, Android, and tablet touch pass.

Validation completed:

- Eleven Phase 6 browser checks pass locally in Chromium, including the web-vitals route contract.
- Seventeen existing workspace browser checks pass across Tasks, durable live updates, cancellation, provider settings, the agent directory, Developer tools, Runs, login, and mobile navigation.
- Frontend type checking, linting, and the Next.js 16.5.0 production build pass.
- The production bundle contains neither GSAP nor Framer Motion, and the dependency audit reports zero known vulnerabilities.
- Screenshot-script syntax, CI YAML, and repository whitespace checks pass.

Remaining release evidence:

- Complete the physical iPhone, Android, and tablet touch pass.
- Smoke-test Google OAuth, Supabase, and one live provider run against the final Render URLs after deployment.

## Architectural dependency

Resolved in Phase 2: `POST /api/v1/tasks/generative` now returns a durable workflow ID before team design or execution. The primary UI can therefore render only authoritative stages and reconnect without inferring progress from elapsed time.
