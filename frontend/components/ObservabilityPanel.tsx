"use client";

import { useCallback, useEffect, useState } from "react";

import { getLangsmithStatus, listLangsmithSpans } from "@/lib/api";
import type { LangsmithStatusView, TraceSpanView } from "@/lib/types";

function smithProjectUrl(project: string | null, endpoint: string | null): string | null {
  if (!project) return null;
  // Public LangSmith app host (API endpoint is api.smith.langchain.com).
  const host =
    endpoint?.includes("api.smith.langchain.com") || !endpoint
      ? "https://smith.langchain.com"
      : endpoint.replace("api.", "");
  return `${host.replace(/\/$/, "")}/o/default/projects/p/${encodeURIComponent(project)}`;
}

export function ObservabilityPanel() {
  const [status, setStatus] = useState<LangsmithStatusView | null>(null);
  const [spans, setSpans] = useState<TraceSpanView[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [nextStatus, nextSpans] = await Promise.all([
        getLangsmithStatus(),
        listLangsmithSpans(10),
      ]);
      setStatus(nextStatus);
      setSpans(nextSpans);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to load observability status");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const projectLink = smithProjectUrl(status?.project ?? null, status?.endpoint ?? null);

  return (
    <section
      className="panel"
      data-testid="observability-panel"
      aria-labelledby="observability-title"
    >
      <div className="panel-head">
        <div>
          <h2 className="panel-title" id="observability-title">
            Observability
          </h2>
          <p className="muted">
            LangSmith tracing status for harness attempts. Requires{" "}
            <code>LANGSMITH_TRACING=true</code> and an API key on the backend.
          </p>
        </div>
        <button type="button" className="px-btn" onClick={() => void refresh()} disabled={loading}>
          Refresh
        </button>
      </div>

      {loading && <p className="muted">Loading…</p>}
      {error && (
        <p className="banner warn" role="alert">
          {error}
        </p>
      )}

      {status && !loading && (
        <div className="stack-gap">
          <p className="step-meta">
            Tracing{" "}
            <strong>{status.enabled ? "active" : "off"}</strong>
            {" · flag "}
            {status.tracing_flag ? "on" : "off"}
            {" · key "}
            {status.api_key_configured ? "configured" : "missing"}
            {" · SDK "}
            {status.sdk_available ? "ready" : "local spans only"}
            {" · "}
            {status.recent_span_count} recent span
            {status.recent_span_count === 1 ? "" : "s"}
          </p>
          <p className="meta">
            Project: {status.project ?? "—"}
            {projectLink && status.enabled && (
              <>
                {" · "}
                <a href={projectLink} target="_blank" rel="noreferrer">
                  Open LangSmith project
                </a>
              </>
            )}
          </p>
        </div>
      )}

      {spans.length > 0 && (
        <details className="selection-reasons" style={{ marginTop: 12 }} open>
          <summary className="muted">Recent local spans ({spans.length})</summary>
          <ul>
            {spans.map((span) => (
              <li key={span.run_id} className="step-meta">
                <code>{span.name}</code>
                {span.duration_ms != null ? ` · ${Math.round(span.duration_ms)} ms` : ""}
                {span.metadata.agent_id ? ` · ${String(span.metadata.agent_id)}` : ""}
                {span.metadata.node_key ? ` / ${String(span.metadata.node_key)}` : ""}
                {span.error ? ` · error: ${span.error}` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
