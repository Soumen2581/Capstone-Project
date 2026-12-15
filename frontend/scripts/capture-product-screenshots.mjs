import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const baseURL = process.env.CAPTURE_BASE_URL ?? "http://localhost:3000";
const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const outputDir = path.resolve(scriptDir, "../../docs/images");
const marketingDir = path.resolve(scriptDir, "../public/marketing");
const themes = ["dark", "light"];

const agent = {
  id: "research-agent",
  name: "Research & Market Intelligence Specialist",
  description: "Turns evidence into concise, decision-ready findings.",
  capabilities: ["research.market", "task.general"],
  tools: ["web_search"],
  model_strategy: "fixed",
  preferred_provider: "openai",
  preferred_model: "openai:gpt-4o-mini",
  enabled: true,
  status: "active",
  version: "1.0.0",
};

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

const providers = [
  {
    name: "openai",
    label: "OpenAI",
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
    name: "google",
    label: "Google Gemini",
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

async function fulfillJson(route, body, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

async function mockWorkspace(route) {
  const request = route.request();
  const url = new URL(request.url());
  const pathname = url.pathname;

  if (pathname === "/api/v1/office") {
    return fulfillJson(route, {
      agents: [
        {
          agent,
          presence: {
            agent_id: agent.id,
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
  if (pathname === "/api/v1/me/limits") {
    return fulfillJson(route, {
      operator_id: "operator",
      rate_limit: 100,
      rate_remaining: 92,
      rate_reset_at: 0,
      budget_cap_usd: 10,
      budget_spent_usd: 1.25,
      budget_window_hours: 24,
    });
  }
  if (pathname === "/api/v1/workflows") return fulfillJson(route, []);
  if (pathname === "/api/v1/providers") return fulfillJson(route, providers);
  if (pathname === "/api/v1/providers/routing-policy") {
    return fulfillJson(route, { provider_priority: ["openai"], blocked_models: [] });
  }
  if (pathname === "/api/v1/agents" && request.method() === "GET") {
    return fulfillJson(route, [agent]);
  }
  if (pathname === "/api/v1/capabilities") {
    return fulfillJson(route, [
      { capability: "research.market", agent_ids: [agent.id], covered: true },
      { capability: "task.general", agent_ids: [agent.id], covered: true },
    ]);
  }
  if (pathname.endsWith("/mailbox")) {
    return fulfillJson(route, { inbox: [], sent: [], archive: [] });
  }
  if (pathname === "/api/v1/memory" || pathname === "/api/v1/artifacts") {
    return fulfillJson(route, []);
  }
  return fulfillJson(route, {});
}

async function capture(page, filename, locator = null, directory = outputDir) {
  const target = path.join(directory, filename);
  if (locator) {
    await locator.scrollIntoViewIfNeeded();
    await locator.screenshot({ path: target, animations: "disabled" });
  } else {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: target, animations: "disabled", fullPage: false });
  }
  process.stdout.write(`captured ${filename}\n`);
}

async function captureTheme(browser, theme) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 920 },
    colorScheme: theme,
    reducedMotion: "reduce",
  });
  await context.addInitScript((selectedTheme) => {
    window.localStorage.setItem("agent-mesh-theme", selectedTheme);
    window.localStorage.setItem("agent-mesh-workspace-auth", "1");
    window.localStorage.setItem("agentorch.operatorId", "operator");
    document.documentElement.dataset.theme = selectedTheme;
    document.documentElement.dataset.themePreference = selectedTheme;
  }, theme);
  await context.route("**/api/v1/**", mockWorkspace);

  const page = await context.newPage();
  await page.goto(`${baseURL}/office`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "Tasks", level: 1 }).waitFor();
  await capture(page, `product-command-${theme}.png`);
  if (theme === "dark") {
    await capture(page, "tour-command.png", null, marketingDir);
  }

  await page.getByTestId("tab-agents").click();
  await page.getByRole("heading", { name: "Agent directory" }).waitFor();
  await capture(page, `product-agents-${theme}.png`);
  if (theme === "dark") {
    await capture(page, "tour-agents.png", null, marketingDir);
  }

  await page.getByTestId("tab-settings").click();
  await page.getByRole("heading", { name: "AI readiness" }).waitFor();
  await capture(page, `product-settings-${theme}.png`);
  if (theme === "dark") {
    await capture(page, "tour-settings.png", null, marketingDir);

    await page.getByTestId("tab-work").click();
    await page.getByRole("heading", { name: "Runs", level: 1 }).waitFor();
    await capture(page, "tour-work.png", null, marketingDir);

    await page.getByRole("button", { name: "Developer tools" }).click();
    await page.getByTestId("tab-build").click();
    await page.getByRole("heading", { name: "Workflow builder", level: 1 }).waitFor();
    await capture(page, "tour-build.png", null, marketingDir);
  }

  await page.evaluate(() => window.localStorage.removeItem("agent-mesh-workspace-auth"));
  await page.goto(`${baseURL}/login`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "Log in" }).waitFor();
  await capture(page, `product-login-${theme}.png`);

  await page.goto(`${baseURL}/`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 1 }).waitFor();
  await capture(page, `product-hero-${theme}.png`);

  const communication = page.locator("#communication");
  if (await communication.count()) {
    await capture(page, `product-mesh-${theme}.png`, communication);
  }
  const workspace = page.locator("#workspace");
  if (await workspace.count()) {
    await capture(page, `product-workspace-${theme}.png`, workspace);
  }

  await context.close();
}

await mkdir(outputDir, { recursive: true });
await mkdir(marketingDir, { recursive: true });
const browser = await chromium.launch({ headless: true });
try {
  for (const theme of themes) {
    await captureTheme(browser, theme);
  }
} finally {
  await browser.close();
}
