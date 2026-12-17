"""Publish and evaluate claim-scoped operator decisions.

A person can confirm a displayed group in their terminal. A coordinator transcribing a
decision supplies the operator's words, session and displayed request digest. Each selected
leaf receives one closed ``kind: decision`` entry in ``roadmap/decisions.yaml`` with ``decided_by: operator`` whose answer names the
commit under review, each counted block it settles (:func:`block_item`: reviewer, commit, findings,
correctness findings included), any approval shortfall (:func:`shortfall_text`), the operator's
words, session and the recorder's git identity. The coordinator form (``--rule``) accepts with limits under an open ``kind:
standing-rule`` entry instead of the operator's words: it cites two root-cause analyses and two
alignment reviews by model, path and sha256 (:func:`evidence_problem`), names every counted finding
in exactly one ``--limit``, never applies to a trust-boundary leaf (:func:`sheet_tier` on the
integration branch), and records ``decided_by: coordinator``. The transcription and rule forms
check ``SPECY_ROAD_ORCHESTRATION_ROLE`` before reading the offer
(:func:`role_refusal`; unset is the manual coordinator, and any set value but exactly
``coordinator`` is refused).

The gate reads typed settlements from the ledger and schema at the same integration
object. Operator words are preserved for audit. The structured effect identifies each
settled finding and shortfall independently of prose in the entry.

The bookkeeping carry (section below) decides whether a later commit keeps a passing review current.
Operator decisions allow ordinary edits to the leaf's sheet, summary and review files.
Agent records also allow roadmap bookkeeping when the committed sheet has a recognized tier.
Both require each intervening step to preserve the keyed leaf and its tier. A genuine stamp
or a proved integration merge can retain an unchanged readable sheet with no tier.

The command handler (``cmd_operator_decision``) lives in
:mod:`specy_road.bundled_scripts.review_cli`: it loads the roadmap through the public loader,
and the gate imports this module, so the gate's imports never reach the loader.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from specy_road.clock import utc_now_iso
from specy_road.orchestration.records.decisions import (
    DECISIONS_REL, STANDING_RULE, committed_decisions, decision_publication_commit, decisions_path,
    next_decision_id, read_decisions, standing_rule_active, write_decisions,
)
from specy_road.git_subprocess import git_text
from specy_road.merged_branch import merged_into
from specy_road.orchestration import (
    Landed, commit_ledger_entry, decision_by_id, integration_preflight, preview_ledger_entry, recorder, role_refusal,
)
from specy_road.operator_decision import (
    build_approval, committed_blob, committed_claim, committed_project_tree, committed_root_commit,
    integration, offer_bound_here, request_item,
)
from specy_road.git_changed_paths import ordinary_blob_paths
from specy_road.registry_remote_overlay_merge import PER_SHOW_TIMEOUT_S, read_registry_at_ref
from specy_road.review_files import REVIEWS_REL, ReviewFile, project_of, reviews_dir
from specy_road.review_policy_pin import policy_digest, policy_source
from specy_road.review_target import full_sha, is_mark_stamp, shortfall_text
from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref, merge_reconciliation_problem
from specy_road.runtime_paths import project_prefix, rebase_to_project
from specy_road.sibling_repos import Sibling, sibling_problem, sibling_repos
from specy_road.text_sections import find_section, review_tier

if TYPE_CHECKING:   # review_gate imports this module
    from specy_road.review_gate import GateResult

OPERATOR, COORDINATOR = "operator", "coordinator"
PM_GUI = "pm-gui"   # the ``channel`` of a decision recorded from the PM GUI's status modal
APPROVE, ACCEPT_WITH_LIMITS = "approve", "accept-with-limits"
def finding_texts(findings: Any) -> list[str]:
    """A record's findings as ``<category>: <text>`` strings, whitespace collapsed, in record
    order."""
    return [f"{cat}: {' '.join(str(t).split())}" for cat, texts in (findings or {}).items() for t in texts or []]


def block_item(reviewer: str, commit: str, findings: Any) -> str:
    """How a decision's answer names one counted block it settles (``commit`` full), and what the
    gate looks for."""
    return f"block by {reviewer} at {commit} with findings {json.dumps(finding_texts(findings), ensure_ascii=False)}"


def accepted_line(entry: dict[str, Any]) -> str:
    """What the gate summary, ``handoff status`` and ``review list`` print for an honoured
    decision."""
    if entry["decided_by"] == COORDINATOR:
        rule = entry["approval"]["rule_id"]
        return f"accepted with limits under rule {rule} by coordinator, decision {entry['id']}"
    return f"accepted by operator decision {entry['id']}"


def _block_effect(root: Path, gate: GateResult, model: str, review: ReviewFile) -> dict:
    return {"reviewer": model, "commit": review_commit(gate, root, review),
            "findings": sorted(finding_texts(review.data.get("findings")))}


def _applicable_rule(entry: dict, node_id: str) -> bool:
    return (standing_rule_active(entry) and bool(str(entry.get("why_now", "")).strip())
            and entry.get("node") in (None, node_id))


def outcome_applies(root: Path, entry: dict, entries: list[dict], node: dict,
                    gate: GateResult, oid: str) -> bool:
    """Whether this receipt can authorize a registry stamp at the current integration object."""
    return _outcome_publication(root, entry, entries, node, gate, oid) is not None


def _outcome_publication(root: Path, entry: dict, entries: list[dict], node: dict,
                         gate: GateResult, oid: str) -> str | None:
    """Return the verified publication to report alongside its enumerated effect."""
    approval = entry["approval"]
    at = approval["effect"]["candidate"]
    if entry["node"] != node["id"] or (at != gate.commit and (
            _siblings(gate, root) or not only_planning_or_review_bookkeeping_since(
                root, node, at, gate.commit, integration_oid=oid))):
        return None
    material = request_item(entries, approval)["material"]
    if not offer_bound_here(root, policy_source(root)[0], oid, approval, material):
        return None
    publication = decision_publication_commit(root, oid, entry)
    if not publication:
        return None
    try:
        current, _, registration = committed_claim(root, oid, node, approval.get("claim_branch") or "")
        if not registration and approval["action"] == "leaf-signoff":
            from specy_road.operator_decision import claim_introduction
            registration = claim_introduction(root, oid, current["id"], approval["claim_branch"])
        observed = approval["observed_oid"]
        digest, _ = policy_digest(root, observed, recorded=material["policy_digest"])
        current_digest, _ = policy_digest(root, oid)
    except ValueError:
        return None
    if (registration != approval.get("registration_commit") or digest != current_digest
            or current.get("acceptance", []) != material["contract"] or current["title"] != material["title"]
            or current.get("planning_dir") != material.get("sheet")
            or sheet_tier(_sheet_text(root, oid, current)) != material.get("tier")):
        return None
    if entry["channel"] != "standing-rule":
        return publication
    cited = material["evidence"]
    if (material.get("tier") not in ("plain", "behavioural")
            or evidence_problem(gate.config, set(), set(), cited[:2], cited[2:])):
        return None
    rule = decision_by_id(entries, approval["rule_id"]) or {}
    applicable = (_applicable_rule(rule, node["id"]) and rule["why_now"] == approval["quote"]
                  and rule == material.get("rule"))
    return publication if applicable else None


def apply_operator_decisions(repo_root: Path, result: GateResult, node: dict[str, Any], ref: str | None, *,
                             replay_digest: str | None = None) -> None:
    """Apply only the enumerated effects of valid settlements at the integration object."""
    if not ref or not result.commit:
        return
    try:
        entries = committed_decisions(repo_root, ref)["entries"]
    except ValueError:
        return
    for entry in entries:
        approval = entry.get("approval", {})
        if (approval.get("action") != "leaf-outcome" or approval["node_key"] != node.get("node_key")
                or approval["request_digest"] == replay_digest):
            continue
        effect = approval["effect"]
        if not (publication := _outcome_publication(repo_root, entry, entries, node, result, ref)):
            continue
        line = accepted_line(entry)
        named = [b for b in result.blocks if _block_effect(repo_root, result, b.model, b.review) in effect["blocks"]]
        for block in named:
            result.blocks.remove(block)
            result.ineligible.append((block.review, line))
        settles = (effect["have"] < effect["need"] and result.approval_count < result.required <= effect["need"]
                   and result.approval_count >= effect["have"] and not result.config["policy"].get("signed_reviews"))
        if settles or named:
            result.shortfall_settled |= settles
            result.accepted.append(line)
            result.settlements.append({"id": entry["id"], "channel": entry["channel"], **approval,
                                       "attestation": "recorder-attested; independent message unavailable",
                                       "offer": request_item(entries, approval),
                                       "publication": publication})


def sheet_tier(text: str | None) -> str | None:
    """Read the recognized review class from a planning sheet."""
    return review_tier(find_section(text or "", {"tier"}) or "")


def _rule_problem(root: Path, rule_id: str, node_id: str, oid: str) -> str | None:
    try:
        entries = committed_decisions(root, oid)["entries"]
    except ValueError as exc:
        return str(exc)
    e = decision_by_id(entries, rule_id)
    if e is None:
        return f"--rule {rule_id}: no such entry in {DECISIONS_REL.as_posix()}"
    if e.get("kind") != STANDING_RULE:
        return (f"--rule {rule_id} is a {e.get('kind')} entry, not a standing-rule: only a standing operator rule "
                "(`decisions add --kind standing-rule`) authorises the coordinator form")
    return None if _applicable_rule(e, node_id) else f"--rule {rule_id} is closed, expired or inapplicable"


def tier_permission_problem(root: Path, node: dict[str, Any], ref: str | None) -> str | None:
    """Resolve identity and permission against one integration commit for both review privileges."""
    commit = full_sha(root, ref)
    if not commit:
        return "the integration branch could not be resolved, so the sheet's tier cannot be read"
    try:
        authoritative, _, _ = committed_claim(root, commit, {"id": node["id"], "node_key": node.get("node_key")})
    except ValueError:
        return f"{node['id']} has no unique matching identity on {ref}"
    sheet = authoritative.get("planning_dir")
    text = _sheet_text(root, commit, authoritative)
    if text is None:
        return f"no planning sheet {sheet!r} on {ref}, so its tier is unknown"
    body = find_section(text, {"tier"})
    if not body:
        return f"{sheet} on {ref} has no ## Tier, so its tier is unknown"
    tier = review_tier(body)
    if tier in ("plain", "behavioural"):
        return None
    observed = body.splitlines()[0].split(":", 1)[0].strip()
    return f"{sheet} on {ref} names tier {observed!r}; only plain or behavioural qualify"


def _cited(root: Path, node_id: str, flag: str, raw: str) -> tuple[dict[str, str] | None, str | None]:
    """``<model>=<path>`` as ``{model, path (project-relative), sha256}``, else ``(None, why)``."""
    model, sep, path = raw.partition("=")
    if not sep or not model.strip() or not path.strip():
        return None, f"{flag} {raw!r}: give <model>=<path>"
    p = Path(path.strip()).expanduser().resolve()
    if not p.is_file():
        return None, f"{flag} {raw!r}: {p} is not a file"
    # a linked worktree's hand-offs
    bases = (root.resolve(), project_of(reviews_dir(root, node_id)).resolve())
    rel = next((p.relative_to(b).as_posix() for b in bases if p.is_relative_to(b)), None)
    if rel is None:
        return None, f"{flag} {raw!r}: {p} is outside the project"
    return {"model": model.strip(), "path": rel, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}, None


def evidence_problem(config: dict[str, Any], parties: set[str], blockers: set[str],
                     rcas: list[dict[str, str]], alignments: list[dict[str, str]]) -> str | None:
    """Two RCAs by two roster families, neither a party to the leaf; two alignment reviews by two
    roster families, neither an RCA analyst nor a blocking reviewer."""
    from specy_road.orchestration_config import family_of, human_identity

    analysts = {c["model"] for c in rcas}
    for flag, cited, barred, who in (
            ("--rca", rcas, parties, "a party to the leaf (it implemented or reviewed it)"),
            ("--alignment", alignments, analysts | blockers, "an RCA analyst or a blocking reviewer")):
        if len(cited) != 2:
            return f"{flag} is given {len(cited)} time(s); the coordinator form cites two"
        families = [family_of(config, c["model"]) for c in cited]
        if None in families:
            return f"{flag}: {cited[families.index(None)]['model']} is not on the roster"
        if any(human_identity(c["model"], family) for c, family in zip(cited, families)):
            return f"{flag}: only agent evidence can satisfy a standing rule"
        if families[0] == families[1]:
            return f"{flag}: both are of family {families[0]!r}; cite two roster families"
        if bad := [c["model"] for c in cited if c["model"] in barred]:
            return f"{flag}: {bad[0]} is {who}"
    return None


def _limit_problem(blocks: list[tuple[str, ReviewFile]], limits: list[str]) -> str | None:
    """Each counted finding's text must appear in exactly one ``--limit``."""
    norm = [" ".join(x.split()) for x in limits]
    for model, review in blocks:
        for text in finding_texts(review.data.get("findings")):
            n = sum(text.split(": ", 1)[1] in lim for lim in norm)
            if n != 1:
                return f"{model}'s finding {text!r} is named by {n} --limit(s); each counted finding needs exactly one"
    return None


def _fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 1


def blocks_to_settle(root: Path, gate: GateResult, sha: str) -> list[tuple[str, ReviewFile]]:
    """The counted blocks, and those the decision already recorded for ``sha`` settles: a new
    decision replaces its marker, so it names them again."""
    again = [(r.data["model"], r) for r, why in gate.ineligible if why in gate.accepted]
    return [(b.model, b.review) for b in gate.blocks] + again


def _coordinator_problem(root: Path, ns: argparse.Namespace, gate: GateResult, node: dict[str, Any],
                         blocks: list[tuple[str, ReviewFile]]) -> tuple[str | None, list[dict[str, str]]]:
    """``(why the coordinator form is refused, the cited evidence)``."""
    from specy_road.review_rca import loop_state, rca_parties

    why = _rule_problem(root, ns.rule, node["id"], gate.integration_oid) or tier_permission_problem(root, node, gate.integration_oid) or (
        None if blocks else "no block counts at the commit under review; the coordinator form accepts blocks")
    rcas: list[dict[str, str]] = []
    aligns: list[dict[str, str]] = []
    for flag, given, into in (("--rca", ns.rca, rcas), ("--alignment", ns.alignment, aligns)):
        for raw in given:
            c, bad = _cited(root, node["id"], flag, raw)
            why = why or bad
            into.extend([c] if c else [])
    why = why or evidence_problem(gate.config, rca_parties(root, node["id"], loop_state(root, node["id"])),
                                  {m for m, _ in blocks}, rcas, aligns) or _limit_problem(blocks, ns.limit)
    return why, rcas + aligns


def _answer(ns: argparse.Namespace, sha: str, who: str, settles: list[str], cited: list[dict[str, str]]) -> str:
    head = (f"Accepted with limits under rule {ns.rule} by coordinator" if ns.rule
            else f"Accepted by operator decision ({ns.decision})")
    text = f"{head} for commit {sha}, recorded by {who}. Settles: {'; '.join(settles) or 'nothing named'}."
    if ns.rule:
        rcas, aligns = cited[:2], cited[2:]
        return text + (f" Limits: {json.dumps(ns.limit, ensure_ascii=False)}. RCA: "
                       + "; ".join(f"{c['model']} {c['path']} sha256:{c['sha256']}" for c in rcas)
                       + ". Alignment: " + "; ".join(f"{c['model']} {c['path']} sha256:{c['sha256']}" for c in aligns)
                       + ".")
    return text + f" Operator's words: {json.dumps(ns.quote.strip(), ensure_ascii=False)}"


def free_decision_id(project: Path | None, clone: Path, prefix: str = "D", *,
                     requested: str | None = None, check: Callable[[dict], str | None] | None = None,
                     validate_overlay: bool = False) -> str:
    """Choose a supplied or available ID after checking the entries that share its namespace.

    A shared writer checks its detached integration tree, including questions shadowed
    in this clone. A private writer checks the same merged view as decisions list.
    """
    from specy_road.orchestration import load_local_decisions, load_merged

    if project is None:
        doc, _, errors = load_merged(clone, listed=True)
    else:
        shared = read_decisions(decisions_path(project))
        if validate_overlay:
            local, errors = load_local_decisions(clone)
        else:
            # Settlement only reserves occupied IDs, including a detached tree's own overlay.
            local = {"entries": [entry for tree in {project, clone}
                                 for entry in read_decisions(decisions_path(tree, True)).get("entries") or []]}
            errors = []
        doc = {"entries": (shared.get("entries") or []) + (local.get("entries") or [])}
    if errors:
        raise ValueError(errors[0])
    if check and (problem := check(doc)):
        raise ValueError(problem)
    return requested or next_decision_id(doc, prefix)


def _entry(root: Path, ns: argparse.Namespace, sha: str, answer: str, channel: str | None,
           clone: Path) -> dict[str, Any]:
    by = COORDINATOR if ns.rule else OPERATOR
    return {
        "id": free_decision_id(root, clone), "node": ns.node_id, "kind": "decision",
        "summary": f"{ns.decision} {ns.node_id} at {sha[:12]} ({by}"
                   + (f" under standing rule {ns.rule})" if ns.rule else " decision)"),
        "why_now": (f"standing rule {ns.rule} lets the coordinator accept with limits on this evidence" if ns.rule
                    else "the operator decided the review outcome in plain words"),
        "options": [{"label": ns.decision, "effect": "the gate settles the blocks and shortfall the answer names, "
                                                     "at the commit it names"},
                    {"label": "keep reviewing", "effect": "the blocks and shortfall still count"}],
        "recommendation": ns.decision, "recommendation_reason": f"decided by the {by}",
        "default_if_unanswered": "keep reviewing", "asked": date.today().isoformat(), "status": "closed",
        "answer": answer, "closed": utc_now_iso(), "decided_by": by, **({"channel": channel} if channel else {}),
    }


def settle_lines(root: Path, gate: GateResult, blocks: list[tuple[str, ReviewFile]]) -> list[str]:
    """What a decision settling ``blocks`` names, in its answer's order: one :func:`block_item` per
    block, then the :func:`shortfall_text` when ``gate`` needs more passing reviews."""
    settles = [block_item(m, review_commit(gate, root, r) or str(r.data["commit"]), r.data.get("findings"))
               for m, r in blocks]
    if gate.approval_count < gate.required:
        settles.append(shortfall_text(gate.required, gate.approval_count))
    return settles


def settlement_approval(root: Path, ns: argparse.Namespace, gate: GateResult, expected_node: dict,
                        branch: str | None, blocks: list, who: str, cited: list | None, *,
                        action: str = "leaf-outcome") -> dict:
    """Reconstruct the offer from its integration object and the evidence in the reviewing clone."""
    from specy_road.review_caller import observed_session
    from specy_road.review_gate import reviewer_reasons
    from specy_road.operator_decision import settlement_claim

    from specy_road.orchestration_config import has_agent_reviewers
    from specy_road.operator_decision import claim_introduction

    oid, sha = gate.integration_oid, gate.commit
    node, claim, registration = settlement_claim(root, oid, ns.source_ref, expected_node, branch, sha)
    effect = {"candidate": sha, "disposition": ns.decision, "limits": sorted(ns.limit),
              "blocks": sorted((_block_effect(root, gate, m, r) for m, r in blocks),
                               key=lambda item: item["reviewer"]),
              "need": gate.required, "have": gate.approval_count}
    material = {"node": ns.node_id, "title": node["title"], "contract": node.get("acceptance", []),
                "policy_digest": policy_digest(root, oid)[0], "evidence": cited or [],
                "sheet": node.get("planning_dir"), "tier": sheet_tier(_sheet_text(root, oid, node)),
                "eligible": sorted([e["id"], e.get("family") or e["id"]] for e, why in
                                   reviewer_reasons(root, node, gate, branch) if why is None),
                "project": committed_root_commit(root, oid),
                "approvals": sorted([r.model, r.family] for r in gate.approvals),
                "signed": gate.config["policy"].get("signed_reviews", False),
                "verifier": gate.verifier_problems, "strong": [list(item) for item in gate.strong_unmet],
                "policy_pin": gate.policy_pin, "would_pass": as_if_decided(gate).passed}
    if not ns.rule:
        material["words_required"] = action != "leaf-signoff" and (
            bool(blocks) or has_agent_reviewers(gate.config, node["id"])
            or material["tier"] not in ("plain", "behavioural"))
        material["evidence"] = counted_evidence(root, gate)
    if action == "leaf-signoff" and not registration:
        registration = claim_introduction(root, oid, node["id"], branch)
    provenance = {"provenance": ns.provenance} if getattr(ns, "provenance", None) else {}
    provenance.update(observed_session())
    quote = ns.quote
    if ns.rule:
        rule = decision_by_id(committed_decisions(root, oid)["entries"], ns.rule) or {}
        if not _applicable_rule(rule, ns.node_id):
            raise ValueError(f"standing rule {ns.rule} is no longer applicable at {oid}")
        quote = rule["why_now"]
        provenance.update(rule_id=ns.rule, rule_oid=oid)
        material["rule"] = rule
    return build_approval(
        action=action, node_key=node["node_key"], claim_branch=claim.get("branch"),
        registration_commit=registration, source_ref=ns.source_ref, observed_oid=oid, item_key=node["node_key"],
        material=material, effect=effect, recorder=who, quote=quote, locator=ns.session, **provenance)


def append_decision(root: Path, clone: Path, ns: argparse.Namespace, approval: dict, who: str,
                    settles: list[str], cited: list | None, channel: str | None) -> dict:
    """Append or reuse the validated, fully rechecked settlement."""
    sha = approval["effect"]["candidate"]
    channel = channel or ("standing-rule" if ns.rule else "coordinator-transcription")
    entry = _entry(root, ns, sha, _answer(ns, sha, who, settles, cited or []), channel, clone)
    entry["approval"] = approval
    path = decisions_path(root)
    doc = read_decisions(path)
    prior = next((e for e in doc.get("entries", []) if e.get("approval", {}).get("request_digest")
                  == entry["approval"]["request_digest"]), None)
    if prior:
        return prior
    doc.setdefault("entries", []).append(entry)
    write_decisions(path, doc)
    return entry


def as_if_decided(gate: GateResult) -> GateResult:
    """A copy of ``gate`` with every counted block settled, and the shortfall unless
    ``policy.signed_reviews`` is on: what an operator decision now would leave. Its ``passed`` says
    whether the decision would pass the gate, and its ``problems()`` name what would still fail (a
    policy pin, an unmet ``strong_review`` item, ...)."""
    signed = bool((gate.config.get("policy") or {}).get("signed_reviews"))
    return dataclasses.replace(gate, blocks=[], shortfall_settled=gate.shortfall_settled or not signed)


def over_block_offer(root: Path, gate: GateResult) -> dict[str, Any]:
    """What the PM GUI may offer for a claimed leaf's gate: ``commit``, ``can_approve_over_block``
    (counted blocks stand and settling them would pass the gate, :func:`as_if_decided`) and
    ``settles`` (:func:`settle_lines` of :func:`blocks_to_settle`, as :func:`append_decision` would
    name them)."""
    return {"commit": gate.commit, "can_approve_over_block": bool(gate.blocks) and as_if_decided(gate).passed,
            "settles": settle_lines(root, gate, blocks_to_settle(root, gate, str(gate.commit)))}


# --- recording on the integration branch (shared with the PM GUI) ---


def over_block_preflight(
    root: Path, node: dict[str, Any], gate: GateResult, branch: str
) -> tuple[GateResult, str | None, str | None]:
    """``(the gate at the integration tip, the integration ref, why approving over the block is
    withheld)``.

    Every check that can refuse runs here, before anything is written:
    :func:`integration_preflight`, then that settling the counted blocks would pass the gate
    (re-read at the fetched tip with a remote). The caller's own checks (the CLI's clean leaf
    checkout) come first."""
    from specy_road.review_gate import evaluate_gate

    ref, why = integration_preflight(root)
    if why or ref is None:
        return gate, ref, why
    gate = evaluate_gate(root, node, gate.commit, branch=branch)
    after = as_if_decided(gate)
    if not after.passed:
        return gate, ref, "settling the block(s) would not pass the gate: " + "; ".join(after.problems())
    ns = argparse.Namespace(node_id=node["id"], decision=APPROVE, rule=None, limit=[],
                            quote="pending confirmation", session="terminal", source_ref=ref)
    blocks = blocks_to_settle(root, gate, gate.commit)
    who = recorder(root)
    try:
        pending = settlement_approval(root, ns, gate, node, branch, blocks, who, [])

        def preview(_tree: Path, project: Path) -> None:
            append_decision(project, root, ns, pending, who, settle_lines(root, gate, blocks), [], "terminal")

        preview_ledger_entry(root, gate.integration_oid, preview)
        gate.settlement_approval = pending
        gate.settlement_digest = pending["request_digest"]
        return gate, ref, None
    except ValueError as exc:
        return gate, ref, str(exc)


@dataclasses.dataclass
class OverBlockRecord:
    """What :func:`record_over_block` did: the integration commit (``landed``), and once it landed
    the marker and the gate re-evaluated with it."""
    landed: Landed
    marker: Path | None = None
    gate: GateResult | None = None


def publish_settlement(root: Path, ns: argparse.Namespace, gate: GateResult, node: dict, branch: str | None,
                       who: str, cited: list[dict] | None = None, channel: str | None = None) -> tuple[Landed, list]:
    """Revalidate the evidence and branch for each publication attempt."""
    from specy_road.review_gate import evaluate_gate

    blocks = blocks_to_settle(root, gate, gate.commit)
    settles = settle_lines(root, gate, blocks)
    try:
        expected = gate.settlement_digest or settlement_approval(
            root, ns, gate, node, branch, blocks, who, cited)["request_digest"]
    except ValueError as exc:
        return Landed(ns.source_ref, error=str(exc)), settles

    def publish(project: Path) -> dict:
        oid = full_sha(project, "HEAD")
        current = evaluate_gate(root, node, gate.commit, branch=branch, integration_oid=oid)
        fresh = blocks_to_settle(root, current, current.commit)
        if ns.rule:
            why, evidence = _coordinator_problem(root, ns, current, node, fresh)
            if why or evidence != cited:
                raise ValueError(why or "the cited evidence changed")
        approval = settlement_approval(root, ns, current, node, branch, fresh, who, cited)
        if approval["request_digest"] != expected:
            raise ValueError("the decision material changed; inspect the current decision offer")
        return append_decision(project, root, ns, approval, who, settles, cited, channel)

    landed = commit_ledger_entry(root, ns.source_ref, publish,
                                 lambda entry: f"roadmap: publish {entry['id']} for {ns.node_id}")
    return landed, settles


def record_over_block(root: Path, node: dict[str, Any], gate: GateResult, ref: str, reason: str, branch: str, *,
                      session: str, channel: str | None = None, provenance: list | None = None) -> OverBlockRecord:
    """Commit the operator decision settling ``gate``'s blocks on the integration branch from a
    temporary worktree of the tip the gate read (:func:`commit_ledger_entry`), then re-evaluate
    the gate against the published decision. Nothing is written here when the commit does not
    land."""
    from specy_road.review_gate import evaluate_gate

    sha = str(gate.commit)
    ns = argparse.Namespace(node_id=node["id"], decision=APPROVE, quote=reason, rule=None, limit=[], session=session, source_ref=ref, provenance=provenance)
    landed, _ = publish_settlement(root, ns, gate, node, branch, str(recorder(root)), channel=channel or "terminal")
    if landed.error or landed.entry is None:
        return OverBlockRecord(landed)
    return OverBlockRecord(landed, DECISIONS_REL, evaluate_gate(root, node, sha, branch=branch))


# --- The bookkeeping carry: whether a later commit keeps a passing review current ---

CARRY_NOTE = ("; passing reviews still count (only roadmap, planning or review bookkeeping changed since "
              "the reviewed commit)")

# Review policy a reviewer must see. Under roadmap/, but not bookkeeping.
_POLICY = ("roadmap/orchestration.yaml", "roadmap/orchestration.local.yaml", "roadmap/git-workflow.yaml",
           "roadmap/manifest.json", DECISIONS_REL.as_posix())


def _leaf_files(node: dict[str, Any]) -> tuple[str, str]:
    """This leaf's implementation summary and its review directory, project-relative."""
    return (f"work/implementation-summary-{node['id']}.md",
            f"{REVIEWS_REL.as_posix()}/{node['id']}")


def _is_leaf_file(rel: str, node: dict[str, Any]) -> bool:
    summary, handoffs = _leaf_files(node)
    return rel == summary or rel == handoffs or rel.startswith(f"{handoffs}/")


def protected_review_path(path: str, rel: str | None) -> bool:
    """Whether leaf-side edits to this Git-root path require fresh evidence."""
    return path == ".specyrd/manifest.json" or rel in _POLICY


def _ordinary_carries(root: Path, parent: str, sha: str, node: dict, records: bool) -> bool | str:
    """Apply the path allowances of this evidence type to one ordinary commit."""
    paths = ordinary_blob_paths(root, parent, sha)
    if paths is None:
        return False
    prefix = project_prefix(root)
    for path in paths:
        rel = rebase_to_project(path, prefix)
        if protected_review_path(path, rel):
            return False
        if not rel:
            return False
        if rel == node.get("planning_dir") or _is_leaf_file(rel, node):
            continue
        if not records:
            return False
        if rel == "roadmap/registry.yaml":
            before, after = (read_registry_at_ref(root, rev, PER_SHOW_TIMEOUT_S)
                             for rev in (parent, sha))
            if before is None or before != after:
                return f"{sha[:12]} changed the registry outside a verified mark"
        elif rel not in ("roadmap.md", "roadmap-context.md") and not rel.startswith(("roadmap/", "planning/")):
            return False
    return True


def _step_carries(root: Path, node: dict, sha: str, parents: list[str],
                  records: bool, integration_oid: str | None) -> bool | str:
    if len(parents) == 2:
        first, second = parents
        ref = integration_oid or policy_source(root)[0]
        if not ref or not merged_into(root, second, ref):
            return False
        problem = merge_reconciliation_problem(root, first, second, sha, node)
        return problem or _evidence_problem(root, first, sha, node, require_tier=False, merge=True) or True
    if len(parents) != 1:
        return False
    parent = parents[0]
    if is_mark_stamp(root, sha, node):
        return _evidence_problem(root, parent, sha, node, require_tier=False) or True
    ordinary = _ordinary_carries(root, parent, sha, node, records)
    if ordinary is not True:
        return ordinary
    return _evidence_problem(root, parent, sha, node, require_tier=records) or True


def _node_by_key(nodes: list[dict[str, Any]], node: dict[str, Any]) -> dict[str, Any] | None:
    """``node``'s ``node_key`` in a committed graph, across chunk moves."""
    key = node.get("node_key")
    if not isinstance(key, str) or not key:
        return None
    found = [item for item in nodes if item.get("node_key") == key]
    return found[0] if len(found) == 1 else None


def _sheet_text(repo_root: Path, commit: str, node: dict[str, Any]) -> str | None:
    """The sheet ``node`` names at ``commit``, or ``None`` when it cannot be read."""
    rel = node.get("planning_dir")
    if not isinstance(rel, str) or not rel.strip() or Path(rel).is_absolute() or ".." in Path(rel).parts:
        return None
    try:
        cwd, tree = committed_project_tree(repo_root, commit)
        return committed_blob(cwd, tree, rel)
    except ValueError:  # layout or sheet is unreadable, including a symlink or gitlink
        return None


def _contract_problem(before: dict[str, Any], after: dict[str, Any]) -> str | None:
    for field in sorted(before.keys() | after.keys()):
        if field not in before or field not in after or (
            json.dumps(before[field], sort_keys=True) != json.dumps(after[field], sort_keys=True)
        ):
            return f"this leaf's {field.replace('_', ' ')} changed"
    return None


def _carry_tier_problem(old: str, new: str, require_tier: bool) -> str | None:
    """Why the sheet's tier refuses the carry. A sheet with no tier value is not eligible."""
    old_tier, new_tier = sheet_tier(old), sheet_tier(new)
    if old_tier != new_tier:
        return "this leaf's tier changed"
    if require_tier and old_tier is None:
        return "this leaf's planning sheet has no tier value"
    return None


def _evidence_problem(repo_root: Path, approved: str, commit: str,
                      node: dict[str, Any], *, require_tier: bool, merge: bool = False) -> str | None:
    """Why this leaf's own contract refuses a carry the paths would allow."""
    before, after = (
        _node_by_key(load_roadmap_nodes_at_ref(*committed_project_tree(repo_root, ref)) or [], node) for ref in (approved, commit)
    )
    if before is None or after is None:
        return "this leaf's graph cannot be resolved"
    if problem := _contract_problem(before, after):
        return problem
    old, new = _sheet_text(repo_root, approved, before), _sheet_text(repo_root, commit, after)
    if old is None or new is None:
        return "this leaf's planning sheet cannot be resolved"
    if merge and sheet_tier(old) is None and git_text(
        ["diff", "--raw", approved, commit, "--", f":(literal){before['planning_dir']}"], repo_root
    ) != "":
        return "this leaf's planning sheet changed across the merge"
    return _carry_tier_problem(old, new, require_tier)


def only_planning_or_review_bookkeeping_since(
    repo_root: Path, node: dict[str, Any], approved: str, commit: str | None, *,
    records: bool = False, integration_oid: str | None = None,
) -> bool | str:
    """Check every step from the evidence to the candidate along its first-parent chain."""
    if not commit or not merged_into(repo_root, approved, commit):
        return False
    lines = git_text(["rev-list", "--first-parent", "--reverse", "--parents",
                      f"{approved}..{commit}"], repo_root)
    previous = approved
    for line in (lines or "").splitlines():
        sha, *parents = line.split()
        if not parents or parents[0] != previous:
            return False
        try:
            verdict = _step_carries(repo_root, node, sha, parents, records, integration_oid)
        except ValueError:  # malformed committed project manifest
            return False
        if verdict is not True:
            return verdict if records else False
        previous = sha
    return previous == commit


def _siblings(result: Any, repo_root: Path) -> list[Sibling]:
    """The sibling repositories, found once per gate evaluation (kept on ``result``)."""
    if getattr(result, "sibling_repos", None) is None:
        result.sibling_repos = sibling_repos(repo_root)
    return result.sibling_repos


def heads_problem(recorded: dict[str, str] | None, siblings: list[Sibling]) -> str | None:
    """Why sibling HEADs a record saw no longer hold, else ``None``; a record without them is not
    checked."""
    if recorded is None:
        return None
    current = {s.path: s.head for s in siblings if s.head}
    moved = sorted(p for p in set(recorded) | set(current) if recorded.get(p) != current.get(p))
    dirty = [s.path for s in siblings if s.dirty]
    if moved:
        return f"sibling repositories changed since the review ({', '.join(moved)})"
    return f"sibling repositories have uncommitted changes ({', '.join(dirty)})" if dirty else None


def review_commit(result: Any, repo_root: Path, review: ReviewFile) -> str | None:
    """The full sha of ``review``'s recorded commit (``None``: not a commit here), resolved once per
    gate evaluation and kept on ``result``; every comparison and display of a record's commit goes
    through it."""
    cache = getattr(result, "review_commits", None)
    if cache is None:
        cache = result.review_commits = {}
    if review.path not in cache:
        cache[review.path] = full_sha(repo_root, str(review.data["commit"]))
    return cache[review.path]


def _shown(result: Any, review: ReviewFile) -> str:
    """``review``'s commit as the policy line shows it: twelve characters of the resolved sha, else
    the record's."""
    sha = (getattr(result, "review_commits", None) or {}).get(review.path)
    return sha[:12] if sha else f"{review.data['commit']} (not a commit in this repository)"


def _refuse_carry(result: Any, review: ReviewFile, why: str) -> bool:
    d = review.data
    result.carry_refused = [*(getattr(result, "carry_refused", None) or []),
                            f"{d['model']}'s {review.verdict} at {_shown(result, review)} "
                            f"is stale: {why}"]
    result.stale.append(review)
    return False


def _exact_commit_counts(result: Any, root: Path, review: ReviewFile) -> bool:
    if review.verdict != "pass":
        return True
    if why := sibling_problem(root, result.sibling_zones(root), review.data, project_of(review.path)):
        review.stale_reason = why
        return _refuse_carry(result, review, why)
    return True


def count_at_later_commit(result: Any, repo_root: Path, node: dict[str, Any],
                          review: ReviewFile) -> bool:
    """False when ``review`` is stale at ``result.commit`` (appended to ``result.stale``).

    At the reviewed commit only a positive record depends on covered siblings. A later
    candidate retains the full-map check and the evaluating checkout's sibling veto.
    """
    siblings, sha = _siblings(result, repo_root), review_commit(result, repo_root, review)
    if sha is None:
        return _refuse_carry(result, review, "re-review the commit under review")
    if sha == result.commit:
        return _exact_commit_counts(result, repo_root, review)
    if why := heads_problem(review.data.get("sibling_heads"), siblings):
        return _refuse_carry(result, review, why)
    carried = only_planning_or_review_bookkeeping_since(repo_root, node, sha, result.commit,
                                                        records=True, integration_oid=result.integration_oid)
    if carried is True:
        if not siblings:
            result.bookkeeping_carry = True
            return True
        return _refuse_carry(result, review,
                             f"sibling repositories {', '.join(s.path for s in siblings)} are "
                             "present and nested_repos does not configure them, so changes there "
                             "cannot be seen")
    if isinstance(carried, str):
        return _refuse_carry(result, review, carried)
    result.stale.append(review)
    return False


def policy_line(gate: Any) -> str:
    """``gate.summary()`` with each counted passing review as ``<model>@<commit>``, carried ones marked,
    and why a passing review did not carry; the ``policy:`` line of ``handoff status`` and ``review
    record``."""
    line = gate.summary()
    if gate.approvals:
        head, sep, rest = line.partition(",")
        commits = getattr(gate, "review_commits", None) or {}
        listed = ", ".join(f"{a.model}@{_shown(gate, a.review)}" + (
            "" if commits.get(a.review.path) == gate.commit else " carried from an older commit")
            for a in gate.approvals)
        line = f"{head} ({listed}){sep}{rest}"
    return "; ".join([line, *(getattr(gate, "carry_refused", None) or [])])


def _claim_started_here(root: Path, branch: str, integration_ref: str) -> bool:
    """A remote claim's local ref must reach back to integration before its implementation."""
    history = git_text(["reflog", "show", "--format=%H", f"refs/heads/{branch}"], root)
    return bool(history and merged_into(root, history.splitlines()[-1], integration_ref))


def leaf_member(root, nid, ref, oid, disposition, replay_digest=None):
    """Build one offer from the registered branch and its committed integration contract."""
    from specy_road.review_gate import evaluate_gate
    from specy_road.review_target import default_ref, reviewed_commit
    from specy_road.review_files import reviews_dir

    node, claim, _ = committed_claim(root, oid, {"id": nid})
    if not claim.get("branch"):
        raise ValueError(f"{nid}: no registered claim on {ref}; the implementation offer needs a trusted "
                         "registration. See docs/orchestration-review.md, 'Review policy pinned at claim'.")
    committed_claim(root, oid, node, claim["branch"])
    branch = claim["branch"]
    remote = integration(ref)[0] or "origin"
    target = default_ref(root, claim, remote)
    if not reviews_dir(root, nid).is_dir():
        # A local branch created by cloning the remote claim does not bring its review files.
        tracking = f"refs/remotes/{remote}/{branch}"
        if target != branch or (full_sha(root, tracking) and not _claim_started_here(root, branch, ref)):
            raise ValueError(f"{nid}: review evidence is not readable here; retry in the clone holding {branch}")
    candidate = reviewed_commit(root, target, git_text(["merge-base", oid, target], root), node=node)
    gate = evaluate_gate(root, node, candidate, branch=claim["branch"], integration_oid=oid,
                         replay_digest=replay_digest)
    ns = argparse.Namespace(node_id=nid, decision=disposition, source_ref=ref, rule=None,
                            quote="pending confirmation", session="terminal", limit=[])
    blocks = blocks_to_settle(root, gate, candidate)
    action = "leaf-signoff" if gate.passed and not gate.accepted and disposition == APPROVE else "leaf-outcome"
    approval = settlement_approval(root, ns, gate, node, claim["branch"], blocks, "", [], action=action)
    return approval, settle_lines(root, gate, blocks), gate


def counted_evidence(root, gate):
    """Bind the exact counted record bytes, including corrections at the same candidate."""
    evidence = []
    for counted in gate.approvals + gate.blocks:
        record = counted.review
        path = record.on_disk or record.path
        evidence.append({"model": counted.model, "path": path.name,
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    return sorted(evidence, key=lambda row: (row["model"], row["path"]))


def has_outstanding_offer(member) -> bool:
    """A person can decide an unmet gate only when the decision can settle something."""
    _, settles, gate = member
    return member[0]["action"] in ("leaf-signoff", "milestone-outcome") or (
        not gate.passed and bool(settles) and as_if_decided(gate).passed)


def require_outstanding_offers(members) -> None:
    """Refuse the whole selection when a leaf has no outstanding decision to record."""
    for member in members:
        if not has_outstanding_offer(member):
            approval, _, _ = member
            nid = approval["request"]["items"][0]["material"]["node"]
            raise ValueError(f"{nid}: " + "; ".join(as_if_decided(member[2]).problems() or ["no outstanding approval offer"]))


def _confirm_lines(words_required: bool, disposition: str, status: bool) -> list[str]:
    """How a settlement card ends: the terminal prompt's answer or, in ``review status``, whose
    reader may be an agent, the person's step. A limited acceptance's own command lines follow."""
    if not status:
        answer = "accept followed by your words" if words_required else "accept"
        return [f"Confirm with {answer}, or q to cancel."]
    if disposition == ACCEPT_WITH_LIMITS:
        return []
    return ["A person decides, in their own terminal, with the command below."
            + (" Their own words are required." if words_required else "")]


def milestone_card_lines(root: Path, item: dict, status: bool = False) -> list[str]:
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
    if kind == "settlement":   # a milestone has no limited acceptance
        return lines + _confirm_lines(material["words_required"], APPROVE, status)
    return [*lines, "Confirm with y, or q to cancel."]


def outcome_group(root, members, disposition, *, status=False, full=True):
    """Express the selected compatible leaves in canonical key order, including singletons.

    ``status`` is ``review status``'s card: findings come before ``What changed:`` and a
    settlement names the person's step, not the prompt's answer. Without ``full`` a committed
    implementation summary is shown as its path and line count."""
    import shlex
    from specy_road.operator_decision import canonical_digest
    from specy_road.review_target import AGENT_GATE_AUTHORITY

    items = sorted((a["request"]["items"][0] for a, _, _ in members), key=lambda i: i["item_key"])
    request = {"version": 1, "items": items, "skips": []}
    digest = canonical_digest(request)
    ids = [item["material"]["node"] for item in items]
    destination = root.resolve()
    argv = ["specy-road", "approve-implementation", *ids, "--repo-root", str(destination), "--expect", digest]
    lines = []
    for item in items:
        if item["action"] == "milestone-outcome":
            lines.extend(milestone_card_lines(root, item, status))
            continue
        material, effect = item["material"], item["effect"]
        commit = effect["candidate"]
        summary = committed_blob(*committed_project_tree(root, commit),
                                 f"work/implementation-summary-{material['node']}.md")
        base = item.get("registration_commit") or material["project"]
        changes = summary or git_text(["diff", "--stat", base, commit, "--"], root)
        if summary and not full:
            changes = (f"work/implementation-summary-{material['node']}.md at {commit[:12]}, "
                       f"{len(summary.splitlines())} lines (review status --full prints it)")
        findings = [f"{block['reviewer']} @ {block['commit']}: {', '.join(block['findings'])}"
                    for block in effect["blocks"]]
        reason = git_text(["show", "-s", "--format=%b", commit], root)
        author = git_text(["show", "-s", "--format=%an: %s", commit], root)
        lines += [f"Context: {material['node']} {material['title']} ({item['claim_branch']} @ {commit})",
                  f"Passing reviews: {effect['have']}/{effect['need']}.",
                  "Counted reviewers: " + (", ".join(f"{m} ({f})" for m, f in material["approvals"]) or "none"),
                  "Eligible reviewers: " + (", ".join(f"{m} ({f})" for m, f in material["eligible"]) or "none"),
                  *(findings if status else []),
                  f"What changed: {changes or 'No committed change recorded.'}",
                  f"Sources: {base} to {commit}. {author}",
                  f"Reason: {reason or 'Reason not recorded.'}",
                  *([] if status else findings)]
        if item["action"] == "leaf-signoff":
            lines += [AGENT_GATE_AUTHORITY, "Gate already met. Your sign-off will be recorded.", "Confirm with y, or q to cancel."]
            continue
        lines += [f"Effect: record {disposition}. Gate after settlement: "
                  f"{'met' if material['would_pass'] else 'pending'}.",
                  "Alternative: keep reviewing. Cancel before publication to leave the ledger unchanged."]
        if effect["need"] > effect["have"]:
            lines.append(shortfall_text(effect["need"], effect["have"]))
        lines += _confirm_lines(bool(material.get("words_required")), disposition, status)
    card = {"request": request, "request_digest": digest, "lines": lines}
    if disposition == ACCEPT_WITH_LIMITS:
        target = ids[0]
        if len(ids) == 1:
            lines.append("Supply the person's confirming words and session locator: " + shlex.join([
                "specy-road", "approve-implementation", target, "--with-limits", "--expect", digest,
                "--quote", "WORDS", "--session", "LOCATOR", "--repo-root", str(destination)]))
        else:
            lines.append("Each limited leaf needs its own displayed digest and quoted confirmation. Start with "
                         + shlex.join(["specy-road", "review", "status", target, "--decision", disposition,
                                       "--repo-root", str(root.resolve())]))
        lines.append(f"Selected offer digest: {digest}")
    else:
        card["argv"] = argv
        lines.append(shlex.join(argv))
    return card


def outcome_receipt(root, oid, group):
    """Locate the immutable publication of a fully reconstructed request."""
    entries = committed_decisions(root, oid)["entries"]
    entry = next((e for e in entries if e.get("approval", {}).get("request") == group["request"]), None)
    if entry:
        commit = decision_publication_commit(root, oid, entry)
        if not commit:
            raise ValueError("cannot establish the publication commit for this decision")
        return Landed(where=entry["approval"]["source_ref"], entry=entry, commit=commit)
    return None
