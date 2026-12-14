"use client";

import { useEffect, useRef, useState } from "react";

import { getWorkflow, streamWorkflowEvents } from "@/lib/api";
import {
  TERMINAL_STATUSES,
  type WorkflowStreamEvent,
  type WorkflowStreamState,
  type WorkflowView,
} from "@/lib/types";

type UseWorkflowStreamOptions = {
  workflowId: string | null;
  initialWorkflow?: WorkflowView | null;
  enabled?: boolean;
  onWorkflow?: (workflow: WorkflowView, event: WorkflowStreamEvent | null) => void;
  maxReconnectAttempts?: number;
  pollingIntervalMs?: number;
};

type WorkflowStreamResult = {
  workflow: WorkflowView | null;
  state: WorkflowStreamState;
  error: string | null;
  lastEventId: string | null;
};

const DEFAULT_MAX_RECONNECT_ATTEMPTS = 4;
const DEFAULT_POLLING_INTERVAL_MS = 1_500;
const MAX_RECONNECT_DELAY_MS = 8_000;

/**
 * Keep one authoritative live connection for a workflow.
 *
 * The last snapshot remains available while reconnecting. After bounded stream
 * failures, polling takes over so a proxy or browser without streaming support cannot
 * strand an active run. Polling stops as soon as a terminal workflow is observed.
 */
export function useWorkflowStream({
  workflowId,
  initialWorkflow = null,
  enabled = true,
  onWorkflow,
  maxReconnectAttempts = DEFAULT_MAX_RECONNECT_ATTEMPTS,
  pollingIntervalMs = DEFAULT_POLLING_INTERVAL_MS,
}: UseWorkflowStreamOptions): WorkflowStreamResult {
  const [workflow, setWorkflow] = useState<WorkflowView | null>(initialWorkflow);
  const [state, setState] = useState<WorkflowStreamState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [lastEventId, setLastEventId] = useState<string | null>(null);
  const onWorkflowRef = useRef(onWorkflow);
  const initialWorkflowRef = useRef(initialWorkflow);

  useEffect(() => {
    onWorkflowRef.current = onWorkflow;
  }, [onWorkflow]);

  useEffect(() => {
    initialWorkflowRef.current = initialWorkflow;
  }, [initialWorkflow]);

  useEffect(() => {
    const seed = initialWorkflowRef.current;
    setWorkflow(seed?.id === workflowId ? seed : null);
    setLastEventId(null);
    setError(null);
  }, [workflowId]);

  useEffect(() => {
    if (initialWorkflow?.id === workflowId) {
      setWorkflow(initialWorkflow);
    }
  }, [initialWorkflow, workflowId]);

  useEffect(() => {
    if (!enabled || !workflowId) {
      setState("idle");
      return;
    }
    const seed = initialWorkflowRef.current?.id === workflowId ? initialWorkflowRef.current : null;
    if (seed && TERMINAL_STATUSES.has(seed.status)) {
      setState("closed");
      return;
    }

    let active = true;
    let cursor: string | null = null;
    let currentWorkflow = seed;
    const controller = new AbortController();

    const publish = (next: WorkflowView, event: WorkflowStreamEvent | null) => {
      if (!active) {
        return;
      }
      currentWorkflow = next;
      setWorkflow(next);
      onWorkflowRef.current?.(next, event);
    };

    const pollUntilTerminal = async () => {
      setState("polling");
      while (active && !controller.signal.aborted) {
        try {
          const next = await getWorkflow(workflowId);
          publish(next, null);
          setError(null);
          if (TERMINAL_STATUSES.has(next.status)) {
            setState("closed");
            return;
          }
        } catch (pollError) {
          if (!active || controller.signal.aborted) {
            return;
          }
          setError(errorMessage(pollError));
        }
        if (!(await delay(pollingIntervalMs, controller.signal))) {
          return;
        }
      }
    };

    const connect = async () => {
      let failures = 0;
      while (active && !controller.signal.aborted) {
        setState(failures === 0 ? "connecting" : "reconnecting");
        try {
          let receivedFrame = false;
          for await (const event of streamWorkflowEvents(workflowId, {
            after: cursor,
            signal: controller.signal,
          })) {
            if (!active) {
              return;
            }
            receivedFrame = true;
            setState("live");
            setError(null);
            if (event.id) {
              cursor = event.id;
              setLastEventId(event.id);
            }
            publish(event.workflow, event);
            if (TERMINAL_STATUSES.has(event.workflow.status)) {
              setState("closed");
              return;
            }
          }

          if (!active || controller.signal.aborted) {
            return;
          }
          if (currentWorkflow && TERMINAL_STATUSES.has(currentWorkflow.status)) {
            setState("closed");
            return;
          }
          throw new Error(
            receivedFrame
              ? "Live updates ended before the run finished"
              : "The live update stream closed before sending a snapshot",
          );
        } catch (streamError) {
          if (!active || controller.signal.aborted || isAbortError(streamError)) {
            return;
          }
          failures += 1;
          setError(errorMessage(streamError));
          if (failures > maxReconnectAttempts) {
            await pollUntilTerminal();
            return;
          }
          setState("reconnecting");
          const reconnectDelay = Math.min(
            MAX_RECONNECT_DELAY_MS,
            500 * 2 ** Math.max(0, failures - 1),
          );
          if (!(await delay(reconnectDelay, controller.signal))) {
            return;
          }
        }
      }
    };

    void connect().catch((unexpectedError: unknown) => {
      if (!active || controller.signal.aborted) {
        return;
      }
      setState("error");
      setError(errorMessage(unexpectedError));
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [
    enabled,
    maxReconnectAttempts,
    pollingIntervalMs,
    workflowId,
  ]);

  return { workflow, state, error, lastEventId };
}

function delay(milliseconds: number, signal: AbortSignal): Promise<boolean> {
  if (signal.aborted) {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve(true);
    }, milliseconds);
    const onAbort = () => {
      window.clearTimeout(timer);
      resolve(false);
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Live workflow updates are unavailable";
}
