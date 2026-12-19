"""PR/MR tail and merge-to-integration after finish-this-task bookkeeping."""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn

from specy_road.milestone_rollup_git import push_branch
from specy_road.merged_branch import delete_merged_branch, merged_into
from specy_road.finish_bookkeeping_undo import (
    BookkeepingSnapshot, UndoOutcome, one_line, undo_bookkeeping, undo_report,
)
from specy_road.finish_land_deterministic import codename_from_branch, destination_registry
from specy_road.errors import SpecyError
from specy_road.runtime_paths import project_prefix
from specy_road.finish_land_integration import (
    integration_worktree,
    landing_destination,
    integration_worktree_problem,
)
from specy_road.finish_land_local import land_on_integration
from specy_road.finish_on_complete_override import needs_override, session_for_branch
from specy_road.repo_ops import assert_working_tree_clean, current_branch
from specy_road.review_target import full_sha
from specy_road.operator_decision import committed_claim
from specy_road.finish_work_artifacts import main_git_root, remove_main_checkout_pickup_files
from specy_road.git_subprocess import git_ok
from specy_road.git_workflow_config import should_cleanup_work_artifacts_on_finish
from specy_road.on_complete_session import remove_on_complete_session
from specy_road.registry_remote_overlay_merge import read_registry_at_ref
from specy_road.workflow_prefs import LAND_LOCAL, root_land

if TYPE_CHECKING:
    from specy_road.feature_rm_registry import RetryCheck


def print_finish_tail(
    args: argparse.Namespace,
    *,
    node_id: str,
    node: dict,
    branch: str,
    integration_branch: str,
    mr_manual: bool,
    heading_merge_pending: bool = False,
    pr_body_path: Path | None = None,
) -> None:
    title = f"[{node_id}] {node.get('title', '')}"
    print()
    print("-" * 60)
    if heading_merge_pending:
        print(
            "Merge pending — open a PR/MR (GitHub: PR, GitLab: MR), "
            "or resolve locally:",
        )
        print()
    if not args.push:
        print("Branch ready. Push and open a PR/MR:")
        print(f"  git push -u {args.remote} {branch}")
    else:
        print("Branch pushed. Open a PR/MR:")
    # F-015: pass --body-file (gh) / --description-file (glab) so the PR
    # opens with the impl-summary + work-packet brief snapshot inlined.
    body_arg_gh = ""
    body_arg_glab = ""
    if pr_body_path is not None:
        body_arg_gh = f' --body-file "{pr_body_path}"'
        body_arg_glab = f' --description-file "{pr_body_path}"'
    print(
        f'  gh pr create --base {integration_branch} --head {branch} '
        f'--title "{title}"{body_arg_gh}'
    )
    print(
        "  (GitLab: `glab mr create --target-branch "
        f"{integration_branch} --source-branch {branch} "
        f'--title "{title}"{body_arg_glab}`)',
    )
    if pr_body_path is not None:
        print(
            f"  (Body snapshot: {pr_body_path} — F-015. The roadmap may "
            "evolve after the PR opens; this snapshot does not.)"
        )
    if mr_manual:
        print(
            "  Merge requests require manual approval — wait for the maintainer’s decision, "
            "then merge.",
        )
    print("-" * 60)


def print_pr_gated_state(
    *, node_id: str, branch: str, integration_branch: str
) -> None:
    """Spell out the two-branch state ``on_complete: pr`` leaves behind.

    The node is Complete and the claim released on the feature branch, while
    the integration branch still shows neither — correct under F-007, and the
    single most misread moment in the workflow, because "finished" and
    "available again" look identical from the integration branch alone.
    """
    print()
    print(f"Where things stand (on_complete: pr) — until the PR merges into {integration_branch}:")
    print(f"  {node_id:<22} Complete on {branch}; unchanged on {integration_branch}")
    print(f"  {'registry claim':<22} released on {branch}; still held on {integration_branch}")
    print(
        "  The claim is what keeps this leaf off the available list, so leave "
        "it in place.\n"
        "  Merging the PR is what closes the node on "
        f"{integration_branch}. Do not re-pick it,\n"
        "  and do not abort it — `abort-task-pickup` deletes the branch and "
        "the work with it.\n"
        f"  Cleaning up stops here: do not merge {branch} into "
        f"{integration_branch} yourself or delete it;\n"
        "  the team decides whether to merge the PR, and `doctor --prune --kind branches` "
        "removes the branch once the PR has merged it."
    )


def landing_error_line(ib: str, err_msg: str) -> str:
    """The one outcome line; a multi-line reason goes to stdout in full first (M15.40 A1)."""
    if "\n" in err_msg.strip():
        print(f"\nlanding to {ib} failed:\n" + "\n".join(f"  {ln}" for ln in err_msg.strip().splitlines()))
    sys.stdout.flush()
    return f"\nerror: could not land merge to {ib}: {one_line(err_msg)}"


PERSON_RETRY_STEP = (
    " This retry lands differently from the configured mode, so a person decides it and runs it in "
    "their own terminal; finish tells them how to confirm. An agent stops here or uses "
    "--on-complete pr."
)


def _merge_retry_command(
    repo: Path | None, branch: str | None, *, committed: bool, delete_branch: bool,
    land_check_cmd: str | None, push_remote: str | None, no_milestone_rollup: bool = False,
) -> tuple[str, str]:
    """The landing options to repeat after undo or a partial finish, and the person's step.

    The command never carries the acknowledgement flag: the reader may be an agent, and that flag
    is a person's choice. When the retry would need it (the lookup the retry itself makes, with
    ``branch``'s pickup session), the second value is :data:`PERSON_RETRY_STEP`, else empty.
    """
    again = "specy-road finish-this-task"
    session = session_for_branch(repo, branch) if repo is not None and branch else None
    override = repo is not None and needs_override(repo, "merge", session=session)
    if committed or override:
        again += " --on-complete merge"
    if no_milestone_rollup:
        again += " --no-milestone-rollup"
    if delete_branch:
        again += " --delete-branch"
    if land_check_cmd is not None:
        again += f" --land-check-cmd {shlex.quote(land_check_cmd)}"
    if push_remote is not None:
        again += f" --push --remote {shlex.quote(push_remote)}"
    return again, PERSON_RETRY_STEP if override else ""


def merge_landing_failed(
    ib: str, err_msg: str, *, delete_branch: bool = False, land_check_cmd: str | None = None,
    repo: Path | None = None, undo: UndoOutcome | None = None, push_remote: str | None = None,
    branch: str | None = None, candidate: str | None = None, destination_ref: str | None = None,
    node_id: str | None = None, no_milestone_rollup: bool = False,
) -> NoReturn:
    """Exit 1 after a failed merge landing, naming the re-run that retries it.

    ``undo`` is what this run's undo of its own bookkeeping commit did (M15.40);
    :func:`undo_report` turns it into the next commands. The re-run is then a
    plain ``finish-this-task``, naming ``--on-complete merge`` when merge is not
    the configured mode. Without it the branch is one an earlier finish already
    committed, and the re-run has no pickup session file (the bookkeeping commit
    removed it). When merge is not the configured mode the re-run needs a
    person's acknowledgement, so the message names the person's step and never
    the flag (:func:`_merge_retry_command`).
    """
    again, person_step = _merge_retry_command(
        repo, branch, committed=undo is None, delete_branch=delete_branch,
        land_check_cmd=land_check_cmd, push_remote=push_remote, no_milestone_rollup=no_milestone_rollup,
    )
    if branch and node_id:
        print(f"Feature candidate {branch} at {candidate}; destination {destination_ref}.",
              file=sys.stderr)
        if "conflict" in err_msg.lower() or "edits roadmap content" in err_msg:
            if destination_ref.startswith("refs/remotes/"):
                name, ref = destination_ref.removeprefix("refs/remotes/").split("/", 1)
                print(f"Refresh {destination_ref} with `git fetch {shlex.quote(name)} "
                      f"{shlex.quote(ref)}`.", file=sys.stderr)
            print(f"On {branch}, run `git merge {shlex.quote(destination_ref)}`, resolve the "
                  "reported paths, stage them and commit the resolution.", file=sys.stderr)
        print(f"After committing a fix, file current evidence for each reviewer with "
              f"`specy-road review record {node_id} --ref {shlex.quote(branch)} "
              "--model MODEL --verdict pass --file NOTES.md`. "
              f"Retry the landing with `{again}`.", file=sys.stderr)
    print(landing_error_line(ib, err_msg), file=sys.stderr)
    if undo is None:
        state = (f"run `{again}` again on this branch: the bookkeeping is already committed, so it "
                 "retries only the landing. Or rerun with --on-complete pr to open a PR instead.")
    else:
        undo_error, state = undo_report(undo, again)
        if undo_error is not None:
            print(undo_error, file=sys.stderr)
    print(
        "\n--on-complete merge cannot fall back to PR instructions. "
        "Fix what the error above names, then " + state + person_step,
        file=sys.stderr,
    )
    raise SystemExit(1)


def merge_landing_preflight(repo: Path, ib: str) -> None:
    """Exit 1 before the bookkeeping commit when the merge could not land."""
    problem = integration_worktree_problem(repo, ib)
    if problem is not None:
        print(f"error: cannot land merge to {ib}: {problem}", file=sys.stderr)
        raise SystemExit(1)


def refuse_merge_of_foreign_claim(
    repo: Path, *, codename: str, ib: str, remote: str, tip: str = "HEAD",
) -> None:
    """Exit 1 before bookkeeping when merge would land a claim made on another branch.

    ``ib`` is the integration branch finish already resolved
    (:func:`specy_road.git_workflow_config.resolve_integration_defaults`). The
    registration commit is the newest one of ``codename`` reachable from ``tip``.
    When that commit is an ancestor of neither the local nor the remote-tracking
    ``ib``, the claim was not made on this branch: exit 1 and move nothing. No
    such commit means finish proceeds as it does today.
    """
    from specy_road.review_policy_pin import (
        PolicyUnreadable, newest_registration_commit,
    )

    try:
        sha = newest_registration_commit(repo, codename, tip)
    except PolicyUnreadable as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    if sha is None:
        return
    refs = (f"refs/heads/{ib}", f"refs/remotes/{remote}/{ib}")
    if any(git_ok(["merge-base", "--is-ancestor", sha, ref], repo)[0] for ref in refs):
        return
    print(
        f"error: {ib} does not contain this leaf's registration commit, so merge "
        "mode will not land the branch there. Re-run with "
        "SPECY_ROAD_INTEGRATION_BRANCH set to the branch the leaf was claimed "
        "on, or use --on-complete pr.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def delete_branch_preflight(on_mode: str, *, delete_branch: bool, rollup: bool = False) -> None:
    """Exit 1 before the bookkeeping commit when --delete-branch could delete unlanded work.

    A milestone rollup finish merges the leaf into the rollup branch, so ``pr``
    does not leave that leaf as the only copy.
    """
    if delete_branch and on_mode == "pr" and not rollup:
        print(
            "error: --delete-branch needs a merge landing (--on-complete merge "
            "or auto). Under pr the feature branch is the only copy of the "
            "work until the PR merges; delete it after that with "
            "`specy-road doctor --prune --kind branches`.",
            file=sys.stderr,
        )
        raise SystemExit(1)


def delete_landed_branch(
    repo: Path, *, branch: str, ib: str, remote: str, contained_in: str | None = None,
    local_only: bool = False,
) -> None:
    """Delete ``branch`` here and on ``remote`` now that it has landed.

    ``contained_in`` is the ref that holds the branch (the rollup branch, when
    the leaf merged there instead of into ``ib``). The checkout still moves to
    ``ib``, because a checked-out branch cannot be deleted; when another
    worktree holds ``ib``, this checkout detaches at it. Failures are reported,
    never fatal: the work has already landed. ``local_only`` (root ``land:
    local``, which pushes nothing) leaves the remote copy alone.
    """
    holder = integration_worktree(repo, ib)
    # A failed checkout needs no check of its own: git branch -d then refuses and says why.
    git_ok(["checkout", "--detach", ib] if holder else ["checkout", ib], repo)
    pushed = not local_only and git_ok(["rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}"], repo)[0]
    local_ok, remote_ok, failure = delete_merged_branch(
        repo, branch, contained_in or ib, remote, push=pushed,
    )
    if local_ok:
        where = f"detached at {ib} ({ib} is checked out in {holder})" if holder else f"on {ib}"
        print(f"[ok] deleted local branch {branch}; this checkout is now {where}")
    if remote_ok:
        print(f"[ok] deleted {branch} on {remote}")
    if failure is not None:
        sys.stdout.flush()
        print(f"[warn] --delete-branch: {failure['message']}", file=sys.stderr)


def _checkout_next_step(repo: Path, *, node_id: str, branch: str, ib: str) -> str:
    """The step for a checkout left on the landed ``branch``. It resolves no path and calls nothing
    that can raise, so the landing's result and exit status never depend on it.

    The main checkout, or one whose main checkout git cannot name, switches to ``ib``. A linked
    worktree is removed from the main checkout instead: ``git switch`` fails there while another
    checkout holds ``ib``. Pickup puts the leaf's worktree, a whole checkout, at
    ``<main project root>/work/.worktrees/<codename>``; ``repo`` is the project root inside it.
    """
    main = main_git_root(repo)
    if main is None:
        return f"git switch {ib}"
    prefix = Path(project_prefix(repo))  # "sr/" nested, "" at the git root
    here = Path(*repo.parts[:len(repo.parts) - len(prefix.parts)])  # this checkout's git root
    project = main / prefix  # the main checkout's project root
    if here == project / "work" / ".worktrees" / branch.removeprefix("feature/rm-"):
        prune = shlex.join(["specy-road", "worktree", "prune", node_id, "--repo-root", str(project)])
        return (f"remove this worktree with {prune} (it removes nested repositories' worktrees with it "
                "and names any other repository's worktree inside to remove first)")
    remove = shlex.join(["git", "-C", str(main), "worktree", "remove", str(here)])
    return ("remove each repository worktree inside this one first "
            f"(git -C <repository> worktree remove <dir>), then this worktree with {remove}")


def close_merged_checkout(
    repo: Path, *, node_id: str, branch: str, ib: str, on_mode: str,
    delete_branch: bool, cleanup: bool,
) -> None:
    """After finish returns: remove the main checkout's pickup files, then the checkout line.

    ``cleanup`` is the work-artifact cleanup decision, read on ``branch``
    before the landing could move this checkout. A pr finish removes the files
    and does not print the line. The line is the final one, and only for a
    merge or auto landing that left this checkout on ``branch`` without
    ``--delete-branch``.
    """
    if cleanup:
        remove_main_checkout_pickup_files(repo, node_id)
    if on_mode not in ("merge", "auto") or delete_branch or current_branch(repo) != branch:
        return
    step = _checkout_next_step(repo, node_id=node_id, branch=branch, ib=ib)
    print(f"[ok] this checkout is still on {branch} (landed into {ib}); next: {step}")


def report_landed(
    repo: Path, outcome: str, *, branch: str, ib: str, remote: str, delete_branch: bool,
    local_only: bool, sess_path: Path | None = None, push_remote: str | None = None,
) -> None:
    """Print ``[ok] <outcome>`` after session cleanup and ``--delete-branch``.

    Those steps print first. The outcome is not finish's last line: the main
    checkout's pickup files are removed after this returns, and a checkout that
    stays on the feature branch then prints the switch guidance.
    """
    if push_remote is not None:
        _publish_landed_feature(repo, branch, ib, remote, push_remote, delete_branch)
    if sess_path is not None:
        remove_on_complete_session(sess_path)
    if delete_branch:
        delete_landed_branch(repo, branch=branch, ib=ib, remote=remote, local_only=local_only)
    sys.stdout.flush()
    sys.stderr.flush()
    print(f"\n[ok] {outcome}", flush=True)


# What finish-this-task's bookkeeping commit writes; anything else in that commit was never reviewed.
_FINISH_WRITES = ("roadmap/", "roadmap.md", "roadmap-context.md", "work/", "planning/")


def stray_finish_paths(repo: Path, branch: str) -> list[str]:
    """Paths the branch tip changed that finish's bookkeeping never writes.

    git names paths from the repository root, so the finish writes are matched
    under the project prefix (``sr/roadmap/`` in the nested layout).
    """
    _ok, changed = git_ok(["diff", "--name-only", f"{branch}^", branch], repo)
    prefix = project_prefix(repo)
    writes = tuple(prefix + w for w in _FINISH_WRITES)
    return [p for p in changed.splitlines() if not p.startswith(writes)]


def _holds_claim_row(repo: Path, ref: str, codename: str | None) -> bool:
    doc = read_registry_at_ref(repo, ref, 30.0) or {}
    entries = doc.get("entries") or []
    return any(isinstance(e, dict) and e.get("codename") == codename for e in entries)


def refuse_unless_finish_tip(repo: Path, branch: str) -> None:
    """Exit 1 unless ``branch``'s tip is the finish bookkeeping commit.

    A commit added after it was never reviewed. The tip must be the commit
    that removed this leaf's registry row, and that commit must change only
    paths finish itself writes.
    """
    codename = codename_from_branch(branch)
    moved = (
        stray_finish_paths(repo, branch)
        or _holds_claim_row(repo, branch, codename)
        or not _holds_claim_row(repo, f"{branch}^", codename)
    )
    if not moved:
        return
    sys.stdout.flush()
    print(
        f"error: {branch} has moved past its finish-this-task commit; new commits "
        "need review before they land. Re-pick the leaf or open a new leaf for them.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def strict_push_preflight(repo: Path, push_remote: str | None) -> None:
    """Reject conflicting publication instructions before a strict local landing."""
    if push_remote is not None and root_land(repo) == LAND_LOCAL:
        sys.exit("error: --push conflicts with land: local; omit --push to land locally")


def _remote_tip(repo: Path, remote: str, branch: str) -> str:
    ok, tip = git_ok(["ls-remote", "--refs", remote, f"refs/heads/{branch}"], repo)
    if not ok:
        return "unknown"
    return tip.split()[0] if tip else "absent"


def _publish_landed_feature(
    repo: Path, branch: str, ib: str, remote: str, push_remote: str, delete_branch: bool,
) -> None:
    """After integration commits, a refused feature push leaves cleanup for the retry."""
    ok, error = push_branch(repo, push_remote, branch)
    if ok:
        return
    retry, person_step = _merge_retry_command(
        repo, branch, committed=True, delete_branch=delete_branch, land_check_cmd=None,
        push_remote=push_remote,
    )
    landed = f"{remote}/{ib} (observed {_remote_tip(repo, remote, ib)})"
    feature = f"{push_remote}/{branch} (observed {_remote_tip(repo, push_remote, branch)})"
    print(f"error: landed on {landed}; push to {feature} failed.\n{error}\n"
          f"Retry on {branch}: `{retry} --no-milestone-rollup`.{person_step}", file=sys.stderr)
    raise SystemExit(1)


def _check_pending_claim(
    repo: Path, branch: str, tip: str, finish: str, target: str,
    node: dict, entry: dict, registration: str | None,
) -> None:
    """A descendant can land only while the destination still holds this registration."""
    if merged_into(repo, finish, target):
        raise ValueError(f"the finish {finish} already landed; {tip} adds later work")
    claimed, pending, active_registration = committed_claim(repo, target, node, branch)
    identity = ("codename", "started", "owner")
    if (active_registration != registration or claimed.get("codename") != node["codename"]
            or pending.get("node_key", node["node_key"]) != node["node_key"]
            or any(pending.get(field) != entry.get(field) for field in identity)):
        raise ValueError(f"the destination holds a different registration for {branch}")
    from specy_road.feature_rm_registry import registry_claim_origin

    if registry_claim_origin(repo, f"{finish}^", entry) != registry_claim_origin(repo, target, pending):
        raise ValueError(f"{branch} and the destination do not share the original claim")


def _retry_proof(
    repo: Path, branch: str, node: dict, tip: str, target: str, ib: str,
    remote: str, retry_check: RetryCheck | None, destination_rows: list[dict],
    transition: tuple[str, dict, str | None],
) -> None:
    """Require the original registration and current review before landing a changed tip."""
    finish, entry, registration = transition
    has_claim = any(row.get("node_id") == node["id"] or row.get("branch") == branch
                    for row in destination_rows)
    if finish != tip or has_claim:
        _check_pending_claim(repo, branch, tip, finish, target, node, entry, registration)
    if finish != tip:
        if retry_check is None:
            raise ValueError("reviewing the changed candidate requires finish-this-task")
        assert_working_tree_clean(repo, except_work=True)
        retry_check(entry, node, ib, remote, tip=tip, destination=target)
        if full_sha(repo, branch) != tip:
            raise ValueError(f"{branch} moved while the candidate {tip} was being checked")


def retry_merge_landing(
    repo: Path, *, branch: str, ib: str, remote: str, delete_branch: bool = False,
    land_check_cmd: str | None = None, push_remote: str | None = None,
    retry_check: RetryCheck | None = None, no_milestone_rollup: bool = False,
) -> NoReturn:
    """Prove the earlier finish and land its tip or a currently reviewed descendant.

    Once the tip has landed on the selected destination, ``--delete-branch``
    requests branch deletion even if an earlier run already landed that tip.
    In either case, the YAML cleanup setting controls removal of the main
    checkout's pickup files. This retry has no ``--no-cleanup-work`` override.
    Read the node and cleanup setting on the feature branch before landing or
    deletion can switch the checkout. If deletion was not requested and the
    checkout still holds the feature branch, print the switch guidance.
    """
    from specy_road.feature_rm_registry import finish_already_done_on_branch, original_finish

    node = finish_already_done_on_branch(repo, branch)
    node_id = node["id"]
    tip = full_sha(repo, branch)
    ref, target = landing_destination(repo, ib, remote)
    cleanup = should_cleanup_work_artifacts_on_finish(repo, no_cleanup_work_cli=False)
    local = root_land(repo) == LAND_LOCAL
    where = f"local {ib}" if local else f"{ib} on {remote}"
    again, person_step = _merge_retry_command(
        repo, branch, committed=True, delete_branch=delete_branch, land_check_cmd=land_check_cmd,
        push_remote=push_remote, no_milestone_rollup=no_milestone_rollup)
    try:
        strict_push_preflight(repo, push_remote)
        if not target or not tip:
            raise ValueError(f"cannot resolve the feature or the destination {ref}")
        registry = destination_registry(repo, target) or {}
        published = target if local or ref.startswith("refs/remotes/") else _remote_tip(repo, remote, ib)
        already_landed = merged_into(repo, tip, published)
        transition = original_finish(repo, branch, tip, node)
        if not already_landed:
            merge_landing_preflight(repo, ib)
            _retry_proof(repo, branch, node, tip, target, ib, remote, retry_check,
                         registry.get("entries") or [], transition)
    except (ValueError, SpecyError, SystemExit) as exc:
        detail = str(exc) if not isinstance(exc, SystemExit) or isinstance(exc.code, str) else ""
        print(f"error: cannot land {branch} candidate {tip} on {ref} ({target}): {detail}. "
              f"Inspect the finish and registration; new commits need review. "
              f"Run `specy-road review status {node_id} --ref {shlex.quote(branch)}`, "
              f"then `{again}`.{person_step}", file=sys.stderr)
        raise SystemExit(1) from exc
    if already_landed:
        done = "" if delete_branch or push_remote else "; nothing to do"
        err_msg, outcome = "", f"{branch} is already merged into {where}{done}"
    else:
        ok, err_msg, outcome = land_on_integration(
            repo, remote=remote, ib=ib, branch=branch, land_check_cmd=land_check_cmd,
            feature_sha=tip, bookkeeping_sha=transition[0], destination_sha=target,
        )
        if not ok:
            merge_landing_failed(
                ib, err_msg, delete_branch=delete_branch, land_check_cmd=land_check_cmd,
                repo=repo, push_remote=push_remote, branch=branch, candidate=tip,
                destination_ref=ref, node_id=node_id, no_milestone_rollup=no_milestone_rollup,
            )
    if err_msg:
        print(err_msg, file=sys.stderr)
    report_landed(repo, outcome, branch=branch, ib=ib, remote=remote, push_remote=push_remote,
                  delete_branch=delete_branch, local_only=local)
    close_merged_checkout(
        repo, node_id=node_id, branch=branch, ib=ib, on_mode="merge",
        delete_branch=delete_branch, cleanup=cleanup,
    )
    raise SystemExit(0)


def _land_reporting_errors(
    repo: Path, *, on_mode: str, remote: str, ib: str, branch: str, land_check_cmd: str | None,
    destination_sha: str | None = None,
) -> tuple[bool, str, str]:
    """:func:`land_on_integration`; in merge mode an exception becomes a failure to undo and report."""
    try:
        options = {"destination_sha": destination_sha} if destination_sha else {}
        return land_on_integration(repo, remote=remote, ib=ib, branch=branch,
                                   land_check_cmd=land_check_cmd, **options)
    except Exception as e:  # noqa: BLE001 -- merge mode must still undo its bookkeeping and report
        if on_mode != "merge":
            raise
        return False, f"{type(e).__name__}: {e}", ""


def _undo_failed_landing(
    repo: Path, args: argparse.Namespace, branch: str, ib: str,
    node_id: str, err_msg: str, undo: BookkeepingSnapshot | None,
) -> NoReturn:
    """Restore the feature before printing recovery advice for the original candidate."""
    merge_landing_failed(
        ib, err_msg, delete_branch=args.delete_branch,
        land_check_cmd=args.land_check_cmd, repo=repo,
        undo=None if undo is None else undo_bookkeeping(repo, undo),
        push_remote=args.remote if args.push else None, branch=branch, node_id=node_id,
        candidate=undo.pre_sha if undo else full_sha(repo, branch),
        destination_ref=getattr(args, "destination_ref", None) or ib,
        no_milestone_rollup=getattr(args, "no_milestone_rollup", False),
    )


def apply_on_complete_mode(
    repo: Path,
    args: argparse.Namespace,
    *,
    on_mode: str,
    branch: str,
    sess_path: Path,
    ib: str,
    gw_remote: str,
    mr_manual: bool,
    node_id: str,
    node: dict,
    pr_body_path: Path | None = None,
    undo: BookkeepingSnapshot | None = None,
) -> None:
    """PR tail, or merge/auto land integration (exit 1 on merge failure).

    ``undo``: the state before this run's bookkeeping commit, put back when a merge landing fails.
    """
    if args.push and on_mode != "merge":
        ok, error = push_branch(repo, args.remote, branch)
        if not ok:
            sys.exit(error)
    if on_mode == "pr":
        print_finish_tail(
            args,
            node_id=node_id,
            node=node,
            branch=branch,
            integration_branch=ib,
            mr_manual=mr_manual,
            pr_body_path=pr_body_path,
        )
        print_pr_gated_state(
            node_id=node_id, branch=branch, integration_branch=ib
        )
        remove_on_complete_session(sess_path)
        return

    ok, err_msg, done_msg = _land_reporting_errors(
        repo, on_mode=on_mode, remote=gw_remote, ib=ib, branch=branch,
        land_check_cmd=args.land_check_cmd, destination_sha=getattr(args, "destination_sha", None),
    )
    if ok:
        if err_msg:
            print(err_msg, file=sys.stderr)
        report_landed(repo, done_msg, branch=branch, ib=ib, remote=gw_remote, sess_path=sess_path,
                      push_remote=args.remote if args.push and on_mode == "merge" else None,
                      delete_branch=args.delete_branch, local_only=root_land(repo) == LAND_LOCAL)
        return

    if on_mode == "merge":
        # F-012: --on-complete merge means MERGE. Do NOT print PR
        # instructions as a fallback — that's exactly the bug being fixed.
        _undo_failed_landing(repo, args, branch, ib, node_id, err_msg, undo)

    print(landing_error_line(ib, err_msg), file=sys.stderr)   # M15.40: after the check output
    # on_mode == "auto": fall back to PR tail only here.
    print(
        "\n(auto) Merge to integration failed — use PR/MR or fix locally "
        "(merge pending).",
        file=sys.stderr,
    )
    print_finish_tail(
        args,
        node_id=node_id,
        node=node,
        branch=branch,
        integration_branch=ib,
        mr_manual=mr_manual,
        heading_merge_pending=True,
        pr_body_path=pr_body_path,
    )
    raise SystemExit(1)
