"""Milestone full-review hold: demote rollups and surface hold reasons.

Extracted from :mod:`specy_road.finish_ancestor_rollup` so the graph loader does
not import the rollup or review stack. :func:`demote_pending_milestone_rollups`
is still applied on every public graph load via :mod:`specy_road.roadmap_load`.
"""

from __future__ import annotations

import shlex
from pathlib import Path

from specy_road.orchestration_config import effective_config, has_agent_reviewers
from specy_road.review_policy_pin import policy_source, review_required
from specy_road.review_target import ReviewTargetError, is_milestone, resolve_target
from specy_road.roadmap_graph import compute_rollup_status

SOLO_HOLD = "full milestone review is enabled and no agent reviewer is rostered"
UNRESOLVABLE_HOLD = "its full review cannot be evaluated"


def milestone_review_hold(repo_root: Path, nodes: list[dict], node_id: str) -> str | None:
    """Why ``node_id`` keeps its status while its full review is pending, else ``None``.

    Only a milestone under the review gate is held, and only while the policy
    is on. The gate is evaluated at the milestone's review target (the
    integration tip), and only once every leaf is Complete there: a passing review
    filed before the last leaf landed never releases the hold. A target
    that cannot be resolved holds too, since the review cannot have happened.
    A milestone whose authored status is already Complete has been closed;
    later integration commits (including the closure commit) do not reopen it.
    """
    if not is_milestone(nodes, node_id) or not review_required(repo_root):
        return None
    ref, ref_error = policy_source(repo_root)
    config, config_error = effective_config(repo_root, ref)
    node = next(n for n in nodes if n.get("id") == node_id)
    if node.get("status") == "Complete" or not config["policy"].get("milestone_full_review", True):
        return None
    try:
        target = resolve_target(repo_root, node_id, nodes=nodes)
    except ReviewTargetError as e:
        return f"{UNRESOLVABLE_HOLD} ({e})"
    if target.unfinished_leaves:   # a review of the tip before the last leaf landed covers less than the milestone
        return f"its leaves {', '.join(target.unfinished_leaves)} have not landed on {target.ref}"
    if not (ref_error or config_error) and not has_agent_reviewers(config, node_id):
        return SOLO_HOLD
    from specy_road.review_gate import evaluate_gate   # the whole gate, only for a held milestone

    gate = evaluate_gate(repo_root, node, target.commit)
    if gate.passed:
        return None
    return f"its full review gate is unmet at {target.ref} ({gate.summary()})"


def demote_pending_milestone_rollups(repo_root: Path, nodes: list[dict]) -> None:
    """Keep a held milestone's computed rollup non-Complete on the public loader.

    ``compute_rollup_status`` is still leaf-based (dependency satisfaction).
    A recorded closure (authored ``status`` Complete) is left Complete: the
    status commit and later integration work must not reopen it. When the
    target cannot be resolved the leaf rollup is left unchanged: a graph
    without git must not look held.
    """
    for n in nodes:
        nid = n.get("id")
        if n.get("rollup_status") != "Complete" or not isinstance(nid, str):
            continue
        why = milestone_review_hold(repo_root, nodes, nid)
        if why and not why.startswith(UNRESOLVABLE_HOLD):
            n["rollup_status"] = "In Progress"


def _review_commands(node_id: str) -> str:
    return (
        f"specy-road review packet {node_id}; each reviewer: "
        f"specy-road review record {node_id} --model <id> --verdict pass|block --file <notes.md>; "
        f"then immediately close the earned milestone: specy-road finish-this-task --delegated-close {node_id}"
    )


def milestone_review_next_steps(node_id: str, why: str, repo_root: Path) -> str:
    if why == SOLO_HOLD:
        return (f"  To record administrative completion, run specy-road edit-node {node_id} "
                f"--set status=Complete --repo-root {shlex.quote(str(repo_root.resolve()))}")
    return f"  Next, once this branch has landed: {_review_commands(node_id)} (policy.milestone_full_review)"


def held_milestones(repo_root: Path, nodes: list[dict]) -> dict[str, str]:
    """``{milestone id: hold reason}`` for each milestone whose leaves are all Complete but which is held."""
    leaf = compute_rollup_status(nodes)
    out: dict[str, str] = {}
    for n in nodes:
        nid = n.get("id")
        if isinstance(nid, str) and leaf.get(nid) == "Complete" and n.get("status") != "Complete":
            why = milestone_review_hold(repo_root, nodes, nid)
            if why:
                out[nid] = why
    return out


def milestone_review_hold_notice(node_id: str, why: str, repo_root: Path) -> str:
    """The hold and the applicable ways to close the milestone for validate and why-blocked.

    A hold whose review target cannot be resolved does not demote the rollup
    (see :func:`demote_pending_milestone_rollups`), so it gets one line only.
    """
    if why == SOLO_HOLD:
        return (f"milestone review: notice — {node_id}: all leaves have landed. {why.capitalize()}.\n"
                + milestone_review_next_steps(node_id, why, repo_root))
    if why.startswith(UNRESOLVABLE_HOLD):
        return (
            f"milestone review: notice — {node_id}: {why} (policy.milestone_full_review); "
            "its rollup follows its leaves"
        )
    return "\n".join([
        f"milestone review: notice — {node_id} is held at In Progress: every leaf is Complete but {why} "
        "(policy.milestone_full_review). Ways out:",
        f"  1. Request an agent review: {_review_commands(node_id)}",
        f"  2. Record it Complete: specy-road edit-node {node_id} --set status=Complete",
        "  3. Turn the hold off: set policy.milestone_full_review: false in roadmap/orchestration.yaml",
    ])


def _milestone_descendants(root: Path, nodes: list[dict], nid: str, tip: str) -> list[dict]:
    """Bind the landed leaves and their committed tiers, and reject a nested hold."""
    from specy_road.review_override import _sheet_text, sheet_tier
    from specy_road.review_target import leaf_descendants

    leaves = leaf_descendants(nodes, nid)
    unfinished = [n["id"] for n in leaves if n.get("status") != "Complete"]
    if not leaves or unfinished:
        raise ValueError(f"{nid}: unfinished leaves at {tip}: {', '.join(unfinished) or 'no descendants'}")
    parents = {n["id"]: n.get("parent_id") for n in nodes}
    interior = set()
    for leaf in leaves:
        parent = parents[leaf["id"]]
        while parent and parent != nid and parent not in interior:
            interior.add(parent)
            parent = parents[parent]
    for child in sorted(interior):
        if reason := milestone_review_hold(root, nodes, child):
            raise ValueError(f"{nid}: nested milestone {child} is held: {reason}")
    return [{"node": n["id"], "node_key": n["node_key"], "status": n["status"],
             "tier": sheet_tier(_sheet_text(root, tip, n)) or "unreadable"} for n in leaves]


def _milestone_gate(root, node, ref, tip, config, enabled):
    from specy_road.git_subprocess import git_text
    from specy_road.review_files import reviews_dir
    from specy_road.review_gate import GateResult, evaluate_gate
    from specy_road.review_override import as_if_decided

    if not enabled:
        return "disabled", GateResult(node["id"], tip, 0, False, config=config, integration_oid=tip)
    if ref.startswith("refs/remotes/") and not reviews_dir(root, node["id"]).is_dir():
        worktrees = git_text(["worktree", "list", "--porcelain"], root) or ""
        if len([line for line in worktrees.splitlines() if line.startswith("worktree ")]) < 2:
            raise ValueError("review evidence is not readable here; retry in the checkout holding the full review")
    gate = evaluate_gate(root, node, tip, integration_oid=tip)
    if gate.passed:
        return "signoff", gate
    simulated = as_if_decided(gate)
    if not simulated.passed:
        raise ValueError(f"{node['id']}: " + "; ".join(simulated.problems()))
    return "settlement", gate


def milestone_member(root: Path, node: dict, ref: str, tip: str, disposition: str, *, locked=False):
    """Build the offered milestone item by executing the closure in a detached copy of its parent."""
    import contextlib
    import hashlib
    import io

    from specy_road.finish_ancestor_rollup import checked_milestone_closure
    from specy_road.operator_decision import build_approval, committed_root_commit, committed_yaml
    from specy_road.orchestration.records.decision_publication import preview_ledger_entry
    from specy_road.review_override import _block_effect, blocks_to_settle, settle_lines
    from specy_road.review_policy_pin import policy_digest, project_config
    from specy_road.review_target import milestone_review_base
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    if disposition != "approve":
        raise ValueError("--with-limits requires a single leaf settlement")
    nid = node["id"]
    descendant_rows, closure_ids = [], []
    base = None

    def preview(tree, project):
        nonlocal base
        nodes = load_roadmap_nodes_at_ref(project, tip) or []
        descendant_rows.extend(_milestone_descendants(project, nodes, nid, tip))
        with contextlib.redirect_stdout(io.StringIO()):
            closure_ids.extend(checked_milestone_closure(project, nid)[0])
        base = milestone_review_base(project, nodes, nid, tip)

    preview_ledger_entry(root, tip, preview, locked=locked)
    if not base:
        raise ValueError(f"{nid}: cannot determine the base of the combined milestone change")
    config, error = project_config(root, tip)
    if error:
        raise ValueError(f"{nid}: {error}")
    review_on = bool(committed_yaml(root, tip, "roadmap/git-workflow.yaml").get("require_implementation_review_before_finish"))
    full = config["policy"]["milestone_full_review"]
    kind, gate = _milestone_gate(root, node, ref, tip, config, review_on and full)
    rostered = has_agent_reviewers(config, nid)
    blocks = blocks_to_settle(root, gate, tip) if kind == "settlement" else []
    words = kind == "settlement" and (bool(blocks) or rostered or any(
        r["tier"] not in ("plain", "behavioural") for r in descendant_rows))
    evidence = []
    for counted in sorted([*gate.approvals, *gate.blocks], key=lambda r: r.model):
        record = counted.review
        evidence.append({"model": counted.model, "path": record.path.name,
                         "sha256": hashlib.sha256((record.on_disk or record.path).read_bytes()).hexdigest()})
    material = {"node": nid, "title": node["title"], "contract": node.get("acceptance", []),
                "project": committed_root_commit(root, tip), "base": base, "descendants": descendant_rows,
                "policy_digest": policy_digest(root, tip)[0], "milestone_full_review": full, "review_required": review_on,
                "has_agent_reviewers": rostered, "words_required": words, "evidence": evidence,
                "approvals": sorted([r.model, r.family] for r in gate.approvals)}
    effect = {"candidate": tip, "disposition": kind, "closures": closure_ids,
              "blocks": sorted((_block_effect(root, gate, m, r) for m, r in blocks), key=lambda b: b["reviewer"]),
              "need": gate.required, "have": gate.approval_count,
              "shortfall": max(0, gate.required - gate.approval_count) if kind == "settlement" else 0}
    approval = build_approval(action="milestone-outcome", node_key=node["node_key"], claim_branch=None,
                              registration_commit=None, source_ref=ref, observed_oid=tip, item_key=node["node_key"],
                              material=material, effect=effect, recorder="", quote="", locator="")
    return approval, settle_lines(root, gate, blocks) if kind == "settlement" else [], gate


def milestone_card_lines(root: Path, item: dict) -> list[str]:
    """Describe the combined change, evidence, authorized closures and confirmation."""
    from specy_road.git_subprocess import git_text

    from specy_road.review_target import AGENT_GATE_AUTHORITY

    material, effect = item["material"], item["effect"]
    base, tip = material["base"], effect["candidate"]
    kind = effect["disposition"]
    state = {"disabled": "full review disabled", "signoff": "Gate already met. Your sign-off will be recorded.",
             "settlement": "Full review requires a settlement."}[kind]
    lines = [f"Context: {material['node']} {material['title']}", state, f"Sources: {base} to {tip}",
             "Covered leaves: " + ", ".join(f"{r['node']} {r['status']} ({r['tier']})" for r in material["descendants"]),
             "What changed: " + (git_text(["diff", "--stat", base, tip, "--"], root) or "No changes"),
             f"Passing reviews: {effect['have']}/{effect['need']}.",
             "Review evidence: " + (", ".join(e["path"] for e in material["evidence"]) or "none")]
    if kind == "signoff":
        lines.append(AGENT_GATE_AUTHORITY)
    lines.extend(f"{b['reviewer']} @ {b['commit']}: {', '.join(b['findings'])}" for b in effect["blocks"])
    if effect["shortfall"]:
        lines.append(f"Settle unsigned review shortfall: {effect['shortfall']}")
    lines.append("Effect: record your decision and author Complete for " + ", ".join(effect["closures"]))
    answer = ("accept followed by your words" if material["words_required"] else "accept") if kind == "settlement" else "y"
    lines.append(f"Confirm with {answer}, or q to cancel.")
    return lines
