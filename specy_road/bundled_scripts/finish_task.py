#!/usr/bin/env python3
"""Close the current roadmap feature branch: update status, deregister, validate, commit."""

from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from specy_road.operator_decision import (
    canonical_digest, committed_claim, human_criteria, integration, is_human_item as is_human_item, offer_bound_here,
    request_item,
)
from specy_road.cli_args import add_remote_arg
from specy_road.cli_entry import run_reporting
from specy_road.feature_rm_registry import resolve_feature_rm_registry_context_for_finish
from specy_road.finish_land_deterministic import destination_registry
from specy_road.finish_land_integration import landing_destination
from specy_road.finish_ancestor_rollup import complete_rolled_up_ancestors
from specy_road.finish_bookkeeping_undo import (
    bookkeeping_guard, merge_undo_snapshot, pre_commit_paths, snapshot_pre_commit,
)
from specy_road.finish_milestone_rollout import (
    rollup_session_applies,
    try_milestone_rollup_finish,
)
from specy_road.finish_implementation_check import base_ref
from specy_road.finish_modes import (
    apply_on_complete_mode,
    close_merged_checkout,
    delete_branch_preflight,
    merge_landing_preflight,
    refuse_merge_of_foreign_claim,
    strict_push_preflight,
)
from specy_road.finish_on_complete_override import on_complete_override_or_exit
from specy_road.finish_pr_body import pr_body_modes, write_pr_body
from specy_road.finish_pr_merge import pr_merge_integration_or_exit
from specy_road.finish_work_artifacts import (
    cleanup_session_sidecar,
    cleanup_work_artifacts,
    remove_main_checkout_pickup_files,
    warn_if_pr_body_tracked,
    worker_logs_to_stage,
)
from specy_road.generated_files import (
    GENERATED_COMMITTED,
    gitignore_resolution_hint,
    unstageable_generated_files,
)
from specy_road.git_subprocess import git_code, git_run, git_stdout, git_text, working_tree_clean
from specy_road.errors import SpecyError
from specy_road.orchestration import DECISIONS_REL, committed_decisions, integration_destination, next_decision_id, write_decisions
from specy_road.orchestration import legacy_criterion_matches
from specy_road.merged_branch import merged_into
from specy_road.nested_repos import in_temp_worktree, move_ref
from specy_road.git_workflow_config import (
    ON_COMPLETE_MODES,
    merge_request_requires_manual_approval,
    resolve_integration_defaults,
    resolve_on_complete,
    should_cleanup_work_artifacts_on_finish,
)
from specy_road.milestone_session import milestone_session_path, read_milestone_session
from specy_road.on_complete_session import (
    on_complete_session_path,
    read_on_complete_session,
)
from specy_road.planning_artifacts import normalize_planning_dir, resolve_planning_path
from specy_road.planning_scaffold_check import scaffold_planning_or_exit
from specy_road.registry_yaml import dump_registry_text, registry_path, write_registry
from specy_road.repo_lock import pickup_finish_lock
from specy_road.repo_ops import current_branch
from specy_road.review_gate import evaluate_gate, gate_holds_at_head_or_exit, review_required, trial_merge_or_exit
from specy_road.review_gate_ready import trial_merge
from specy_road.review_override import commit_ledger_entry
from specy_road.review_policy_pin import pin_holds_or_exit, policy_source
from specy_road.review_target import full_sha, resolve_target
from specy_road.roadmap_chunk_utils import find_chunk_path, load_json_chunk, write_json_chunk
from specy_road.runtime_paths import add_repo_root_arg, project_prefix, resolve_repo_root
from specy_road.steering_gate import zones_or_exit
from specy_road.orchestration import end_finished_workers
from specy_road.orchestration import WorkerError

# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

_DESCRIPTION = (
    "Mark the current roadmap task complete, validate, export, digest, commit.\n"
    "\n"
    "Finishing the last open leaf under a parent also flips that parent "
    "to Complete, in the same bookkeeping commit, walking up as far as "
    "the rollup reaches. Nothing is printed when there is nothing to "
    "close, so a run that leaves other leaves open looks the same as "
    "one with no parents to close.\n"
    "\n"
    "The exception is a node carrying a milestone_execution block "
    "(written by milestone start): its status belongs to the "
    "milestone-rollup state machine, which closes it only once the "
    "rollup branch is proven merged. Use "
    "specy-road milestone status for those.\n"
    "\n"
    "--on-complete merge (and auto when merge succeeds) lands on the "
    "integration branch and pushes it. --push only pushes the feature "
    "branch; it does not open the PR. The printed gh/glab command is pasteable."
)


def _add_landing_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--push",
        action="store_true",
        help=(
            "Push the feature branch to --remote. Strict merge pushes it after "
            "integration lands; land: local refuses --push. "
            "Does not open the PR — the gh/glab line is printed for you."
        ),
    )
    add_remote_arg(p, help="Remote for --push (default: origin).", default="origin")
    p.add_argument(
        "--on-complete",
        choices=sorted(ON_COMPLETE_MODES),
        default=None,
        metavar="MODE",
        help=(
            "Override completion workflow: pr, merge, or auto. "
            "merge lands on the integration branch and pushes it. "
            "Default: session file from do-next-available-task, then "
            "SPECY_ROAD_ON_COMPLETE / roadmap/git-workflow.yaml. A value other "
            "than pr that differs from that default is refused unless "
            "--override-on-complete is also passed."
        ),
    )
    p.add_argument(
        "--override-on-complete",
        action="store_true",
        help=(
            "Acknowledge that --on-complete changes the repository's configured "
            "landing mode. A person's choice: agents do not pass it on their own."
        ),
    )
    p.add_argument(
        "--delete-branch",
        action="store_true",
        help=(
            "Once the merge lands on the integration branch (merge, or auto "
            "when its merge succeeds), delete the feature branch locally and "
            "on the remote. Refused under pr: there the branch is the only "
            "copy of the work until the PR merges."
        ),
    )
    p.add_argument(
        "--land-check-cmd",
        default=None,
        metavar="CMD",
        help=(
            "Shell command run at the project root of a detached worktree of "
            "the local merge commit, before merge mode pushes it; a non-zero "
            "exit pushes nothing and resets the integration branch. An empty "
            "value skips the check for this run. Default: the checks: entries "
            "with when: land in roadmap/git-workflow.yaml. pr mode never runs it."
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road finish-this-task`` parser."""
    p = argparse.ArgumentParser(
        description=_DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--migrate-open-questions", action="store_true",
                   help="Publish legacy leaf questions and restore the leaf ledger, then exit.")
    from specy_road.bundled_scripts.mark_implementation_reviewed import add_delegated_args

    add_delegated_args(p)
    _add_landing_args(p)
    add_repo_root_arg(p)
    p.add_argument(
        "--no-cleanup-work",
        action="store_true",
        help=(
            "Keep work/brief-, work/prompt-, and work/implementation-summary- for this node "
            "(default: delete after successful validate/export/digest)."
        ),
    )
    p.add_argument(
        "--allow-empty-implementation",
        action="store_true",
        help=(
            "Finish even though the branch changes no file under the node's "
            "declared touch zones. For a leaf that genuinely needs no code "
            "change; otherwise fix the zones or abort the pickup."
        ),
    )
    p.add_argument(
        "--allow-scaffold-planning",
        action="store_true",
        help=(
            "Finish even though the node's planning sheet still has the "
            "scaffold-planning or brainstorm promote placeholder text. "
            "Otherwise write the sheet and commit it on this branch."
        ),
    )
    p.add_argument(
        "--no-milestone-rollup",
        action="store_true",
        help=(
            "Skip milestone dual-land (cherry-pick bookkeeping to integration + merge "
            "leaf into rollup) when work/.milestone-session.yaml exists; use normal "
            "on_complete instead."
        ),
    )
    return p


def parse_finish_args(argv: list[str] | None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Main (split into focused helpers to stay within line limits)
# ---------------------------------------------------------------------------


def resolve_context(
    root: Path,
    branch: str,
    on_complete: str | None = None,
    *,
    delete_branch: bool = False,
    no_milestone_rollup: bool = False,
    land_check_cmd: str | None = None,
    push_remote: str | None = None,
    retry_check: Callable | None = None,
) -> tuple[str, dict, dict, list[dict]]:
    """Return (codename, registry_doc, entry, nodes) or raise SystemExit."""
    return resolve_feature_rm_registry_context_for_finish(
        root, branch, on_complete, delete_branch=delete_branch,
        no_milestone_rollup=no_milestone_rollup, land_check_cmd=land_check_cmd,
        push_remote=push_remote, retry_check=retry_check,
    )


def update_chunk_status(root: Path, node_id: str) -> list[str]:
    """Patch status in JSON chunk file; return list of changed file paths."""
    chunk = find_chunk_path(root, node_id)
    if not chunk:
        print(f"[warn] chunk file not found for {node_id} — set status manually.")
        return []
    if chunk.suffix.lower() != ".json":
        print(
            f"[warn] chunk {chunk.relative_to(root)} is not .json — set status manually.",
            file=sys.stderr,
        )
        return []
    nodes = load_json_chunk(chunk)
    for n in nodes:
        if n.get("id") == node_id:
            n["status"] = "Complete"
            write_json_chunk(chunk, nodes)
            print(f"[ok] status -> Complete  ({chunk.relative_to(root)})")
            return [str(chunk.relative_to(root))]
    print(f"[warn] node {node_id} not found in {chunk.relative_to(root)}")
    return []


def validate_export_digest(root: Path) -> None:
    """validate, export, digest — every generated-and-committed file refreshed.

    digest belongs here for the same reason export does: ``digest --check`` is
    advertised as a CI drift gate, so a finish that leaves ``roadmap-context.md``
    stale hands CI a failure the dev never saw.
    """
    rr = ["--repo-root", str(root)]
    for command in ("validate", "export", "digest"):
        subprocess.check_call(
            [sys.executable, "-m", "specy_road.cli", command, *rr], cwd=root
        )


# ---------------------------------------------------------------------------
# Acceptance items only a person can satisfy
# ---------------------------------------------------------------------------
#
# A criterion such as *a named person approves the wording* or *a link only a
# person can supply* cannot be judged from a diff. Marked ``human:``, it is
# ``n/a`` for reviewers (:func:`role_prompt_rca.reviewer_preamble` says so and
# ``review_semantic_errors`` never counts ``n/a`` as a fail), and
# ``finish-this-task`` instead requires a person's decision for it in the
# decisions ledger (M22.69): a closed ``kind: human-action`` entry with ``node``
# the leaf, ``criterion: A#``, ``decided_by: operator`` and ``channel``
# ``terminal`` (``decisions close`` at an interactive terminal) or ``pm-gui``
# (the PM GUI's answer). The integration ledger binds the answer to its original
# question, stable node identity and exact acceptance text.

TERMINAL = "terminal"


def human_acceptance_ids(node: dict) -> list[str]:
    """The ``A#`` ids of ``node``'s criteria that start with ``human:``."""
    return list(human_criteria(node))


def undecided_human_items(root: Path, node: dict, integration_ref: str | None, head: str = "HEAD") -> list[str]:
    """Find criteria without a typed answer on integration for this exact question."""
    human = human_criteria(node)
    if not human or not integration_ref:
        return list(human)
    ref, _ = policy_source(root)
    oid = full_sha(root, ref)
    if not oid:
        return list(human)
    try:
        entries = committed_decisions(root, oid)["entries"]
        authoritative, _, _ = committed_claim(root, oid, {"node_key": node.get("node_key")})
    except ValueError:
        return list(human)
    contract = human_criteria(authoritative)
    decided = set()
    for entry in entries:
        aid = entry.get("criterion")
        if aid not in human or contract.get(aid) != human[aid]:
            continue
        approval = entry.get("approval", {})
        if not approval and legacy_criterion_matches(root, oid, entry, node, human[aid]):
            decided.add(aid)
            continue
        if approval.get("action") != "criterion-answer" or approval["node_key"] != node.get("node_key"):
            continue
        item = request_item(entries, approval)
        material = item["material"]
        if not offer_bound_here(root, ref, oid, approval, material):
            continue
        question = material["question"]
        if (entry["node"] == question.get("node") == material["node"] == node["id"]
                and approval["node_key"] == material["node_key"] and material["criterion_text"] == human[aid]
                and question.get("criterion") == aid and question.get("id") == entry["id"]):
            decided.add(aid)
    return [aid for aid in human if aid not in decided]


def human_acceptance_or_exit(root: Path, node: dict, integration_ref: str | None) -> None:
    """Stop ``finish-this-task`` while a ``human:`` item has no person's decision in the committed ledger."""
    missing = undecided_human_items(root, node, integration_ref)
    if not missing:
        return
    nid, first = node["id"], missing[0]
    print(
        f"error: {nid} has human acceptance item(s) with no person's decision: {', '.join(missing)}.\n"
        "  Reviewers mark a `human:` item n/a; the person it names decides it in roadmap/decisions.yaml.\n"
        "  A planning-sheet `A#:` line no longer counts.\n"
        f"  Open one entry per item: specy-road decisions add {nid} --kind human-action --criterion {first} "
        "--summary ... --why ... --option ... --recommendation ... --recommendation-reason ... --default ...\n"
        "  A person then closes it: `specy-road decisions close <ID> --answer ...` in their own terminal, or the\n"
        "  answer in the PM GUI's Status window. Once the answer is published on integration, run\n"
        "  finish-this-task again.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def impl_review_or_exit(root: Path, entry: dict, node: dict) -> None:
    """Refuse finish when the required implementation gate is unmet."""
    node_id = node["id"]
    # Before the switch: turning it off after the claim is a policy change too.
    pin_holds_or_exit(root, node)
    if not review_required(root):
        return
    if entry.get("implementation_review") == "approved":
        return gate_holds_at_head_or_exit(root, node)
    print(
        "error: implementation review is required before finish-this-task.",
        file=sys.stderr,
    )
    from specy_road.review_gate import review_gate_handoff

    print(review_gate_handoff(node_id), file=sys.stderr)
    raise SystemExit(1)


def _review_retry(
    root: Path, node: dict, entry: dict, branch: str, ib: str, remote: str,
    tip: str, destination: str,
) -> None:
    """Judge this exact descendant under its registration and the integration policy."""
    source, error = policy_source(root)
    if not source or integration(source) not in ((None, ib), (remote, ib)):
        raise SpecyError(error or f"destination {remote}/{ib} differs from policy source {source}", 1)
    target = resolve_target(root, node["id"], tip)
    zones = [*(entry.get("touch_zones") or []), *(node.get("touch_zones") or [])]
    # A different local integration tip cannot weaken the policy from the published ref.
    revisions = [destination]
    if destination == full_sha(root, f"refs/heads/{ib}") and destination != full_sha(root, source):
        revisions.append(full_sha(root, source))
    for oid in revisions:
        gate = evaluate_gate(root, {**node, "touch_zones": zones}, target.commit, branch=branch,
                             integration_oid=oid)
        if gate.passed and (gate.approvals or gate.shortfall_settled):
            continue
        print(f"error: new commits need review for {node['id']} at {target.commit}: "
              f"{gate.summary()}", file=sys.stderr)
        for problem in gate.problems():
            print(f"  - {problem}", file=sys.stderr)
        print(f"  File current evidence with `specy-road review record {node['id']} "
              f"--ref {shlex.quote(branch)} --model MODEL --verdict approve "
              "--file NOTES.md` for each required reviewer.", file=sys.stderr)
        raise SystemExit(1)


def check_finish_candidate(
    root: Path, args: argparse.Namespace, branch: str, entry: dict, node: dict,
    ib: str, remote: str, *, tip: str | None = None, destination: str | None = None,
) -> None:
    """Apply finish checks before bookkeeping or before landing a reviewed descendant."""
    if destination:
        merge = trial_merge(root, tip or "HEAD", destination)
        if merge is not None and merge.code_conflicts:
            ref = getattr(args, "destination_ref", None) or base_ref(root, remote, ib)
            paths = ", ".join(merge.code_conflicts)
            print(f"error: trial merge conflicts on {paths}. On {branch}, merge the selected "
                  f"integration commit {destination} from {ref} with `git merge {destination}`. "
                  "Resolve those paths, stage them and commit. File current reviews with "
                  f"`specy-road review record {node['id']} --ref {shlex.quote(branch)} "
                  "--model MODEL --verdict approve --file NOTES.md`, then run "
                  f"`{args.retry_command}`.", file=sys.stderr)
            raise SystemExit(1)
    else:
        trial_merge_or_exit(root)
    scaffold_planning_or_exit(root, node, allow=args.allow_scaffold_planning)
    human_acceptance_or_exit(root, node, base_ref(root, remote, ib))
    if tip is None:
        impl_review_or_exit(root, entry, node)
    else:
        _review_retry(root, node, entry, branch, ib, remote, tip, destination)
    zones_or_exit(root, node=node, entry=entry, node_id=node["id"], remote=remote,
                  integration_branch=ib, allow_empty=args.allow_empty_implementation)


@contextmanager
def _strict_failure_context(root, args, mode, branch, node_id):
    """Add candidate, destination and repeatable commands after the failed check explains why."""
    try:
        yield
    except (SpecyError, SystemExit):
        if mode == "merge":
            print(f"  Feature {branch} at {full_sha(root, branch)}; destination {args.destination_ref}. "
                  f"Inspect current evidence with `specy-road review status {node_id} "
                  f"--ref {shlex.quote(branch)}`, then retry with `{args.retry_command}`.",
                  file=sys.stderr)
        raise


def _resolve_main_context(root: Path, args: argparse.Namespace, branch: str) -> dict:
    """Resolve all main-time context in one call (keeps main() under cap)."""
    codename, reg, entry, nodes = resolve_context(
        root, branch, args.on_complete, delete_branch=args.delete_branch,
        no_milestone_rollup=args.no_milestone_rollup, land_check_cmd=args.land_check_cmd,
        push_remote=args.remote if args.push else None,
        retry_check=partial(check_finish_candidate, root, args, branch),
    )
    node_id = entry["node_id"]
    node = next(n for n in nodes if n["id"] == node_id)
    work_dir = root / "work"
    sess_path = on_complete_session_path(work_dir, node_id)
    session_oc = read_on_complete_session(
        sess_path, node_id=node_id, codename=codename,
    )
    on_mode = resolve_on_complete(
        root, cli=args.on_complete, session=session_oc,
    )
    rollup = rollup_session_applies(
        read_milestone_session(milestone_session_path(work_dir)),
        skip=args.no_milestone_rollup,
        node_id=node_id,
        nodes=nodes,
    )
    ib, gw_remote, _gw = resolve_integration_defaults(
        root, explicit_base=None, explicit_remote=None,
    )
    args.destination_ref = base_ref(root, gw_remote, ib) or ib
    with _strict_failure_context(root, args, on_mode, branch, node_id):
        if on_mode == "merge" and not rollup:
            strict_push_preflight(root, args.remote if args.push else None)
            merge_landing_preflight(root, ib)
            args.destination_ref, args.destination_sha = landing_destination(root, ib, gw_remote)
            if args.destination_sha is None:
                raise SpecyError(f"cannot read the destination {args.destination_ref}; "
                                 "check the integration branch and remote", 1)
            registry = destination_registry(root, args.destination_sha) or {}
            matches = [row for row in registry.get("entries", [])
                       if row.get("codename") == codename or row.get("branch") == branch]
            if matches and (len(matches) != 1 or any(matches[0].get(key) != entry.get(key)
                                                     for key in ("node_id", "codename", "branch"))):
                raise SpecyError(f"{args.destination_ref}: roadmap/registry.yaml holds a "
                                 f"different claim for {branch}", 1)
        delete_branch_preflight(on_mode, delete_branch=args.delete_branch, rollup=rollup)
        check_finish_candidate(root, args, branch, entry, node, ib, gw_remote)
        if on_mode == "merge":
            refuse_merge_of_foreign_claim(root, codename=codename, ib=ib, remote=gw_remote)
    print(f"Finishing [{node_id}] {node.get('title', '')}")
    print(f"Branch:   {branch}")
    print(f"on_complete: {on_mode}\n")
    return {
        "codename": codename, "reg": reg, "entry": entry, "nodes": nodes,
        "node": node, "node_id": node_id, "work_dir": work_dir,
        "sess_path": sess_path, "on_mode": on_mode, "ib": ib,
        "gw_remote": gw_remote, "rollup": rollup,
    }


def _maybe_write_pr_body(
    *,
    on_mode: str,
    work_dir: Path,
    node_id: str,
    node: dict,
    codename: str,
    branch: str,
    integration_branch: str,
) -> Path | None:
    """F-015: snapshot the impl-summary + brief into work/pr-body-<NODE>.md
    BEFORE cleanup runs. Skip for on_mode=='merge' (no PR is opened)."""
    if on_mode not in pr_body_modes():
        return None
    return write_pr_body(
        work_dir=work_dir,
        node_id=node_id,
        title=node.get("title", ""),
        codename=codename,
        branch=branch,
        integration_branch=integration_branch,
    )


def _stageable_generated_files(root: Path) -> list[str]:
    """The regenerated files to commit, minus any ``git add`` would refuse.

    Only an ignored *untracked* path aborts the whole ``git add``, and dropping
    more than that would be worse than the problem: a file that is ignored but
    already tracked stages fine, and skipping it would leave the regenerated
    copy out of every commit for good. The resolution is the same one
    ``validate``, ``export --check`` and ``digest --check`` print, because
    leaving the file out of this commit is what makes those two gates fail later.
    """
    refused = set(unstageable_generated_files(root))
    for name in refused:
        print(
            f"[warn] not staging {name}: it is gitignored and untracked, so "
            f"`git add` would refuse it and abort this commit."
        )
        hint = gitignore_resolution_hint(root, name)
        if hint:
            print(f"  {hint}")
    return [name for name in GENERATED_COMMITTED if name not in refused]


def bookkeeping_commit_phase(
    root: Path,
    args: argparse.Namespace,
    codename: str,
    node_id: str,
    branch: str,
    reg: dict,
    *,
    pr_body_path: Path | None = None,
    sess_path: Path | None = None,
    pr_integration: tuple[str, str] | None = None,
) -> None:
    """Commit the bookkeeping and prepare the feature for its landing mode.

    ``pr_integration`` is ``(integration branch, remote)`` under
    ``on_complete: pr``: before anything is pushed, the integration tip is
    merged in when only bookkeeping conflicts, and finish exits 1 when
    anything else does, so the PR never opens conflicted.
    """
    changed_files = update_chunk_status(root, node_id)
    for rel in complete_rolled_up_ancestors(root, node_id):
        if rel not in changed_files:
            changed_files.append(rel)
    changed_files.append(str(registry_path(root).relative_to(root)))
    reg["entries"] = [e for e in reg.get("entries", []) if e.get("codename") != codename]
    write_registry(registry_path(root), reg)
    print(f"[ok] removed registry entry for '{codename}'\n")
    print("-> specy-road validate")
    print("-> specy-road export")
    print("-> specy-road digest")
    validate_export_digest(root)
    if pr_body_path is not None:
        # Print AFTER export so the dev sees a clean post-commit pointer.
        rel = pr_body_path.relative_to(root)
        print(f"[ok] wrote {rel} (snapshot for PR/MR body, F-015)")
        warn_if_pr_body_tracked(root)
    work_tracked_removals: list[str] = []
    if should_cleanup_work_artifacts_on_finish(
        root,
        no_cleanup_work_cli=args.no_cleanup_work,
    ):
        work_tracked_removals = cleanup_work_artifacts(root, node_id)
    work_tracked_removals.extend(cleanup_session_sidecar(root, sess_path))
    changed_files.extend(worker_logs_to_stage(root, node_id))
    changed_files.extend(_stageable_generated_files(root))
    changed_files.extend(work_tracked_removals)
    git_run(root, "add", *changed_files)
    git_run(root, "commit", "-m", f"chore(rm-{codename}): complete, deregister")
    print("\n[ok] bookkeeping committed")
    if pr_integration is not None:
        pr_merge_integration_or_exit(
            root, branch=branch, ib=pr_integration[0], remote=pr_integration[1],
        )


def _end_leaf_workers(root: Path, node_id: str) -> None:
    """The finished leaf's idle and completed workers can get no fix round now: terminate them.

    Each records a ``terminated`` event, so their ``max_workers`` slots free. Best effort: a
    failure here never fails the finish.
    """
    try:
        ended = end_finished_workers(root, node_id)
    except (WorkerError, OSError) as e:
        print(f"[warn] could not terminate {node_id}'s workers ({e}); "
              "`specy-road worker terminate --orphaned` ends them once the leaf lands")
        return
    for rec, why in ended:
        print(f"[ok] terminated worker {rec.worker_id}: {why}")


def main(argv: list[str] | None = None) -> None:
    """Finish the current leaf. A command error is printed once and becomes its exit code."""
    run_reporting(lambda: _finish(argv))


def _migration_claim(root: Path, ref: str, branch: str) -> tuple:
    """Identify the unique claimed leaf in the registry and graph at one commit."""
    node, claim, registration = committed_claim(root, ref, branch=branch)
    codename = branch.removeprefix("feature/rm-")
    if claim.get("codename") != codename:
        raise ValueError(f"{ref}: {branch} has no unique active claim")
    if node.get("codename") != codename or claim.get("node_key", node["node_key"]) != node["node_key"]:
        raise ValueError(f"{ref}: cannot identify stable key for {node['id']}")
    return node["id"], node["node_key"], registration, claim.get("started"), claim.get("owner")


def _expected_leaf(root: Path, tip: str, branch: str) -> None:
    if (git_text(["rev-parse", "HEAD"], root) != tip or current_branch(root) != branch
            or not working_tree_clean(root)):
        raise ValueError(f"expected clean {branch} at {tip}; migration cleanup is pending")


def _appended_questions(root: Path, sha: str, previous: list[dict]) -> list[dict]:
    """Only the legacy writer's serialization or a literal append preserves earlier text."""
    rel = DECISIONS_REL.as_posix()
    parents = (git_text(["show", "-s", "--format=%P", sha], root) or "").split()
    if len(parents) != 1:
        raise ValueError(f"{sha}: cannot attribute a merged question to the leaf")
    doc = committed_decisions(root, sha)
    entries = doc["entries"]
    source = git_stdout(["show", f"{sha}:./{rel}"], root)
    prior_mode = git_text(["ls-tree", parents[0], "--", rel], root)
    prior = git_stdout(["show", f"{parents[0]}:./{rel}"], root) if prior_mode else ""
    mode = git_text(["ls-tree", sha, "--", rel], root) or ""
    if (len(entries) <= len(previous) or entries[:len(previous)] != previous
            or len({e["id"] for e in entries}) != len(entries) or not mode.startswith("100644 ")
            or prior_mode is None or (prior_mode and not prior_mode.startswith("100644 "))
            or source is None or prior is None
            or (source != dump_registry_text(doc) and prior and not source.startswith(prior))):
        raise ValueError(f"{sha}: mixed ledger edit or repeated question ID")
    return entries


def _legacy_questions(root: Path, base: str, tip: str, nid: str, key: str) -> list[dict]:
    """Prove that every ledger change since divergence only appended ordinary open questions."""
    revisions = git_text(["rev-list", "--reverse", "--first-parent", "--full-history",
                          f"{base}..{tip}", "--", str(DECISIONS_REL)], root)
    if revisions is None:
        raise ValueError(f"cannot inspect ledger history from {base} to {tip}")
    previous = committed_decisions(root, base)["entries"]
    questions = []
    for sha in revisions.split():
        entries = _appended_questions(root, sha, previous)
        for entry in entries[len(previous):]:
            if (entry.get("node") != nid or entry["status"] != "open"
                    or entry["kind"] not in ("human-action", "decision")
                    or entry.keys() & {"answer", "closed", "approval", "migration_source",
                                       "decided_by", "channel"}):
                raise ValueError(f"{sha}: {entry['id']} is not an ordinary open question for {nid}")
            source = {"node_key": key, "source_commit": sha, "old_id": entry["id"],
                      "entry_digest": canonical_digest(entry)}
            questions.append({**entry, "migration_source": source})
        previous = entries
    return questions


def _mapped_question(entries: list[dict], question: dict) -> dict | None:
    source = question["migration_source"]
    old = source["old_id"]
    identity = ("node_key", "source_commit", "old_id")
    mapped = [e for e in entries if (prior := e.get("migration_source"))
              and all(prior[k] == source[k] for k in identity)]
    if not mapped:
        return None
    if len(mapped) != 1 or {**mapped[0], "id": old} != question:
        raise ValueError(f"{old}: published migration mapping was changed or closed")
    return mapped[0]


def _original_mapping(project: Path, question: dict) -> dict | None:
    """Detect removed or relabelled mappings before allocating an ID on a retry."""
    sha = question["migration_source"]["source_commit"]
    changes = git_text(["log", "--first-parent", "--reverse", "--format=%H", "-S", sha,
                        "HEAD", "--", str(DECISIONS_REL)], project)
    if changes is None:
        raise ValueError(f"{sha}: cannot verify the question's publication history")
    for oid in changes.split():
        mapped = _mapped_question(committed_decisions(project, oid)["entries"], question)
        if mapped is not None:
            return mapped
    return None


def _publish_migrated(project: Path, questions: list[dict], references: str) -> dict:
    """Replay exact source mappings, allocating colliding IDs on the publication tree."""
    doc = committed_decisions(project, "HEAD")
    entries = doc["entries"]
    before = len(entries)
    for question in questions:
        old = question["id"]
        last = _mapped_question(entries, question)
        original = _original_mapping(project, question)
        if original != last:
            raise ValueError(f"{old}: previously published mapping was removed or replaced")
        if last is None:
            last = question
            if any(e["id"] == old for e in entries):
                fresh = next_decision_id({"entries": [*entries, *questions]})
                last = {**question, "id": fresh}
            entries.append(last)
        token = rf"(?<![\w.-]){re.escape(old)}(?![\w-]|\.\w)"
        if last["id"] != old and re.search(token, references):
            raise ValueError(f"{old}: ambiguous reference to an occupied question ID")
    if len(entries) != before:
        write_decisions(project / DECISIONS_REL, doc)
    return last


def _migration_cleanup(root: Path, base: str, tip: str, branch: str,
                       verify: Callable[[], None]) -> str | None:
    """Commit the original ledger blob or its absence, then CAS the clean leaf forward."""
    rel = project_prefix(root) + DECISIONS_REL.as_posix()

    def correct(tree: Path) -> str | None:
        args = ["restore", "--source", base, "--staged", "--worktree", "--", rel]
        code, error = git_code(args, tree)
        if code:
            return error or f"git refused to restore {rel}"
        code, error = git_code(["commit", "-qm", "Restore leaf ledger after question migration",
                                "--", rel], tree)
        if code:
            return error or "git refused the corrective leaf commit"
        new = git_text(["rev-parse", "HEAD"], tree)
        if (git_text(["show", "-s", "--format=%P", new], tree) != tip
                or git_code(["diff", "--quiet", base, new, "--", rel], tree)[0]
                or git_code(["diff", "--quiet", tip, new, "--", ":/",
                             f":(top,exclude,literal){rel}"], tree)[0]):
            return "the corrective commit differs from the original ledger restoration"
        verify()
        _expected_leaf(root, tip, branch)
        return move_ref(root, f"refs/heads/{branch}", tip, new, root, "migration cleanup")

    return in_temp_worktree(root, tip, correct)


def _question_references(root: Path, base: str, tip: str, questions: list[dict]) -> str:
    """Changed leaf text and question contents that would retain a remapped ID."""
    rel = project_prefix(root) + DECISIONS_REL.as_posix()
    changes = git_stdout(["diff", "--unified=0", base, tip, "--", ":/",
                          f":(top,exclude,literal){rel}"], root)
    if changes is None:
        raise ValueError(f"{tip}: cannot inspect references to migrated IDs")
    references = "\n".join(line[1:] for line in changes.splitlines() if line.startswith("+"))
    contents = [{k: v for k, v in q.items() if k not in ("id", "migration_source")}
                for q in questions]
    return references + repr(contents)


def _verify_migration(
    root: Path, ref: str, branch: str, claim: tuple, questions: list[dict], receipt: str,
) -> None:
    """Only correct the leaf after re-reading the destination claim and every mapping."""
    if integration_destination(root, coordinator=False) != ref:
        raise ValueError(f"{branch}: integration destination changed; cleanup pending")
    oid = git_text(["rev-parse", "--verify", ref], root)
    if not oid or not merged_into(root, receipt, oid):
        raise ValueError(f"{ref}: original publication {receipt} is unreachable; cleanup pending")
    recorded = committed_decisions(root, receipt)["entries"]
    published = committed_decisions(root, oid)["entries"]
    for question in questions:
        mapped = _mapped_question(published, question)
        if mapped is None or mapped != _mapped_question(recorded, question):
            raise ValueError(f"{ref}: missing or changed {question['id']} mapping; cleanup pending")
        print(f"{question['id']} -> {mapped['id']} on {ref}")
    if _migration_claim(root, oid, branch) != claim:
        raise ValueError(f"{branch}: integration claim changed; cleanup pending")


def migrate_open_questions(root: Path) -> None:
    """Publish legacy questions, then remove their original leaf delta without landing."""
    branch = current_branch(root)
    if not branch.startswith("feature/rm-"):
        raise ValueError(f"expected a claimed feature/rm- branch; found {branch}")
    ref = integration_destination(root, coordinator=False)
    tip = git_text(["rev-parse", "HEAD"], root)
    _expected_leaf(root, tip, branch)
    target = git_text(["rev-parse", ref], root)
    claim = _migration_claim(root, target, branch)
    if _migration_claim(root, tip, branch) != claim:
        raise ValueError(f"{tip}: leaf claim differs from integration at {target}")
    bases = (git_text(["merge-base", "--all", tip, target], root) or "").split()
    if len(bases) != 1:
        raise ValueError(f"no unique common base between {tip} and {target}")
    base = bases[0]
    diff = git_text(["diff", "--name-only", base, tip, "--", str(DECISIONS_REL)], root)
    if diff == "":
        print("Leaf has no ledger delta to migrate.")
        return
    questions = _legacy_questions(root, base, tip, claim[0], claim[1])
    if not questions:
        raise ValueError(f"{tip}: cannot prove the source of the ledger delta")
    references = _question_references(root, base, tip, questions)

    def publish(project: Path) -> dict:
        _expected_leaf(root, tip, branch)
        if _migration_claim(project, "HEAD", branch) != claim:
            raise ValueError(f"{branch}: integration claim changed")
        return _publish_migrated(project, questions, references)

    receipt = commit_ledger_entry(root, ref, publish, lambda _: f"Publish questions for {claim[0]}",
                                  locked=True)
    if receipt.error:
        raise ValueError(receipt.error)
    verify = partial(_verify_migration, root, ref, branch, claim, questions, receipt.commit)

    if why := _migration_cleanup(root, base, tip, branch, verify):
        raise ValueError(f"questions published; leaf cleanup pending: {why}")
    print("Leaf ledger restored in a corrective commit. Inspect the new tip before landing.")


def _finish(argv: list[str] | None) -> None:
    arguments = argv if argv is not None else sys.argv[1:]
    args = parse_finish_args(arguments)
    from specy_road.bundled_scripts.mark_implementation_reviewed import dispatch_finish_review

    if dispatch_finish_review(args, arguments):
        return
    args.retry_command = shlex.join(["specy-road", "finish-this-task", *arguments])
    root = resolve_repo_root(args)
    with pickup_finish_lock(root, operation="finish-this-task"):
        if args.migrate_open_questions:
            if args.repo_root is None or not args.repo_root.is_absolute():
                raise SpecyError("--migrate-open-questions requires --repo-root ABSOLUTE_LEAF", 2)
            try:
                return migrate_open_questions(root)
            except ValueError as exc:
                raise SpecyError(str(exc), 1) from exc
        _finish_locked(root, args)


def _snapshot_landing_undo(root: Path, branch: str, ctx: dict):
    """Retain generated files and any prior review copy alongside the active work documents."""
    undo = merge_undo_snapshot(root, branch, ctx)
    if undo is not None:
        paths = pre_commit_paths(root, ctx["node_id"], ctx["sess_path"])
        previous = snapshot_pre_commit(root, [rel for rel in paths if rel not in undo.entries])
        undo.entries.update(previous.files)
        undo.modes.update(previous.modes)
    return undo


def _finish_locked(root: Path, args) -> None:
    branch = current_branch(root)
    if not branch.startswith("feature/rm-"):
        print(
            f"error: current branch '{branch}' is not a roadmap feature branch "
            "(expected feature/rm-<codename>).",
            file=sys.stderr,
        )
        raise SystemExit(1)
    on_complete_override_or_exit(
        root, cli=args.on_complete, branch=branch,
        acknowledged=args.override_on_complete,
    )

    ctx = _resolve_main_context(root, args, branch)
    codename, reg, nodes = ctx["codename"], ctx["reg"], ctx["nodes"]
    node, node_id = ctx["node"], ctx["node_id"]
    work_dir, sess_path, on_mode = ctx["work_dir"], ctx["sess_path"], ctx["on_mode"]
    ib, gw_remote = ctx["ib"], ctx["gw_remote"]

    # Validate first; a failure before the bookkeeping commit puts every path back.
    with (_strict_failure_context(root, args, on_mode, branch, node_id),
          bookkeeping_guard(root, node_id, sess_path)):
        # F-015: snapshot the work-packet brief + impl-summary into a PR body
        # markdown BEFORE the cleanup pass deletes the source files. Only when
        # a PR/MR is actually expected (on_mode == 'pr' or 'auto').
        pr_body_path = _maybe_write_pr_body(
            on_mode=on_mode, work_dir=work_dir, node_id=node_id, node=node,
            codename=codename, branch=branch, integration_branch=ib,
        )

        undo = _snapshot_landing_undo(root, branch, ctx)
        bookkeeping_commit_phase(
            root, args, codename, node_id, branch, reg,
            pr_body_path=pr_body_path, sess_path=sess_path,
            pr_integration=(ib, gw_remote) if on_mode == "pr" and not ctx["rollup"] else None,
        )
    _end_leaf_workers(root, node_id)
    mr_manual = merge_request_requires_manual_approval(root)
    cleanup = should_cleanup_work_artifacts_on_finish(
        root, no_cleanup_work_cli=args.no_cleanup_work,
    )

    if try_milestone_rollup_finish(
        root,
        args,
        work_dir=work_dir,
        node_id=node_id,
        nodes=nodes,
        branch=branch,
        sess_path=sess_path,
        ib=ib,
        gw_remote=gw_remote,
    ):
        if cleanup:
            remove_main_checkout_pickup_files(root, node_id)
        return

    apply_on_complete_mode(
        root,
        args,
        on_mode=on_mode,
        branch=branch,
        sess_path=sess_path,
        ib=ib,
        gw_remote=gw_remote,
        mr_manual=mr_manual,
        node_id=node_id,
        node=node,
        pr_body_path=pr_body_path,
        undo=undo,
    )
    close_merged_checkout(
        root, node_id=node_id, branch=branch, ib=ib, on_mode=on_mode,
        delete_branch=args.delete_branch, cleanup=cleanup,
    )


if __name__ == "__main__":
    main()
