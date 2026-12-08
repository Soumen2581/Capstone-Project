"""Deterministic synthesis normalization, reconciliation, and quality checks."""

from __future__ import annotations

from collections.abc import Mapping

from app.domain.enums import ErrorKind, ExecutionStatus
from app.schemas.execution import AgentOutput, ExecutionError
from app.schemas.workflow import WorkflowEdge, WorkflowNode, WorkflowPlan
from app.workflows.synthesis import synthesise


def _output(node_key: str, agent_id: str, payload: Mapping[str, object]) -> AgentOutput:
    return AgentOutput(
        agent_id=agent_id,
        node_key=node_key,
        status=ExecutionStatus.SUCCEEDED,
        payload=dict(payload),
    )


def test_exact_duplicates_are_accounted_for_and_not_repeated_in_answer() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="first", agent_id="research-agent", objective="Research"),
            WorkflowNode(key="second", agent_id="general-agent", objective="Verify"),
        ),
        edges=(),
    )
    payload = {"answer": "One supported answer.", "facts": ["A", "B"]}

    result = synthesise(
        plan,
        {
            "first": _output("first", "research-agent", payload),
            "second": _output("second", "general-agent", payload),
        },
        {},
        total_cost_usd=0.1,
    )

    assert result["answer"] == "One supported answer."
    duplicates = result["duplicates"]
    assert isinstance(duplicates, list)
    assert duplicates[0]["node_key"] == "second"
    assert duplicates[0]["duplicate_of"] == "first"
    normalized = result["normalized_contributions"]
    assert isinstance(normalized, list)
    assert normalized[0]["content_hash"] == normalized[1]["content_hash"]
    assert normalized[0]["field_names"] == ["answer", "facts"]
    assert "payload" not in normalized[0]
    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["coverage_ratio"] == 1.0
    assert quality["missing_nodes"] == []


def test_conflicting_structured_values_are_reported_with_sources() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="research", agent_id="research-agent", objective="Research"),
            WorkflowNode(key="analysis", agent_id="data-analyst-agent", objective="Analyse"),
        ),
        edges=(),
    )

    result = synthesise(
        plan,
        {
            "research": _output(
                "research",
                "research-agent",
                {"answer": "Choose A", "decision": {"vendor": "A", "score": 1}},
            ),
            "analysis": _output(
                "analysis",
                "data-analyst-agent",
                {"answer": "Choose B", "decision": {"vendor": "B", "score": 1}},
            ),
        },
        {},
        total_cost_usd=0.2,
    )

    conflicts = result["conflicts"]
    assert isinstance(conflicts, list)
    assert {item["path"] for item in conflicts} == {"/decision/vendor"}
    vendor_conflict = next(item for item in conflicts if item["path"] == "/decision/vendor")
    values = vendor_conflict["values"]
    assert isinstance(values, list)
    assert {item["value"] for item in values} == {"A", "B"}
    assert {tuple(item["node_keys"]) for item in values} == {("research",), ("analysis",)}
    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "needs_review"
    assert quality["missing_nodes"] == ["analysis"]


def test_different_narrative_deliverables_are_not_claim_conflicts() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="research", agent_id="research-agent", objective="Research"),
            WorkflowNode(key="writing", agent_id="documentation-agent", objective="Write"),
        ),
        edges=(WorkflowEdge(source="research", target="writing"),),
    )

    result = synthesise(
        plan,
        {
            "research": _output(
                "research",
                "research-agent",
                {"answer": "Research notes", "summary": "Raw evidence"},
            ),
            "writing": _output(
                "writing",
                "documentation-agent",
                {"document": "Polished report", "summary": "Final prose"},
            ),
        },
        {},
        total_cost_usd=0.1,
    )

    assert result["conflicts"] == []
    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "passed"


def test_terminal_answer_covers_its_successful_upstream_graph() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="research", agent_id="research-agent", objective="Research"),
            WorkflowNode(
                key="documentation",
                agent_id="documentation-agent",
                objective="Synthesize",
            ),
        ),
        edges=(WorkflowEdge(source="research", target="documentation"),),
    )

    result = synthesise(
        plan,
        {
            "research": _output("research", "research-agent", {"findings": ["Evidence"]}),
            "documentation": _output(
                "documentation",
                "documentation-agent",
                {"document": "# Evidence-backed report"},
            ),
        },
        {},
        total_cost_usd=0.3,
    )

    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality == {
        "status": "passed",
        "answer_present": True,
        "answer_source_nodes": ["documentation"],
        "covered_nodes": ["research", "documentation"],
        "missing_nodes": [],
        "coverage_ratio": 1.0,
        "warnings": [],
    }


def test_control_only_edge_does_not_claim_payload_coverage() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="research", agent_id="research-agent", objective="Research"),
            WorkflowNode(
                key="documentation",
                agent_id="documentation-agent",
                objective="Write independently",
            ),
        ),
        edges=(
            WorkflowEdge(
                source="research",
                target="documentation",
                pass_payload=False,
            ),
        ),
    )

    result = synthesise(
        plan,
        {
            "research": _output("research", "research-agent", {"findings": ["Private evidence"]}),
            "documentation": _output(
                "documentation",
                "documentation-agent",
                {"document": "# Independently written report"},
            ),
        },
        {},
        total_cost_usd=0.2,
    )

    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "needs_review"
    assert quality["covered_nodes"] == ["documentation"]
    assert quality["missing_nodes"] == ["research"]
    assert quality["coverage_ratio"] == 0.5


def test_intentional_skip_is_reported_without_degrading_quality() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="optional", agent_id="coding-agent", objective="Fix if needed"),
            WorkflowNode(
                key="documentation",
                agent_id="documentation-agent",
                objective="Write report",
            ),
        ),
        edges=(),
    )

    result = synthesise(
        plan,
        {
            "documentation": _output(
                "documentation",
                "documentation-agent",
                {"document": "# Nothing needed changing"},
            )
        },
        {"optional": "condition was not met"},
        total_cost_usd=0.1,
    )

    # `partial` remains the factual graph-shape signal for API compatibility, while
    # quality treats a deliberate skip as the successful decision NodeStatus promises.
    assert result["partial"] is True
    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "passed"
    assert quality["warnings"] == []


def test_failed_node_still_degrades_synthesis_quality() -> None:
    plan = WorkflowPlan(
        nodes=(
            WorkflowNode(key="research", agent_id="research-agent", objective="Research"),
            WorkflowNode(
                key="documentation",
                agent_id="documentation-agent",
                objective="Write report",
            ),
        ),
        edges=(),
    )
    failed = AgentOutput(
        agent_id="research-agent",
        node_key="research",
        status=ExecutionStatus.FAILED,
        error=ExecutionError(kind=ErrorKind.UNKNOWN, message="research failed"),
    )

    result = synthesise(
        plan,
        {
            "research": failed,
            "documentation": _output(
                "documentation",
                "documentation-agent",
                {"document": "# Best available report"},
            ),
        },
        {},
        total_cost_usd=0.1,
    )

    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "needs_review"
    assert quality["warnings"] == ["The result is partial because at least one node failed."]


def test_empty_outputs_fail_the_post_synthesis_quality_check() -> None:
    plan = WorkflowPlan(
        nodes=(WorkflowNode(key="general", agent_id="general-agent", objective="Answer"),),
        edges=(),
    )

    result = synthesise(
        plan,
        {"general": _output("general", "general-agent", {})},
        {},
        total_cost_usd=0.0,
    )

    quality = result["quality"]
    assert isinstance(quality, dict)
    assert quality["status"] == "failed"
    assert quality["answer_present"] is False
    assert quality["missing_nodes"] == ["general"]
