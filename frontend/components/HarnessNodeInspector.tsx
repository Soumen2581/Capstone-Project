"use client";

import { useEffect, useState } from "react";

import { listHarnessExecutions } from "@/lib/api";
import type { HarnessSnapshotView } from "@/lib/types";

type HarnessNodeInspectorProps = {
  taskId: string;
  nodeKey: string;
};

export function HarnessNodeInspector({ taskId, nodeKey }: HarnessNodeInspectorProps) {
  const [snapshots, setSnapshots] = useState<HarnessSnapshotView[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void listHarnessExecutions({ task_id: taskId, node_key: nodeKey, limit: 5 })
      .then((rows) => {
        if (!cancelled) {
          setSnapshots(rows);
          setLoading(false);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setSnapshots([]);
          setError(cause instanceof Error ? cause.message : "Harness lookup failed");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [taskId, nodeKey]);

  if (loading) {
    return <p className="meta">Loading harness snapshot…</p>;
  }
  if (error) {
    return (
      <p className="meta" role="status">
        Harness inspector unavailable: {error}
      </p>
    );
  }
  if (snapshots.length === 0) {
    return (
      <p className="meta" data-testid={`harness-empty-${nodeKey}`}>
        No harness snapshot for this node yet.
      </p>
    );
  }

  const latest = snapshots[0]!;
  return (
    <div className="harness-inspector" data-testid={`harness-inspector-${nodeKey}`}>
      <p className="step-meta">
        Harness · {latest.state}
        {latest.provider ? ` · ${latest.provider}` : ""}
        {latest.model ? ` / ${latest.model}` : ""}
        {` · tools ${latest.tool_call_count}/${latest.tool_policy.max_tool_calls}`}
        {latest.retry_count > 0 ? ` · retries ${latest.retry_count}` : ""}
      </p>
      {latest.error && <p className="meta">Error: {latest.error}</p>}
      {latest.tool_policy.allowed_tools.length > 0 && (
        <p className="meta">
          Allowed: {latest.tool_policy.allowed_tools.slice(0, 8).join(", ")}
          {latest.tool_policy.allowed_tools.length > 8 ? "…" : ""}
        </p>
      )}
      <details>
        <summary className="muted">Context summary</summary>
        <pre className="details-block" style={{ marginTop: 8 }}>
          {JSON.stringify(latest.context_summary, null, 2)}
        </pre>
      </details>
    </div>
  );
}
