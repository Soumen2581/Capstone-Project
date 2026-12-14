"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AgentDrawer } from "@/components/AgentDrawer";
import { AgentDirectory } from "@/components/AgentDirectory";
import { AgentRegistryPanel } from "@/components/AgentRegistryPanel";
import { AgentStrip } from "@/components/AgentStrip";
import { AppShell, type NavTab } from "@/components/AppShell";
import { ChatThread } from "@/components/ChatThread";
import { ConversationSidebar } from "@/components/ConversationSidebar";
import { MessagesPanel } from "@/components/MessagesPanel";
import { OfficeAuthGate } from "@/components/OfficeAuthGate";
import { SettingsPanel, type ProviderFeedback } from "@/components/SettingsPanel";
import { TaskComposer } from "@/components/TaskComposer";
import { UsageBillingPanel } from "@/components/UsageBillingPanel";
import { WorkflowBuilder } from "@/components/WorkflowBuilder";
import { WorkflowProgress } from "@/components/WorkflowProgress";
import { useWorkflowStream } from "@/hooks/useWorkflowStream";
import {
  ApiError,
  cancelWorkflow,
  connectProvider,
  controlNode,
  deleteTaskAttachment,
  disconnectProvider,
  enrollAgent,
  getMailbox,
  getMemory,
  getOffice,
  getOperatorId,
  getOperatorLimits,
  getRoutingPolicy,
  getThread,
  getWorkflow,
  listAgents,
  listArtifacts,
  listCapabilities,
  listProviders,
  listWorkflows,
  previewPlan,
  refreshProviderModels,
  setAgentEnabled,
  setAgentModelBinding,
  setOperatorId,
  submitGenerativeTask,
  submitTask,
  testProvider,
  updateRoutingPolicy,
  uploadTaskAttachment,
} from "@/lib/api";
import {
  conversationTips,
  demoOnly,
  getFreeOnly,
  hasUsableModels,
  liveModels,
  setFreeOnly,
} from "@/lib/office";
import type {
  AgentEnrollment,
  AgentMailbox,
  AgentSummary,
  ArtifactView,
  MemoryView,
  OfficeSnapshot,
  OperatorLimits,
  ProviderStatus,
  RoutingPolicy,
  RoutingStrategy,
  WorkflowStreamEvent,
  WorkflowView,
} from "@/lib/types";
import { TERMINAL_STATUSES } from "@/lib/types";

type MailFolder = "inbox" | "sent" | "archive";

const CONNECTION_ERROR =
  "Couldn’t reach the Agent Mesh API. Check that the service is running, then try again.";
const SESSION_ERROR = "Your workspace session needs to be refreshed. Sign in again to reconnect.";
const OFFICE_REFRESH_INTERVAL_MS = 10_000;
const OFFICE_POLL_TABS = new Set<NavTab>(["home", "agents", "messages"]);

function workspaceError(cause: unknown, fallback: string): string {
  if (cause instanceof ApiError && cause.status === 401) {
    return SESSION_ERROR;
  }
  if (cause instanceof Error) {
    return cause.message === "Failed to fetch" ? CONNECTION_ERROR : cause.message;
  }
  return fallback;
}

function writeWorkflowToUrl(workflowId: string | null): void {
  const url = new URL(window.location.href);
  if (workflowId) {
    url.searchParams.set("workflow", workflowId);
  } else {
    url.searchParams.delete("workflow");
  }
  window.history.replaceState(window.history.state, "", url);
}

export default function OfficePage() {
  return (
    <OfficeAuthGate>
      <OfficeWorkspace />
    </OfficeAuthGate>
  );
}

function OfficeWorkspace() {
  const [tab, setTab] = useState<NavTab>("home");
  const [office, setOffice] = useState<OfficeSnapshot | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [mailbox, setMailbox] = useState<AgentMailbox | null>(null);
  const [mailFolder, setMailFolder] = useState<MailFolder>("inbox");
  const [memory, setMemory] = useState<MemoryView[]>([]);
  const [deskArtifacts, setDeskArtifacts] = useState<ArtifactView[]>([]);
  const [agentDetailsLoading, setAgentDetailsLoading] = useState(false);
  const [request, setRequest] = useState("");
  const [taskFiles, setTaskFiles] = useState<File[]>([]);
  const [uploadingAttachments, setUploadingAttachments] = useState(false);
  const [requireApproval, setRequireApproval] = useState(false);
  const [maxCost, setMaxCost] = useState("");
  const [actor, setActor] = useState("operator");
  const [submitting, setSubmitting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [workflow, setWorkflow] = useState<WorkflowView | null>(null);
  // Completed earlier turns of the active conversation, oldest first. The active turn
  // stays in `workflow`; these render above it so a follow-up reads as one thread.
  const [threadHistory, setThreadHistory] = useState<WorkflowView[]>([]);
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [registry, setRegistry] = useState<AgentSummary[]>([]);
  const [registryLoadState, setRegistryLoadState] = useState<
    "idle" | "loading" | "ready" | "error"
  >("idle");
  const [capabilities, setCapabilities] = useState<string[]>([]);
  const [registryBusy, setRegistryBusy] = useState<string | null>(null);
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [providerLoadState, setProviderLoadState] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const [pickAgents, setPickAgents] = useState(false);
  const [selectedAgents, setSelectedAgents] = useState<string[]>([]);
  const [routingStrategy, setRoutingStrategy] = useState<RoutingStrategy>("auto");
  const [sharedModel, setSharedModel] = useState("");
  const [modelOverrides, setModelOverrides] = useState<Record<string, string>>({});
  const [bindingBusy, setBindingBusy] = useState<string | null>(null);
  const [routingPolicy, setRoutingPolicy] = useState<RoutingPolicy>({
    provider_priority: [],
    blocked_models: [],
  });
  const [policyBusy, setPolicyBusy] = useState(false);
  const [providerKeys, setProviderKeys] = useState<Record<string, string>>({});
  const [providerBusy, setProviderBusy] = useState<string | null>(null);
  const [providerMessage, setProviderMessage] = useState<string | null>(null);
  const [providerFeedback, setProviderFeedback] = useState<ProviderFeedback | null>(null);
  const [limits, setLimits] = useState<OperatorLimits | null>(null);
  const [freeOnly, setFreeOnlyState] = useState(true);
  const [advancedComposer, setAdvancedComposer] = useState(false);
  const [advancedSettings, setAdvancedSettings] = useState(false);
  const [advancedWorkflow, setAdvancedWorkflow] = useState(false);
  const [advancedDrawer, setAdvancedDrawer] = useState(false);
  const [showMsgDev, setShowMsgDev] = useState(false);
  const [conversations, setConversations] = useState<WorkflowView[]>([]);
  const [, setComposerMode] = useState<"new" | "followup">("new");
  const [pendingTaskBrief, setPendingTaskBrief] = useState<string | null>(null);
  const restoredWorkflow = useRef(false);
  const drawerTriggerRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    setActor(getOperatorId());
    setFreeOnlyState(getFreeOnly());
  }, []);

  const refreshLimits = useCallback(async () => {
    try {
      setLimits(await getOperatorLimits());
    } catch {
      setLimits(null);
    }
  }, []);

  const refreshOffice = useCallback(async () => {
    try {
      setOffice(await getOffice());
      setError((current) =>
        current === CONNECTION_ERROR || current === SESSION_ERROR ? null : current,
      );
    } catch (cause) {
      setError(workspaceError(cause, "Failed to load the workspace"));
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      setConversations(await listWorkflows(50));
    } catch {
      /* keep prior list */
    }
  }, []);

  const handleStreamWorkflow = useCallback(
    (next: WorkflowView, event: WorkflowStreamEvent | null) => {
      setWorkflow((current) => (current?.id === next.id ? next : current));
      setConversations((current) => {
        const withoutCurrent = current.filter((item) => item.id !== next.id);
        return [next, ...withoutCurrent].slice(0, 50);
      });
      if (
        TERMINAL_STATUSES.has(next.status) ||
        event?.event?.event_type === "team_designed"
      ) {
        void refreshConversations();
      }
    },
    [refreshConversations],
  );

  const liveStream = useWorkflowStream({
    workflowId: workflow?.id ?? null,
    initialWorkflow: workflow,
    enabled: Boolean(workflow && !TERMINAL_STATUSES.has(workflow.status)),
    onWorkflow: handleStreamWorkflow,
  });

  useEffect(() => {
    const immediate = window.setTimeout(() => {
      void refreshLimits();
      void refreshConversations();
    }, 0);
    return () => {
      window.clearTimeout(immediate);
    };
  }, [refreshLimits, refreshConversations]);

  useEffect(() => {
    if (!OFFICE_POLL_TABS.has(tab)) {
      return;
    }

    let stopped = false;
    let inFlight = false;
    let timer: number | null = null;

    const clearTimer = () => {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    };
    const schedule = () => {
      clearTimer();
      if (!stopped && document.visibilityState === "visible") {
        timer = window.setTimeout(() => void refresh(), OFFICE_REFRESH_INTERVAL_MS);
      }
    };
    const refresh = async () => {
      if (stopped || inFlight || document.visibilityState !== "visible") {
        return;
      }
      inFlight = true;
      try {
        await refreshOffice();
      } finally {
        inFlight = false;
        schedule();
      }
    };
    const resume = () => {
      clearTimer();
      if (document.visibilityState === "visible") {
        void refresh();
      }
    };
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        resume();
      } else {
        clearTimer();
      }
    };

    void refresh();
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("focus", resume);
    return () => {
      stopped = true;
      clearTimer();
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("focus", resume);
    };
  }, [refreshOffice, tab]);

  useEffect(() => {
    let cancelled = false;
    void listProviders()
      .then((nextProviders) => {
        if (!cancelled) {
          setProviders(nextProviders);
          setProviderLoadState("ready");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setProviderLoadState("error");
        }
      });
    void Promise.all([listAgents(), getRoutingPolicy()])
      .then(([nextAgents, policy]) => {
        if (!cancelled) {
          setAgents(nextAgents);
          setRoutingPolicy(policy);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(workspaceError(cause, "Failed to load agents and providers"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selected) {
      setMailbox(null);
      setMemory([]);
      setDeskArtifacts([]);
      setAgentDetailsLoading(false);
      return;
    }
    let cancelled = false;
    setAgentDetailsLoading(true);
    setMailbox(null);
    setMemory([]);
    setDeskArtifacts([]);
    void Promise.all([
      getMailbox(selected),
      getMemory(selected),
      listArtifacts({ created_by: selected, limit: 20 }),
    ])
      .then(([nextMailbox, nextMemory, artifacts]) => {
        if (!cancelled) {
          setMailbox(nextMailbox);
          setMemory(nextMemory);
          setDeskArtifacts(artifacts);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(workspaceError(cause, "Failed to load the agent workspace"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAgentDetailsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selected]);

  const liveProviders = useMemo(
    () => providers.filter((provider) => !provider.demo),
    [providers],
  );
  const demoProviders = useMemo(
    () => providers.filter((provider) => provider.demo),
    [providers],
  );
  const modelOptions = useMemo(() => {
    const source = liveProviders.some((p) => p.models.length > 0) ? liveProviders : demoProviders;
    return source.flatMap((provider) =>
      provider.models.map((model) => ({
        id: model.id,
        label: model.demo
          ? `${model.id} · Offline demo`
          : `${model.id} · $${model.output_cost_per_million}/M out`,
        cost: model.output_cost_per_million,
        demo: model.demo,
      })),
    );
  }, [liveProviders, demoProviders]);

  const offlineDemo = providerLoadState === "ready" && demoOnly(providers);
  const noModels = providerLoadState === "ready" && !hasUsableModels(providers);

  const freeOnlyBlocked = useMemo(() => {
    if (!freeOnly || offlineDemo) {
      return null;
    }
    const live = liveModels(providers);
    if (live.length === 0) {
      return null;
    }
    const cheap = Math.min(...live.map((model) => model.output_cost_per_million));
    const isCostly = (id: string) => {
      const model = live.find((candidate) => candidate.id === id);
      return Boolean(
        model && model.output_cost_per_million > cheap && model.output_cost_per_million > 0,
      );
    };
    if (routingStrategy === "one" && sharedModel && isCostly(sharedModel)) {
      return "Free Only is on, the selected model is not the cheapest available. Choose Auto or a cheaper model in Advanced.";
    }
    if (routingStrategy === "mixed" && Object.values(modelOverrides).some(isCostly)) {
      return "Free Only is on, a pinned model is more expensive than necessary. Switch to Auto or cheaper models.";
    }
    return null;
  }, [freeOnly, offlineDemo, providers, routingStrategy, sharedModel, modelOverrides]);

  const chosenOffice = office?.agents.find((item) => item.agent.id === selected) ?? null;
  const chosenAgent =
    registry.find((agent) => agent.id === selected) ??
    agents.find((agent) => agent.id === selected) ??
    chosenOffice?.agent ??
    null;

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    const uploadedAttachmentIds: string[] = [];
    try {
      const parsedCost = maxCost.trim() === "" ? null : Number(maxCost);
      if (parsedCost !== null && (!Number.isFinite(parsedCost) || parsedCost <= 0)) {
        throw new Error("Budget must be a positive number.");
      }

      // Every fresh Start task designs a bespoke team. Follow-up sends remain on the
      // threaded endpoint until generative workflows can carry conversation context.
      if (!workflow) {
        const brief = request.trim();
        if (taskFiles.length > 0) {
          setUploadingAttachments(true);
          for (const file of taskFiles) {
            const uploaded = await uploadTaskAttachment(file);
            uploadedAttachmentIds.push(uploaded.id);
          }
          setUploadingAttachments(false);
        }
        setPendingTaskBrief(brief);
        const created = await submitGenerativeTask({
          request: brief,
          max_cost_usd: parsedCost,
          attachment_ids: uploadedAttachmentIds,
        });
        setThreadHistory([]);
        setWorkflow(created);
        writeWorkflowToUrl(created.id);
        setComposerMode("followup");
        setRequest("");
        setTaskFiles([]);
        setTab("home");
        void refreshOffice();
        void refreshConversations();
        return;
      }

      if (pickAgents && selectedAgents.length === 0) {
        throw new Error("Select at least one agent, or turn off Pick agents.");
      }
      if (freeOnlyBlocked) {
        throw new Error(freeOnlyBlocked);
      }
      const roster = pickAgents ? selectedAgents : agents.map((agent) => agent.id);
      const overrides: Record<string, string> = {};
      if (routingStrategy === "mixed") {
        for (const agentId of roster) {
          const model = modelOverrides[agentId];
          if (model) {
            overrides[agentId] = model;
          }
        }
        if (Object.keys(overrides).length === 0) {
          throw new Error("Mixed routing needs at least one per-agent model.");
        }
      }
      if (routingStrategy === "one" && !sharedModel) {
        throw new Error("One-model routing needs a shared model.");
      }
      // Any send while a chat is open continues that chat (one thread, full history).
      // "New task" clears the workflow first when the operator wants a fresh one.
      const parentWorkflow = workflow;
      const created = await submitTask({
        request: request.trim(),
        max_cost_usd: parsedCost,
        require_approval: requireApproval,
        agent_ids: pickAgents ? selectedAgents : null,
        routing_strategy: routingStrategy,
        shared_model: routingStrategy === "one" ? sharedModel : null,
        model_overrides: routingStrategy === "mixed" ? overrides : {},
        parent_workflow_id: parentWorkflow ? parentWorkflow.id : null,
      });
      setThreadHistory((history) => (parentWorkflow ? [...history, parentWorkflow] : []));
      setWorkflow(created);
      writeWorkflowToUrl(created.id);
      setComposerMode("followup");
      setRequest("");
      setTab("home");
      void refreshOffice();
      void refreshConversations();
      void listAgents().then(setAgents);
    } catch (cause) {
      // A multi-file upload can fail after earlier files were stored. Clean those
      // unattached rows up before leaving the local selection in place for a retry.
      // If task creation succeeded but its response was lost, the backend's in-use
      // guard returns 409 and preserves the bound files.
      await Promise.allSettled(uploadedAttachmentIds.map(deleteTaskAttachment));
      setError(cause instanceof ApiError || cause instanceof Error ? cause.message : "Submit failed");
    } finally {
      setPendingTaskBrief(null);
      setUploadingAttachments(false);
      setSubmitting(false);
    }
  };

  const refreshRegistry = useCallback(async () => {
    setRegistryLoadState("loading");
    try {
      const [all, enabled] = await Promise.all([
        listAgents({ includeDisabled: true }),
        listAgents(),
      ]);
      setRegistry(all);
      setAgents(enabled);
      setRegistryLoadState("ready");
    } catch (cause) {
      setRegistryLoadState("error");
      setError(workspaceError(cause, "Failed to load the agent directory"));
    }
  }, []);

  useEffect(() => {
    if (tab !== "agents" && tab !== "build") {
      return;
    }
    void refreshRegistry();
    if (capabilities.length === 0) {
      void listCapabilities()
        .then((items) => setCapabilities(items.map((item) => item.capability)))
        .catch(() => setCapabilities([]));
    }
  }, [tab, refreshRegistry, capabilities.length]);

  const toggleAgentEnabled = async (agent: AgentSummary) => {
    setRegistryBusy(agent.id);
    setError(null);
    try {
      await setAgentEnabled(agent.id, !agent.enabled);
      await refreshRegistry();
      void refreshOffice();
    } catch (cause) {
      setError(workspaceError(cause, "Failed to update the agent"));
    } finally {
      setRegistryBusy(null);
    }
  };

  const enrollNewAgent = async (body: AgentEnrollment): Promise<AgentSummary> => {
    const created = await enrollAgent(body);
    await refreshRegistry();
    void refreshOffice();
    return created;
  };

  const toggleAgent = (agentId: string) => {
    setSelectedAgents((current) =>
      current.includes(agentId)
        ? current.filter((id) => id !== agentId)
        : [...current, agentId],
    );
  };

  const runControl = useCallback(
    async (action: "approve" | "reject" | "retry" | "skip" | "cancel", nodeKey?: string) => {
      if (!workflow) {
        return;
      }
      setError(null);
      setBusy(true);
      try {
        const next =
          action === "cancel"
            ? await cancelWorkflow(workflow.id)
            : await controlNode(workflow.id, nodeKey ?? "", action, {
                reason: action === "reject" ? "rejected from the UI" : null,
              });
        setWorkflow(next);
        void refreshOffice();
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Action failed");
      } finally {
        setBusy(false);
      }
    },
    [refreshOffice, workflow],
  );

  const refreshProviders = useCallback(async () => {
    setProviderLoadState("loading");
    try {
      setProviders(await listProviders());
      setProviderLoadState("ready");
    } catch {
      setProviderLoadState("error");
    }
  }, []);

  const runProviderAction = useCallback(
    async (providerId: string, action: "connect" | "test" | "refresh" | "disconnect") => {
      setProviderBusy(providerId);
      setProviderMessage(null);
      setProviderFeedback(null);
      setError(null);
      try {
        let result;
        if (action === "connect") {
          const key = providerKeys[providerId]?.trim() ?? "";
          if (key.length < 8) {
            throw new Error("Enter an API key (at least 8 characters).");
          }
          result = await connectProvider(providerId, key);
          setProviderKeys((current) => ({ ...current, [providerId]: "" }));
        } else if (action === "test") {
          result = await testProvider(providerId);
        } else if (action === "refresh") {
          result = await refreshProviderModels(providerId);
        } else {
          result = await disconnectProvider(providerId);
        }
        const connectionStatus = result.provider.connection_status ?? "";
        const failedStatus = ["auth_failed", "unavailable", "error", "disconnected"].includes(
          connectionStatus,
        );
        const actionSucceeded =
          action === "disconnect" ? true : result.provider.configured && !failedStatus;
        setProviderFeedback({
          providerId,
          tone: actionSucceeded ? "success" : "error",
          message: result.message,
        });
        await refreshProviders();
      } catch (err) {
        setProviderFeedback({
          providerId,
          tone: "error",
          message: err instanceof Error ? err.message : "Provider action failed",
        });
      } finally {
        setProviderBusy(null);
      }
    },
    [providerKeys, refreshProviders],
  );

  const saveAgentBinding = useCallback(
    async (agentId: string, preferredModel: string | null) => {
      setBindingBusy(agentId);
      setError(null);
      try {
        const updated = await setAgentModelBinding(agentId, preferredModel);
        setAgents((current) => current.map((agent) => (agent.id === agentId ? updated : agent)));
        setRegistry((current) =>
          current.map((agent) => (agent.id === agentId ? updated : agent)),
        );
        void refreshOffice();
      } catch (err) {
        setError(workspaceError(err, "Failed to update agent binding"));
      } finally {
        setBindingBusy(null);
      }
    },
    [refreshOffice],
  );

  const saveRoutingPolicy = useCallback(async (next: RoutingPolicy) => {
    setPolicyBusy(true);
    setError(null);
    try {
      setRoutingPolicy(await updateRoutingPolicy(next));
      setProviderMessage("Routing policy saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save routing policy");
    } finally {
      setPolicyBusy(false);
    }
  }, []);

  const configuredProviderIds = useMemo(() => {
    const live = providers.filter((item) => item.configured && !item.demo).map((item) => item.name);
    return [
      ...routingPolicy.provider_priority.filter((id) => live.includes(id)),
      ...live.filter((id) => !routingPolicy.provider_priority.includes(id)),
    ];
  }, [providers, routingPolicy.provider_priority]);

  const catalogueModels = useMemo(
    () =>
      providers
        .filter((item) => !item.demo)
        .flatMap((item) => item.models.map((model) => ({ ...model, providerLabel: item.label }))),
    [providers],
  );

  const startNewTask = () => {
    setWorkflow(null);
    setThreadHistory([]);
    setPendingTaskBrief(null);
    setRequest("");
    setTaskFiles([]);
    setComposerMode("new");
    setAdvancedComposer(false);
    setTab("home");
    writeWorkflowToUrl(null);
    window.requestAnimationFrame(() => {
      document.querySelector<HTMLTextAreaElement>('[data-testid="request-input"]')?.focus();
    });
  };

  const openConversation = useCallback(async (id: string, destination: NavTab = "home") => {
    setError(null);
    try {
      // Load the whole conversation (this turn and its ancestors) so a reopened chat
      // shows its full history, not just the last turn.
      const turns = await getThread(id);
      const last = turns.at(-1);
      if (last) {
        setThreadHistory(turns.slice(0, -1));
        // Refresh the active turn separately so its live state is authoritative even if
        // it changed between loading the thread and rendering the conversation.
        setWorkflow(await getWorkflow(last.id));
      } else {
        setThreadHistory([]);
        setWorkflow(await getWorkflow(id));
      }
      writeWorkflowToUrl(id);
      setComposerMode("followup");
      setRequest("");
      setTaskFiles([]);
      setTab(destination);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Failed to open chat");
    }
  }, []);

  useEffect(() => {
    if (restoredWorkflow.current) {
      return;
    }
    restoredWorkflow.current = true;
    const workflowId = new URL(window.location.href).searchParams.get("workflow");
    if (workflowId) {
      void openConversation(workflowId);
    }
  }, [openConversation]);

  const openAgent = (agentId: string, trigger?: HTMLButtonElement) => {
    drawerTriggerRef.current =
      trigger ?? (document.activeElement instanceof HTMLButtonElement ? document.activeElement : null);
    if (agentId !== selected) {
      setMailbox(null);
      setMemory([]);
      setDeskArtifacts([]);
      setAgentDetailsLoading(true);
    }
    setSelected(agentId);
    setDrawerOpen(true);
  };

  const closeAgent = () => {
    setDrawerOpen(false);
    window.requestAnimationFrame(() => drawerTriggerRef.current?.focus());
  };

  const toggleFree = () => {
    const next = !freeOnly;
    setFreeOnlyState(next);
    setFreeOnly(next);
  };

  const onActor = (value: string) => {
    setActor(value);
    setOperatorId(value);
  };

  const taskComposer =
    pendingTaskBrief || (workflow && !TERMINAL_STATUSES.has(workflow.status)) ? null : (
    <TaskComposer
      compact={!!workflow}
      bespokeTeam={!workflow}
      request={request}
      onRequest={setRequest}
      busy={submitting || busy}
      offlineDemo={offlineDemo}
      noModels={noModels}
      providerLoading={providerLoadState === "loading"}
      providerError={providerLoadState === "error"}
      onConfigure={() => setTab("settings")}
      onCheckAgain={() => void refreshProviders()}
      advancedOpen={advancedComposer}
      onToggleAdvanced={() => setAdvancedComposer((value) => !value)}
      pickAgents={pickAgents}
      onPickAgents={setPickAgents}
      agents={agents}
      selectedAgents={selectedAgents}
      onToggleAgent={toggleAgent}
      routingStrategy={routingStrategy}
      onRoutingStrategy={setRoutingStrategy}
      sharedModel={sharedModel}
      onSharedModel={setSharedModel}
      modelOverrides={modelOverrides}
      onModelOverride={(agentId, value) => {
        setModelOverrides((current) => {
          const next = { ...current };
          if (!value) {
            delete next[agentId];
          } else {
            next[agentId] = value;
          }
          return next;
        });
      }}
      modelOptions={modelOptions}
      requireApproval={requireApproval}
      onRequireApproval={setRequireApproval}
      maxCost={maxCost}
      onMaxCost={setMaxCost}
      freeOnlyBlocked={workflow ? freeOnlyBlocked : null}
      taskFiles={taskFiles}
      onTaskFiles={setTaskFiles}
      uploadingAttachments={uploadingAttachments}
      onSubmit={(event) => void onSubmit(event)}
      />
    );

  return (
    <AppShell
      tab={tab}
      onTab={setTab}
      onNewTask={startNewTask}
      newTaskDisabled={submitting}
      navigationDisabled={submitting}
    >
      {error &&
        !(tab === "home" && providerLoadState === "error" && error === CONNECTION_ERROR) &&
        !(tab === "billing" && (error === CONNECTION_ERROR || error === SESSION_ERROR)) && (
          <p className="banner-err" role="alert">
            {error}
          </p>
        )}

      {tab === "home" && (
        <div className="workspace chat">
          <ConversationSidebar
            conversations={conversationTips(conversations)}
            activeId={workflow?.id ?? null}
            onSelect={(id) => void openConversation(id)}
            onNew={startNewTask}
            disabled={submitting}
          />
          <div className={`chat-main${workflow ? " has-workflow" : " is-fresh"}`}>
            {!workflow && taskComposer}
            <ChatThread
              workflow={workflow}
              history={threadHistory}
              busy={submitting}
              controlBusy={busy}
              pendingRequest={pendingTaskBrief}
              streamState={liveStream.state}
              streamError={liveStream.error}
              onCancel={() => void runControl("cancel")}
              onOpenWork={() => setTab("work")}
            />
            {workflow && taskComposer}
            <details className="panel" style={{ padding: "8px 12px" }}>
              <summary className="muted" style={{ cursor: "pointer" }}>
                Workspace roster ({office?.agents.length ?? 0})
              </summary>
              <div style={{ marginTop: 12 }}>
                <AgentStrip
                  agents={office?.agents ?? []}
                  selected={selected}
                  onSelect={openAgent}
                />
              </div>
            </details>
          </div>
        </div>
      )}

      {tab === "agents" && (
        <AgentDirectory
          agents={registry}
          officeAgents={office?.agents ?? []}
          capabilities={capabilities}
          busyAgent={registryBusy}
          bindingBusy={bindingBusy}
          loadState={registryLoadState}
          modelOptions={modelOptions}
          onToggleEnabled={(agent) => void toggleAgentEnabled(agent)}
          onSaveBinding={(id, model) => void saveAgentBinding(id, model)}
          onOpen={openAgent}
          onRetry={() => void refreshRegistry()}
        />
      )}

      {tab === "build" && (
        <div className="stack-gap developer-workspace">
          <WorkflowBuilder
            agents={agents}
            busy={busy}
            onPreview={(brief, agentIds) => previewPlan({ request: brief, agent_ids: agentIds })}
            onRun={async (brief, agentIds) => {
              setBusy(true);
              setError(null);
              try {
                const created = await submitTask({
                  request: brief,
                  max_cost_usd: maxCost.trim() ? Number(maxCost) : null,
                  require_approval: requireApproval,
                  agent_ids: agentIds,
                  routing_strategy: routingStrategy,
                  shared_model: routingStrategy === "one" ? sharedModel || null : null,
                  model_overrides: routingStrategy === "mixed" ? modelOverrides : {},
                });
                setThreadHistory([]);
                setWorkflow(created);
                writeWorkflowToUrl(created.id);
                setComposerMode("followup");
                setTab("work");
                void listAgents().then(setAgents);
                void refreshConversations();
              } catch (cause) {
                setError(cause instanceof Error ? cause.message : "Failed to start workflow");
                throw cause;
              } finally {
                setBusy(false);
              }
            }}
          />
          <details className="panel developer-enrollment-disclosure">
            <summary>
              <span>
                <strong>Custom agent enrollment</strong>
                <small>Define schemas, capabilities, model support, and run limits.</small>
              </span>
            </summary>
            <AgentRegistryPanel
              capabilities={capabilities}
              onEnroll={enrollNewAgent}
            />
          </details>
        </div>
      )}

      {tab === "work" && (
        <div className="stack-gap">
          {!workflow && (
            <div className="panel empty-state">
              <h3>{pendingTaskBrief ? "Preparing your run" : "No run selected"}</h3>
              <p>
                {pendingTaskBrief
                  ? "Your bespoke team is being created. The run will appear when it is ready."
                  : "Use New task above or open a recent task to inspect its team and progress."}
              </p>
            </div>
          )}
          {workflow && (
            <WorkflowProgress
              workflow={workflow}
              busy={busy}
              streamState={liveStream.state}
              streamError={liveStream.error}
              onControl={(action, nodeKey) => void runControl(action, nodeKey)}
              showAdvanced={advancedWorkflow}
              onToggleAdvanced={() => setAdvancedWorkflow((v) => !v)}
            />
          )}
        </div>
      )}

      {tab === "messages" && (
        <MessagesPanel
          agents={office?.agents ?? []}
          selected={selected}
          onSelect={(id) => {
            setSelected(id);
            setMailFolder("inbox");
          }}
          mailbox={mailbox}
          folder={mailFolder}
          onFolder={setMailFolder}
          showDev={showMsgDev}
          onToggleDev={() => setShowMsgDev((v) => !v)}
        />
      )}

      {tab === "billing" && (
        <UsageBillingPanel
          limits={limits}
          onConnected={() =>
            setError((current) =>
              current === CONNECTION_ERROR || current === SESSION_ERROR ? null : current,
            )
          }
          onLimitsChange={setLimits}
          onOpenRun={(id) => void openConversation(id, "work")}
        />
      )}

      {tab === "settings" && (
        <SettingsPanel
          actor={actor}
          onActor={onActor}
          limits={limits}
          providers={providers}
          providerKeys={providerKeys}
          onProviderKey={(id, value) =>
            setProviderKeys((current) => ({ ...current, [id]: value }))
          }
          providerBusy={providerBusy}
          providerMessage={providerMessage}
          providerFeedback={providerFeedback}
          providerLoadState={providerLoadState}
          onRetryProviders={() => void refreshProviders()}
          onProviderAction={(id, action) => void runProviderAction(id, action)}
          agents={agents}
          modelOptions={modelOptions}
          bindingBusy={bindingBusy}
          onSaveBinding={(id, model) => void saveAgentBinding(id, model)}
          routingPolicy={routingPolicy}
          configuredProviderIds={configuredProviderIds}
          catalogueModels={catalogueModels}
          policyBusy={policyBusy}
          onSavePolicy={(next) => void saveRoutingPolicy(next)}
          advancedOpen={advancedSettings}
          onToggleAdvanced={() => setAdvancedSettings((v) => !v)}
          freeOnly={freeOnly}
          onToggleFree={toggleFree}
        />
      )}

      {drawerOpen && chosenAgent && (
        <AgentDrawer
          agent={chosenAgent}
          item={chosenOffice}
          mailbox={mailbox}
          memory={memory}
          artifacts={deskArtifacts}
          loading={agentDetailsLoading}
          showAdvanced={advancedDrawer}
          onToggleAdvanced={() => setAdvancedDrawer((v) => !v)}
          onClose={closeAgent}
        />
      )}
    </AppShell>
  );
}
