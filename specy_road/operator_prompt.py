"""Offer and publish a claim-scoped review policy decision."""

from __future__ import annotations

import contextlib
import copy
import json
import shlex
from dataclasses import dataclass, replace
from pathlib import Path

from specy_road.git_subprocess import git_text
from specy_road.operator_decision import (
    build_approval, canonical_digest, committed_claim, committed_root_commit, committed_yaml,
    criterion_material, integration, newest_registration_commit,
)
from specy_road.orchestration.records.decision_publication import (
    commit_ledger_entry, integration_destination, recorder, role_refusal,
)
from specy_road.orchestration.records.decisions import (
    committed_decisions, decision_publication_commit, decisions_path, next_decision_id,
    read_decisions, write_decisions,
)
from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate, reviewer_reasons
from specy_road.review_override import blocks_to_settle, settle_lines
from specy_road.review_lock import FILING_WAIT, review_run_lock
from specy_road.review_policy_pin import (
    _asked_because, _pin_state, accepted_policy_effect, policy_changes, policy_source,
    raw_policy_digest, read_acceptance,
)
from specy_road.review_target import ReviewTargetError, default_ref, full_sha, reviewed_commit


@dataclass
class PolicyRow:
    """A differing pin, its grouped explanation and whether the gate already accepts it."""

    approval: dict
    lines: list[str]
    applied: bool

    @property
    def item(self):
        return self.approval["request"]["items"][0]


@dataclass
class PolicyOffer:
    approvals: list[dict]
    request: dict
    digest: str
    groups: dict
    receipt: dict | None = None


def _policy_item(root, ref, oid, node, branch, target, registration, scope):
    state = _pin_state(root, node, target, source=ref, oid=oid)
    if state is None:
        return None
    _, old, pinned, new, lines = state
    if invalid := read_acceptance(root, node["id"])[1]:
        raise ValueError(invalid)
    base = git_text(["merge-base", target, oid], root)
    candidate = reviewed_commit(root, target, base, node["codename"])
    gate = evaluate_gate(root, node, candidate, branch=branch, integration_oid=oid)
    eligible = sorted(f"{entry['id']} ({entry.get('family') or entry['id']})"
                      for entry, why in reviewer_reasons(root, node, gate, branch) if not why)
    counted = ", ".join(sorted(f"{r.model} ({r.family})" for r in gate.approvals)) or "none"
    remaining = replace(gate, policy_pin=None)
    changes = policy_changes(root, pinned, oid)
    material = {"node": node["id"], "title": node["title"], "project": committed_root_commit(root, oid),
                "contract": list(node.get("acceptance") or []), "changes": changes,
                "eligibility": eligible,
                "consequences": [scope, "Effect on review strength not determined.",
                                 f"Resulting count: {gate.approval_count}/{gate.required} approvals.",
                                 f"Counted reviewers: {counted}.",
                                 f"Resulting review gate: {'met' if remaining.passed else 'pending'}.",
                                 f"Reviewed candidate: {candidate}.",
                                 *settle_lines(root, gate, blocks_to_settle(root, gate, candidate))]}
    effect = {"policy_source": pinned, "old_digest": old, "new_digest": new}
    approval = build_approval(action="policy-acceptance", node_key=node["node_key"], claim_branch=branch,
                              registration_commit=registration, source_ref=ref, observed_oid=oid,
                              item_key=node["node_key"], material=material, effect=effect,
                              recorder=recorder(root), quote="accept", locator="interactive terminal")
    return PolicyRow(approval, lines, gate.policy_pin is None)


def _policy_target(root, target, claim, nid, ref, *, quoted_override):
    """Resolve a readable policy candidate and authenticate a quoted ref override."""
    tip = full_sha(root, target)
    if not tip or not claim.get("branch"):
        raise ValueError(f"no readable claimed branch for {nid}")
    if quoted_override:
        registered = default_ref(root, claim, integration(ref)[0] or "origin")
        if tip != full_sha(root, registered):
            raise ValueError(f"{nid}: --ref differs from the current claimed branch")
    return tip


def _scan(root, ref, oid, ids, override, *, quoted=False):
    claims = committed_yaml(root, oid, "roadmap/registry.yaml").get("entries") or []
    selected = sorted(set(ids) if ids else {c["node_id"] for c in claims})
    rows, skips, groups = [], [], {}
    scope = ("Selected IDs: " if ids else "All open claims: ") + " ".join(selected)
    selected_claims = []
    for nid in selected:
        node, claim, registration = committed_claim(root, oid, {"id": nid})
        if not claim or sum(c.get("node_id") == nid for c in claims) != 1:
            raise ValueError(f"{nid} has no unique active claim")
        selected_claims.append((node, claim, registration))
    scope += " @ " + canonical_digest([(node["node_key"], claim.get("branch"), registration)
                                      for node, claim, registration in selected_claims])
    for node, claim, registration in selected_claims:
        nid = node["id"]
        try:
            target = override or default_ref(root, claim, integration(ref)[0] or "origin")
        except ReviewTargetError as exc:
            if ids or " is neither a local branch nor " not in str(exc):
                raise
            skips.append({"item_key": node["node_key"], "reason": f"skipped {nid}: {exc}"})
            continue
        tip = _policy_target(root, target, claim, nid, ref, quoted_override=quoted and override)
        if newest_registration_commit(root, node["codename"], tip) != registration:
            reason = f"{nid} registration differs from the active registration on {ref}"
            if ids:
                raise ValueError(reason)
            skips.append({"item_key": node["node_key"], "reason": reason})
            continue
        item = _policy_item(root, ref, oid, node, claim["branch"], tip, registration, scope)
        if item:
            rows.append(item)
    return _offer(root, oid, rows, skips, committed_decisions(root, oid)["entries"], quoted)


def _offer(root, oid, rows, skips, entries, quoted):
    """Build a pending request, or recover the original receipt of a completed request."""
    ordered = sorted(rows, key=lambda row: row.approval["item_key"])
    # A replay can include leaves that already had authority from a different batch.
    prior_requests = [e for e in entries if e.get("approval", {}).get("action") == "policy-acceptance"
                      and "request" in e["approval"]]
    if ordered and all(row.applied for row in ordered):
        for entry in reversed(prior_requests):
            previous = entry["approval"]["request"]
            member_keys = {item["item_key"] for item in previous["items"]}
            members = [row for row in ordered if row.approval["item_key"] in member_keys]
            completed = [row for row in ordered if row not in members]
            replay = _request(members, completed, skips)
            if _policy_replay_matches(root, oid, entries, entry, replay, quoted):
                return PolicyOffer([], previous, entry["approval"]["request_digest"], {}, entry)
    pending = [row for row in ordered if not row.applied]
    request = _request(pending, [row for row in ordered if row.applied], skips)
    digest = canonical_digest(request)
    approvals, groups = [], {}
    for row in pending:
        groups.setdefault(tuple(row.lines), []).append(row.item["material"]["node"])
        approval = dict(row.approval, request_digest=digest)
        approval.pop("request")
        approvals.append(approval)
    if approvals:
        approvals[0]["request"] = request
    return PolicyOffer(approvals, request, digest, groups)


def _policy_replay_matches(root, oid, entries, entry, replay, quoted):
    """Verify replay against the original canonical request."""
    previous = entry["approval"]["request"]
    digest = entry["approval"]["request_digest"]
    members = [e for e in entries if e.get("approval", {}).get("request_digest") == digest]
    if len(replay["items"]) != len(members):
        return False
    replay = copy.deepcopy(replay)
    for current, original, member in zip(replay["items"], previous["items"], members, strict=True):
        approval = member["approval"]
        if (not decision_publication_commit(root, oid, member)
                or accepted_policy_effect(root, approval, original["material"]) != current["effect"]):
            return False
        # Only replay substitutes historical values. Publication rechecks the whole live offer.
        if original["effect"] != current["effect"]:
            current["material"]["changes"] = policy_changes(
                root, original["effect"]["policy_source"], approval["observed_oid"], historical=True)
            current["effect"] = original["effect"]
        if raw_policy_digest(root, approval["observed_oid"])[0] != raw_policy_digest(root, oid)[0]:
            current["material"]["eligibility"] = original["material"]["eligibility"]
    # Older terminal receipts bound the first five consequences, before candidate and findings.
    if (not quoted and entry["channel"] == "terminal"
            and all(len(item["material"]["consequences"]) == 5 for item in previous["items"])):
        for item in replay["items"]:
            del item["material"]["consequences"][5:]
    return replay == previous


def _request(pending, completed, skips):
    accepted = [{"item_key": row.approval["item_key"],
                 "reason": f"{row.item['material']['node']} already accepted for this claim"}
                for row in completed]
    return {"version": 1, "items": [row.item for row in pending],
            "skips": sorted(skips + accepted, key=lambda skip: skip["item_key"])}


def _display(root, offer, ids, override):
    for skip in offer.request["skips"]:
        reason = skip["reason"]
        if not reason.startswith("skipped "):
            print(f"{skip['item_key']}: {reason}")
            continue
        print(reason.partition("; run git fetch")[0] + ".")
        nid = reason.split()[1].rstrip(":")
        print(f"  run `git fetch`, or `specy-road decisions accept-policy {nid}` in a clone that has the branch")
    if offer.approvals:
        print(_asked_because())
    for lines, names in sorted(offer.groups.items(), key=lambda pair: min(pair[1])):
        print(", ".join(names) + ":")
        print(*lines, sep="\n")
    group = _policy_card(root, offer, ids, override)
    print(*group["lines"], sep="\n")


def _policy_card(root, offer, ids, override):
    """Render the canonical items and the exact command that confirms this selection."""
    lines = []
    for item in offer.request["items"]:
        material, effect = item["material"], item["effect"]
        strength, count, reviewers, gate, *outstanding = material["consequences"][1:]
        lines.extend([f"{material['node']} {material['title']}",
                      f"Context: {item['claim_branch']} @ {item['registration_commit']}. {reviewers}",
                      f"Sources: pinned policy {effect['policy_source']}; "
                      f"{effect['old_digest']} -> {effect['new_digest']}"])
        for change in material["changes"]:
            subject = git_text(["show", "-s", "--format=%s", change["commit"]], root)
            body = git_text(["show", "-s", "--format=%b", change["commit"]], root)
            values = [json.dumps(change[k], sort_keys=True, ensure_ascii=False) for k in ("old", "new")]
            lines.append(f"What changed: {change['key'].replace(' ', '.', 1)}: {values[0]} -> {values[1]}")
            lines.append(f"Reason: integration commit {change['commit']} — {subject}. "
                         f"{body or 'Reason not recorded.'}")
        lines.extend(["Eligible reviewers: " + (", ".join(material["eligibility"]) or "none"),
                      f"Effect: use the displayed policy for this claim. {strength}",
                      count.replace(" approvals.", " passing reviews."), gate, *outstanding,
                      "Alternative: leave the pin in place. Press Enter to cancel."])
    lines.append(f"Request digest: {offer.digest}")
    command = ["specy-road", "decisions", "accept-policy", *(sorted(set(ids)) or ["--all-open"])]
    if override:
        command += ["--ref", override]
    command.extend(["--repo-root", str(root.resolve()), "--expect", offer.digest])
    if offer.approvals:
        lines.append(shlex.join(command))
    return {"request": offer.request, "request_digest": offer.digest, "lines": lines, "argv": command}


def policy_status(root: Path, ids: list[str]) -> list[dict]:
    """Reconstruct pending, scoped policy cards without fetching or prompting."""
    if not ids:
        return []
    ref, error = policy_source(root)
    if error:
        raise ValueError(error)
    if not ref:
        return []
    oid = full_sha(root, ref)
    offer = _scan(root, ref, oid, ids, None)
    if not offer.approvals:
        return []
    pending = [item["material"]["node"] for item in offer.request["items"]]
    if set(ids) != set(pending):
        offer = _scan(root, ref, oid, pending, None)
    return [_policy_card(root, offer, pending, None)]


def _append_batch(project, root, approvals, quote, session):
    from specy_road.review_caller import observed_session

    channel = "terminal" if quote is None else "coordinator-transcription"
    path = decisions_path(project)
    doc = read_decisions(path)
    reserved = read_decisions(decisions_path(root, local=True))["entries"]
    batch = []
    for approval, item in zip(approvals, approvals[0]["request"]["items"], strict=True):
        nid = item["material"]["node"]
        if quote is not None:
            approval.update(quote=quote, locator=session, **observed_session())
        at = approval["recorded_utc"]
        entry = {"id": next_decision_id({"entries": doc["entries"] + reserved}), "node": nid,
                 "kind": "decision", "summary": f"Accept changed review policy for {nid}",
                 "why_now": "Review policy changed after claim.", "options": [
                     {"label": "accept", "effect": "Use the displayed policy for this claim."}],
                 "recommendation": "accept", "recommendation_reason": f"Confirmed via {channel}.",
                 "default_if_unanswered": "Keep the claim pinned.", "asked": at[:10], "closed": at,
                 "status": "closed", "answer": approval["quote"], "channel": channel,
                 "decided_by": "operator", "approval": approval}
        doc["entries"].append(entry)
        batch.append(entry)
    write_decisions(path, doc)
    return batch[0]


def _receipt(root, oid, entry, ref):
    entries = committed_decisions(root, oid)["entries"]
    digest = entry["approval"]["request_digest"]
    names = [e["id"] for e in entries if e.get("approval", {}).get("request_digest") == digest]
    commit = decision_publication_commit(root, oid, entry)
    print(f"Recorded {', '.join(names)} | {ref} @ {commit} | request {digest}")


def accept_policy(root: Path, ids: list[str], override: str | None, expect: str | None,
                  quote: str | None = None, session: str | None = None) -> int:
    """Confirm the displayed batch, then rederive it under lock on each publication attempt."""
    if quote is not None and not (quote.strip() and (session or "").strip() and expect):
        raise ValueError("quoted policy acceptance requires nonempty --quote, --session and the displayed --expect")
    ref = integration_destination(root, coordinator=quote is not None)
    oid = full_sha(root, ref)
    offer = _scan(root, ref, oid, ids, override, quoted=quote is not None)
    digest = offer.digest
    if offer.receipt and (expect is None or expect == digest):
        _receipt(root, oid, offer.receipt, ref)
        return 0
    _display(root, offer, ids, override)
    if expect is not None and digest != expect:
        raise ValueError("the request digest differs; inspect the current offer")
    if not offer.approvals:
        if any(skip["reason"].startswith("skipped ") for skip in offer.request["skips"]):
            return 1
        print("no open claim has a review policy that differs from its pin; nothing to accept")
        return 0
    if quote is not None:
        return _publish_offer(root, ref, offer, ids, override, quote, session)
    try:
        answer = input("Type accept to confirm the displayed policy changes: ")
    except EOFError:
        answer = ""
    if answer.strip() != "accept":
        raise ValueError("not accepted")

    return _publish_offer(root, ref, offer, ids, override)


def _publish_offer(root, ref, offer, ids, override, quote=None, session=None):
    """Hold all member locks while the integration publisher revalidates and commits."""
    def write(project):
        if quote is not None and (why := role_refusal()):
            raise ValueError(why)
        if recorder(root) != offer.approvals[0]["recorder"]:
            raise ValueError("recorder identity changed during confirmation")
        tip = full_sha(project, "HEAD")
        fresh = _scan(root, ref, tip, ids, override, quoted=quote is not None)
        if fresh.digest != offer.digest:
            _display(root, fresh, ids, override)
            raise ValueError("the policy offer changed; inspect the replacement offer")
        if fresh.receipt:
            return fresh.receipt
        return _append_batch(project, root, fresh.approvals, quote, session)

    with contextlib.ExitStack() as stack:
        for item in offer.request["items"]:
            stack.enter_context(review_run_lock(reviews_dir(root, item["material"]["node"]), wait=FILING_WAIT))
        landed = commit_ledger_entry(root, ref, write, lambda e: f"Accept review policy for {len(offer.approvals)} claims")
    if landed.error:
        raise ValueError(landed.error)
    _receipt(root, landed.commit, landed.entry, ref)
    return 0

def criterion_card(root, target, material, proposed, digest, ref):
    """Present the question with the same prefilled answer and digest as its retry."""
    entry_id, criterion = target["id"], target["criterion"]
    lines = [f"Context: {target['node']} {criterion}: {material['criterion_text']}",
             f"Sources: {entry_id} in {ref or 'local ledger'} — {target['summary']}",
             f"What changed: closing {entry_id} records your choice for {criterion}.",
             f"Reason: {target['why_now']}"]
    lines.extend(f"Option: {option['label']} — {option['effect']}" for option in target["options"])
    lines.extend([f"Recommendation: {target['recommendation']} — {target['recommendation_reason']}",
                  f"Effect: your answer resolves {criterion}. Alternative: leave {entry_id} open "
                  f"({target['default_if_unanswered']}). Press Enter to cancel."])
    command = ["specy-road", "decisions", "close", entry_id, "--repo-root", str(root.resolve())]
    if proposed is not None:
        command.extend(["--answer", proposed])
    if digest:
        command.extend(["--expect", digest])
    return {"request_digest": digest, "lines": [*lines, shlex.join(command)], "argv": command}


def criterion_status(root, selected, ref, oid):
    """Reconstruct open shared criterion offers from their immutable integration entries."""
    groups = []
    for entry in committed_decisions(root, oid)["entries"]:
        if entry["status"] != "open" or not entry.get("criterion"):
            continue
        if selected is not None and entry["node"] not in selected:
            continue
        material = criterion_material(root, entry, oid)
        approval = build_approval(action="criterion-answer", node_key=material["node_key"],
                                  claim_branch=material.pop("claim_branch"),
                                  registration_commit=material.pop("registration_commit"),
                                  source_ref=ref, observed_oid=oid, item_key=entry["id"], material=material,
                                  effect={"criterion": entry["criterion"]},
                                  recorder="", quote="", locator="terminal")
        card = criterion_card(root, entry, material, None, approval["request_digest"], ref)
        groups.append({**card, "request": approval["request"]})
    return groups


def quoted_receipts(root: Path, node_id: str) -> list[dict]:
    """Read transcribed decisions and their complete offers from the integration ledger."""
    ref, _ = policy_source(root)
    oid = full_sha(root, ref) if ref else None
    if not oid:
        return []
    entries = committed_decisions(root, oid)["entries"]
    approvals = [entry["approval"] for entry in entries if "approval" in entry]
    requests = {a["request_digest"]: a["request"] for a in approvals if "request" in a}
    return [{"id": entry["id"], "channel": entry["channel"], **entry["approval"],
             "request": requests[entry["approval"]["request_digest"]],
             "publication": decision_publication_commit(root, oid, entry),
             "attestation": "recorder-attested; independent message unavailable"}
            for entry in entries if entry.get("channel") == "coordinator-transcription"
            and entry["node"] == node_id]


def compatible_groups(members):
    """Collect the canonical members for one effect, disposition and input requirement."""
    groups = {}
    for member in sorted(members, key=lambda m: m[0]["item_key"]):
        approval = member[0]
        item = approval["request"]["items"][0]
        key = approval["action"], item["effect"]["disposition"], item["material"].get("words_required", False)
        groups.setdefault(key, []).append(member)
    return list(groups.values())


def _milestone_descendants(root: Path, nodes: list[dict], nid: str, tip: str) -> list[dict]:
    """Bind the landed leaves and their committed tiers, and reject a nested hold."""
    from specy_road.milestone_review_hold import milestone_review_hold
    from specy_road.review_override import _sheet_text, sheet_tier
    from specy_road.review_target import leaf_descendants

    leaves = leaf_descendants(nodes, nid)
    unfinished = [n["id"] for n in leaves if n.get("status") != "Complete"]
    if not leaves or unfinished:
        raise ValueError(f"{nid}: unfinished leaves at {tip}: {', '.join(unfinished) or 'no descendants'}")
    from specy_road.roadmap_index import RoadmapIndex

    by_id = RoadmapIndex(nodes).by_id
    interior = set()
    for leaf in leaves:
        parent = leaf.get("parent_id")
        while parent and parent != nid and parent not in interior:
            interior.add(parent)
            parent = by_id[parent].get("parent_id")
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
    from specy_road.orchestration_config import has_agent_reviewers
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


def implementation_member(root, node, milestone, ref, tip, disposition, *, replay=None, locked=False):
    """Build the evidence at the authoritative commit for one open target."""
    from specy_road.review_override import leaf_member

    if milestone:
        return milestone_member(root, node, ref, tip, disposition, locked=locked)
    return leaf_member(root, node["id"], ref, tip, disposition, replay)


def implementation_receipts(root, tip, node_id):
    """Audit the receipt independently of local evidence and availability of the registered checkout."""
    from specy_road.operator_decision import request_item
    from specy_road.review_target import receipt_authority

    entries = committed_decisions(root, tip)["entries"]
    receipts = []
    for entry in entries:
        approval = entry.get("approval", {})
        if entry.get("node") != node_id or approval.get("action") not in (
                "leaf-outcome", "leaf-signoff", "milestone-outcome"):
            continue
        first = next(e["approval"] for e in entries if e.get("approval", {}).get("request_digest")
                     == approval["request_digest"] and "request" in e["approval"])
        receipts.append({"id": entry["id"], "channel": entry["channel"], "decided_by": entry["decided_by"],
                         **approval, "request": first["request"], "offer": request_item(entries, approval),
                         "publication": decision_publication_commit(root, tip, entry),
                         "authority": receipt_authority(entry)})
    if receipts:
        _receipt_status(root, tip, node_id, receipts)
    return receipts


def _receipt_status(root, tip, nid, receipts):
    """Report current authored closure or stamp proof separately from the published authority."""
    from specy_road.operator_decision import implementation_targets, selected_target
    from specy_road.review_target import current_stamp

    nodes, parents = implementation_targets(root, tip)
    node, milestone = selected_target(nodes, parents, nid)
    for receipt in receipts:
        if milestone or node.get("status") == "Complete":
            receipt["closure_status"] = node.get("status")
        else:
            branch = receipt["claim_branch"]
            ref = policy_source(root)[0]
            try:
                branch = default_ref(root, {"branch": branch}, integration(ref)[0] or "origin")
            except ReviewTargetError:
                receipt["stamp_status"] = "checkout unavailable"
                continue
            stamped = current_stamp(root, node, branch, receipt["effect"]["candidate"])
            receipt["stamp_status"] = "already stamped" if stamped else "pending"


@dataclass
class ApprovalSelection:
    members: list
    recovered: dict
    done: list[str]
    errors: list[str]


def _select_item(root, ns, ref, tip, target, enabled, result, member=None):
    from specy_road.review_override import require_outstanding_offers
    from specy_road.review_target import current_stamp

    node, milestone = target
    nid = node["id"]
    if node.get("status") == "Complete":
        receipts = implementation_receipts(root, tip, nid)
        matching = [r for r in receipts if r["node_key"] == node.get("node_key") and r["publication"]
                    and (not ns.expect or r["request_digest"] == ns.expect)]
        info = f", {matching[-1]['authority']} @ {matching[-1]['publication']}" if matching else ""
        result.done.append(f"{nid}: authored Complete{info}")
        return
    if not milestone and not enabled:
        result.done.append(f"{nid}: review not required")
        return
    if member is None:
        member = implementation_member(root, node, milestone, ref, tip, ns.decision)
    if not milestone:
        receipt = applicable_leaf_receipt(root, tip, node, member[2], ns.expect)
        if receipt:
            result.recovered.setdefault(receipt, []).append(nid)
            return
        branch = member[0]["claim_branch"]
        if member[2].passed and current_stamp(root, node, branch, member[2].commit):
            from specy_road.review_target import AGENT_GATE_AUTHORITY
            authority = f"; {AGENT_GATE_AUTHORITY}" if member[2].approvals and member[2].passed else ""
            result.done.append(f"{nid}: already stamped{authority}")
            return
    require_outstanding_offers([member])
    result.members.append(member)


def _identified(identifier, exc) -> str:
    """The error naming the selected item once, whether or not its raiser already did."""
    prefix, text = f"{identifier}: ", str(exc)
    return text if text.startswith(prefix) else prefix + text


def _selection(root, ns, ref, tip):
    from specy_road.operator_decision import implementation_targets, selected_target
    from specy_road.errors import SpecyError

    nodes, parents = implementation_targets(root, tip)
    enabled = committed_yaml(root, tip, "roadmap/git-workflow.yaml").get("require_implementation_review_before_finish")
    result = ApprovalSelection([], {}, [], [])
    ids = set()
    for identifier in ns.node_ids:
        try:
            target = selected_target(nodes, parents, identifier)
            nid = target[0]["id"]
            if nid in ids:
                raise SpecyError(f"duplicate selection: {identifier} selects {nid} again", 2)
            ids.add(nid)
            _select_item(root, ns, ref, tip, target, enabled, result)
        except (ReviewTargetError, ValueError, OSError) as exc:
            result.errors.append(_identified(identifier, exc))
    return result, ids


def _exact_selection(root, tip, digest, ids, result, groups):
    """Bind a replay to every original member, including completed milestones."""
    if result.errors:
        return False
    entries = committed_decisions(root, tip)["entries"]
    prior = next((a["request"] for e in entries if (a := e.get("approval", {})).get("request_digest") == digest
                  and "request" in a), None)
    if prior:
        return not groups and {i["material"]["node"] for i in prior["items"]} == ids
    return len(groups) == 1 and not result.done and not result.recovered


def approve_selection(root, ns, confirm, stamp):
    """Account for every selected ID before and after prompting for independent groups."""
    import sys
    from specy_road.errors import SpecyError
    from specy_road.roadmap_chunk_utils import discover_manifest_path

    try:
        discover_manifest_path(root)
    except FileNotFoundError as exc:
        raise ValueError(str(exc)) from exc
    try:
        ref = integration_destination(root)
    except ValueError as exc:
        raise ValueError(f"{', '.join(ns.node_ids)}: {exc}") from exc
    tip = full_sha(root, ref)
    result, ids = _selection(root, ns, ref, tip)
    groups = compatible_groups(result.members)
    for error in result.errors:
        print(error, file=sys.stderr)
    for line in result.done:
        print(line)
    if ns.expect and not _exact_selection(root, tip, ns.expect, ids, result, groups):
        print(f"{', '.join(ns.node_ids)}: the request digest differs; inspect review status", file=sys.stderr)
        return 1
    failed = bool(result.errors)
    for oid, selected in result.recovered.items():
        try:
            stamp(root, oid, selected)
        except SpecyError as exc:
            print(exc, file=sys.stderr)
            failed = True
    prompting_failed = confirm_selection_groups(root, ns, groups, confirm)
    return int(failed or prompting_failed)


def confirm_selection_groups(root, ns, groups, confirm):
    """Continue after a group refusal, recording which offers were unseen at EOF."""
    import sys
    from specy_road.errors import SpecyError
    from specy_road.review_lock import ReviewRunBusy

    failed = False
    eof = False
    for group in groups:
        ids = [member[2].node_id for member in group]
        if eof:
            print(f"{', '.join(ids)}: not confirmed")
            failed = True
            continue
        subset = copy.copy(ns)
        subset.node_ids = ids
        try:
            if confirm(root, subset, group):
                print(f"{', '.join(ids)}: refused", file=sys.stderr)
                failed = True
        except EOFError:
            print(f"{', '.join(ids)}: cancelled")
            eof = True
        except (ReviewTargetError, ValueError, SpecyError, ReviewRunBusy) as exc:
            print(f"{', '.join(ids)}: {exc}", file=sys.stderr)
            failed = True
    return int(failed)


def applicable_leaf_receipt(root, tip, node, gate, expected):
    """Recover the published authority for the current claim and independently passing gate."""
    from specy_road.review_override import outcome_applies

    entries = committed_decisions(root, tip)["entries"]
    for entry in reversed(entries):
        approval = entry.get("approval", {})
        if entry.get("node") != node["id"] or approval.get("action") not in ("leaf-outcome", "leaf-signoff"):
            continue
        if expected and approval["request_digest"] != expected:
            continue
        if not gate.passed or (gate.accepted and approval["action"] == "leaf-signoff"):
            continue
        if gate.accepted and not any(row["id"] == entry["id"] for row in gate.settlements):
            continue
        if outcome_applies(root, entry, entries, node, gate, tip):
            return decision_publication_commit(root, tip, entry)
    return None


def publish_implementation_group(root, ns, ref, expected, channel, who):
    """Reconstruct all selected members at the publication tip while the caller holds their locks."""

    from specy_road.operator_decision import implementation_targets, selected_target
    from specy_road.review_caller import direct_person_refusal
    from specy_road.review_override import outcome_group, outcome_receipt

    def write(project):
        tip = full_sha(project, "HEAD")

        why = direct_person_refusal(root) if channel == "terminal" else role_refusal()
        if why or recorder(root) != who:
            raise ValueError(why or "recorder identity changed during confirmation")
        nodes, parents = implementation_targets(root, tip)
        targets = [selected_target(nodes, parents, nid) for nid in ns.node_ids]
        members = [implementation_member(root, *target, ref, tip, ns.decision, replay=expected, locked=True)
                   for target in targets]
        group = outcome_group(root, members, ns.decision)
        if group["request_digest"] != expected:
            raise ValueError("the decision material changed; inspect the current decision offer")
        if channel == "terminal" and confirmation_accounts(root, members, display=False) != ns.accounts:
            raise ValueError("the displayed executor account changed; inspect the current decision offer")
        if prior := outcome_receipt(root, tip, group):
            return prior.entry
        if ns.cmd == "approve-implementation":
            workflow = committed_yaml(root, tip, "roadmap/git-workflow.yaml")
            selection = ApprovalSelection([], {}, [], [])
            for target, member in zip(targets, members, strict=True):
                _select_item(root, ns, ref, tip, target, workflow.get("require_implementation_review_before_finish"),
                             selection, member)
            if selection.done or selection.recovered:
                raise ValueError("the selected implementation's eligibility changed; inspect the current decision offer")
        return _append_implementation_group(project, root, ns, members, group, who, channel)

    result = commit_ledger_entry(root, ref, write, lambda e: f"Publish {e['id']} implementation decision group")
    if result.entry and not result.error:
        result.commit = decision_publication_commit(root, result.commit, result.entry)
    return result


def _append_implementation_group(project, root, ns, members, group, who, channel):
    import argparse
    from specy_road.review_target import receipt_authority
    from specy_road.review_override import _entry, _answer
    from specy_road.review_caller import observed_session

    path = decisions_path(project)
    doc = read_decisions(path)
    local = read_decisions(decisions_path(root, True))
    batch = []
    for approval, settles, _ in sorted(members, key=lambda member: member[0]["item_key"]):
        item = approval.pop("request")["items"][0]
        member_ns = argparse.Namespace(**{**vars(ns), "node_id": item["material"]["node"]})
        sha = approval["effect"]["candidate"]
        entry = _entry(project, member_ns, sha, _answer(member_ns, sha, who, settles, []), channel, root)
        entry["id"] = next_decision_id({"entries": doc["entries"] + (local.get("entries") or [])})
        approval.update(observed_session())
        approval.update(request_digest=group["request_digest"], recorder=who, quote=ns.quote, locator=ns.session)
        if provenance := getattr(ns, "accounts", {}).get(entry["node"]):
            approval["provenance"] = provenance
        entry["approval"] = approval
        if approval["action"] != "leaf-outcome":
            entry["answer"] = receipt_authority(entry) + f". Recorded by {who}: {ns.quote}"
            entry["options"][0]["effect"] = entry["answer"]
            entry["why_now"] = "The person confirmed the displayed implementation offer."
        doc["entries"].append(entry)
        batch.append(entry)
    batch[0]["approval"]["request"] = group["request"]
    write_decisions(path, doc)
    if batch[0]["approval"]["action"] == "milestone-outcome":
        from specy_road.finish_ancestor_rollup import milestone_files
        from specy_road.orchestration.records.decision_publication import DecisionProposal
        return DecisionProposal(batch[0], milestone_files(project, group["request"]["items"]))
    return batch[0]


def selected_offers(root, selected, disposition, ref, tip, *, grind_scope=False, full=False):
    """Inspect the same committed graph and gate that the publisher will recheck."""
    from specy_road.operator_decision import implementation_targets, selected_target
    from specy_road.review_override import has_outstanding_offer, as_if_decided, outcome_group
    from specy_road.review_target import current_stamp

    claims = committed_yaml(root, tip, "roadmap/registry.yaml").get("entries") or []
    ids = [claim["node_id"] for claim in claims]
    nodes, parents = implementation_targets(root, tip)
    if grind_scope:
        from specy_road.review_target import leaf_descendants

        # Planning buckets already account for unclaimed work and milestones awaiting descendants.
        scoped_parents = parents.intersection(selected)
        landed = {nid for nid in scoped_parents if all(leaf.get("status") == "Complete"
                  for leaf in leaf_descendants(nodes, nid))}
        selected = set(selected).intersection(ids) | landed
    enabled = committed_yaml(root, tip, "roadmap/git-workflow.yaml").get("require_implementation_review_before_finish")
    members, pins, errors = [], [], []
    for identifier in sorted(set(ids if selected is None else selected)):
        try:
            node, milestone = selected_target(nodes, parents, identifier)
            if node.get("status") == "Complete" or (not enabled and not milestone):
                continue
            member = implementation_member(root, node, milestone, ref, tip, disposition)
            approval, _, gate = member
            if gate.policy_pin:
                pins.append(node["id"])
            if not milestone and gate.passed and (current_stamp(root, node, approval["claim_branch"], gate.commit)
                                  or applicable_leaf_receipt(root, tip, node, gate, None)):
                continue
            if has_outstanding_offer(member):
                members.append(member)
            elif not gate.passed:
                errors.append(f"{identifier}: " + "; ".join(as_if_decided(gate).problems()))
        except (ValueError, ReviewTargetError, OSError) as exc:
            errors.append(_identified(identifier, exc))
    # Grind status and the PM GUI keep the terminal card: the whole summary and the prompt's answer.
    groups = [outcome_group(root, group, disposition, status=not grind_scope, full=full or grind_scope)
              for group in compatible_groups(members)]
    return ids, groups, errors, pins


def confirmation_accounts(root, members, *, display=True):
    """Show the selected leaf's local account in its registered checkout, and identify its bytes."""
    from specy_road import safe_write
    from specy_road.git_subprocess import run_bytes
    from specy_road.nested_repos import checked_out_in
    from specy_road.orchestration import project_root_from_worktree
    from specy_road.runtime_paths import project_prefix
    import hashlib

    result = {}
    for approval, _, _ in members:
        item = approval["request"]["items"][0]
        if item["action"] == "milestone-outcome":
            continue
        nid = item["material"]["node"]
        commit = item["effect"]["candidate"]
        base = item.get("registration_commit") or item["material"]["project"]
        diff = run_bytes(["diff", "--no-ext-diff", "--no-textconv", base, commit, "--"], root)
        if not diff.ok:
            raise ValueError(f"{nid}: cannot read the committed change: {diff.message}")
        if display:
            print(diff.out.decode("utf-8", errors="backslashreplace"))
        try:
            holder = checked_out_in(root, item["claim_branch"], unique=True)
        except ValueError:
            continue
        if holder is not None:
            project = project_root_from_worktree(holder)
            if project_prefix(project) != project_prefix(root):
                continue
            rel = f"work/implementation-summary-{nid}.md"
            path = safe_write.check(project, project / rel)
            if path.is_file():
                raw = path.read_bytes()
                committed = run_bytes(["show", f"{commit}:./{rel}"], project)
                label = (f"executor’s committed account at {commit}" if committed.ok and committed.out == raw
                         else "executor’s local account, uncommitted")
                if display:
                    print(f"{label} ({path}):\n" + raw.decode("utf-8"))
                result[nid] = [{"source_class": label, "byte_digest": hashlib.sha256(raw).hexdigest()}]
    return result


def validate_implementation_quote(group, quote):
    """Reject a decline or a reply that supplies no required settlement words."""
    words = " ".join(quote.casefold().split()).strip(" .!?")
    if words in {"", "q", "n", "no", "cancel", "decline", "i decline", "ok", "lgtm", "looks good"}:
        raise ValueError("the quote must confirm the displayed offer; clarify the person's intended decision")
    item = group["request"]["items"][0]
    if item["material"].get("words_required") and words in {"accept", "approve", "approved", "y", "yes"}:
        raise ValueError("the displayed settlement requires the person's own words")


def confirm_implementation(group, ref, who, *, end_on_eof):
    """Read one response after displaying the exact compatible group."""
    print(*group["lines"], sep="\n")
    print(f"Your words will be published on {ref}, recorded by {who}.")
    item = group["request"]["items"][0]
    signoff = item["action"] == "leaf-signoff" or item["effect"]["disposition"] in ("signoff", "disabled")
    try:
        reply = (_affirmative_key() if signoff else input("Type accept followed by your words, or q to cancel: ")).strip()
    except EOFError:
        if end_on_eof:
            raise
        return None
    if not reply or reply.casefold() in {"q", "decline", "n", "no"}:
        return None
    if signoff:
        if reply.casefold() in {"y", "yes"}:
            return reply
        raise ValueError("expected y to sign off or q to cancel")
    verb, _, words = reply.partition(" ")
    if verb != "accept" or (item["material"].get("words_required") and not words.strip()):
        raise ValueError("expected accept followed by your own words for this settlement")
    return words.strip() or verb


def _affirmative_key():
    """Read one key on a terminal, restoring terminal settings even at EOF."""
    import io
    import os
    import sys

    prompt = "Sign off? [y/q] "
    try:
        fd = sys.stdin.fileno()
    except io.UnsupportedOperation:
        return input(prompt)
    if not os.isatty(fd):
        return input(prompt)
    if os.name == "nt":
        import msvcrt
        print(prompt, end="", flush=True)
        return msvcrt.getwch()
    import termios
    import tty

    before = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd, termios.TCSANOW)
        print(prompt, end="", flush=True)
        key = sys.stdin.read(1)
        if key in ("", "\x04"):
            raise EOFError
        return key
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, before)
        print()
