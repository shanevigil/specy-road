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
    if newest_registration_commit(root, node["codename"], target) != registration:
        raise ValueError(f"{node['id']} registration differs from integration")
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
        tip = full_sha(root, target)
        if not tip or not claim.get("branch"):
            raise ValueError(f"no readable claimed branch for {nid}")
        if quoted and override:
            registered = default_ref(root, claim, integration(ref)[0] or "origin")
            if tip != full_sha(root, registered):
                raise ValueError(f"{nid}: --ref differs from the current claimed branch")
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
    """Collect items which authorize the same effect with the same input."""
    from specy_road.orchestration_config import has_agent_reviewers

    groups = {}
    for member in sorted(members, key=lambda m: m[0]["item_key"]):
        approval, _, gate = member
        item = approval["request"]["items"][0]
        words = approval["action"] == "leaf-outcome" and (
            bool(gate.blocks) or has_agent_reviewers(gate.config, gate.node_id)
            or item["material"]["tier"] not in ("plain", "behavioural"))
        key = approval["action"], approval["effect"]["disposition"], words
        groups.setdefault(key, []).append(member)
    return list(groups.values())


def approve_selection(root, ns):
    """Account for each selected ID, including independent refusals and receipt retries."""
    import sys
    from specy_road.bundled_scripts.mark_implementation_reviewed import stamp_published_group
    from specy_road.bundled_scripts.review_cli import _operator_group
    from specy_road.errors import SpecyError
    from specy_road.review_override import leaf_member, require_outstanding_offers

    ref = integration_destination(root)
    tip = full_sha(root, ref)
    enabled = committed_yaml(root, tip, "roadmap/git-workflow.yaml").get("require_implementation_review_before_finish")
    members, recoveries = [], {}
    failed = False
    for nid in ns.node_ids:
        try:
            node, _, _ = committed_claim(root, tip, {"id": nid})
            if node.get("status") == "Complete":
                print(f"{nid}: authored Complete")
                continue
            if not enabled:
                print(f"{nid}: review not required")
                continue
            member = leaf_member(root, nid, ref, tip, ns.decision, ns.expect)
            receipt = applicable_leaf_receipt(root, tip, node, member[2], ns.expect)
            if receipt:
                recoveries.setdefault(receipt, []).append(nid)
                continue
            require_outstanding_offers([member])
            members.append(member)
        except (ReviewTargetError, ValueError) as exc:
            print(f"{nid}: {exc}", file=sys.stderr)
            failed = True
    groups = compatible_groups(members)
    if ns.expect and (failed or len(groups) + len(recoveries) != 1):
        print(f"{', '.join(ns.node_ids)}: digest requires one exact group", file=sys.stderr)
        return 1
    for oid, ids in recoveries.items():
        try:
            stamp_published_group(root, oid, ids)
        except SpecyError as exc:
            print(exc, file=sys.stderr)
            failed = True
    prompting_failed = confirm_selection_groups(root, ns, groups, _operator_group)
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
        if outcome_applies(root, entry, entries, node, gate, tip):
            return decision_publication_commit(root, tip, entry)
    return None
