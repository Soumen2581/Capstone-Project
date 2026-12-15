# Historical upstream sync report

Final submission repository: `htmw/F2026-T2-Phoenix`

This report records the pre-submission Sprint 2 comparison. The final Sprint 3 submission is consolidated in the professor repository above.

Date: 2026-11-03  
Branch: `sprint-2-implementation`

## Historical remotes

| Remote | URL | Policy |
|--------|-----|--------|
| final | https://github.com/htmw/F2026-T2-Phoenix.git | Canonical final submission |

The original working and course remotes were compared before the final submission was consolidated.

## Comparison summary

Shallow compare of backend/frontend trees (2026-11-03):

- The working snapshot already contained the Sprint 2 orchestration stack (DAG engine, retries, workflows, Google auth).
- The course snapshot added Render deploy helpers (`render.yaml`, `backend/start.sh`, `docs/operations/render.md`) and Dockerfile/config tweaks for hosted deploy.
- No bulk merge was performed: histories diverged after Sprint 1 and a blind merge would risk overwriting personal work.

## Integrated into Sprint 2 work

- None of the Render-only files were copied in this pass (deploy is Sprint 3–adjacent; keep local Docker Compose as the default).

## Useful upstream items not yet ported

| Item | Why deferred |
|------|----------------|
| `render.yaml` / `start.sh` | Hosted deploy; document in Sprint 3 readiness |
| Course wiki formatting | Deferred during Sprint 2; consolidated for the final submission |

## Conflicts / decisions

- Prefer personal agent registry + planner semantics over any course rename that would break tests.
- Prefer personal Google auth + operator header demo path over inventing password auth without secrets infrastructure.

## Remaining sync work

1. Optionally port Render blueprint after Sprint 2 acceptance.
2. When uploading Sprint 2 evidence to the course repo, rewrite wiki links to `htmw/F2026-T2-Phoenix` (same process as Sprint 1).
