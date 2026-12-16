"""Confirm a qualified RCA and publish its decision and follow-ups on integration."""

from __future__ import annotations

import argparse
import shlex
import sys
import uuid
from pathlib import Path
from typing import Any

import yaml

from specy_road.roadmap_crud_ops import append_node_to_chunk
from specy_road.bundled_scripts.roadmap_crud_prepare import next_sibling_order
from specy_road.roadmap_layout import next_child_id
from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.roadmap_chunk_utils import discover_manifest_path
from specy_road.operator_decision import build_approval, canonical_digest, committed_claim, committed_project_tree
from specy_road.orchestration.records.decision_publication import (
    DecisionProposal, commit_ledger_entry, integration_destination, preview_ledger_entry, recorder,
)
from specy_road.orchestration.records.decisions import (
    add_entry, close_entry, decision_by_id, decision_publication_commit, decisions_path,
    read_decisions, write_decisions,
)
from specy_road.milestone_lock import assert_pm_nodes_not_milestone_locked
from specy_road.review_caller import direct_person_refusal
from specy_road.review_defer_rules import (
    answer_item, deferral_evidence, deferral_material, deferral_provenance, deferral_receipt, effect_finding,
    follow_up_groups, qualify_deferral,
)
from specy_road.review_files import list_rcas, reviews_dir
from specy_road.review_rca import loop_state
from specy_road.review_target import full_sha
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root


def _fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 1


def _norm(text: str) -> str:
    return " ".join(str(text).split())


def _follow_up_problems(items: list[dict[str, Any]]) -> list[str]:
    """Every follow-up title and acceptance line, normalised, must be non-empty before any node is
    written."""
    return [f"deferred_findings[{i}] ({x['reviewer']} @ {str(x['commit'])[:12]}): {key} is empty "
            "once whitespace is collapsed" for i, x in enumerate(items)
            for key in ("follow_up_title", "follow_up_acceptance") if not _norm(x[key])]


def _follow_ups(nodes, project: Path | None, leaf: dict, groups: dict, seed: str) -> tuple[dict, set[Path]]:
    """Reuse exact siblings, or allocate the same proposed keys when the person confirms."""
    parent = leaf.get("parent_id")
    if parent:
        assert_pm_nodes_not_milestone_locked(nodes, parent)
    files = set()
    followups = {}
    for title, acceptance in groups.items():
        matches = [n for n in nodes if n.get("parent_id") == parent and n.get("title") == title
                   and n["id"] != leaf["id"] and n.get("type") == "task" and n.get("acceptance") == acceptance]
        if len(matches) > 1:
            raise ValueError(f"multiple matching follow-ups for {title!r}; resolve the ambiguity")
        if matches:
            followups[title] = matches[0]
            continue
        node = {"id": next_child_id(nodes, parent),
                "node_key": str(uuid.uuid5(uuid.UUID(leaf["node_key"]), canonical_digest([seed, title]))),
                "type": "task", "title": title, "acceptance": acceptance, "status": "Not Started"}
        if parent:
            node["parent_id"] = parent
        if project is not None:
            node["sibling_order"] = next_sibling_order(project, parent, None)
            files.add(append_node_to_chunk(project, None, node, validate=False))
            files.update([discover_manifest_path(project), project / node["planning_dir"]])
        nodes.append(node)
        followups[title] = node
    return followups, files


def applicable_record(root: Path, node_id: str, rca_arg: str) -> tuple[Any, str | None]:
    """``(the RCA record, None)`` when it may be applied, else ``(None, why)``; nothing is
    written."""
    loop = loop_state(root, node_id)
    rca = next((r for r in loop.rcas if r.path.name == Path(rca_arg).name), None)
    if rca is None:
        return None, (f"{rca_arg}: no RCA record of {node_id} by that name in "
                      f"{reviews_dir(root, node_id)}")
    if not rca.ok:
        return None, f"{rca.path.name}: invalid — {'; '.join(rca.errors)}"
    if rca.data["recommended_action"]["type"] != "defer_findings":
        return None, (f"{rca.path.name} recommends {rca.data['recommended_action']['type']}, "
                      "not defer_findings")
    items = rca.data["deferred_findings"]
    ev = deferral_evidence(root, node_id, rca.path.name, int(rca.data["trigger"]["round"]))
    problems = qualify_deferral(items, ev) + _follow_up_problems(items)
    if problems:
        return None, (f"{rca.path.name} cannot be applied; nothing was written. A finding on an "
                      "input class an earlier round named, or a correctness finding on an "
                      "acceptance id an earlier round passed, is fixed in this leaf, and so is the "
                      "rest of a block it does not list:\n"
                      + "\n".join(f"  - {p}" for p in problems))
    return rca, None


def _not_a_person(root: Path, command: str) -> str | None:
    """Why this run is not a person at their own interactive terminal, else ``None``."""
    if not sys.stdin.isatty():
        return (f"{command} is human-only: run it yourself in an interactive terminal. An "
                "agent or unattended run may not apply a deferral, and there is no --yes.")
    why = direct_person_refusal(root)
    return f"{command} is human-only: {why}; nothing was written" if why else None


def cmd_review_defer(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    if why := _not_a_person(root, ns.command):
        return _fail(why)
    try:
        return _confirm(root, ns)
    except (ValueError, OSError, EOFError, yaml.YAMLError) as exc:
        return _fail(str(exc) or "no confirmation received")


def _proposal(root: Path, ns, project: Path, ref: str, who: str, *, display: bool = False):
    """Revalidate and stage the exact offer in a checkout of the checked destination."""
    from specy_road.cli import run

    rca, why = applicable_record(root, ns.node_id, ns.rca)
    if why:
        raise ValueError(why)
    oid = full_sha(project, "HEAD")
    ev = deferral_evidence(root, ns.node_id, rca.path.name, int(rca.data["trigger"]["round"]))
    if prior := deferral_receipt(root, ns.node_id, rca, ev, ref, oid):
        return prior
    approval, ids, files = _prepare_deferral(root, rca, ev, ref, oid, who, project)
    entry = _record(project, ns.node_id, rca, ids, who, approval)
    for args in (["export"], ["digest"], ["validate"], ["export", "--check"]):
        if run([*args, "--repo-root", str(project)]):
            raise ValueError(f"follow-up {' '.join(args)} failed; nothing published")
    if display:
        print(*_deferral_card(root, approval, rca, ev, ref)["lines"], sep="\n")
    return DecisionProposal(entry, files | {project / rel for rel in GENERATED_COMMITTED})


def _prepare_deferral(root, rca, ev, ref, oid, who, project=None):
    """Derive the same follow-up identities for a read-only offer and a staged proposal."""
    leaf, claim, registration = committed_claim(root, oid, {"id": rca.data["node_id"]})
    items = rca.data["deferred_findings"]
    covers = int(rca.data["trigger"]["round"])
    provenance = deferral_provenance(ev, rca)
    groups = follow_up_groups(items)
    evidence_key = canonical_digest(provenance)
    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(root, oid))
    if nodes is None:
        raise ValueError(f"cannot read the follow-up roadmap at {oid}")
    followups, files = _follow_ups(nodes, project, leaf, groups, evidence_key)
    effect = {"rca_digest": provenance[0]["byte_digest"], "round": covers, "author": rca.data["model"],
              "findings": [effect_finding(root, x, followups[_norm(x["follow_up_title"])]) for x in items]}
    material = deferral_material(root, oid, leaf, rca, ev)
    approval = build_approval(action="defer-findings", node_key=leaf["node_key"], claim_branch=claim.get("branch"),
                              registration_commit=registration, source_ref=ref, observed_oid=oid,
                              item_key=f"{rca.path.name}:{evidence_key}", material=material, effect=effect,
                              recorder=who, quote="defer", locator=rca.path.name, provenance=provenance)
    ids = {title: n["id"] for title, n in followups.items()}
    return approval, ids, files


def _deferral_card(root, approval, rca, ev, ref):
    """Show qualified findings and the command for this evidence and destination."""
    node_id = rca.data["node_id"]
    lines = []
    covers = approval["effect"]["round"]
    lines.append(f"Sources: {rca.path.resolve()} by {rca.data['model']} covers round {covers}.")
    for index, rnd in enumerate(ev.rounds[:covers], 1):
        for record in rnd.records:
            lines.append(f"Round {index}, {record.data['model']} @ {rnd.commit}: "
                         f"{record.data['verdict']}, criteria {record.data.get('acceptance')}, "
                         f"findings {record.data.get('findings')}")
    for other in ev.rcas:
        if other.data["trigger"]["round"] < covers:
            dispositions = (other.data.get("criterion_rewrite") or {}).get("finding_disposition") or []
            classes = [x.get("input_class") for x in (other.data.get("deferred_findings") or []) + dispositions]
            lines.append(f"Earlier input classes in {other.path.name}: {classes}")
    for item, finding in zip(rca.data["deferred_findings"], approval["effect"]["findings"], strict=True):
        lines.append(f"Context: {node_id} {finding['criterion']}, {finding['category']} on "
                     f"{finding['input_class']}; {finding['reviewer']} @ {finding['commit']}.")
        lines.append(f"What changed: move {finding['finding']} to {finding['followup_id']} "
                     f"{item['follow_up_title']}. Acceptance: {item['follow_up_acceptance']}")
        reason = rca.body.strip() or rca.data["recommended_action"]["instructions"]
        lines.append(f"Reason: {rca.data['model']} — {reason}")
        lines.append(f"Effect: {DEFER_EFFECT}.")
        lines.append(f"Alternative: {KEEP_EFFECT}. Press Enter to cancel.")
    digest = approval["request_digest"]
    lines.append(f"Destination: {ref}\nRequest: {digest}")
    command = ["specy-road", "decisions", "accept-deferral", node_id, "--rca", rca.path.name,
               "--repo-root", str(root.resolve()), "--expect", digest]
    return {"request": approval["request"], "request_digest": digest, "argv": command,
            "lines": [*lines, shlex.join(command)]}


def deferral_status(root, selected, ref, oid):
    """Reconstruct qualified, unapplied deferrals from integration and local evidence."""
    groups = []
    for node_id in selected:
        for record in list_rcas(root, node_id):
            rca, _ = applicable_record(root, node_id, record.path.name)
            if not rca:
                continue
            ev = deferral_evidence(root, node_id, rca.path.name, int(rca.data["trigger"]["round"]))
            if deferral_receipt(root, node_id, rca, ev, ref, oid):
                continue
            approval, _, _ = _prepare_deferral(root, rca, ev, ref, oid, "")
            groups.append(_deferral_card(root, approval, rca, ev, ref))
    return groups


def _confirm(root: Path, ns: argparse.Namespace) -> int:
    ref = integration_destination(root)
    who = recorder(root)
    offer = None

    def preview(_tree, project):
        nonlocal offer
        offer = _proposal(root, ns, project, ref, who, display=True)

    preview_ledger_entry(root, full_sha(root, ref), preview)
    entry = offer.entry if isinstance(offer, DecisionProposal) else offer
    approval = entry.get("approval", {})
    digest = approval.get("request_digest")
    if ns.expect is not None and ns.expect != digest:
        raise ValueError("the expected deferral differs from the current evidence or destination")
    if not isinstance(offer, DecisionProposal):
        commit = decision_publication_commit(root, full_sha(root, ref), entry)
        print(f"Recorded {entry['id']} | {ref} @ {commit} | deferral already applied")
        return 0
    if input(f"Apply as {who}? [y/N, Enter cancels] ").strip().lower() not in ("accept", "y", "yes"):
        print("Aborted (nothing written).")
        return 0

    def write(project):
        if why := _not_a_person(root, ns.command):
            raise ValueError(why)
        if recorder(root) != who:
            raise ValueError("caller identity changed during confirmation")
        proposal = _proposal(root, ns, project, ref, who)
        current = proposal.entry if isinstance(proposal, DecisionProposal) else proposal
        if current.get("approval", {}).get("request_digest") != digest:
            raise ValueError("deferral evidence or follow-ups changed; inspect the new offer")
        return proposal

    landed = commit_ledger_entry(root, ref, write, lambda e: f"roadmap: publish deferral {e['id']}")
    if landed.error:
        raise ValueError(landed.error)
    ids = sorted({finding["followup_id"] for finding in approval["effect"]["findings"]})
    print(f"Recorded {landed.entry['id']} | {landed.where} @ {landed.commit} | findings deferred to {', '.join(ids)}")
    return 0


DEFER_EFFECT = "the follow-up leaf owns the findings; the gate stops counting those blocks at their commit"
KEEP_EFFECT = "the findings stay must-fix in this leaf"


def _record(root: Path, node_id: str, rca: Any, ids: dict,
            approver: str, approval: dict) -> dict:
    """Record the approved findings and their exact follow-up identities in the staged ledger."""
    items = rca.data["deferred_findings"]
    answer = f"Deferred by {approver} from {rca.path.name}: " + "; ".join(
        f"{answer_item({**x, 'commit': full_sha(root, x['commit']) or x['commit']})} -> "
        f"{ids[_norm(x['follow_up_title'])]}" for x in items)
    entry = add_entry(
        root, node_id=node_id, kind="decision",
        summary=(f"Defer {len(items)} review finding(s) of {node_id} to "
                 f"{', '.join(sorted(set(ids.values())))}"),
        why_now=(f"{rca.path.name} recommends defer_findings: "
                 f"{rca.data['recommended_action']['instructions']}"),
        options=[{"label": "defer", "effect": DEFER_EFFECT},
                 {"label": "keep fixing", "effect": KEEP_EFFECT}],
        recommendation="defer",
        recommendation_reason="the findings name input classes no earlier round named",
        default_if_unanswered="keep fixing")
    close_entry(root, entry["id"], answer, decided_by="operator", channel="terminal")
    path = decisions_path(root)
    doc = read_decisions(path)
    closed = decision_by_id(doc["entries"], entry["id"])
    closed["approval"] = approval
    write_decisions(path, doc)
    return closed


def add_parser(rsub: Any, *, name: str = "defer") -> None:
    about = "Human-only: apply an RCA's defer_findings record (publish the decision and follow-ups on integration)"
    sp = rsub.add_parser(name, **({"help": about} if name != "defer" else {}))
    sp.add_argument("node_id")
    sp.add_argument("--rca", required=True, help="The RCA-<round>.md record to apply")
    sp.add_argument("--expect", help="Require the displayed deferral request digest")
    add_repo_root_arg(sp)
    sp.set_defaults(func=cmd_review_defer, command="review defer" if name == "defer" else "decisions accept-deferral")
