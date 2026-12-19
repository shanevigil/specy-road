"""Merge a feature branch into the integration branch (local git, then push).

F-012: ``--on-complete merge`` previously fell through to the PR-instructions
tail when ``git checkout <integration_branch>`` failed (e.g. the configured
integration_branch did not exist locally). This module now validates the
integration branch ref **before** any state-changing git operations and
returns a structured error so the caller can surface a hard failure instead
of misleading PR instructions.

Registry and generated files are resolved, not merged. ``roadmap/registry.yaml``
is a keyed collection and ``roadmap.md`` / ``roadmap-context.md`` are generated
in full, so a line-based 3-way merge of any of them can conflict -- leaving a
finish half-done -- or succeed while keeping a claim row both lanes removed. The
merge is therefore staged, those three paths are recomputed from the integration
branch plus the merged graph, and only then is the merge commit created. See
:mod:`specy_road.finish_land_deterministic`.

When the integration branch is checked out in another worktree (``worker
delegate``'s layout: the coordinator's checkout on ``main``, the leaf in
``work/.worktrees/<codename>``), ``git checkout`` of it here is impossible, so
the merge runs in that worktree instead -- only when it has no uncommitted
changes to tracked files, so another checkout's work is never touched.

Each ``nested_repos`` repository holding the feature branch is merged and
pushed first (:mod:`specy_road.nested_repos`); a failure there returns before
the main repository moves.

Before merge mode pushes, the configured land check runs on the merge commit.
Each leaf passes its own review, yet the combined tree that lands on the
integration branch is one nobody ran: two leaves can each be green and red
together, and a clean merge at finish lands a tree no reviewer saw. In merge
mode finish builds that merge commit locally and only then pushes, so the
project's gate (the ``checks:`` entries with ``when: land`` in
``roadmap/git-workflow.yaml``, or ``--land-check-cmd``) runs here, on
exactly the commit that would become the new tip, in a detached temporary
worktree so neither checkout is touched. Off when neither is set; pr mode
never gets here, because there CI owns the merge result.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

from specy_road.checks_config import check_commands
from specy_road.finish_bookkeeping_undo import PreCommitSnapshot, restore_pre_commit, snapshot_pre_commit
from specy_road.finish_land_deterministic import merge_feature_deterministically, merge_in_progress
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.git_subprocess import git_code, git_ok, git_root
from specy_road.nested_repos import land_nested_branches
from specy_road.runtime_paths import project_prefix
from specy_road.workflow_prefs import LAND_LOCAL, root_land

#: How much of a failing check's output the error repeats.
TAIL_LINES = 20


def _ref_exists_local(repo: Path, ref: str) -> bool:
    code, _ = git_code(["rev-parse", "--verify", ref], repo)
    return code == 0


def integration_branch_present(
    repo: Path, remote: str, integration_branch: str
) -> tuple[bool, str]:
    """Return (ok, where) — either ``refs/heads/<branch>`` or remote-tracking ref."""
    if _ref_exists_local(repo, f"refs/heads/{integration_branch}"):
        return True, f"refs/heads/{integration_branch}"
    if _ref_exists_local(repo, f"refs/remotes/{remote}/{integration_branch}"):
        return True, f"refs/remotes/{remote}/{integration_branch}"
    return False, ""


def holder_project_root(repo: Path, holder: Path) -> Path:
    """The project root inside ``holder``, another worktree of the same repository.

    ``git worktree list`` names the holder's git root; ``repo`` is this
    checkout's project root, which in the nested layout sits below its git
    root. The landing resolves registry and generated files relative to the
    project root, so it must run there in the holder too.
    """
    return holder / project_prefix(repo)


def integration_worktree(repo: Path, integration_branch: str) -> Path | None:
    """Another worktree with ``integration_branch`` checked out, or ``None``.

    ``git worktree list`` names git roots. ``repo`` is the project root, which
    in the nested layout sits below its git root. Compare those roots: this
    checkout is not another worktree, so a later delete switches it onto the
    integration branch instead of detaching.
    """
    here = git_root(repo)
    _ok, out = git_ok(["worktree", "list", "--porcelain"], repo)
    path: Path | None = None
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line == f"branch refs/heads/{integration_branch}" and path is not None:
            return None if path.resolve() == here else path
    return None


def integration_worktree_problem(repo: Path, integration_branch: str) -> str | None:
    """Why the landing cannot run in the other worktree holding the branch, or ``None``.

    Untracked files do not count: a coordinator checkout routinely holds
    untracked pickup briefs, and a merge that would overwrite one is refused by
    git itself before it changes anything -- except ``roadmap.md`` and
    ``roadmap-context.md``, which the landing regenerates in place.
    """
    holder = integration_worktree(repo, integration_branch)
    if holder is None:
        return None
    ok, out = git_ok(["status", "--porcelain", "--untracked-files=no"], holder)
    if not ok:
        return (
            f"{integration_branch!r} is checked out in {holder}, but could not read "
            f"the status of {holder} ({out or 'git did not run'}); finish lands the "
            "merge there only when it is known to be clean. Fix or prune that "
            "worktree, then re-run."
        )
    if not out:
        if merge_in_progress(holder):
            return f"{integration_branch!r} in {holder} already has an unfinished merge; finish it before retrying."
        return None
    return (
        f"{integration_branch!r} is checked out in {holder} with uncommitted "
        "changes; finish lands the merge in that worktree and never touches "
        "another checkout's changes. Commit or stash them there, then re-run."
    )


def _checkout_feature_after_landing(
    repo: Path, feature_branch: str, landed: bool, err: str,
) -> tuple[bool, str]:
    """Check ``feature_branch`` out after the landing attempt.

    When the merge (and the push, in push mode) succeeded, a failing checkout
    is ``(True, warning)`` naming ``git checkout <feature>``: the landing
    stands. When the merge or push failed, that failure is returned unchanged
    so the caller still undoes bookkeeping.
    """
    code, out = git_code(["checkout", "--no-overwrite-ignore", feature_branch], repo)
    if not landed:
        if code and git_ok(["symbolic-ref", "--short", "HEAD"], repo)[1] != feature_branch:
            err += f"\n  Restoring the feature checkout with git checkout {feature_branch} also failed: {out}"
        return False, err
    if code != 0:
        return True, (
            "warning: landing succeeded, but checking out the feature branch failed; "
            f"run `git checkout {feature_branch}`"
        )
    return True, ""


def _reset_integration(tree: Path, integration_branch: str, pre: str, *, clean: bool) -> tuple[bool, str]:
    """Put ``integration_branch`` (checked out in ``tree``) back at ``pre``; a note on failure."""
    # A clean destination has no tracked edits to keep; discard partial resolver writes
    # even when they affect a tracked path whose blob was identical on both branches.
    code, out = git_code(["reset", "--hard" if clean else "--keep", pre], tree)
    if code == 0:
        return True, f"Local {integration_branch} is back at {pre[:12]}."
    return False, f"Resetting local {integration_branch} to {pre[:12]} also failed: {out}"


def tracking_ref_snapshot(repo: Path, *, remote: str, integration_branch: str) -> str:
    """The commit ``remote/integration_branch`` names, or ``""`` when that ref does not exist.

    Taken before finish's first fetch, so a failed land check can put the ref
    back where finish found it.
    """
    ref = f"refs/remotes/{remote}/{integration_branch}"
    ok, sha = git_ok(["rev-parse", "--verify", "--quiet", ref], repo)
    return sha if ok else ""


def _restore_tracking(tree: Path, remote: str, integration_branch: str, before: str) -> str:
    """Put ``remote/integration_branch`` back at ``before`` (absent when ``""``).

    Returns a note either way.
    """
    ref = f"refs/remotes/{remote}/{integration_branch}"
    code, out = git_code(["update-ref", ref, before] if before else ["update-ref", "-d", ref], tree)
    if code != 0:
        return f"Restoring {remote}/{integration_branch} also failed: {out}"
    return f"{remote}/{integration_branch} is back at {before[:12] or 'its absence'}."


# ---------------------------------------------------------------------------
# Land check on the merge commit before the push
# ---------------------------------------------------------------------------


def _run_streaming(cmd: str, cwd: Path) -> tuple[int, list[str]]:
    """Run ``cmd`` through the shell, echoing its output; return (exit, last lines)."""
    tail: deque[str] = deque(maxlen=TAIL_LINES)
    proc = subprocess.Popen(
        cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace",
    )
    for line in proc.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()   # under `2>&1 | tee`, ahead of whatever finish reports next
        tail.append(line.rstrip("\n"))
    return proc.wait(), list(tail)


def run_land_check(tree: Path, cmd: str, *, commit: str | None = None) -> str | None:
    """Run ``cmd`` at the project root of a detached worktree of ``tree``'s HEAD.

    ``tree`` is the project root of the checkout holding the new merge commit;
    in the nested layout the command runs in ``<worktree>/<project prefix>``,
    just as it would from the project root of a normal checkout. The worktree
    is always removed. Returns ``None`` when the command exits 0, else the
    error to report. Only this worktree is removed: a repository-wide
    ``git worktree prune`` would also drop other checkouts' stale registrations.
    """
    sha = commit or _ref_sha(tree, "HEAD")
    if not sha:
        return f"could not read HEAD for land check: {cmd}"
    holder = Path(tempfile.mkdtemp(prefix="specy-road-land-check-"))
    worktree = holder / "tree"
    code, out = git_code(["worktree", "add", "--detach", str(worktree), sha], tree)
    if code != 0:
        shutil.rmtree(holder, ignore_errors=True)
        return f"could not create a worktree of {sha} for the land check: {out}"
    try:
        print(f"\nland check on {sha[:12]}: {cmd}")
        rc, tail = _run_streaming(cmd, worktree / project_prefix(tree))
    finally:
        git_code(["worktree", "remove", "--force", str(worktree)], tree)
        shutil.rmtree(holder, ignore_errors=True)
    if rc == 0:
        return None
    shown = "\n".join(f"    {line}" for line in tail) or "    (no output)"
    return (
        f"land check failed on merge commit {sha[:12]}; nothing was pushed.\n"
        f"  command: {cmd}\n"
        f"  exit code: {rc}\n"
        f"  last {TAIL_LINES} lines of its output:\n{shown}"
    )


def run_land_checks(tree: Path, cmds: list[str], *, commit: str | None = None) -> str | None:
    """Run each land check in order (:func:`run_land_check`).

    Returns the first failure's error, or ``None`` when every one passed.
    """
    for cmd in cmds:
        if (problem := run_land_check(tree, cmd, commit=commit)) is not None:
            return problem
    return None


def _checked_landing(
    tree: Path, ib: str, branch: str, checks: list[str], remote: str | None,
    feature_sha: str | None, bookkeeping_sha: str | None, destination_sha: str | None,
    merged: list[bool],
) -> tuple[bool, str]:
    """Advance integration, merge the candidate, and publish only the object checked."""
    if remote and _ref_exists_local(tree, f"refs/remotes/{remote}/{ib}"):
        code, out = git_code(["merge", "--ff-only", "--no-overwrite-ignore", f"{remote}/{ib}"], tree)
        if code:
            return False, f"fast-forward {ib} to {remote}/{ib} failed (sync the integration branch locally, then retry): {out}"
    if destination_sha and _ref_sha(tree, "HEAD") != destination_sha:
        return False, f"destination {ib} moved from {destination_sha}; inspect the new destination and retry"
    ok, out = merge_feature_deterministically(
        tree, integration_branch=ib, feature_branch=branch,
        feature_sha=feature_sha, bookkeeping_sha=bookkeeping_sha,
    )
    if not ok:
        return False, out
    merged[0] = True
    checked = _ref_sha(tree, "HEAD")
    if checked is None:
        return False, f"could not read the merge commit on {ib} for its land checks"
    if problem := run_land_checks(tree, checks, commit=checked):
        return False, problem
    if remote:
        code, out = git_code(["push", remote, f"{checked}:refs/heads/{ib}"], tree)
        if code:
            return False, (f"git push {remote} {ib} failed: {out}. If {remote}/{ib} moved, "
                           "re-running merges onto its new tip and runs the land check again.")
    return True, ""


def _restore_failed_landing(
    tree: Path, integration_branch: str, snap: PreCommitSnapshot, merged: bool,
    tracked: str, detail: str,
) -> str:
    """Reset integration and restore its recorded generated views after a failed landing."""
    if merge_in_progress(tree):
        code, out = git_code(["merge", "--abort"], tree)
        if code:
            detail += f"\n  git merge --abort in {tree} failed: {out}"
    status_ok = True
    if merged:
        status_ok, tracked = git_ok(["status", "--porcelain", "--untracked-files=no"], tree)
    reset_ok, reset_detail = _reset_integration(
        tree, integration_branch, snap.head, clean=status_ok and not tracked,
    )
    detail += f"\n  {reset_detail}"
    if merged and not reset_ok:
        detail += f"\n  Local {integration_branch} remains at the merge commit; pre-merge commit: {snap.head}."
    for path, problem in restore_pre_commit(tree, snap, restore_index=reset_ok or not merged).items():
        detail += f"\n  Restoring {path} in {tree} also failed: {problem}"
    return detail


def _merge_in_checkout(
    tree: Path, *, integration_branch: str, feature_branch: str, land_checks: list[str],
    remote: str | None = None, tracking_before: str = "", feature_sha: str | None = None,
    bookkeeping_sha: str | None = None, destination_sha: str | None = None,
) -> tuple[bool, str]:
    """Restore the integration holder on every unsuccessful ordinary landing before publication.

    Git restores tracked content. The generated views can have been untracked or ignored even
    in a clean holder, so retain their actual contents and the pre-merge index before any ff.
    """
    if merge_in_progress(tree):
        return False, f"{integration_branch} already has an unfinished merge; finish it before retrying"
    status_ok, tracked = git_ok(["status", "--porcelain", "--untracked-files=no"], tree)
    if not status_ok:
        return False, f"could not inspect the tracked files of {integration_branch} before merging"
    snap = snapshot_pre_commit(tree, list(GENERATED_COMMITTED))
    if not snap.head:
        return False, f"could not read the original tip of {integration_branch} before merging"
    merged = [False]
    try:
        ok, detail = _checked_landing(
            tree, integration_branch, feature_branch, land_checks, remote, feature_sha,
            bookkeeping_sha, destination_sha, merged,
        )
    except (Exception, SystemExit) as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    if ok:
        return True, detail

    detail = _restore_failed_landing(tree, integration_branch, snap, merged[0], tracked, detail)
    if remote:
        detail += f" {_restore_tracking(tree, remote, integration_branch, tracking_before)}"
    return False, detail


def land_checked_merge(
    repo: Path, *, integration_branch: str, feature_branch: str, land_check_cmd: str | None,
    remote: str | None = None, tracking_before: str = "", feature_sha: str | None = None,
    bookkeeping_sha: str | None = None, destination_sha: str | None = None,
) -> tuple[bool, str]:
    """Use the existing integration holder or switch this checkout for the duration of landing."""
    problem = integration_worktree_problem(repo, integration_branch)
    if problem is not None:
        return False, problem
    # nested_repos: each nested branch lands first, so a failure there stops
    # the landing before the main repository moves.
    ok, err = land_nested_branches(repo, feature_branch)
    if not ok:
        return False, err
    checks = check_commands(repo, "land", cli=land_check_cmd)
    holder = integration_worktree(repo, integration_branch)
    tree = holder_project_root(repo, holder) if holder else repo
    if not holder:
        code, out = git_code(["checkout", "--no-overwrite-ignore", integration_branch], repo)
        if code:
            reason = f"git checkout {integration_branch} failed: {out}"
            # post-checkout hooks can fail after Git has already switched branches.
            if git_ok(["symbolic-ref", "--short", "HEAD"], repo)[1] == integration_branch:
                return _checkout_feature_after_landing(repo, feature_branch, False, reason)
            return False, reason
    try:
        ok, err = _merge_in_checkout(
            tree, integration_branch=integration_branch, feature_branch=feature_branch,
            land_checks=checks, remote=remote, tracking_before=tracking_before,
            feature_sha=feature_sha, bookkeeping_sha=bookkeeping_sha, destination_sha=destination_sha,
        )
    except OSError as exc:
        # An unreadable index or generated file prevents even the pre-merge snapshot.
        ok, err = False, f"could not capture {integration_branch} in {tree}: {exc}"
    return (ok, err) if holder else _checkout_feature_after_landing(repo, feature_branch, ok, err)


def _ref_sha(repo: Path, ref: str) -> str | None:
    ok, sha = git_ok(["rev-parse", "--verify", "--quiet", ref], repo)
    return sha if ok else None


def _is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    ok, _ = git_ok(["merge-base", "--is-ancestor", ancestor, descendant], repo)
    return ok


def _rev_list_count(
    repo: Path, tips: list[str], exclude: list[str] | None = None,
) -> int:
    """Count commits reachable from ``tips``, optionally excluding ``exclude``.

    ``exclude is None`` counts the entire reachable set (no remote-tracking
    baseline). Shared ancestry across ``tips`` is counted once.
    """
    args = ["rev-list", "--count", *tips]
    if exclude is not None:
        args += ["--not", *exclude]
    code, out = git_code(args, repo)
    if code != 0 or not out.strip().isdigit():
        return 0
    return int(out.strip())


def _integration_tip_after_ff(
    repo: Path, *, remote: str, integration_branch: str,
) -> str | None:
    """Integration ``HEAD`` after the landing's ``merge --ff-only`` to the tracking ref."""
    local = _ref_sha(repo, f"refs/heads/{integration_branch}")
    tracked = _ref_sha(repo, f"refs/remotes/{remote}/{integration_branch}")
    if local and tracked:
        if _is_ancestor(repo, local, tracked):
            return tracked
        if _is_ancestor(repo, tracked, local):
            return local
        return local
    return local or tracked


def landing_destination(repo: Path, ib: str, remote: str) -> tuple[str, str | None]:
    """Resolve the pre-merge destination without advancing any local or remote-tracking ref."""
    local_ref = f"refs/heads/{ib}"
    local = _ref_sha(repo, local_ref)
    if root_land(repo) == LAND_LOCAL:
        return local_ref, local
    tracking = f"refs/remotes/{remote}/{ib}"
    ok, observed = git_ok(["ls-remote", "--refs", remote, local_ref], repo)
    if not ok:
        return tracking, None
    if not observed:
        return local_ref, local
    tip = observed.split()[0]
    if not _ref_exists_local(repo, f"{tip}^{{commit}}"):
        ok, _ = git_ok(["fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", remote, tip], repo)
        if not ok:
            return tracking, None
    if local and local != tip and _is_ancestor(repo, tip, local):
        return local_ref, local
    return tracking, tip


def _feature_merge_adds_commit(repo: Path, integration_tip: str, feature_branch: str) -> bool:
    ok, _ = git_ok(["merge-base", "--is-ancestor", feature_branch, integration_tip], repo)
    return not ok


def merge_push_disclosure_counts(
    repo: Path, *, remote: str, integration_branch: str, feature_branch: str,
) -> tuple[int, int]:
    """Return ``(total_commits_on_push, not_from_leaf)`` for merge-mode disclosure.

    ``total`` is every commit newly reachable on the pushed integration ref:
    local integration history, feature-only commits, and the landing merge
    commit, with shared ancestry counted once. ``not_from_leaf`` is the subset
    not reachable from ``feature_branch``.
    """
    integration_tip = _integration_tip_after_ff(
        repo, remote=remote, integration_branch=integration_branch,
    )
    if integration_tip is None:
        return 0, 0
    tracked = _ref_sha(repo, f"refs/remotes/{remote}/{integration_branch}")
    baseline = [tracked] if tracked is not None else None
    not_from_exclude = [*(baseline or []), feature_branch]
    not_from_leaf = _rev_list_count(repo, [integration_tip], exclude=not_from_exclude)
    total = _rev_list_count(
        repo, [integration_tip, feature_branch], exclude=baseline,
    )
    if _feature_merge_adds_commit(repo, integration_tip, feature_branch):
        total += 1
    return total, not_from_leaf


def print_merge_push_notice(
    repo: Path, *, remote: str, integration_branch: str, feature_branch: str,
) -> None:
    """Tell the operator what merge mode will push before it runs."""
    git_code(["fetch", remote], repo)
    total, not_from_leaf = merge_push_disclosure_counts(
        repo,
        remote=remote,
        integration_branch=integration_branch,
        feature_branch=feature_branch,
    )
    print(
        f"\nMerge mode will merge {feature_branch!r} into {integration_branch!r} "
        f"and push {remote}/{integration_branch}."
    )
    total_word = "commit" if total == 1 else "commits"
    print(
        f"  The push will carry {total} {total_word} "
        f"({not_from_leaf} not from {feature_branch!r})."
    )


def land_merge_feature_into_integration(
    repo: Path,
    *,
    remote: str,
    integration_branch: str,
    feature_branch: str,
    land_check_cmd: str | None = None,
    tracking_before: str | None = None,
    feature_sha: str | None = None, bookkeeping_sha: str | None = None, destination_sha: str | None = None,
) -> tuple[bool, str]:
    """
    Fetch, checkout integration, fast-forward to remote tracking ref, merge feature,
    push integration, checkout feature. When another worktree has the
    integration branch checked out, merge and push there instead (refusing if
    it has uncommitted changes) and leave this checkout alone.

    ``land_check_cmd`` is the ``--land-check-cmd`` value: ``None`` falls back
    to the ``checks:`` entries with ``when: land``, ``""`` skips the land check
    (:func:`specy_road.checks_config.check_commands`). ``tracking_before`` is the
    :func:`tracking_ref_snapshot` the caller took before its own first fetch;
    ``None`` takes it here, before this function's fetch.

    Returns (True, "") on success, (True, warning) when only the final
    feature-branch checkout failed, or (False, message) on failure. Failure
    messages are structured so callers can surface a hard error rather than
    silently falling back to PR instructions (F-012).
    """
    if tracking_before is None:
        tracking_before = tracking_ref_snapshot(
            repo, remote=remote, integration_branch=integration_branch,
        )
    code, out = git_code(["fetch", remote], repo)
    if code != 0:
        return False, f"git fetch {remote} failed: {out}"

    # F-012: verify integration_branch actually exists locally OR remotely
    # BEFORE doing anything destructive. If the user's git-workflow.yaml
    # points at a branch name that doesn't exist (e.g. 'main' on a 'master'
    # repo), bail with a clear error rather than confusing checkout output.
    ok, _ref = integration_branch_present(repo, remote, integration_branch)
    if not ok:
        return (
            False,
            f"integration branch {integration_branch!r} does not exist "
            f"locally or on {remote!r}. Check roadmap/git-workflow.yaml: "
            "the integration_branch must match a real branch in your repo. "
            f"To create it locally from {remote}, run: "
            f"git fetch {remote} && git branch {integration_branch} "
            f"{remote}/{integration_branch}",
        )

    return land_checked_merge(
        repo, remote=remote, integration_branch=integration_branch, feature_branch=feature_branch,
        land_check_cmd=land_check_cmd, tracking_before=tracking_before, feature_sha=feature_sha,
        bookkeeping_sha=bookkeeping_sha, destination_sha=destination_sha,
    )
