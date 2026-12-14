"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  ApiError,
  connectMcpServer,
  createMcpServer,
  listMcpServers,
  listMcpTools,
} from "@/lib/api";
import type { McpServerView, McpToolView } from "@/lib/types";

const DEMO_DEFAULTS = {
  id: "mcp-demo",
  name: "Local demo MCP",
  endpoint: "http://localhost:8100",
};

export function McpServersPanel() {
  const [servers, setServers] = useState<McpServerView[]>([]);
  const [tools, setTools] = useState<McpToolView[]>([]);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "disabled" | "error">(
    "loading",
  );
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [serverId, setServerId] = useState(DEMO_DEFAULTS.id);
  const [name, setName] = useState(DEMO_DEFAULTS.name);
  const [endpoint, setEndpoint] = useState(DEMO_DEFAULTS.endpoint);

  const refresh = useCallback(async () => {
    setLoadState("loading");
    setMessage(null);
    try {
      const [nextServers, nextTools] = await Promise.all([listMcpServers(), listMcpTools()]);
      setServers(nextServers);
      setTools(nextTools);
      setLoadState("ready");
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 503) {
        setServers([]);
        setTools([]);
        setLoadState("disabled");
        setMessage(cause.message);
        return;
      }
      setLoadState("error");
      setMessage(cause instanceof Error ? cause.message : "Failed to load MCP servers");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function onRegister(event: FormEvent) {
    event.preventDefault();
    setBusy("register");
    setMessage(null);
    try {
      await createMcpServer({
        id: serverId.trim(),
        name: name.trim(),
        transport: "streamable_http",
        endpoint: endpoint.trim(),
        description: "Registered from Developer tools",
      });
      await refresh();
      setMessage(`Registered ${serverId.trim()}. Connect to discover tools.`);
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Registration failed");
    } finally {
      setBusy(null);
    }
  }

  async function onConnect(id: string) {
    setBusy(id);
    setMessage(null);
    try {
      const updated = await connectMcpServer(id);
      setMessage(
        `Connected ${updated.name} · ${updated.tool_count} tool${updated.tool_count === 1 ? "" : "s"}`,
      );
      await refresh();
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Connect failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel" data-testid="mcp-servers-panel" aria-labelledby="mcp-servers-title">
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="mcp-servers-title">
            MCP servers
          </h2>
          <p className="muted">
            Register allowlisted Model Context Protocol servers and discover tools for the harness.
          </p>
        </div>
        <button type="button" className="px-btn" disabled={busy !== null} onClick={() => void refresh()}>
          Refresh
        </button>
      </div>

      {loadState === "disabled" && (
        <p className="banner warn" role="status">
          MCP is disabled on the API. Set <code>MCP_ENABLED=true</code> and restart the backend.
        </p>
      )}
      {loadState === "error" && message && (
        <p className="banner warn" role="alert">
          {message}
        </p>
      )}
      {loadState === "ready" && message && (
        <p className="banner ok" role="status">
          {message}
        </p>
      )}

      {loadState !== "disabled" && (
        <form className="stack-gap" onSubmit={(event) => void onRegister(event)}>
          <div className="form-row" style={{ flexWrap: "wrap", gap: 12 }}>
            <label className="field">
              <span>Server id</span>
              <input
                value={serverId}
                onChange={(event) => setServerId(event.target.value)}
                required
                minLength={2}
                maxLength={64}
                pattern="[a-z0-9_-]+"
              />
            </label>
            <label className="field">
              <span>Name</span>
              <input value={name} onChange={(event) => setName(event.target.value)} required />
            </label>
            <label className="field" style={{ flex: 1, minWidth: 220 }}>
              <span>HTTP endpoint</span>
              <input
                value={endpoint}
                onChange={(event) => setEndpoint(event.target.value)}
                required
                placeholder="http://localhost:8100"
              />
            </label>
            <button type="submit" className="px-btn primary" disabled={busy !== null}>
              {busy === "register" ? "Registering…" : "Register server"}
            </button>
          </div>
          <p className="meta">
            Demo compose service defaults to <code>{DEMO_DEFAULTS.endpoint}</code> (
            <code>MCP_DEMO_PORT</code>).
          </p>
        </form>
      )}

      {loadState === "loading" && <p className="muted">Loading MCP registry…</p>}

      {loadState === "ready" && servers.length === 0 && (
        <p className="empty-inline">No MCP servers registered yet.</p>
      )}

      {servers.length > 0 && (
        <ul className="stack-gap" style={{ listStyle: "none", padding: 0, marginTop: 16 }}>
          {servers.map((server) => (
            <li key={server.id} className="provider-priority-row" data-testid={`mcp-server-${server.id}`}>
              <div>
                <strong>{server.name}</strong>
                <div className="meta">
                  {server.id} · {server.transport}
                  {server.endpoint ? ` · ${server.endpoint}` : ""}
                  {" · "}
                  {server.connection_status}
                  {" · "}
                  {server.tool_count} tools
                </div>
                {server.health_detail && <p className="meta">{server.health_detail}</p>}
              </div>
              <button
                type="button"
                className="px-btn"
                disabled={busy !== null}
                onClick={() => void onConnect(server.id)}
              >
                {busy === server.id ? "Connecting…" : "Connect & discover"}
              </button>
            </li>
          ))}
        </ul>
      )}

      {tools.length > 0 && (
        <details className="selection-reasons" style={{ marginTop: 16 }} open>
          <summary className="muted">Discovered tools ({tools.length})</summary>
          <ul>
            {tools.map((tool) => (
              <li key={`${tool.server_id}/${tool.name}`} className="step-meta">
                <code>
                  {tool.server_id}/{tool.name}
                </code>
                {tool.description ? ` — ${tool.description}` : ""}
                {tool.requires_approval ? " · approval required" : ""}
                {tool.read_only ? " · read-only" : " · write"}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
