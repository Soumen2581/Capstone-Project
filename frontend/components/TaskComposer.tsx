"use client";

import { FormEvent, KeyboardEvent, useRef } from "react";

import { TaskAttachmentPicker } from "@/components/TaskAttachmentPicker";
import type { AgentSummary, RoutingStrategy } from "@/lib/types";

const EXAMPLES = [
  "Analyze the market opportunity for an AI meal-planning app",
  "Draft a go-to-market plan for a new eco-friendly water bottle",
  "Find security vulnerabilities in the payments service and fix them",
];

export function TaskComposer({
  request,
  onRequest,
  busy,
  offlineDemo,
  noModels,
  providerLoading,
  providerError,
  onConfigure,
  onCheckAgain,
  advancedOpen,
  onToggleAdvanced,
  pickAgents,
  onPickAgents,
  agents,
  selectedAgents,
  onToggleAgent,
  routingStrategy,
  onRoutingStrategy,
  sharedModel,
  onSharedModel,
  modelOverrides,
  onModelOverride,
  modelOptions,
  requireApproval,
  onRequireApproval,
  maxCost,
  onMaxCost,
  freeOnlyBlocked,
  onSubmit,
  taskFiles = [],
  onTaskFiles = () => undefined,
  uploadingAttachments = false,
  compact = false,
  bespokeTeam = false,
}: {
  request: string;
  onRequest: (value: string) => void;
  busy: boolean;
  offlineDemo: boolean;
  noModels: boolean;
  providerLoading: boolean;
  providerError: boolean;
  onConfigure: () => void;
  onCheckAgain: () => void;
  advancedOpen: boolean;
  onToggleAdvanced: () => void;
  pickAgents: boolean;
  onPickAgents: (value: boolean) => void;
  agents: AgentSummary[];
  selectedAgents: string[];
  onToggleAgent: (id: string) => void;
  routingStrategy: RoutingStrategy;
  onRoutingStrategy: (value: RoutingStrategy) => void;
  sharedModel: string;
  onSharedModel: (value: string) => void;
  modelOverrides: Record<string, string>;
  onModelOverride: (agentId: string, value: string) => void;
  modelOptions: { id: string; label: string }[];
  requireApproval: boolean;
  onRequireApproval: (value: boolean) => void;
  maxCost: string;
  onMaxCost: (value: string) => void;
  freeOnlyBlocked: string | null;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  taskFiles?: File[];
  onTaskFiles?: (files: File[]) => void;
  uploadingAttachments?: boolean;
  compact?: boolean;
  bespokeTeam?: boolean;
}) {
  const roster = pickAgents ? selectedAgents : agents.map((agent) => agent.id);
  const formRef = useRef<HTMLFormElement>(null);
  const submitBlock = bespokeTeam ? null : freeOnlyBlocked;
  const canSubmit =
    !busy &&
    !providerLoading &&
    !providerError &&
    request.trim().length >= 3 &&
    !noModels &&
    !submitBlock;

  const onBriefKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) {
      return;
    }
    event.preventDefault();
    if (canSubmit) {
      formRef.current?.requestSubmit();
    }
  };

  return (
    <section className={`panel composer-hero ${compact ? "composer-compact" : ""}`}>
      {!compact && (
        <>
          <h2 className="composer-title">What should your team accomplish?</h2>
          <p className="muted" style={{ margin: 0 }}>
            {`Describe the outcome you need. Agent Mesh creates up to three specialists plus a synthesizer and returns one finished result${offlineDemo ? " (offline simulation until a provider is connected)." : "."}`}
          </p>
        </>
      )}

      {providerLoading && (
        <p className="banner info" role="status">
          Checking available AI providers…
        </p>
      )}

      {providerError && (
        <div className="banner warn" role="alert">
          Provider status couldn’t be loaded. Check the API connection, then try again.
          <div className="form-row" style={{ marginTop: 8 }}>
            <button type="button" className="px-btn" onClick={onCheckAgain}>
              Check again
            </button>
            <button type="button" className="px-btn primary" onClick={onConfigure}>
              Open settings
            </button>
          </div>
        </div>
      )}

      {noModels && !providerError && (
        <div className="banner warn">
          Connect an AI provider to start a task.
          <div className="form-row" style={{ marginTop: 8 }}>
            <button type="button" className="px-btn" onClick={onCheckAgain}>
              Check again
            </button>
            <button type="button" className="px-btn primary" onClick={onConfigure}>
              Open settings
            </button>
          </div>
        </div>
      )}

      {offlineDemo && !noModels && !providerError && (
        <p className="banner warn">
          Offline simulation — connect a provider in Settings for live model results.
        </p>
      )}

      {submitBlock && <p className="banner warn">{submitBlock}</p>}

      <form
        ref={formRef}
        onSubmit={onSubmit}
        className="task-form"
        data-testid="command-form"
        aria-busy={busy}
      >
        <label className="field">
          <span>{compact ? "Follow-up" : "Task brief"}</span>
          <textarea
            className="composer-input"
            data-testid="request-input"
            value={request}
            onChange={(event) => onRequest(event.target.value)}
            onKeyDown={onBriefKeyDown}
            rows={compact ? 2 : 4}
            required
            minLength={3}
            aria-describedby="task-brief-hint"
            aria-invalid={request.trim().length > 0 && request.trim().length < 3}
            placeholder={
              compact
                ? "Send a follow-up…"
                : "Describe the outcome, context, and format you want…"
            }
            disabled={busy || noModels || providerLoading || providerError}
          />
        </label>
        {bespokeTeam && (
          <TaskAttachmentPicker
            files={taskFiles}
            onFilesChange={onTaskFiles}
            disabled={busy || noModels || providerLoading || providerError}
            uploading={uploadingAttachments}
          />
        )}
        {!noModels && !providerLoading && !providerError && (
          <p
            className="meta"
            id="task-brief-hint"
            data-testid="brief-hint"
            role={request.trim().length < 3 ? "status" : undefined}
          >
            {request.trim().length === 0
              ? compact
                ? "Ask a follow-up or request a revision."
                : "Enter a brief to start: describe the task and what you want back."
              : request.trim().length < 3
                ? `${compact ? "The follow-up" : "The brief"} is too short. Use at least 3 characters.`
                : "Press Enter to submit. Use Shift+Enter for a new line."}
          </p>
        )}

        {!compact && (
          <div className="example-prompts">
            <p className="examples-label">Try an example</p>
            <div className="examples">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="chip-btn"
                  onClick={() => onRequest(example)}
                >
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="form-row">
          <button
            type="submit"
            className="px-btn primary"
            data-testid="assign-work"
            disabled={!canSubmit}
          >
            {uploadingAttachments
              ? "Uploading files…"
              : busy
                ? compact
                  ? "Sending…"
                  : "Creating team…"
                : compact
                  ? "Send"
                  : "Start task"}
          </button>
          <button
            type="button"
            className="advanced-toggle"
            aria-expanded={advancedOpen}
            aria-controls="task-composer-advanced"
            onClick={onToggleAdvanced}
          >
            {advancedOpen
              ? bespokeTeam
                ? "Hide run settings"
                : "Hide advanced"
              : bespokeTeam
                ? "Run settings"
                : "Advanced"}
          </button>
          <span className="meta">
            {bespokeTeam
              ? "Bespoke team · Up to 3 specialists + synthesizer"
              : "Agents: Auto · Models: Auto"}
          </span>
        </div>

        {advancedOpen && (
          <div className="advanced-panel" id="task-composer-advanced">
            {!bespokeTeam && (
              <>
                <fieldset className="picker">
                  <legend>Agents</legend>
                  <label className="check">
                    <input
                      type="checkbox"
                      data-testid="pick-agents"
                      checked={pickAgents}
                      onChange={(event) => onPickAgents(event.target.checked)}
                    />
                    Pick agents (otherwise auto-select)
                  </label>
                  {pickAgents && (
                    <div className="picker-grid" style={{ marginTop: 8 }}>
                      {agents.map((agent) => (
                        <label key={agent.id} className="check">
                          <input
                            type="checkbox"
                            data-testid={`agent-${agent.id}`}
                            checked={selectedAgents.includes(agent.id)}
                            onChange={() => onToggleAgent(agent.id)}
                          />
                          {agent.name}
                        </label>
                      ))}
                    </div>
                  )}
                </fieldset>

                <fieldset className="picker">
                  <legend>Routing</legend>
                  <div className="mail-tabs" role="radiogroup" aria-label="Routing strategy">
                    {(
                      [
                        ["auto", "Auto"],
                        ["one", "One"],
                        ["mixed", "Mixed"],
                      ] as const
                    ).map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        role="radio"
                        aria-checked={routingStrategy === value}
                        className={`mail-tab ${routingStrategy === value ? "on" : ""}`}
                        onClick={() => onRoutingStrategy(value)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {routingStrategy === "one" && (
                    <label className="field" style={{ marginTop: 8 }}>
                      <span>Shared model</span>
                      <select
                        value={sharedModel}
                        onChange={(event) => onSharedModel(event.target.value)}
                        required
                      >
                        <option value="">Select a model…</option>
                        {modelOptions.map((option) => (
                          <option key={option.id} value={option.id}>
                            {option.label}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  {routingStrategy === "mixed" && (
                    <div className="model-rows" style={{ marginTop: 8 }}>
                      {(pickAgents
                        ? agents.filter((agent) => selectedAgents.includes(agent.id))
                        : agents
                      ).map((agent) => (
                        <label key={agent.id} className="field model-row">
                          <span>{agent.name}</span>
                          <select
                            value={modelOverrides[agent.id] ?? ""}
                            onChange={(event) => onModelOverride(agent.id, event.target.value)}
                          >
                            <option value="">Default</option>
                            {modelOptions.map((option) => (
                              <option key={option.id} value={option.id}>
                                {option.label}
                              </option>
                            ))}
                          </select>
                        </label>
                      ))}
                      {roster.length === 0 && <p className="muted">Select agents first.</p>}
                    </div>
                  )}
                </fieldset>
              </>
            )}

            <div className="form-row">
              {!bespokeTeam && (
                <label className="check">
                  <input
                    type="checkbox"
                    checked={requireApproval}
                    onChange={(event) => onRequireApproval(event.target.checked)}
                  />
                  Pause before code changes
                </label>
              )}
              <label className="field compact">
                <span>Budget (USD)</span>
                <input
                  type="number"
                  min="0.01"
                  step="0.01"
                  placeholder="optional"
                  value={maxCost}
                  onChange={(event) => onMaxCost(event.target.value)}
                />
              </label>
            </div>
          </div>
        )}
      </form>
    </section>
  );
}
