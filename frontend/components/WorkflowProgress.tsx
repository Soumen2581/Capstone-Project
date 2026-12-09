"use client";

import dynamic from "next/dynamic";
import { useMemo } from "react";

import { CostSummary } from "@/components/CostSummary";
import { rankNodes } from "@/lib/graph";

const HarnessNodeInspector = dynamic(
  () => import("@/components/HarnessNodeInspector").then((mod) => mod.HarnessNodeInspector),
  { ssr: false, loading: () => null },
);
import type {
  NodeView,
  WorkflowStatus,
  WorkflowStreamState,
  WorkflowView,
} from "@/lib/types";
import { TERMINAL_STATUSES } from "@/lib/types";

function statusClass(status: string): string {
  if (status === "completed" || status === "succeeded") {
    return "ok";
  }
  if (status === "failed" || status === "cancelled" || status === "blocked") {
    return "err";
  }
  if (status === "skipped") {
    return "warn";
  }
  if (
    status === "running" ||
    status === "ready" ||
    status === "waiting" ||
    status === "awaiting_approval"
  ) {
    return "info";
  }
  return "";
}

function StatusPill({
  status,
  testId,
}: {
  status: WorkflowStatus | NodeView["status"] | string;
  testId?: string;
}) {
  return (
    <span className={`pill ${statusClass(status)}`} data-testid={testId} data-status={status}>
      {status.replaceAll("_", " ")}
    </span>
  );
}

export function WorkflowProgress({
  workflow,
  busy,
  streamState = "idle",
  streamError = null,
  compact,
  onControl,
  showAdvanced,
  onToggleAdvanced,
}: {
  workflow: WorkflowView;
  busy: boolean;
  streamState?: WorkflowStreamState;
  streamError?: string | null;
  compact?: boolean;
  onControl: (action: "approve" | "reject" | "retry" | "skip" | "cancel", nodeKey?: string) => void;
  showAdvanced?: boolean;
  onToggleAdvanced?: () => void;
}) {
  const ranks = useMemo(
    () => rankNodes(workflow.nodes, workflow.edges),
    [workflow.nodes, workflow.edges],
  );
  const ordered = ranks.flat();
  const excluded = workflow.selection?.excluded;
  const skipped =
    excluded && typeof excluded === "object"
      ? Object.entries(excluded as Record<string, unknown>).map(
          ([agentId, reason]) => [agentId, String(reason)] as const,
        )
      : [];
  const live = !TERMINAL_STATUSES.has(workflow.status);
  const answer =
    typeof workflow.final_result.answer === "string"
      ? workflow.final_result.answer
      : typeof workflow.final_result.summary === "string"
        ? workflow.final_result.summary
        : null;
  const streamLabel =
    streamState === "connecting"
      ? "Connecting live updates…"
      : streamState === "reconnecting"
        ? "Reconnecting live updates…"
        : streamState === "polling"
          ? "Refreshing safely while the live stream reconnects."
          : streamState === "error"
            ? "Live updates unavailable. Refresh this run to check its status."
            : streamState === "live"
              ? "Live updates connected"
              : null;

  return (
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title" style={{ margin: 0 }}>
          {compact ? "Current run" : "Run details"}
        </h2>
        <div className="form-row">
          <StatusPill status={workflow.status} testId="workflow-status" />
          {live && (
            <button
              type="button"
              className="px-btn danger"
              disabled={busy || workflow.cancel_requested}
              onClick={() => onControl("cancel")}
            >
              {workflow.cancel_requested ? "Cancel requested" : "Cancel"}
            </button>
          )}
        </div>
      </div>

      <p className="request">{workflow.request}</p>

      {live && streamLabel && (
        <p
          className={`live-connection-state${streamState === "live" ? " is-live" : ""}`}
          role="status"
          aria-live="polite"
        >
          {streamLabel}
          {streamState === "error" && streamError ? ` ${streamError}` : ""}
        </p>
      )}

      {!compact && (
        <p className="meta">
          {workflow.nodes.length} steps
          {onToggleAdvanced ? (
            <>
              {" · "}
              <button type="button" className="linkish" onClick={onToggleAdvanced}>
                {showAdvanced ? "Hide details" : "Advanced details"}
              </button>
            </>
          ) : null}
        </p>
      )}

      {workflow.error && <p className="banner-err">{workflow.error}</p>}

      {workflow.nodes.length === 0 && live ? (
        <div className="workflow-designing" role="status" aria-live="polite">
          <span className="status-dot info" aria-hidden />
          <div>
            <strong>
              {workflow.cancel_requested ? "Stopping team design" : "Designing specialist team"}
            </strong>
            <p className="step-meta">
              {workflow.cancel_requested
                ? "The run will stop after any provider call already in progress returns."
                : "Real roles and dependencies will appear here as soon as they are persisted."}
            </p>
          </div>
        </div>
      ) : (
        <div
          className={compact ? "workflow-steps" : "workflow-dag"}
          data-testid="workflow-dag"
          aria-label="Workflow DAG"
        >
        {(compact ? [ordered] : ranks).map((column, columnIndex) => (
          <div className={compact ? undefined : "workflow-dag-column"} key={`rank-${columnIndex}`}>
            {!compact && column.length > 1 && (
              <p className="meta workflow-dag-label">Parallel · rank {columnIndex + 1}</p>
            )}
            {column.map((node) => (
              <div className="workflow-step" key={node.key}>
                <span className={`status-dot ${statusClass(node.status)}`} aria-hidden />
                <div>
                  <div className="step-label">{node.agent_name || node.agent_id}</div>
                  <div className="step-meta">
                    <span data-testid={`node-status-${node.key}`} data-status={node.status}>
                      {node.status.replaceAll("_", " ")}
                    </span>
                    {!compact && node.objective
                      ? ` · ${node.objective.slice(0, 80)}${node.objective.length > 80 ? "…" : ""}`
                      : ""}
                  </div>
                  {!compact && (
                    <div className="step-meta" data-testid={`node-reason-${node.key}`}>
                      {node.satisfies.length > 0
                        ? `Selected for: ${node.satisfies.join(", ")}`
                        : workflow.selection.generated === true
                          ? "Selected for bespoke team"
                          : "Selected by the operator"}
                      {node.skip_reason ? ` · Skipped: ${node.skip_reason}` : ""}
                      {node.attempts > 1 ? ` · Attempts ${node.attempts}` : ""}
                      {node.id ? ` · Instance ${node.id.slice(0, 8)}` : ""}
                    </div>
                  )}
                  {!compact && node.executions.at(-1) && (
                    <div className="step-meta" data-testid={`node-routing-${node.key}`}>
                      {(() => {
                        const exec = node.executions.at(-1)!;
                        const modelLabel = [exec.provider, exec.model].filter(Boolean).join(" / ");
                        const bits = [
                          modelLabel || null,
                          exec.routing_reason,
                          exec.fallback_from_provider
                            ? `fallback from ${exec.fallback_from_model ?? exec.fallback_from_provider}`
                            : null,
                          exec.cost_usd > 0 ? `$${exec.cost_usd.toFixed(4)}` : null,
                          exec.latency_ms > 0 ? `${Math.round(exec.latency_ms)} ms` : null,
                        ].filter(Boolean);
                        return bits.join(" · ");
                      })()}
                    </div>
                  )}
                  {!compact && workflow.edges.some((edge) => edge.target === node.key) && (
                    <div className="step-meta">
                      Depends on:{" "}
                      {workflow.edges
                        .filter((edge) => edge.target === node.key)
                        .map((edge) => edge.source)
                        .join(", ")}
                    </div>
                  )}
                  {!compact && (
                    <div className="node-actions">
                      {node.status === "awaiting_approval" && (
                        <>
                          <button
                            type="button"
                            className="px-btn primary"
                            disabled={busy}
                            onClick={() => onControl("approve", node.key)}
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            className="px-btn danger"
                            disabled={busy}
                            onClick={() => onControl("reject", node.key)}
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {node.status === "failed" && (
                        <>
                          <button
                            type="button"
                            className="px-btn"
                            disabled={busy}
                            onClick={() => onControl("retry", node.key)}
                          >
                            Retry
                          </button>
                          <button
                            type="button"
                            className="px-btn"
                            disabled={busy}
                            onClick={() => onControl("skip", node.key)}
                          >
                            Skip
                          </button>
                        </>
                      )}
                    </div>
                  )}
                  {showAdvanced && node.executions.length > 0 && (
                    <pre className="details-block" style={{ marginTop: 8 }}>
                      {JSON.stringify(node.executions.at(-1), null, 2)}
                    </pre>
                  )}
                  {showAdvanced && (
                    <div style={{ marginTop: 8 }}>
                      <HarnessNodeInspector taskId={workflow.task_id} nodeKey={node.key} />
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        ))}
        </div>
      )}

      {!compact && skipped.length > 0 && (
        <details className="selection-reasons" data-testid="skipped-agents" open>
          <summary className="muted">Not spawned ({skipped.length})</summary>
          <ul>
            {skipped.map(([agentId, reason]) => (
              <li key={agentId} className="step-meta" data-testid={`skipped-${agentId}`}>
                <strong>{agentId}</strong>: {reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      {!compact && <CostSummary workflow={workflow} />}

      {workflow.final_result && Object.keys(workflow.final_result).length > 0 && (
        <div style={{ marginTop: 16 }} data-testid="workflow-result" className="workflow-result-fade">
          <h3 className="panel-title">Result</h3>
          {answer ? (
            <pre className="answer" data-testid="workflow-answer">
              {answer}
            </pre>
          ) : (
            <pre className="answer">{JSON.stringify(workflow.final_result, null, 2)}</pre>
          )}
          {Array.isArray(workflow.final_result.contributors) &&
            workflow.final_result.contributors.length > 0 && (
              <details className="selection-reasons" open data-testid="result-contributors">
                <summary className="muted">
                  Agent contributions ({workflow.final_result.contributors.length})
                </summary>
                <ul>
                  {(workflow.final_result.contributors as Array<Record<string, unknown>>).map(
                    (item, index) => (
                      <li key={`${String(item.node_key ?? index)}`} className="step-meta">
                        <strong>{String(item.agent_id ?? "agent")}</strong>
                        {item.summary ? `: ${String(item.summary)}` : ""}
                        {item.node_key ? ` · step ${String(item.node_key)}` : ""}
                      </li>
                    ),
                  )}
                </ul>
              </details>
            )}
        </div>
      )}

      {showAdvanced && (
        <pre className="details-block" style={{ marginTop: 12 }}>
          {JSON.stringify(
            {
              id: workflow.id,
              task_id: workflow.task_id,
              total_cost_usd: workflow.total_cost_usd,
              selection: workflow.selection,
            },
            null,
            2,
          )}
        </pre>
      )}
    </section>
  );
}
