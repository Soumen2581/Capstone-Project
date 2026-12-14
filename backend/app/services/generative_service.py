"""Durable Level 3 orchestration for purpose-built agent teams.

The HTTP request creates a workflow shell first, then team design and execution happen
off the request thread. Every generated ``AgentDefinition`` is stored on its workflow
node before execution, so a new process can rebuild the exact registry overlay rather
than silently asking the designer for a different team.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.enums import DecisionKind, TaskStatus, WorkflowStatus
from app.messaging.store import DecisionService
from app.orchestration.team_designer import (
    TeamDesigner,
    build_team,
    select_attachment_inspector_model,
)
from app.providers.registry import NoSuitableModelError, ProviderRegistry
from app.schemas.attachments import TaskAttachmentPayload
from app.schemas.execution import InputAttachment
from app.schemas.memory import DecisionCreate
from app.schemas.team import TeamSpec
from app.schemas.workflow import TaskRequest, WorkflowPlan
from app.services.attachments import load_task_attachments
from app.services.factory import build_generative_engine
from app.services.orchestration_service import (
    OrchestrationResult,
    UnservableRequestError,
    require_clear_brief,
)
from app.services.workflow_repository import WorkflowRepository
from app.workflows.engine import WorkflowRun

logger = get_logger(__name__)


def _attachment_metadata(
    payloads: tuple[TaskAttachmentPayload, ...],
) -> tuple[InputAttachment, ...]:
    """Map storage payloads to the metadata-only contract used for team design.

    Spreadsheet extracts and image bytes are deliberately omitted here. The workflow
    engine reloads them only for the fixed attachment-inspector node.
    """
    return tuple(
        InputAttachment(
            id=payload.id,
            filename=payload.filename,
            content_type=payload.content_type,
            kind="image" if payload.attachment_type == "image" else "spreadsheet",
            size_bytes=payload.size_bytes,
        )
        for payload in payloads
    )


@dataclass(frozen=True, slots=True)
class PendingGenerativeWorkflow:
    """A persisted workflow shell whose team has not been attached yet."""

    task_id: uuid.UUID
    workflow_id: uuid.UUID
    request: str
    budget_usd: float
    owner_id: str


class GenerativeOrchestrator:
    def __init__(
        self,
        session: AsyncSession,
        providers: ProviderRegistry,
        settings: Settings,
        repository: WorkflowRepository,
    ) -> None:
        self._session = session
        self._providers = providers
        self._settings = settings
        self._repository = repository
        self._designer = TeamDesigner(providers)

    async def create_run(
        self, request: TaskRequest, *, owner_id: str = "operator"
    ) -> PendingGenerativeWorkflow:
        """Persist a cancellable workflow identity before the designer is called."""
        require_clear_brief(request)
        budget = request.max_cost_usd or self._settings.generative_default_budget_usd
        task = await self._repository.create_task(request, owner_id=owner_id)
        attachments = _attachment_metadata(
            await load_task_attachments(self._session, task.id, full=False)
        )
        if attachments:
            try:
                select_attachment_inspector_model(self._providers, attachments)
            except NoSuitableModelError as exc:
                raise UnservableRequestError(str(exc)) from exc
        await self._repository.set_task_status(task.id, TaskStatus.PLANNING)
        workflow = await self._repository.create_generative_shell(
            task.id,
            effective_budget_usd=budget,
            owner_id=owner_id,
        )

        logger.info(
            "generative_task_submitted",
            task_id=str(task.id),
            workflow_id=str(workflow.id),
            budget_usd=budget,
        )
        return PendingGenerativeWorkflow(
            task_id=task.id,
            workflow_id=workflow.id,
            request=request.request,
            budget_usd=budget,
            owner_id=owner_id,
        )

    async def pending_from_workflow(self, workflow_id: uuid.UUID) -> PendingGenerativeWorkflow:
        """Rebuild a design-stage job after a process restart or explicit resume."""
        workflow = await self._repository.get_workflow(workflow_id)
        if workflow.task is None:
            raise RuntimeError(f"workflow '{workflow_id}' has no task")
        if not bool((workflow.selection or {}).get("generated")):
            raise RuntimeError(f"workflow '{workflow_id}' is not a generated run")
        budget = (
            workflow.effective_budget_usd
            or workflow.task.max_cost_usd
            or self._settings.generative_default_budget_usd
        )
        return PendingGenerativeWorkflow(
            task_id=workflow.task_id,
            workflow_id=workflow.id,
            request=workflow.task.request,
            budget_usd=budget,
            owner_id=workflow.owner_id,
        )

    async def run_pending(self, pending: PendingGenerativeWorkflow) -> OrchestrationResult:
        """Design, persist, and execute a previously committed workflow shell."""
        if await self._repository.cancellation_requested(pending.workflow_id):
            return await self._finish_cancelled(pending)
        attachments = _attachment_metadata(
            await load_task_attachments(self._session, pending.task_id, full=False)
        )
        # The read above opened a transaction. Release its connection before waiting on
        # the external team-designer provider so a live run does not monopolise the
        # small managed-Postgres pool.
        await self._repository.commit()

        design_slots = self._settings.generative_max_agents
        if attachments:
            design_slots = max(2, design_slots - 1)
        spec = await self._designer.design(
            pending.request,
            max_agents=design_slots,
            attachments=attachments,
        )
        if await self._repository.cancellation_requested(pending.workflow_id):
            return await self._finish_cancelled(pending)

        agents, plan = build_team(
            pending.request,
            spec,
            providers=self._providers,
            budget_usd=pending.budget_usd,
            namespace=pending.workflow_id.hex[:8],
            attachments=attachments,
            max_agents=self._settings.generative_max_agents,
        )
        await self._repository.attach_generated_team(pending.workflow_id, plan, tuple(agents))
        await self._record_design_decision(pending.workflow_id, spec, plan)
        await self._repository.commit()

        logger.info(
            "generative_team_persisted",
            task_id=str(pending.task_id),
            workflow_id=str(pending.workflow_id),
            domain=spec.domain,
            agents=[agent.id for agent in agents],
            budget_usd=pending.budget_usd,
            per_agent_cap_usd=agents[0].limits.max_cost_usd if agents else None,
        )

        if await self._repository.cancellation_requested(pending.workflow_id):
            return await self._finish_cancelled(pending)

        engine = build_generative_engine(
            self._session, self._providers, self._settings, {agent.id: agent for agent in agents}
        )
        run = await engine.run(
            pending.workflow_id,
            pending.task_id,
            plan,
            budget_usd=pending.budget_usd,
        )
        refreshed = await self._repository.get_workflow(pending.workflow_id)
        return OrchestrationResult(workflow=refreshed, run=run)

    async def submit(
        self, request: TaskRequest, *, owner_id: str = "operator"
    ) -> OrchestrationResult:
        """Compatibility path for callers that deliberately wait for completion."""
        pending = await self.create_run(request, owner_id=owner_id)
        await self._repository.commit()
        return await self.run_pending(pending)

    async def _finish_cancelled(self, pending: PendingGenerativeWorkflow) -> OrchestrationResult:
        cancelled_nodes = await self._repository.cancel_unfinished_nodes(pending.workflow_id)
        await self._repository.finish_workflow(
            pending.workflow_id,
            WorkflowStatus.CANCELLED,
            error="cancelled on request",
        )
        await self._repository.set_task_status(pending.task_id, TaskStatus.CANCELLED)
        await self._repository.commit()
        run = WorkflowRun(
            workflow_id=pending.workflow_id,
            status=WorkflowStatus.CANCELLED,
            error="cancelled on request",
        )
        logger.info(
            "generative_workflow_cancelled",
            workflow_id=str(pending.workflow_id),
            cancelled_nodes=cancelled_nodes,
        )
        return OrchestrationResult(
            workflow=await self._repository.get_workflow(pending.workflow_id),
            run=run,
        )

    async def _record_design_decision(
        self, workflow_id: uuid.UUID, spec: TeamSpec, plan: WorkflowPlan
    ) -> None:
        await DecisionService(self._session).record(
            DecisionCreate(
                kind=DecisionKind.SELECTION,
                actor_id="team-designer",
                workflow_id=workflow_id,
                title=f"Designed {spec.domain} team ({len(spec.agents)} agents)",
                summary=spec.reasoning or f"Generated a {len(spec.agents)}-agent team",
                payload={
                    "domain": spec.domain,
                    "agents": [
                        {"role": a.role, "is_synthesizer": a.is_synthesizer} for a in spec.agents
                    ],
                    "nodes": [node.key for node in plan.nodes],
                    "edges": [(edge.source, edge.target) for edge in plan.edges],
                },
                tags=("generative", "team-design"),
                importance=0.85,
            )
        )
