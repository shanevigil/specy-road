"""Confirm a qualified RCA and publish its decision and follow-ups on integration."""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

import yaml

from specy_road.roadmap_crud_ops import append_node_to_chunk
from specy_road.bundled_scripts.roadmap_crud_prepare import next_sibling_order
from specy_road.roadmap_layout import next_child_id
from specy_road.roadmap_load import load_roadmap
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.roadmap_chunk_utils import discover_manifest_path
from specy_road.operator_decision import build_approval, canonical_digest, committed_claim
from specy_road.orchestration.records.decision_publication import (
    DecisionProposal, commit_ledger_entry, integration_destination, preview_ledger_entry, recorder,
)
from specy_road.orchestration.records.decisions import (
    add_entry, close_entry, decision_by_id, decisions_path, read_decisions, write_decisions,
)
from specy_road.milestone_lock import assert_pm_nodes_not_milestone_locked
from specy_road.review_caller import direct_person_refusal
from specy_road.review_defer_rules import (
    answer_item, deferral_evidence, deferral_material, deferral_provenance, deferral_receipt, effect_finding,
    follow_up_groups, qualify_deferral,
)
from specy_road.review_files import reviews_dir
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


def _follow_ups(project: Path, leaf: dict, groups: dict, seed: str) -> tuple[dict, set[Path]]:
    """Reuse exact siblings, or allocate the same proposed keys when the person confirms."""
    nodes = load_roadmap(project)["nodes"]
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
                "type": "task", "title": title, "acceptance": acceptance, "status": "Not Started",
                "sibling_order": next_sibling_order(project, parent, None)}
        if parent:
            node["parent_id"] = parent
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


def _not_a_person(root: Path) -> str | None:
    """Why this run is not a person at their own interactive terminal, else ``None``."""
    if not sys.stdin.isatty():
        return ("review defer is human-only: run it yourself in an interactive terminal. An "
                "agent or unattended run may not apply a deferral, and there is no --yes.")
    why = direct_person_refusal(root)
    return f"review defer is human-only: {why}; nothing was written" if why else None


def cmd_review_defer(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    if why := _not_a_person(root):
        return _fail(why)
    try:
        return _confirm(root, ns)
    except (ValueError, OSError, EOFError, yaml.YAMLError) as exc:
        return _fail(str(exc) or "no confirmation received")


def _proposal(root: Path, ns, project: Path, ref: str, who: str, *, display: bool = False):
    """Rebuild this exact offer in a detached checkout of the checked destination."""
    from specy_road.cli import run

    rca, why = applicable_record(root, ns.node_id, ns.rca)
    if why:
        raise ValueError(why)
    oid = full_sha(project, "HEAD")
    leaf, claim, registration = committed_claim(project, oid, {"id": ns.node_id})
    items = rca.data["deferred_findings"]
    covers = int(rca.data["trigger"]["round"])
    ev = deferral_evidence(root, ns.node_id, rca.path.name, covers)
    if prior := deferral_receipt(root, ns.node_id, rca, ev, ref, oid):
        return prior
    provenance = deferral_provenance(ev, rca)
    if display:
        print(f"{rca.path.name} by {rca.data['model']} covers round {covers}.")
        for index, rnd in enumerate(ev.rounds[:covers], 1):
            for record in rnd.records:
                print(f"Round {index}, {record.data['model']} @ {rnd.commit}: "
                      f"{record.data['verdict']}, criteria {record.data.get('acceptance')}, "
                      f"findings {record.data.get('findings')}")
        for other in ev.rcas:
            if other.data["trigger"]["round"] < covers:
                dispositions = (other.data.get("criterion_rewrite") or {}).get("finding_disposition") or []
                classes = [x.get("input_class") for x in (other.data.get("deferred_findings") or []) + dispositions]
                print(f"Earlier input classes in {other.path.name}: {classes}")
    groups = follow_up_groups(items)
    evidence_key = canonical_digest(provenance)
    followups, files = _follow_ups(project, leaf, groups, evidence_key)
    effect = {"rca_digest": provenance[0]["byte_digest"], "round": covers, "author": rca.data["model"],
              "findings": [effect_finding(root, x, followups[_norm(x["follow_up_title"])]) for x in items]}
    material = deferral_material(project, oid, leaf, rca, ev)
    approval = build_approval(action="defer-findings", node_key=leaf["node_key"], claim_branch=claim.get("branch"),
                              registration_commit=registration, source_ref=ref, observed_oid=oid,
                              item_key=f"{rca.path.name}:{evidence_key}", material=material, effect=effect,
                              recorder=who, quote="defer", locator=rca.path.name, provenance=provenance)
    ids = {title: n["id"] for title, n in followups.items()}
    entry = _record(project, ns.node_id, rca, ids, who, approval)
    for args in (["export"], ["digest"], ["validate"], ["export", "--check"]):
        if run([*args, "--repo-root", str(project)]):
            raise ValueError(f"follow-up {' '.join(args)} failed; nothing published")
    return DecisionProposal(entry, files | {project / rel for rel in GENERATED_COMMITTED})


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
        print(f"[ok] already applied as {entry['id']} on {ref}")
        return 0
    print(f"{entry['why_now']}\n{entry['answer']}\nDestination: {ref}\nRequest: {digest}")
    item = approval["request"]["items"][0]
    print(yaml.safe_dump({"qualified_rounds": item["material"]["qualified_rounds"],
                          "followups": item["material"]["followups"], "evidence": approval["provenance"]}))
    if input(f"Apply as {who}? [y/N] ").strip().lower() not in ("accept", "y", "yes"):
        print("Aborted (nothing written).")
        return 0

    def write(project):
        if why := _not_a_person(root):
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
    print(f"[ok] added {', '.join(ids)}; decision {landed.entry['id']} closed on {landed.where} @ {landed.commit}")
    return 0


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
        options=[{"label": "defer", "effect": "the follow-up leaf owns the findings; the gate "
                  "stops counting those blocks at their commit"},
                 {"label": "keep fixing", "effect": "the findings stay must-fix in this leaf"}],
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


def add_parser(rsub: Any) -> None:
    sp = rsub.add_parser("defer", help="Human-only: apply an RCA's defer_findings record "
                                       "(publish the decision and follow-ups on integration)")
    sp.add_argument("node_id")
    sp.add_argument("--rca", required=True, help="The RCA-<round>.md record to apply")
    sp.add_argument("--expect", help="Require the displayed deferral request digest")
    add_repo_root_arg(sp)
    sp.set_defaults(func=cmd_review_defer)
