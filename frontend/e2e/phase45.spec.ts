import { expect, test, type Page, type Route } from "@playwright/test";

import { grantWorkspaceAccess } from "./auth";

const researchAgent = {
  id: "research-agent",
  name: "Research Agent",
  description: "Finds market evidence and turns sources into concise findings.",
  capabilities: ["research.market", "task.general"],
  tools: ["web_search"],
  model_strategy: "auto",
  preferred_provider: null,
  preferred_model: null,
  enabled: true,
  status: "active",
  version: "1.0.0",
};

const securityAgent = {
  id: "security-agent",
  name: "Security Agent",
  description: "Reviews implementation risk and security controls.",
  capabilities: ["review.security"],
  tools: ["code_search"],
  model_strategy: "fixed",
  preferred_provider: "openai",
  preferred_model: "anthropic:claude-3-legacy",
  enabled: false,
  status: "disabled",
  version: "1.0.0",
};

const model = (id: string, provider: string) => ({
  id,
  provider,
  traits: ["fast", "structured_output"],
  context_tokens: 32_000,
  max_output_tokens: 4_096,
  input_cost_per_million: 0.1,
  output_cost_per_million: 0.3,
  demo: false,
  verified: true,
});

const providers = [
  {
    name: "openai",
    label: "OpenAI",
    configured: true,
    demo: false,
    connection_status: "connected",
    credential_source: "connection",
    key_hint: "sk-…1234",
    last_verified_at: "2026-12-02T12:00:00Z",
    last_error: null,
    discovered_models: ["gpt-4o-mini", "gpt-4o"],
    models: [model("openai:gpt-4o-mini", "openai"), model("openai:gpt-4o", "openai")],
  },
  {
    name: "google",
    label: "Google Gemini",
    configured: false,
    demo: false,
    connection_status: "auth_failed",
    credential_source: "connection",
    key_hint: "AIza…bad",
    last_verified_at: "2026-12-02T11:00:00Z",
    last_error: "The stored key was rejected by Google.",
    discovered_models: [],
    models: [],
  },
  {
    name: "groq",
    label: "Groq",
    configured: true,
    demo: false,
    connection_status: "connected",
    credential_source: "env",
    key_hint: "gsk_…server",
    last_verified_at: null,
    last_error: null,
    discovered_models: [],
    models: [model("groq:llama-3.3-70b-versatile", "groq")],
  },
  {
    name: "anthropic",
    label: "Anthropic",
    configured: false,
    demo: false,
    connection_status: "disconnected",
    credential_source: "none",
    key_hint: null,
    last_verified_at: null,
    last_error: null,
    discovered_models: [],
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
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

async function mockPhase45Workspace(page: Page) {
  let researchPreferredModel = researchAgent.preferred_model as string | null;
  const currentResearchAgent = () => ({
    ...researchAgent,
    preferred_model: researchPreferredModel,
    model_strategy: researchPreferredModel ? "fixed" : "auto",
  });

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;

    if (path === "/api/v1/office") {
      return json(route, {
        agents: [
          {
            agent: currentResearchAgent(),
            presence: {
              agent_id: researchAgent.id,
              status: "working",
              current_task: "Market landscape brief",
              waiting_for: null,
              sending_to: null,
              detail: "Reviewing source quality",
            },
            inbox_unread: 2,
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
        rate_remaining: 92,
        rate_reset_at: 0,
        budget_cap_usd: 10,
        budget_spent_usd: 1.25,
        budget_window_hours: 24,
      });
    }
    if (path === "/api/v1/workflows") return json(route, []);
    if (path === "/api/v1/providers") return json(route, providers);
    if (path === "/api/v1/providers/routing-policy") {
      return json(route, { provider_priority: ["openai", "groq"], blocked_models: [] });
    }
    if (path.startsWith("/api/v1/providers/") && path.endsWith("/disconnect")) {
      return json(route, {
        provider: {
          ...providers[0],
          configured: true,
          connection_status: "connected",
          credential_source: "env",
        },
        message: "Disconnected Settings credential. Environment key still active.",
      });
    }
    if (path === "/api/v1/providers/openai/test") {
      return json(route, {
        provider: {
          ...providers[0],
          configured: false,
          connection_status: "auth_failed",
          last_error: "OpenAI rejected this API key.",
        },
        message: "OpenAI rejected this API key.",
      });
    }
    if (path.startsWith("/api/v1/providers/")) {
      const providerId = path.split("/")[4] ?? "openai";
      const provider = providers.find((item) => item.name === providerId) ?? providers[0];
      return json(route, { provider, message: "Connection healthy." });
    }
    if (path === "/api/v1/agents" && request.method() === "GET") {
      const research = currentResearchAgent();
      return json(route, url.searchParams.has("include_disabled") ? [research, securityAgent] : [research]);
    }
    if (path === "/api/v1/capabilities") {
      return json(route, [
        { capability: "research.market", agent_ids: [researchAgent.id], covered: true },
        { capability: "review.security", agent_ids: [securityAgent.id], covered: true },
      ]);
    }
    if (path.endsWith("/model-binding") && request.method() === "PATCH") {
      const agentId = path.split("/")[4];
      const agent = agentId === securityAgent.id ? securityAgent : researchAgent;
      const body = request.postDataJSON() as { preferred_model?: string | null };
      const preferredModel = body.preferred_model ?? null;
      if (agentId === researchAgent.id) {
        researchPreferredModel = preferredModel;
      }
      return json(route, {
        ...agent,
        preferred_model: preferredModel,
        model_strategy: preferredModel ? "fixed" : "auto",
      });
    }
    if (path.startsWith("/api/v1/agents/") && request.method() === "PATCH") {
      const agentId = path.split("/")[4];
      const agent = agentId === securityAgent.id ? securityAgent : researchAgent;
      return json(route, { ...agent, enabled: !agent.enabled });
    }
    if (path.endsWith("/mailbox")) {
      if (path.includes(securityAgent.id)) {
        await new Promise((resolve) => setTimeout(resolve, 150));
      }
      return json(route, { inbox: path.includes(researchAgent.id) ? [{}] : [], sent: [], archive: [] });
    }
    if (path === "/api/v1/memory") {
      const agentId = url.searchParams.get("agent_id");
      return json(route, agentId === researchAgent.id ? [{
        id: "research-memory",
        visibility: "private",
        title: "Research source notes",
        owner_agent_id: researchAgent.id,
        source_agent_id: researchAgent.id,
        tags: [],
        created_at: "2026-12-02T12:00:00Z",
      }] : []);
    }
    if (path === "/api/v1/artifacts") {
      const agentId = url.searchParams.get("created_by");
      return json(route, agentId ? [{
        id: `${agentId}-artifact`,
        kind: "report",
        created_by: agentId,
        uri: `artifact://${agentId}`,
        title: agentId === researchAgent.id ? "Research confidential brief" : "Security audit",
        workflow_id: null,
        content_type: "text/markdown",
        extra: {},
        size_bytes: 128,
        created_at: "2026-12-02T12:00:00Z",
      }] : []);
    }
    return json(route, {});
  });
}

test.beforeEach(async ({ page }) => {
  await grantWorkspaceAccess(page);
  await mockPhase45Workspace(page);
});

test.describe("Phase 4 provider settings", () => {
  test("shows readiness, credential ownership, health, and safe disconnect controls", async ({ page }) => {
    await page.goto("/office");
    await page.getByTestId("tab-settings").click();

    await expect(page.getByTestId("provider-ready-count")).toHaveText("2");
    await expect(page.getByTestId("provider-model-count")).toHaveText("3");
    await expect(page.getByTestId("provider-attention-count")).toHaveText("1");
    await expect(page.getByTestId("provider-row-openai")).toContainText("Settings key");
    await expect(page.getByTestId("provider-row-groq")).toContainText("Server environment");
    await expect(page.getByTestId("provider-row-google")).toContainText("Key rejected");

    await page.getByTestId("provider-manage-groq").click();
    await expect(page.getByTestId("provider-row-groq")).toContainText("Managed on the server");
    await expect(page.getByTestId("provider-row-groq").getByRole("button", { name: "Disconnect" })).toHaveCount(0);

    await page.getByTestId("provider-manage-openai").click();
    await page.getByTestId("provider-row-openai").getByRole("button", { name: "Disconnect" }).click();
    await expect(page.getByText("Disconnect the Settings-managed key for OpenAI / ChatGPT?")).toBeVisible();
    await page.getByRole("button", { name: "Keep connected" }).click();
    await expect(page.getByRole("button", { name: "Confirm disconnect" })).toHaveCount(0);

    await page.getByTestId("provider-row-openai").getByRole("button", { name: "Test connection" }).click();
    await expect(page.getByTestId("provider-row-openai").getByRole("alert")).toContainText(
      "OpenAI rejected this API key.",
    );

    await page.getByTestId("provider-row-openai").getByRole("button", { name: "Disconnect" }).click();
    await page.getByRole("button", { name: "Confirm disconnect" }).click();
    await expect(page.getByTestId("provider-row-openai").getByRole("status")).toContainText(
      "Environment key still active",
    );
  });

  test("stacks provider data without horizontal overflow on mobile", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/office");
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    await expect(page.getByTestId("provider-table")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  });

  test("returns focus to the mobile navigation trigger on Escape", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/office");
    const trigger = page.getByRole("button", { name: "Open navigation" });
    await trigger.click();
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
  });
});

test.describe("Phase 5 agent directory", () => {
  test("shows a loading state before the roster is authoritative", async ({ page }) => {
    await page.route("**/api/v1/agents**", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 300));
      const url = new URL(route.request().url());
      return json(
        route,
        url.searchParams.has("include_disabled")
          ? [researchAgent, securityAgent]
          : [researchAgent],
      );
    });
    await page.goto("/office");
    await page.getByTestId("tab-agents").click();
    await expect(page.getByRole("status").filter({ hasText: "Loading agents…" })).toBeVisible();
    await expect(page.getByTestId("agent-registry")).toContainText("2 of 2 agents");
  });

  test("filters agents and restores focus after closing disabled-agent details", async ({ page }) => {
    await page.goto("/office");
    await page.getByTestId("tab-agents").click();
    await expect(page.getByTestId("agent-registry")).toContainText("2 of 2 agents");

    await page.getByTestId("agent-search").fill("security");
    await expect(page.getByTestId("registry-row-security-agent")).toBeVisible();
    await expect(page.getByTestId("registry-row-research-agent")).toHaveCount(0);
    await expect(page.getByTestId("agent-model-security-agent")).toHaveValue(
      "anthropic:claude-3-legacy",
    );
    await expect(
      page.getByTestId("agent-model-security-agent").locator("option:checked"),
    ).toHaveText("anthropic:claude-3-legacy · Unavailable");

    const detailsButton = page.getByTestId("agent-details-security-agent");
    await detailsButton.click();
    const dialog = page.getByTestId("agent-details-dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog).toHaveAttribute("aria-modal", "true");
    await expect(dialog).toContainText("Security Agent");
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await expect(detailsButton).toBeFocused();

    await page.getByTestId("agent-search").fill("");
    await page.getByTestId("agent-status-filter").selectOption("working");
    await expect(page.getByTestId("registry-row-research-agent")).toBeVisible();
    await expect(page.getByTestId("registry-row-security-agent")).toHaveCount(0);
  });

  test("keeps model updates in sync and clears the previous agent workspace", async ({ page }) => {
    await page.goto("/office");
    await page.getByTestId("tab-agents").click();

    const modelSelect = page.getByTestId("agent-model-research-agent");
    await modelSelect.selectOption("openai:gpt-4o");
    await expect(modelSelect).toHaveValue("openai:gpt-4o");
    await expect(page.getByTestId("registry-row-research-agent")).toContainText("openai:gpt-4o");

    await page.getByTestId("agent-details-research-agent").click();
    await expect(page.getByTestId("agent-details-dialog")).toContainText("Research confidential brief");
    await page.keyboard.press("Escape");

    await page.getByTestId("agent-details-security-agent").click();
    const dialog = page.getByTestId("agent-details-dialog");
    await expect(dialog).toContainText("Loading agent workspace…");
    await expect(dialog).not.toContainText("Research confidential brief");
    await expect(dialog).toContainText("Security audit");
  });

  test("keeps custom enrollment inside Developer tools", async ({ page }) => {
    await page.goto("/office");
    await page.getByTestId("tab-agents").click();
    await expect(page.getByTestId("enroll-form")).toHaveCount(0);

    await page.getByRole("button", { name: "Developer tools" }).click();
    await page.getByTestId("tab-build").click();
    await page.getByText("Custom agent enrollment", { exact: true }).click();
    await expect(page.getByTestId("enroll-form")).toBeVisible();
  });
});
