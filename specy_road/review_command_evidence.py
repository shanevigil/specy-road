"""Reviewer-attested command evidence shared by filing, gate evaluation and status."""

from __future__ import annotations

from typing import Any


def _category(entry: object) -> str | None:
    """Recognize current shapes even when a record was accepted under its revision's schema."""
    match entry:
        case {"kind": "inspection", "description": str(description)} if description.strip():
            return "inspections"
        case {"kind": "attempted", "command": str(command), "reason": str(reason)} if (
                command.strip() and reason.strip()
            ):
            return "attempts"
        case {"kind": "executed", "command": str(command), "exit_code": code} if (
                command.strip() and type(code) is int
            ):
            return "executions"
    return None


def evidence_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Project a record for status, keeping unclassified historical text in its original field."""
    counts = {"inspections": 0, "attempts": 0, "executions": 0}
    entries = []
    submitted = data.get("command_evidence")
    if isinstance(submitted, list):
        for entry in submitted:
            if category := _category(entry):
                counts[category] += 1
                entries.append(entry)
    legacy = list(data.get("commands_rerun") or [])
    return {"command_evidence": entries, "evidence_counts": counts,
            "legacy_unclassified": legacy, "commands_rerun": legacy}


def describe_evidence(review: dict[str, Any]) -> str:
    """Render status counts with the observation, refusal reason or process exit behind each."""
    counts = review["evidence_counts"]
    labels = [f"{number} {name.removesuffix('s') if number == 1 else name}"
              for name, number in counts.items()]
    details = [", ".join(labels)]
    for entry in review["command_evidence"]:
        if entry["kind"] == "executed":
            details.append(f"{entry['command']} (exit {entry['exit_code']})")
        elif entry["kind"] == "attempted":
            details.append(f"attempted {entry['command']} ({entry['reason']})")
        else:
            details.append(f"inspected {entry['description']}")
    if legacy := review["legacy_unclassified"]:
        details.append("legacy reviewer-reported evidence (execution unclassified): " + ", ".join(legacy))
    return "; ".join(details)


def filing_evidence_problem(data: dict[str, Any]) -> str | None:
    """A newly filed record must retain every submitted entry in the classified projection."""
    if data.get("command_evidence", []) != evidence_fields(data)["command_evidence"]:
        return "invalid command_evidence: an execution requires a command and an integer exit_code"
    return None


def missing_execution(data: dict[str, Any]) -> str | None:
    """Explain what a positive review needs when reruns are required."""
    evidence = evidence_fields(data)
    if evidence["evidence_counts"]["executions"]:
        return None
    if evidence["command_evidence"] or evidence["legacy_unclassified"]:
        return (f"policy.reviewer_reruns_required needs a classified execution. {describe_evidence(evidence)}. "
                "File a fresh review with the command and its integer exit_code.")
    return "passed without re-running a command (policy.reviewer_reruns_required)"
