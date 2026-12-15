"""Assembling a coherent final answer from agent outputs.

A workflow's last node is not automatically "the answer": documentation may have been
skipped, a branch may have failed, and a join may have several terminals. This module
turns that into one record that names its contributors and is honest about what is
missing — silently omitting a skipped agent would make a partial run look complete.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator

from app.schemas.execution import AgentOutput
from app.schemas.workflow import WorkflowPlan

_NON_CLAIM_ROOTS = frozenset(
    {
        "answer",
        "document",
        "summary",
        "content",
        "code",
        "report",
        "findings",
        "changes",
        "artifacts",
    }
)


def synthesise(
    plan: WorkflowPlan,
    outputs: dict[str, AgentOutput],
    skipped: dict[str, str],
    *,
    total_cost_usd: float,
) -> dict[str, object]:
    """Build the workflow's final result.

    Prefers a documentation agent's ``document`` when one exists, because that agent is
    the one whose job is to write for a reader. Otherwise the terminal payloads are
    presented with attribution. Either way, skipped and failed nodes are listed, not
    dropped.
    """
    normalized, duplicates, normalized_payloads = _normalize_contributions(plan, outputs)
    duplicate_nodes: set[str] = set()
    for item in duplicates:
        node_key = item.get("node_key")
        if isinstance(node_key, str):
            duplicate_nodes.add(node_key)
    duplicate_origins = {
        str(item["node_key"]): str(item["duplicate_of"])
        for item in duplicates
        if isinstance(item.get("node_key"), str) and isinstance(item.get("duplicate_of"), str)
    }

    contributors: list[dict[str, object]] = []
    for node in plan.nodes:
        output = outputs.get(node.key)
        if output is None or not output.succeeded:
            continue
        contribution: dict[str, object] = {
            "node_key": node.key,
            "agent_id": output.agent_id,
            "summary": output.summary or _short_label(output.payload),
        }
        if node.key in duplicate_origins:
            contribution["duplicate_of"] = duplicate_origins[node.key]
        contributors.append(contribution)

    failed = {
        key: (output.error.message if output.error else output.status.value)
        for key, output in outputs.items()
        if not output.succeeded
    }
    partial = bool(skipped or failed)

    sources = {edge.source for edge in plan.edges}
    terminal = [node.key for node in plan.nodes if node.key not in sources]
    terminal_payloads = {
        key: outputs[key].payload for key in terminal if key in outputs and outputs[key].succeeded
    }

    answer, answer_sources = _answer_and_sources(
        plan,
        outputs,
        duplicate_nodes=duplicate_nodes,
    )
    conflicts = _find_conflicts(normalized_payloads)
    quality = _assess_quality(
        plan,
        outputs,
        answer,
        answer_sources,
        conflicts=conflicts,
        duplicate_origins=duplicate_origins,
        has_failures=bool(failed),
    )

    return {
        "answer": answer,
        "contributors": contributors,
        "skipped": dict(skipped),
        "failed": failed,
        "partial": partial,
        "nodes": terminal_payloads,
        "cost_usd": round(total_cost_usd, 6),
        "agents_run": [outputs[key].agent_id for key in outputs if outputs[key].succeeded],
        "normalized_contributions": normalized,
        "duplicates": duplicates,
        "conflicts": conflicts,
        "quality": quality,
    }


def _answer(plan: WorkflowPlan, outputs: dict[str, AgentOutput]) -> str:
    """The human-readable result — prefer one clean reader-facing answer."""
    answer, _ = _answer_and_sources(plan, outputs, duplicate_nodes=set())
    return answer


def _answer_and_sources(
    plan: WorkflowPlan,
    outputs: dict[str, AgentOutput],
    *,
    duplicate_nodes: set[str],
) -> tuple[str, tuple[str, ...]]:
    """Choose the readable answer and identify which graph nodes support it."""
    for node in plan.nodes:
        output = outputs.get(node.key)
        if output is None or not output.succeeded or node.key in duplicate_nodes:
            continue
        document = output.payload.get("document")
        if isinstance(document, str) and document.strip():
            return document.strip(), (node.key,)

    # Prefer an explicit `answer` from a writer desk over a collage of research notes.
    prose = _prose_answers(plan, outputs, duplicate_nodes=duplicate_nodes)
    if prose:
        return prose[1], (prose[0],)

    # Single successful agent: surface its full deliverable, not a collage heading.
    succeeded = [
        (node.key, outputs[node.key])
        for node in plan.nodes
        if node.key in outputs and outputs[node.key].succeeded and node.key not in duplicate_nodes
    ]
    if len(succeeded) == 1:
        node_key, output = succeeded[0]
        body = _deliverable(output.payload)
        if body:
            return body, (node_key,)

    sections: list[str] = []
    section_sources: list[str] = []
    for node in plan.nodes:
        output = outputs.get(node.key)
        if output is None or not output.succeeded or node.key in duplicate_nodes:
            continue
        body = _deliverable(output.payload)
        if body:
            sections.append(f"## {output.agent_id}\n{body}")
            section_sources.append(node.key)
    if sections:
        return "\n\n".join(sections), tuple(section_sources)
    return "The workflow completed but no agent produced a readable result.", ()


def _prose_answers(
    plan: WorkflowPlan,
    outputs: dict[str, AgentOutput],
    *,
    duplicate_nodes: set[str] | None = None,
) -> tuple[str, str] | None:
    """Pick one `answer` field when present, preferring writer/general desks."""
    omitted = duplicate_nodes or set()
    found: list[tuple[str, str, str]] = []
    for node in plan.nodes:
        output = outputs.get(node.key)
        if output is None or not output.succeeded or node.key in omitted:
            continue
        value = output.payload.get("answer")
        if isinstance(value, str) and value.strip():
            found.append((node.key, output.agent_id, value.strip()))
    if not found:
        return None
    preferred = (
        "documentation-agent",
        "general-agent",
        "research-agent",
        "data-analyst-agent",
        "planning-agent",
    )
    for agent_id in preferred:
        for node_key, candidate_id, text in found:
            if candidate_id == agent_id:
                return node_key, text
    # Later nodes usually refine earlier research — take the last answer.
    return found[-1][0], found[-1][2]


def _normalize_contributions(
    plan: WorkflowPlan,
    outputs: dict[str, AgentOutput],
) -> tuple[
    list[dict[str, object]],
    list[dict[str, object]],
    list[tuple[str, str, dict[str, object], str | None]],
]:
    """Wrap successful payloads in one deterministic, attributable representation."""
    contributions: list[dict[str, object]] = []
    duplicates: list[dict[str, object]] = []
    internal_payloads: list[tuple[str, str, dict[str, object], str | None]] = []
    first_by_content: dict[str, str] = {}

    for node in plan.nodes:
        output = outputs.get(node.key)
        if output is None or not output.succeeded:
            continue
        payload = _normalize_value(output.payload)
        if not isinstance(payload, dict):  # AgentOutput payloads are mappings by contract.
            payload = {"value": payload}
        canonical = _canonical(payload)
        fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        duplicate_of = first_by_content.get(canonical)
        if duplicate_of is None:
            first_by_content[canonical] = node.key

        contribution: dict[str, object] = {
            "node_key": node.key,
            "agent_id": output.agent_id,
            "content_hash": fingerprint,
            "field_names": sorted(payload),
        }
        if duplicate_of is not None:
            contribution["duplicate_of"] = duplicate_of
            duplicates.append(
                {
                    "node_key": node.key,
                    "duplicate_of": duplicate_of,
                    "content_hash": fingerprint,
                }
            )
        contributions.append(contribution)
        internal_payloads.append((node.key, output.agent_id, payload, duplicate_of))

    return contributions, duplicates, internal_payloads


def _find_conflicts(
    contributions: list[tuple[str, str, dict[str, object], str | None]],
) -> list[dict[str, object]]:
    """Report differing values asserted at the same JSON path by distinct outputs."""
    observations: dict[str, list[tuple[str, str, object]]] = {}
    for node_key, agent_id, payload, duplicate_of in contributions:
        if duplicate_of is not None:
            continue
        for key in sorted(payload):
            if key.lower() in _NON_CLAIM_ROOTS:
                continue
            escaped = key.replace("~", "~0").replace("/", "~1")
            for path, value in _leaf_values(payload[key], f"/{escaped}"):
                observations.setdefault(path, []).append((node_key, agent_id, value))

    conflicts: list[dict[str, object]] = []
    for path, seen in observations.items():
        if len(seen) < 2:
            continue
        groups: dict[str, dict[str, object]] = {}
        for node_key, agent_id, value in seen:
            canonical = _canonical(value)
            group = groups.setdefault(
                canonical,
                {"value": _compact_conflict_value(value), "node_keys": [], "agent_ids": []},
            )
            node_keys = group["node_keys"]
            agent_ids = group["agent_ids"]
            if isinstance(node_keys, list):
                node_keys.append(node_key)
            if isinstance(agent_ids, list):
                agent_ids.append(agent_id)
        if len(groups) > 1:
            conflicts.append({"path": path, "values": list(groups.values())})
    return conflicts


def _assess_quality(
    plan: WorkflowPlan,
    outputs: dict[str, AgentOutput],
    answer: str,
    answer_sources: tuple[str, ...],
    *,
    conflicts: list[dict[str, object]],
    duplicate_origins: dict[str, str],
    has_failures: bool,
) -> dict[str, object]:
    """Assess readability and graph coverage after the answer has been assembled."""
    successful = [
        node.key for node in plan.nodes if node.key in outputs and outputs[node.key].succeeded
    ]
    covered = set(answer_sources)
    changed = True
    while changed:
        changed = False
        for edge in plan.edges:
            if edge.pass_payload and edge.target in covered and edge.source not in covered:
                covered.add(edge.source)
                changed = True
        for duplicate, origin in duplicate_origins.items():
            if origin in covered and duplicate not in covered:
                covered.add(duplicate)
                changed = True
    covered_successes = [key for key in successful if key in covered]
    missing = [key for key in successful if key not in covered]
    answer_present = bool(answer.strip() and answer_sources)
    warnings: list[str] = []
    if not answer_present:
        warnings.append("No readable answer was produced.")
    if missing:
        warnings.append("Answer does not cover successful node(s): " + ", ".join(missing) + ".")
    if conflicts:
        warnings.append(f"{len(conflicts)} conflicting field(s) require review.")
    if has_failures:
        warnings.append("The result is partial because at least one node failed.")

    if not answer_present:
        status = "failed"
    elif warnings:
        status = "needs_review"
    else:
        status = "passed"
    coverage_ratio = len(covered_successes) / len(successful) if successful else 0.0
    return {
        "status": status,
        "answer_present": answer_present,
        "answer_source_nodes": list(answer_sources),
        "covered_nodes": covered_successes,
        "missing_nodes": missing,
        "coverage_ratio": round(coverage_ratio, 3),
        "warnings": warnings,
    }


def _normalize_value(value: object) -> object:
    if isinstance(value, dict):
        return {str(key): _normalize_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_normalize_value(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _compact_conflict_value(value: object) -> object:
    """Keep conflict evidence useful without copying large payload fragments."""
    if isinstance(value, str):
        if len(value) <= 500:
            return value
        return {
            "type": "string",
            "preview": value[:500] + "…",
            "content_hash": hashlib.sha256(value.encode("utf-8")).hexdigest(),
        }
    if isinstance(value, list):
        return {
            "type": "array",
            "item_count": len(value),
            "content_hash": hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest(),
        }
    if isinstance(value, dict):
        return {
            "type": "object",
            "field_names": sorted(value),
            "content_hash": hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest(),
        }
    return value


def _leaf_values(value: object, path: str = "") -> Iterator[tuple[str, object]]:
    if isinstance(value, dict) and value:
        for key in sorted(value):
            escaped = key.replace("~", "~0").replace("/", "~1")
            yield from _leaf_values(value[key], f"{path}/{escaped}")
        return
    # Lists stay intact: positional items from independent agents are not necessarily
    # aligned, while a differing list at the same field is still a useful conflict.
    yield path or "/", value


def _deliverable(payload: dict[str, object]) -> str:
    """Prefer the substantive payload the operator asked for over a short summary."""
    for key in ("answer", "document", "content", "code", "report"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    changes = payload.get("changes")
    if isinstance(changes, list) and changes:
        blocks: list[str] = []
        for change in changes:
            if not isinstance(change, dict):
                continue
            file_name = str(change.get("file") or "file")
            action = str(change.get("action") or "change")
            content = change.get("content")
            diff = change.get("diff")
            explanation = change.get("explanation")
            header = f"### {action} `{file_name}`"
            if isinstance(content, str) and content.strip():
                lang = _fence_lang(file_name)
                blocks.append(f"{header}\n\n```{lang}\n{content.rstrip()}\n```")
            elif isinstance(diff, str) and diff.strip():
                blocks.append(f"{header}\n\n```diff\n{diff.rstrip()}\n```")
            elif isinstance(explanation, str) and explanation.strip():
                blocks.append(f"{header}\n\n{explanation.strip()}")
        if blocks:
            summary = payload.get("summary")
            if isinstance(summary, str) and summary.strip():
                return summary.strip() + "\n\n" + "\n\n".join(blocks)
            return "\n\n".join(blocks)

    artifacts = payload.get("artifacts")
    if isinstance(artifacts, list) and artifacts:
        blocks = []
        for artifact in artifacts:
            if not isinstance(artifact, dict):
                continue
            name = str(artifact.get("name") or "artifact")
            content = artifact.get("content")
            if isinstance(content, str) and content.strip():
                lang = _fence_lang(name)
                blocks.append(f"### `{name}`\n\n```{lang}\n{content.rstrip()}\n```")
        if blocks:
            summary = payload.get("summary")
            if isinstance(summary, str) and summary.strip():
                return summary.strip() + "\n\n" + "\n\n".join(blocks)
            return "\n\n".join(blocks)

    findings = payload.get("findings")
    if isinstance(findings, list) and findings:
        lines = [str(item) for item in findings if str(item).strip()]
        if lines:
            bullets = "\n".join(f"- {line}" for line in lines)
            summary = payload.get("summary")
            if isinstance(summary, str) and summary.strip() and len(summary.strip()) > 80:
                return summary.strip() + "\n\n" + bullets
            return bullets

    return _short_label(payload)


def _short_label(payload: dict[str, object]) -> str:
    for key in ("summary", "assessment", "rationale"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:500]
    findings = payload.get("findings")
    if isinstance(findings, list):
        return f"{len(findings)} finding(s)."
    return ""


def _fence_lang(name: str) -> str:
    lower = name.lower()
    if lower.endswith(".py"):
        return "python"
    if lower.endswith((".ts", ".tsx")):
        return "typescript"
    if lower.endswith((".js", ".jsx")):
        return "javascript"
    if lower.endswith((".md", ".markdown")):
        return "markdown"
    if lower.endswith((".json",)):
        return "json"
    if lower.endswith((".yml", ".yaml")):
        return "yaml"
    if lower.endswith((".sh", ".bash")):
        return "bash"
    if lower.endswith((".rs",)):
        return "rust"
    if lower.endswith((".go",)):
        return "go"
    return ""
