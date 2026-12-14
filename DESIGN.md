# Agent Mesh interface system

This document records the interface system currently shipped in the Agent Mesh web app. The source of truth for tokens and component styles is `frontend/app/globals.css`; the component source remains authoritative for behavior.

## Visual thesis

Agent Mesh is an operational workspace for coordinating specialist AI agents. It should feel calm, precise, and accountable: dense enough to compare live system state, but never like a raw administration console. The visual system comes from the product mark—navy for the working environment, periwinkle for action and focus, and mint for healthy state.

Primary product areas are Tasks, Runs, Agents, and Settings. Workflow construction, custom enrollment, and raw agent activity are intentionally secondary under Developer tools.

## Foundations

### Color

Use semantic variables rather than hard-coded component colors.

| Role | Dark theme | Light theme | Token |
| --- | --- | --- | --- |
| Page background | `#0a0c1c` | `#f4f5fa` | `--bg` |
| Elevated background | `#12162c` | `#ffffff` | `--bg-elevated` |
| Surface | `#151936` | `#ffffff` | `--surface` |
| Secondary surface | `#1a1f42` | `#eef0f7` | `--surface-2` |
| Stronger surface | `#22284f` | `#e4e7f2` | `--surface-3` |
| Primary text | `#f4f5fb` | `#101431` | `--text` |
| Supporting text | `#d0d4e8` | `#343a58` | `--text-muted` |
| Metadata | `#aeb4cf` | `#5c6484` | `--text-dim` |
| Primary action | `#5b7cfa` | `#3b62db` | `--accent` |
| Brand secondary | `#32dca0` | `#1f5c4c` | `--accent-2` |
| Healthy | `#32dca0` | `#176b3a` | `--ok` |
| Attention | `#e0b34a` | `#8a5a0a` | `--warn` |
| Error/destructive | `#e07a70` | `#9b1c1c` | `--err` |
| Informational | `#788cfa` | `#1f4f86` | `--info` |

Borders use translucent theme-aware `--border` and `--border-strong`. Use `color-mix()` with semantic tokens for quiet backgrounds and outlines; do not introduce unrelated status colors.

### Typography

- Body and controls: DM Sans through `--font`.
- Headings and high-level labels: Instrument Sans through `--font-display`.
- IDs, timestamps, technical metadata, and compact numeric detail: `--font-mono`.
- Base body: `15.5px / 1.5`.
- Prefer modest weight and tight letter spacing over oversized headings. Workspace panel titles are currently `0.95rem`; metadata is `0.8rem`.
- Use sentence case for headings, labels, buttons, filters, and status explanations.

### Spacing, shape, and motion

The spacing scale is `4, 8, 12, 16, 24, 32, 48, 72px` (`--space-1` through `--space-8`). Default panel padding is `16px`; major dialog sections use `24px`.

- Standard radius: `10px` (`--radius`).
- Controls and compact containers: `7px` (`--radius-sm`).
- Pills and the theme switch may use a full capsule radius.
- Default transition: `160ms ease` (`--transition`).
- Shadows stay restrained and theme-aware through `--shadow`.
- Motion must be disabled or reduced under `prefers-reduced-motion: reduce`.

## Application structure

The desktop shell uses a `232px` fixed sidebar, collapsible to `72px`, and a flexible main region. The top bar remains sticky and contains the active area name, theme switch, product link, contextual New task action, and logout.

The primary navigation order is:

1. Tasks
2. Runs
3. Agents
4. Settings

Developer tools is visually separated at the bottom of navigation and contains Workflow builder and Agent activity. Do not promote schema editing, raw messages, or registry payloads into the primary task journey.

At `960px` and below, the desktop sidebar becomes a menu-triggered mobile navigation surface. At `720px` and below, controls should meet a `44px` touch target where practical and multi-column operational views stack. At `480px` and below, main padding tightens to `8px` and nonessential top-bar copy may be hidden. No core view may require horizontal page scrolling at `390px`.

## Core component vocabulary

### Panels

`.panel` is the standard elevated container: `--bg-elevated`, a single subtle border, `--radius`, and `--shadow`. Panels group one operational question. Avoid nested panels when a divider, row, or disclosure communicates hierarchy more clearly.

### Buttons

- `.px-btn`: neutral bordered action.
- `.px-btn.primary`: the single emphasized action in a local decision area.
- `.px-btn.ghost`: quiet utility action.
- `.px-btn.danger`: destructive action; pair consequential removal with an inline confirmation step.
- Disabled buttons must remain visibly disabled and noninteractive; in-progress actions use clear text such as “Saving…” and `aria-busy`.

### Fields

Fields use a visible label, a secondary surface, one-pixel border, and the compact radius. Placeholder text never replaces the label. Focus uses the shared two-pixel accent outline and focused fields also shift their border to `--accent`.

### Status and metadata

- `.pill`: compact state label; combine with `.ok`, `.warn`, `.err`, or `.info`.
- `.chip`: capability or categorical value, not a primary action.
- `.meta`: IDs, timestamps, model identifiers, costs, and other secondary operational data.
- Status must never rely on color alone; always include readable state text.

### Empty, loading, and error states

Every data surface must distinguish loading, empty, unavailable, partial, and ready states. Keep prior saved data when a refresh fails. Error copy should state what is unavailable and the next useful action; never expose raw transport text such as “Failed to fetch.” Use an inline retry when retrying is safe.

## Settings and providers

Settings is a readiness console, not a card catalogue.

1. Lead with the four-part AI readiness strip: live providers, available models, needs attention, and routing preference.
2. Present providers in one comparable table on desktop. Each row includes identity, health, credential source, model availability, last verification, and one contextual action.
3. Expand connect, repair, manage, and confirmation controls directly below the affected provider. Do not move the operator into an unrelated modal.
4. Never return or render stored credentials. Show only credential source and a safe key hint supplied by the API.
5. Environment-managed providers are labelled “Managed on server” and cannot be disconnected in the browser.
6. Disconnecting a UI-managed provider requires a second inline confirmation; connect, verify, refresh, and disconnect feedback belongs to that provider row.
7. Keep workspace identity, theme, and cost preference visible. Routing priority, blocked models, and model pins remain collapsed under Advanced routing and model controls.

At `720px`, the provider table becomes bordered provider blocks with generated field labels. Readiness becomes two columns at `800px` and one column at `480px`.

## Agents

Agents is one searchable operational directory, not a registry dump plus a separate roster.

1. Search covers name, ID, description, capability, provider, and preferred model.
2. Filters cover enabled/runtime state and capability; always show the filtered and total counts.
3. Each desktop row exposes identity, capabilities, current work, model assignment, enabled state, and one View details action.
4. Disabled agents remain discoverable and clearly labelled.
5. Model changes and enabled-state changes happen inline and must update the row immediately after the server confirms them.
6. Custom agent enrollment belongs beneath Workflow builder in a secondary Developer tools disclosure.

View details opens a native modal dialog anchored to the right on larger screens and full width on small screens. It groups overview, capabilities, current work, model assignment, artifacts, memory, and optional operational details. The dialog must:

- have an accessible name and description;
- trap focus through native modal behavior;
- put initial focus on Close;
- close with Escape or backdrop interaction;
- return focus to the exact trigger that opened it;
- clear records from the previous agent before loading a newly selected agent.

## Interaction and accessibility rules

- Keep the skip link as the first workspace navigation affordance.
- All interactive elements need visible `:focus-visible` treatment.
- Icon-only controls require accessible labels and tooltips where their purpose is not obvious.
- Use real buttons, links, form controls, tables, lists, `details`, and `dialog` before custom role simulations.
- Announce changing result counts and action feedback with appropriate live/status semantics.
- Preserve focus when navigation, dialogs, and disclosures close.
- Do not blur text or place essential copy at reduced opacity.
- Touch layouts should not depend on hover.
- Respect reduced-motion preferences for scrolling, loading effects, and dialog transitions.

## Content vocabulary

Use the product’s operator-facing terms consistently:

- **Task**: the outcome brief submitted by the operator.
- **Run**: one persisted execution of a task.
- **Agent** or **specialist**: a member of the working roster.
- **Bespoke team**: up to three specialists plus a synthesizer created for a fresh task.
- **Provider**: an AI model service such as OpenAI or Google.
- **Model assignment**: an agent’s pinned model or automatic routing.
- **Developer tools**: advanced workflow construction, custom agent enrollment, and agent activity.

Prefer plain recovery language: “Couldn’t reach the Agent Mesh API” and “Try again.” Avoid internal endpoint names, stack traces, raw JSON, and opaque provider codes in primary flows.

## Implementation guardrails

- Reuse the tokens and component classes in `frontend/app/globals.css` before adding variants.
- Keep light and dark themes functionally equivalent.
- Extend Settings and Agents through their existing readiness/table and directory/dialog forms; do not reintroduce equal-weight card walls.
- Verify changed core journeys with keyboard navigation, mobile overflow checks, reduced motion, loading/error/empty states, type checking, lint, and a production build.
- The current deployment is documented as a single-operator workspace. Provider credentials, routing, and agent administration must not be presented as user-isolated until backend tenant ownership exists.
