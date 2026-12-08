"use client";

import type {
  ExecutionSummary,
  ModelCallSummary,
  NodeView,
  WorkflowView,
} from "@/lib/types";

type AttemptRow = {
  node: NodeView;
  execution: ExecutionSummary;
};

type CallRow = AttemptRow & {
  call: ModelCallSummary;
  callIndex: number;
  callCount: number;
  fallbackFrom: string | null;
};

const TOKEN_FORMATTER = new Intl.NumberFormat("en-US");

function statusTone(status: string): string {
  if (status === "completed" || status === "succeeded") {
    return "ok";
  }
  if (
    status === "failed" ||
    status === "cancelled" ||
    status === "invalid_output" ||
    status === "timed_out" ||
    status === "budget_exceeded"
  ) {
    return "err";
  }
  if (status === "running") {
    return "info";
  }
  return "";
}

export function formatUsd(value: number): string {
  const amount = Number.isFinite(value) ? value : 0;
  const absolute = Math.abs(amount);
  if (absolute > 0 && absolute < 0.00000001) {
    return `${amount < 0 ? "-" : ""}<$0.00000001`;
  }
  const digits = absolute > 0 && absolute < 0.0001 ? 8 : 4;
  return `$${amount.toFixed(digits)}`;
}

function executionRows(workflow: WorkflowView): AttemptRow[] {
  return workflow.nodes.flatMap((node) =>
    node.executions.map((execution) => ({ node, execution })),
  );
}

function modelCallRows(rows: AttemptRow[]): CallRow[] {
  return rows.flatMap(({ node, execution }) => {
    const recordedCalls = execution.model_calls ?? [];
    if (recordedCalls.length > 0) {
      return recordedCalls.map((call, callIndex) => ({
        node,
        execution,
        call,
        callIndex,
        callCount: recordedCalls.length,
        fallbackFrom:
          callIndex > 0
            ? (recordedCalls[callIndex - 1]?.model ??
              recordedCalls[callIndex - 1]?.provider ??
              null)
            : null,
      }));
    }

    return [
      {
        node,
        execution,
        call: {
          provider: execution.provider ?? "",
          model: execution.model ?? "",
          status: execution.status,
          routing_reason: execution.routing_reason,
          input_tokens: execution.input_tokens,
          output_tokens: execution.output_tokens,
          cost_usd: execution.cost_usd,
          latency_ms: execution.latency_ms,
          error_kind: execution.error_kind,
          error_message: execution.error_message,
        },
        callIndex: 0,
        callCount: 1,
        fallbackFrom:
          execution.fallback_from_model ?? execution.fallback_from_provider ?? null,
      },
    ];
  });
}

export function CostSummary({
  workflow,
  compact = false,
}: {
  workflow: WorkflowView;
  compact?: boolean;
}) {
  const rows = executionRows(workflow);
  const calls = modelCallRows(rows);
  const inputTokens = rows.reduce(
    (sum, row) => sum + (row.execution.input_tokens || 0),
    0,
  );
  const outputTokens = rows.reduce(
    (sum, row) => sum + (row.execution.output_tokens || 0),
    0,
  );
  const latencyMs = rows.reduce((sum, row) => sum + (row.execution.latency_ms || 0), 0);
  const fallbackCount = rows.reduce((sum, row) => {
    const recordedCalls = row.execution.model_calls ?? [];
    if (recordedCalls.length > 0) {
      return sum + Math.max(recordedCalls.length - 1, 0);
    }
    return (
      sum +
      Number(
        Boolean(
          row.execution.fallback_from_provider || row.execution.fallback_from_model,
        ),
      )
    );
  }, 0);

  if (rows.length === 0 && workflow.total_cost_usd <= 0) {
    return (
      <div
        className={`cost-summary${compact ? " is-compact" : ""}`}
        data-testid="cost-summary"
      >
        {!compact && <h3 className="panel-title">Cost & usage</h3>}
        <p className="meta">No token or cost data recorded for this run yet.</p>
      </div>
    );
  }

  return (
    <div
      className={`cost-summary${compact ? " is-compact" : ""}`}
      data-testid="cost-summary"
      aria-label="Cost and model usage"
    >
      {!compact && <h3 className="panel-title">Cost & usage</h3>}
      <div className="cost-totals">
        <div>
          <span className="meta">Total cost</span>
          <strong data-testid="cost-total">{formatUsd(workflow.total_cost_usd)}</strong>
        </div>
        <div>
          <span className="meta">Tokens</span>
          <strong>
            {TOKEN_FORMATTER.format(inputTokens)} in / {TOKEN_FORMATTER.format(outputTokens)} out
          </strong>
        </div>
        <div>
          <span className="meta">Attempts</span>
          <strong data-testid="cost-attempt-count">{TOKEN_FORMATTER.format(rows.length)}</strong>
        </div>
        <div>
          <span className="meta">Model calls</span>
          <strong data-testid="cost-model-call-count">
            {TOKEN_FORMATTER.format(calls.length)}
          </strong>
        </div>
        <div>
          <span className="meta">Fallbacks</span>
          <strong data-testid="cost-fallback-count">
            {TOKEN_FORMATTER.format(fallbackCount)}
          </strong>
        </div>
        <div>
          <span className="meta">Latency sum</span>
          <strong>{TOKEN_FORMATTER.format(Math.round(latencyMs))} ms</strong>
        </div>
      </div>

      <div className="cost-table-wrap">
        <table className="cost-table" data-testid="cost-breakdown">
          <caption className="sr-only">
            Model-call-level provider, token, cost, and latency details for this run
          </caption>
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Attempt</th>
              <th scope="col">Provider / model</th>
              <th scope="col">Tokens</th>
              <th scope="col">Cost</th>
              <th scope="col">Latency</th>
            </tr>
          </thead>
          <tbody>
            {calls.map(({ node, execution, call, callIndex, callCount, fallbackFrom }) => {
              return (
                <tr
                  key={`${node.id ?? node.key}-${execution.attempt}-${callIndex}`}
                  data-testid="cost-call-row"
                >
                  <td data-label="Step">
                    <span className="cost-cell-value">
                      {node.agent_name || node.agent_id}
                    </span>
                  </td>
                  <td data-label="Attempt">
                    <span className="cost-cell-value cost-attempt-value">
                      <span className="cost-attempt-label">#{execution.attempt}</span>
                      {callCount > 1 ? (
                        <span className="cost-call-label">
                          call {callIndex + 1}/{callCount}
                        </span>
                      ) : null}
                      <span className={`pill ${statusTone(call.status)}`}>
                        {call.status.replaceAll("_", " ")}
                      </span>
                    </span>
                  </td>
                  <td data-label="Provider / model">
                    <span className="cost-cell-value cost-provider-value">
                      <span className="cost-model-name">
                        {call.provider || "—"}
                        {call.model ? ` / ${call.model}` : ""}
                      </span>
                      {fallbackFrom ? (
                        <span className="meta cost-routing-note">Fallback from {fallbackFrom}</span>
                      ) : null}
                      {call.routing_reason ? (
                        <span className="meta cost-routing-note">{call.routing_reason}</span>
                      ) : null}
                    </span>
                  </td>
                  <td data-label="Tokens">
                    <span className="cost-cell-value">
                      {TOKEN_FORMATTER.format(call.input_tokens)}/
                      {TOKEN_FORMATTER.format(call.output_tokens)}
                    </span>
                  </td>
                  <td data-label="Cost">
                    <span className="cost-cell-value">{formatUsd(call.cost_usd)}</span>
                  </td>
                  <td data-label="Latency">
                    <span className="cost-cell-value">
                      {TOKEN_FORMATTER.format(Math.round(call.latency_ms))} ms
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
