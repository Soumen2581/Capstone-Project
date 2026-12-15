"use client";

import { ArrowRight, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { formatUsd } from "@/components/CostSummary";
import { getMetrics, getOperatorLimits, listWorkflows } from "@/lib/api";
import type {
  MetricsSummary,
  OperatorLimits,
  WorkflowStatus,
  WorkflowView,
} from "@/lib/types";

type LoadState = "loading" | "ready" | "error";

type UsageBillingPanelProps = {
  limits: OperatorLimits | null;
  onConnected?: () => void;
  onLimitsChange?: (limits: OperatorLimits) => void;
  onOpenRun: (workflowId: string) => void;
};

type SourceErrors = Partial<Record<"metrics" | "runs" | "limits", string>>;

type SlowestAgent = NonNullable<MetricsSummary["slowest_agent"]> & {
  workflow_id?: string;
  node_key?: string;
  provider?: string | null;
  model?: string | null;
};

const NUMBER_FORMATTER = new Intl.NumberFormat("en-US");
const DATE_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
const USAGE_LOAD_TIMEOUT_MS = 10_000;

function statusTone(status: WorkflowStatus): string {
  if (status === "completed") return "ok";
  if (status === "failed" || status === "cancelled") return "err";
  if (status === "running") return "info";
  if (status === "awaiting_approval") return "warn";
  return "";
}

function readableIdentifier(value: string): string {
  return value.replaceAll("_", " ").replaceAll(".", " · ");
}

function readableModel(provider: string | null | undefined, model: string | null | undefined) {
  if (!model) return null;
  const providerPrefix = provider ? `${provider}:` : "";
  return providerPrefix && model.startsWith(providerPrefix)
    ? model.slice(providerPrefix.length)
    : model;
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "Unknown" : DATE_FORMATTER.format(parsed);
}

function sortedEntries(values: Record<string, number>): Array<[string, number]> {
  return Object.entries(values).sort((left, right) => right[1] - left[1]);
}

export function UsageBillingPanel({
  limits,
  onConnected,
  onLimitsChange,
  onOpenRun,
}: UsageBillingPanelProps) {
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);
  const [runs, setRuns] = useState<WorkflowView[]>([]);
  const [budgetLimits, setBudgetLimits] = useState<OperatorLimits | null>(limits);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [refreshing, setRefreshing] = useState(false);
  const [sourceErrors, setSourceErrors] = useState<SourceErrors>({});
  const activeLoad = useRef<AbortController | null>(null);

  const loadUsage = useCallback(async () => {
    activeLoad.current?.abort();
    const controller = new AbortController();
    activeLoad.current = controller;
    const hasRecordedData = metrics !== null || runs.length > 0 || budgetLimits !== null;
    if (hasRecordedData) {
      setRefreshing(true);
    } else {
      setLoadState("loading");
    }
    setSourceErrors({});

    const timeout = window.setTimeout(() => controller.abort(), USAGE_LOAD_TIMEOUT_MS);
    const [metricsResult, runsResult, limitsResult] = await Promise.allSettled([
      getMetrics(controller.signal),
      listWorkflows(50, controller.signal),
      getOperatorLimits(controller.signal),
    ]);
    window.clearTimeout(timeout);

    // A newer refresh or an unmount owns the screen now. Ignore this load so a late
    // response cannot overwrite newer data or update state after teardown.
    if (activeLoad.current !== controller) {
      return;
    }
    activeLoad.current = null;
    const nextErrors: SourceErrors = {};

    if (metricsResult.status === "fulfilled") {
      setMetrics(metricsResult.value);
    } else {
      nextErrors.metrics = "The all-time usage summary could not be loaded.";
    }
    if (runsResult.status === "fulfilled") {
      setRuns(runsResult.value);
    } else {
      nextErrors.runs = "Recent run costs could not be loaded.";
    }
    if (limitsResult.status === "fulfilled") {
      setBudgetLimits(limitsResult.value);
      onLimitsChange?.(limitsResult.value);
    } else {
      nextErrors.limits = "The current budget window could not be loaded.";
    }

    const allFailed =
      metricsResult.status === "rejected" &&
      runsResult.status === "rejected" &&
      limitsResult.status === "rejected";
    if (!allFailed) {
      onConnected?.();
    }
    setSourceErrors(nextErrors);
    setLoadState(allFailed && !hasRecordedData ? "error" : "ready");
    setRefreshing(false);
  }, [budgetLimits, metrics, onConnected, onLimitsChange, runs.length]);

  useEffect(() => {
    if (limits) {
      setBudgetLimits(limits);
    }
  }, [limits]);

  useEffect(() => {
    void loadUsage();
    return () => {
      activeLoad.current?.abort();
      activeLoad.current = null;
    };
    // The tab mounts on demand. Manual refresh handles later updates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const recentRuns = useMemo(() => runs.slice(0, 10), [runs]);
  const retryEntries = useMemo(
    () => sortedEntries(metrics?.retry_counts ?? {}),
    [metrics?.retry_counts],
  );
  const providerFailures = useMemo(
    () => sortedEntries(metrics?.failing_providers ?? {}),
    [metrics?.failing_providers],
  );
  const retryTotal = retryEntries.reduce((sum, [, count]) => sum + count, 0);
  const failureTotal = providerFailures.reduce((sum, [, count]) => sum + count, 0);
  const workflowCount = metrics?.workflow_count ?? 0;
  const averageCost = workflowCount > 0 ? (metrics?.total_cost_usd ?? 0) / workflowCount : 0;
  const slowest = (metrics?.slowest_agent ?? null) as SlowestAgent | null;
  const budgetCap = budgetLimits?.budget_cap_usd ?? null;
  const budgetSpend = budgetLimits?.budget_spent_usd ?? 0;
  const budgetPercent =
    budgetCap != null && budgetCap > 0
      ? Math.min(Math.max((budgetSpend / budgetCap) * 100, 0), 100)
      : null;
  const budgetReached = budgetCap != null && budgetSpend >= budgetCap;
  const hasSourceErrors = Object.keys(sourceErrors).length > 0;

  return (
    <section
      className="billing-workspace"
      aria-labelledby="billing-title"
      aria-busy={loadState === "loading" || refreshing}
      data-testid="usage-billing"
    >
      <div className="billing-heading">
        <div>
          <h2 id="billing-title">Usage &amp; billing</h2>
          <p>
            Estimated AI model usage recorded by Agent Mesh. Provider invoices remain
            the source of truth.
          </p>
        </div>
        <button
          type="button"
          className="px-btn ghost billing-refresh"
          onClick={() => void loadUsage()}
          disabled={refreshing || loadState === "loading"}
        >
          <RefreshCw size={15} aria-hidden />
          {refreshing ? "Refreshing…" : "Refresh usage"}
        </button>
      </div>

      {hasSourceErrors && (
        <div className="billing-load-error" role="alert">
          <p>
            {loadState === "error"
              ? "Usage and cost data could not be loaded. Check the Agent Mesh API, then try again."
              : "Some usage details could not be updated. Available recorded values are still shown."}
          </p>
          {loadState === "error" && (
            <button type="button" className="px-btn" onClick={() => void loadUsage()}>
              Try again
            </button>
          )}
        </div>
      )}

      {loadState === "loading" && (
        <div
          className="billing-loading"
          role="status"
          aria-live="polite"
          data-testid="billing-loading"
        >
          <span className="sr-only">Loading usage and cost details</span>
          <div className="billing-loading-strip" aria-hidden>
            <span />
            <span />
            <span />
            <span />
          </div>
          <div className="billing-loading-body" aria-hidden>
            <span />
            <span />
          </div>
        </div>
      )}

      {loadState !== "loading" && (
        <>
          {metrics ? (
            <dl className="billing-summary" aria-label="All-time recorded usage summary">
              <div>
                <dt>Total model spend</dt>
                <dd>
                  <span className="billing-summary-value" data-testid="billing-total-spend">
                    {formatUsd(metrics.total_cost_usd)}
                  </span>
                  <small>All recorded runs</small>
                </dd>
              </div>
              <div>
                <dt>Average per run</dt>
                <dd>
                  <span className="billing-summary-value" data-testid="billing-average-cost">
                    {formatUsd(averageCost)}
                  </span>
                  <small>
                    {NUMBER_FORMATTER.format(workflowCount)} {workflowCount === 1 ? "run" : "runs"}
                  </small>
                </dd>
              </div>
              <div>
                <dt>Total tokens</dt>
                <dd>
                  <span className="billing-summary-value" data-testid="billing-total-tokens">
                    {NUMBER_FORMATTER.format(metrics.token_totals.total)}
                  </span>
                  <small>
                    {NUMBER_FORMATTER.format(metrics.token_totals.input)} in ·{" "}
                    {NUMBER_FORMATTER.format(metrics.token_totals.output)} out
                  </small>
                </dd>
              </div>
              <div>
                <dt>Model attempts</dt>
                <dd>
                  <span className="billing-summary-value" data-testid="billing-attempts">
                    {NUMBER_FORMATTER.format(metrics.attempt_count)}
                  </span>
                  <small>{NUMBER_FORMATTER.format(retryTotal)} retries</small>
                </dd>
              </div>
            </dl>
          ) : (
            <section className="billing-source-unavailable" aria-labelledby="billing-summary-error">
              <h3 id="billing-summary-error">Usage summary unavailable</h3>
              <p>{sourceErrors.metrics ?? "No all-time usage summary is available yet."}</p>
            </section>
          )}

          <section
            className={`billing-budget${budgetReached ? " reached" : ""}`}
            aria-labelledby="billing-budget-title"
            data-testid="billing-budget"
          >
            <div className="billing-budget-copy">
              <div>
                <h3 id="billing-budget-title">Current budget window</h3>
                <p>
                  {sourceErrors.limits && !budgetLimits
                    ? sourceErrors.limits
                    : budgetLimits && budgetCap != null
                      ? `${budgetLimits.budget_window_hours}-hour rolling workspace limit`
                      : budgetLimits
                        ? "No workspace budget cap is currently enforced"
                        : "Workspace budget status is not available yet"}
                </p>
              </div>
              <div className="billing-budget-value">
                <strong>{budgetLimits && budgetCap != null ? formatUsd(budgetSpend) : "—"}</strong>
                <span>
                  {!budgetLimits
                    ? "Unavailable"
                    : budgetCap == null
                      ? "No cap set"
                      : `of ${formatUsd(budgetCap)}`}
                </span>
                {budgetReached && <em>Budget reached</em>}
              </div>
            </div>
            {budgetPercent != null && (
              <div
                className="billing-budget-progress"
                role="progressbar"
                aria-label="Rolling budget used"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(budgetPercent)}
                aria-valuetext={
                  budgetReached
                    ? `Budget reached: ${formatUsd(budgetSpend)} of ${formatUsd(budgetCap!)}`
                    : `${Math.round(budgetPercent)}% used`
                }
              >
                <span style={{ width: `${budgetPercent}%` }} />
              </div>
            )}
            <p className="billing-budget-note">
              {budgetLimits && budgetCap == null
                ? "All-time spend remains available above; rolling spend is reported when a cap is active."
                : "Rolling-window spend resets independently from the all-time total above."}
            </p>
          </section>

          <div className={`billing-detail-grid${metrics ? "" : " single"}`}>
            <section className="billing-ledger" aria-labelledby="billing-ledger-title">
              <div className="billing-section-head">
                <div>
                  <h3 id="billing-ledger-title">Recent run costs</h3>
                  <p>Recorded model spend for your latest tasks.</p>
                </div>
                <span>{Math.min(recentRuns.length, 10)} shown</span>
              </div>

              {sourceErrors.runs && recentRuns.length === 0 ? (
                <div className="billing-empty billing-source-empty">
                  <h4>Recent run costs unavailable</h4>
                  <p>{sourceErrors.runs} Refresh usage to try again.</p>
                </div>
              ) : recentRuns.length === 0 ? (
                <div className="billing-empty" data-testid="billing-empty">
                  <h4>No usage recorded yet</h4>
                  <p>Run a task to see its estimated model cost and token usage here.</p>
                </div>
              ) : (
                <div className="billing-table-wrap">
                  <table className="billing-table">
                    <caption className="sr-only">
                      Recent task runs with status, date, and recorded model spend
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">Task</th>
                        <th scope="col">Status</th>
                        <th scope="col">Created</th>
                        <th scope="col">Recorded spend</th>
                        <th scope="col"><span className="sr-only">Actions</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {recentRuns.map((run) => (
                        <tr key={run.id} data-testid="billing-run-row">
                          <td data-label="Task">
                            <span className="billing-run-title" title={run.request}>
                              {run.request || "Untitled task"}
                            </span>
                          </td>
                          <td data-label="Status">
                            <span className={`pill ${statusTone(run.status)}`}>
                              {readableIdentifier(run.status)}
                            </span>
                          </td>
                          <td data-label="Created">
                            <time dateTime={run.created_at}>{formatDate(run.created_at)}</time>
                          </td>
                          <td data-label="Recorded spend" className="billing-money">
                            {formatUsd(run.total_cost_usd)}
                          </td>
                          <td className="billing-table-action">
                            <button
                              type="button"
                              className="billing-run-link"
                              onClick={() => onOpenRun(run.id)}
                              aria-label={`View run details for ${run.request || "untitled task"}`}
                            >
                              View run
                              <ArrowRight size={14} aria-hidden />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {metrics && (
              <aside className="billing-signals" aria-labelledby="billing-signals-title">
                <div className="billing-section-head">
                  <div>
                    <h3 id="billing-signals-title">Cost signals</h3>
                    <p>Operational patterns that can increase spend.</p>
                  </div>
                </div>

                <dl className="billing-signal-list">
                  <div>
                    <dt>Retries</dt>
                    <dd>
                      <span className="billing-signal-value">
                        {NUMBER_FORMATTER.format(retryTotal)}
                      </span>
                      {retryEntries.length > 0 ? (
                        <small className="billing-signal-breakdown">
                          {retryEntries.slice(0, 2).map(([name, count]) => (
                            <span key={name}>
                              <span>{readableIdentifier(name)}</span>
                              <strong>{NUMBER_FORMATTER.format(count)}</strong>
                            </span>
                          ))}
                        </small>
                      ) : (
                        <small>No retry activity</small>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Provider failures</dt>
                    <dd>
                      <span className="billing-signal-value">
                        {NUMBER_FORMATTER.format(failureTotal)}
                      </span>
                      {providerFailures.length > 0 ? (
                        <small className="billing-signal-breakdown">
                          {providerFailures.slice(0, 2).map(([name, count]) => (
                            <span key={name}>
                              <span>{readableIdentifier(name)}</span>
                              <strong>{NUMBER_FORMATTER.format(count)}</strong>
                            </span>
                          ))}
                        </small>
                      ) : (
                        <small>No provider failures</small>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt>Slowest agent</dt>
                    <dd>
                      <span className="billing-signal-value">
                        {slowest ? `${NUMBER_FORMATTER.format(slowest.latency_ms)} ms` : "—"}
                      </span>
                      {slowest ? (
                        <small className="billing-slowest-agent">
                          <span>{readableIdentifier(slowest.node_key || slowest.agent_id)}</span>
                          {slowest.provider || slowest.model ? (
                            <span>
                              {[slowest.provider, readableModel(slowest.provider, slowest.model)]
                                .filter(Boolean)
                                .join(" · ")}
                            </span>
                          ) : null}
                        </small>
                      ) : (
                        <small>No completed attempt data</small>
                      )}
                    </dd>
                  </div>
                </dl>
              </aside>
            )}
          </div>
        </>
      )}
    </section>
  );
}
