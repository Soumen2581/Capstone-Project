import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { grantWorkspaceAccess, mockReadyDemoProvider } from "./auth";

function completedWorkflow(request: string, answer = "Launch plan ready.") {
  const now = new Date().toISOString();
  return {
    id: "00000000-0000-4000-8000-000000000001",
    task_id: "00000000-0000-4000-8000-000000000002",
    status: "completed",
    request,
    nodes: [
      {
        id: "00000000-0000-4000-8000-000000000003",
        key: "market-researcher",
        agent_id: "gen-market-researcher",
        agent_name: "Market Researcher",
        objective: "Identify the local audience and competitors.",
        status: "completed",
        satisfies: [],
        requires_approval: false,
        skip_reason: null,
        join_policy: "all",
        feedback_target: null,
        attempts: 1,
        result: { answer: "Research complete." },
        executions: [
          {
            attempt: 1,
            status: "succeeded",
            provider: "openai",
            model: "openai:gpt-4o-mini",
            routing_reason: "Automatic fallback",
            routing_alternatives: [],
            fallback_from_provider: "google",
            fallback_from_model: "google:gemini-pro-latest",
            model_calls: [
              {
                provider: "google",
                model: "google:gemini-pro-latest",
                status: "invalid_output",
                routing_reason: "Preferred reasoning model",
                input_tokens: 120,
                output_tokens: 0,
                cost_usd: 0.00001234,
                latency_ms: 250,
                error_kind: "invalid_output",
                error_message: "Response did not match the required schema",
              },
              {
                provider: "openai",
                model: "openai:gpt-4o-mini",
                status: "succeeded",
                routing_reason: "Automatic fallback",
                input_tokens: 130,
                output_tokens: 65,
                cost_usd: 0.00004567,
                latency_ms: 410,
                error_kind: null,
                error_message: null,
              },
            ],
            input_tokens: 250,
            output_tokens: 65,
            cost_usd: 0.00005801,
            latency_ms: 660,
            error_kind: null,
            error_message: null,
          },
        ],
        approval: null,
      },
      {
        id: "00000000-0000-4000-8000-000000000004",
        key: "synthesizer",
        agent_id: "gen-synthesizer",
        agent_name: "Launch Strategist",
        objective: "Create one concise launch plan.",
        status: "completed",
        satisfies: [],
        requires_approval: false,
        skip_reason: null,
        join_policy: "any",
        feedback_target: null,
        attempts: 1,
        result: { answer },
        executions: [
          {
            attempt: 1,
            status: "succeeded",
            provider: "openai",
            model: "openai:gpt-4o-mini",
            routing_reason: "Matched structured output",
            routing_alternatives: [],
            fallback_from_provider: null,
            fallback_from_model: null,
            input_tokens: 90,
            output_tokens: 80,
            cost_usd: 0.000035,
            latency_ms: 300,
            error_kind: null,
            error_message: null,
          },
        ],
        approval: null,
      },
    ],
    edges: [{ source: "market-researcher", target: "synthesizer", condition: null }],
    selection: { generated: true },
    total_cost_usd: 0.00009301,
    final_result: { answer },
    error: null,
    cancel_requested: false,
    created_at: now,
    started_at: now,
    completed_at: now,
  };
}

function pendingWorkflow(request: string) {
  const workflow = completedWorkflow(request);
  return {
    ...workflow,
    status: "pending",
    nodes: [],
    edges: [],
    total_cost_usd: 0,
    final_result: {},
    started_at: null,
    completed_at: null,
  };
}

function workflowEventFrame(
  eventType: string,
  workflow: ReturnType<typeof completedWorkflow> | ReturnType<typeof pendingWorkflow>,
  suffix: string,
) {
  const id = `10000000-0000-4000-8000-${suffix.padStart(12, "0")}`;
  const event = {
    id,
    event_type: eventType,
    actor_id: "team-designer",
    workflow_id: workflow.id,
    payload: {},
    created_at: workflow.created_at,
  };
  return `id: ${id}\nevent: workflow\ndata: ${JSON.stringify({ event, workflow })}\n\n`;
}

function workflowStream(
  initial: ReturnType<typeof completedWorkflow> | ReturnType<typeof pendingWorkflow>,
  updates: Array<{
    eventType: string;
    workflow: ReturnType<typeof completedWorkflow> | ReturnType<typeof pendingWorkflow>;
  }>,
) {
  return [
    `event: snapshot\ndata: ${JSON.stringify({ event: null, workflow: initial })}\n\n`,
    ...updates.map((update, index) =>
      workflowEventFrame(update.eventType, update.workflow, String(index + 1)),
    ),
  ].join("");
}

test.beforeEach(async ({ page }) => {
  await grantWorkspaceAccess(page);
  await mockReadyDemoProvider(page);
});

test.describe("Agent Mesh smoke (J-2)", () => {
  test("office loads with brand and API badge", async ({ page }) => {
    await page.goto("/office");
    await expect(page.getByRole("link", { name: /Agent Mesh/ }).first()).toBeVisible();
    await expect(page.getByTestId("brand")).toHaveText("Tasks");
    await expect(page.getByTestId("office-tabs")).toBeVisible();
    await expect(page.getByTestId("tab-command")).toHaveText("Tasks");
    await expect(page.getByTestId("tab-work")).toHaveText("Runs");
    await expect(page.getByRole("button", { name: "Developer tools" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await expect(page.getByRole("button", { name: "Log out" })).toBeVisible();
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "New task" })).toHaveCount(1);
  });

  test("persistent logout returns to sign in", async ({ page }) => {
    await page.goto("/office");
    const logout = page.getByRole("button", { name: "Log out" });
    await expect(logout).toBeVisible();

    await logout.click();
    await expect(page).toHaveURL(/\/login$/);
    expect(
      await page.evaluate(() => window.localStorage.getItem("agent-mesh-workspace-auth")),
    ).toBeNull();
  });

  test("submitting a brief opens a completed run", async ({ page }) => {
    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });

    await page.getByTestId("tab-command").click();
    await expect(page.getByTestId("command-form")).toBeVisible();

    await expect(
      page.getByText("Bespoke team · Up to 3 specialists + synthesizer"),
    ).toHaveCount(0);
    await expect(
      page.getByText("Design a bespoke team for this task (up to 4 specialists)"),
    ).toHaveCount(0);
    await page.getByRole("button", { name: "Run settings" }).click();
    await expect(page.getByTestId("pick-agents")).toHaveCount(0);
    await expect(page.getByRole("radiogroup", { name: "Routing strategy" })).toHaveCount(0);
    await expect(page.getByText("Pause before code changes")).toHaveCount(0);
    await expect(page.getByText("Budget (USD)")).toBeVisible();

    const brief = "Create a concise launch plan for a neighborhood bakery.";
    await page.route("**/api/v1/tasks/generative?wait=false", (route) =>
      route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify(completedWorkflow(brief)),
      }),
    );
    await page.getByTestId("request-input").fill(brief);
    // Submitting returns the workspace to Tasks, so open Runs after the response lands.
    const submitted = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /\/api\/v1\/tasks\/generative(\?|$)/.test(response.url()),
    );
    await page.getByTestId("assign-work").click();
    expect((await submitted).ok()).toBe(true);
    await page.getByTestId("tab-work").click();

    const status = page.getByTestId("workflow-status");
    await expect(status).toBeVisible({ timeout: 30_000 });
    await expect(status).toHaveAttribute("data-status", /completed|failed|cancelled/, {
      timeout: 90_000,
    });
    await expect(status).toHaveAttribute("data-status", "completed");

    await page.getByRole("button", { name: "New task" }).click();
    await expect(page.getByTestId("brand")).toHaveText("Tasks");
    await expect(page.getByTestId("request-input")).toBeFocused();
    await expect(
      page.getByText("Bespoke team · Up to 3 specialists + synthesizer"),
    ).toHaveCount(0);
  });

  test("selects, validates, and removes task attachments accessibly", async ({ page }) => {
    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });

    const input = page.getByTestId("task-attachments-input");
    await input.setInputFiles([
      { name: "product-photo.png", mimeType: "image/png", buffer: Buffer.from("png") },
      { name: "quarterly-results.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2") },
      {
        name: "forecast.xlsx",
        mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        buffer: Buffer.from("xlsx"),
      },
    ]);

    await expect(page.getByText("product-photo.png", { exact: true })).toBeVisible();
    await expect(page.getByText("quarterly-results.csv", { exact: true })).toBeVisible();
    await expect(page.getByText("forecast.xlsx", { exact: true })).toBeVisible();
    await expect(page.getByText("3 files attached.", { exact: true })).toBeAttached();

    await page.getByRole("button", { name: "Remove quarterly-results.csv" }).click();
    await expect(page.getByText("quarterly-results.csv", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Attach files" })).toBeFocused();

    await input.setInputFiles({
      name: "notes.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("not supported"),
    });
    await expect(
      page
        .getByRole("alert")
        .filter({ hasText: "notes.txt is not supported. Use PNG, JPEG, WebP, CSV, or XLSX." }),
    ).toBeVisible();

    await input.setInputFiles(
      [1, 2, 3, 4].map((index) => ({
        name: `extra-${index}.csv`,
        mimeType: "text/csv",
        buffer: Buffer.from(`value\n${index}`),
      })),
    );
    await expect(page.getByTestId("task-attachment")).toHaveCount(5);
    await expect(
      page.getByRole("alert").filter({ hasText: "You can attach up to 5 files." }),
    ).toBeVisible();

    const accessibility = await new AxeBuilder({ page })
      .include("[data-testid='command-form']")
      .analyze();
    expect(
      accessibility.violations.filter((violation) =>
        ["serious", "critical"].includes(violation.impact ?? ""),
      ),
    ).toEqual([]);
  });

  test("uploads attachments before creating a task and clears them after success", async ({
    page,
  }) => {
    const uploadedIds = [
      "20000000-0000-4000-8000-000000000001",
      "20000000-0000-4000-8000-000000000002",
    ];
    const persistedAttachments = [
      {
        id: uploadedIds[0],
        filename: "products.csv",
        content_type: "text/csv",
        attachment_type: "csv",
        size_bytes: 8,
        sha256: "hash-1",
        metadata: {},
        created_at: new Date().toISOString(),
      },
      {
        id: uploadedIds[1],
        filename: "product.png",
        content_type: "image/png",
        attachment_type: "image",
        size_bytes: 8,
        sha256: "hash-2",
        metadata: {},
        created_at: new Date().toISOString(),
      },
    ];
    const uploadContentTypes: string[] = [];
    let uploadIndex = 0;
    let submittedAttachmentIds: string[] = [];

    await page.route("**/api/v1/attachments", (route) => {
      const attachment = persistedAttachments[uploadIndex] ?? persistedAttachments[0];
      uploadContentTypes.push(route.request().headers()["content-type"] ?? "");
      uploadIndex += 1;
      return route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(attachment),
      });
    });
    const brief = "Classify the image and summarize the accompanying product data.";
    await page.route("**/api/v1/tasks/generative?wait=false", (route) => {
      const body = route.request().postDataJSON() as { attachment_ids?: string[] };
      submittedAttachmentIds = body.attachment_ids ?? [];
      return route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ ...completedWorkflow(brief), attachments: persistedAttachments }),
      });
    });

    await page.goto("/office");
    await page.getByTestId("task-attachments-input").setInputFiles([
      { name: "products.csv", mimeType: "text/csv", buffer: Buffer.from("sku,name\n1,A") },
      { name: "product.png", mimeType: "image/png", buffer: Buffer.from("png") },
    ]);
    await page.getByTestId("request-input").fill(brief);
    await page.getByTestId("assign-work").click();

    await expect.poll(() => uploadIndex).toBe(2);
    expect(uploadContentTypes).toHaveLength(2);
    expect(uploadContentTypes.every((value) => value.startsWith("multipart/form-data;"))).toBe(
      true,
    );
    expect(submittedAttachmentIds).toEqual(uploadedIds);
    await expect(page.getByRole("list", { name: "Source files" })).toBeVisible();
    await expect(page.getByText("products.csv", { exact: true })).toBeVisible();
    await expect(page.getByText("product.png", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "New task" }).click();
    await expect(page.getByTestId("task-attachment")).toHaveCount(0);
  });

  test("keeps selected files when an attachment upload fails", async ({ page }) => {
    let taskRequests = 0;
    let uploadRequests = 0;
    const storedId = "20000000-0000-4000-8000-000000000099";
    const deletedIds: string[] = [];
    await page.route("**/api/v1/attachments", (route) => {
      uploadRequests += 1;
      return route.fulfill(
        uploadRequests === 1
          ? {
              status: 201,
              contentType: "application/json",
              body: JSON.stringify({
                id: storedId,
                filename: "analysis.csv",
                content_type: "text/csv",
                attachment_type: "csv",
                size_bytes: 9,
                sha256: "a".repeat(64),
                metadata: {},
                created_at: new Date().toISOString(),
              }),
            }
          : {
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ detail: "The file could not be uploaded. Try again." }),
            },
      );
    });
    await page.route("**/api/v1/attachments/*", (route) => {
      if (route.request().method() === "DELETE") {
        deletedIds.push(route.request().url().split("/").pop() ?? "");
      }
      return route.fulfill({ status: 204 });
    });
    await page.route("**/api/v1/tasks/generative?wait=false", (route) => {
      taskRequests += 1;
      return route.abort();
    });

    await page.goto("/office");
    await page.getByTestId("task-attachments-input").setInputFiles([
      {
        name: "analysis.csv",
        mimeType: "text/csv",
        buffer: Buffer.from("amount\n12"),
      },
      {
        name: "comparison.csv",
        mimeType: "text/csv",
        buffer: Buffer.from("amount\n18"),
      },
    ]);
    await page.getByTestId("request-input").fill("Analyze this dataset and flag anomalies.");
    await page.getByTestId("assign-work").click();

    await expect(
      page.getByRole("alert").filter({ hasText: "The file could not be uploaded" }),
    ).toBeVisible();
    await expect(page.getByText("analysis.csv", { exact: true })).toBeVisible();
    await expect(page.getByText("comparison.csv", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Attach files" })).toBeEnabled();
    expect(deletedIds).toEqual([storedId]);
    expect(taskRequests).toBe(0);
  });

  test("attachment controls fit the task composer at 390px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/office");
    await page.getByTestId("task-attachments-input").setInputFiles({
      name: "a-very-long-quarterly-analysis-source-filename-that-must-truncate.xlsx",
      mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      buffer: Buffer.from("xlsx"),
    });

    await expect(page.getByRole("button", { name: /Remove a-very-long/ })).toHaveCSS(
      "height",
      "44px",
    );
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });

  test("fresh submission shows an honest team-creation state", async ({ page }) => {
    let releaseResponse: () => void = () => undefined;
    const responseGate = new Promise<void>((resolve) => {
      releaseResponse = resolve;
    });
    let releaseStream: () => void = () => undefined;
    const streamGate = new Promise<void>((resolve) => {
      releaseStream = resolve;
    });

    const brief = "Create a concise launch plan for a neighborhood bakery.";
    const pending = pendingWorkflow(brief);
    const running = {
      ...completedWorkflow(brief),
      status: "running",
      final_result: {},
      completed_at: null,
      nodes: completedWorkflow(brief).nodes.map((node, index) => ({
        ...node,
        status: index === 0 ? "running" : "waiting",
        attempts: 0,
        result: {},
      })),
    };
    const completed = completedWorkflow(brief);

    await page.route("**/api/v1/tasks/generative?wait=false", async (route) => {
      await responseGate;
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify(pending),
      });
    });
    await page.route(`**/api/v1/workflows/${pending.id}/events**`, async (route) => {
      await streamGate;
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        headers: { "Cache-Control": "no-cache" },
        body: workflowStream(pending, [
          { eventType: "team_designed", workflow: running },
          { eventType: "workflow_completed", workflow: completed },
        ]),
      });
    });

    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });
    await page.getByTestId("request-input").fill(brief);
    await page.getByTestId("assign-work").click();

    await expect(page.getByText("Starting your task", { exact: true })).toBeVisible();
    await expect(page.locator("article").getByText(brief, { exact: true })).toBeVisible();
    await expect(page.getByTestId("command-form")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "New task" })).toBeDisabled();
    await expect(page.getByTestId("tab-work")).toBeDisabled();

    releaseResponse();
    await expect(page.getByText("Designing your specialist team", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Cancel run" })).toBeVisible();
    await expect(page.getByRole("button", { name: "New task" })).toBeEnabled();
    await expect(page.getByTestId("tab-work")).toBeEnabled();
    await expect(page).toHaveURL(new RegExp(`workflow=${pending.id}`));

    releaseStream();
    await expect(page.getByText(/(Result|Simulation) ready/)).toBeVisible({ timeout: 30_000 });
    await expect(
      page
        .getByRole("region", { name: "Specialist team for this run" })
        .getByText("Market Researcher", { exact: true }),
    ).toBeVisible();
    const firstUsage = page.getByTestId(`models-usage-${pending.id}`);
    await firstUsage.getByText("Models & usage", { exact: true }).click();
    await expect(firstUsage.getByTestId("cost-total")).toHaveText("$0.00009301");
    await expect(firstUsage.getByText("340 in / 145 out", { exact: true })).toBeVisible();
    await expect(firstUsage.getByTestId("cost-attempt-count")).toHaveText("2");
    await expect(firstUsage.getByTestId("cost-model-call-count")).toHaveText("3");
    await expect(firstUsage.getByTestId("cost-fallback-count")).toHaveText("1");
    await expect(firstUsage.getByTestId("cost-call-row")).toHaveCount(3);
    await expect(firstUsage.getByText("#1", { exact: true })).toHaveCount(3);
    await expect(firstUsage.getByText("call 1/2", { exact: true })).toBeVisible();
    await expect(firstUsage.getByText("call 2/2", { exact: true })).toBeVisible();
    await expect(
      firstUsage.getByText("Fallback from google:gemini-pro-latest", { exact: true }),
    ).toBeVisible();
    await expect(firstUsage.getByText("$0.00001234", { exact: true })).toBeVisible();
    await expect(firstUsage.getByText("$0.00004567", { exact: true })).toBeVisible();

    await page.route(`**/api/v1/workflows/${pending.id}/thread`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route(`**/api/v1/workflows/${pending.id}`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(completed),
      }),
    );
    await page.reload();
    await expect(page.getByText(/(Result|Simulation) ready/)).toBeVisible({ timeout: 30_000 });
    await expect(
      page
        .getByRole("region", { name: "Specialist team for this run" })
        .getByText("Market Researcher", { exact: true }),
    ).toBeVisible();

    const followUp = "Turn this into a four-week checklist.";
    const followUpId = "00000000-0000-4000-8000-000000000011";
    const followUpResponse = {
      ...completedWorkflow(followUp, "Four-week checklist ready."),
      id: followUpId,
      task_id: "00000000-0000-4000-8000-000000000012",
      parent_workflow_id: pending.id,
      selection: { generated: false },
    };
    await page.route("**/api/v1/tasks?wait=false", (route) => {
      const payload = route.request().postDataJSON() as { parent_workflow_id?: string };
      expect(payload.parent_workflow_id).toBe(pending.id);
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(followUpResponse),
      });
    });
    await page.getByTestId("request-input").fill(followUp);
    const submittedFollowUp = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" && /\/api\/v1\/tasks\?wait=false$/.test(response.url()),
    );
    await page.getByRole("button", { name: "Send", exact: true }).click();
    expect((await submittedFollowUp).ok()).toBe(true);
    await expect(page.locator("article").getByText(brief, { exact: true })).toBeVisible();
    await expect(page.locator("article").getByText(followUp, { exact: true })).toBeVisible();
    await expect(page.getByText("Launch plan ready.", { exact: true })).toBeVisible();
    await expect(page.getByText("Four-week checklist ready.", { exact: true })).toBeVisible();

    await page.route(`**/api/v1/workflows/${followUpId}/thread`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed, followUpResponse]),
      }),
    );
    await page.route(`**/api/v1/workflows/${followUpId}`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(followUpResponse),
      }),
    );
    await page.reload();
    await expect(page.locator("article").getByText(brief, { exact: true })).toBeVisible();
    await expect(page.locator("article").getByText(followUp, { exact: true })).toBeVisible();
    await expect(page.getByTestId(`models-usage-${pending.id}`)).toBeVisible();
    await expect(page.getByTestId(`models-usage-${followUpId}`)).toBeVisible();
  });

  test("live updates reconnect from the last persisted event", async ({ page }) => {
    const brief = "Prepare a launch-readiness brief for a new region.";
    const pending = pendingWorkflow(brief);
    const running = {
      ...completedWorkflow(brief),
      status: "running",
      final_result: {},
      completed_at: null,
      nodes: completedWorkflow(brief).nodes.map((node, index) => ({
        ...node,
        status: index === 0 ? "running" : "waiting",
        attempts: 0,
        result: {},
      })),
    };
    const completed = completedWorkflow(brief);
    const replayCursor = "10000000-0000-4000-8000-000000000001";
    let streamAttempts = 0;

    await page.route("**/api/v1/tasks/generative?wait=false", (route) =>
      route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify(pending),
      }),
    );
    await page.route(`**/api/v1/workflows/${pending.id}/events**`, (route) => {
      streamAttempts += 1;
      if (streamAttempts === 1) {
        return route.fulfill({
          status: 200,
          contentType: "text/event-stream",
          body:
            `event: snapshot\ndata: ${JSON.stringify({ event: null, workflow: pending })}\n\n` +
            workflowEventFrame("team_designed", running, "1"),
        });
      }

      expect(route.request().headers()["last-event-id"]).toBe(replayCursor);
      expect(new URL(route.request().url()).searchParams.get("after")).toBe(replayCursor);
      return route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body:
          `event: snapshot\ndata: ${JSON.stringify({ event: null, workflow: running })}\n\n` +
          workflowEventFrame("workflow_completed", completed, "2"),
      });
    });

    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });
    await page.getByTestId("request-input").fill(brief);
    await page.getByTestId("assign-work").click();

    await expect(page.getByText("Reconnecting live updates…", { exact: true })).toBeVisible();
    await expect(page.getByText(/(Result|Simulation) ready/)).toBeVisible({ timeout: 30_000 });
    expect(streamAttempts).toBe(2);
  });

  test("a durable run can be cancelled while its team is being designed", async ({ page }) => {
    const brief = "Map the risks for a regional product launch.";
    const pending = pendingWorkflow(brief);
    const stopping = { ...pending, cancel_requested: true };
    const cancelled = {
      ...stopping,
      status: "cancelled",
      error: "cancelled on request",
      completed_at: new Date().toISOString(),
    };
    let releaseStream: () => void = () => undefined;
    const streamGate = new Promise<void>((resolve) => {
      releaseStream = resolve;
    });

    await page.route("**/api/v1/tasks/generative?wait=false", (route) =>
      route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify(pending),
      }),
    );
    await page.route(`**/api/v1/workflows/${pending.id}/events**`, async (route) => {
      await streamGate;
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: workflowStream(stopping, [
          { eventType: "workflow_cancelled", workflow: cancelled },
        ]),
      });
    });
    await page.route(`**/api/v1/workflows/${pending.id}/cancel`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(stopping),
      }),
    );

    await page.goto("/office");
    await expect(page.getByTestId("command-form")).toBeVisible({ timeout: 30_000 });
    await page.getByTestId("request-input").fill(brief);
    await page.getByTestId("assign-work").click();
    await expect(page.getByText("Designing your specialist team", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Cancel run" }).click();
    await expect(page.getByText("Stopping this run", { exact: true })).toBeVisible();
    releaseStream();
    await expect(page.getByText("Run cancelled", { exact: true })).toBeVisible();
  });

  test("usage and billing summarizes recorded spend and opens a recent run", async ({ page }) => {
    const completed = completedWorkflow(
      "Create a cost-aware launch plan for a regional product rollout.",
    );
    let rollingSpend = 1.25;
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          workflow_count: 1,
          attempt_count: 3,
          total_cost_usd: completed.total_cost_usd,
          token_totals: { input: 485000, output: 12750, total: 497750 },
          slowest_agent: {
            agent_id: "market-researcher",
            node_key: "market-researcher",
            workflow_id: completed.id,
            provider: "openai",
            model: "openai:gpt-4o-mini",
            latency_ms: 2460,
          },
          retry_counts: { "market-researcher": 2 },
          failing_providers: { google: 1 },
        }),
      }),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          operator_id: "operator",
          rate_limit: 60,
          rate_remaining: 58,
          rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
          budget_cap_usd: 5,
          budget_spent_usd: rollingSpend,
          budget_window_hours: 24,
        }),
      }),
    );
    await page.route(`**/api/v1/workflows/${completed.id}/thread`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route(`**/api/v1/workflows/${completed.id}`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(completed),
      }),
    );

    await page.goto("/office");
    await expect(page.getByTestId("tab-billing")).toHaveText("Usage & billing");
    await page.getByTestId("tab-billing").click();

    const billing = page.getByTestId("usage-billing");
    await expect(page.getByTestId("brand")).toHaveText("Usage & billing");
    await expect(billing).toBeVisible();
    await expect(page.getByTestId("billing-total-spend")).toContainText("$0.00009301");
    await expect(page.getByTestId("billing-average-cost")).toContainText("$0.00009301");
    await expect(page.getByTestId("billing-total-tokens")).toContainText("497,750");
    await expect(page.getByTestId("billing-attempts")).toContainText("3");
    const budget = page.getByTestId("billing-budget");
    await expect(budget).toContainText("$1.2500");
    await expect(budget.getByRole("progressbar", { name: "Rolling budget used" })).toHaveAttribute(
      "aria-valuenow",
      "25",
    );
    await expect(billing.getByText(completed.request, { exact: true })).toBeVisible();
    await expect(billing.getByText("market-researcher", { exact: true }).first()).toBeVisible();
    await expect(billing.getByText("google", { exact: true }).first()).toBeVisible();
    await expect(billing.getByText(/provider invoices/i)).toBeVisible();

    const accessibility = await new AxeBuilder({ page }).include("[data-testid='usage-billing']").analyze();
    expect(
      accessibility.violations.filter((violation) =>
        ["serious", "critical"].includes(violation.impact ?? ""),
      ),
    ).toEqual([]);

    rollingSpend = 2.5;
    await billing.getByRole("button", { name: "Refresh usage" }).click();
    await expect(budget).toContainText("$2.5000");

    await billing.getByRole("button", { name: "View run details" }).click();
    await expect(page.getByTestId("brand")).toHaveText("Runs");
    await expect(page.getByTestId("workflow-status")).toHaveAttribute(
      "data-status",
      "completed",
    );
    await expect(page).toHaveURL(new RegExp(`workflow=${completed.id}`));
  });

  test("usage and billing leaves its skeleton when one source stops responding", async ({
    page,
  }) => {
    const completed = completedWorkflow("Keep available billing data visible after a timeout.");
    let releaseMetrics: () => void = () => undefined;
    const metricsGate = new Promise<void>((resolve) => {
      releaseMetrics = resolve;
    });

    await page.route("**/api/v1/metrics", async (route) => {
      await metricsGate;
      await route
        .fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            workflow_count: 1,
            attempt_count: 1,
            total_cost_usd: completed.total_cost_usd,
            token_totals: { input: 10, output: 5, total: 15 },
            slowest_agent: null,
            retry_counts: {},
            failing_providers: {},
          }),
        })
        .catch(() => undefined);
    });
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          operator_id: "operator",
          rate_limit: 60,
          rate_remaining: 58,
          rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
          budget_cap_usd: 5,
          budget_spent_usd: 1.25,
          budget_window_hours: 24,
        }),
      }),
    );

    try {
      await page.goto("/office");
      await page.getByTestId("tab-billing").click();
      await expect(page.getByTestId("billing-loading")).toBeVisible();

      await expect(page.getByTestId("billing-loading")).toHaveCount(0, {
        timeout: 15_000,
      });
      await expect(page.getByText("Usage summary unavailable", { exact: true })).toBeVisible();
      await expect(page.getByText(completed.request, { exact: true })).toBeVisible();
      await expect(page.getByTestId("billing-budget")).toContainText("$1.2500");
      await expect(
        page.getByText(
          "Some usage details could not be updated. Available recorded values are still shown.",
          { exact: true },
        ),
      ).toBeVisible();
      await expect(page.getByRole("button", { name: "Refresh usage" })).toBeEnabled();
    } finally {
      releaseMetrics();
    }
  });

  test("usage and billing offers a working retry when every source fails", async ({ page }) => {
    let failing = true;
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill(
        failing
          ? {
              status: 503,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Metrics unavailable" }),
            }
          : {
              status: 200,
              contentType: "application/json",
              body: JSON.stringify({
                workflow_count: 0,
                attempt_count: 0,
                total_cost_usd: 0,
                token_totals: { input: 0, output: 0, total: 0 },
                slowest_agent: null,
                retry_counts: {},
                failing_providers: {},
              }),
            },
      ),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill(
        failing
          ? {
              status: 503,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Runs unavailable" }),
            }
          : { status: 200, contentType: "application/json", body: "[]" },
      ),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill(
        failing
          ? {
              status: 503,
              contentType: "application/json",
              body: JSON.stringify({ detail: "Limits unavailable" }),
            }
          : {
              status: 200,
              contentType: "application/json",
              body: JSON.stringify({
                operator_id: "operator",
                rate_limit: 60,
                rate_remaining: 60,
                rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
                budget_cap_usd: null,
                budget_spent_usd: 0,
                budget_window_hours: 24,
              }),
            },
      ),
    );

    await page.goto("/office");
    await page.getByTestId("tab-billing").click();
    await expect(
      page.getByText(
        "Usage and cost data could not be loaded. Check the Agent Mesh API, then try again.",
        { exact: true },
      ),
    ).toBeVisible();
    await expect(page.getByTestId("billing-loading")).toHaveCount(0);

    failing = false;
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByText("No usage recorded yet", { exact: true })).toBeVisible();
    await expect(page.getByTestId("billing-budget")).toContainText("No cap set");
    await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  });

  test("usage totals survive a recent-runs failure and no-cap spend stays honest", async ({
    page,
  }) => {
    const completed = completedWorkflow("Audit a partial billing response.");
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          workflow_count: 1,
          attempt_count: 2,
          total_cost_usd: completed.total_cost_usd,
          token_totals: { input: 340, output: 145, total: 485 },
          slowest_agent: null,
          retry_counts: {},
          failing_providers: {},
        }),
      }),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Recent runs unavailable" }),
      }),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          operator_id: "operator",
          rate_limit: 60,
          rate_remaining: 58,
          rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
          budget_cap_usd: null,
          budget_spent_usd: 0,
          budget_window_hours: 24,
        }),
      }),
    );

    await page.goto("/office");
    await page.getByTestId("tab-billing").click();

    await expect(page.getByTestId("billing-total-spend")).toContainText("$0.00009301");
    await expect(page.getByText("Recent run costs unavailable", { exact: true })).toBeVisible();
    const budget = page.getByTestId("billing-budget");
    await expect(budget).toContainText("No cap set");
    await expect(budget).toContainText("rolling spend is reported when a cap is active");
    await expect(budget).not.toContainText("$0.0000");
  });

  test("a metrics failure keeps run costs without reporting false zero signals", async ({ page }) => {
    const completed = completedWorkflow("Keep the recent ledger when metrics are unavailable.");
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Metrics unavailable" }),
      }),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          operator_id: "operator",
          rate_limit: 60,
          rate_remaining: 58,
          rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
          budget_cap_usd: 5,
          budget_spent_usd: 1.25,
          budget_window_hours: 24,
        }),
      }),
    );

    await page.goto("/office");
    await page.getByTestId("tab-billing").click();

    await expect(page.getByText("Usage summary unavailable", { exact: true })).toBeVisible();
    await expect(page.getByText(completed.request, { exact: true })).toBeVisible();
    await expect(page.getByRole("complementary", { name: "Cost signals" })).toHaveCount(0);
    await expect(page.getByText("No retry activity", { exact: true })).toHaveCount(0);
  });

  test("usage and billing has an honest empty state", async ({ page }) => {
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          workflow_count: 0,
          attempt_count: 0,
          total_cost_usd: 0,
          token_totals: { input: 0, output: 0, total: 0 },
          slowest_agent: null,
          retry_counts: {},
          failing_providers: {},
        }),
      }),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: "[]",
      }),
    );
    await page.route("**/api/v1/me/limits", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          operator_id: "operator",
          rate_limit: 60,
          rate_remaining: 58,
          rate_reset_at: Math.floor(Date.now() / 1000) + 3600,
          budget_cap_usd: 1,
          budget_spent_usd: 1.2,
          budget_window_hours: 24,
        }),
      }),
    );

    await page.goto("/office");
    await page.getByTestId("tab-billing").click();
    await expect(page.getByTestId("usage-billing")).toBeVisible();
    await expect(page.getByText("No usage recorded yet", { exact: true })).toBeVisible();
    await expect(page.getByTestId("billing-budget")).toContainText("Budget reached");
  });

  test("mobile navigation and task controls do not overflow", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const completed = completedWorkflow("Review recorded spend on a mobile viewport.");
    await page.route("**/api/v1/metrics", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          workflow_count: 1,
          attempt_count: 2,
          total_cost_usd: completed.total_cost_usd,
          token_totals: { input: 340, output: 145, total: 485 },
          slowest_agent: null,
          retry_counts: {},
          failing_providers: {},
        }),
      }),
    );
    await page.route("**/api/v1/workflows?limit=50", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.goto("/office");
    await expect(page.getByTestId("brand")).toHaveText("Tasks");

    const menu = page.getByRole("button", { name: "Open navigation" });
    await expect(menu).toHaveAttribute("aria-expanded", "false");
    await menu.click();
    await expect(page.getByRole("button", { name: "Close navigation" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    await expect(page.getByRole("navigation", { name: "Mobile navigation" })).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(page.getByRole("navigation", { name: "Mobile navigation" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Open navigation" })).toBeFocused();
    await page.getByRole("button", { name: "Open navigation" }).click();

    await page.getByRole("button", { name: "Usage & billing", exact: true }).click();
    await expect(page.getByTestId("brand")).toHaveText("Usage & billing");
    await expect(page.getByTestId("usage-billing")).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Mobile navigation" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "New task" })).toHaveCount(1);
    await expect(
      page.getByRole("alert").filter({ hasText: "Couldn’t reach the Agent Mesh API" }),
    ).toHaveCount(0);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test("completed chat model and cost details fit a mobile viewport", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const completed = completedWorkflow("Summarize the launch research for mobile review.");
    await page.route(`**/api/v1/workflows/${completed.id}/thread`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify([completed]),
      }),
    );
    await page.route(`**/api/v1/workflows/${completed.id}`, (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(completed),
      }),
    );

    await page.goto(`/office?workflow=${completed.id}`);
    const usage = page.getByTestId(`models-usage-${completed.id}`);
    await usage.getByText("Models & usage", { exact: true }).click();
    await expect(usage.getByText("Fallback from google:gemini-pro-latest")).toBeVisible();

    const mobileValues = usage.locator(".cost-table td > .cost-cell-value");
    expect(await mobileValues.count()).toBeGreaterThan(0);
    expect(
      await mobileValues.evaluateAll((values) =>
        values.every((value) => getComputedStyle(value).gridColumnStart === "2"),
      ),
    ).toBe(true);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
