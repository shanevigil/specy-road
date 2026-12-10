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
import re
import shlex
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from specy_road.cli import run as run_command
from specy_road.cli_entry import run_reporting
from specy_road.clock import utc_now_iso
from specy_road.errors import SpecyError
from specy_road.git_subprocess import git_run, run_bytes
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
    blocks_to_settle, over_block_preflight, record_over_block, settle_lines, tier_permission_problem,
)
from specy_road.review_tally import tally_trailers
from specy_road.review_target import is_milestone, milestone_close_problem, resolve_target_or_exit
from specy_road import safe_write
from specy_road.review_files import HUMAN, project_of, review_path, reviews_dir
from specy_road import review_lock
from specy_road.feature_rm_registry import resolve_feature_rm_registry_context
from specy_road.finish_ancestor_rollup import complete_reviewed_milestone
from specy_road.generated_files import GENERATED_COMMITTED, unstageable_generated_files
from specy_road.registry_yaml import registry_path, write_registry
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root
from specy_road.repo_ops import assert_working_tree_clean, current_branch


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
        return spath.read_text(encoding="utf-8")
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
        "  Create this file (see docs/dev-workflow.md) or use "
        "--allow-missing-summary for emergencies.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _accept_stamp(args: argparse.Namespace, walkthrough: str | None) -> bool:
    if sys.stdin.isatty() and not args.yes:
        return _run_interactive_menu(walkthrough)
    if args.yes:
        return True
    print(
        "error: not a TTY — pass --yes to stamp the passing gate without the interactive menu.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _commit_registry_approved(root: Path, codename: str, reg: dict, trailers: list[str]) -> None:
    now = utc_now_iso()
    for e in reg.get("entries", []):
        if e.get("codename") == codename:
            e["implementation_review"] = "approved"
            e["implementation_review_at"] = now
            break
    write_registry(registry_path(root), reg)
    print(f"[ok] registry: implementation_review -> approved ({now})\n")

    rel = str(registry_path(root).relative_to(root))
    git_run(root, "add", rel)
    message = f"chore(rm-{codename}): mark implementation reviewed"
    if trailers:
        message += "\n\n" + "\n".join(trailers)
    git_run(root, "commit", "-m", message, "--", rel)   # only the registry, whatever else is staged
    print("[ok] committed registry update")
    print()
    print("Next: specy-road finish-this-task")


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
    print(f"{node['id']} {node['title']} at {gate.commit}")
    diff = run_bytes(["diff", "--no-ext-diff", "--no-textconv", "--no-color",
                      f"{gate.integration_oid}...{gate.commit}", "--"], root)
    if not diff.ok:
        print(f"error: cannot display the committed change: {diff.message}", file=sys.stderr)
        raise SystemExit(1)
    print(diff.out.decode("utf-8", errors="backslashreplace"))
    eligible = [f"{entry['id']} ({entry.get('family') or entry['id']})"
                for entry, why in reviewer_reasons(root, node, gate, branch) if why is None]
    print("Eligible agent reviewers:", ", ".join(eligible) or "none")
    print(*settle_lines(root, gate, blocks_to_settle(root, gate, gate.commit)), sep="\n")
    print(shlex.join(["specy-road", "mark-implementation-reviewed", "--repo-root", str(root.resolve()),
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
    root: Path, node: dict, gate: GateResult, ref: str, reason: str, branch: str
) -> GateResult:
    """Publish the settlement on integration and return the independently evaluated gate."""
    rec = record_over_block(root, node, gate, ref, reason, branch,
                            session=f"mark-implementation-reviewed {utc_now_iso()}")
    landed = rec.landed
    if landed.error or landed.entry is None:
        print(f"error: {landed.error}\n  Nothing was recorded. The coordinator can record the decision from the "
              f"integration-branch checkout: specy-road review operator-decision {node['id']} --decision approve "
              "--quote '<the operator's words>' --session <id>", file=sys.stderr)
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
    root: Path, node: dict, gate: GateResult, branch: str, expect: str | None, walkthrough: str | None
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
        return _record_over_block(root, node, gate, ref, reason, branch), None


def _refuse_unmet(args: argparse.Namespace, node: dict, gate: GateResult, block_branch: str | None,
                  withheld: str | None) -> None:
    """Exit 1 naming what can still close the gate; ``block_branch``: a leaf's branch while a counted block stands."""
    print(
        "error: the review gate is not met, so the implementation cannot be marked reviewed.\n"
        f"  Inspect: specy-road review status {node['id']}\n"
        f"  Reviewers read: specy-road review packet {node['id']}\n"
        f"  Record each review: specy-road review record {node['id']} --model <id> "
        "--verdict approve|block --file <notes.md>",
        file=sys.stderr,
    )
    if args.yes:
        print("  --yes only stamps a gate satisfied by agent reviews or a published decision.", file=sys.stderr)
    if block_branch:
        print(f"  To decide this leaf: run `specy-road mark-implementation-reviewed` on {block_branch} in an "
              "interactive terminal, without --yes; or the coordinator records the operator's decision: "
              f"specy-road review operator-decision {node['id']} --decision approve --quote "
              "'<the operator's words>' --session <id>", file=sys.stderr)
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
        if args.expect is not None and not any(d.get("request_digest") == args.expect for d in gate.settlements):
            print("error: the request digest differs; inspect the current gate", file=sys.stderr)
            raise SystemExit(1)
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
    if interactive and branch:
        decided, withheld = _decide_leaf(root, node, gate, branch, args.expect, walkthrough)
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

    nodes = load_roadmap(root)["nodes"]
    node = next((n for n in nodes if n.get("id") == node_id), None)
    if node is None:
        print(f"error: unknown node id: {node_id}", file=sys.stderr)
        raise SystemExit(1)
    if not is_milestone(nodes, node_id):
        print(f"error: {node_id} is not a milestone (no leaf children); a leaf is marked reviewed from its "
              "feature branch, without a node id.", file=sys.stderr)
        raise SystemExit(1)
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
    message = f"roadmap: {node_id} full review approved; status -> Complete"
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
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    if args.sign_key is not None:
        print("error: mark --sign-key is deprecated. File an eligible agent’s signed evidence with "
              "specy-road review record --sign-key PATH.", file=sys.stderr)
        raise SystemExit(1)
    if args.expect is not None and (args.yes or args.node_id):
        build_parser().error("--expect applies to a direct leaf decision only")
    root = resolve_repo_root(args)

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

    if args.node_id:
        _close_milestone(root, args, args.node_id)
        return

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

    trial_merge_or_exit(root)   # before showing the offer
    spath = _summary_path(root, node_id)
    summary_text = _load_summary_text(root, args, spath)

    print(f"Implementation review — [{node_id}]")
    print(f"Summary file: {spath.relative_to(root)}\n")
    if summary_text and sys.stdin.isatty() and not args.yes:   # optional local account shown before the decision
        print(summary_text)
        print()

    walkthrough = extract_walkthrough(summary_text) if summary_text else None
    _gate_or_decision(
        root, args, node, branch=entry.get("branch"),
        walkthrough=walkthrough,
    )

    with _leaf_lock(root, node_id):
        _stamp_leaf(root, node_id, branch)


def _stamp_leaf(root: Path, node_id: str, branch: str) -> None:
    """Check the current claim separately from publication, then commit only its registry stamp."""
    if current_branch(root) != branch:
        print("error: the checked-out branch changed; the registry was not stamped", file=sys.stderr)
        raise SystemExit(1)
    codename, reg, _, _ = resolve_feature_rm_registry_context(root, branch)
    trial_merge_or_exit(root)
    current = resolve_target_or_exit(root, node_id, "HEAD")
    gate = evaluate_gate(root, current.node, current.commit, branch=branch)
    if not gate.passed:
        _print_gate(gate)
        print("error: the current gate still has outstanding requirements; the registry was not stamped.",
              file=sys.stderr)
        raise SystemExit(1)

    # work/ changes stay where they are: the registry commit names its one path.
    assert_working_tree_clean(root, except_work=True)
    try:
        trailers = commit_trailers(gate) + tally_trailers(root, gate)
        _commit_registry_approved(root, codename, reg, trailers)
    except subprocess.CalledProcessError:
        if not gate.accepted:
            raise
        rel = registry_path(root).relative_to(root).as_posix()
        print(f"error: the operator decision is recorded ({'; '.join(gate.accepted)}), but the registry commit "
              f"failed. To finish: restore {rel} (`git restore --staged --worktree {rel}`), then re-run "
              "`specy-road mark-implementation-reviewed --yes`.", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
