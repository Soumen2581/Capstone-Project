"""Level 3 generative teams: design a bespoke team per request, then run it.

Covers the end-to-end endpoint, the hard team-size cap, the fallback to a default team,
and the compiler's cost/model guardrails.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.enums import ErrorKind, ModelTrait
from app.orchestration.team_designer import TeamDesigner, build_team
from app.providers.base import CompletionRequest, CompletionResponse, ModelSpec
from app.providers.fake import FakeProvider
from app.providers.registry import NoSuitableModelError, ProviderRegistry
from app.schemas.execution import InputAttachment
from app.schemas.team import TeamAgentSpec, TeamSpec
from app.schemas.workflow import TaskRequest
from app.services.factory import build_orchestration_service
from app.services.generative_service import GenerativeOrchestrator
from app.services.workflow_repository import WorkflowRepository

_DESIGN = {
    "domain": "research",
    "reasoning": "gather facts, then write them up",
    "agents": [
        {
            "role": "Researcher",
            "objective": "Gather the facts.",
            "depends_on": [],
            "is_synthesizer": False,
        },
        {
            "role": "Report Writer",
            "objective": "Write the summary.",
            "depends_on": ["Researcher"],
            "is_synthesizer": True,
        },
    ],
}


async def test_generative_designs_and_runs_a_team(
    db_client: AsyncClient, fake_provider: FakeProvider
) -> None:
    fake_provider.queue_json(_DESIGN)  # consumed by the team designer's call

    response = await db_client.post(
        "/api/v1/tasks/generative?wait=true",
        json={"request": "Research the coffee market and write a short summary."},
    )
    assert response.status_code == 202, response.text
    body = response.json()

    assert body["status"] == "completed"
    assert body["selection"]["generated"] is True
    keys = [node["key"] for node in body["nodes"]]
    assert keys == ["researcher", "report-writer"]
    assert all(node["agent_id"].startswith("gen-") for node in body["nodes"])
    # The synthesizer joins over the specialist and writes the final document.
    assert ("researcher", "report-writer") in [(e["source"], e["target"]) for e in body["edges"]]
    writer = next(n for n in body["nodes"] if n["key"] == "report-writer")
    assert writer["join_policy"] == "any"


async def test_generative_returns_a_cancellable_shell_during_team_design(
    db_client: AsyncClient,
    fake_provider: FakeProvider,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Interactive submission must not wait for the team-designer provider call."""
    designer_started = asyncio.Event()
    release_designer = asyncio.Event()
    original_generate = fake_provider.generate

    async def delayed_generate(request: CompletionRequest) -> CompletionResponse:
        designer_started.set()
        await release_designer.wait()
        return await original_generate(request)

    monkeypatch.setattr(fake_provider, "generate", delayed_generate)
    fake_provider.queue_json(_DESIGN)
    shell_id: str | None = None

    try:
        response = await asyncio.wait_for(
            db_client.post(
                "/api/v1/tasks/generative",
                json={"request": "Research a new market and prepare a concise brief."},
            ),
            timeout=5.0,
        )
        assert response.status_code == 202, response.text
        shell = response.json()
        shell_id = shell["id"]
        assert shell["status"] == "pending"
        assert shell["nodes"] == []
        assert shell["selection"]["generated"] is True

        await asyncio.wait_for(designer_started.wait(), timeout=5.0)
        cancellation = await db_client.post(f"/api/v1/workflows/{shell_id}/cancel")
        assert cancellation.status_code == 200, cancellation.text
        assert cancellation.json()["cancel_requested"] is True
    finally:
        release_designer.set()

    assert shell_id is not None
    runner = db_client._transport.app.state.workflow_runner  # type: ignore[attr-defined]
    assert await runner.wait_for(uuid.UUID(shell_id), seconds=30)
    final = await db_client.get(f"/api/v1/workflows/{shell_id}")
    assert final.status_code == 200, final.text
    assert final.json()["status"] == "cancelled"
    assert final.json()["nodes"] == []


async def test_generative_team_is_capped_below_five(
    db_client: AsyncClient, fake_provider: FakeProvider
) -> None:
    # The model over-designs: six specialists plus a synthesizer. The cap must hold.
    oversized = {
        "domain": "big",
        "reasoning": "too many",
        "agents": [
            {"role": f"Specialist {i}", "objective": f"Do part {i}.", "depends_on": []}
            for i in range(6)
        ]
        + [{"role": "Synth", "objective": "Combine.", "depends_on": [], "is_synthesizer": True}],
    }
    fake_provider.queue_json(oversized)

    response = await db_client.post(
        "/api/v1/tasks/generative?wait=true",
        json={"request": "Do a big multi-part analysis."},
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert len(body["nodes"]) <= 4  # generative_max_agents


async def test_generative_falls_back_to_a_default_team(
    db_client: AsyncClient, fake_provider: FakeProvider
) -> None:
    # A design the parser cannot use degrades to the fixed default team, not an error.
    fake_provider.queue_json({"not": "a team"})

    response = await db_client.post(
        "/api/v1/tasks/generative?wait=true",
        json={"request": "Something the designer cannot parse."},
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "completed"
    keys = [node["key"] for node in body["nodes"]]
    assert "synthesizer" in keys
    assert 2 <= len(keys) <= 4


async def test_generative_provider_failure_is_persisted_and_replayed(
    db_client: AsyncClient,
    fake_provider: FakeProvider,
) -> None:
    fake_provider.queue_json(_DESIGN)
    fake_provider.queue_failure(ErrorKind.AUTHENTICATION, "invalid provider key")

    response = await db_client.post(
        "/api/v1/tasks/generative?wait=true",
        json={"request": "Research a market and prepare a concise failure report."},
    )
    assert response.status_code == 202, response.text
    workflow = response.json()
    assert workflow["status"] == "failed"
    assert "invalid provider key" in workflow["error"]

    replay = await db_client.get(f"/api/v1/workflows/{workflow['id']}/events")
    assert replay.status_code == 200, replay.text
    assert '"event_type":"agent_failed"' in replay.text
    assert '"event_type":"workflow_failed"' in replay.text


async def test_generative_asks_for_clarification_before_designing_a_team(
    db_client: AsyncClient,
) -> None:
    response = await db_client.post("/api/v1/tasks/generative", json={"request": "help me"})

    assert response.status_code == 422, response.text
    assert "What should the agents do?" in response.json()["detail"]


def test_build_team_pins_cheapest_model_and_splits_budget() -> None:
    providers = ProviderRegistry([FakeProvider()])
    cheapest = min(
        providers.available_models(),
        key=lambda m: (m.output_cost_per_million, m.input_cost_per_million, m.id),
    )
    spec = TeamSpec(
        domain="test",
        reasoning="two agents",
        agents=(
            TeamAgentSpec(role="Worker", objective="do work"),
            TeamAgentSpec(
                role="Synthesizer", objective="combine", depends_on=("Worker",), is_synthesizer=True
            ),
        ),
    )

    agents, plan = build_team("a request", spec, providers=providers, budget_usd=0.40)

    assert len(agents) == 2
    assert plan.selection is not None
    assert plan.selection.generated is True
    for agent in agents:
        assert agent.id.startswith("gen-")
        assert agent.model_preference.preferred_model == cheapest.id
        # Equal slice of the $0.40 budget: each agent's own hard ceiling.
        assert agent.limits.max_cost_usd == 0.20
    assert len(plan.nodes) == 2


def test_build_team_inspects_image_once_with_a_vision_model() -> None:
    providers = ProviderRegistry([FakeProvider()])
    attachment = InputAttachment(
        id=uuid.uuid4(),
        filename="street-scene.png",
        content_type="image/png",
        kind="image",
        size_bytes=128,
    )
    spec = TeamSpec(
        domain="classification",
        reasoning="inspect, classify, then synthesize",
        agents=(
            TeamAgentSpec(role="Classifier", objective="Classify the image evidence."),
            TeamAgentSpec(
                role="Synthesizer",
                objective="Write the final answer.",
                depends_on=("Classifier",),
                is_synthesizer=True,
            ),
        ),
    )

    agents, plan = build_team(
        "Classify the uploaded image.",
        spec,
        providers=providers,
        budget_usd=0.60,
        attachments=(attachment,),
        max_agents=4,
    )

    assert [node.key for node in plan.nodes] == [
        "attachment-inspector",
        "classifier",
        "synthesizer",
    ]
    inspector = agents[0]
    assert inspector.model_preference.required_traits == (ModelTrait.VISION,)
    assert inspector.model_preference.preferred_model == "fake:reasoner"
    assert plan.node("attachment-inspector").parameters["uses_attachments"] is True
    assert all(
        "uses_attachments" not in node.parameters
        for node in plan.nodes
        if node.key != "attachment-inspector"
    )
    assert {(edge.source, edge.target) for edge in plan.edges} == {
        ("attachment-inspector", "classifier"),
        ("classifier", "synthesizer"),
    }
    assert all(agent.limits.max_cost_usd == 0.20 for agent in agents)


def test_build_team_keeps_attachment_inspector_inside_team_cap() -> None:
    providers = ProviderRegistry([FakeProvider()])
    attachment = InputAttachment(
        id=uuid.uuid4(),
        filename="metrics.csv",
        content_type="text/csv",
        kind="spreadsheet",
        size_bytes=256,
    )
    spec = TeamSpec(
        domain="analysis",
        agents=(
            TeamAgentSpec(role="Profiler", objective="Profile the data."),
            TeamAgentSpec(role="Statistician", objective="Analyse the metrics."),
            TeamAgentSpec(role="Reviewer", objective="Review the findings."),
            TeamAgentSpec(
                role="Synthesizer",
                objective="Write the final answer.",
                is_synthesizer=True,
            ),
        ),
    )

    agents, plan = build_team(
        "Analyse the uploaded data.",
        spec,
        providers=providers,
        budget_usd=0.80,
        attachments=(attachment,),
        max_agents=4,
    )

    assert len(agents) == len(plan.nodes) == 4
    assert [node.key for node in plan.nodes] == [
        "attachment-inspector",
        "profiler",
        "statistician",
        "synthesizer",
    ]
    assert agents[0].model_preference.required_traits == ()
    assert agents[0].model_preference.preferred_model == "fake:cheap"
    assert {
        (edge.source, edge.target) for edge in plan.edges if edge.source == "attachment-inspector"
    } == {
        ("attachment-inspector", "profiler"),
        ("attachment-inspector", "statistician"),
    }


def test_build_team_rejects_images_without_a_vision_model() -> None:
    text_model = ModelSpec(
        id="text-only",
        provider="fake",
        model_name="text-only",
        traits=frozenset({ModelTrait.STRUCTURED_OUTPUT}),
        context_tokens=32_000,
        max_output_tokens=4_096,
        input_cost_per_million=0.1,
        output_cost_per_million=0.2,
    )
    providers = ProviderRegistry([FakeProvider(models=(text_model,))])
    attachment = InputAttachment(
        id=uuid.uuid4(),
        filename="photo.webp",
        content_type="image/webp",
        kind="image",
        size_bytes=128,
    )
    spec = TeamSpec(
        domain="classification",
        agents=(
            TeamAgentSpec(role="Classifier", objective="Classify the image."),
            TeamAgentSpec(role="Synthesizer", objective="Write the answer.", is_synthesizer=True),
        ),
    )

    with pytest.raises(NoSuitableModelError, match="vision-capable model"):
        build_team(
            "Classify the image.",
            spec,
            providers=providers,
            budget_usd=0.40,
            attachments=(attachment,),
            max_agents=4,
        )


async def test_team_designer_receives_attachment_metadata_but_not_file_content(
    fake_provider: FakeProvider,
) -> None:
    fake_provider.queue_json(_DESIGN)
    attachment = InputAttachment(
        id=uuid.uuid4(),
        filename="orders.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        kind="spreadsheet",
        size_bytes=512,
        extracted_text="SECRET_CELL_VALUE",
    )

    await TeamDesigner(ProviderRegistry([fake_provider])).design(
        "Analyse the order data.",
        max_agents=3,
        attachments=(attachment,),
    )

    prompt = fake_provider.requests[-1].user_prompt
    assert "orders.xlsx" in prompt
    assert '"kind": "spreadsheet"' in prompt
    assert "SECRET_CELL_VALUE" not in prompt


def test_build_team_keeps_duplicate_and_truncated_role_ids_unique() -> None:
    providers = ProviderRegistry([FakeProvider()])
    spec = TeamSpec(
        domain="collision-test",
        agents=(
            TeamAgentSpec(role="Analyst", objective="first analysis"),
            TeamAgentSpec(role="Analyst", objective="second analysis"),
            TeamAgentSpec(
                role="Synthesizer",
                objective="combine",
                depends_on=("Analyst",),
                is_synthesizer=True,
            ),
        ),
    )

    agents, plan = build_team(
        "a request",
        spec,
        providers=providers,
        budget_usd=0.60,
        namespace="workflow/" + ("very-long-namespace-" * 5),
    )

    assert [node.key for node in plan.nodes] == ["analyst", "analyst-2", "synthesizer"]
    assert len({agent.id for agent in agents}) == len(agents)
    assert all(len(agent.id) <= 64 for agent in agents)


async def test_generative_shell_persists_resolved_default_budget(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    fake_provider: FakeProvider,
) -> None:
    providers = ProviderRegistry([fake_provider])
    async with session_factory() as session:
        repository = WorkflowRepository(session)
        service = GenerativeOrchestrator(session, providers, settings, repository)
        pending = await service.create_run(
            TaskRequest(request="Research a market and prepare a concise report."),
            owner_id="budget-owner",
        )
        await repository.commit()

    async with session_factory() as session:
        repository = WorkflowRepository(session)
        workflow = await repository.get_workflow(pending.workflow_id, owner_id="budget-owner")
        rebuilt = await GenerativeOrchestrator(
            session, providers, settings, repository
        ).pending_from_workflow(workflow.id)

        assert workflow.effective_budget_usd == settings.generative_default_budget_usd
        assert rebuilt.budget_usd == settings.generative_default_budget_usd


async def test_generated_team_resumes_from_snapshots_in_a_fresh_session(
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    fake_provider: FakeProvider,
) -> None:
    providers = ProviderRegistry([fake_provider])
    spec = TeamSpec(
        domain="research",
        reasoning="analyse, then synthesize",
        agents=(
            TeamAgentSpec(role="Researcher", objective="analyse the request"),
            TeamAgentSpec(
                role="Synthesizer",
                objective="write the final brief",
                depends_on=("Researcher",),
                is_synthesizer=True,
            ),
        ),
    )

    async with session_factory() as session:
        repository = WorkflowRepository(session)
        pending = await GenerativeOrchestrator(session, providers, settings, repository).create_run(
            TaskRequest(request="Research a market and prepare the final brief."),
            owner_id="resume-owner",
        )
        agents, plan = build_team(
            pending.request,
            spec,
            providers=providers,
            budget_usd=pending.budget_usd,
            namespace=pending.workflow_id.hex[:8],
        )
        await repository.attach_generated_team(
            pending.workflow_id,
            plan,
            tuple(agents),
        )
        await repository.commit()

    # These responses are consumed by the rehydrated agents, not by a newly designed
    # team. This mirrors a process boundary with an entirely fresh identity map.
    fake_provider.queue_json({"summary": "Research complete.", "findings": []})
    fake_provider.queue_json({"document": "# Final brief", "format": "markdown"})
    async with session_factory() as session:
        repository = WorkflowRepository(session)
        restored = await repository.load_generated_agents(pending.workflow_id)
        assert [agent.id for agent in restored] == [agent.id for agent in agents]

        result = await build_orchestration_service(session, providers, settings).resume(
            pending.workflow_id
        )
        assert result.workflow.status == "completed"
        assert {node.agent_id for node in result.workflow.nodes} == {agent.id for agent in agents}
