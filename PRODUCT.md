# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Agent Mesh is built for a signed-in operator who configures AI providers, gives a brief to a purpose-built agent team, watches the work, and receives one finished result. The current interface and deployment are optimized for one operator and one active API runner. Multi-user administration remains an open product decision.

## Product Purpose

Agent Mesh coordinates specialist AI agents around a task. It selects or creates a team suited to the brief, persists the workflow, exposes authoritative progress, and combines the agents' work into one coherent deliverable.

## Positioning

The product is an operating surface for a collaborating agent organization rather than a chat that sends the same prompt to several models. Roles, handoffs, persisted events, recovery, provider routing, and synthesis are part of the product mechanism.

## Operating Context

Operators work in four primary areas: Tasks, Runs, Agents, and Settings. Workflow construction and raw agent activity are advanced capabilities grouped under Developer tools. Provider credentials can come from Settings-managed encrypted connections or server environment variables. Supabase provides authentication and Postgres persistence; Render hosts the production services.

## Capabilities and Constraints

- Fresh tasks create a bespoke team of up to three specialists plus a synthesizer.
- Runs and agent events are durable and stream to the browser from persisted backend state.
- Operators can connect, verify, refresh, and disconnect supported AI providers without exposing stored credentials.
- Registered agents have capabilities, runtime presence, model preferences, artifacts, memory, and mail.
- Startup recovery currently assumes one active API runner; horizontal scaling needs a lease or external job queue.
- Provider-request cancellation is cooperative while a request is in flight.

## Brand Commitments

The product name is Agent Mesh. Existing product language emphasizes specialist agents, accountable results, and an understandable workspace rather than technical spectacle. The established interface uses the logo-derived navy, periwinkle, and mint system in both light and dark themes.

## Evidence on Hand

The repository contains the working product, API and browser acceptance tests, provider and agent fixtures, the phased rebuild plan in `docs/UX_REBUILD_PLAN.md`, and local Docker/Render deployment definitions. No customer testimonials, external benchmarks, or pricing claims are available and none should be fabricated.

## Product Principles

- Show authoritative system state instead of invented progress.
- Keep the primary task journey simple; move implementation detail into Developer tools.
- Make readiness, failure, and recovery understandable without requiring logs.
- Protect credentials and explain where configuration is managed.
- Preserve keyboard, screen-reader, responsive, and reduced-motion behavior.

## Accessibility & Inclusion

Primary product journeys must remain keyboard operable, provide visible focus, return focus after overlays close, expose status changes to assistive technology, and work without horizontal overflow on mobile layouts.
