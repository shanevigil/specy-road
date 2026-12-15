#!/usr/bin/env python3
"""CLI for ``specy-road decisions add|list|close`` (M11.34; preferences M11.58; standing rules M22.51).

``--kind lesson`` reads and writes project review lessons in ``constraints/review-lessons.md``
(:mod:`specy_road.orchestration.records.review_lessons`), which ``lessons add|list``, its
deprecated alias, also run.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from functools import partial
from pathlib import Path

from specy_road.bundled_scripts.finish_task import TERMINAL
from specy_road.cli_args import add_json_arg, add_model_arg
from specy_road.operator_decision import criterion_material, human_criteria, integration
from specy_road.orchestration import (
    LESSONS_REL, LOCAL, PREFERENCE, ROLES, SHARED, STANDING_RULE,
    active_preferences, add_entry, add_lesson, add_preference, close_entry, close_shared_criterion,
    committed_decisions, decision_by_id, decisions_path, format_lesson, format_open_entry,
    format_preference, integration_destination, lessons_path, load_checked_decisions,
    load_local_decisions, load_merged, open_questions, preview_ledger_entry, read_decisions,
    read_lessons,
)
from specy_road.review_caller import direct_person_refusal
from specy_road.review_override import OPERATOR, commit_ledger_entry, free_decision_id, recorder, role_refusal
from specy_road.review_policy_pin import policy_source
from specy_road.review_target import full_sha, is_milestone, review_target_nodes
from specy_road.repo_ops import current_branch
from specy_road.roadmap_index import RoadmapIndex
from specy_road.roadmap_load import load_roadmap
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root


def _parse_option(raw: str) -> dict[str, str]:
    if "|" not in raw:
        print(f"error: --option must be label|effect, got {raw!r}", file=sys.stderr)
        raise SystemExit(1)
    label, effect = raw.split("|", 1)
    label, effect = label.strip(), effect.strip()
    if not label or not effect:
        print(f"error: --option label and effect must be non-empty: {raw!r}", file=sys.stderr)
        raise SystemExit(1)
    return {"label": label, "effect": effect}


def _criterion_text(root: Path, node_id: str | None, criterion: str) -> str | None:
    """The ``human:`` text of ``node_id``'s criterion ``criterion``, or ``None`` when it is not one."""
    node = next((n for n in load_roadmap(root)["nodes"] if n["id"] == node_id), None)
    return human_criteria(node).get(criterion) if node else None


def _criterion_error(root: Path, ns: argparse.Namespace, doc: dict) -> str | None:
    """``--criterion`` needs a human-action entry for a ``human:`` criterion of the node, at most one open in the
    merged ledger; a ledger that does not read or fails the schema refuses, since no open entry can be ruled out."""
    if ns.kind != "human-action":
        return "--criterion applies only to --kind human-action"
    if _criterion_text(root, ns.node, ns.criterion) is None:
        return f"{ns.criterion} is not a `human:` acceptance criterion of {ns.node}"
    if any(e.get("node") == ns.node and e.get("criterion") == ns.criterion for e in open_questions(doc)):
        return f"{ns.node} {ns.criterion} already has an open entry; a person closes that one"
    return None


LESSON = "lesson"

_QUESTION_FLAGS = (("node", "NODE"), ("why", "--why"), ("option", "--option"),
                   ("recommendation", "--recommendation"),
                   ("recommendation_reason", "--recommendation-reason"), ("default", "--default"))
_QUESTION_ONLY = (("option", "--option"), ("recommendation", "--recommendation"),
                  ("recommendation_reason", "--recommendation-reason"), ("default", "--default"),
                  ("needed_by", "--needed-by"))
_PREFERENCE_ONLY = (("role", "--role"), ("model", "--model"), ("applies_to", "--applies-to"),
                    ("expires", "--expires"), ("supersedes", "--supersedes"))


_LESSON_REFUSED = _QUESTION_ONLY + _PREFERENCE_ONLY + (
    ("why", "--why"), ("id", "--id"), ("criterion", "--criterion"), ("asked", "--asked"), ("local", "--local"))


def _kind_flag_error(ns: argparse.Namespace) -> str | None:
    """Which flags this kind needs or refuses; argparse cannot say it per ``--kind``."""
    if ns.kind == PREFERENCE:
        bad = [flag for attr, flag in _QUESTION_ONLY if getattr(ns, attr)]
        return f"--kind preference does not take {', '.join(bad)}" if bad else None
    if ns.kind == STANDING_RULE:
        bad = [flag for attr, flag in _QUESTION_ONLY + _PREFERENCE_ONLY if attr != "expires" and getattr(ns, attr)]
        if bad:
            return f"--kind standing-rule does not take {', '.join(bad)}"
        return None if (ns.why or "").strip() else "--kind standing-rule needs --why: the operator's words, quoted"
    missing = [flag for attr, flag in _QUESTION_FLAGS if not getattr(ns, attr)]
    if missing:
        return f"--kind {ns.kind} needs {', '.join(missing)}"
    bad = [flag for attr, flag in _PREFERENCE_ONLY if getattr(ns, attr)]
    return f"{', '.join(bad)} apply only to --kind preference" if bad else None


def add_lesson_entry(root: Path, *, rule: str, example: str | None, from_node: str | None) -> int:
    """Append one review lesson (``decisions add --kind lesson``, and ``lessons add``)."""
    try:
        add_lesson(root, rule=rule, example=example, from_node=from_node)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"added lesson → {lessons_path(root)}")
    return 0


def list_lessons(root: Path) -> int:
    """Print every review lesson in file order (``decisions list --kind lesson``, and ``lessons list``)."""
    path = lessons_path(root)
    try:
        entries = read_lessons(path)
    except OSError as e:
        print(f"error: could not read {LESSONS_REL.as_posix()}: {e}", file=sys.stderr)
        return 1
    if not path.is_file():
        print(f"No review lessons: {LESSONS_REL.as_posix()} does not exist; "
              "`specy-road decisions add --kind lesson` creates it.")
        return 0
    if not entries:
        print(f"No review lessons in {LESSONS_REL.as_posix()}.")
        return 0
    for e in entries:
        print(format_lesson(e))
    return 0


# Shared entries that steer later runs: only the coordinator adds or closes them on integration.
_AUTHORIZING = (PREFERENCE, STANDING_RULE)


def cmd_add(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    if err := _kind_flag_error(ns):
        print(f"error: {err}", file=sys.stderr)
        return 1

    def write(project: Path) -> dict:
        shared_project = None if ns.local else project
        prefix = {PREFERENCE: "P", STANDING_RULE: "R"}.get(ns.kind, "D")
        check = partial(_criterion_error, project, ns) if ns.criterion else None
        entry_id = free_decision_id(shared_project, root, prefix, requested=ns.id,
                                    check=check, validate_overlay=True)
        if ns.kind in (PREFERENCE, STANDING_RULE):
            return add_preference(
                project, summary=ns.summary, role=ns.role, models=ns.model, applies_to=ns.applies_to,
                expires=ns.expires, why=ns.why, node_id=ns.node, preference_id=entry_id,
                supersedes=ns.supersedes, asked=ns.asked, local=ns.local, kind=ns.kind,
            )
        return add_entry(
            project, node_id=ns.node, kind=ns.kind, summary=ns.summary, why_now=ns.why,
            options=[_parse_option(o) for o in ns.option], recommendation=ns.recommendation,
            recommendation_reason=ns.recommendation_reason, default_if_unanswered=ns.default,
            decision_id=entry_id, needed_by=ns.needed_by, asked=ns.asked, local=ns.local,
            criterion=ns.criterion,
        )

    try:
        if ns.local or not full_sha(root, "HEAD"):
            entry = write(root)
            where = decisions_path(root, ns.local)
        else:
            ref = integration_destination(root, coordinator=ns.kind in _AUTHORIZING)
            landed = commit_ledger_entry(root, ref, write, lambda e: f"roadmap: open {ns.kind} {e['id']}")
            if landed.error:
                raise ValueError(landed.error)
            entry, where = landed.entry, landed.where
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    tail = f"; closed {ns.supersedes}" if ns.supersedes else ""
    print(f"added {entry['id']} ({ns.kind}, open){tail} → {where}")
    return 0


def cmd_add_any(ns: argparse.Namespace) -> int:
    """``decisions add``: a lesson goes to ``constraints/review-lessons.md``, any other kind to the ledger."""
    if ns.kind == LESSON:
        return _cmd_add_lesson(ns)
    if ns.example:
        print("error: --example applies only to --kind lesson", file=sys.stderr)
        return 1
    return cmd_add(ns)


def _cmd_add_lesson(ns: argparse.Namespace) -> int:
    """``decisions add --kind lesson``: ``--summary`` is the rule and ``NODE`` the leaf it escaped from."""
    bad = [flag for attr, flag in _LESSON_REFUSED if getattr(ns, attr)]
    if bad:
        print(f"error: --kind lesson does not take {', '.join(bad)}", file=sys.stderr)
        return 1
    return add_lesson_entry(resolve_repo_root(ns), rule=ns.summary, example=ns.example, from_node=ns.node)


def cmd_list_any(ns: argparse.Namespace) -> int:
    """``decisions list``: ``--kind lesson`` prints the review lessons, otherwise the ledger's open entries."""
    if ns.kind != LESSON:
        return cmd_list(ns)
    if ns.json:
        print("error: --kind lesson has no --json output", file=sys.stderr)
        return 1
    return list_lessons(resolve_repo_root(ns))


def cmd_list(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    doc, local_ids, errors = load_merged(root, listed=True)
    if errors:
        for error in errors:
            print(f"decisions.schema: {error}", file=sys.stderr)
        return 1
    prefs, questions = active_preferences(doc), open_questions(doc)
    if ns.json:
        print(json.dumps([{**e, "source": LOCAL if e["id"] in local_ids else SHARED} for e in prefs + questions],
                         indent=2))
        return 0
    if not prefs and not questions:
        print("No open decisions in roadmap/decisions.yaml or roadmap/decisions.local.yaml.")
        return 0
    for e in prefs + questions:   # each entry names its ledger: local wins over shared for the same id
        head, rest = (format_preference(e) if e in prefs else format_open_entry(e)).split("\n", 1)
        print(f"{head}  ({LOCAL if e['id'] in local_ids else SHARED})\n{rest}")
        print()
    return 0


def _require_person(root: Path, decision_id: str) -> str:
    """Require a person at their own terminal before a criterion operation."""
    why = direct_person_refusal(root)
    if why or not sys.stdin.isatty():
        raise ValueError(f"{decision_id} is a person's decision: use your interactive terminal "
                         "or the PM GUI's Status window")
    who = recorder(root)
    if not who:
        raise ValueError("set git user.name and user.email to record a criterion decision")
    return who


def cmd_close(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    try:
        if ns.expect is not None or ns.answer is None:
            _require_person(root, ns.decision_id)
        local, errors = load_local_decisions(root)
        if errors:
            raise ValueError(errors[0])
        target = decision_by_id(local["entries"], ns.decision_id)
        if target:
            return _close_target(root, ns, target, local=True)
        ref = oid = None
        if full_sha(root, "HEAD"):
            # Classify the entry from the committed local integration view. Publication
            # fetches and rechecks the entry after any required person confirmation.
            ref, problem = policy_source(root)
            if problem:
                raise ValueError(problem)
            oid = full_sha(root, ref)
            doc = committed_decisions(root, oid)
        else:
            doc = load_checked_decisions(root) or {"entries": []}
        target = decision_by_id(doc["entries"], ns.decision_id)
        if not target or target["status"] != "open":
            raise ValueError(f"no open decision {ns.decision_id!r} on integration; "
                             "if it was just published elsewhere, fetch and retry")
        if target["kind"] in _AUTHORIZING and (why := role_refusal()):
            raise ValueError(why)
        return _close_target(root, ns, target, ref=ref, oid=oid)
    except (ValueError, EOFError) as e:
        print(f"error: {e or 'no confirmation received'}", file=sys.stderr)
        return 1


def _confirm_criterion(root: Path, target: dict, proposed: str | None, expect: str | None,
                       ref: str | None, oid: str | None) -> tuple[dict | None, str, str]:
    """Validate and display the exact question before collecting or confirming the answer."""
    who = _require_person(root, target["id"])
    material = criterion_material(root, target, oid) if ref else None
    digest = None
    if material:

        def preview(_tree: Path, project: Path) -> None:
            nonlocal digest
            words = proposed or "interactive answer"
            entry = close_shared_criterion(project, target, f"{words} (recorded by {who})",
                                           channel=TERMINAL, recorder=who, ref=ref, expected_material=material,
                                           quote=words, prefilled=proposed is not None, origin=root)
            digest = entry["approval"]["request_digest"]

        preview_ledger_entry(root, oid, preview)
        print(f"Integration: {ref}  Request: {digest}")
    elif expect is not None:
        raise ValueError("--expect needs a shared criterion on integration")
    if material is None:
        material = {"criterion_text": _criterion_text(root, target["node"], target["criterion"])}
    from specy_road.operator_prompt import criterion_card

    card = criterion_card(root, target, material, proposed, digest, ref)
    print(*card["lines"], sep="\n")
    if expect is not None and expect != digest:
        raise ValueError("the criterion request digest differs; inspect the current offer")
    return material, who, _criterion_reply(proposed, target["id"])


def _criterion_reply(proposed: str | None, decision_id: str) -> str:
    """Collect a new answer once or confirm the words supplied on the command line."""
    if proposed is None:
        reply = input("Type accept followed by your answer, or press Enter to cancel: ").strip()
        accepted, _, answer = reply.partition(" ")
        if accepted == "accept" and answer.strip():
            return answer.strip()
    elif proposed:
        print(f"answer: {proposed}")
        if input("Record your words in the ledger? [y/N, Enter cancels] ").strip().lower() == "y":
            return proposed
    raise ValueError(f"nothing recorded; {decision_id} stays open")


def _close_target(root: Path, ns: argparse.Namespace, target: dict, *, local: bool = False,
                  ref: str | None = None, oid: str | None = None) -> int:
    """Confirm a criterion once, then compare its question on each publication attempt."""
    words = ns.answer.strip() if ns.answer is not None else None
    material, who = None, None
    if target.get("criterion"):
        material, who, words = _confirm_criterion(root, target, words, ns.expect, ref, oid)
    elif words is None or ns.expect is not None:
        raise ValueError("ordinary decisions close with --answer; --expect applies only to a shared criterion")
    answer = f"{words} (recorded by {who})" if who else words

    def close(project: Path) -> dict:
        if who and _require_person(root, target["id"]) != who:
            raise ValueError("caller identity changed during confirmation")
        if material and ref:
            return close_shared_criterion(project, target, answer, channel=TERMINAL, recorder=who,
                                          ref=ref, expected_material=material, quote=words,
                                          prefilled=ns.answer is not None, origin=root)
        if material and material["criterion_text"] != _criterion_text(project, target["node"], target["criterion"]):
            raise ValueError("the criterion changed during confirmation")
        doc = read_decisions(decisions_path(project, local))
        if target not in doc["entries"]:
            raise ValueError(f"{ns.decision_id} changed since it was read")
        return close_entry(project, ns.decision_id, answer, local=local,
                           decided_by=OPERATOR if who else None, channel=TERMINAL if who else None)

    result = f"closed {ns.decision_id!r}"
    if ref is None:
        close(root)
    else:
        landed = commit_ledger_entry(root, ref, close, lambda e: f"roadmap: close decision {e['id']}")
        if landed.error:
            raise ValueError(landed.error)
        result = (f"Recorded {ns.decision_id} | {landed.where} @ {landed.commit} | "
                  f"{target['node']} {target['criterion']} answered" if material else result)
    print(result)
    return 0


def cmd_approve_implementation(ns: argparse.Namespace) -> int:
    """Publish a person's selected decision or settle the outstanding claimed leaf."""
    from specy_road.bundled_scripts.review_cli import cmd_operator_decision

    if ns.decision == "accept-with-limits" and (len(ns.node_ids) != 1 or ns.quote is None):
        target = ns.node_ids[0] if ns.node_ids else "NODE_ID"
        root = str(resolve_repo_root(ns).resolve())
        status = shlex.join(["specy-road", "review", "status", target, "--decision", ns.decision, "--repo-root", root])
        record = shlex.join(["specy-road", "approve-implementation", target, "--with-limits", "--expect", "HASH",
                             "--quote", "WORDS", "--session", "LOCATOR", "--repo-root", root])
        print(f"error: --with-limits requires one explicit quoted leaf. Display its own digest: {status}. "
              f"Record its confirming words and session locator: {record}", file=sys.stderr)
        return 2
    if not ns.node_ids:
        if ns.quote is not None or ns.session is not None:
            print("error: a chat decision requires explicit leaf IDs", file=sys.stderr)
            return 2
        from specy_road.bundled_scripts.mark_implementation_reviewed import approve_claimed

        approve_claimed(ns)
        return 0
    root = resolve_repo_root(ns)
    nodes = review_target_nodes(root)
    by_id = RoadmapIndex(nodes).by_id
    for node_id in ns.node_ids:
        if by_id.get(node_id, {}).get("type") == "milestone" or is_milestone(nodes, node_id):
            print(f"error: {node_id} is a milestone. To close the earned milestone immediately, run "
                  + shlex.join(["specy-road", "finish-this-task", "--delegated-close", node_id]), file=sys.stderr)
            return 1
    ref, why = policy_source(root)
    if not ref or integration(ref)[1] != current_branch(root):
        print(f"error: {why or 'publish explicit leaf decisions from the integration checkout'}", file=sys.stderr)
        return 1
    return cmd_operator_decision(ns)


def add_approval_commands(sub, dsub) -> None:
    """Expose the personal approval, standing-rule, policy and deferral commands."""
    from specy_road.bundled_scripts.review_cli import add_accept_policy_parser, add_rule_evidence, cmd_operator_decision
    from specy_road.review_defer_cli import add_parser as add_deferral_parser

    add_accept_policy_parser(dsub)
    add_deferral_parser(dsub, name="accept-deferral")
    rule = dsub.add_parser("apply-rule", help="Apply one existing standing rule to one eligible leaf")
    rule.add_argument("node_ids", metavar="NODE_ID", nargs=1)
    rule.add_argument("--rule", required=True, metavar="ID", help="Open standing-rule decision")
    rule.add_argument("--session", required=True, metavar="LOCATOR", help="Session applying the rule")
    add_rule_evidence(rule)
    add_repo_root_arg(rule)
    rule.set_defaults(func=cmd_operator_decision, decision="accept-with-limits", quote=None, expect=None)

    approval = sub.add_parser("approve-implementation", description="Confirm an outstanding implementation offer. "
                              "Without IDs, decide and attempt the stamp in the claimed checkout. With explicit IDs, "
                              "publish the displayed selection on integration.")
    approval.add_argument("node_ids", nargs="*", metavar="NODE_ID")
    approval.add_argument("--expect", metavar="HASH", help="Require this displayed digest; required for chat")
    approval.add_argument("--quote", metavar="WORDS", help="quote the words that confirm the displayed offer")
    approval.add_argument("--session", metavar="LOCATOR", help="Locator for the quoted confirmation")
    approval.add_argument("--with-limits", action="store_const", dest="decision", const="accept-with-limits",
                          default="approve", help="One quoted leaf only. Display its terms with "
                          "review status NODE_ID --decision accept-with-limits")
    add_repo_root_arg(approval)
    approval.set_defaults(func=cmd_approve_implementation, rule=None, rca=[], alignment=[], limit=[])


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="specy-road")
    sub = p.add_subparsers(dest="cmd", required=True)
    dec = sub.add_parser("decisions", help="Shared decisions published on integration; "
                                           "--kind lesson: review lessons in constraints/review-lessons.md")
    dsub = dec.add_subparsers(dest="decisions_cmd", required=True)

    add_approval_commands(sub, dsub)

    add = dsub.add_parser("add", help="Publish an open question on integration, record a routing preference, or "
                                      "append a review lesson")
    add.add_argument("node", metavar="NODE", nargs="?",
                     help="Roadmap node id this entry belongs to (optional for a preference or standing rule); "
                          "for a lesson, the leaf the defect escaped from")
    add.add_argument("--kind", required=True, choices=["decision", "human-action", PREFERENCE, STANDING_RULE, LESSON])
    add.add_argument("--summary", required=True, help="Plain-words summary; for a preference or standing rule, "
                                                      "the rule; for a lesson, the defect class as a one-line "
                                                      "rule for reviewers")
    add.add_argument("--example", help="Lesson only: one line showing the defect, such as where it escaped")
    add.add_argument("--why", help="Why now and what it blocks (decision); the human's reason (preference); "
                                   "the operator's words, quoted (standing-rule, required)")
    add.add_argument("--option", action="append", metavar="LABEL|EFFECT",
                     help="Repeat for each option (label|effect); decision and human-action")
    add.add_argument("--recommendation")
    add.add_argument("--recommendation-reason")
    add.add_argument("--default", dest="default", help="Default if unanswered")
    add.add_argument("--id", dest="id", help="Entry id (default: next D#; P# for a preference, R# for a "
                                             "standing rule)")
    add.add_argument("--needed-by", help="ISO date by which an answer is needed")
    add.add_argument("--criterion", metavar="A#",
                     help="human-action only: the node's `human:` acceptance criterion this asks a person to "
                          "decide; finish-this-task counts it once a person closes the entry")
    add.add_argument("--asked", help="ISO date when asked or stated (default: today)")
    add.add_argument("--role", choices=ROLES, help="Preference: the role the rule routes")
    add_model_arg(add, append=True,
                  help="Preference: a preferred roster id; repeat, most preferred first. "
                       "Availability is not a preference: set available/paused_until in the roster")
    add.add_argument("--applies-to", action="append", metavar="LEAF_KIND",
                     help="Preference: a leaf kind it covers, such as docs or data; repeat (default: every leaf)")
    add.add_argument("--expires", help="Preference or standing rule: active through this date (YYYY-MM-DD) or "
                                       "until this datetime")
    add.add_argument("--supersedes", metavar="ID", help="Preference: close this open preference in the same write")
    add.add_argument("--local", action="store_true",
                     help="Write the gitignored roadmap/decisions.local.yaml (this clone only, no commit needed) "
                          "instead of roadmap/decisions.yaml; readers merge it over the tracked ledger, local wins")
    add_repo_root_arg(add)
    add.set_defaults(func=cmd_add_any)

    lst = dsub.add_parser("list", help="List active preferences, then open entries ordered by needed-by")
    lst.add_argument("--kind", choices=[LESSON],
                     help="lesson: print every review lesson in constraints/review-lessons.md, in file order")
    add_json_arg(lst)
    add_repo_root_arg(lst)
    lst.set_defaults(func=cmd_list_any)

    close = dsub.add_parser("close", help="Publish an answer on integration; a person can enter a criterion "
                                          "answer at the terminal")
    close.add_argument("decision_id", metavar="ID")
    close.add_argument("--answer", help="Required for an ordinary question; optional for an interactive "
                                        "criterion, where a supplied answer is shown for confirmation")
    close.add_argument("--expect", metavar="HASH", help="Require this shared criterion request digest")
    add_repo_root_arg(close)
    close.set_defaults(func=cmd_close)
    return p


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    ns = build_parser().parse_args(argv)
    raise SystemExit(ns.func(ns))


if __name__ == "__main__":
    main()
