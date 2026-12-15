"""Persistence for tasks, workflows, and executions.

All durable state goes through here so the workflow engine never writes SQL and the
storage shape can change without touching orchestration logic. Every state transition
is a write, which is what makes a workflow resumable after a process dies.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.tables import store_agent_row
from app.core.metrics import process_metrics
from app.domain.enums import (
    Capability,
    ExecutionStatus,
    NetworkEventType,
    NodeStatus,
    TaskStatus,
    WorkflowStatus,
)
from app.messaging.store import EventLog
from app.models.agent import AgentRecord
from app.models.workflow import (
    AgentResultRecord,
    ExecutionRecord,
    TaskRecord,
    WorkflowEdgeRecord,
    WorkflowNodeRecord,
    WorkflowRecord,
)
from app.schemas.agent import AgentDefinition
from app.schemas.execution import AgentOutput, InputAttachment
from app.schemas.workflow import (
    AgentSelection,
    EdgeCondition,
    FeedbackRule,
    TaskRequest,
    WorkflowEdge,
    WorkflowNode,
    WorkflowPlan,
)
from app.services.attachments import (
    load_task_attachments as load_bound_task_attachments,
)
from app.services.attachments import (
    validate_and_bind_task_attachments,
)


class WorkflowNotFoundError(KeyError):
    pass


class WorkflowAlreadyPlannedError(RuntimeError):
    """Raised when a generated team is attached to an already populated workflow."""


class WorkflowRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        # agent id -> (result table, output schema); None for agents without a table.
        self._agent_tables: dict[str, tuple[str, dict[str, object]] | None] = {}

    async def commit(self) -> None:
        """Make everything written so far durable.

        The engine calls this between batches. Two reasons: a crash then costs at most
        one batch of work rather than the whole run, and a cancellation committed by
        another session becomes visible to the one executing.
        """
        await self._session.commit()

    # ---- tasks -------------------------------------------------------------

    async def create_task(self, request: TaskRequest, *, owner_id: str = "operator") -> TaskRecord:
        parameters = dict(request.parameters)
        if request.agent_ids is not None:
            parameters["agent_ids"] = list(request.agent_ids)
        parameters["routing_strategy"] = request.routing_strategy.value
        if request.shared_model:
            parameters["shared_model"] = request.shared_model
        if request.model_overrides:
            parameters["model_overrides"] = dict(request.model_overrides)
        task = TaskRecord(
            request=request.request,
            parameters=parameters,
            max_cost_usd=request.max_cost_usd,
            require_approval=request.require_approval,
            status=TaskStatus.PENDING,
            owner_id=owner_id,
        )
        self._session.add(task)
        await self._session.flush()
        attachments = await validate_and_bind_task_attachments(
            self._session,
            task.id,
            request.attachment_ids,
            owner_id,
        )
        if attachments:
            # Safe metadata is copied onto the task snapshot so every existing workflow
            # response can render its source files without loading private blob rows.
            # Raw bytes and extracted spreadsheet content remain in ``artifact_blobs``.
            task.parameters = {
                **task.parameters,
                "attachments": [view.model_dump(mode="json") for view in attachments],
            }
            await self._session.flush()
        return task

    async def load_task_attachments(self, task_id: uuid.UUID) -> tuple[InputAttachment, ...]:
        """Load private task inputs into the provider-neutral execution contract."""
        attachments = await load_bound_task_attachments(self._session, task_id, full=True)
        return tuple(
            InputAttachment(
                id=attachment.id,
                filename=attachment.filename,
                content_type=attachment.content_type,
                kind="image" if attachment.attachment_type == "image" else "spreadsheet",
                size_bytes=attachment.size_bytes,
                extracted_text=attachment.extracted_text,
                data=attachment.image_bytes,
            )
            for attachment in attachments
        )

    async def set_task_status(self, task_id: uuid.UUID, status: TaskStatus) -> None:
        task = await self._session.get(TaskRecord, task_id)
        if task is not None:
            task.status = status
            await self._session.flush()

    # ---- workflows ---------------------------------------------------------

    async def create_generative_shell(
        self,
        task_id: uuid.UUID,
        *,
        effective_budget_usd: float,
        owner_id: str = "operator",
    ) -> WorkflowRecord:
        """Create the durable identity for a bespoke run before team design starts.

        The empty graph is intentional: it lets the API return a cancellable workflow
        id immediately while the team designer is still making its provider call.
        Only ``attach_generated_team`` may populate this shell.
        """
        selection = AgentSelection(
            required_capabilities=(),
            selected=(),
            excluded={},
            reasoning="Designing a purpose-built team",
            generated=True,
        )
        workflow = WorkflowRecord(
            task_id=task_id,
            status=WorkflowStatus.PENDING,
            selection=selection.model_dump(mode="json"),
            effective_budget_usd=effective_budget_usd,
            owner_id=owner_id,
        )
        self._session.add(workflow)
        await self._session.flush()
        events = EventLog(self._session)
        await events.append(
            NetworkEventType.WORKFLOW_CREATED,
            workflow_id=workflow.id,
            payload={"kind": "generative", "status": WorkflowStatus.PENDING.value},
        )
        await events.append(
            NetworkEventType.TEAM_DESIGN_STARTED,
            actor_id="team-designer",
            workflow_id=workflow.id,
            payload={"status": "designing_team"},
        )
        return workflow

    async def create_workflow(
        self,
        task_id: uuid.UUID,
        plan: WorkflowPlan,
        *,
        owner_id: str = "operator",
        parent_workflow_id: uuid.UUID | None = None,
    ) -> WorkflowRecord:
        """Persist a plan as a workflow graph.

        Nodes and edges are written together with the workflow so a caller can never
        observe a workflow whose graph is half-written. ``parent_workflow_id`` links a
        follow-up turn to its predecessor; the caller must have already verified it
        exists, because the foreign key would otherwise reject the insert.
        """
        workflow = WorkflowRecord(
            task_id=task_id,
            status=WorkflowStatus.PENDING,
            selection=plan.selection.model_dump(mode="json") if plan.selection else {},
            owner_id=owner_id,
            parent_workflow_id=parent_workflow_id,
        )
        self._session.add(workflow)
        await self._session.flush()

        for position, node in enumerate(plan.nodes):
            self._session.add(
                WorkflowNodeRecord(
                    workflow_id=workflow.id,
                    node_key=node.key,
                    agent_id=node.agent_id,
                    objective=node.objective,
                    parameters=node.parameters,
                    satisfies=[capability.value for capability in node.satisfies],
                    status=node.status,
                    requires_approval=node.requires_approval,
                    join_policy=node.join_policy,
                    feedback=node.feedback.model_dump(mode="json") if node.feedback else None,
                    position=position,
                )
            )
        for edge in plan.edges:
            self._session.add(
                WorkflowEdgeRecord(
                    workflow_id=workflow.id,
                    source_key=edge.source,
                    target_key=edge.target,
                    condition=edge.condition.model_dump(mode="json") if edge.condition else None,
                    pass_payload=edge.pass_payload,
                )
            )
        await self._session.flush()
        await EventLog(self._session).append(
            NetworkEventType.WORKFLOW_CREATED,
            workflow_id=workflow.id,
            payload={"kind": "registered", "status": WorkflowStatus.PENDING.value},
        )
        return workflow

    async def attach_generated_team(
        self,
        workflow_id: uuid.UUID,
        plan: WorkflowPlan,
        agents: tuple[AgentDefinition, ...],
    ) -> WorkflowRecord:
        """Atomically attach a designed graph and executable agent snapshots."""
        workflow = await self.get_workflow(workflow_id)
        if workflow.nodes or workflow.edges:
            raise WorkflowAlreadyPlannedError(
                f"workflow '{workflow_id}' already has a persisted plan"
            )

        definitions = {agent.id: agent for agent in agents}
        planned_ids = {node.agent_id for node in plan.nodes}
        if planned_ids != set(definitions):
            missing = sorted(planned_ids - set(definitions))
            extra = sorted(set(definitions) - planned_ids)
            raise ValueError(
                "generated definitions do not match the workflow plan "
                f"(missing={missing}, extra={extra})"
            )

        workflow.selection = plan.selection.model_dump(mode="json") if plan.selection else {}
        for position, node in enumerate(plan.nodes):
            definition = definitions[node.agent_id]
            self._session.add(
                WorkflowNodeRecord(
                    workflow_id=workflow.id,
                    node_key=node.key,
                    agent_id=node.agent_id,
                    agent_snapshot=definition.model_dump(mode="json"),
                    objective=node.objective,
                    parameters=node.parameters,
                    satisfies=[capability.value for capability in node.satisfies],
                    status=node.status,
                    requires_approval=node.requires_approval,
                    join_policy=node.join_policy,
                    feedback=node.feedback.model_dump(mode="json") if node.feedback else None,
                    position=position,
                )
            )
        for edge in plan.edges:
            self._session.add(
                WorkflowEdgeRecord(
                    workflow_id=workflow.id,
                    source_key=edge.source,
                    target_key=edge.target,
                    condition=edge.condition.model_dump(mode="json") if edge.condition else None,
                    pass_payload=edge.pass_payload,
                )
            )
        await self._session.flush()
        await EventLog(self._session).append(
            NetworkEventType.TEAM_DESIGNED,
            actor_id="team-designer",
            workflow_id=workflow.id,
            payload={
                "agents": [
                    {
                        "id": definition.id,
                        "name": definition.name,
                        "is_synthesizer": bool(
                            next(
                                node.parameters.get("is_synthesizer", False)
                                for node in plan.nodes
                                if node.agent_id == definition.id
                            )
                        ),
                    }
                    for definition in agents
                ]
            },
        )
        # ``get_workflow`` loaded the shell's empty relationships above. Expire those
        # collections so the returned record includes the rows just attached instead
        # of serving the identity-map's stale empty lists.
        self._session.expire(workflow, ["nodes", "edges"])
        return await self.get_workflow(workflow_id)

    async def load_generated_agents(self, workflow_id: uuid.UUID) -> tuple[AgentDefinition, ...]:
        """Rehydrate a generated registry overlay entirely from persisted snapshots."""
        workflow = await self.get_workflow(workflow_id)
        generated = bool((workflow.selection or {}).get("generated"))
        if not generated:
            return ()
        if not workflow.nodes:
            return ()

        definitions: list[AgentDefinition] = []
        missing: list[str] = []
        for node in sorted(workflow.nodes, key=lambda record: record.position):
            if not node.agent_snapshot:
                missing.append(node.node_key)
                continue
            definitions.append(AgentDefinition.model_validate(node.agent_snapshot))
        if missing:
            raise RuntimeError(
                "This generated run predates durable team snapshots and cannot be resumed; "
                f"rerun the task instead (missing snapshots: {', '.join(missing)})."
            )
        return tuple(definitions)

    async def get_workflow(
        self, workflow_id: uuid.UUID, *, owner_id: str | None = None
    ) -> WorkflowRecord:
        statement = (
            select(WorkflowRecord)
            .where(WorkflowRecord.id == workflow_id)
            .options(
                selectinload(WorkflowRecord.nodes).selectinload(WorkflowNodeRecord.executions),
                selectinload(WorkflowRecord.edges),
                selectinload(WorkflowRecord.task),
            )
        )
        if owner_id is not None:
            statement = statement.where(WorkflowRecord.owner_id == owner_id)
        result = await self._session.execute(statement)
        workflow = result.scalar_one_or_none()
        if workflow is None:
            raise WorkflowNotFoundError(f"workflow '{workflow_id}' not found")
        return workflow

    async def list_workflows(
        self, *, limit: int = 50, owner_id: str | None = None
    ) -> list[WorkflowRecord]:
        statement = (
            select(WorkflowRecord)
            .order_by(WorkflowRecord.created_at.desc())
            .limit(limit)
            .options(
                selectinload(WorkflowRecord.nodes),
                selectinload(WorkflowRecord.edges),
                selectinload(WorkflowRecord.task),
            )
        )
        if owner_id is not None:
            statement = statement.where(WorkflowRecord.owner_id == owner_id)
        result = await self._session.execute(statement)
        return list(result.scalars())

    async def load_thread(
        self, workflow_id: uuid.UUID, *, owner_id: str | None = None
    ) -> list[WorkflowRecord]:
        """Every turn in a conversation, oldest (root) first.

        Walks the ``parent_workflow_id`` chain up from the given workflow. A ``seen``
        guard makes a corrupted self-referential cycle terminate rather than loop.
        """
        chain: list[WorkflowRecord] = []
        seen: set[uuid.UUID] = set()
        current: uuid.UUID | None = workflow_id
        while current is not None and current not in seen:
            seen.add(current)
            record = await self.get_workflow(current, owner_id=owner_id)
            chain.append(record)
            current = record.parent_workflow_id
        chain.reverse()
        return chain

    async def start_workflow(self, workflow_id: uuid.UUID) -> None:
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is not None:
            changed = workflow.status != WorkflowStatus.RUNNING
            workflow.status = WorkflowStatus.RUNNING
            if workflow.started_at is None:
                workflow.started_at = datetime.now(UTC)
            await self._session.flush()
            if changed:
                await EventLog(self._session).append(
                    NetworkEventType.WORKFLOW_STARTED,
                    workflow_id=workflow_id,
                    payload={"status": WorkflowStatus.RUNNING.value},
                )

    async def finish_workflow(
        self,
        workflow_id: uuid.UUID,
        status: WorkflowStatus,
        *,
        final_result: dict[str, object] | None = None,
        error: str | None = None,
    ) -> None:
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is None:
            return
        workflow.status = status
        if status in _TERMINAL_WORKFLOW_STATUSES:
            workflow.completed_at = datetime.now(UTC)
        else:
            workflow.completed_at = None
        if final_result is not None:
            workflow.final_result = final_result
        if error is not None:
            workflow.error = error
        await self._session.flush()
        event_type = {
            WorkflowStatus.COMPLETED: NetworkEventType.WORKFLOW_COMPLETED,
            WorkflowStatus.FAILED: NetworkEventType.WORKFLOW_FAILED,
            WorkflowStatus.CANCELLED: NetworkEventType.WORKFLOW_CANCELLED,
        }.get(status)
        if event_type is not None:
            await EventLog(self._session).append(
                event_type,
                workflow_id=workflow_id,
                payload={"status": status.value, "error": error},
            )

    # ---- nodes -------------------------------------------------------------

    async def get_node(self, workflow_id: uuid.UUID, node_key: str) -> WorkflowNodeRecord:
        statement = select(WorkflowNodeRecord).where(
            WorkflowNodeRecord.workflow_id == workflow_id,
            WorkflowNodeRecord.node_key == node_key,
        )
        result = await self._session.execute(statement)
        node = result.scalar_one_or_none()
        if node is None:
            raise WorkflowNotFoundError(f"node '{node_key}' not found in workflow {workflow_id}")
        return node

    async def set_node_status(
        self,
        workflow_id: uuid.UUID,
        node_key: str,
        status: NodeStatus,
        *,
        skip_reason: str | None = None,
    ) -> None:
        node = await self.get_node(workflow_id, node_key)
        node.status = status
        if skip_reason is not None:
            node.skip_reason = skip_reason
        await self._session.flush()
        if status is NodeStatus.SKIPPED:
            await EventLog(self._session).append(
                NetworkEventType.AGENT_SKIPPED,
                actor_id=node.agent_id,
                workflow_id=workflow_id,
                payload={"node_key": node_key, "reason": skip_reason},
            )

    # ---- executions --------------------------------------------------------

    async def record_execution(
        self, workflow_id: uuid.UUID, output: AgentOutput, *, raw_output: str | None = None
    ) -> ExecutionRecord:
        """Write one attempt and its result, and roll the node and workflow forward.

        Writing the attempt, the node state, and the accumulated cost in one call keeps
        them consistent: a crash between them would otherwise leave a node that looks
        complete but has no result, or spend that is never counted.
        """
        node = await self.get_node(workflow_id, output.node_key)
        node.attempts = max(node.attempts, output.attempt)

        fallback_provider, fallback_model = _fallback_origin(output)
        execution = ExecutionRecord(
            node_id=node.id,
            attempt=output.attempt,
            status=output.status,
            provider_id=output.provider,
            model_id=output.model,
            routing_reason=output.routing_reason,
            routing_alternatives=list(output.routing_alternatives),
            fallback_from_provider=fallback_provider,
            fallback_from_model=fallback_model,
            model_calls=[
                {
                    "provider": call.provider,
                    "model": call.model,
                    "status": call.status.value,
                    "routing_reason": call.routing_reason,
                    "input_tokens": call.usage.input_tokens,
                    "output_tokens": call.usage.output_tokens,
                    "cost_usd": call.cost_usd,
                    "latency_ms": call.latency_ms,
                    "error_kind": call.error_kind.value if call.error_kind else None,
                    "error_message": call.error_message,
                }
                for call in output.model_calls
            ],
            input_tokens=output.usage.input_tokens,
            output_tokens=output.usage.output_tokens,
            cost_usd=output.cost_usd,
            latency_ms=output.latency_ms,
            error_kind=output.error.kind.value if output.error else None,
            error_message=output.error.message if output.error else None,
            started_at=output.started_at,
            completed_at=output.completed_at,
        )
        self._session.add(execution)
        await self._session.flush()

        invalid = output.status is ExecutionStatus.INVALID_OUTPUT
        self._session.add(
            AgentResultRecord(
                execution_id=execution.id,
                # Output that failed validation is never stored as data; only the error
                # and the raw text (for debugging) are kept.
                payload={} if invalid else output.payload,
                summary=output.summary,
                schema_valid=output.status is not ExecutionStatus.INVALID_OUTPUT,
                validation_error=(
                    output.error.message
                    if output.error and output.status is ExecutionStatus.INVALID_OUTPUT
                    else None
                ),
                # Raw text is kept only when validation failed, so debugging is possible
                # without storing every completion by default.
                raw_output=(
                    raw_output if output.status is ExecutionStatus.INVALID_OUTPUT else None
                ),
            )
        )

        if output.succeeded:
            node.status = NodeStatus.COMPLETED
            node.result_payload = output.payload
            await self._store_in_agent_table(workflow_id, execution.id, output)
        elif output.status is ExecutionStatus.CANCELLED:
            node.status = NodeStatus.CANCELLED

        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is not None:
            workflow.total_cost_usd += output.cost_usd

        if output.model_calls:
            for index, call in enumerate(output.model_calls):
                process_metrics.observe(
                    status=call.status.value,
                    provider=call.provider,
                    cost_usd=call.cost_usd,
                    input_tokens=call.usage.input_tokens,
                    output_tokens=call.usage.output_tokens,
                    # A routed fallback is still one outer execution attempt. Count a
                    # retry once, not once per provider called inside that attempt.
                    attempt=output.attempt if index == 0 else 1,
                    error_kind=call.error_kind.value if call.error_kind else None,
                )
        else:
            process_metrics.observe(
                status=output.status.value,
                provider=output.provider,
                cost_usd=output.cost_usd,
                input_tokens=output.usage.input_tokens,
                output_tokens=output.usage.output_tokens,
                attempt=output.attempt,
                error_kind=output.error.kind.value if output.error else None,
            )

        await self._session.flush()
        return execution

    async def _store_in_agent_table(
        self, workflow_id: uuid.UUID, execution_id: uuid.UUID, output: AgentOutput
    ) -> None:
        if output.agent_id not in self._agent_tables:
            # Generated (ephemeral) agents have no registry row and therefore no table.
            agent = await self._session.get(AgentRecord, output.agent_id)
            self._agent_tables[output.agent_id] = (
                (agent.table_name, dict(agent.output_schema))
                if agent is not None and agent.table_name
                else None
            )
        target = self._agent_tables[output.agent_id]
        if target is None:
            return
        table_name, output_schema = target
        await store_agent_row(
            self._session,
            agent_id=output.agent_id,
            table_name=table_name,
            output_schema=output_schema,
            payload=output.payload,
            execution_id=execution_id,
            workflow_id=workflow_id,
            node_key=output.node_key,
        )

    async def mark_node_failed(self, workflow_id: uuid.UUID, node_key: str) -> None:
        await self.set_node_status(workflow_id, node_key, NodeStatus.FAILED)

    async def skip_node(self, workflow_id: uuid.UUID, node_key: str, reason: str) -> None:
        """Record a node as deliberately not run.

        Skipping is a success state in this product, so the reason is persisted next to
        the status: a node that shows "skipped" with no explanation looks like a bug.
        """
        await self.set_node_status(workflow_id, node_key, NodeStatus.SKIPPED, skip_reason=reason)

    async def get_approval(self, workflow_id: uuid.UUID, node_key: str) -> dict[str, object] | None:
        node = await self.get_node(workflow_id, node_key)
        return dict(node.approval) if node.approval else None

    async def record_approval(
        self,
        workflow_id: uuid.UUID,
        node_key: str,
        *,
        approved: bool,
        decided_by: str,
        reason: str | None = None,
    ) -> None:
        node = await self.get_node(workflow_id, node_key)
        node.approval = {
            "approved": approved,
            "decided_by": decided_by,
            "reason": reason,
            "decided_at": datetime.now(UTC).isoformat(),
        }
        if approved:
            node.status = NodeStatus.WAITING
            node.skip_reason = None
        else:
            node.status = NodeStatus.SKIPPED
            node.skip_reason = reason or f"rejected by {decided_by}"
        await self._session.flush()
        if not approved:
            await EventLog(self._session).append(
                NetworkEventType.AGENT_SKIPPED,
                actor_id=node.agent_id,
                workflow_id=workflow_id,
                payload={"node_key": node_key, "reason": node.skip_reason},
            )

    async def pause_for_approval(self, workflow_id: uuid.UUID) -> None:
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is None:
            return
        workflow.status = WorkflowStatus.AWAITING_APPROVAL
        await self._session.flush()

    async def reopen_node(self, workflow_id: uuid.UUID, node_key: str) -> None:
        """Return a node to the waiting state so it can run again.

        Used when a downstream verdict sends work back. Previous attempts and their
        costs stay on the record — the history of what was tried is the point — but the
        node's result is cleared so nothing downstream reads a superseded answer.
        """
        node = await self.get_node(workflow_id, node_key)
        node.status = NodeStatus.WAITING
        node.result_payload = {}
        node.skip_reason = None
        await self._session.flush()

    async def workflow_cost(self, workflow_id: uuid.UUID) -> float:
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        return workflow.total_cost_usd if workflow else 0.0

    # ---- cancellation ------------------------------------------------------

    async def request_cancellation(self, workflow_id: uuid.UUID) -> bool:
        """Ask a workflow to stop. Returns False if it had already finished.

        A request rather than a state change: the engine may be mid-call in another
        process, and only it can say what actually stopped.
        """
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"workflow '{workflow_id}' not found")
        if workflow.status in _TERMINAL_WORKFLOW_STATUSES:
            return False
        if workflow.cancel_requested:
            return True
        workflow.cancel_requested = True
        await self._session.flush()
        await EventLog(self._session).append(
            NetworkEventType.WORKFLOW_CANCEL_REQUESTED,
            workflow_id=workflow_id,
            payload={"status": str(workflow.status)},
        )
        return True

    async def cancellation_requested(self, workflow_id: uuid.UUID) -> bool:
        """Read the flag straight from the database.

        A column select rather than an entity load, because the engine may be holding a
        stale copy of the workflow in its identity map while the request to cancel was
        committed by a different session.
        """
        statement = select(WorkflowRecord.cancel_requested).where(WorkflowRecord.id == workflow_id)
        result = await self._session.execute(statement)
        return bool(result.scalar_one_or_none())

    async def cancel_unfinished_nodes(self, workflow_id: uuid.UUID) -> list[str]:
        """Mark everything not yet finished as cancelled, and say which those were."""
        statement = select(WorkflowNodeRecord).where(
            WorkflowNodeRecord.workflow_id == workflow_id,
            WorkflowNodeRecord.status.in_(
                [
                    NodeStatus.WAITING,
                    NodeStatus.READY,
                    NodeStatus.RUNNING,
                    NodeStatus.AWAITING_APPROVAL,
                ]
            ),
        )
        result = await self._session.execute(statement)
        cancelled = []
        for node in result.scalars():
            node.status = NodeStatus.CANCELLED
            cancelled.append(node.node_key)
        await self._session.flush()
        return cancelled

    # ---- resume ------------------------------------------------------------

    async def load_plan(self, workflow_id: uuid.UUID) -> WorkflowPlan:
        """Rebuild the plan from persisted rows.

        Resume depends on this: the graph has to come from the database, not from
        re-planning, or a resumed workflow could silently execute a different shape than
        the one the user was shown.
        """
        workflow = await self.get_workflow(workflow_id)
        nodes = tuple(
            WorkflowNode(
                key=node.node_key,
                agent_id=node.agent_id,
                objective=node.objective,
                parameters=node.parameters,
                satisfies=tuple(Capability(value) for value in node.satisfies),
                requires_approval=node.requires_approval,
                join_policy="any" if node.join_policy == "any" else "all",
                feedback=FeedbackRule.model_validate(node.feedback) if node.feedback else None,
                status=NodeStatus(node.status),
                skip_reason=node.skip_reason,
            )
            for node in sorted(workflow.nodes, key=lambda record: record.position)
        )
        edges = tuple(
            WorkflowEdge(
                source=edge.source_key,
                target=edge.target_key,
                condition=(
                    EdgeCondition.model_validate(edge.condition) if edge.condition else None
                ),
                pass_payload=edge.pass_payload,
            )
            for edge in workflow.edges
        )
        selection = (
            AgentSelection.model_validate(workflow.selection) if workflow.selection else None
        )
        return WorkflowPlan(nodes=nodes, edges=edges, selection=selection)

    async def completed_state(
        self, workflow_id: uuid.UUID
    ) -> tuple[dict[str, dict[str, object]], dict[str, str], dict[str, int]]:
        """What the workflow already knows: results, skips, and attempts used.

        Returned as plain data so a resumed run starts from the database rather than
        from whatever an earlier process happened to hold in memory.
        """
        workflow = await self.get_workflow(workflow_id)
        results: dict[str, dict[str, object]] = {}
        skipped: dict[str, str] = {}
        attempts: dict[str, int] = {}
        for node in workflow.nodes:
            attempts[node.node_key] = node.attempts
            if node.status == NodeStatus.COMPLETED:
                results[node.node_key] = dict(node.result_payload)
            elif node.status == NodeStatus.SKIPPED:
                skipped[node.node_key] = node.skip_reason or "skipped"
        return results, skipped, attempts

    async def prepare_resume(self, workflow_id: uuid.UUID) -> None:
        """Clear cancellation and reopen nodes that never reached a terminal state."""
        workflow = await self._session.get(WorkflowRecord, workflow_id)
        if workflow is None:
            raise WorkflowNotFoundError(f"workflow '{workflow_id}' not found")
        workflow.cancel_requested = False
        workflow.error = None
        workflow.completed_at = None

        statement = select(WorkflowNodeRecord).where(
            WorkflowNodeRecord.workflow_id == workflow_id,
            WorkflowNodeRecord.status.in_(
                [NodeStatus.CANCELLED, NodeStatus.RUNNING, NodeStatus.READY, NodeStatus.FAILED]
            ),
        )
        result = await self._session.execute(statement)
        for node in result.scalars():
            node.status = NodeStatus.WAITING
        await self._session.flush()


_TERMINAL_WORKFLOW_STATUSES = frozenset(
    {WorkflowStatus.COMPLETED, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
)


def _fallback_origin(output: AgentOutput) -> tuple[str | None, str | None]:
    return output.fallback_from_provider, output.fallback_from_model
