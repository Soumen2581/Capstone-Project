# Known Issues and Carry-Forward

Last updated: 2026-12-03 (America/New_York)

## In scope but incomplete / fragile

| Item | Status | Notes |
|------|--------|-------|
| Workflow Builder e2e | PASS | Playwright covers the Developer tools builder and custom agent enrollment placement in Demo Mode CI. |
| Google OAuth in local demos | PARTIAL | Production uses Supabase Google authentication; local development can use the development-only workspace access path. |
| Live paid provider runs in CI | intentionally skipped | CI supplies no provider keys; use Demo Mode / fakes. |
| Dedicated Sprint 2 planning/retro YouTube vs demo | PASS | Verified IDs: presentation `QPmhcV6kkbc`, demo `73D30fI-xio`, planning `xgsjFYFc9og`, retro `twiKLbI92vU`. |
| Real-device responsive verification | PENDING | Automated Chromium covers the required widths; physical iPhone, Android, and tablet touch checks remain manual release evidence. |
| Multi-user administration | DEFERRED | Provider, routing, and agent administration currently assume one shared operator workspace. |

## Explicitly deferred

- Runs and recovery-center expansion (Phase 3) is deferred by product decision.
- CS 691 **technical paper** content (owner will provide).
- Rewriting Git history or pushing to the course remote.

## Branch workflow

- Personal remotes use `main` (primary) and `develop` (integration).
- Prefer opening PRs into `develop`, then merging to `main` for releasable snapshots.
