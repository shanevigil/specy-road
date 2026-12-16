"""Persist a ``review record`` refusal as ``REJECTED-<model>.md`` beside the hand-off (M15.33).

Coordinators could not tell a refused filing from a model that never started. The marker is not a
``REVIEW-*.md`` record (:mod:`specy_road.review_files` ignores it). A successful ``review record`` clears it.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from specy_road import safe_write
from specy_road.clock import utc_now, utc_now_iso
from specy_road.orphaned_claims import relative_age
from specy_road.orchestration_config import OPERATOR_ROLE_MESSAGE, human_identity, substitute_for
from specy_road.review_caller import filed_by_hand
from specy_road.review_files import (
    HISTORY_DIRNAME, archive_review, list_reviews, project_of, render_front_matter, review_path, reviews_dir,
    write_review,
)
from specy_road.review_gate import evaluate_gate, rerun_problem
from specy_road.review_record_rules import check_record
from specy_road.reviewer_run_failure import gate_policy_summary
from specy_road.review_signing import NOTES_KEY, SigningError, notes_digest, sign, verify
from specy_road.review_target import ReviewTargetError, milestone_open_problem, resolve_target, same_commit
from specy_road.sibling_repos import review_sibling_fields, sibling_problem
from specy_road.toolkit_version import stamp_review_toolkit_version

REJECTED_PREFIX = "REJECTED-"


def rejected_path(reviews: Path, model: str) -> Path:
    return reviews / f"{REJECTED_PREFIX}{model}.md"


def write_rejected(reviews: Path, model: str, commit: str, reason: str) -> Path:
    """Write or replace the refusal marker for ``model`` at ``commit``; ``reason`` is the full stderr message.

    The marker is checked from the project root before any directory is made. A symlink is not written through;
    the refusal being recorded keeps its own error and exit code.
    """
    path = rejected_path(reviews, model)
    try:
        safe_write.check(project_of(path), path)
    except safe_write.SafeWriteError as e:
        print(f"error: {e}", file=sys.stderr)
        return path
    refused_at = utc_now_iso()
    body = reason if reason.endswith("\n") else reason + "\n"
    write_review(path, render_front_matter({"commit": commit, "refused_at": refused_at}, body))   # replaces rejected-x.md
    return path


def clear_rejected(reviews: Path, model: str) -> None:
    path = rejected_path(reviews, model)
    if path.is_file():
        path.unlink()


def _repo_root(reviews: Path) -> Path:
    return reviews.parent.parent.parent


def read_rejected_marker(path: Path) -> tuple[dict[str, Any], str] | str | None:
    """Read ``REJECTED-*.md`` front matter.

    Returns ``(data, body)`` when valid, ``None`` when the file is absent or not a marker block, or a single
    ``marker unreadable: <path>`` line when the file cannot be read or parsed as expected.
    """
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            return None
        parts = text.split("---\n", 2)
        if len(parts) < 3:
            return f"marker unreadable: {path}"
        loaded = yaml.safe_load(parts[1])
        if not isinstance(loaded, dict):
            return f"marker unreadable: {path}"
        if not loaded.get("commit") or not loaded.get("refused_at"):
            return f"marker unreadable: {path}"
        return loaded, parts[2]
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return f"marker unreadable: {path}"


def unreadable_rejected_lines(reviews: Path) -> list[str]:
    """Every ``marker unreadable: …`` line for ``REJECTED-*.md`` under ``reviews``, its name matched in any case."""
    if not reviews.is_dir():
        return []
    lines: list[str] = []
    for path in sorted(p for p in reviews.iterdir()
                       if p.name.lower().startswith(REJECTED_PREFIX.lower()) and p.suffix.lower() == ".md"):
        read = read_rejected_marker(path)
        if isinstance(read, str):
            lines.append(read)
    return lines


def _parse_when(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def rejected_state(reviews: Path, model: str, commit: str | None,
                   repo_root: Path | None = None, now: datetime | None = None) -> tuple[str, str] | None:
    """``(age, first_line)`` when a marker at ``commit`` is active and no ``REVIEW-<model>`` is filed there."""
    if not commit:
        return None
    root = repo_root or _repo_root(reviews)
    path = rejected_path(reviews, model)
    read = read_rejected_marker(path)
    if read is None or isinstance(read, str):
        return None
    data, body = read
    if not same_commit(root, data.get("commit"), commit):
        return None
    node_id = reviews.name
    for rec in list_reviews(root, node_id):
        if rec.data.get("model") != model:
            continue
        if rec.ok and same_commit(root, rec.data.get("commit"), commit):
            return None
    when = _parse_when(data.get("refused_at"))
    if when is None:
        return None
    first = body.strip().split("\n", 1)[0] if body.strip() else ""
    return relative_age(when, now or utc_now()), first


class ReviewRecordTrace:
    """Tracks whether a ``review record`` refusal should write ``REJECTED-<model>.md``."""

    def __init__(self, repo_root: Path, node_id: str, model: str) -> None:
        self.reviews = reviews_dir(repo_root, node_id)
        self.model = model
        self.commit: str | None = None

    def refuse(self, msg: str, fail) -> int:
        if self.commit:
            write_rejected(self.reviews, self.model, self.commit, msg)
        return fail(msg)

    def roster_resolved(self, commit: str | None) -> None:
        """Call only after the model is on the roster; later refusals may write ``REJECTED-<model>.md``."""
        self.commit = commit


def _review_record_setup(ns: Any, root: Path, trace: ReviewRecordTrace, fail: Any) -> tuple[Any, Any, dict] | int:
    try:
        t = resolve_target(root, ns.node_id, ns.ref)
    except ReviewTargetError as e:
        return fail(str(e))
    gate = evaluate_gate(root, t.node, t.commit, branch=(t.entry or {}).get("branch"))
    if gate.config_error:
        return fail(f"orchestration config: {gate.config_error}")
    if mile := milestone_open_problem(t):
        return fail(mile)
    entry = next((e for e in gate.config["roster"] if e.get("id") == ns.model), None)
    if entry is None:
        return fail(f"{ns.model!r} is not in the roster on the integration branch "
                    "(roadmap/orchestration.yaml); a review from it would not count")
    trace.roster_resolved(gate.commit)
    return t, gate, entry


def _notes_normalised(body: str) -> str:
    """The notes body as :func:`notes_digest` hashes it, before the hash."""
    return "\n".join(body.splitlines()).rstrip()


def _notes_body_problem(root: Path, node_id: str, model: str, commit: str | None, body: str) -> str | None:
    """Why ``body`` cannot be filed for ``model`` at ``commit``, else ``None``.

    Empty or whitespace after :func:`notes_digest`'s normalisation says nothing. A non-empty digest that matches
    another model's stored REVIEW body at this commit is the same notes; ``list_reviews`` rows with ``ok`` are
    the candidates, and signature, roster and policy are not checked.
    """
    if not _notes_normalised(body).strip():
        return "the notes go in the body below the front matter; notes_sha256 covers only that body"
    digest = notes_digest(body)
    for other in list_reviews(root, node_id):
        if not other.ok or other.data.get("model") in (None, model):
            continue
        if not same_commit(root, other.data.get("commit"), commit) or notes_digest(other.body) != digest:
            continue
        return (f"{model} and {other.data.get('model')} have the same notes body after normalisation; "
                "findings and commands_rerun are not in the digest, and a body left as the notes template "
                "matches too. Put this review's own notes in the body below the front matter.")
    return None


def _review_record_validate(ns: Any, root: Path, t: Any, gate: Any, entry: dict, trace: ReviewRecordTrace,
                            fail: Any) -> dict | int:
    if human_identity(ns.model, entry.get("family")):
        return trace.refuse(OPERATOR_ROLE_MESSAGE, fail)
    rec, err = check_record(ns, root, t)
    if err:
        return trace.refuse(err, fail)
    config = gate.config
    if "reviewer" not in (entry.get("roles") or []) and not substitute_for(config, ns.node_id, ns.model):
        return trace.refuse(f"{ns.model!r} has no reviewer role and no active substitution covers {ns.node_id}", fail)
    if why := rerun_problem(config["policy"], rec["data"]):
        return trace.refuse(f"{ns.file}: does not count — {why}; supply an executed command_evidence entry "
                            "with its command and integer exit_code", fail)
    if why := _notes_body_problem(root, ns.node_id, ns.model, gate.commit, rec["body"]):
        return trace.refuse(why, fail)
    return rec


def _review_record_signed_data(ns: Any, rec: dict, gate: Any, entry: dict, trace: ReviewRecordTrace,
                               fail: Any) -> dict | int:
    # The body's hash rides in the front matter, so a signature covers the notes too.
    data = {**rec["data"], "commit": gate.commit, NOTES_KEY: notes_digest(rec["body"])}
    if ns.launch_mode:   # before signing: the signature covers it
        data["launch_mode"] = ns.launch_mode
    if attestation := filed_by_hand(ns):
        data["filed_by_hand"] = attestation.strip()
    data = stamp_review_toolkit_version(data)
    policy = gate.config["policy"]
    if ns.sign_key:
        if not entry.get("public_key"):
            return trace.refuse(f"--sign-key given, but the roster entry for {ns.model!r} has no public_key; "
                              "the gate could not verify the record", fail)
        try:
            data["signature"] = sign(data, Path(ns.sign_key))
        except SigningError as e:
            return trace.refuse(f"could not sign: {e}", fail)
        ok, why = verify(data, data["signature"], str(entry["public_key"]), ns.model)
        if not ok:
            return trace.refuse(f"the signature does not verify against the roster public_key for {ns.model!r} "
                                f"({why}); wrong key?", fail)
    elif policy.get("signed_reviews"):
        return trace.refuse("policy.signed_reviews is on: pass --sign-key <your private key>; the roster entry "
                            f"for {ns.model!r} must carry the matching public_key", fail)
    data["family"] = entry["family"]
    return data


def _review_record_finish(root: Path, ns: Any, t: Any, gate: Any, entry: dict, rec: dict, data: dict,
                          trace: ReviewRecordTrace, relabel: Any) -> int:
    dest = review_path(root, ns.node_id, ns.model)
    owned = project_of(dest)
    # Every path this filing writes or clears, before the first write: a linked history/ or a linked marker leaves both.
    safe_write.check(owned, dest)
    safe_write.check(owned, dest.parent / HISTORY_DIRNAME, safe_write.DIRECTORY)
    safe_write.check(owned, rejected_path(trace.reviews, ns.model))
    text = render_front_matter(data, rec["body"])
    write_review(dest, text)   # replaces a record filed as review-<model>.md, whatever the filesystem's case rules
    clear_rejected(trace.reviews, ns.model)
    archive_review(root, ns.node_id, ns.model, text)
    print(f"Wrote {dest}")
    after = evaluate_gate(root, t.node, t.commit, branch=(t.entry or {}).get("branch"))
    if after.distinct_families:
        relabel(root, after)
        if any(o.family == entry["family"] and o.model != ns.model for o in after.approvals + after.blocks):
            print(f"note: another counted review is also from family {entry['family']!r}; "
                  "it is less independent and counts once toward the distinct-family policy.")
    print(f"policy: {gate_policy_summary(after, [])}")
    return 0


def run_review_record(ns: Any, root: Path, fail: Any, relabel: Any) -> int:
    """``review record`` implementation; refusals after the target and roster resolve write ``REJECTED-<model>.md``."""
    trace = ReviewRecordTrace(root, ns.node_id, ns.model)
    setup = _review_record_setup(ns, root, trace, fail)
    if isinstance(setup, int):
        return setup
    t, gate, entry = setup
    rec = _review_record_validate(ns, root, t, gate, entry, trace, fail)
    if isinstance(rec, int):
        return rec
    try:
        rec["data"].update(review_sibling_fields(root, getattr(ns, "evidence_cwd", None) or root))
    except ValueError as exc:
        return trace.refuse(str(exc), fail)
    if rec["data"]["verdict"] == "pass":
        if why := sibling_problem(root, gate.sibling_zones(root), rec["data"], project_of(trace.reviews)):
            return trace.refuse(why, fail)
    data = _review_record_signed_data(ns, rec, gate, entry, trace, fail)
    if isinstance(data, int):
        return data
    return _review_record_finish(root, ns, t, gate, entry, rec, data, trace, relabel)
