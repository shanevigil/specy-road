#!/usr/bin/env python3
"""Close the implementation review gate for the current feature branch.

Recorded agent reviews or a published operator decision can satisfy the leaf gate.
A direct terminal decision settles only the findings and shortfall presented to the
operator. Publication on integration precedes the independent registry stamp.
The registry commit records the actual agent reviews and review tally.

With a milestone id it closes that milestone's full review instead: the same gate
at the integration tip, then the milestone and the stale ancestors above it are
set Complete in one roadmap commit (``policy.milestone_full_review``).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, suppress
from datetime import datetime, timedelta
from pathlib import Path

from specy_road.cli import run as run_command, warn_renamed
from specy_road.cli_entry import run_reporting
from specy_road.clock import utc_now_iso
from specy_road.errors import SpecyError
from specy_road.worktree_delete_set import common_dir
from specy_road.git_changed_paths import ordinary_blob_paths
from specy_road.git_subprocess import git_code, git_root, git_run, git_text, is_worktree_root, run_bytes
from specy_road.merged_branch import merged_into
from specy_road.nested_repos import checked_out_in
from specy_road.operator_decision import committed_claim, committed_yaml, integration, offer_bound_here
from specy_road.orchestration import (
    DECISIONS_REL, committed_decisions, decision_publication_commit, project_root_from_worktree, role_refusal,
)
from specy_road.review_policy_pin import policy_source
from specy_road.review_gate import (
    GateResult,
    commit_trailers,
    evaluate_gate,
    review_required,
    reviewer_reasons,
    trial_merge_or_exit,
)
from specy_road.orchestration_config import has_agent_reviewers
from specy_road.review_caller import direct_person_refusal
from specy_road.review_override import (
    blocks_to_settle, outcome_applies, outcome_group, over_block_preflight, record_over_block,
    settle_lines, tier_permission_problem,
)
from specy_road.review_tally import tally_trailers
from specy_road.review_target import (
    AGENT_GATE_AUTHORITY, current_stamp, full_sha, is_milestone, milestone_close_problem, receipt_authority, resolve_target_or_exit,
    review_target_nodes,
)
from specy_road import safe_write
from specy_road.review_files import HUMAN, project_of, review_path, reviews_dir
from specy_road import review_lock
from specy_road.feature_rm_registry import resolve_feature_rm_registry_context
from specy_road.finish_ancestor_rollup import complete_reviewed_milestone
from specy_road.generated_files import GENERATED_COMMITTED, unstageable_generated_files
from specy_road.registry_yaml import registry_path, write_registry
from specy_road.runtime_paths import add_repo_root_arg, project_prefix, resolve_repo_root
from specy_road.repo_lock import RepoLockTimeout, pickup_finish_lock
from specy_road.repo_ops import assert_working_tree_clean, current_branch


DELEGATED_HELP = (
    "Uses the review policy the person set. It records no decision by a person; a chat reply is never a "
    "delegation. Record a chat approval with approve-implementation --quote. Workers and reviewers never "
    "run this switch."
)
LEAF_MARK = "finish-this-task --delegated-mark-for-closure"
OLD_MARK = "mark-implementation-reviewed"
#: The last line of a successful leaf or batch mark: the stamp is not a landing.
NOT_LANDED = ("NOT LANDED YET: the mark merged and pushed nothing; land each marked leaf with "
              "specy-road finish-this-task in its checkout.")


def _summary_path(root: Path, node_id: str) -> Path:
    return root / "work" / f"implementation-summary-{node_id}.md"


def extract_walkthrough(text: str) -> str | None:
    """Return body under a Markdown 'Walkthrough' heading, if present."""
    lines = text.splitlines()
    start: int | None = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if re.match(r"^#{1,2}\s+walkthrough\s*$", stripped, re.IGNORECASE):
            start = i + 1
            break
    if start is None:
        return None
    out: list[str] = []
    for line in lines[start:]:
        if re.match(r"^#{1,2}\s+\S", line) and not re.match(
            r"^#{1,2}\s+walkthrough\s*$", line.strip(), re.IGNORECASE
        ):
            break
        out.append(line)
    body = "\n".join(out).strip()
    return body or None


def _show_walkthrough(walkthrough: str | None) -> None:
    """Print the optional account supplied with the local implementation summary."""
    print(walkthrough or "(No ## Walkthrough section in the summary file.)")


def _run_interactive_menu(walkthrough: str | None) -> bool:
    """Return whether the operator accepts stamping the earned result."""
    print()
    print("-" * 60)
    print("[w] Show Walkthrough section only")
    print("[a] Accept — stamp the passing gate")
    print("[q] Quit without accepting")
    print("-" * 60)
    while True:
        try:
            ch = input("Choice [w/a/q]: ").strip().lower()
        except EOFError:
            print("", file=sys.stderr)
            return False
        if ch == "q":
            return False
        if ch == "a":
            return True
        if ch == "w":
            _show_walkthrough(walkthrough)
            continue
        print("  Enter w, a, or q.", file=sys.stderr)


def _load_summary_text(
    root: Path,
    args: argparse.Namespace,
    spath: Path,
) -> str:
    if spath.is_file():
        return spath.read_bytes().decode("utf-8")
    if args.allow_missing_summary:
        print(
            f"warning: missing {spath.relative_to(root)} — proceeding due to "
            "--allow-missing-summary.",
            file=sys.stderr,
        )
        return ""
    print(
        f"error: implementation summary not found: {spath}",
        file=sys.stderr,
    )
    print(
        "  Create this file (see docs/dev-workflow.md) or use --allow-missing-summary for emergencies."
        if args.operation != "approve-implementation" else "  Create the implementation summary before approval.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _display_summary(root: Path, path: Path, text: str) -> list[dict]:
    """Label the bytes being shown and keep their audit digest separate from the decision."""
    raw = text.encode("utf-8")
    head = full_sha(root, "HEAD")
    committed = run_bytes(["show", f"{head}:./{path.relative_to(root).as_posix()}"], root)
    label = (f"executor’s committed account at {head}" if committed.ok and committed.out == raw
             else "executor’s local account, uncommitted")
    print(f"{label} ({path.resolve()}):")
    print(text, end="")
    print()
    return [{"source_class": label, "byte_digest": hashlib.sha256(raw).hexdigest()}]


def _accept_stamp(args: argparse.Namespace, walkthrough: str | None) -> bool:
    if sys.stdin.isatty() and not args.yes:
        return _run_interactive_menu(walkthrough)
    if args.yes:
        return True
    remedy = (f"finish-this-task --delegated-close {shlex.quote(args.node_id)} to close the earned milestone immediately"
              if args.node_id else f"{LEAF_MARK} to stamp the passing gate without the interactive menu")
    print(
        f"error: not a TTY — run specy-road {remedy}.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _commit_registry_approved(root: Path, codename: str, reg: dict, trailers: list[str]) -> None:
    now = utc_now_iso()
    for e in reg.get("entries", []):
        if e.get("codename") == codename:
            # A fresh stamp needs a registry diff even if both marks fall in the same second.
            if e.get("implementation_review_at") == now:
                now = (datetime.fromisoformat(now) + timedelta(seconds=1)).isoformat()
            e["implementation_review"] = "approved"
            e["implementation_review_at"] = now
            break
    path = registry_path(root)
    before = path.read_bytes()
    rel = str(path.relative_to(root))
    message = f"chore(rm-{codename}): mark implementation reviewed"
    if trailers:
        message += "\n\n" + "\n".join(trailers)
    write_registry(path, reg)
    try:
        # A path-limited commit stages the tracked file in Git's temporary index.
        git_run(root, "commit", "--only", "-m", message, "--", rel)
    except (subprocess.CalledProcessError, OSError):
        safe_write.write(root, path, before)
        raise
    print(f"[ok] registry: implementation_review -> approved ({now})")
    print("[ok] committed registry update")
    print("Next: " + shlex.join(["specy-road", "finish-this-task", "--repo-root", str(root.resolve())]))



def _print_gate(gate: GateResult) -> None:
    print(f"Review policy: {gate.summary()} (commit {gate.commit})")
    for a in gate.approvals + gate.blocks:
        print(f"  {a.review.path.name}: {a.verdict} by {a.model} ({a.family})")
    for problem in gate.problems() if not gate.passed else []:
        print(f"  - {problem}")
    print()


def _refuse_linked_handoff(root: Path, node_id: str) -> None:
    """A symlink at ``work``, ``work/reviews`` or the node directory refuses before the gate is read."""
    d = reviews_dir(root, node_id)
    try:
        safe_write.check(project_of(d), d, safe_write.DIRECTORY)
    except safe_write.SafeWriteError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from None


def _show_decision(root: Path, node: dict, gate: GateResult, branch: str) -> None:
    """Render the candidate and the precise settlement before accepting any input."""
    group = outcome_group(root, [(gate.settlement_approval, [], gate)], "approve")
    print(*group["lines"][:-1], sep="\n")
    item, = group["request"]["items"]
    base = item.get("registration_commit") or item["material"]["project"]
    diff = run_bytes(["diff", "--no-ext-diff", "--no-textconv", "--no-color",
                      base, gate.commit, "--"], root)
    if not diff.ok:
        print(f"error: cannot display the committed change: {diff.message}", file=sys.stderr)
        raise SystemExit(1)
    print(diff.out.decode("utf-8", errors="backslashreplace"))
    eligible = [f"{entry['id']} ({entry.get('family') or entry['id']})"
                for entry, why in reviewer_reasons(root, node, gate, branch) if why is None]
    print("Eligible agent reviewers:", ", ".join(eligible) or "none")
    print(*settle_lines(root, gate, blocks_to_settle(root, gate, gate.commit)), sep="\n")
    print(shlex.join(["specy-road", "approve-implementation", "--repo-root", str(root.resolve()),
                      "--expect", gate.settlement_digest]))


def _read_reason(root: Path, node: dict, gate: GateResult, walkthrough: str | None) -> str:
    """Collect a single response to the displayed decision offer."""
    words = (gate.blocks or has_agent_reviewers(gate.config, node["id"])
             or tier_permission_problem(root, node, gate.integration_oid))
    try:
        prompt = "accept <your reason>" if words else "accept"
        while (reply := input(f"Type '{prompt}' to decide, w for walkthrough, or q to quit: ").strip()) == "w":
            _show_walkthrough(walkthrough)
    except EOFError:
        return ""
    if reply in ("", "q"):
        return ""
    verb, _, reason = reply.partition(" ")
    if verb != "accept" or (words and not reason.strip()):
        print("error: enter accept followed by your own words for this decision" if words else
              "error: enter accept to confirm the displayed decision", file=sys.stderr)
        raise SystemExit(1)
    return reason.strip() or verb


def _record_over_block(
    root: Path, node: dict, gate: GateResult, ref: str, reason: str, branch: str, provenance: list, operation: str
) -> GateResult:
    """Publish the settlement on integration and return the independently evaluated gate."""
    rec = record_over_block(root, node, gate, ref, reason, branch,
                            session=f"{operation} {utc_now_iso()}", provenance=provenance)
    landed = rec.landed
    if landed.error or landed.entry is None:
        remedy = shlex.join(["specy-road", "review", "status", node["id"], "--repo-root", str(root.resolve())])
        print(f"error: {landed.error}\n  Nothing was recorded. Inspect the current offer: {remedy}", file=sys.stderr)
        raise SystemExit(1)
    print(f"[ok] decision {landed.entry['id']} committed on {landed.where} as {landed.commit}; wrote {rec.marker}")
    gate = rec.gate
    if not gate.passed:
        for problem in gate.problems():
            print(f"  - {problem}", file=sys.stderr)
        print(f"error: decision {landed.entry['id']} is recorded on {landed.where}, but the review gate is still not "
              "met; the registry was not stamped.", file=sys.stderr)
        raise SystemExit(1)
    return gate


@contextmanager
def _leaf_lock(root: Path, node_id: str):
    """Hold the evidence stable for one read or write, releasing it before terminal input."""
    try:
        with review_lock.review_run_lock(reviews_dir(root, node_id), wait=review_lock.FILING_WAIT):
            yield
    except review_lock.ReviewRunBusy:
        raise SpecyError(review_lock.filing_busy(node_id), 1) from None
    except safe_write.SafeWriteError as exc:
        raise SpecyError(str(exc), 1) from None


def _decide_leaf(
    root: Path, node: dict, gate: GateResult, branch: str, expect: str | None, walkthrough: str | None,
    provenance: list, operation: str,
) -> tuple[GateResult | None, str | None]:
    """Return the re-evaluated gate or the outstanding reason a decision cannot settle it."""
    with _leaf_lock(root, node["id"]):
        # Retain the historical refusal for a linked legacy record before offering a terminal decision.
        legacy = review_path(root, node["id"], HUMAN)
        safe_write.check(project_of(legacy.parent), legacy)
        assert_working_tree_clean(root, except_work=True)
        gate, ref, why = over_block_preflight(root, node, gate, branch)
        if why or ref is None:
            return None, why
        _show_decision(root, node, gate, branch)
        if expect is not None and expect != gate.settlement_digest:
            return None, f"the request digest differs; current offer: {gate.settlement_digest}"
    reason = _read_reason(root, node, gate, walkthrough)
    if not reason:
        print("Aborted (nothing recorded).")
        raise SystemExit(0)
    with _leaf_lock(root, node["id"]):
        assert_working_tree_clean(root, except_work=True)
        return _record_over_block(root, node, gate, ref, reason, branch, provenance, operation), None


def _refuse_unmet(args: argparse.Namespace, node: dict, gate: GateResult, block_branch: str | None,
                  withheld: str | None) -> None:
    """Exit 1 naming what can still close the gate; ``block_branch``: a leaf's branch while a counted block stands."""
    print(
        "error: the review gate is not met, so the implementation cannot be marked reviewed.\n"
        f"  Inspect: specy-road review status {node['id']}\n"
        f"  Reviewers read: specy-road review packet {node['id']}\n"
        f"  Record each review: specy-road review record {node['id']} --model <id> "
        "--verdict pass|block --file <notes.md>",
        file=sys.stderr,
    )
    if args.operation == "delegated" and args.node_id:
        print("  --delegated-close closes a milestone only after its full review gate is met.", file=sys.stderr)
    elif args.yes:
        switch = "--yes" if args.operation == OLD_MARK else "--delegated-mark-for-closure"
        print(f"  {switch} only stamps a gate satisfied by agent reviews or a published decision.", file=sys.stderr)
    if block_branch:
        print(f"  Inspect the current decision and its command with specy-road review status {node['id']}. "
              f"For a direct decision run specy-road approve-implementation in the {block_branch} checkout. "
              f"To record the displayed offer, set DIGEST, QUOTE and LOCATOR and run: "
              f'specy-road approve-implementation {shlex.quote(node["id"])} '
              '--expect "$DIGEST" --quote "$QUOTE" --session "$LOCATOR"',
              file=sys.stderr)
    if withheld:
        print(f"  Decision withheld: {withheld}", file=sys.stderr)
    if gate.config.get("policy", {}).get("signed_reviews"):
        print("  signed_reviews requires an eligible agent signer. Configure one and file its signed review, "
              "or explicitly change the review policy.", file=sys.stderr)
    raise SystemExit(1)


def _gate_or_decision(
    root: Path,
    args: argparse.Namespace,
    node: dict,
    *,
    branch: str | None,
    walkthrough: str | None,
    provenance: list | None = None,
    commit: str | None = None,
) -> GateResult:
    """Stamp an earned result or settle the displayed leaf outcome in a direct terminal."""
    _refuse_linked_handoff(root, node["id"])
    gate = evaluate_gate(
        root,
        node,
        commit or resolve_target_or_exit(root, node["id"], "HEAD").commit,
        branch=branch,
    )
    _print_gate(gate)
    if gate.passed:
        if args.operation == "approve-implementation":
            raise SpecyError(f"the gate already passes; run specy-road {LEAF_MARK} in the claimed checkout.", 1)
        if args.expect is not None and not any(d.get("request_digest") == args.expect for d in gate.settlements):
            print("error: the request digest differs; inspect the current gate", file=sys.stderr)
            raise SystemExit(1)
        if not args.yes and sys.stdin.isatty() and (reason := direct_person_refusal(root)):
            command = f"finish-this-task --delegated-close {args.node_id}" if args.node_id else LEAF_MARK
            raise SpecyError(f"{reason}; for an earned gate use specy-road {command}", 1)
        if not _accept_stamp(args, walkthrough):
            print("Aborted (registry unchanged).")
            raise SystemExit(0)
        return gate
    interactive = sys.stdin.isatty() and not args.yes
    agent = direct_person_refusal(root) if interactive else None   # a terminal is not enough: whose it is
    if agent:
        print(f"error: an operator decision here is a person's own: {agent}", file=sys.stderr)
        interactive = False
    withheld = None
    if args.operation == "approve-implementation" and not sys.stdin.isatty():
        withheld = "a direct decision requires a person's interactive terminal"
    if interactive and branch:
        decided, withheld = _decide_leaf(root, node, gate, branch, args.expect, walkthrough, provenance or [], args.operation)
        if decided is not None:
            return decided
    _refuse_unmet(args, node, gate, branch, withheld)


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road mark-implementation-reviewed`` parser."""
    p = argparse.ArgumentParser(
        description=(
            "Close the implementation review gate: require review records under "
            "work/reviews/<NODE_ID>/ that satisfy roadmap/orchestration.yaml at the "
            "commit under review, or publish a decision and stamp the passing gate in roadmap/registry.yaml."
        ),
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help=(
            "Never prompt: stamp only when agent reviews or published decisions already "
            "satisfy roadmap/orchestration.yaml."
        ),
    )
    p.add_argument(
        "--sign-key",
        metavar="PATH",
        help="Deprecated. Sign an agent review with review record --sign-key PATH.",
    )
    p.add_argument("--recorded-batch", metavar="FULL_OID",
                   help="With --yes, stamp each checked-out claim in this published leaf decision group.")
    p.add_argument("--expect", metavar="HASH", help="Require this exact leaf decision offer.")
    p.add_argument(
        "--allow-missing-summary",
        action="store_true",
        help="Allow stamping when the implementation summary file is missing (loud warning).",
    )
    p.add_argument("node_id", nargs="?", help="A milestone id: close its full review at the integration tip and set "
                   "it Complete (policy.milestone_full_review). Without it, the current feature branch's leaf.")
    add_repo_root_arg(p)
    return p


def _close_milestone(root: Path, args: argparse.Namespace, node_id: str) -> None:
    """Pass the milestone's gate at the integration tip, then commit its Complete status."""
    from specy_road.roadmap_load import compute_rollup_status, load_roadmap

    if args.operation == OLD_MARK:
        _require_enabled_gate(root)  # legacy no-op precedes even target resolution
        nodes = load_roadmap(root)["nodes"]
    else:
        nodes = review_target_nodes(root)
    node = next((n for n in nodes if n.get("id") == node_id), None)
    if node is None:
        print(f"error: unknown node id: {node_id}", file=sys.stderr)
        raise SystemExit(1)
    if not is_milestone(nodes, node_id):
        if args.operation == "delegated":
            raise SpecyError(f"{node_id} is a leaf; run specy-road {LEAF_MARK} without an ID in its claimed "
                            "checkout, followed by specy-road finish-this-task.", 1)
        print(f"error: {node_id} is not a milestone (no leaf children); a leaf is marked reviewed from its "
              "feature branch, without a node id.", file=sys.stderr)
        raise SystemExit(1)
    if args.operation == "delegated":
        _require_enabled_gate(root)
    leaf_rollup = compute_rollup_status(nodes).get(node_id)
    if leaf_rollup != "Complete":
        print(f"error: {node_id} still has unfinished leaves ({leaf_rollup}); its full review "
              "closes it only after the last one lands.", file=sys.stderr)
        raise SystemExit(1)
    target = resolve_target_or_exit(root, node_id)
    if why := milestone_close_problem(root, target):   # before showing the offer
        print(f"error: {why}", file=sys.stderr)
        raise SystemExit(1)
    print(f"Milestone full review — [{node_id}] at {target.ref}\n")
    gate = _gate_or_decision(root, args, node, branch=None, walkthrough=None, commit=target.commit)
    assert_working_tree_clean(root, except_work=True)
    changed = complete_reviewed_milestone(root, node_id)   # the checks above make its ValueError unreachable
    if not changed:
        print(f"{node_id} is already Complete; nothing to commit.")
        return
    _refresh_generated(root)
    refused = set(unstageable_generated_files(root))
    paths = changed + [n for n in GENERATED_COMMITTED if n not in refused and (root / n).exists()]
    message = f"roadmap: {node_id} full review gate met; status -> Complete"
    trailers = commit_trailers(gate)
    if trailers:
        message += "\n\n" + "\n".join(trailers)
    git_run(root, "add", *paths)
    git_run(root, "commit", "-m", message, "--", *paths)
    print(f"[ok] committed {node_id} -> Complete")


def _refresh_generated(root: Path) -> None:
    """validate, export and digest, in this process: the generated files follow the status.

    As in finish. A failing one has printed why; stop before anything is staged or committed.
    """
    for command in ("validate", "export", "digest"):
        if status := run_command([command, "--repo-root", str(root)]):
            print(f"error: specy-road {command} exited {status}; nothing was committed.",
                  file=sys.stderr)
            raise SystemExit(1)


def main(argv: list[str] | None = None) -> None:
    """Close the implementation review. A command error is printed once and exits with its code."""
    run_reporting(lambda: _mark(argv))


def _mark(argv: list[str] | None) -> None:
    parser = build_parser()
    arguments = sys.argv[1:] if argv is None else argv
    try:
        args = parser.parse_args(arguments)
    except SystemExit:
        _warn_mark(argparse.Namespace(node_id=None, yes="--yes" in arguments,
                                      recorded_batch="" if "--recorded-batch" in arguments else None))
        raise
    args.operation = OLD_MARK
    _warn_mark(args)
    if args.sign_key is not None and args.recorded_batch is None:
        print("error: mark --sign-key is deprecated. File an eligible agent’s signed evidence with "
              "specy-road review record --sign-key PATH.", file=sys.stderr)
        raise SystemExit(1)
    if args.expect is not None and (args.yes or args.node_id):
        build_parser().error("--expect applies to a direct leaf decision only")
    if args.recorded_batch is not None:
        if (not args.yes or args.node_id or args.expect is not None or args.sign_key is not None
                or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", args.recorded_batch)):
            parser.error("--recorded-batch requires --yes and a full commit OID, without a node or --expect")
    _run_mark(args)


def _warn_mark(args: argparse.Namespace) -> None:
    """Identify the legacy act without printing any supplied free text."""
    old = OLD_MARK
    milestone = args.node_id if args.node_id and re.fullmatch(r"M[0-9]+(?:\.[0-9]+)*", args.node_id) else "MILESTONE_ID"
    if args.node_id:
        old += " " + milestone
    if args.yes:
        old += " --yes"
    if args.recorded_batch is not None:
        warn_renamed(old + " --recorded-batch FULL_OID", LEAF_MARK + " --recorded-batch FULL_OID")
    elif args.node_id:
        warn_renamed(old, f"finish-this-task --delegated-close {milestone}",
                     detail="" if args.yes else "The replacement closes immediately; quitting the old menu writes nothing.")
    elif args.yes:
        warn_renamed(old, LEAF_MARK)
    else:
        warn_renamed(old, "review status", detail="Use approve-implementation for a person's decision or "
                     f"{LEAF_MARK} for an earned mark; quitting the old menu writes nothing.")


def approve_claimed(args: argparse.Namespace) -> None:
    """Show the claimed leaf's offer, publish its confirmation and attempt its stamp."""
    from specy_road.bundled_scripts.review_cli import cmd_operator_decision

    root = resolve_repo_root(args)
    ref, why = policy_source(root)
    if not ref:
        raise SpecyError(why or "cannot resolve integration; inspect review status", 1)
    try:
        node, _, _ = committed_claim(root, ref, branch=current_branch(root))
    except ValueError as exc:
        raise SpecyError(f"{exc}; inspect claims with specy-road review status", 1) from None
    args.node_ids = [node["id"]]
    raise SystemExit(cmd_operator_decision(args))


def add_delegated_args(parser: argparse.ArgumentParser) -> None:
    """Add the mutually exclusive, non-landing finish operations."""
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--delegated-mark-for-closure", action="store_true",
                       help="Mark the claimed leaf or a recorded batch for closure. " + DELEGATED_HELP)
    modes.add_argument("--delegated-close", metavar="MILESTONE_ID",
                       help="Close an earned milestone immediately. " + DELEGATED_HELP)
    parser.add_argument("--recorded-batch", metavar="FULL_OID",
                        help="With --delegated-mark-for-closure, stamp the published group.")
    parser.add_argument("--allow-missing-summary", action="store_true",
                        help="Allow delegated leaf or batch marking without an implementation summary (warns).")
    parser.add_argument("node_id", nargs="?", help=argparse.SUPPRESS)


def dispatch_finish_review(args: argparse.Namespace, argv: list[str]) -> bool:
    """Handle delegated operations before ordinary finish acquires its landing lock."""
    if not (args.delegated_mark_for_closure or args.delegated_close is not None or args.node_id is not None
            or args.recorded_batch is not None or args.allow_missing_summary):
        return False
    # Parsing the delegated grammar alone rejects explicitly supplied finish options,
    # including values equal to ordinary finish defaults and accepted option abbreviations.
    parser = argparse.ArgumentParser(prog="specy-road finish-this-task")
    add_delegated_args(parser)
    add_repo_root_arg(parser)
    parser.parse_args(argv)
    if args.recorded_batch is not None and (
        not args.delegated_mark_for_closure or args.node_id
        or not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", args.recorded_batch)
    ):
        parser.error("--recorded-batch requires --delegated-mark-for-closure and a full commit OID, without a node")
    if args.allow_missing_summary and not args.delegated_mark_for_closure:
        parser.error("--allow-missing-summary requires --delegated-mark-for-closure")
    if args.node_id is not None:
        if is_milestone(review_target_nodes(resolve_repo_root(args)), args.node_id):
            raise SpecyError(f"specy-road finish-this-task --delegated-close {shlex.quote(args.node_id)} "
                            "immediately closes the earned milestone.", 1)
        parser.error("mark a leaf without a positional ID in its claimed checkout")
    if args.delegated_close is not None and not args.delegated_close.strip():
        parser.error("--delegated-close requires a milestone ID")
    args.operation = "delegated"
    args.yes = True
    args.expect = None
    args.node_id = args.delegated_close
    _run_mark(args)
    if args.delegated_close is None:   # --delegated-close commits the milestone's Complete
        print(NOT_LANDED)
    return True


def _require_enabled_gate(root: Path) -> None:
    """Report the disabled-gate no-op before performing a review operation."""
    if not review_required(root):
        print(
            "require_implementation_review_before_finish is not enabled in roadmap/git-workflow.yaml, "
            "so the review gate is not enforced at finish-this-task — nothing to do.",
            file=sys.stderr,
        )
        print(
            "When disabled, use specy-road finish-this-task directly after implementation; it lands "
            "without reviews. To enforce them, set require_implementation_review_before_finish: true.",
        )
        raise SystemExit(0)


def _run_mark(args: argparse.Namespace) -> None:
    root = resolve_repo_root(args)
    if args.recorded_batch is not None:
        _stamp_recorded_batch(root, args)
        return

    if args.node_id:
        _close_milestone(root, args, args.node_id)
        if args.operation == "delegated":
            print(AGENT_GATE_AUTHORITY)
        return

    _require_enabled_gate(root)
    branch = current_branch(root)
    if not branch.startswith("feature/rm-"):
        print(
            f"error: current branch '{branch}' is not a roadmap feature branch "
            "(expected feature/rm-<codename>).",
            file=sys.stderr,
        )
        raise SystemExit(1)

    _, _, entry, nodes = resolve_feature_rm_registry_context(root, branch)
    node_id = entry["node_id"]
    node = next(n for n in nodes if n["id"] == node_id)

    if args.yes and args.operation == "delegated":
        from specy_road.operator_prompt import applicable_leaf_receipt

        target = resolve_target_or_exit(root, node_id, "HEAD")
        gate = evaluate_gate(root, node, target.commit, branch=branch)
        if gate.integration_oid and (published := applicable_leaf_receipt(root, gate.integration_oid, node, gate, None)):
            _stamp_recorded_batch(root, argparse.Namespace(**{**vars(args), "recorded_batch": published}), [node_id])
            return

    trial_merge_or_exit(root)   # before showing the offer
    spath = _summary_path(root, node_id)
    summary_text = _load_summary_text(root, args, spath)

    print(f"Implementation review — [{node_id}]")
    print(f"Summary file: {spath.relative_to(root)}\n")
    provenance = []
    if summary_text and sys.stdin.isatty() and not args.yes:
        provenance = _display_summary(root, spath, summary_text)

    walkthrough = extract_walkthrough(summary_text) if summary_text else None
    gate = _gate_or_decision(
        root, args, node, branch=entry.get("branch"),
        walkthrough=walkthrough,
        provenance=provenance,
    )

    if gate.settlements:
        receipt = gate.settlements[-1]
        _stamp_recorded_batch(root, argparse.Namespace(**{**vars(args), "recorded_batch": receipt["publication"]}),
                              [node_id])
        return
    with pickup_finish_lock(root, operation="mark implementation reviewed", timeout=0), _leaf_lock(root, node_id):
        status = _stamp_leaf(root, node_id, branch, args)
    if args.operation == "delegated":
        print(f"{node_id}: {status}")
        print(AGENT_GATE_AUTHORITY)


def _published_members(root: Path, oid: str) -> list[dict]:
    """Read a complete group introduced by a reachable ledger-only integration commit."""
    configured = committed_yaml(root, "HEAD", "roadmap/git-workflow.yaml").get("remote") or "origin"
    if configured in (git_text(["remote"], root) or "").splitlines():
        code, why = git_code(["fetch", "--", configured], root)
        if code:
            raise ValueError(f"git fetch {configured} failed: {why}")
    ref, problem = policy_source(root)
    if ref and ref.startswith("refs/remotes/"):
        remote, branch = integration(ref)
        code, why = git_code(["fetch", "--", remote, f"refs/heads/{branch}:{ref}"], root)
        if code:
            raise ValueError(f"git fetch {remote} {branch} failed: {why}")
        ref, problem = policy_source(root)
    if not ref or full_sha(root, oid) != oid or not merged_into(root, oid, ref):
        raise ValueError(problem or f"{oid} is not a commit reachable from authoritative integration")
    parents = (git_text(["show", "-s", "--format=%P", oid], root) or "").split()
    ledger = project_prefix(root) + DECISIONS_REL.as_posix()
    if len(parents) != 1 or ordinary_blob_paths(root, parents[0], oid) != [ledger]:
        raise ValueError(f"{oid} is not a ledger-only publication")
    before = committed_decisions(root, parents[0])["entries"]
    after = committed_decisions(root, oid)["entries"]
    members = after[len(before):]
    if after[:len(before)] != before or not members:
        raise ValueError(f"{oid} did not append an immutable decision group")
    _verify_group(root, oid, ref, members)
    if any(decision_publication_commit(root, ref, entry) != oid or entry["approval"]["observed_oid"] != parents[0]
           for entry in members):
        raise ValueError(f"{oid} is not the integration publication of the confirmed group")
    return members


def _receipt_registration(root: Path, oid: str, node: dict, approval: dict, registration: str | None):
    """Resolve a pre-trailer registration for the newer sign-off action."""
    if registration is None and approval["action"] == "leaf-signoff":
        from specy_road.operator_decision import claim_introduction

        return claim_introduction(root, oid, node["id"], approval["claim_branch"])
    return registration


def _verify_group(root: Path, oid: str, ref: str, members: list[dict]) -> None:
    """Check every member before resolving or writing any worktree."""
    approvals = [member.get("approval", {}) for member in members]
    if (len({a.get("action") for a in approvals}) != 1
            or any(a.get("action") not in {"leaf-outcome", "leaf-signoff"} or not a.get("claim_branch") for a in approvals)
            or len({a.get("request_digest") for a in approvals}) != 1
            or len({a.get("claim_branch") for a in approvals}) != len(members)):
        raise ValueError(f"{oid} did not introduce exactly one typed leaf-outcome group")
    confirmation = {(a["quote"], a["recorder"], a["locator"], a["observed_oid"], a["effect"]["disposition"],
                     entry["channel"]) for a, entry in zip(approvals, members, strict=True)}
    if len(confirmation) != 1:
        raise ValueError(f"{oid} contains inconsistent confirmations for the recorded group")
    request = approvals[0].get("request", {})
    if len(request.get("items", [])) != len(members):
        raise ValueError(f"{oid} did not introduce the full recorded group")
    for approval, item, entry in zip(approvals, request["items"], members, strict=True):
        if (item["material"].get("node") != entry["node"] or item["item_key"] != approval["node_key"]
                or not offer_bound_here(root, ref, oid, approval, item["material"])):
            raise ValueError(f"{entry['id']} belongs to a different project or integration branch")
        claimed, _, registration = committed_claim(root, oid, branch=approval["claim_branch"])
        registration = _receipt_registration(root, oid, claimed, approval, registration)
        if (claimed["id"] != entry["node"] or claimed["node_key"] != approval["node_key"]
                or approval.get("registration_commit") != registration):
            raise ValueError(f"{entry['id']} is not bound to the published claim registration")


def _stamp_member(root: Path, args: argparse.Namespace, entry: dict, oid: str, worktree: Path | None) -> str:
    """Resolve the exact checkout and recheck its inputs under the ordinary mark lock."""
    branch = entry["approval"]["claim_branch"]
    if worktree is None or not is_worktree_root(worktree, branch):
        raise ValueError(f"no checked-out worktree for {branch}")
    if common_dir(worktree) != common_dir(root):
        raise ValueError(f"{worktree} belongs to a different repository")
    project = project_root_from_worktree(worktree)
    if git_root(project) != worktree.resolve() or project_prefix(project) != project_prefix(root):
        raise ValueError(f"{branch} does not contain the recorded project checkout")
    node_id = entry["node"]
    with _leaf_lock(project, node_id):
        _refuse_linked_handoff(project, node_id)
        assert_working_tree_clean(project, except_work=True)
        return _stamp_leaf(project, node_id, branch, args, member=entry, publication=oid)


def stamp_published_group(root: Path, oid: str, selected: list[str]) -> None:
    """Attempt every registered stamp after a person's publication locks have been released."""
    args = argparse.Namespace(recorded_batch=oid, operation="approve-implementation", allow_missing_summary=False)
    _stamp_recorded_batch(root, args, selected)


def _stamp_recorded_batch(root: Path, args: argparse.Namespace, selected: list[str] | None = None) -> None:
    """Complete independent stamp attempts and report the durable retry command on partial success."""
    oid = args.recorded_batch.lower()
    try:
        members = _published_members(root, oid)
    except ValueError as exc:
        raise SpecyError(str(exc), 1) from None
    if selected is not None:
        members = [entry for entry in members if entry["node"] in selected]
    results = [_attempt_stamp(root, args, entry, oid) for entry in members]
    if not all(results):
        raise SpecyError(f"batch {oid} recorded; one or more leaves pending: each pending registry was not stamped", 1)


def _attempt_stamp(root: Path, args: argparse.Namespace, entry: dict, oid: str) -> bool:
    """Try one registered checkout; a sibling's failure never discards its receipt."""
    diagnostics = io.StringIO()
    checkout = None
    branch = entry["approval"]["claim_branch"]
    try:
        with redirect_stderr(diagnostics), pickup_finish_lock(root, operation="stamp published decision", timeout=0):
            checkout = checked_out_in(root, branch, unique=True)
            if entry not in _published_members(root, oid):
                raise ValueError("the published group no longer contains this decision")
            status = _stamp_member(root, args, entry, oid, checkout)
    except RepoLockTimeout as exc:
        reason = str(exc)
        # This lookup only labels the retry. Stamping always resolves afresh inside the lock.
        with suppress(ValueError):
            checkout = checked_out_in(root, branch, unique=True)
    except (ValueError, SpecyError, OSError, subprocess.CalledProcessError, SystemExit) as exc:
        reason = diagnostics.getvalue().strip() or str(exc)
    else:
        sys.stderr.write(diagnostics.getvalue())
        print(f"{entry['node']}: {status} — {receipt_authority(entry)} @ {oid}")
        return True
    where = str(checkout) if checkout else "checkout could not be found or resolved"
    print(f"{entry['node']}: pending: {reason} ({branch}, {where}); {receipt_authority(entry)} @ {oid}")
    print(shlex.join(["specy-road", "approve-implementation", entry["node"], "--repo-root", str(root.resolve())]))
    if role_refusal() is None:
        project = checkout / project_prefix(root) if checkout else root
        command = ["specy-road", "finish-this-task", "--delegated-mark-for-closure", "--recorded-batch", oid,
                   "--repo-root", str(project.resolve())]
        if args.allow_missing_summary:
            command.append("--allow-missing-summary")
        print(shlex.join(command), file=sys.stderr)
    return False


def _require_current_member(root: Path, node: dict, branch: str, member: dict, gate: GateResult, oid: str) -> None:
    """Verify the frozen receipt even when new agent reviews independently satisfy the gate."""
    approval = member["approval"]
    claimed, _, registration = committed_claim(root, "HEAD", branch=branch)
    registration = _receipt_registration(root, "HEAD", claimed, approval, registration)
    expected_registration = approval.get("registration_commit")
    if registration != expected_registration:
        # A manual integration claim can predate the conventional registration on the reviewed branch.
        _, _, authoritative = committed_claim(root, approval["observed_oid"], claimed, branch)
        if authoritative is None:
            candidate = approval["effect"]["candidate"]
            _, _, on_branch = committed_claim(root, candidate, claimed, branch)
            expected_registration = _receipt_registration(root, candidate, claimed, approval, on_branch)
    entries = committed_decisions(root, gate.integration_oid)["entries"]
    if approval["action"] == "leaf-signoff" and (gate.accepted or not gate.passed):
        raise ValueError("sign-off requires the current gate to pass on independent agent evidence")
    if (claimed["id"] != member["node"] or claimed["node_key"] != approval["node_key"]
            or registration != expected_registration or member not in entries
            or decision_publication_commit(root, gate.integration_oid, member) != oid
            or not outcome_applies(root, member, entries, node, gate, gate.integration_oid)):
        raise ValueError("the published decision does not match the current claim, registration or candidate")


def _stamp_leaf(root: Path, node_id: str, branch: str, args: argparse.Namespace, *, member: dict | None = None,
                publication: str | None = None) -> str:
    """Check the current claim separately from publication, then commit only its registry stamp."""
    if current_branch(root) != branch:
        print("error: the checked-out branch changed; the registry was not stamped", file=sys.stderr)
        raise SystemExit(1)
    codename, reg, entry, _ = resolve_feature_rm_registry_context(root, branch)
    trial_merge_or_exit(root)
    current = resolve_target_or_exit(root, node_id, "HEAD")
    gate = evaluate_gate(root, current.node, current.commit, branch=branch)
    if not gate.passed:
        _print_gate(gate)
        print("error: the current gate still has outstanding requirements; the registry was not stamped.",
              file=sys.stderr)
        raise SystemExit(1)

    if member:
        _require_current_member(root, current.node, branch, member, gate, publication)
    # work/ changes stay where they are: the registry commit names its one path.
    assert_working_tree_clean(root, except_work=True)
    # A verified receipt can carry across a merge after its original stamp.
    candidate = member["approval"]["effect"]["candidate"] if member else current.commit
    if entry.get("implementation_review") == "approved" and current_stamp(root, current.node, branch, candidate):
        return "already stamped"
    if member:
        summary = safe_write.check(root, _summary_path(root, node_id))
        _load_summary_text(root, args, summary)
    trailers = commit_trailers(gate) + tally_trailers(root, gate)
    if member:
        trailers.append(f"Review-decision: {member['id']} @ {publication}")
    _commit_registry_approved(root, codename, reg, trailers)
    return "stamped"


if __name__ == "__main__":
    main()
