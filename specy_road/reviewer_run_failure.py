"""Reviewer runs that end without a counted record: failure events and handoff visibility."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from specy_road.brief_acceptance import acceptance_ids
from specy_road.clock import utc_now_iso
from specy_road.review_override import policy_line
from specy_road.review_files import list_reviews, reviews_dir
from specy_road.review_write_check import replace_file
from specy_road.orchestration.workers.worker_adapter_parsers import UNREADABLE, loads_untrusted
from specy_road.review_target import ReviewTarget, same_commit

RUN_PREFIX = "RUN-"
#: What a provider says when it is out of capacity or the account is throttled (Anthropic 429/529
#: ``overloaded_error``, OpenAI 429 / usage limit / ``insufficient_quota``, Google ``RESOURCE_EXHAUSTED``).
#: Specific phrases only: a review that discusses "capacity" or "quota" is not an error.
CAPACITY = re.compile(r"rate[ _-]?limit|usage limit|\b429\b|\b529\b|overloaded|too many requests"
                      r"|(?:at|over|out of) capacity|insufficient[ _]quota|quota exceeded|exceeded your (?:current )?quota"
                      r"|resource[ _-]?exhausted", re.IGNORECASE)
#: A run that closed without a verdict, and the handoff problem after
#: "<file>: <model>'s delegated review of this commit ". ``toolkit_fault`` names the refusal and offers no rerun.
OPEN_RUN = {
    "incomplete": ("is incomplete ({reason}); `specy-road review delegate {node} --model {model}` "
                   "(add --resume to continue its session)"),
    "toolkit_fault": "is a toolkit fault ({reason})",
}


def run_path(repo_root: Path, node_id: str, model: str) -> Path:
    return reviews_dir(repo_root, node_id) / f"{RUN_PREFIX}{model}.json"


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = loads_untrusted(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):   # unreadable file, or bytes that are not UTF-8
        return None
    return data if isinstance(data, dict) else None


def save_run(path: Path, run: dict[str, Any]) -> None:
    """Write the run record atomically and never through a symlink (a reviewer's, at the record or at a fixed
    temporary name): :func:`~specy_road.review_write_check.replace_file`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, json.dumps(run, indent=2) + "\n")


def capacity_error(texts: list[str]) -> str | None:
    """The first of ``texts`` that reads as a capacity or rate-limit error, else ``None``."""
    return next((t for t in texts if CAPACITY.search(t)), None)


def _last_plain_line(lines: list[str]) -> list[str]:
    """The last non-empty output line that is not a JSON event, as a one-item list (or none)."""
    for line in reversed(lines):
        text = line.strip()
        if not text:
            continue
        if loads_untrusted(text) is UNREADABLE:   # never raises: deep nesting is unreadable, not a crash
            return [text]
    return []


def turn_capacity_error(errors: list[str], output: list[str]) -> str | None:
    """A capacity error among the parsed error events, or on the last non-JSON output line.

    Never the whole transcript: the reviewer's own text may say "rate limit" or "capacity".
    """
    return capacity_error(errors + _last_plain_line(output))


def valid_record(repo_root: Path, t: ReviewTarget, model: str) -> tuple[bool, str]:
    """``(ok, why not)``: is there a valid ``REVIEW-<model>.md`` for the commit under review?"""
    rec = next((r for r in list_reviews(repo_root, t.node["id"], acceptance_ids(t.node))
                if r.path.name == f"REVIEW-{model}.md"), None)
    if rec is None:
        return False, f"no REVIEW-{model}.md was filed"
    if not rec.ok:
        return False, f"{rec.path.name} is invalid: {'; '.join(rec.errors)}"
    if rec.data.get("node_id") != t.node["id"] or not same_commit(repo_root, rec.data["commit"], t.commit):
        return False, f"{rec.path.name} reviews {str(rec.data.get('commit'))[:12]}, not this commit"
    return True, ""


def harness_error_line(*, exit_code: int | None, errors: list[str], tail: list[str],
                       fallback: str = "") -> str:
    """One line from the harness for a reviewer-failure event (capacity, login, exit, …)."""
    if exit_code == 0 and not errors and not fallback:
        return "no review record was filed"
    cap = turn_capacity_error(errors, tail)
    if cap:
        return cap
    if errors:
        return errors[-1][:500]
    for line in reversed(tail):
        if line.strip():
            return line.strip()[:500]
    if fallback:
        return fallback[:500]
    return f"harness exited {exit_code}" if exit_code is not None else "reviewer run failed"


def record_reviewer_failure_event(run: dict[str, Any], error: str) -> None:
    run.setdefault("events", []).append({"type": "reviewer-failure", "at": utc_now_iso(), "error": error[:500]})


def reviewer_failure_gate_note(runs: list[dict[str, Any]]) -> str:
    """When the gate is not met, name the latest reviewer-failure on the commit under review."""
    for r in runs:
        if not r.get("current") or r.get("state") not in OPEN_RUN:
            continue
        failures = [e for e in (r.get("events") or []) if e.get("type") == "reviewer-failure"]
        err = failures[-1]["error"] if failures else (r.get("reason") or "?")
        model = r.get("model") or "?"
        return f"reviewer failure ({model}): {err}"
    return ""


def close_run(repo_root: Path, t: ReviewTarget, model: str, run: dict[str, Any], *,
              exit_code: int | None, errors: list[str], tail: list[str], reason_prefix: str = "") -> None:
    """Set ``complete`` or ``incomplete`` from the review record after the run; record a failure event."""
    ok, why = valid_record(repo_root, t, model)
    if ok:
        run.update(state="complete", reason=None)
        return
    err = harness_error_line(exit_code=exit_code, errors=errors, tail=tail, fallback=why or reason_prefix)
    run.update(state="incomplete", reason="; ".join(x for x in (reason_prefix, why) if x) or err)
    record_reviewer_failure_event(run, err)


def open_reviewer_cli_run(repo_root: Path, t: ReviewTarget, model: str, harness: str) -> tuple[Path, dict[str, Any]]:
    """Start a ``RUN-<model>.json`` for ``prompt --channel cli`` (reviewer role only): ``(its path, the record)``.
    The caller keeps the record in memory until it closes it (:func:`~specy_road.bundled_scripts.role_prompt_cli.
    close_cli_review_run`): the file is in the reviewer's hand-off directory, so nothing is read back from it."""
    path = run_path(repo_root, t.node["id"], model)
    run = {"node_id": t.node["id"], "model": model, "harness": harness or "generic", "ref": t.ref,
           "commit": t.commit, "state": "running", "session_id": None, "resumed": False, "source": "prompt-cli",
           "started_at": utc_now_iso(), "ended_at": None, "attempts": [], "events": [], "reason": None,
           "log": str(path.with_suffix(".log"))}
    save_run(path, run)
    return path, run


def gate_policy_summary(gate: Any, runs: list[dict[str, Any]]) -> str:
    """``handoff status`` policy line, with a reviewer failure beside ``not met`` when one applies."""
    note = reviewer_failure_gate_note(runs)
    base = policy_line(gate)
    return f"{base} — {note}" if not gate.passed and note else base
