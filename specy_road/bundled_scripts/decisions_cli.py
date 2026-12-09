#!/usr/bin/env python3
"""CLI for ``specy-road decisions add|list|close`` (M11.34; preferences M11.58; standing rules M22.51).

``--kind lesson`` reads and writes project review lessons in ``constraints/review-lessons.md``
(:mod:`specy_road.orchestration.records.review_lessons`), which ``lessons add|list``, its
deprecated alias, also run.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from specy_road.cli_args import add_json_arg, add_model_arg
from specy_road.bundled_scripts.finish_task import TERMINAL, human_criteria
from specy_road.review_caller import direct_person_refusal
from specy_road.review_override import (
    OPERATOR, commit_ledger_entry, decision_lock, integration_preflight, recorder,
)
from specy_road.review_target import full_sha
from specy_road.operator_decision import committed_decisions, criterion_material
from specy_road.orchestration import (
    close_shared_criterion, load_checked_decisions, load_local_decisions, load_merged,
    next_decision_id, read_decisions,
)
from specy_road.roadmap_load import load_roadmap
from specy_road.orchestration import (
    PREFERENCE,
    STANDING_RULE,
    active_preferences,
    add_entry,
    add_preference,
    close_entry,
    decision_by_id,
    decisions_path,
    format_open_entry,
    format_preference,
    open_questions,
)
from specy_road.orchestration import LOCAL, SHARED
from specy_road.orchestration import ROLES
from specy_road.orchestration import (
    LESSONS_REL,
    add_lesson,
    format_lesson,
    lessons_path,
    read_lessons,
)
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


def _reserved_entries(root: Path, project: Path, private: bool) -> dict:
    """IDs already taken in integration or this clone's private overlay."""
    if private:
        doc, _ids, errors = load_merged(root, listed=True)
    else:
        local, errors = load_local_decisions(root)
        shared = read_decisions(decisions_path(project))
        doc = {"entries": shared["entries"] + local.get("entries", [])}
    if errors:
        raise ValueError(errors[0])
    return doc


def cmd_add(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    if err := _kind_flag_error(ns):
        print(f"error: {err}", file=sys.stderr)
        return 1

    def write(project: Path) -> dict:
        doc = _reserved_entries(root, project, ns.local)
        if ns.criterion and (problem := _criterion_error(project, ns, doc)):
            raise ValueError(problem)
        prefix = {PREFERENCE: "P", STANDING_RULE: "R"}.get(ns.kind, "D")
        entry_id = ns.id or next_decision_id(doc, prefix)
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
            ref, error = integration_preflight(root, coordinator=False)
            if error:
                raise ValueError(error)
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


def cmd_close(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    try:
        local, errors = load_local_decisions(root)
        if errors:
            raise ValueError(errors[0])
        target = decision_by_id(local["entries"], ns.decision_id)
        if target:
            return _close_target(root, ns, target, local=True)
        ref = oid = None
        if full_sha(root, "HEAD"):
            ref, error = integration_preflight(root, coordinator=False)
            if error:
                raise ValueError(error)
            oid = full_sha(root, ref)
            doc = committed_decisions(root, oid)
        else:
            doc = load_checked_decisions(root) or {"entries": []}
        target = decision_by_id(doc["entries"], ns.decision_id)
        if not target or target["status"] != "open":
            raise ValueError(f"no open decision {ns.decision_id!r} on integration")
        return _close_target(root, ns, target, ref=ref, oid=oid)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def _confirm_criterion(root: Path, target: dict, answer: str, local: bool,
                       ref: str | None, oid: str | None) -> tuple[dict | None, str]:
    """Check caller and schema before showing the person's criterion and proposed answer."""
    from specy_road.nested_repos_land import in_temp_worktree
    from specy_road.runtime_paths import recorded_project_root

    if not sys.stdin.isatty() or direct_person_refusal(root):
        raise ValueError(f"{target['id']} is a person's decision: use your interactive terminal "
                         "or the PM GUI's Status window")
    who = recorder(root)
    if not who:
        raise ValueError("set git user.name and user.email to record a criterion decision")
    material = None
    if not ref:
        text = _criterion_text(root, target["node"], target["criterion"])
    else:
        material = criterion_material(root, target, oid)
        text = material["criterion_text"]

        def preview(tree: Path) -> None:
            close_shared_criterion(recorded_project_root(tree) or tree, target, f"{answer} (recorded by {who})",
                                   channel=TERMINAL, recorder=who, ref=ref, expected_material=material, quote=answer)

        with decision_lock(root):
            try:
                problem = in_temp_worktree(root, oid, preview)
            except ValueError as e:
                raise ValueError(f"{e}; review and publish `specy-road upgrade --only schemas` on integration") from e
        if problem:
            raise ValueError(problem)
    print(f"node: {target['node']}\n{target['criterion']}: {text}\nanswer: {answer}")
    where = "private" if local else "shared integration"
    if input(f"Record your words in the {where} ledger? [y/N] ").strip().lower() != "y":
        raise ValueError(f"nothing recorded; {target['id']} stays open")
    return material, who


def _close_target(root: Path, ns: argparse.Namespace, target: dict, *, local: bool = False,
                  ref: str | None = None, oid: str | None = None) -> int:
    """Confirm a criterion once, then compare its question on each publication attempt."""
    answer = ns.answer.strip()
    material, who = None, None
    if target.get("criterion"):
        material, who = _confirm_criterion(root, target, ns.answer.strip(), local, ref, oid)
        answer += f" (recorded by {who})"

    def close(project: Path) -> dict:
        if material:
            if direct_person_refusal(root) or recorder(root) != who:
                raise ValueError("caller identity changed during confirmation")
            return close_shared_criterion(project, target, answer, channel=TERMINAL, recorder=who,
                                          ref=ref, expected_material=material, quote=ns.answer.strip())
        doc = read_decisions(decisions_path(project, local))
        if target not in doc["entries"]:
            raise ValueError(f"{ns.decision_id} changed since it was read")
        return close_entry(project, ns.decision_id, answer, local=local,
                           decided_by=OPERATOR if who else None, channel=TERMINAL if who else None)

    if ref is None:
        close(root)
    else:
        landed = commit_ledger_entry(root, ref, close, lambda e: f"roadmap: close decision {e['id']}")
        if landed.error:
            raise ValueError(landed.error)
    print(f"closed {ns.decision_id!r}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="specy-road")
    sub = p.add_subparsers(dest="cmd", required=True)
    dec = sub.add_parser("decisions", help="Shared decisions published on integration; "
                                           "--kind lesson: review lessons in constraints/review-lessons.md")
    dsub = dec.add_subparsers(dest="decisions_cmd", required=True)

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

    close = dsub.add_parser("close", help="Publish the answer to a shared entry on integration; an entry with a criterion closes only "
                                          "at a person's interactive terminal, after a y/N prompt")
    close.add_argument("decision_id", metavar="ID")
    close.add_argument("--answer", required=True,
                       help="The answer; for an entry with a criterion, shown to you with the criterion for y/N, "
                            "then recorded with your git identity")
    add_repo_root_arg(close)
    close.set_defaults(func=cmd_close)
    return p


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    ns = build_parser().parse_args(argv)
    raise SystemExit(ns.func(ns))


if __name__ == "__main__":
    main()
