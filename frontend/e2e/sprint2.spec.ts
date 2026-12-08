import { expect, test } from "@playwright/test";
import { grantWorkspaceAccess, mockReadyDemoProvider } from "./auth";

function completedDemoWorkflow(request: string) {
  const now = new Date().toISOString();
  return {
    id: "20000000-0000-4000-8000-000000000001",
    task_id: "20000000-0000-4000-8000-000000000002",
    status: "completed",
    request,
    nodes: [
      {
        id: "20000000-0000-4000-8000-000000000003",
        key: "generalist",
        agent_id: "gen-smoke-generalist",
        agent_name: "Generalist",
        objective: "Return one friendly greeting.",
        status: "completed",
        satisfies: [],
        requires_approval: false,
        skip_reason: null,
        join_policy: "all",
        feedback_target: null,
        attempts: 1,
        result: { summary: "Hello." },
        executions: [],
        approval: null,
      },
    ],
    edges: [],
    selection: { generated: true },
    total_cost_usd: 0,
    final_result: { answer: "Hello." },
    error: null,
    cancel_requested: false,
    created_at: now,
    started_at: now,
    completed_at: now,
  };
}

/**
 * Sprint 2 UI coverage for developer tools, Runs, and login.
 */
test.beforeEach(async ({ page }) => {
  await grantWorkspaceAccess(page);
  await mockReadyDemoProvider(page);
});

test.describe("Sprint 2 office surfaces", () => {
  test("Developer tools exposes the workflow builder palette", async ({ page }) => {
    await page.goto("/office");
    await expect(page.getByTestId("office-tabs")).toBeVisible({ timeout: 30_000 });

    await page.getByRole("button", { name: "Developer tools" }).click();
    await page.getByTestId("tab-build").click();
    await expect(page.getByTestId("workflow-builder")).toBeVisible();
    await expect(page.getByTestId("builder-request")).toBeVisible();
    await expect(page.getByTestId("builder-palette")).toBeVisible();
    await expect(page.getByTestId("builder-empty")).toBeVisible();
    await expect(page.getByTestId("builder-preview")).toBeDisabled();
    await expect(page.getByTestId("builder-run")).toBeDisabled();
  });

  test("Runs exposes a DAG surface after a demo run starts", async ({ page }) => {
    const brief = "Sprint 2 DAG smoke: say hello once.";
    await page.route("**/api/v1/tasks/generative?wait=false", (route) =>
      route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify(completedDemoWorkflow(brief)),
      }),
    );
    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });

    await page.getByTestId("tab-command").click();
    await page.getByTestId("request-input").fill(brief);

    const submitted = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /\/api\/v1\/tasks\/generative(\?|$)/.test(response.url()),
    );
    await page.getByTestId("assign-work").click();
    expect((await submitted).ok()).toBe(true);

    await page.getByTestId("tab-work").click();
    await expect(page.getByTestId("workflow-dag")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("workflow-status")).toHaveAttribute(
      "data-status",
      /completed|failed|cancelled|running|pending/,
      { timeout: 90_000 },
    );
  });

  test("login page loads with email sign-in and local workspace option", async ({ page }) => {
    await page.goto("/login");
    await expect(page.getByTestId("login-page")).toBeVisible();
    await expect(page.getByTestId("login-email")).toBeVisible();
    await expect(page.getByTestId("login-password")).toBeVisible();
    await page.getByRole("button", { name: /local workspace/i }).click();
    await expect(page.getByTestId("login-operator")).toBeVisible();
    await expect(page.getByTestId("login-continue")).toBeVisible();
  });
});
