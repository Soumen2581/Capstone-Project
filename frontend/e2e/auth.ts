import type { Page } from "@playwright/test";

/** Grant the workspace auth cookie/flag so e2e can open /office directly. */
export async function grantWorkspaceAccess(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.localStorage.setItem("agent-mesh-workspace-auth", "1");
    window.localStorage.setItem("agentorch.operatorId", "operator");
  });
}

/** Keep task-composer tests independent of a real provider account or API auth mode. */
export async function mockReadyDemoProvider(page: Page): Promise<void> {
  await page.route("**/api/v1/agents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          id: "general-agent",
          name: "General Agent",
          description: "General-purpose demo specialist.",
          capabilities: ["task.general"],
          tools: [],
          model_strategy: "auto",
          preferred_provider: null,
          preferred_model: null,
          enabled: true,
        },
      ]),
    }),
  );
  await page.route("**/api/v1/providers/routing-policy", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ provider_priority: [], blocked_models: [] }),
    }),
  );
  await page.route("**/api/v1/providers", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([
        {
          name: "fake",
          label: "Offline demo",
          configured: true,
          demo: true,
          connection_status: "connected",
          credential_source: "demo",
          models: [
            {
              id: "fake:cheap",
              provider: "fake",
              traits: ["fast", "cheap", "structured_output"],
              context_tokens: 32_000,
              max_output_tokens: 4_096,
              input_cost_per_million: 0.05,
              output_cost_per_million: 0.15,
              demo: true,
            },
          ],
        },
      ]),
    }),
  );
}
