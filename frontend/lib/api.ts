import type {
  AgentEnrollment,
  AgentMailbox,
  AgentMessage,
  AgentSummary,
  ArtifactView,
  BackendStatus,
  CapabilityCoverage,
  DecisionView,
  MemoryView,
  MetricsSummary,
  OfficeSnapshot,
  OperatorLimits,
  PlanPreview,
  ProviderActionResult,
  ProviderStatus,
  RoutingPolicy,
  RoutingStrategy,
  HarnessSnapshotView,
  LangsmithStatusView,
  McpServerCreate,
  McpServerView,
  McpToolView,
  NetworkEvent,
  TraceSpanView,
  WorkflowStreamEvent,
  WorkflowView,
} from "./types";
import { getSupabaseBrowserClient } from "./supabase/client";
import { isSupabaseConfigured } from "./supabase/config";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const OPERATOR_STORAGE_KEY = "agentorch.operatorId";
const SESSION_STORAGE_KEY = "agent-mesh-session";
/** Set when the user completes /login (Google or local operator). */
const WORKSPACE_AUTH_KEY = "agent-mesh-workspace-auth";

export function getSessionToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.sessionStorage.getItem(SESSION_STORAGE_KEY);
}

export function setSessionToken(token: string | null): void {
  if (typeof window === "undefined") {
    return;
  }
  if (token) {
    window.sessionStorage.setItem(SESSION_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
  }
}

export function getOperatorId(): string {
  if (typeof window === "undefined") {
    return "operator";
  }
  const stored = window.localStorage.getItem(OPERATOR_STORAGE_KEY);
  return (stored?.trim() || "operator").slice(0, 64);
}

export function setOperatorId(value: string): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(OPERATOR_STORAGE_KEY, value.trim().slice(0, 64) || "operator");
}

/** True after a successful pass through /login. */
export function isWorkspaceAuthed(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  if (getSessionToken()) {
    return true;
  }
  return window.localStorage.getItem(WORKSPACE_AUTH_KEY) === "1";
}

export function markWorkspaceAuthed(): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(WORKSPACE_AUTH_KEY, "1");
}

export function clearWorkspaceAuth(): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.removeItem(WORKSPACE_AUTH_KEY);
  setSessionToken(null);
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** FastAPI validation errors arrive as a list of {loc, msg}; show them as "field: message". */
export function describeErrorDetail(detail: unknown): string {
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    const lines = detail.map((item) => {
      if (item && typeof item === "object" && "msg" in item) {
        const { loc, msg } = item as { loc?: unknown; msg: unknown };
        const path = Array.isArray(loc) ? loc.filter((part) => part !== "body").join(".") : "";
        return path ? `${path}: ${String(msg)}` : String(msg);
      }
      return JSON.stringify(item);
    });
    return lines.join("; ");
  }
  return JSON.stringify(detail);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return requestAttempt<T>(path, init, true);
}

async function authenticationHeaders(): Promise<Record<string, string>> {
  if (isSupabaseConfigured()) {
    const supabase = getSupabaseBrowserClient();
    if (!supabase) {
      return {};
    }
    const { data, error } = await supabase.auth.getSession();
    if (error) {
      throw new ApiError("Could not read the Supabase session", 401);
    }
    return data.session?.access_token
      ? { Authorization: `Bearer ${data.session.access_token}` }
      : {};
  }

  const session = getSessionToken();
  return session
    ? { Authorization: `Bearer ${session}` }
    : { "X-Operator-Id": getOperatorId() };
}

async function requestAttempt<T>(
  path: string,
  init: RequestInit | undefined,
  canRefresh: boolean,
): Promise<T> {
  const authHeaders = await authenticationHeaders();
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...(init?.headers ?? {}),
    },
  });
  if (response.status === 401 && canRefresh && isSupabaseConfigured()) {
    const supabase = getSupabaseBrowserClient();
    const { data } = (await supabase?.auth.refreshSession()) ?? { data: { session: null } };
    if (data.session) {
      return requestAttempt<T>(path, init, false);
    }
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (body.detail !== undefined) {
        detail = describeErrorDetail(body.detail);
      }
    } catch {
      detail = await response.text();
    }
    throw new ApiError(detail, response.status);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export type SignedInUser = {
  id: string;
  email: string;
  display_name: string | null;
  picture_url: string | null;
};

export async function loginWithGoogle(idToken: string): Promise<SignedInUser> {
  const result = await request<{ user: SignedInUser; session_token: string }>(
    "/api/v1/auth/google",
    {
      method: "POST",
      body: JSON.stringify({ id_token: idToken }),
    },
  );
  setSessionToken(result.session_token);
  return result.user;
}

export async function registerWithPassword(input: {
  email: string;
  password: string;
  display_name?: string;
}): Promise<SignedInUser> {
  const result = await request<{ user: SignedInUser; session_token: string }>(
    "/api/v1/auth/register",
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
  setSessionToken(result.session_token);
  return result.user;
}

export async function loginWithPassword(input: {
  email: string;
  password: string;
}): Promise<SignedInUser> {
  const result = await request<{ user: SignedInUser; session_token: string }>(
    "/api/v1/auth/login",
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
  setSessionToken(result.session_token);
  return result.user;
}

export async function getCurrentUser(): Promise<SignedInUser> {
  return request<SignedInUser>("/api/v1/auth/me");
}

export async function logoutSession(): Promise<void> {
  try {
    await request<void>("/api/v1/auth/logout", { method: "POST" });
  } catch {
    // Supabase owns the browser session. A stale/unreachable API must not trap the
    // user in the UI when they explicitly request local sign-out.
  } finally {
    if (isSupabaseConfigured()) {
      await getSupabaseBrowserClient()?.auth.signOut({ scope: "local" });
    }
    clearWorkspaceAuth();
  }
}

export async function fetchBackendStatus(): Promise<BackendStatus> {
  try {
    const response = await fetch(`${API_BASE}/readyz`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (response.status !== 200 && response.status !== 503) {
      return { reachable: false, error: `Unexpected status ${response.status}` };
    }
    const body = (await response.json()) as { status: string };
    return { reachable: true, status: body.status };
  } catch (error) {
    return {
      reachable: false,
      error: error instanceof Error ? error.message : "Unknown error",
    };
  }
}

export async function getOperatorLimits(): Promise<OperatorLimits> {
  return request<OperatorLimits>("/api/v1/me/limits");
}

export async function listAgents(options?: { includeDisabled?: boolean }): Promise<AgentSummary[]> {
  const query = options?.includeDisabled ? "?include_disabled=true" : "";
  return request<AgentSummary[]>(`/api/v1/agents${query}`);
}

export async function enrollAgent(body: AgentEnrollment): Promise<AgentSummary> {
  return request<AgentSummary>("/api/v1/agents", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function setAgentEnabled(agentId: string, enabled: boolean): Promise<AgentSummary> {
  return request<AgentSummary>(`/api/v1/agents/${encodeURIComponent(agentId)}`, {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
}

export async function listCapabilities(): Promise<CapabilityCoverage[]> {
  return request<CapabilityCoverage[]>("/api/v1/capabilities");
}

export async function listProviders(): Promise<ProviderStatus[]> {
  return request<ProviderStatus[]>("/api/v1/providers");
}

export async function connectProvider(
  providerId: string,
  apiKey: string,
): Promise<ProviderActionResult> {
  return request<ProviderActionResult>(`/api/v1/providers/${providerId}/connect`, {
    method: "POST",
    body: JSON.stringify({ api_key: apiKey }),
  });
}

export async function testProvider(providerId: string): Promise<ProviderActionResult> {
  return request<ProviderActionResult>(`/api/v1/providers/${providerId}/test`, {
    method: "POST",
  });
}

export async function refreshProviderModels(
  providerId: string,
): Promise<ProviderActionResult> {
  return request<ProviderActionResult>(`/api/v1/providers/${providerId}/refresh-models`, {
    method: "POST",
  });
}

export async function disconnectProvider(
  providerId: string,
): Promise<ProviderActionResult> {
  return request<ProviderActionResult>(`/api/v1/providers/${providerId}/disconnect`, {
    method: "DELETE",
  });
}

export async function getRoutingPolicy(): Promise<RoutingPolicy> {
  return request<RoutingPolicy>("/api/v1/providers/routing-policy");
}

export async function updateRoutingPolicy(body: RoutingPolicy): Promise<RoutingPolicy> {
  return request<RoutingPolicy>("/api/v1/providers/routing-policy", {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export async function submitTask(body: {
  request: string;
  max_cost_usd: number | null;
  require_approval: boolean;
  agent_ids: string[] | null;
  routing_strategy: RoutingStrategy;
  shared_model: string | null;
  model_overrides: Record<string, string>;
  parent_workflow_id?: string | null;
}): Promise<WorkflowView> {
  return request<WorkflowView>("/api/v1/tasks?wait=false", {
    method: "POST",
    body: JSON.stringify({
      request: body.request,
      max_cost_usd: body.max_cost_usd,
      require_approval: body.require_approval,
      agent_ids: body.agent_ids,
      routing_strategy: body.routing_strategy,
      shared_model: body.shared_model,
      model_overrides: body.model_overrides,
      parent_workflow_id: body.parent_workflow_id ?? null,
    }),
  });
}

export async function previewPlan(body: {
  request: string;
  agent_ids: string[] | null;
}): Promise<PlanPreview> {
  return request<PlanPreview>("/api/v1/tasks/plan", {
    method: "POST",
    body: JSON.stringify({
      request: body.request,
      agent_ids: body.agent_ids,
    }),
  });
}

export async function getThread(id: string): Promise<WorkflowView[]> {
  return request<WorkflowView[]>(`/api/v1/workflows/${id}/thread`);
}

export async function submitGenerativeTask(body: {
  request: string;
  max_cost_usd: number | null;
}): Promise<WorkflowView> {
  // The durable workflow shell is returned before team design starts. Progress arrives
  // on the authenticated workflow event stream below.
  return request<WorkflowView>("/api/v1/tasks/generative?wait=false", {
    method: "POST",
    body: JSON.stringify({ request: body.request, max_cost_usd: body.max_cost_usd }),
  });
}

export async function setAgentModelBinding(
  agentId: string,
  preferredModel: string | null,
): Promise<AgentSummary> {
  return request<AgentSummary>(`/api/v1/agents/${encodeURIComponent(agentId)}/model-binding`, {
    method: "PATCH",
    body: JSON.stringify({ preferred_model: preferredModel }),
  });
}

export async function listWorkflows(limit = 50): Promise<WorkflowView[]> {
  return request<WorkflowView[]>(`/api/v1/workflows?limit=${limit}`);
}

export async function getWorkflow(id: string): Promise<WorkflowView> {
  return request<WorkflowView>(`/api/v1/workflows/${id}`);
}

type WorkflowEventStreamOptions = {
  signal?: AbortSignal;
  after?: string | null;
};

type RawWorkflowStreamFrame = {
  event?: NetworkEvent | null;
  workflow?: WorkflowView;
};

/**
 * Read authenticated server-sent workflow updates.
 *
 * Native EventSource cannot attach the Supabase bearer token, so this uses fetch and
 * parses the event stream incrementally. The generator ends when the server closes the
 * terminal stream and throws when a live stream is interrupted, allowing the caller to
 * reconnect with the last yielded cursor.
 */
export async function* streamWorkflowEvents(
  workflowId: string,
  options: WorkflowEventStreamOptions = {},
): AsyncGenerator<WorkflowStreamEvent, void, void> {
  const response = await openWorkflowEventStream(workflowId, options, true);
  if (!response.body) {
    throw new ApiError("Live workflow updates are unavailable in this browser", 502);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });

      let boundary = nextSseBoundary(buffer);
      while (boundary) {
        const block = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary.length);
        const event = parseWorkflowSseBlock(block);
        if (event) {
          yield event;
        }
        boundary = nextSseBoundary(buffer);
      }

      if (done) {
        const trailing = parseWorkflowSseBlock(buffer);
        if (trailing) {
          yield trailing;
        }
        return;
      }
    }
  } finally {
    try {
      await reader.cancel();
    } catch {
      // The server may already have closed a terminal stream.
    }
    reader.releaseLock();
  }
}

async function openWorkflowEventStream(
  workflowId: string,
  options: WorkflowEventStreamOptions,
  canRefresh: boolean,
): Promise<Response> {
  const authHeaders = await authenticationHeaders();
  const query = new URLSearchParams();
  if (options.after) {
    query.set("after", options.after);
  }
  const suffix = query.size > 0 ? `?${query.toString()}` : "";
  const response = await fetch(
    `${API_BASE}/api/v1/workflows/${encodeURIComponent(workflowId)}/events${suffix}`,
    {
      method: "GET",
      credentials: "include",
      cache: "no-store",
      signal: options.signal,
      headers: {
        Accept: "text/event-stream",
        ...(options.after ? { "Last-Event-ID": options.after } : {}),
        ...authHeaders,
      },
    },
  );

  if (response.status === 401 && canRefresh && isSupabaseConfigured()) {
    const supabase = getSupabaseBrowserClient();
    const { data } = (await supabase?.auth.refreshSession()) ?? { data: { session: null } };
    if (data.session) {
      return openWorkflowEventStream(workflowId, options, false);
    }
  }
  if (!response.ok) {
    throw await apiErrorFromResponse(response);
  }
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.toLowerCase().includes("text/event-stream")) {
    throw new ApiError("The server did not provide a workflow event stream", 502);
  }
  return response;
}

async function apiErrorFromResponse(response: Response): Promise<ApiError> {
  let detail = response.statusText;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (body.detail !== undefined) {
      detail = describeErrorDetail(body.detail);
    }
  } catch {
    // The status text remains the useful fallback when a proxy returns HTML or no body.
  }
  return new ApiError(detail || "Workflow stream request failed", response.status);
}

function nextSseBoundary(buffer: string): { index: number; length: number } | null {
  const candidates = [
    { index: buffer.indexOf("\r\n\r\n"), length: 4 },
    { index: buffer.indexOf("\n\n"), length: 2 },
    { index: buffer.indexOf("\r\r"), length: 2 },
  ].filter((candidate) => candidate.index >= 0);
  if (candidates.length === 0) {
    return null;
  }
  return candidates.reduce((earliest, candidate) =>
    candidate.index < earliest.index ? candidate : earliest,
  );
}

function parseWorkflowSseBlock(block: string): WorkflowStreamEvent | null {
  if (!block.trim()) {
    return null;
  }

  let id: string | null = null;
  let eventType = "message";
  const dataLines: string[] = [];
  for (const line of block.split(/\r\n|\r|\n/)) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }
    if (field === "data") {
      dataLines.push(value);
    } else if (field === "event") {
      eventType = value || "message";
    } else if (field === "id" && !value.includes("\0")) {
      id = value || null;
    }
  }
  if (dataLines.length === 0) {
    return null;
  }

  let frame: RawWorkflowStreamFrame;
  try {
    frame = JSON.parse(dataLines.join("\n")) as RawWorkflowStreamFrame;
  } catch {
    throw new ApiError("The workflow event stream returned malformed data", 502);
  }
  if (!frame || typeof frame !== "object" || !isWorkflowView(frame.workflow)) {
    throw new ApiError("The workflow event stream returned an invalid snapshot", 502);
  }
  const networkEvent = isNetworkEvent(frame.event) ? frame.event : null;
  return {
    id: id ?? networkEvent?.id ?? null,
    event_type: eventType === "message" ? (networkEvent?.event_type ?? eventType) : eventType,
    event: networkEvent,
    workflow: frame.workflow,
  };
}

function isWorkflowView(value: unknown): value is WorkflowView {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<WorkflowView>;
  return (
    typeof candidate.id === "string" &&
    typeof candidate.status === "string" &&
    Array.isArray(candidate.nodes) &&
    Array.isArray(candidate.edges)
  );
}

function isNetworkEvent(value: unknown): value is NetworkEvent {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<NetworkEvent>;
  return typeof candidate.id === "string" && typeof candidate.event_type === "string";
}

export async function cancelWorkflow(id: string): Promise<WorkflowView> {
  return request<WorkflowView>(`/api/v1/workflows/${id}/cancel`, { method: "POST" });
}

export async function controlNode(
  workflowId: string,
  nodeKey: string,
  action: "approve" | "reject" | "retry" | "skip",
  decision?: { reason?: string | null },
): Promise<WorkflowView> {
  return request<WorkflowView>(
    `/api/v1/workflows/${workflowId}/nodes/${nodeKey}/${action}?wait=false`,
    {
      method: "POST",
      body: JSON.stringify(decision ?? {}),
    },
  );
}

export async function getOffice(): Promise<OfficeSnapshot> {
  return request<OfficeSnapshot>("/api/v1/office");
}

export async function getInbox(agentId: string): Promise<AgentMessage[]> {
  return request<AgentMessage[]>(`/api/v1/messages?inbox=${encodeURIComponent(agentId)}`);
}

export async function getMailbox(agentId: string): Promise<AgentMailbox> {
  return request<AgentMailbox>(`/api/v1/agents/${encodeURIComponent(agentId)}/mailbox`);
}

export async function getMessage(messageId: string): Promise<AgentMessage> {
  return request<AgentMessage>(`/api/v1/messages/${encodeURIComponent(messageId)}`);
}

export async function getMemory(agentId: string): Promise<MemoryView[]> {
  return request<MemoryView[]>(`/api/v1/memory?agent_id=${encodeURIComponent(agentId)}`);
}

export async function listArtifacts(params?: {
  created_by?: string;
  workflow_id?: string;
  limit?: number;
}): Promise<ArtifactView[]> {
  const query = new URLSearchParams();
  if (params?.created_by) {
    query.set("created_by", params.created_by);
  }
  if (params?.workflow_id) {
    query.set("workflow_id", params.workflow_id);
  }
  if (params?.limit != null) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<ArtifactView[]>(`/api/v1/artifacts${suffix}`);
}

export async function getArtifact(artifactId: string): Promise<ArtifactView> {
  return request<ArtifactView>(`/api/v1/artifacts/${encodeURIComponent(artifactId)}`);
}

export async function listDecisions(params?: {
  agent_id?: string;
  workflow_id?: string;
  kind?: string;
  limit?: number;
}): Promise<DecisionView[]> {
  const query = new URLSearchParams();
  if (params?.agent_id) {
    query.set("agent_id", params.agent_id);
  }
  if (params?.workflow_id) {
    query.set("workflow_id", params.workflow_id);
  }
  if (params?.kind) {
    query.set("kind", params.kind);
  }
  if (params?.limit != null) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<DecisionView[]>(`/api/v1/decisions${suffix}`);
}

export async function getMetrics(): Promise<MetricsSummary> {
  return request<MetricsSummary>("/api/v1/metrics");
}

export async function listMcpServers(): Promise<McpServerView[]> {
  return request<McpServerView[]>("/api/v1/mcp/servers");
}

export async function createMcpServer(body: McpServerCreate): Promise<McpServerView> {
  return request<McpServerView>("/api/v1/mcp/servers", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function connectMcpServer(serverId: string): Promise<McpServerView> {
  return request<McpServerView>(
    `/api/v1/mcp/servers/${encodeURIComponent(serverId)}/connect`,
    { method: "POST" },
  );
}

export async function listMcpTools(serverId?: string): Promise<McpToolView[]> {
  const query = serverId ? `?server_id=${encodeURIComponent(serverId)}` : "";
  return request<McpToolView[]>(`/api/v1/mcp/tools${query}`);
}

export async function listHarnessExecutions(params?: {
  task_id?: string;
  node_key?: string;
  agent_id?: string;
  limit?: number;
}): Promise<HarnessSnapshotView[]> {
  const query = new URLSearchParams();
  if (params?.task_id) query.set("task_id", params.task_id);
  if (params?.node_key) query.set("node_key", params.node_key);
  if (params?.agent_id) query.set("agent_id", params.agent_id);
  if (params?.limit != null) query.set("limit", String(params.limit));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<HarnessSnapshotView[]>(`/api/v1/harness/executions${suffix}`);
}

export async function getLangsmithStatus(): Promise<LangsmithStatusView> {
  return request<LangsmithStatusView>("/api/v1/observability/langsmith");
}

export async function listLangsmithSpans(limit = 20): Promise<TraceSpanView[]> {
  return request<TraceSpanView[]>(
    `/api/v1/observability/langsmith/spans?limit=${encodeURIComponent(String(limit))}`,
  );
}

export { API_BASE };
