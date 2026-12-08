"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef } from "react";

import { ProviderIcon, providerIdFromModel } from "@/components/ProviderIcon";
import { formatWhen } from "@/lib/office";
import type {
  AgentMailbox,
  AgentOfficeView,
  AgentSummary,
  ArtifactView,
  MemoryView,
} from "@/lib/types";

function capabilityLabel(capability: string): string {
  return capability.replace(".", " · ").replaceAll("_", " ");
}

function formatBytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

export function AgentDrawer({
  agent,
  item,
  mailbox,
  memory,
  artifacts,
  loading,
  showAdvanced,
  onToggleAdvanced,
  onClose,
}: {
  agent: AgentSummary;
  item?: AgentOfficeView | null;
  mailbox: AgentMailbox | null;
  memory: MemoryView[];
  artifacts: ArtifactView[];
  loading: boolean;
  showAdvanced: boolean;
  onToggleAdvanced: () => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const descriptionId = useId();
  const providerId = providerIdFromModel(agent.preferred_model);
  const presence = item?.presence;
  const messageCount = mailbox
    ? mailbox.inbox.length + mailbox.sent.length + mailbox.archive.length
    : item?.inbox_unread ?? 0;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!dialog.open) dialog.showModal();
    const frame = window.requestAnimationFrame(() => closeRef.current?.focus());
    return () => {
      window.cancelAnimationFrame(frame);
      if (dialog.open) dialog.close();
    };
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="agent-dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      data-testid="agent-details-dialog"
    >
      <div className="agent-dialog-surface">
        <header className="agent-dialog-header">
          <div>
            <div className="agent-dialog-title-line">
              <h2 id={titleId}>{agent.name}</h2>
              <span className={`pill ${agent.enabled ? "ok" : "warn"}`}>
                {agent.enabled ? presence?.status ?? "active" : "disabled"}
              </span>
            </div>
            <p id={descriptionId}>{agent.description || "No description provided."}</p>
          </div>
          <button
            ref={closeRef}
            type="button"
            className="px-btn ghost agent-dialog-close"
            aria-label={`Close ${agent.name} details`}
            onClick={onClose}
          >
            <X size={17} aria-hidden />
            Close
          </button>
        </header>

        <div className="agent-dialog-body" aria-busy={loading}>
          {loading && (
            <p className="agent-dialog-loading" role="status">
              Loading agent workspace…
            </p>
          )}
          <section className="agent-dialog-section" aria-labelledby={`${titleId}-overview`}>
            <h3 id={`${titleId}-overview`}>Overview</h3>
            <dl className="agent-dialog-facts">
              <div><dt>Agent ID</dt><dd>{agent.id}</dd></div>
              <div><dt>Runtime</dt><dd>{agent.enabled ? presence?.status ?? "Ready" : "Disabled"}</dd></div>
              <div><dt>Messages</dt><dd>{loading ? "Loading…" : messageCount}</dd></div>
              <div><dt>Version</dt><dd>{agent.version ?? "Current"}</dd></div>
            </dl>
          </section>

          <section className="agent-dialog-section" aria-labelledby={`${titleId}-capabilities`}>
            <h3 id={`${titleId}-capabilities`}>Capabilities</h3>
            {agent.capabilities.length > 0 ? (
              <div className="agent-dialog-chips">
                {agent.capabilities.map((capability) => (
                  <span key={capability} className="chip">{capabilityLabel(capability)}</span>
                ))}
              </div>
            ) : <p className="muted">No capabilities listed.</p>}
          </section>

          <section className="agent-dialog-section" aria-labelledby={`${titleId}-work`}>
            <h3 id={`${titleId}-work`}>Current work</h3>
            <p className="agent-dialog-current-work">
              {presence?.current_task || presence?.detail || (agent.enabled ? "Ready for work" : "Unavailable")}
            </p>
            {(presence?.waiting_for || presence?.sending_to) && (
              <p className="meta">
                {presence.waiting_for ? `Waiting for ${presence.waiting_for}` : ""}
                {presence.waiting_for && presence.sending_to ? " · " : ""}
                {presence.sending_to ? `Sending to ${presence.sending_to}` : ""}
              </p>
            )}
          </section>

          <section className="agent-dialog-section" aria-labelledby={`${titleId}-model`}>
            <h3 id={`${titleId}-model`}>Model assignment</h3>
            <div className="agent-dialog-model">
              {providerId && <ProviderIcon providerId={providerId} size={20} />}
              <div>
                <strong>{agent.preferred_model ?? "Automatic routing"}</strong>
                <p className="meta">
                  {agent.model_strategy === "fixed" ? "Pinned model" : "Best available model"}
                </p>
              </div>
            </div>
          </section>

          <section className="agent-dialog-section" aria-labelledby={`${titleId}-artifacts`}>
            <div className="agent-dialog-section-heading">
              <h3 id={`${titleId}-artifacts`}>Artifacts</h3>
              <span className="meta">{artifacts.length}</span>
            </div>
            {loading ? <p className="muted">Loading artifacts…</p> : artifacts.length === 0 ? <p className="muted">No artifacts from this agent yet.</p> : (
              <ul className="agent-dialog-records">
                {artifacts.slice(0, 8).map((artifact) => (
                  <li key={artifact.id}>
                    <div>
                      <strong>{artifact.title}</strong>
                      <span className="meta">
                        {artifact.kind} · {formatBytes(artifact.size_bytes)} · {formatWhen(artifact.created_at)}
                      </span>
                    </div>
                    {artifact.content_type && <span className="pill">{artifact.content_type}</span>}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="agent-dialog-section" aria-labelledby={`${titleId}-memory`}>
            <div className="agent-dialog-section-heading">
              <h3 id={`${titleId}-memory`}>Memory</h3>
              <span className="meta">{memory.length}</span>
            </div>
            {loading ? <p className="muted">Loading memory…</p> : memory.length === 0 ? <p className="muted">No saved notes for this agent.</p> : (
              <ul className="agent-dialog-records">
                {memory.slice(0, 8).map((note) => (
                  <li key={note.id}>
                    <div><strong>{note.title}</strong><span className="meta">{formatWhen(note.created_at)}</span></div>
                    <span className="pill">{note.visibility}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="agent-dialog-section agent-dialog-more">
            <button type="button" className="advanced-toggle" onClick={onToggleAdvanced}>
              {showAdvanced ? "Hide operational details" : "Operational details"}
            </button>
            {showAdvanced && (
              <dl className="agent-dialog-facts agent-dialog-operational">
                <div><dt>Tools</dt><dd>{agent.tools.join(", ") || "None listed"}</dd></div>
                <div><dt>Supported models</dt><dd>{agent.supported_models?.join(", ") || "Any compatible model"}</dd></div>
                <div><dt>Max cost</dt><dd>{agent.max_cost_usd != null ? `$${agent.max_cost_usd.toFixed(2)}` : "Workspace default"}</dd></div>
                <div><dt>Timeout</dt><dd>{agent.timeout_seconds ? `${agent.timeout_seconds}s` : "Workspace default"}</dd></div>
              </dl>
            )}
          </section>
        </div>
      </div>
    </dialog>
  );
}
