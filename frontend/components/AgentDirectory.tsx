"use client";

import { Search, X } from "lucide-react";
import { useId, useMemo, useState } from "react";

import { ProviderIcon, providerIdFromModel } from "@/components/ProviderIcon";
import type { AgentOfficeView, AgentSummary } from "@/lib/types";

type StatusFilter = "all" | "active" | "disabled" | "working";
type DirectoryEntry = { agent: AgentSummary; office: AgentOfficeView | null };

function capabilityLabel(capability: string): string {
  return capability.replace(".", " · ").replaceAll("_", " ");
}

function runtimeLabel(entry: DirectoryEntry): string {
  if (!entry.agent.enabled) return "disabled";
  return entry.office?.presence.status ?? "active";
}

function statusTone(entry: DirectoryEntry): string {
  const status = runtimeLabel(entry);
  if (status === "working" || status === "thinking") return "info";
  if (status === "waiting" || status === "blocked") return "warn";
  if (status === "failed" || status === "offline") return "err";
  if (status === "active" || status === "idle") return "ok";
  return "";
}

function matchesStatus(entry: DirectoryEntry, filter: StatusFilter): boolean {
  if (filter === "all") return true;
  if (filter === "disabled") return !entry.agent.enabled;
  if (filter === "working") {
    return ["thinking", "working"].includes(entry.office?.presence.status ?? "");
  }
  return entry.agent.enabled;
}

export function AgentDirectory({
  agents,
  officeAgents,
  capabilities,
  busyAgent,
  bindingBusy,
  loadState,
  modelOptions,
  onToggleEnabled,
  onSaveBinding,
  onOpen,
  onRetry,
}: {
  agents: AgentSummary[];
  officeAgents: AgentOfficeView[];
  capabilities: string[];
  busyAgent: string | null;
  bindingBusy: string | null;
  loadState: "idle" | "loading" | "ready" | "error";
  modelOptions: { id: string; label: string }[];
  onToggleEnabled: (agent: AgentSummary) => void;
  onSaveBinding: (agentId: string, preferredModel: string | null) => void;
  onOpen: (agentId: string, trigger: HTMLButtonElement) => void;
  onRetry: () => void;
}) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [capability, setCapability] = useState("all");
  const searchId = useId();
  const statusId = useId();
  const capabilityId = useId();

  const entries = useMemo(() => {
    const officeById = new Map(officeAgents.map((item) => [item.agent.id, item]));
    const merged = new Map<string, DirectoryEntry>();
    for (const agent of agents) {
      merged.set(agent.id, { agent, office: officeById.get(agent.id) ?? null });
    }
    for (const office of officeAgents) {
      if (!merged.has(office.agent.id)) {
        merged.set(office.agent.id, { agent: office.agent, office });
      }
    }
    return [...merged.values()].sort((left, right) =>
      left.agent.name.localeCompare(right.agent.name),
    );
  }, [agents, officeAgents]);

  const availableCapabilities = useMemo(
    () =>
      [...new Set([...capabilities, ...entries.flatMap((entry) => entry.agent.capabilities)])].sort(),
    [capabilities, entries],
  );
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const filtered = useMemo(
    () =>
      entries.filter((entry) => {
        const searchText = [
          entry.agent.name,
          entry.agent.id,
          entry.agent.description,
          entry.agent.preferred_model ?? "auto",
          entry.agent.preferred_provider ?? "",
          ...entry.agent.capabilities,
        ]
          .join(" ")
          .toLocaleLowerCase();
        return (
          (!normalizedQuery || searchText.includes(normalizedQuery)) &&
          matchesStatus(entry, status) &&
          (capability === "all" || entry.agent.capabilities.includes(capability))
        );
      }),
    [capability, entries, normalizedQuery, status],
  );

  const filtersActive = Boolean(query.trim() || status !== "all" || capability !== "all");
  const clearFilters = () => {
    setQuery("");
    setStatus("all");
    setCapability("all");
  };

  return (
    <section
      className="panel agent-directory"
      data-testid="agent-registry"
      aria-busy={loadState === "loading"}
    >
      <div className="agent-directory-heading">
        <div>
          <h2 className="panel-title">Agent directory</h2>
          <p className="muted">
            Find a specialist, review current work, and manage its workspace assignment.
          </p>
        </div>
        <p className="agent-directory-count" role="status" aria-live="polite">
          {filtered.length} of {entries.length} agents
        </p>
      </div>

      <div className="agent-directory-filters" role="search" aria-label="Filter agents">
        <label className="field agent-directory-search" htmlFor={searchId}>
          <span>Search agents</span>
          <span className="agent-directory-search-control">
            <Search size={16} aria-hidden />
            <input
              id={searchId}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Name, capability, or model"
              data-testid="agent-search"
            />
          </span>
        </label>
        <label className="field" htmlFor={statusId}>
          <span>Status</span>
          <select
            id={statusId}
            value={status}
            onChange={(event) => setStatus(event.target.value as StatusFilter)}
            data-testid="agent-status-filter"
          >
            <option value="all">All statuses</option>
            <option value="active">Enabled</option>
            <option value="working">Working now</option>
            <option value="disabled">Disabled</option>
          </select>
        </label>
        <label className="field" htmlFor={capabilityId}>
          <span>Capability</span>
          <select
            id={capabilityId}
            value={capability}
            onChange={(event) => setCapability(event.target.value)}
            data-testid="agent-capability-filter"
          >
            <option value="all">All capabilities</option>
            {availableCapabilities.map((item) => (
              <option key={item} value={item}>
                {capabilityLabel(item)}
              </option>
            ))}
          </select>
        </label>
        {filtersActive && (
          <button type="button" className="px-btn ghost agent-directory-clear" onClick={clearFilters}>
            <X size={15} aria-hidden />
            Clear filters
          </button>
        )}
      </div>

      {agents.length === 0 && (loadState === "idle" || loadState === "loading") ? (
        <div className="empty-state agent-directory-empty" role="status">
          <h3>Loading agents…</h3>
          <p>Checking the registered specialists and their current work.</p>
        </div>
      ) : entries.length === 0 && loadState === "error" ? (
        <div className="empty-state agent-directory-empty">
          <h3>Agent directory is unavailable</h3>
          <p>The workspace could not load the roster. Existing agent settings are unchanged.</p>
          <button type="button" className="px-btn" onClick={onRetry}>
            Try again
          </button>
        </div>
      ) : entries.length === 0 ? (
        <div className="empty-state agent-directory-empty">
          <h3>No agents enrolled</h3>
          <p>Enroll a specialist from Developer tools to add it to this directory.</p>
        </div>
      ) : filtered.length === 0 ? (
        <div className="empty-state agent-directory-empty">
          <h3>No agents match these filters</h3>
          <p>Try another name, status, or capability.</p>
          <button type="button" className="px-btn" onClick={clearFilters}>
            Clear filters
          </button>
        </div>
      ) : (
        <div className="agent-directory-list" role="list">
          {filtered.map((entry) => {
            const { agent, office } = entry;
            const providerId = providerIdFromModel(agent.preferred_model);
            const currentWork = office?.presence.current_task || office?.presence.detail;
            const displayStatus = runtimeLabel(entry);
            const preferredModelUnavailable = Boolean(
              agent.preferred_model &&
                !modelOptions.some((option) => option.id === agent.preferred_model),
            );
            return (
              <article
                key={agent.id}
                className="agent-directory-row"
                role="listitem"
                data-testid={`registry-row-${agent.id}`}
              >
                <div className="agent-directory-identity">
                  <div className="agent-directory-name-line">
                    <h3>{agent.name}</h3>
                    <span
                      className={`pill ${statusTone(entry)}`}
                      data-testid={`registry-status-${agent.id}`}
                      data-status={agent.enabled ? "active" : "disabled"}
                    >
                      {displayStatus.replaceAll("_", " ")}
                    </span>
                  </div>
                  <p>{agent.description || "No description provided."}</p>
                  <span className="meta">{agent.id}</span>
                </div>
                <div
                  className="agent-directory-capabilities"
                  data-testid={`registry-capabilities-${agent.id}`}
                >
                  <span className="agent-directory-label">Capabilities</span>
                  <div>
                    {agent.capabilities.length > 0 ? (
                      agent.capabilities.map((item) => (
                        <span key={item} className="chip" data-capability={item}>
                          {capabilityLabel(item)}
                        </span>
                      ))
                    ) : (
                      <span className="muted">None listed</span>
                    )}
                  </div>
                </div>
                <div className="agent-directory-work">
                  <span className="agent-directory-label">Current work</span>
                  <strong>{currentWork || (agent.enabled ? "Ready for work" : "Unavailable")}</strong>
                  {office && office.inbox_unread > 0 && (
                    <span className="meta">{office.inbox_unread} unread messages</span>
                  )}
                </div>
                <label className="field agent-directory-model">
                  <span>Model</span>
                  <span className="agent-directory-model-control">
                    {providerId && <ProviderIcon providerId={providerId} size={16} />}
                    <select
                      value={agent.preferred_model ?? ""}
                      disabled={bindingBusy === agent.id}
                      aria-busy={bindingBusy === agent.id}
                      onChange={(event) => onSaveBinding(agent.id, event.target.value || null)}
                      data-testid={`agent-model-${agent.id}`}
                    >
                      <option value="">Auto</option>
                      {preferredModelUnavailable && agent.preferred_model && (
                        <option value={agent.preferred_model} disabled>
                          {agent.preferred_model} · Unavailable
                        </option>
                      )}
                      {modelOptions.map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </span>
                  <span className="meta">{agent.preferred_model || "Auto"}</span>
                </label>
                <div className="agent-directory-actions">
                  <button
                    type="button"
                    className="px-btn"
                    disabled={busyAgent === agent.id}
                    aria-busy={busyAgent === agent.id}
                    onClick={() => onToggleEnabled(agent)}
                  >
                    {busyAgent === agent.id ? "Saving…" : agent.enabled ? "Disable" : "Enable"}
                  </button>
                  <button
                    type="button"
                    className="px-btn primary"
                    onClick={(event) => onOpen(agent.id, event.currentTarget)}
                    data-testid={`agent-details-${agent.id}`}
                  >
                    View details
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
