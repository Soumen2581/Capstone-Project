import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";

import { grantWorkspaceAccess } from "./auth";

type Theme = "light" | "dark";

const VIEWPORTS = [1440, 1024, 720, 480, 390] as const;
// CI e2e boots the office against Dockerfile.dev (`next dev`), so decoded
// transfer is unminified. Master already measured ~7.4MB here; keep headroom
// for small inspector panels without pretending this is a production budget.
const PERFORMANCE_BUDGETS = {
  domNodes: 1_100,
  requests: 50,
  resources: 50,
  decodedBytes: 8 * 1024 * 1024,
  scriptBytes: 3 * 1024 * 1024,
} as const;

const LONG_AGENT_NAME =
  "Research & Market Intelligence Specialist — الشرق الأوسط / 日本市場 / 🚀";
const LONG_DESCRIPTION =
  "Synthesizes evidence across regulated markets, multilingual sources, pricing constraints, and unusually long stakeholder requirements without hiding operational context.";
const LONG_CAPABILITY =
  "research.market_landscape_with_localized_regulatory_and_competitive_analysis";
const LONG_PROVIDER_ID =
  "enterprise_multilingual_provider_with_an_unusually_long_unbroken_identifier_1234567890";

const model = {
  id: "openai:gpt-4o-mini",
  provider: "openai",
  traits: ["fast", "structured_output"],
  context_tokens: 32_000,
  max_output_tokens: 4_096,
  input_cost_per_million: 0.15,
  output_cost_per_million: 0.6,
  demo: false,
  verified: true,
};

const agent = {
  id: "research-agent",
  name: LONG_AGENT_NAME,
  description: LONG_DESCRIPTION,
  capabilities: [LONG_CAPABILITY, "task.general"],
  tools: ["web_search"],
  model_strategy: "fixed",
  preferred_provider: "openai",
  preferred_model: model.id,
  enabled: true,
  status: "active",
  version: "1.0.0",
};

const providers = [
  {
    name: "openai",
    label: "OpenAI / ChatGPT — workspace-managed production connection",
    configured: true,
    demo: false,
    connection_status: "connected",
    credential_source: "connection",
    key_hint: "sk-…1234",
    last_verified_at: "2026-12-03T12:00:00Z",
    last_error: null,
    discovered_models: ["gpt-4o-mini"],
    models: [model],
  },
  {
    name: LONG_PROVIDER_ID,
    label: LONG_PROVIDER_ID,
    configured: false,
    demo: false,
    connection_status: "disconnected",
    credential_source: "none",
    models: [],
  },
  {
    name: "fake",
    label: "Offline demo",
    configured: true,
    demo: true,
    connection_status: "connected",
    credential_source: "demo",
    models: [],
  },
];

async function json(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

async function mockPhase6Workspace(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;

    if (path === "/api/v1/office") {
      return json(route, {
        agents: [
          {
            agent,
            presence: {
              agent_id: agent.id,
              status: "working",
              current_task:
                "Comparing a very long set of multilingual market, regulatory, and pricing requirements",
              waiting_for: null,
              sending_to: null,
              detail: "Reviewing evidence quality",
            },
            inbox_unread: 12,
          },
        ],
        links: [],
        recent_messages: [],
        recent_events: [],
      });
    }
    if (path === "/api/v1/me/limits") {
      return json(route, {
        operator_id: "operator",
        rate_limit: 100,
        rate_remaining: 91,
        rate_reset_at: 0,
        budget_cap_usd: 10,
        budget_spent_usd: 1.25,
        budget_window_hours: 24,
      });
    }
    if (path === "/api/v1/workflows") return json(route, []);
    if (path === "/api/v1/providers") return json(route, providers);
    if (path === "/api/v1/providers/routing-policy") {
      return json(route, { provider_priority: ["openai"], blocked_models: [] });
    }
    if (path === "/api/v1/agents" && request.method() === "GET") {
      return json(route, [agent]);
    }
    if (path === "/api/v1/capabilities") {
      return json(route, [
        { capability: LONG_CAPABILITY, agent_ids: [agent.id], covered: true },
        { capability: "task.general", agent_ids: [agent.id], covered: true },
      ]);
    }
    if (path.endsWith("/mailbox")) {
      return json(route, { inbox: [], sent: [], archive: [] });
    }
    if (path === "/api/v1/memory" || path === "/api/v1/artifacts") {
      return json(route, []);
    }
    return json(route, {});
  });
}

async function preparePage(page: Page, theme: Theme = "dark") {
  await grantWorkspaceAccess(page);
  await page.addInitScript((selectedTheme) => {
    window.localStorage.setItem("agent-mesh-theme", selectedTheme);
    document.documentElement.dataset.theme = selectedTheme;
    document.documentElement.dataset.themePreference = selectedTheme;
  }, theme);
  await mockPhase6Workspace(page);
}

async function openOfficeSection(
  page: Page,
  width: number,
  section: "Agents" | "Settings",
) {
  if (width <= 960) {
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("button", { name: section, exact: true }).click();
    return;
  }
  await page.getByTestId(section === "Agents" ? "tab-agents" : "tab-settings").click();
}

async function expectNoHorizontalOverflow(page: Page) {
  const dimensions = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
  }));
  expect(dimensions.document, JSON.stringify(dimensions)).toBeLessThanOrEqual(
    dimensions.viewport,
  );
}

async function expectNoSeriousAxeViolations(page: Page, surface: string) {
  const result = await new AxeBuilder({ page }).exclude("nextjs-portal").analyze();
  const violations = result.violations.filter(
    (violation) => violation.impact === "critical" || violation.impact === "serious",
  );
  expect(
    violations,
    `${surface}: ${violations
      .map((violation) => `${violation.id} (${violation.nodes.length})`)
      .join(", ")}`,
  ).toEqual([]);
}

for (const theme of ["light", "dark"] as const) {
  test(`${theme} Tasks, Agents, and Settings have no serious axe violations`, async ({
    page,
  }) => {
    await preparePage(page, theme);
    await page.goto("/office");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
    await expectNoSeriousAxeViolations(page, `${theme} Tasks`);

    await openOfficeSection(page, 1280, "Agents");
    await expect(page.getByRole("heading", { name: "Agent directory" })).toBeVisible();
    await expectNoSeriousAxeViolations(page, `${theme} Agents`);

    await openOfficeSection(page, 1280, "Settings");
    await expect(page.getByRole("heading", { name: "AI readiness" })).toBeVisible();
    await expectNoSeriousAxeViolations(page, `${theme} Settings`);
  });
}

for (const width of VIEWPORTS) {
  test(`Tasks, Agents, and Settings fit a ${width}px viewport`, async ({ page }) => {
    await page.setViewportSize({ width, height: width <= 480 ? 844 : 900 });
    await preparePage(page);
    await page.goto("/office");
    await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
    await expectNoHorizontalOverflow(page);

    await openOfficeSection(page, width, "Agents");
    await expect(page.getByRole("heading", { name: "Agent directory" })).toBeVisible();
    await expectNoHorizontalOverflow(page);

    await openOfficeSection(page, width, "Settings");
    await expect(page.getByRole("heading", { name: "AI readiness" })).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
}

test("long multilingual content wraps without page overflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await preparePage(page, "light");
  await page.goto("/office");
  await openOfficeSection(page, 390, "Agents");
  await expect(page.getByText(LONG_AGENT_NAME)).toBeVisible();
  await expect(
    page
      .getByTestId(`registry-capabilities-${agent.id}`)
      .getByText(LONG_CAPABILITY.replace(".", " · ").replaceAll("_", " ")),
  ).toBeVisible();
  await expectNoHorizontalOverflow(page);

  await openOfficeSection(page, 390, "Settings");
  await expect(
    page.getByTestId(`provider-row-${LONG_PROVIDER_ID}`).getByRole("strong"),
  ).toHaveText(LONG_PROVIDER_ID);
  await expectNoHorizontalOverflow(page);
});

test("reduced-motion preference disables snap and decorative motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");

  expect(await page.evaluate(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches)).toBe(
    true,
  );
  await expect(page.locator("html")).toHaveCSS("scroll-snap-type", "none");
  const cue = page.locator(".mkt-scroll-cue-line");
  if (await cue.count()) {
    await expect(cue).toHaveCSS("animation-name", "none");
  }
});

test("office startup stays within the deterministic browser budget", async ({ page }) => {
  await preparePage(page);
  let requestCount = 0;
  page.on("request", (request) => {
    if (new URL(request.url()).pathname !== "/api/web-vitals") {
      requestCount += 1;
    }
  });

  await page.goto("/office");
  await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();

  const measurements = await page.evaluate(() => {
    const resources = (performance.getEntriesByType("resource") as PerformanceResourceTiming[]).filter(
      (resource) => new URL(resource.name, window.location.href).pathname !== "/api/web-vitals",
    );
    return {
      domNodes: document.querySelectorAll("*").length,
      resources: resources.length,
      decodedBytes: resources.reduce((sum, resource) => sum + resource.decodedBodySize, 0),
      scriptBytes: resources
        .filter((resource) => resource.initiatorType === "script")
        .reduce((sum, resource) => sum + resource.decodedBodySize, 0),
    };
  });

  expect(measurements.domNodes).toBeLessThanOrEqual(PERFORMANCE_BUDGETS.domNodes);
  expect(requestCount).toBeLessThanOrEqual(PERFORMANCE_BUDGETS.requests);
  expect(measurements.resources).toBeLessThanOrEqual(PERFORMANCE_BUDGETS.resources);
  expect(measurements.decodedBytes).toBeLessThanOrEqual(PERFORMANCE_BUDGETS.decodedBytes);
  expect(measurements.scriptBytes).toBeLessThanOrEqual(PERFORMANCE_BUDGETS.scriptBytes);
});

test("web-vitals endpoint accepts metrics and rejects invalid or oversized payloads", async ({
  request,
}) => {
  const valid = await request.post("/api/web-vitals", {
    data: {
      id: "phase6-lcp-1",
      name: "LCP",
      value: 1_850,
      delta: 1_850,
      rating: "good",
      navigationType: "navigate",
    },
  });
  expect(valid.status()).toBe(204);

  const invalid = await request.post("/api/web-vitals", {
    data: {
      id: "phase6-invalid-1",
      name: "NOT_A_WEB_VITAL",
      value: 1,
      delta: 1,
      rating: "good",
      navigationType: "navigate",
    },
  });
  expect(invalid.status()).toBe(400);

  const oversized = await request.post("/api/web-vitals", {
    data: JSON.stringify({ payload: "x".repeat(2_100) }),
    headers: { "content-type": "application/json" },
  });
  expect(oversized.status()).toBe(413);
});
