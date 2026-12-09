"""Offline LangSmith-oriented eval examples derived from builtin agents.

These are local fixtures for dataset upload / regression checks. They do not
call LangSmith unless an operator exports them via the observability API.
"""

from __future__ import annotations

from typing import Any

from app.agents.builtin import BUILTIN_AGENTS


def build_offline_eval_examples(*, limit: int = 20) -> list[dict[str, Any]]:
    """One lightweight example per builtin agent (objective → schema contract)."""
    examples: list[dict[str, Any]] = []
    for agent in BUILTIN_AGENTS[:limit]:
        examples.append(
            {
                "id": f"eval-{agent.id}",
                "agent_id": agent.id,
                "agent_name": agent.name,
                "inputs": {
                    "objective": f"Produce a valid response for agent {agent.name}.",
                    "node_key": agent.id.replace("-agent", "") or agent.id,
                },
                "reference_outputs": {
                    "schema": agent.output_schema,
                    "must_be_object": True,
                },
                "metadata": {
                    "capabilities": sorted(c.value for c in agent.capabilities),
                    "source": "builtin_agents",
                },
            }
        )
    return examples


def eval_dataset_summary() -> dict[str, Any]:
    examples = build_offline_eval_examples()
    return {
        "name": "agent-mesh-builtin-offline",
        "description": "Offline eval seeds from builtin agent schemas (Phase 5).",
        "example_count": len(examples),
        "examples": examples,
    }
