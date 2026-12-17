#!/usr/bin/env python3
"""CLI for `specy-road review status|packet|record|delegate` and `specy-road ready`.

``review status`` reports registered claims and nodes with a handoff directory.
For each it reports the READY hand-off, every
review record, and whether the review policy is met at the commit under
review. Given one node it also prints what ``review list`` printed that the report above does not
(each record's commit, stale and invalid records, RCA records, the gate line), and ``--json`` adds
that node's ``records``. Records with no registry claim are listed without a commit unless ``--ref``
names one. Given one node it exits 0 when the gate is met or the node is Complete, 1 when it is not
met, and 2 when it cannot be determined. A leaf whose review loop is not converging and has no
root-cause analysis for it is ``escalated`` (exit 1), with the trigger named (``review_rca``).
With ``policy.max_fix_rounds`` set, a leaf that spent that many blocking rounds is
``fix_round_budget_spent`` (exit 1) with its next command; ``review defer`` applies an RCA's
deferral (:mod:`review_defer_cli`, human-only). ``review accept-policy`` accepts a review policy
change made since the claim (:mod:`review_policy_pin`); ``--all-open`` confirms the
readable changes in one integration commit and names each unavailable claim branch. Skips with nothing to accept exit 1. ``review
operator-decision`` records an operator's decision about the review gate, or the coordinator's acceptance with
limits under a standing operator rule (:mod:`specy_road.review_override`).
``review record`` validates one reviewer's notes, fills in the family from the roster, labels
same-family independence, and files the record as ``REVIEW-<model>.md`` beside the READY file,
keeping a copy under ``history/``. It refuses a passing review whose findings or notes name a defect with
neither a ``required_changes`` entry nor a ``not a defect because`` line
(:mod:`specy_road.review_record_rules`). It reports the leaf's review rounds (distinct reviewed
commits), the time from its first review to the latest, and each ``review delegate`` run with its
commit; an older commit's record never reads as the current verdict. ``review packet`` writes the
reviewer's packet (:mod:`review_packet`). ``handoff status`` (the report without the records) and
``review list`` (the records and the gate alone) are deprecated aliases of ``review status``, each
printing one deprecation line first.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


from specy_road.review_command_evidence import describe_evidence, evidence_fields
from specy_road.review_record_rules import criterion_disputes, review_status_problem_lines
from specy_road.bundled_scripts.finish_task import undecided_human_items
from specy_road.cli_args import add_json_arg, add_model_arg, add_ref_arg
from specy_road.cli import ALIASES_REMOVED_IN, warn_deprecated, warn_renamed
from specy_road.cli_entry import run_cli, run_handler
from specy_road.orchestration import is_available
from specy_road.orchestration_pinned import pinned_config
from specy_road.brief_acceptance import acceptance_ids
from specy_road.roadmap_load import load_roadmap
from specy_road.red_green import cmd_red_green
from specy_road.review_files import (
    REVIEW_LAUNCH_MODES, executor_blocked_display_lines, list_ready, list_reviews, node_ids_with_reviews, non_gating_verify_problems, render_front_matter,
    reviews_dir, reviews_root, round_span, write_review,
)
from specy_road.review_gate_ready import add_ready_parser, empty_ready_error
from specy_road.review_gate import GateResult, evaluate_gate, item_label, reviewer_reasons, trial_merge
from specy_road import review_caller, review_lock, safe_write
from specy_road.review_lock import ReviewRunBusy, filing_busy
from specy_road.review_rejected import run_review_record
from specy_road.review_delegate import add_parser as add_delegate_parser, run_lines, run_problems, run_states, gate_policy_summary
from specy_road.review_policy_pin import PolicyUnreadable, unpublished_claim_hint
from specy_road.review_pre_existing import cmd_check_pre_existing
from specy_road.review_rca import LoopState, loop_state
from specy_road.review_next_step import fix_round_budget
from specy_road.review_defer_cli import add_parser as add_defer_parser
from specy_road.review_override import (
    ACCEPT_WITH_LIMITS,
    APPROVE,
    _coordinator_problem,
    publish_settlement, leaf_member, outcome_group, outcome_receipt,
    blocks_to_settle,
    recorder,
    role_refusal,
    integration_preflight,
)
from specy_road.orphaned_claims import orphaned_claims, report_lines
from specy_road.review_run_status import (extend_handoff_refused, print_refused_list, refused_by_model,
                                          review_list_payload, unreadable_rejected_lines)
from specy_road.review_target import (ReviewTarget, ReviewTargetError, milestone_status,
                                      resolve_target, same_commit)
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root
from specy_road.orchestration import list_sessions
from specy_road.orchestration import list_records


# --- Who on the roster can still supply a passing review that counts ---
#
# The lines ``review status`` prints under the policy line.
#
# When the gate is not met, a coordinator needs more than ``1/2 ... not met``: which roster entries
# may still file a passing review at this commit, and why each of the others cannot. Each
# roster entry is judged with the gate's own checks (:mod:`specy_road.review_gate`), plus who wrote
# the change, taken from the leaf's READY files as ``review_rca.rca_parties`` does:
#
# * not a reviewer role — no ``reviewer`` role and no active substitution covering the node;
# * the node's sensitivity is outside its roster ``may_process``;
# * executor of the leaf — it filed a READY before any valid review of its own on the leaf (READY
#   authors and record models are compared by :class:`~specy_road.review_gate.Identity`:
#   case-folded, every roster entry whose id, ``harness_model`` or profile name it is; a READY
#   author is excluded under every entry it may be; a record name whose entries wrote nothing and
#   span two families, or a refused profile, closes the gate);
# * wrote a fix commit on this leaf — it filed a READY after reviewing the leaf;
# * rejected record — its record at this commit is invalid or does not count, with the gate's
#   reason;
# * same family as a passing review already counted, under ``reviewers_distinct_families`` (not when its
#   passing review would satisfy an unmet ``policy.strong_review`` item, which counts whatever the
#   family);
# * ``signed_reviews`` is on and its roster entry has no ``public_key``;
# * ``signed_reviews`` is on and its model's profile records guidance bypass, with no opt-in;
# * unavailable — ``available: false`` or a ``paused_until`` / ``unavailable_until`` still in force
#   (skipped when that model's passing review already counts at this commit).
#
# Every exclusion is checked first, so a model whose passing review the gate counts is listed as counting
# only when none applies (a READY author never is); one that blocks may still file a passing review on re-review.
# While a ``policy.strong_review`` item is unmet, each eligible reviewer says whether its
# passing review would satisfy it.


def _eligible_text(gate: Any, model: str) -> str:
    if any(b.model == model for b in gate.blocks):
        return "can file a passing verdict on re-review (its record blocks this commit)"
    signed = (gate.config.get("policy") or {}).get("signed_reviews")
    key = " --sign-key <your private key>" if signed else ""
    return (f"can file a passing review (file a signed record: `specy-road review record{key}`)" if key
            else "can file a passing review (file with `specy-road review record`)")


def reviewer_eligibility(repo_root: Path, node: dict[str, Any], gate: Any,
                         branch: str | None) -> list[dict[str, Any]]:
    """One row per roster entry while the gate is not met: ``model``, ``family``, ``eligible`` and
    ``reason``."""
    if gate.passed or gate.config_error or gate.commit is None:
        return []
    counting = {a.model for a in gate.approvals}
    rows = []
    for entry, why in reviewer_reasons(repo_root, node, gate, branch):
        model, family = entry["id"], entry.get("family")
        ok = ("its passing review counts" if model in counting
              else _eligible_text(gate, model))
        if why is None and model in counting and not is_available(entry):
            ok = "its passing review counts; unavailable for new reviews"
        elif why is None and model not in counting:
            ok += _strong_text(gate, model)
        rows.append({"model": model, "family": family, "eligible": why is None,
                     "reason": why or ok})
    return rows


def _strong_text(gate: Any, model: str) -> str:
    """Which unmet ``strong_review`` items a passing review from ``model`` would satisfy, and which
    not."""
    if not gate.strong_unmet:
        return ""
    meets = [item_label(i, item) for i, item in gate.strong_unmet
             if model in item["require_one_of"]]
    misses = [item_label(i, item) for i, item in gate.strong_unmet
              if model not in item["require_one_of"]]
    return ((f"; would satisfy {', '.join(meets)}" if meets else "")
            + (f"; would not satisfy {', '.join(misses)}" if misses else ""))


def eligibility_lines(st: dict[str, Any]) -> list[str]:
    """``handoff status`` text: the rows of :func:`reviewer_eligibility`, under the policy line."""
    rows = st.get("reviewer_eligibility") or []
    head = ["  who can still supply a passing review at this commit:"] if rows else []
    return head + [f"    {r['model']} ({r['family']}): "
                   f"{'' if r['eligible'] else 'excluded — '}{r['reason']}"
                   for r in rows]



def _state(root: Path, t: ReviewTarget, gate: GateResult, ready_commit: str | None) -> str:
    """Counted reviews outrank the READY file: they bind to the current commit."""
    if gate.blocks:
        return "blocked"
    if gate.passed:
        return "approved"
    if ready_commit is None:
        return "waiting"
    if not same_commit(root, ready_commit, t.commit):
        return "stale"
    return "in-review"


@dataclass
class ReviewState:
    """One claimed node's review state without the trial merge: what ``review status`` and
    ``grind-session --status`` (M22.68) share, so the state names keep one definition."""

    target: ReviewTarget
    gate: GateResult
    files: list[Any]
    ready: Any
    loop: LoopState
    escalated: bool
    budget: dict[str, Any] | None
    executor_blocked: list[str]
    state: str
    hints: list[str]


def review_state(root: Path, node_id: str, ref: str | None = None) -> ReviewState:
    """The gate, READY, loop escalation, fix-round budget and policy pin of ``node_id``; no trial
    merge.

    Raises :class:`ReviewTargetError` when no claim or ``ref`` names a commit to review."""
    t = resolve_target(root, node_id, ref)
    branch = (t.entry or {}).get("branch")
    aids = acceptance_ids(t.node)
    gate = evaluate_gate(root, t.node, t.commit, branch=branch)
    files = list_ready(root, node_id, branch, aids)
    for item in files:   # an old empty hand-off is not an offer of review; a blocked one still is
        if item.ok and (msg := empty_ready_error(root, t.touch_zones, item.data)):
            item.errors.append(msg)
    valid = [item for item in files if item.ok]
    ready = max(valid, key=lambda r: (r.path.stat().st_mtime, r.path.name), default=None)
    ready_commit = ready.data["commit"] if ready else None
    # A current READY's blocked_on outranks reviewer blocks and escalation (A3).
    blocked_lines = executor_blocked_display_lines(ready) if same_commit(root, ready_commit, t.commit) else []
    loop = loop_state(root, node_id)
    escalated = loop.escalation is not None and not gate.passed
    # None: max_fix_rounds unset
    budget = fix_round_budget(root, gate.config, loop, node_id, bool(gate.blocks))
    spent = bool(budget and budget["spent"])   # spent and a counted review still blocks
    state = ("executor_blocked" if blocked_lines else "fix_round_budget_spent" if spent
             else "escalated" if escalated else _state(root, t, gate, ready_commit))
    state, hints = milestone_status(t, state)
    return ReviewState(t, gate, files, ready, loop, escalated, budget, blocked_lines, state, hints)


def node_status(root: Path, node_id: str, ref: str | None = None) -> dict[str, Any]:
    """The review-status fields for one node: state, files, gate and merge."""
    return _node_status(root, node_id, review_state(root, node_id, ref))


def _node_status(root: Path, node_id: str, rs: ReviewState) -> dict[str, Any]:
    t, gate, files, ready, loop, budget = rs.target, rs.gate, rs.files, rs.ready, rs.loop, rs.budget
    state, hints, escalated, blocked_lines = rs.state, rs.hints, rs.escalated, rs.executor_blocked
    branch = (t.entry or {}).get("branch")
    hint = None if gate.policy_pin else unpublished_claim_hint(
        root, t.node, gate.commit, gate.integration_ref)
    tm = trial_merge(root, t.ref, t.base_ref)
    merge_problem = [line for line in (tm and tm.problem(), *hints, hint) if line]
    return {
        "node_id": node_id,
        "state": state,
        "escalation": loop.escalation.to_dict() if escalated else None,
        "ref": t.ref,
        "commit": gate.commit,
        "executor_blocked": blocked_lines,
        "criterion_disputes": criterion_disputes(t, gate.blocks),
        "operator_decisions": gate.settlements,
        "ready": [
            {"file": r.path.name, "commit": r.data.get("commit"), "errors": r.errors}
            for r in files
        ],
        "reviews": [
            {"file": c.review.path.name, "model": c.model, "family": c.family,
             "verdict": c.verdict, "counted": True, "signed": bool(c.review.data.get("signature")),
             "launch_mode": c.review.data.get("launch_mode"),
             **evidence_fields(c.review.data)}
            for c in gate.approvals + gate.blocks
        ],
        "review_rounds": round_span(root, node_id, gate.config), "findings_trend": loop.findings_trend(),
        "review_runs": (runs := run_states(root, node_id, gate.commit)),
        "policy": gate_policy_summary(gate, runs), "reviewer_eligibility": reviewer_eligibility(root, t.node, gate, branch),
        "refused": refused_by_model(root, node_id, gate.commit),
        "refused_unreadable": unreadable_rejected_lines(reviews_dir(root, node_id)),
        "policy_pin": gate.policy_pin, "policy_met": gate.passed,
        "human_criteria_undecided": undecided_human_items(root, t.node, t.base_ref, t.ref),
        "trial_merge": {"ref": tm.base_ref, "behind": tm.behind, "conflicts": tm.conflicts,
                        "blocking": tm.code_conflicts} if tm and tm.conflicts else None,
        **({"fix_round_budget": budget} if budget else {}),
        "problems": merge_problem + gate.problems() + non_gating_verify_problems(ready) + loop.problems() + run_problems(node_id, runs),
    }


def _render(st: dict[str, Any]) -> list[str]:
    if "error" in st:
        return [f"{st['node_id']}: {st['state']} — {st['error']}"]
    where = f"{st['ref']} @ {(st['commit'] or '?')[:12]}" if st["ref"] else "no commit under review"
    lines = [f"{st['node_id']}: {st['state']} — {where}"]
    if authority := st.get("gate_authority"):
        lines.append(f"  {authority}")
    for r in st["ready"]:
        mark = "ok" if not r["errors"] else "INVALID: " + "; ".join(r["errors"])
        lines.append(f"  {r['file']} ({mark})")
    for r in st["reviews"]:
        extra = f"; {describe_evidence(r)}"
        mode = f", launch mode {r['launch_mode']}" if r.get("launch_mode") else ""
        at = "" if r["counted"] else f" at {str(r.get('commit') or '?')[:12]}, not evaluated"
        lines.append(f"  {r['file']}: {r['verdict']} by {r['model']} ({r['family']}){at}"
                     f"{' [signed]' if r['signed'] else ''}{mode}{extra}")
    lines += [f"  {line}" for line in run_lines(st.get("review_runs") or [])]
    extend_handoff_refused(st, lines)
    lines += [f"  {x}" for x in [st["review_rounds"]["line"], *(st.get("findings_trend") or {}).get("lines", [])]]
    if st.get("human_criteria_undecided"):   # an unclaimed node's status has none
        lines.append(f"  human criteria undecided: {', '.join(st['human_criteria_undecided'])} (a person closes each "
                     "one's entry in roadmap/decisions.yaml before finish-this-task)")
    # which reviewers can still count while the gate is unmet
    lines += [f"  policy: {st['policy']}"] + eligibility_lines(st)
    if tm := st.get("trial_merge"):
        kind = "" if tm["blocking"] else " (bookkeeping only, which does not block)"
        lines.append(f"  trial merge with {tm['ref']}: conflicts on {', '.join(tm['conflicts'])}{kind}")
    if st.get("escalation"):
        lines.append(_escalation_line(st["node_id"], st["escalation"]["describe"]))
    if st["state"] == "fix_round_budget_spent":
        b = st["fix_round_budget"]
        lines.append(f"  fix_round_budget_spent: {b['blocking_rounds']} blocking round(s), policy.max_fix_rounds "
                     f"{b['max_fix_rounds']}; {b['next_why']}; next: `{b['next']}`")
    lines.extend(review_status_problem_lines(st))
    return lines


def rca_command(node_id: str) -> str:
    """The root-cause analysis an escalated leaf needs next (``review status``, ``grind-session
    --status``)."""
    return f"specy-road prompt {node_id} --role rca --model <reviewer that has not reviewed it>"


def _escalation_line(node_id: str, describe: str) -> str:
    return f"  escalated: {describe}; next, a root-cause analysis: `{rca_command(node_id)}`"


def _print_rcas(loop: LoopState) -> None:
    for r in loop.rcas:
        if r.ok:
            c, a = r.data["classification"], r.data["recommended_action"]
            print(f"{r.path.name}: {c['primary']} ({c['confidence']}) by {r.data['model']}, through round "
                  f"{r.data['trigger']['round']} — {a['type']}")
    for p in loop.problems():
        print(p)


def _unclaimed(root: Path, nid: str) -> dict[str, Any]:
    """Records without a claim are listed, not called leftover: a repository may never push claims.

    A Complete node passed its gate before its claim was released, so it is
    ``complete_no_claim``, not an undeterminable ``unclaimed``.
    """
    node = next(n for n in load_roadmap(root)["nodes"] if n.get("id") == nid)
    complete = node.get("status") == "Complete"
    ready, reviews = list_ready(root, nid), list_reviews(root, nid)
    if not complete and not ready and not reviews:
        return {"node_id": nid, "state": "unclaimed",
                "error": "no open claim and no READY or REVIEW records; the directory can be deleted"}
    hint = ("Complete with no open claim: pass --ref <branch or commit> to check these records against it"
            if complete else
            f"no open claim: pass --ref <branch> to check these records against its commit, "
            f"or claim the leaf in this checkout with `specy-road do-next-available-task --under {nid} --local`")
    return {
        "node_id": nid,
        "state": "complete_no_claim" if complete else "unclaimed",
        "ref": None,
        "commit": None,
        "ready": [{"file": r.path.name, "commit": r.data.get("commit"), "errors": r.errors} for r in ready],
        "reviews": [
            {"file": r.path.name, "model": r.data["model"], "family": r.data.get("family"),
             "verdict": r.verdict, "counted": False, "signed": bool(r.data.get("signature")),
             "launch_mode": r.data.get("launch_mode"), "commit": r.data.get("commit"),
             **evidence_fields(r.data)}
            for r in reviews if r.ok
        ],
        "review_rounds": round_span(root, nid, pinned_config(root)[0]),
        "review_runs": run_states(root, nid, None),
        "policy": "not evaluated: no claim names the commit under review",
        "policy_met": False,
        "trial_merge": None,
        "problems": [hint] + [f"{r.path.name}: invalid — {'; '.join(r.errors)}" for r in reviews if not r.ok],
    }


def _status_or_error(root: Path, nid: str, ref: str | None) -> tuple[dict, ReviewState | None]:
    try:
        review = review_state(root, nid, ref)
        return _node_status(root, nid, review), review
    except ReviewTargetError as e:
        msg = str(e)
        if msg.startswith("no registry claim"):
            return _unclaimed(root, nid), None
        return {"node_id": nid, "state": "error", "error": msg}, None


def open_outcome_groups(root, selected, disposition=APPROVE, *, grind_scope=False, full=False):
    """Read scoped active claims without creating handoff directories or fetching refs."""
    from specy_road.review_target import full_sha
    from specy_road.review_policy_pin import policy_source

    ref, _ = policy_source(root)
    oid = full_sha(root, ref) if ref else None
    if not oid:
        return [], [], []
    from specy_road.operator_prompt import selected_offers
    ids, groups, errors, pins = selected_offers(root, selected, disposition, ref, oid, grind_scope=grind_scope, full=full)
    if pins:
        from specy_road.operator_prompt import policy_status
        try:
            groups.extend(policy_status(root, pins))
        except (ValueError, ReviewTargetError) as exc:
            errors.append(str(exc))
    from specy_road.operator_prompt import criterion_status
    from specy_road.review_defer_cli import deferral_status
    try:
        groups.extend(criterion_status(root, selected, ref, oid))
        groups.extend(deferral_status(root, sorted(set(ids) if selected is None else selected), ref, oid))
    except (ValueError, ReviewTargetError) as exc:
        errors.append(str(exc))
    return ids, groups, errors


def _status_history(root, row, review, errors):
    """Attribute the current gate and report receipts independently of local review records."""
    from specy_road.operator_prompt import implementation_receipts
    from specy_road.review_policy_pin import policy_source
    from specy_road.review_target import AGENT_GATE_AUTHORITY, full_sha

    ref, _ = policy_source(root)
    if ref and (tip := full_sha(root, ref)):
        try:
            history = implementation_receipts(root, tip, row["node_id"])
            if not history and review and review.gate.passed and review.gate.approvals and not review.gate.accepted:
                row["gate_authority"] = AGENT_GATE_AUTHORITY
            return history
        except ValueError as exc:
            errors.append(str(exc))
    return []


def _status_report(ns: argparse.Namespace, *, records: bool) -> int:
    """The hand-off report; with ``records`` and one node, ``review list``'s lines and payload
    too."""
    root = resolve_repo_root(ns)
    selected = ns.node_id if records else ([ns.node_id] if ns.node_id else [])
    if ns.ref and len(selected) != 1:
        return _fail("--ref names one node's branch or commit; give one node id", 2)
    claims, groups, errors = open_outcome_groups(root, selected or None, ns.decision, full=ns.full) if records and not ns.ref else ([], [], [])
    node_ids = selected or sorted(set(node_ids_with_reviews(root)).union(claims))
    single = selected[0] if len(selected) == 1 else None
    reports = [_status_or_error(root, nid, ns.ref) for nid in node_ids]
    out = [row for row, _ in reports]
    review = reports[0][1] if single else None
    sessions = list_sessions(root)
    workers = list_records(root, active_only=True)
    history = [receipt for row, state in reports for receipt in _status_history(root, row, state, errors)]
    if ns.json:
        payload = {"sessions": [s.to_dict() for s in sessions], "workers": [w.to_dict() for w in workers],
                   "nodes": out, "orphaned_claims": orphaned_claims(root)}
        if records:
            payload.update(groups=groups, offer_errors=errors)
        if single:
            payload["implementation_decisions"] = history
        if records and single:
            from specy_road.operator_prompt import quoted_receipts
            try:
                payload["quoted_decisions"] = quoted_receipts(root, single)
            except ValueError as exc:
                errors.append(str(exc))
            payload["records"] = review_list_payload(root, single, ns.ref, state=review)
        print(json.dumps(payload, indent=2))
    else:
        lines = _handoff_lines(root, out, sessions, workers)
        if records and single and out[0]["state"] != "error":
            seen = {line.strip() for line in lines}
            lines += [line for line in _review_list_lines(root, single, review) if line.strip() not in seen]
        lines.extend(f"{receipt['offer']['material']['node']}: {receipt['authority']} @ {receipt['publication']}; "
                     f"{receipt.get('stamp_status') or receipt.get('closure_status')}" for receipt in history)
        for group in groups:
            lines.extend(group["lines"])
        print("\n".join([*lines, *errors]))
    # A sweep only reports. For one named node a polling script reads the exit:
    # 0 gate met (or Complete), 1 not met, 2 undeterminable; `state` says which.
    return _EXIT.get(out[0]["state"], 1) if single else 0


def _handoff_lines(root: Path, out: list[dict[str, Any]], sessions: list[Any], workers: list[Any]) -> list[str]:
    lines = []
    if sessions:
        lines.append("Live sessions: " + ", ".join(f"{s.agent} ({s.branch or '-'}: {', '.join(s.paths) or 'no paths'})"
                                                   for s in sessions))
    if workers:
        lines.append("Workers: " + ", ".join(f"{w.worker_id} ({w.node_id} {w.harness} {w.state}, lease "
                                             f"{w.lease.get('holder')})" for w in workers))
    lines += report_lines(orphaned_claims(root))
    if not out:
        return [*lines, f"No hand-offs under {reviews_root(root)}."]
    return lines + [line for st in out for line in _render(st)]


def cmd_review_status(ns: argparse.Namespace) -> int:
    """``review status``: the hand-off report, and for one node its records and gate line too; reads
    only."""
    return _status_report(ns, records=True)


def cmd_handoff_status(ns: argparse.Namespace) -> int:
    """``handoff status``, the deprecated alias: the report without ``review list``'s lines."""
    warn_deprecated("handoff status", "review status")
    return _status_report(ns, records=False)


_EXIT = {"approved": 0, "complete_no_claim": 0, "unclaimed": 2, "error": 2, "executor_blocked": 1}


def _fail(msg: str, code: int = 1) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return code


def _relabel_independence(root: Path, gate: GateResult) -> None:
    """Rewrite every counted record's ``independence`` label from the current set."""
    counted = gate.approvals + gate.blocks
    for c in counted:
        shared = any(o.family == c.family and o.model != c.model for o in counted)
        label = "same-family" if shared else "distinct-family"
        if c.review.data.get("independence") != label:
            c.review.data["independence"] = label
            write_review(c.review.path, render_front_matter(c.review.data, c.review.body))


def cmd_review_record(ns: argparse.Namespace) -> int:
    try:
        return run_review_record(ns, resolve_repo_root(ns), _fail, _relabel_independence)
    # a symlink on the live record or history/: nothing was written
    except safe_write.SafeWriteError as e:
        return _fail(str(e))


def cmd_review_record_locked(ns: argparse.Namespace) -> int:
    """``review record`` from the command line: waits for, then refuses during, a reviewer run on
    the leaf. A run's own filing (``file_review``) calls :func:`cmd_review_record` inside the lock
    it holds."""
    root = resolve_repo_root(ns)
    # before any mkdir or lock file
    if not any(n.get("id") == ns.node_id for n in load_roadmap(root)["nodes"]):
        return _fail(f"unknown node id: {ns.node_id}")
    # before the lock: a refused caller writes nothing (M21.31)
    if why := review_caller.refusal(root, ns):
        return _fail(why)
    try:
        with review_lock.review_run_lock(reviews_dir(root, ns.node_id), wait=review_lock.FILING_WAIT):
            return cmd_review_record(ns)
    except ReviewRunBusy:
        return _fail(f"{filing_busy(ns.node_id)} — file again when it ends (review status {ns.node_id})")
    except safe_write.SafeWriteError as e:   # a symlink at the hand-off directory or the lock
        return _fail(str(e))


def _print_review_list_text(root: Path, node_id: str, t: ReviewTarget | None, gate: GateResult | None) -> int:
    reviews = list_reviews(root, node_id)
    if not reviews:
        print(f"No review records for {node_id}.")
    for r in reviews:
        d = r.data
        reason = gate and gate.stale_reason(r.path)
        print(f"{r.path.name}: {r.verdict} by {d.get('model')} ({d.get('family')}) "
              f"at {str(d.get('commit') or '?')[:12]}{' [signed]' if d.get('signature') else ''}"
              + ("" if r.ok else f" — invalid: {'; '.join(r.errors)}") + (f" — stale: {reason}" if reason else ""))
    if t:
        print_refused_list(root, node_id, t.commit)
    for line in unreadable_rejected_lines(reviews_dir(root, node_id)):
        print(line)
    print("\n".join(run_lines(run_states(root, node_id, t.commit if t else None))) or "No delegated review runs.")
    print(round_span(root, node_id, pinned_config(root)[0])["line"])
    loop = loop_state(root, node_id)
    _print_rcas(loop)
    if t is None:
        print("gate: not evaluated — no registry claim names the commit under review; "
              "pass --ref <branch or commit>")
    else:
        print(f"gate at {t.ref} @ {(gate.commit or '?')[:12]}: {gate.summary()}")
        for p in gate.problems():
            print(f"  - {p}")
        for line in milestone_status(t, "approved" if gate.passed else "waiting")[1]:
            print(line)
    if loop.escalation and (t is None or not gate.passed):
        print(_escalation_line(node_id, loop.escalation.describe()).strip())
    return 0


def _review_target(root: Path, node_id: str, ref: str | None) -> ReviewTarget | None:
    """The commit under review; ``None`` with no claim. Raises :class:`ReviewTargetError` for any
    other failure."""
    try:
        return resolve_target(root, node_id, ref)
    except ReviewTargetError as e:
        if not str(e).startswith("no registry claim"):
            raise
        return None


def _review_list_lines(root: Path, node_id: str, state: ReviewState | None) -> list[str]:
    """What ``review list`` printed for ``node_id``; none when the target does not resolve (it
    exited 1)."""
    t = state.target if state else None
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _print_review_list_text(root, node_id, t, state.gate if state else None)
    return buf.getvalue().splitlines()


def cmd_review_list(ns: argparse.Namespace) -> int:
    """``review list``, the deprecated alias: filed records and RCA records, the gate at the commit
    under review, then any escalation; reads only."""
    warn_deprecated("review list", "review status")
    root = resolve_repo_root(ns)
    if ns.json:
        payload = review_list_payload(root, ns.node_id, ns.ref)
        print(json.dumps(payload, indent=2))
        if payload.get("error"):
            return _fail(payload["error"])
        return 0
    try:
        t = _review_target(root, ns.node_id, ns.ref)
    except ReviewTargetError as e:
        return _fail(str(e))
    gate = evaluate_gate(root, t.node, t.commit, branch=(t.entry or {}).get("branch")) if t else None
    return _print_review_list_text(root, ns.node_id, t, gate)


def _usage_error(ns: argparse.Namespace) -> str | None:
    if bool(ns.node_id) == bool(ns.all_open):
        return "pass node ids or --all-open, not both and not neither"
    if ns.ref and (ns.all_open or len(ns.node_id) != 1):
        return "--ref is for one node; --all-open uses each claim's registered branch"
    return None


def cmd_accept_policy(ns: argparse.Namespace) -> int:
    """Publish a directly confirmed or transcribed policy decision for the displayed claims.

    One node id is that leaf. ``--all-open`` confirms readable claims whose pins differ and names
    each claim whose registered branch has neither ref (not confirmed, no file). Skips and nothing
    to accept exit 1; matching or absent pins and no skip print that there is nothing to accept.
    """
    root = resolve_repo_root(ns)
    reason = _policy_confirmation_problem(root, ns) or _usage_error(ns)
    if reason:
        return _fail(f"{reason}; nothing was written")
    try:
        from specy_road.operator_prompt import accept_policy

        return accept_policy(root, ns.node_id, ns.ref, ns.expect, ns.quote, ns.session)
    except (ReviewTargetError, PolicyUnreadable) as e:
        print(f"error: {e}; nothing was written", file=sys.stderr)
        return 1
    except (ValueError, ReviewRunBusy, safe_write.SafeWriteError) as e:
        return _fail(f"{e}; nothing was written")


def _policy_confirmation_problem(root, ns):
    """Validate the channel before fetching or taking a lock."""
    if ns.quote is not None:
        return role_refusal()
    if ns.session is not None:
        return "--session requires --quote"
    agent = review_caller.direct_person_refusal(root)
    if not sys.stdin.isatty():
        return "a human accepts a review policy change in a terminal"
    return f"a human accepts a review policy change: {agent}" if agent else None


def add_accept_policy_parser(rsub: Any, *, hidden: bool = False) -> None:
    about = "Accept the displayed policy directly or record a quoted decision"
    sp = rsub.add_parser("accept-policy", **({} if hidden else {"help": about}))
    sp.add_argument("node_id", nargs="*", help="Selected leaves; omit with --all-open")
    sp.add_argument("--expect", help="Require this full displayed request digest")
    sp.add_argument("--quote", help="Record the operator’s exact words after the offer")
    sp.add_argument("--session", help="Locator for the quoted reply")
    sp.add_argument("--all-open", action="store_true",
                    help="Active registrations on the trusted integration ref whose pinned policy "
                         "differs: confirm once and publish the selected entries in one commit")
    add_ref_arg(sp)
    add_repo_root_arg(sp)
    sp.set_defaults(func=cmd_accept_policy)


def _form_problem(ns: argparse.Namespace) -> str | None:
    """Why the flags are neither the operator form (``--quote``) nor the coordinator form
    (``--rule``)."""
    if ns.rule is not None and not ns.rule.strip():
        return "--rule needs a standing-rule ID"
    if ns.rule is None:
        if ns.rca or ns.alignment or ns.limit:
            return "--rca, --alignment and --limit belong to the coordinator form (--rule)"
        if ns.quote is not None and not ns.quote.strip():
            return "--quote is empty: give the operator's words as they said them, or the coordinator form --rule"
    elif ns.quote is not None:
        return "--quote and --rule are two forms; give one"
    elif ns.decision != ACCEPT_WITH_LIMITS:
        return f"the coordinator form (--rule) records only --decision {ACCEPT_WITH_LIMITS}"
    if ns.rule is None and ns.quote is None:
        return "--session belongs to a quoted or standing-rule decision" if ns.session is not None else None
    if not (ns.session or "").strip():
        return "--session is empty: name the session the operator decided in"
    return None


def cmd_operator_decision(ns: argparse.Namespace) -> int:
    if why := role_refusal():   # before anything is read or written
        return _fail(f"{why}; a coordinator can record the displayed offer with "
                     "approve-implementation ID --expect HASH --quote WORDS --session LOCATOR")
    root = resolve_repo_root(ns)
    if why := _form_problem(ns):
        return _fail(why)
    if len(set(ns.node_ids)) != len(ns.node_ids):
        return _fail("give each leaf only once", 2)
    if ns.quote is not None and not ns.expect:
        remedy = ["specy-road", "review", "status", *ns.node_ids]
        if ns.decision == ACCEPT_WITH_LIMITS:
            remedy.extend(["--decision", ns.decision])
        remedy.extend(["--repo-root", str(root.resolve())])
        return _fail("a quoted decision requires --expect; inspect the offer: " + shlex.join(remedy))
    if not ns.rule:
        try:
            if ns.cmd == "approve-implementation":
                from specy_road.operator_prompt import approve_selection

                from specy_road.bundled_scripts.mark_implementation_reviewed import stamp_published_group

                return approve_selection(root, ns, _operator_group, stamp_published_group)
            return _operator_group(root, ns)
        except (ValueError, ReviewTargetError, review_lock.ReviewRunBusy, safe_write.SafeWriteError) as exc:
            return _fail(str(exc))
    if len(ns.node_ids) != 1 or ns.expect:
        return _fail("--rule requires one leaf and does not take --expect", 2)
    ns.node_id = ns.node_ids[0]
    return _standing_rule_decision(root, ns)


def _standing_rule_decision(root, ns):
    ns.source_ref, why = integration_preflight(root)
    if why:
        return _fail(why)
    who = recorder(root)
    nodes = load_roadmap(root)["nodes"]
    if any(n.get("parent_id") == ns.node_id for n in nodes):
        return _fail(f"{ns.node_id} has children: an operator decision is for one leaf and one commit")
    try:
        t = resolve_target(root, ns.node_id, nodes=nodes)
    except ReviewTargetError as e:
        return _fail(f"the commit under review does not resolve: {e}")
    gate = evaluate_gate(root, t.node, t.commit, branch=(t.entry or {}).get("branch"))
    sha = gate.commit
    blocks = blocks_to_settle(root, gate, sha)
    why, cited = _coordinator_problem(root, ns, gate, t.node, blocks)
    if why:
        return _fail(why)
    landed, settles = publish_settlement(root, ns, gate, t.node, (t.entry or {}).get("branch"), who, cited)
    if landed.error:
        return _fail(landed.error)
    print(f"[ok] decision {landed.entry['id']} published on {landed.where} at {landed.commit}: "
          f"{'; '.join(settles) or 'nothing to settle'}")
    return 0


def _check_local_selection(root, members):
    nodes = load_roadmap(root)["nodes"]
    for approval, _, _ in members:
        nid = approval["request"]["items"][0]["material"]["node"]
        if any(node.get("parent_id") == nid for node in nodes):
            raise ValueError(f"{nid} has children: an operator decision requires a leaf")
        local = resolve_target(root, nid, nodes=nodes)
        if (local.entry or {}).get("branch") != approval["claim_branch"]:
            raise ValueError(f"{nid}: local claim differs from integration")


def _confirm_group(root, ns, members, group, ref, who, *, grouped):
    from specy_road.operator_prompt import confirm_implementation, confirmation_accounts
    from specy_road.clock import utc_now_iso

    if ns.quote is None:
        ns.accounts = confirmation_accounts(root, members)
        ns.quote = confirm_implementation(group, ref, who, end_on_eof=grouped)
        if ns.quote is None:
            print(f"{', '.join(ns.node_ids)}: cancelled")
            return False
        ns.session = f"{ns.cmd} {utc_now_iso()}"
    elif ns.cmd == "approve-implementation":
        from specy_road.operator_prompt import validate_implementation_quote
        validate_implementation_quote(group, ns.quote)
    return True


def _operator_group(root, ns, prepared=None):
    from specy_road.review_target import full_sha
    from specy_road.operator_prompt import publish_implementation_group

    direct = ns.quote is None
    if direct and (not sys.stdin.isatty() or review_caller.direct_person_refusal(root)):
        return _fail("direct confirmation requires a person's own interactive terminal; a coordinator can record "
                     "approve-implementation ID --expect HASH --quote WORDS --session LOCATOR")
    ref, why = integration_preflight(root)
    if why:
        return _fail(why)
    oid = full_sha(root, ref)
    who = recorder(root)
    members = prepared or [leaf_member(root, nid, ref, oid, ns.decision, ns.expect) for nid in ns.node_ids]
    if prepared is None:
        _check_local_selection(root, members)
    group = outcome_group(root, members, ns.decision, status=ns.quote is not None)
    if ns.expect is not None and ns.expect != group["request_digest"]:
        print(*group["lines"], sep="\n")
        return _fail("the request digest differs; inspect the current decision offer")
    if prior := outcome_receipt(root, oid, group):
        return _report_group(root, prior, group, ns.cmd)
    if not _confirm_group(root, ns, members, group, ref, who, grouped=prepared is not None):
        return 0
    with contextlib.ExitStack() as locks:
        for nid in sorted(ns.node_ids):
            locks.enter_context(review_lock.review_run_lock(reviews_dir(root, nid), wait=review_lock.FILING_WAIT))
        result = publish_implementation_group(root, ns, ref, group["request_digest"],
                                    "terminal" if direct else "coordinator-transcription", who)
    if result.error:
        return _fail(result.error)
    return _report_group(root, result, group, ns.cmd)


def _report_group(root, result, group, command):
    from specy_road.review_target import receipt_authority

    ids = ", ".join(i["material"]["node"] for i in group["request"]["items"])
    print(f"[ok] decision {result.entry['id']} published on {result.where} at {result.commit} | "
          f"{ids} | request {group['request_digest']}")
    if result.entry["approval"]["action"] == "milestone-outcome":
        from specy_road.orchestration import committed_decisions
        for entry in committed_decisions(root, result.commit)["entries"]:
            if entry.get("approval", {}).get("request_digest") == group["request_digest"]:
                print(f"{entry['node']}: {receipt_authority(entry)}; authored Complete")
        return 0
    if command == "approve-implementation":
        from specy_road.bundled_scripts.mark_implementation_reviewed import stamp_published_group

        stamp_published_group(root, result.commit, [i["material"]["node"] for i in group["request"]["items"]])
        return 0
    print(shlex.join(["specy-road", "finish-this-task", "--delegated-mark-for-closure", "--recorded-batch",
                      result.commit, "--repo-root", str(root.resolve())]))
    return 0


def add_operator_decision_parser(rsub: Any) -> None:
    sp = rsub.add_parser("operator-decision")
    sp.add_argument("node_ids", nargs="+", metavar="NODE_ID")
    sp.add_argument("--expect", metavar="HASH", help="Bind the displayed group; required with --quote")
    sp.add_argument("--decision", required=True, choices=[APPROVE, ACCEPT_WITH_LIMITS])
    sp.add_argument("--quote", help="Exact words following the offer, published as recorder-attested")
    sp.add_argument("--session", help="Session locator; required with --quote or --rule")
    sp.add_argument("--rule", metavar="ID", help="Coordinator form: an open standing-rule entry in "
                                                 "roadmap/decisions.yaml; only --decision accept-with-limits")
    add_rule_evidence(sp)
    add_repo_root_arg(sp)
    sp.set_defaults(func=cmd_operator_decision)


def add_rule_evidence(sp: argparse.ArgumentParser) -> None:
    """Add the citations and limits required to apply a standing rule."""
    sp.add_argument("--rca", action="append", default=[], metavar="MODEL=PATH",
                    help="Coordinator form: a root-cause analysis; give two, of two roster families")
    sp.add_argument("--alignment", action="append", default=[], metavar="MODEL=PATH",
                    help="Coordinator form: an alignment review; give two, of two roster families")
    sp.add_argument("--limit", action="append", default=[], metavar="TEXT",
                    help="Coordinator form: an accepted limit; each counted finding is named in exactly one")


def _add_status_parser(subparsers: Any, about: str, func: Any) -> None:
    """``review status`` and its deprecated alias ``handoff status``: one node or every node,
    ``--json``, ``--ref``."""
    st = subparsers.add_parser("status", help=about)
    if func is cmd_review_status:
        st.add_argument("node_id", nargs="*", metavar="NODE_ID", help="Selected nodes (default: all open claims and handoffs)")
        st.add_argument("--decision", choices=[APPROVE, ACCEPT_WITH_LIMITS], default=APPROVE,
                        help="Disposition for the displayed offer; approve-implementation --with-limits records one quoted limited leaf")
        st.add_argument("--full", action="store_true", help="Print the full implementation summary")
    else:
        st.add_argument("node_id", nargs="?", help="One node (default: every node under work/reviews/)")
    add_json_arg(st, help="Machine-readable output for polling")
    add_ref_arg(st)
    add_repo_root_arg(st)
    st.set_defaults(func=func)


def _add_packet_parser(subparsers: Any) -> None:
    """``review packet``: the flags of :func:`review_packet.build_parser`, which ``review-packet``
    also reads."""
    from specy_road.bundled_scripts import review_packet

    packet = review_packet.build_parser()
    sp = subparsers.add_parser("packet", parents=[packet], add_help=False, description=packet.description,
                               formatter_class=packet.formatter_class,
                               help="Write work/reviews/<NODE_ID>/PACKET.md, the verification packet reviewers read")
    sp.set_defaults(func=cmd_review_packet)


def cmd_review_packet(ns: argparse.Namespace) -> int:
    """``review packet``: write the packet, as ``review-packet`` does."""
    from specy_road.bundled_scripts.review_packet import write_packet

    write_packet(ns)
    return 0


def build_parser(*, legacy: bool = True) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="specy-road")
    sub = p.add_subparsers(dest="cmd", required=True)

    handoff = sub.add_parser("handoff", help=f"Deprecated: use review status (removed in {ALIASES_REMOVED_IN})")
    hsub = handoff.add_subparsers(dest="handoff_cmd", required=True)
    _add_status_parser(hsub, f"Deprecated: use review status (removed in {ALIASES_REMOVED_IN}). Report "
                             "hand-offs, reviews, and whether review policy is met", cmd_handoff_status)

    review = sub.add_parser("review", help="Manage agent review records and publish operator decisions")
    rsub = review.add_subparsers(dest="review_cmd", required=True)
    _add_status_parser(rsub, "Report hand-offs, review records (verdict, commit, family), and whether review "
                             "policy is met; display grouped operator commands without writing", cmd_review_status)
    _add_packet_parser(rsub)
    rec = rsub.add_parser("record", help="Validate a reviewer's notes and file them as a review record")
    rec.add_argument("node_id")
    add_model_arg(rec, help="Reviewer model id from the roster (not human)", required=True)
    rec.add_argument("--verdict", required=True, choices=["pass", "block", "approve"], metavar="{pass,block}")
    rec.add_argument("--file", required=True, help="Markdown with review-record front matter")
    add_ref_arg(rec)
    rec.add_argument("--sign-key", metavar="PATH", help="Sign the record with this OpenSSH private key (ssh-keygen -Y sign)")
    rec.add_argument("--launch-mode", choices=REVIEW_LAUNCH_MODES, help="How your harness was started; stored on the record")
    review_caller.add_filed_by_hand_args(rec)
    add_repo_root_arg(rec)
    rec.set_defaults(func=cmd_review_record_locked, warn_deprecated=warn_deprecated)
    for name, about, fn in (("list", f"Deprecated: use review status (removed in {ALIASES_REMOVED_IN}). Print a "
                                     "node's filed review records and the gate evaluation; writes nothing",
                             cmd_review_list),
                            ("check-pre-existing", "Re-run claimed pre-existing verifier failures twice on the integration tip",
                             cmd_check_pre_existing),
                            ("red-green", "Run the tests a leaf adds or changes at its merge base and at head", cmd_red_green)):
        sp = rsub.add_parser(name, help=about)
        sp.add_argument("node_id")
        add_ref_arg(sp)
        if name == "list":
            add_json_arg(sp, help="Machine-readable output including refused markers")
        add_repo_root_arg(sp)
        sp.set_defaults(func=fn)
    add_delegate_parser(rsub)
    rsub.metavar = "{" + ",".join(rsub.choices) + "}"
    if legacy:
        add_defer_parser(rsub)
        add_accept_policy_parser(rsub, hidden=True)
        add_operator_decision_parser(rsub)
    add_ready_parser(sub)
    return p


def main(argv: list[str] | None = None) -> None:
    """Run a review command. A command error is printed once and becomes its exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) >= 2 and args[0] == "review" and args[1] in ("accept-policy", "defer", "operator-decision"):
        parser = build_parser()
        try:
            ns = parser.parse_args(args)
        except SystemExit:
            _legacy_notice(args[1], None)
            raise
        _legacy_notice(args[1], ns)
        run_handler(ns)
    else:
        run_cli(lambda: build_parser(legacy=False), args)


def _legacy_notice(name: str, ns: argparse.Namespace | None) -> None:
    """Distinguish ordinary, limited and rule decisions without printing a quote or locator."""
    old = f"review {name}"
    if name != "operator-decision":
        successor = "accept-policy" if name == "accept-policy" else "accept-deferral"
        warn_renamed(old, f"decisions {successor}")
        return
    if ns is None:
        warn_renamed(old, "approve-implementation")
        return
    ids = [nid if nid.isprintable() else "NODE_ID" for nid in ns.node_ids]
    old += f" --decision {ns.decision}"
    if ns.rule is not None:
        warn_renamed(old + " --rule", shlex.join(["decisions", "apply-rule", *ids, "--rule", "RULE", "--session", "LOCATOR"]))
        return
    if ns.quote is not None:
        old += " --quote"
    if ns.decision == ACCEPT_WITH_LIMITS and (ns.quote is None or len(ns.node_ids) != 1):
        remedy = shlex.join(["review", "status", ids[0], "--decision", ACCEPT_WITH_LIMITS])
        warn_renamed(old, remedy, detail="The canonical form requires one quoted leaf and its own digest.")
        return
    successor = shlex.join(["approve-implementation", *ids])
    if ns.decision == ACCEPT_WITH_LIMITS:
        successor += " --with-limits"
    if ns.quote is not None:
        successor += " --expect HASH --quote WORDS --session LOCATOR"
    warn_renamed(old, successor)

if __name__ == "__main__":
    main()
