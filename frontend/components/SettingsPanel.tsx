"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useMemo, useState, type CSSProperties } from "react";

import { AccountMenu } from "@/components/AccountMenu";
import { ProviderIcon } from "@/components/ProviderIcon";
import { ThemeToggle } from "@/components/ThemeToggle";

const ObservabilityPanel = dynamic(
  () => import("@/components/ObservabilityPanel").then((mod) => mod.ObservabilityPanel),
  { ssr: false, loading: () => null },
);
import { providerMeta, tierLabel } from "@/lib/providers";
import type {
  AgentSummary,
  OperatorLimits,
  ProviderStatus,
  RoutingPolicy,
} from "@/lib/types";

type ProviderAction = "connect" | "test" | "refresh" | "disconnect";

export type ProviderFeedback = {
  providerId: string | null;
  tone: "success" | "error";
  message: string;
};

type SettingsPanelProps = {
  actor: string;
  onActor: (value: string) => void;
  limits: OperatorLimits | null;
  providers: ProviderStatus[];
  providerKeys: Record<string, string>;
  onProviderKey: (id: string, value: string) => void;
  providerBusy: string | null;
  providerMessage?: string | null;
  providerFeedback?: ProviderFeedback | null;
  providerLoadState?: "loading" | "ready" | "error";
  onRetryProviders?: () => void;
  onProviderAction: (providerId: string, action: ProviderAction) => void;
  agents: AgentSummary[];
  modelOptions: { id: string; label: string }[];
  bindingBusy: string | null;
  onSaveBinding: (agentId: string, preferredModel: string | null) => void;
  routingPolicy: RoutingPolicy;
  configuredProviderIds: string[];
  catalogueModels: { id: string; providerLabel: string }[];
  policyBusy: boolean;
  onSavePolicy: (next: RoutingPolicy) => void;
  advancedOpen: boolean;
  onToggleAdvanced: () => void;
  freeOnly: boolean;
  onToggleFree: () => void;
};

type ProviderHealth = {
  label: string;
  className: "ok" | "warn" | "err" | "";
  recovery: string | null;
};

function providerHealth(provider: ProviderStatus): ProviderHealth {
  const status =
    provider.connection_status ?? (provider.configured ? "connected" : "disconnected");
  switch (status) {
    case "connected":
      return provider.models.length > 0
        ? { label: "Ready", className: "ok", recovery: null }
        : {
            label: "No models",
            className: "warn",
            recovery: "Refresh the model list before starting live work.",
          };
    case "auth_failed":
      return {
        label: "Key rejected",
        className: "err",
        recovery: "Replace the API key, then test the connection again.",
      };
    case "unavailable":
      return {
        label: "Unavailable",
        className: "err",
        recovery: "Test the connection. If it still fails, check the provider status page.",
      };
    case "no_models":
      return {
        label: "No models",
        className: "warn",
        recovery: "Refresh models or confirm this key can list available models.",
      };
    default:
      return { label: "Not connected", className: "", recovery: null };
  }
}

function credentialLabel(provider: ProviderStatus): string {
  switch (provider.credential_source) {
    case "connection":
      return provider.key_hint ? `Settings key · ${provider.key_hint}` : "Settings key";
    case "env":
      return provider.key_hint ? `Server environment · ${provider.key_hint}` : "Server environment";
    case "demo":
      return "Development mock";
    default:
      return "Not configured";
  }
}

function lastChecked(value?: string | null): string {
  if (!value) return "Not checked yet";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "Unknown" : parsed.toLocaleString();
}

export function SettingsPanel({
  actor,
  onActor,
  limits,
  providers,
  providerKeys,
  onProviderKey,
  providerBusy,
  providerMessage = null,
  providerFeedback = null,
  providerLoadState = "ready",
  onRetryProviders,
  onProviderAction,
  agents,
  modelOptions,
  bindingBusy,
  onSaveBinding,
  routingPolicy,
  configuredProviderIds,
  catalogueModels,
  policyBusy,
  onSavePolicy,
  advancedOpen,
  onToggleAdvanced,
  freeOnly,
  onToggleFree,
}: SettingsPanelProps) {
  const [expandedProvider, setExpandedProvider] = useState<string | null>(null);
  const [disconnectConfirm, setDisconnectConfirm] = useState<string | null>(null);
  const live = useMemo(() => providers.filter((provider) => !provider.demo), [providers]);
  const demo = providers.find((provider) => provider.demo);
  const readyProviders = live.filter(
    (provider) => providerHealth(provider).label === "Ready",
  ).length;
  const attentionProviders = live.filter((provider) => {
    const health = providerHealth(provider);
    return health.className === "err" || health.className === "warn" || provider.last_error;
  }).length;
  const modelCount = new Set(live.flatMap((provider) => provider.models.map((model) => model.id)))
    .size;
  const readiness =
    readyProviders > 0
      ? `${readyProviders} live provider${readyProviders === 1 ? "" : "s"} ready`
      : demo?.configured
        ? "Demo mode only"
        : "Connect a provider";

  const toggleProvider = (providerId: string) => {
    setDisconnectConfirm(null);
    setExpandedProvider((current) => (current === providerId ? null : providerId));
  };

  return (
    <div className="settings-stack">
      <section className="panel settings-readiness" aria-labelledby="ai-readiness-title">
        <div className="panel-head settings-section-head">
          <div>
            <h2 className="panel-title" id="ai-readiness-title">AI readiness</h2>
            <p className="muted">
              See what can run live, then fix only the connection that needs attention.
            </p>
          </div>
          <span className={`pill ${readyProviders > 0 ? "ok" : "warn"}`}>{readiness}</span>
        </div>
        <dl className="provider-readiness" data-testid="provider-readiness">
          <div><dt>Live providers</dt><dd data-testid="provider-ready-count">{readyProviders}</dd></div>
          <div><dt>Available models</dt><dd data-testid="provider-model-count">{modelCount}</dd></div>
          <div><dt>Needs attention</dt><dd data-testid="provider-attention-count">{attentionProviders}</dd></div>
          <div><dt>Routing preference</dt><dd>{freeOnly ? "Free / lowest cost" : "Best available"}</dd></div>
        </dl>
      </section>

      <section className="panel provider-console" aria-labelledby="provider-console-title">
        <div className="panel-head settings-section-head">
          <div>
            <h2 className="panel-title" id="provider-console-title">AI providers</h2>
            <p className="muted">
              Keys submitted here are encrypted on the server and are never returned to the browser.
            </p>
          </div>
          <span className="chip accent">Bring your own key</span>
        </div>

        {providerMessage && !providerFeedback && <p className="banner warn" role="status">{providerMessage}</p>}

        {providerLoadState === "loading" && (
          <div className="provider-loading" role="status" aria-live="polite">
            <span className="provider-loading-line" />
            <span className="provider-loading-line" />
            <span className="provider-loading-line" />
            <span className="sr-only">Loading provider status</span>
          </div>
        )}

        {providerLoadState === "error" && (
          <div className="empty-state provider-load-error" role="alert">
            <h3>Provider status is unavailable</h3>
            <p>The workspace could not load provider health. Your saved connections are unchanged.</p>
            {onRetryProviders && <button type="button" className="px-btn" onClick={onRetryProviders}>Try again</button>}
          </div>
        )}

        {providerLoadState === "ready" && live.length === 0 && (
          <div className="empty-state" role="status">
            <h3>No live providers are available</h3>
            <p>The server has not advertised any supported provider integrations.</p>
          </div>
        )}

        {providerLoadState === "ready" && live.length > 0 && (
          <div className="provider-table-wrap">
            <table className="provider-table" data-testid="provider-table">
              <thead><tr><th>Provider</th><th>Status</th><th>Credential</th><th>Models</th><th>Last checked</th><th className="provider-actions-heading">Actions</th></tr></thead>
              {live.map((provider) => {
                const meta = providerMeta(provider.name);
                const health = providerHealth(provider);
                const expanded = expandedProvider === provider.name;
                const busy = providerBusy === provider.name;
                const canDisconnect = provider.credential_source === "connection";
                const rowFeedback = providerFeedback?.providerId === provider.name ? providerFeedback : null;
                const setupId = `provider-setup-${provider.name}`;
                return (
                  <tbody
                    key={provider.name}
                    className="provider-table-group"
                    data-testid={`provider-row-${provider.name}`}
                    style={{ "--provider-accent": meta.accent } as CSSProperties}
                  >
                    <tr className="provider-table-row" aria-busy={busy || undefined}>
                      <td data-label="Provider"><div className="provider-identity"><span className="provider-mark" aria-hidden><ProviderIcon providerId={provider.name} size={22} /></span><span><strong>{meta.brand}</strong><small>{tierLabel(meta.tier)}</small></span></div></td>
                      <td data-label="Status"><span className={`pill ${health.className}`.trim()} data-testid={`provider-status-${provider.name}`}>{health.label}</span></td>
                      <td data-label="Credential"><span className="provider-cell-main">{credentialLabel(provider)}</span></td>
                      <td data-label="Models"><span className="provider-cell-main">{provider.models.length > 0 ? `${provider.models.length} available` : "None available"}</span></td>
                      <td data-label="Last checked"><span className="provider-cell-main">{lastChecked(provider.last_verified_at)}</span></td>
                      <td data-label="Actions">
                        <button
                          type="button"
                          className={`px-btn ${provider.configured ? "" : "primary"}`.trim()}
                          aria-expanded={expanded}
                          aria-controls={setupId}
                          disabled={busy}
                          onClick={() => toggleProvider(provider.name)}
                          data-testid={`provider-manage-${provider.name}`}
                        >
                          {busy ? "Working…" : expanded ? "Close" : provider.configured ? "Manage" : "Connect"}
                        </button>
                      </td>
                    </tr>
                    {(provider.last_error || health.recovery) && (
                      <tr className="provider-health-row"><td colSpan={6}><p className="provider-health-copy" role={provider.last_error ? "alert" : undefined}>{provider.last_error ? `${provider.last_error} ` : ""}{health.recovery}</p></td></tr>
                    )}
                    {expanded && (
                      <tr className="provider-detail-row" id={setupId}>
                        <td colSpan={6}>
                          <div className="provider-detail">
                            <div className="provider-detail-copy"><h3>{provider.configured ? `Manage ${meta.brand}` : `Connect ${meta.brand}`}</h3><p className="muted">{meta.blurb}</p><p className="meta">Typical models: {meta.modelsHint}</p></div>

                            {!provider.configured && (
                              <div className="provider-connect-form">
                                <label className="field" htmlFor={`provider-key-${provider.name}`}>
                                  <span>API key</span>
                                  <input
                                    id={`provider-key-${provider.name}`}
                                    type="password"
                                    autoComplete="off"
                                    placeholder={`Paste ${meta.brand} key`}
                                    value={providerKeys[provider.name] ?? ""}
                                    disabled={busy}
                                    onChange={(event) => onProviderKey(provider.name, event.target.value)}
                                  />
                                </label>
                                <button type="button" className="px-btn primary" disabled={busy || (providerKeys[provider.name]?.trim().length ?? 0) < 8} onClick={() => onProviderAction(provider.name, "connect")}>
                                  {busy ? "Connecting…" : "Connect provider"}
                                </button>
                              </div>
                            )}

                            {provider.configured && (
                              <div className="provider-management">
                                <div className="form-row">
                                  <button type="button" className="px-btn" disabled={busy} onClick={() => onProviderAction(provider.name, "test")}>{busy ? "Testing…" : "Test connection"}</button>
                                  <button type="button" className="px-btn" disabled={busy} onClick={() => onProviderAction(provider.name, "refresh")}>{busy ? "Refreshing…" : "Refresh models"}</button>
                                </div>
                                {canDisconnect && disconnectConfirm !== provider.name && <button type="button" className="px-btn danger" disabled={busy} onClick={() => setDisconnectConfirm(provider.name)}>Disconnect</button>}
                                {canDisconnect && disconnectConfirm === provider.name && (
                                  <div className="provider-disconnect-confirm" role="alert">
                                    <p>Disconnect the Settings-managed key for {meta.brand}? Existing workflows keep their history, but new live calls cannot use this key.</p>
                                    <div className="form-row">
                                      <button type="button" className="px-btn danger" disabled={busy} onClick={() => { setDisconnectConfirm(null); onProviderAction(provider.name, "disconnect"); }}>{busy ? "Disconnecting…" : "Confirm disconnect"}</button>
                                      <button type="button" className="px-btn" disabled={busy} onClick={() => setDisconnectConfirm(null)}>Keep connected</button>
                                    </div>
                                  </div>
                                )}
                                {provider.credential_source === "env" && <p className="meta">Managed on the server. Update or remove this credential in the deployment environment.</p>}
                              </div>
                            )}

                            {provider.models.length > 0 && (
                              <details className="provider-models"><summary>Available models ({provider.models.length})</summary><ul className="model-list">{provider.models.map((model) => <li key={model.id}><span>{model.id}</span><span>${model.output_cost_per_million}/M output</span></li>)}</ul></details>
                            )}
                            {rowFeedback && <p className={`banner ${rowFeedback.tone === "success" ? "ok" : "warn"}`} role={rowFeedback.tone === "error" ? "alert" : "status"}>{rowFeedback.message}</p>}
                          </div>
                        </td>
                      </tr>
                    )}
                  </tbody>
                );
              })}
            </table>
          </div>
        )}

        {demo && (
          <p className="provider-demo-note"><ProviderIcon providerId="fake" size={18} /><span><strong>Offline demo is {demo.configured ? "available" : "inactive"}.</strong> It produces simulated responses for local testing and is never presented as a live AI provider.</span></p>
        )}
      </section>

      <section className="panel settings-preferences" aria-labelledby="workspace-preferences-title">
        <div className="panel-head settings-section-head"><div><h2 className="panel-title" id="workspace-preferences-title">Workspace preferences</h2><p className="muted">Identity, appearance, and cost preference for this browser.</p></div></div>
        <div className="settings-preference-grid">
          <div className="field"><span>Appearance</span><ThemeToggle /><p className="meta">Saved in this browser.</p></div>
          <label className="field"><span>Workspace name</span><input type="text" value={actor} maxLength={64} onChange={(event) => onActor(event.target.value)} /></label>
          <div className="settings-account"><span className="field-label">Account</span><AccountMenu /><Link href="/login" className="meta">Open login page</Link></div>
          <div className="settings-cost-preference"><label className="check"><input type="checkbox" checked={freeOnly} onChange={onToggleFree} />Prefer free or lowest-cost models</label><p className="meta">Turn this off when you want routing to use any connected paid provider.</p></div>
        </div>
        {limits && <p className="settings-limit-summary">{limits.rate_remaining} of {limits.rate_limit} requests remain in this rate window{limits.budget_cap_usd != null ? ` · $${limits.budget_spent_usd.toFixed(2)} of $${limits.budget_cap_usd.toFixed(2)} budget used` : ""}</p>}
      </section>

      <ObservabilityPanel />

      <section className="panel settings-advanced">
        <button type="button" className="advanced-toggle" onClick={onToggleAdvanced} aria-expanded={advancedOpen} aria-controls="advanced-routing-settings">
          {advancedOpen ? "Hide advanced routing" : "Advanced routing and model controls"}
        </button>
        {advancedOpen && (
          <div className="advanced-panel settings-advanced-content" id="advanced-routing-settings">
            <div>
              <h3 className="panel-title">Routing policy</h3>
              <p className="muted">Order connected providers and block models from automatic routing.</p>
              {configuredProviderIds.length === 0 ? <p className="empty-inline">Connect a live provider to configure routing priority.</p> : (
                <div className="provider-priority-list">
                  {configuredProviderIds.map((id, index) => (
                    <div className="provider-priority-row" key={id}>
                      <span className="name provider-priority-name"><ProviderIcon providerId={id} size={18} />{providerMeta(id).brand}</span>
                      <div className="form-row">
                        <button type="button" className="px-btn" aria-label={`Move ${providerMeta(id).brand} up`} disabled={policyBusy || index === 0} onClick={() => { const next = [...configuredProviderIds]; const previous = next[index - 1]; const current = next[index]; if (previous === undefined || current === undefined) return; next[index - 1] = current; next[index] = previous; onSavePolicy({ ...routingPolicy, provider_priority: next }); }}>Up</button>
                        <button type="button" className="px-btn" aria-label={`Move ${providerMeta(id).brand} down`} disabled={policyBusy || index === configuredProviderIds.length - 1} onClick={() => { const next = [...configuredProviderIds]; const current = next[index]; const following = next[index + 1]; if (current === undefined || following === undefined) return; next[index] = following; next[index + 1] = current; onSavePolicy({ ...routingPolicy, provider_priority: next }); }}>Down</button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
              <label className="field settings-blocked-models"><span>Blocked model IDs</span><input type="text" defaultValue={routingPolicy.blocked_models.join(", ")} placeholder="provider:model, provider:model" onBlur={(event) => { const blocked = event.target.value.split(",").map((part) => part.trim()).filter(Boolean); onSavePolicy({ ...routingPolicy, blocked_models: blocked }); }} /></label>
              {catalogueModels.length > 0 && <p className="meta">{catalogueModels.length} models are currently available across connected providers.</p>}
            </div>
            <div>
              <h3 className="panel-title">Agent model pins</h3>
              <p className="muted">Leave agents on Auto unless one specialist must use a particular model.</p>
              <div className="model-rows">
                {agents.map((agent) => {
                  const preferredModelUnavailable = Boolean(
                    agent.preferred_model &&
                      !modelOptions.some((option) => option.id === agent.preferred_model),
                  );
                  return (
                    <label key={agent.id} className="field model-row">
                      <span>{agent.name}</span>
                      <select
                        value={agent.preferred_model ?? ""}
                        disabled={bindingBusy === agent.id}
                        onChange={(event) => {
                          const value = event.target.value;
                          onSaveBinding(agent.id, value || null);
                        }}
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
                    </label>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
