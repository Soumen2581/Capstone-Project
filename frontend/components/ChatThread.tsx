"use client";

import { ArrowRight, LoaderCircle, UsersRound } from "lucide-react";

import type { WorkflowStreamState, WorkflowView } from "@/lib/types";
import { TERMINAL_STATUSES } from "@/lib/types";
import { formatWhen } from "@/lib/office";
import { ChatMarkdown } from "@/components/ChatMarkdown";
import { CostSummary, formatUsd } from "@/components/CostSummary";
import { FileDeliverables } from "@/components/FileDeliverables";
import { TaskAttachmentSummary } from "@/components/TaskAttachmentPicker";
import {
  extractDeliverableFiles,
  fileReplySummary,
  requestWantsFile,
  shortDescription,
} from "@/lib/deliverables";

function statusTone(status: string): string {
  if (status === "completed") {
    return "ok";
  }
  if (status === "failed" || status === "cancelled") {
    return "err";
  }
  if (status === "skipped") {
    return "warn";
  }
  if (status === "running" || status === "ready" || status === "awaiting_approval") {
    return "info";
  }
  return "";
}

function LiveConnectionState({
  state,
  error,
}: {
  state?: WorkflowStreamState;
  error?: string | null;
}) {
  if (!state || state === "idle" || state === "live" || state === "closed") {
    return null;
  }
  const label =
    state === "polling"
      ? "Live stream unavailable — refreshing this run safely."
      : state === "error"
        ? "Live updates are unavailable. Open Run details to refresh."
        : state === "reconnecting"
          ? "Reconnecting live updates…"
          : "Connecting live updates…";
  return (
    <p className="live-connection-state" role="status" aria-live="polite">
      {label}
      {error && state === "error" ? ` ${error}` : ""}
    </p>
  );
}

function TeamFormationState({
  busy,
  durable = false,
  stopping = false,
  streamState,
  streamError,
  controlBusy = false,
  onCancel,
}: {
  busy: boolean;
  durable?: boolean;
  stopping?: boolean;
  streamState?: WorkflowStreamState;
  streamError?: string | null;
  controlBusy?: boolean;
  onCancel?: () => void;
}) {
  if (busy || durable) {
    const title = stopping
      ? "Stopping this run"
      : durable
        ? "Designing your specialist team"
        : "Starting your task";
    return (
      <section className="team-formation-state is-busy" aria-label={title}>
        <LoaderCircle className="team-formation-spinner" size={22} aria-hidden />
        <div>
          <h3>{title}</h3>
          <p className="team-stage-label" role="status" aria-live="polite" aria-atomic="true">
            {stopping
              ? "Finishing any provider call already in progress before stopping."
              : durable
                ? "Analysing the brief and choosing the smallest team that can complete it."
                : "Creating a durable run so you can safely leave or refresh this page."}
          </p>
          <p>
            {durable
              ? "The team will appear here as soon as its real roles are persisted."
              : "This usually takes only a moment."}
          </p>
          <LiveConnectionState state={streamState} error={streamError} />
          {durable && onCancel && !stopping && (
            <button
              type="button"
              className="px-btn danger team-cancel-action"
              onClick={onCancel}
              disabled={controlBusy}
            >
              {controlBusy ? "Requesting stop…" : "Cancel run"}
            </button>
          )}
        </div>
      </section>
    );
  }

  return (
    <section className="team-formation-state" aria-label="How bespoke teams work">
      <div className="team-formation-intro">
        <UsersRound size={22} aria-hidden />
        <div>
          <h3>Every task gets its own specialist team</h3>
          <p>
            Agent Mesh can create up to three specialists for the work, then a synthesizer combines
            their contributions into one finished result.
          </p>
        </div>
      </div>
      <ol className="team-formation-flow">
        <li>
          <strong>Understand the brief</strong>
          <span>Outcome, context, and constraints</span>
        </li>
        <ArrowRight aria-hidden />
        <li>
          <strong>Choose specialists</strong>
          <span>Roles matched to the task</span>
        </li>
        <ArrowRight aria-hidden />
        <li>
          <strong>Synthesize the result</strong>
          <span>One coherent response</span>
        </li>
      </ol>
    </section>
  );
}

function TeamRunSummary({
  workflow,
  streamState,
  streamError,
  controlBusy,
  onCancel,
}: {
  workflow: WorkflowView;
  streamState?: WorkflowStreamState;
  streamError?: string | null;
  controlBusy: boolean;
  onCancel: () => void;
}) {
  if (workflow.nodes.length === 0) {
    return null;
  }

  const bespoke = workflow.selection.generated === true;
  const simulated = workflow.nodes.some((node) =>
    node.executions.some(
      (execution) => execution.provider === "fake" || execution.model?.startsWith("fake:"),
    ),
  );
  const teamLabel = bespoke ? "Specialist team" : "Working team";
  const agents = new Set(workflow.nodes.map((node) => node.agent_id)).size;
  const startedAt = workflow.started_at ? Date.parse(workflow.started_at) : Number.NaN;
  const completedAt = workflow.completed_at ? Date.parse(workflow.completed_at) : Number.NaN;
  const durationMilliseconds =
    Number.isFinite(startedAt) && Number.isFinite(completedAt) && completedAt >= startedAt
      ? completedAt - startedAt
      : null;
  const durationLabel =
    durationMilliseconds === null
      ? null
      : durationMilliseconds < 1000
        ? "<1s"
        : Math.round(durationMilliseconds / 1000) < 60
          ? `${Math.round(durationMilliseconds / 1000)}s`
          : `${Math.floor(durationMilliseconds / 60000)}m ${Math.round(
              (durationMilliseconds % 60000) / 1000,
            )}s`;
  const metrics = [
    `${agents} ${agents === 1 ? "agent" : "agents"}`,
    durationLabel,
    workflow.total_cost_usd > 0 ? formatUsd(workflow.total_cost_usd) : null,
  ].filter((value): value is string => Boolean(value));

  return (
    <section className="team-run-summary" aria-label={`${teamLabel} for this run`}>
      <div className="team-run-head">
        <div>
          <h3>{teamLabel}</h3>
          <p>{metrics.join(" · ")}</p>
        </div>
        <div className="team-run-controls">
          <span
            className={`team-run-status ${
              simulated && workflow.status === "completed" ? "info" : statusTone(workflow.status)
            }`}
            role="status"
            aria-live="polite"
          >
            {workflow.cancel_requested
              ? "Stopping"
              : workflow.status === "completed"
                ? simulated
                  ? "Simulation ready"
                  : "Result ready"
                : workflow.status.replaceAll("_", " ")}
          </span>
          {!TERMINAL_STATUSES.has(workflow.status) && (
            <button
              type="button"
              className="px-btn danger"
              disabled={controlBusy || workflow.cancel_requested}
              onClick={onCancel}
            >
              {workflow.cancel_requested ? "Stop requested" : "Cancel run"}
            </button>
          )}
        </div>
      </div>
      <LiveConnectionState state={streamState} error={streamError} />
      <ol className="team-roster">
        {workflow.nodes.map((node) => (
          <li key={node.key}>
            <span className={`status-dot ${statusTone(node.status)}`} aria-hidden />
            <div className="team-roster-copy">
              <strong>{node.agent_name || node.agent_id}</strong>
              <span>{node.objective}</span>
            </div>
            <span className="team-roster-status">{node.status.replaceAll("_", " ")}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function resultText(workflow: WorkflowView, asFile: boolean): string | null {
  const result = workflow.final_result;
  if (asFile) {
    const files = extractDeliverableFiles(
      result,
      ...workflow.nodes.map((node) => node.result),
    );
    if (files.length > 0 || (result && typeof result.summary === "string")) {
      return fileReplySummary(result, files);
    }
  }

  // Trust the workflow's synthesised `answer` — do not swap in a longer intermediate
  // node body (that often mixes drafts and invents details).
  if (result && Object.keys(result).length > 0) {
    if (typeof result.answer === "string" && result.answer.trim()) {
      if (asFile) {
        return fileReplySummary(result, extractDeliverableFiles(result));
      }
      return result.answer.trim();
    }
    if (typeof result.summary === "string" && result.summary.trim()) {
      if (asFile) {
        return shortDescription(result.summary);
      }
      return result.summary.trim();
    }
  }

  const fromNodes = workflow.nodes
    .map((node) => nodeBody(node.result, asFile))
    .filter((text): text is string => Boolean(text && text.trim()));
  if (fromNodes[0]) {
    return fromNodes[0];
  }
  if (result && Object.keys(result).length > 0) {
    return asFile ? fileReplySummary(result, []) : JSON.stringify(result, null, 2);
  }
  return null;
}

function nodeBody(result: Record<string, unknown>, asFile: boolean): string | null {
  if (asFile) {
    const files = extractDeliverableFiles(result);
    if (files.length > 0 || typeof result.summary === "string") {
      return fileReplySummary(result, files);
    }
  }

  for (const key of ["answer", "document", "content", "code"] as const) {
    const value = result[key];
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }

  const changes = result.changes;
  if (Array.isArray(changes) && changes.length > 0) {
    const blocks: string[] = [];
    for (const raw of changes) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const change = raw as Record<string, unknown>;
      const file = String(change.file ?? "file");
      const content = typeof change.content === "string" ? change.content : null;
      const diff = typeof change.diff === "string" ? change.diff : null;
      if (content?.trim()) {
        blocks.push(`### ${file}\n\n\`\`\`\n${content.trimEnd()}\n\`\`\``);
      } else if (diff?.trim()) {
        blocks.push(`### ${file}\n\n\`\`\`diff\n${diff.trimEnd()}\n\`\`\``);
      }
    }
    if (blocks.length > 0) {
      const summary =
        typeof result.summary === "string" && result.summary.trim()
          ? shortDescription(result.summary)
          : "";
      return summary ? `${summary}\n\n${blocks.join("\n\n")}` : blocks.join("\n\n");
    }
  }

  const artifacts = result.artifacts;
  if (Array.isArray(artifacts) && artifacts.length > 0) {
    const blocks: string[] = [];
    for (const raw of artifacts) {
      if (!raw || typeof raw !== "object") {
        continue;
      }
      const artifact = raw as Record<string, unknown>;
      const name = String(artifact.name ?? "artifact");
      const content = typeof artifact.content === "string" ? artifact.content : null;
      if (content?.trim()) {
        blocks.push(`### ${name}\n\n\`\`\`\n${content.trimEnd()}\n\`\`\``);
      }
    }
    if (blocks.length > 0) {
      const summary =
        typeof result.summary === "string" && result.summary.trim()
          ? shortDescription(result.summary)
          : "";
      return summary ? `${summary}\n\n${blocks.join("\n\n")}` : blocks.join("\n\n");
    }
  }

  if (typeof result.summary === "string" && result.summary.trim()) {
    return asFile ? shortDescription(result.summary) : result.summary;
  }
  return null;
}

function TurnView({
  turn,
  active,
  busy,
  streamState,
  streamError,
  controlBusy,
  onCancel,
}: {
  turn: WorkflowView;
  active: boolean;
  busy: boolean;
  streamState?: WorkflowStreamState;
  streamError?: string | null;
  controlBusy: boolean;
  onCancel: () => void;
}) {
  const asFile = requestWantsFile(turn.request);
  const answer = resultText(turn, asFile);
  const live =
    turn.status === "running" ||
    turn.status === "pending" ||
    turn.status === "awaiting_approval";

  const files = asFile
    ? extractDeliverableFiles(
        turn.final_result,
        ...turn.nodes.map((node) => node.result),
      )
    : [];
  const showResult =
    turn.status === "completed" && (Boolean(answer) || (asFile && files.length > 0));
  const hasUsage =
    turn.total_cost_usd > 0 || turn.nodes.some((node) => node.executions.length > 0);
  const failedMessage =
    turn.status === "failed"
      ? turn.error ||
        turn.nodes.map((node) => node.executions.at(-1)?.error_message).find(Boolean) ||
        null
      : null;

  return (
    <section className="chat-turn">
      <article className="chat-bubble user">
        <div className="chat-body">{turn.request}</div>
        <TaskAttachmentSummary attachments={turn.attachments ?? []} />
      </article>

      <TeamRunSummary
        workflow={turn}
        streamState={active ? streamState : undefined}
        streamError={active ? streamError : null}
        controlBusy={controlBusy}
        onCancel={onCancel}
      />

      {active && (live || busy) && turn.nodes.length === 0 && (
        <TeamFormationState
          busy={busy}
          durable
          stopping={turn.cancel_requested}
          streamState={streamState}
          streamError={streamError}
          controlBusy={controlBusy}
          onCancel={onCancel}
        />
      )}

      {turn.status === "cancelled" && turn.nodes.length === 0 && (
        <section className="team-formation-state" aria-label="Run cancelled">
          <h3>Run cancelled</h3>
          <p>No specialist work started. Your original brief remains in this conversation.</p>
        </section>
      )}

      {showResult && (
        <article className="chat-bubble agent result">
          {asFile ? (
            files.length > 0 ? (
              <FileDeliverables
                files={files}
                description={answer ?? fileReplySummary(turn.final_result, files)}
              />
            ) : answer ? (
              <div className="chat-body">{answer}</div>
            ) : null
          ) : (
            <ChatMarkdown content={answer ?? ""} />
          )}
          <div className="chat-turn-meta">
            <span>{formatWhen(turn.created_at)}</span>
            {turn.total_cost_usd > 0 && <span>{formatUsd(turn.total_cost_usd)}</span>}
          </div>
        </article>
      )}

      {turn.status === "completed" && hasUsage && (
        <details
          className="chat-run-metadata"
          data-testid={`models-usage-${turn.id}`}
        >
          <summary>Models &amp; usage</summary>
          <CostSummary workflow={turn} compact />
        </details>
      )}

      {failedMessage && (
        <article className="chat-bubble agent">
          <p className="banner-err">{failedMessage}</p>
        </article>
      )}
    </section>
  );
}

export function ChatThread({
  workflow,
  history = [],
  busy,
  controlBusy,
  pendingRequest = null,
  streamState,
  streamError,
  onCancel,
  onOpenWork,
}: {
  workflow: WorkflowView | null;
  history?: WorkflowView[];
  busy: boolean;
  controlBusy: boolean;
  pendingRequest?: string | null;
  streamState: WorkflowStreamState;
  streamError?: string | null;
  onCancel: () => void;
  onOpenWork: () => void;
}) {
  if (!workflow && history.length === 0) {
    const formingTeam = busy && Boolean(pendingRequest);
    return (
      <div className={`chat-thread empty${formingTeam ? " has-pending-task" : ""}`}>
        {pendingRequest && (
          <article className="chat-bubble user pending-task-brief">
            <div className="chat-body">{pendingRequest}</div>
          </article>
        )}
        <TeamFormationState busy={formingTeam} />
      </div>
    );
  }

  const turns = [...history, ...(workflow ? [workflow] : [])];
  const activeId = workflow?.id ?? null;

  return (
    <div className="chat-thread">
      {turns.map((turn) => (
        <TurnView
          key={turn.id}
          turn={turn}
          active={turn.id === activeId}
          busy={busy}
          streamState={streamState}
          streamError={streamError}
          controlBusy={controlBusy}
          onCancel={onCancel}
        />
      ))}

      <div className="chat-thread-actions">
        <button type="button" className="px-btn ghost" onClick={onOpenWork}>
          View run details
        </button>
      </div>
    </div>
  );
}
