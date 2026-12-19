#!/usr/bin/env python3
"""Undo a do-next-available-task pickup.

Deregister on the integration branch, drop or park the feature branch and clean work/.
From a linked worktree whose integration branch is checked out elsewhere, the
deregistration is committed in a temporary worktree and this worktree is removed
without switching the main checkout.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path

from specy_road.cli_args import add_base_arg, add_remote_arg
from specy_road.cli_entry import integration_defaults
from specy_road.feature_rm_registry import resolve_feature_rm_registry_context
from specy_road.finish_land_integration import integration_worktree
from specy_road.finish_work_artifacts import remove_main_checkout_pickup_files
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.git_subprocess import git_capture, git_ok, git_root, git_run, git_text
from specy_road.on_complete_session import (
    on_complete_session_path,
    remove_on_complete_session,
)
from specy_road.registration_pickup_commit import registration_commit_message
from specy_road.registry_remote_overlay_merge import read_registry_at_ref
from specy_road.registry_yaml import REGISTRY_REL, read_registry, registry_path, write_registry
from specy_road.repo_lock import pickup_finish_lock
from specy_road.repo_ops import current_branch
from specy_road.runtime_paths import add_repo_root_arg, project_prefix, resolve_repo_root

#: Why a tracked change blocks, by porcelain status letter (index, then worktree).
_STAGED = {"M": "staged edit", "A": "staged new file", "D": "staged deletion",
           "R": "staged rename", "C": "staged copy", "T": "staged type change"}
_UNSTAGED = {"M": "unstaged edit", "D": "unstaged deletion", "T": "unstaged type change"}


def _why_blocking(xy: str) -> str:
    if "U" in xy or xy in ("AA", "DD"):
        return "unmerged (conflict)"
    reasons = [_STAGED.get(xy[0]), _UNSTAGED.get(xy[1])]
    return ", ".join(r for r in reasons if r) or f"status {xy.strip()}"


def _tracked_changes(root: Path) -> list[str]:
    """Tracked changes, each with why it blocks: the only thing abort refuses on.

    Pickup refuses on nothing under ``work/``, so it leaves its brief there
    untracked and a coordinator's notes may sit beside it. Untracked files
    survive the checkout abort makes: git refuses a checkout, or the ``reset
    --keep`` of a ``--local`` claim, that would overwrite one (see
    :func:`_git_keeping_untracked`), so none of them block. A tracked change
    does, under ``work/`` too: the checkout would carry it to the integration
    branch or stop on it.
    """
    out = git_capture(root, "status", "--porcelain", "--untracked-files=no")
    return [f"{line[3:]} ({_why_blocking(line[:2])})" for line in out.splitlines() if line.strip()]


def _assert_no_tracked_changes(root: Path, base: str) -> None:
    blocking = _tracked_changes(root)
    if not blocking:
        return
    print(f"error: tracked changes block abort-task-pickup: it checks out '{base}', which would "
          "carry them there or discard them.", file=sys.stderr)
    for entry in blocking:
        print(f"  {entry}", file=sys.stderr)
    print("  Commit or discard them, then retry; untracked files never block "
          "(they survive the checkout).", file=sys.stderr)
    raise SystemExit(1)


def _git_keeping_untracked(
    root: Path, what: str, *args: str, retry: str = "retry abort-task-pickup"
) -> None:
    """Run a git step that refuses rather than overwrite an untracked file.

    Exits 1 cleanly if it does.
    """
    try:
        git_run(root, *args)
    except subprocess.CalledProcessError:
        print(f"error: could not {what}; git's message above names the paths.", file=sys.stderr)
        print(f"  An untracked file there would be overwritten: move it aside, then {retry}.",
              file=sys.stderr)
        raise SystemExit(1) from None


def _checkout_base(root: Path, base: str) -> None:
    _git_keeping_untracked(root, f"check out '{base}'", "checkout", base)


def count_commits_ahead_of_remote_base(root: Path, remote: str, base: str) -> int:
    """How many commits HEAD is ahead of the remote integration branch."""
    upstream = f"{remote}/{base}"
    out = git_capture(root, "rev-list", "--count", f"{upstream}..HEAD").strip()
    return int(out) if out else 0


def _log_commits_ahead_of_remote_base(root: Path, remote: str, base: str) -> str:
    upstream = f"{remote}/{base}"
    r = subprocess.run(
        ["git", "log", "--oneline", "--no-decorate", f"{upstream}..HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    return (r.stdout or "").strip()


def sync_integration_branch_ff(root: Path, remote: str, base: str) -> None:
    """Check out the integration branch and fast-forward it to the remote."""
    _checkout_base(root, base)
    try:
        git_run(root, "merge", "--ff-only", f"{remote}/{base}")
    except subprocess.CalledProcessError:
        print(
            f"error: could not fast-forward local '{base}' to {remote}/{base}.",
            file=sys.stderr,
        )
        print(
            "  Resolve your local integration branch, then retry abort-task-pickup.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


def _remote_has_tip_or_forced(
    root: Path, branch: str, merged_into: str | None, *, force: bool,
) -> bool:
    """Whether ``branch`` is deleted even when ``git branch -d`` would refuse.

    ``git branch -d`` treats a branch as merged only when its tip is in HEAD or
    its upstream. One rule: also delete it when ``force`` is set, or when
    ``merged_into`` (``<remote>/<base>``) already contains the tip. After a
    linked-worktree abort, HEAD is still the local integration branch and can
    be behind that ref. Any other case falls through to ``git branch -d``.
    """
    if force or not merged_into:
        return force
    found = subprocess.run(
        ["git", "merge-base", "--is-ancestor", branch, merged_into],
        cwd=root, capture_output=True, check=False,
    )
    return found.returncode == 0


def delete_feature_branch(
    root: Path, branch: str, *, force: bool, merged_into: str | None = None,
) -> None:
    """Delete the feature branch, including when only ``merged_into`` has its tip."""
    if _remote_has_tip_or_forced(root, branch, merged_into, force=force):
        git_run(root, "branch", "-D", branch)
        return
    r = subprocess.run(
        ["git", "branch", "-d", branch],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode == 0:
        return
    print(
        f"warning: could not delete branch with -d ({r.stderr or 'git branch -d failed'}).",
        file=sys.stderr,
    )
    print(f"  Remove it manually: git branch -D {branch}", file=sys.stderr)


def remove_pickup_work_files(root: Path, node_id: str, *, force: bool) -> None:
    """Remove the pickup brief, prompt and on-complete session for this leaf."""
    work_dir = root / "work"
    for name in (
        f"brief-{node_id}.md",
        f"prompt-{node_id}.md",
    ):
        p = work_dir / name
        if p.is_file():
            p.unlink()
            print(f"[ok] removed work/{name}")
    remove_on_complete_session(on_complete_session_path(work_dir, node_id))
    if force:
        summary = work_dir / f"implementation-summary-{node_id}.md"
        if summary.is_file():
            summary.unlink()
            print(f"[ok] removed work/implementation-summary-{node_id}.md")
    remove_main_checkout_pickup_files(root, node_id)


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road abort-task-pickup`` parser."""
    p = argparse.ArgumentParser(
        description=(
            "Abort a do-next-available-task pickup: remove the registry row on the "
            "integration branch (commit + push), delete the local feature/rm-* branch "
            "or rename it with --park, and remove pickup files under work/. From the "
            "leaf's linked worktree, when that branch is checked out elsewhere, the "
            "push is made in a temporary worktree and this worktree is removed without "
            "switching the main checkout."
        ),
    )
    add_repo_root_arg(p)
    add_base_arg(p)
    add_remote_arg(p)
    p.add_argument(
        "--force",
        action="store_true",
        help=(
            "Allow abort when this branch has commits not on the remote integration branch "
            "(deletes the local feature branch with git branch -D; may drop commits). "
            "Also removes work/implementation-summary-<NODE_ID>.md if present. "
            "Refuses when combined with --park."
        ),
    )
    p.add_argument(
        "--park",
        action="store_true",
        help=(
            "Rename feature/rm-<codename> to parked/rm-<codename> instead of deleting "
            "it, and keep its commits. Refuses when that name already exists or when "
            "combined with --force."
        ),
    )
    return p


def _require_feature_rm_branch_or_exit(root: Path) -> str:
    branch = current_branch(root)
    if branch == "HEAD":
        print(
            "error: detached HEAD — check out your feature/rm-<codename> branch first.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not branch.startswith("feature/rm-"):
        print(
            f"error: current branch {branch!r} is not a roadmap feature branch "
            "(expected feature/rm-<codename>).",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return branch


def _parked_name(branch: str) -> str:
    return "parked/" + branch.removeprefix("feature/")


def _exit_if_unpushed_commits_without_force(
    root: Path, remote: str, base: str, ahead: int, force: bool, branch: str,
    *, park: bool = False,
) -> None:
    if ahead == 0 or force or park:
        if ahead > 0 and force and not park:
            print(
                f"warning: aborting despite {ahead} local commit(s) not on {remote}/{base} "
                "(feature branch will be deleted with -D).",
                file=sys.stderr,
            )
        return
    print(
        "error: this branch has commits that are not on "
        f"{remote}/{base} ({ahead} commit(s)).",
        file=sys.stderr,
    )
    log_excerpt = _log_commits_ahead_of_remote_base(root, remote, base)
    if log_excerpt:
        print("  Local commits not in remote integration branch:", file=sys.stderr)
        for line in log_excerpt.splitlines()[:20]:
            print(f"    {line}", file=sys.stderr)
        if ahead > 20:
            print("    ...", file=sys.stderr)
    print(
        "  Re-run `specy-road abort-task-pickup --park` to rename it to "
        f"{_parked_name(branch)},"
        " or `specy-road abort-task-pickup --force` to delete it.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _drop_local_registration(root: Path, remote: str, base: str, branch: str) -> None:
    _checkout_base(root, base)
    # --keep, not --hard: --hard silently overwrites an untracked file at a path
    # the advanced remote base now tracks. The tree has no tracked changes here.
    _git_keeping_untracked(
        root, f"reset '{base}' to {remote}/{base}", "reset", "--keep", f"{remote}/{base}",
        retry=f"`git checkout {branch}` and retry abort-task-pickup",
    )
    print(
        f"[ok] the claim was never pushed (--local pickup): dropped its registration "
        f"commit from local {base}; nothing pushed"
    )


def _commit_registry_removal(root: Path, base: str, codename: str) -> None:
    """Drop this claim's registry row and commit it with the regenerated tracked files."""
    from specy_road.bundled_scripts.do_next_task_register import regenerated_tracked_paths

    reg = read_registry(registry_path(root))
    entries = reg.get("entries") or []
    if not next((e for e in entries if e.get("codename") == codename), None):
        print(
            f"error: no registry entry for codename '{codename}' after syncing "
            f"{base!r} — it may already be removed on the remote.",
            file=sys.stderr,
        )
        print(
            "  Check roadmap/registry.yaml and teammates' changes; clean up locally if needed.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    reg["entries"] = [e for e in entries if e.get("codename") != codename]
    write_registry(registry_path(root), reg)
    rel_reg = str(registry_path(root).relative_to(root))
    paths = [rel_reg, *regenerated_tracked_paths(root)]
    git_run(root, "add", *paths)
    git_run(root, "commit", "-m", f"chore(rm-{codename}): abort task pickup", "--", *paths)


def _remove_registry_row_and_push(root: Path, remote: str, base: str, codename: str) -> None:
    _commit_registry_removal(root, base, codename)
    print(f"-> git push {remote} {base}")
    git_run(root, "push", remote, base)


def _exit_if_base_checked_out_elsewhere(root: Path, base: str, branch: str, node_id: str) -> None:
    """Abort moves this checkout to ``base``; git refuses while another worktree holds it.

    The hint's ``--force`` is what lets git remove the worktree at all: pickup
    leaves its brief there untracked, and tracked changes were refused already.
    """
    holder = integration_worktree(root, base)
    if holder is None:
        return
    wt = shlex.quote(str(git_root(root) or root))
    print(f"error: '{base}' is checked out in {holder}, and abort-task-pickup needs it here.",
          file=sys.stderr)
    print("  For a delegated leaf: `specy-road worker terminate <W>`; then, in that checkout:",
          file=sys.stderr)
    print(f"  `git -C {wt} status --short` lists what removing this worktree discards: "
          f"pickup's untracked work/brief-{node_id}.md, and --force discards any other "
          "untracked file there too.", file=sys.stderr)
    print(f"  `git worktree remove --force {wt}`, `git checkout {branch}`, "
          "and `specy-road abort-task-pickup`.", file=sys.stderr)
    raise SystemExit(1)


# ---------------------------------------------------------------------------
# Whether the commit ahead of the remote integration branch is pickup's own registration
# ---------------------------------------------------------------------------
#
# A ``--local`` pickup never pushes its claim, so abort drops that one commit
# instead of deregistering on the remote. The commit must look exactly like
# pickup's: the registration subject, the registry changed only by adding this
# claim's row, and otherwise at most the two generated files pickup renders
# again in the same commit (:mod:`specy_road.bundled_scripts.do_next_task_register`),
# so abort never resets away a commit amended to carry other work.


def registers_only(root: Path, commit: str, codename: str) -> bool:
    """True when ``commit``'s registry is its parent's plus this claim's row, nothing else.

    Compared parsed: pickup rewrites the file, dropping comments and restyling.
    """
    empty = {"version": 1, "entries": []}
    after = read_registry_at_ref(root, commit, 30.0) or empty
    before = read_registry_at_ref(root, f"{commit}^", 30.0) or empty
    entries = after.get("entries") or []
    rest = [e for e in entries if not (isinstance(e, dict) and e.get("codename") == codename)]
    return len(entries) - len(rest) == 1 and (
        {**after, "entries": rest} == {**before, "entries": before.get("entries") or []}
    )


def only_own_registration_ahead(
    root: Path, remote: str, base: str, codename: str, ref: str
) -> bool:
    """True when the one commit on ``ref`` missing from ``remote/base`` is this claim's
    registration."""
    ahead = git_capture(root, "rev-list", f"{remote}/{base}..{ref}").split()
    if len(ahead) != 1:
        return False
    subject = git_capture(root, "log", "-1", "--format=%s", ahead[0])
    paths = git_capture(
        root, "diff-tree", "--no-commit-id", "--name-only", "-r", ahead[0]
    ).splitlines()
    prefix = project_prefix(root)   # diff-tree names paths from the repository root
    registry = prefix + REGISTRY_REL.as_posix()
    generated = {prefix + n for n in GENERATED_COMMITTED}
    own = registration_commit_message(codename, include_ci_skip=False)
    return (
        subject.startswith(own)
        and registry in paths
        and set(paths) <= {registry, *generated}
        and registers_only(root, ahead[0], codename)
    )


def _branch_exists(root: Path, name: str) -> bool:
    found = subprocess.run(
        ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{name}"],
        cwd=root, capture_output=True, check=False,
    )
    return found.returncode == 0


def _refuse_park_misuse(root: Path, branch: str, *, park: bool, force: bool) -> None:
    """``--park`` with ``--force``, or an existing parked name, stops before any commit."""
    if not park:
        return
    if force:
        print("error: --park cannot be combined with --force.", file=sys.stderr)
        raise SystemExit(1)
    parked = _parked_name(branch)
    if _branch_exists(root, parked):
        print(f"error: {parked} already exists; --park will not replace it.", file=sys.stderr)
        raise SystemExit(1)


def _main_project(root: Path) -> Path:
    """The main checkout's project root, including when ``root`` is a linked worktree."""
    from specy_road.review_files import reviews_root

    return reviews_root(root).parent.parent


def _linked_worktree(root: Path) -> bool:
    """True when this checkout is a linked worktree, not the main worktree.

    The common git dir is named ``.git`` and the git dir is a different path.
    Inlined so this entry point imports ``list_records`` from
    ``specy_road.orchestration``, not a module inside that package.
    """
    common = git_text(["rev-parse", "--path-format=absolute", "--git-common-dir"], root)
    gitdir = git_text(["rev-parse", "--path-format=absolute", "--git-dir"], root)
    return bool(
        common and gitdir and Path(common).name == ".git" and Path(gitdir) != Path(common)
    )


def _refuse_running_worker(root: Path) -> None:
    """A running or starting worker whose worktree is inside this linked leaf stops abort before
    any commit."""
    from specy_road.orchestration import RUNNING_STATES, list_records

    if not _linked_worktree(root):
        return
    leaf = (git_root(root) or root).resolve()
    for rec in list_records(_main_project(root)):
        if rec.state not in RUNNING_STATES:
            continue
        try:
            inside = Path(rec.worktree).resolve().is_relative_to(leaf)
        except OSError:
            continue
        if inside:
            print(f"error: worker {rec.worker_id} is running in this worktree.", file=sys.stderr)
            print(f"  specy-road worker terminate {rec.worker_id}", file=sys.stderr)
            raise SystemExit(1)


def _holds_base_elsewhere(root: Path, base: str) -> bool:
    """True when this linked worktree's ``base`` is checked out in another worktree."""
    return _linked_worktree(root) and integration_worktree(root, base) is not None


def _is_local_claim(root: Path, remote: str, base: str, codename: str) -> bool:
    return all(
        only_own_registration_ahead(root, remote, base, codename, ref)
        for ref in ("HEAD", base)
    )


def _retire_feature_branch(
    root: Path, branch: str, *, force: bool, park: bool, merged_into: str,
) -> None:
    """Delete ``branch``, or rename it to ``parked/rm-<codename>`` and print that name.

    ``merged_into`` is ``<remote>/<base>``. A tip already on that ref is deleted
    even when the local integration branch is behind it.
    """
    if not park:
        delete_feature_branch(root, branch, force=force, merged_into=merged_into)
        return
    parked = _parked_name(branch)
    try:
        git_run(root, "branch", "-m", branch, parked)
    except subprocess.CalledProcessError:
        print(
            f"error: the claim is released, but {branch} was not renamed to {parked}.",
            file=sys.stderr,
        )
        print(f"  git branch -m {branch} {parked}", file=sys.stderr)
        raise SystemExit(1) from None
    print(parked)


def _allowed_leaf_files(root: Path, node_id: str) -> set[str]:
    prefix = project_prefix(root)
    return {
        f"{prefix}work/brief-{node_id}.md",
        f"{prefix}work/prompt-{node_id}.md",
        f"{prefix}work/.on-complete-{node_id}.yaml",
    }


def _extra_untracked_or_ignored(root: Path, node_id: str) -> list[str]:
    """Untracked or ignored paths other than the three pickup files this command may delete.

    ``-z`` reports each path unquoted, NUL-terminated. The line form quotes a path that holds a
    space, so ``"my project/work/brief-<id>.md"`` would miss the allowlist and block an allowed file.
    """
    allowed = _allowed_leaf_files(root, node_id)
    out = git_capture(
        root, "status", "--porcelain", "-z", "--ignored", "--untracked-files=all",
    )
    extra = []
    for rec in out.split("\0"):
        if rec.startswith("?? ") or rec.startswith("!! "):
            path = rec[3:]
            if path not in allowed:
                extra.append(path)
    return extra


def _local_base_not_ancestor(root: Path, remote: str, base: str) -> bool:
    found = subprocess.run(
        ["git", "merge-base", "--is-ancestor", f"refs/heads/{base}", f"{remote}/{base}"],
        cwd=root, capture_output=True, check=False,
    )
    return found.returncode != 0


def _push_deregistration_from_temp(root: Path, remote: str, base: str, codename: str) -> str | None:
    """Commit the row removal on ``remote/base`` in a detached worktree and push that commit.

    ``None`` on success. A string is why the push did not land; the caller's checkout is untouched
    either way. Local ``refs/heads/<base>`` is not moved.
    """
    from specy_road.nested_repos import in_temp_worktree

    prefix = project_prefix(root)

    def commit_and_push(tree: Path) -> str | None:
        project = tree.joinpath(prefix.rstrip("/"))
        try:
            _commit_registry_removal(project, base, codename)
            print(f"-> git push {remote} HEAD:refs/heads/{base}")
            git_run(project, "push", remote, f"HEAD:refs/heads/{base}")
        except subprocess.CalledProcessError:
            return f"could not commit or push the deregistration to {remote}/{base}"
        return None

    return in_temp_worktree(root, f"{remote}/{base}", commit_and_push)


def _delete_leaf_pickup_files(root: Path, node_id: str) -> None:
    """Delete untracked pickup files this worktree may hold. Does not touch the main checkout.

    A path ``git ls-files`` lists is left in place, and so is a path git cannot classify.
    Unlinking a tracked file dirties a clean worktree, and ``git worktree remove`` (no
    ``--force``) then fails after the claim was pushed. The same three names, tracked or not.
    """
    work = root / "work"
    for name in (f"brief-{node_id}.md", f"prompt-{node_id}.md", f".on-complete-{node_id}.yaml"):
        path = work / name
        if not (path.is_symlink() or path.is_file()):
            continue
        ok, listed = git_ok(["ls-files", "--", f"work/{name}"], root)
        if not ok or listed:
            continue
        path.unlink()
        print(f"[ok] removed work/{name}")


def _remove_leaf_worktree(root: Path, main: Path) -> str | None:
    """``git worktree remove`` this linked worktree, from the main checkout. Never ``--force``."""
    leaf = git_root(root) or root
    try:
        git_run(main, "worktree", "remove", str(leaf))
    except subprocess.CalledProcessError:
        return (
            f"could not remove {leaf}. The claim is released. "
            f"Finish by hand: git worktree remove {leaf}"
        )
    return None


def _refuse_leaf_preflight(root, remote, base, branch, node_id, args) -> None:
    """Refusals that must change nothing, before the temporary-worktree commit."""
    extra = _extra_untracked_or_ignored(root, node_id)
    if extra:
        print(
            "error: untracked or ignored files block removing this worktree:",
            file=sys.stderr,
        )
        for path in extra:
            print(f"  {path}", file=sys.stderr)
        raise SystemExit(1)
    if _local_base_not_ancestor(root, remote, base):
        print(
            f"error: local {base!r} is not an ancestor of {remote}/{base}.",
            file=sys.stderr,
        )
        print(
            "  It has commits the remote lacks. Nothing was committed or pushed.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    ahead = count_commits_ahead_of_remote_base(root, remote, base)
    _exit_if_unpushed_commits_without_force(
        root, remote, base, ahead, args.force, branch, park=args.park,
    )


def _abort_from_leaf_worktree(root, remote, base, branch, codename, node_id, args) -> None:
    """Release the claim without checking out ``base`` here, then remove this worktree."""
    _refuse_leaf_preflight(root, remote, base, branch, node_id, args)
    why = _push_deregistration_from_temp(root, remote, base, codename)
    if why:
        print(f"error: {why}", file=sys.stderr)
        print("  The claim, branch and worktree were left in place.", file=sys.stderr)
        raise SystemExit(1)
    # The main checkout is read before removal: afterwards this worktree's .git is gone.
    main = _main_project(root)
    _delete_leaf_pickup_files(root, node_id)
    removal = _remove_leaf_worktree(root, main)
    if removal:
        print(f"error: {removal}", file=sys.stderr)
        print(
            "  The claim is released. The worktree and the feature branch are still here.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    _retire_feature_branch(
        main, branch, force=args.force, park=args.park, merged_into=f"{remote}/{base}",
    )
    print("\n[ok] pickup aborted")


def _abort_on_this_checkout(root, remote, base, branch, codename, node_id, args) -> None:
    """Today's abort: check out ``base`` in this checkout, push, then drop or park the branch."""
    git_run(root, "fetch", remote)
    local_claim = _is_local_claim(root, remote, base, codename)
    if local_claim:
        _drop_local_registration(root, remote, base, branch)
    else:
        ahead = count_commits_ahead_of_remote_base(root, remote, base)
        _exit_if_unpushed_commits_without_force(
            root, remote, base, ahead, args.force, branch, park=args.park,
        )
        sync_integration_branch_ff(root, remote, base)
        _remove_registry_row_and_push(root, remote, base, codename)
    _retire_feature_branch(
        root, branch, force=args.force or local_claim, park=args.park,
        merged_into=f"{remote}/{base}",
    )
    remove_pickup_work_files(root, node_id, force=args.force)
    print(f"\n[ok] pickup aborted; on branch {current_branch(root)}")


def _abort_while_base_is_held(root, remote, base, branch, codename, node_id, args) -> None:
    """Another worktree holds ``base``. A ``--local`` claim still refuses; others do not."""
    git_run(root, "fetch", remote)
    if _is_local_claim(root, remote, base, codename):
        _exit_if_base_checked_out_elsewhere(root, base, branch, node_id)
        _abort_on_this_checkout(root, remote, base, branch, codename, node_id, args)
        return
    _abort_from_leaf_worktree(root, remote, base, branch, codename, node_id, args)


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    root = resolve_repo_root(args)
    with pickup_finish_lock(root, operation="abort-task-pickup"):
        _abort_locked(root, args)


def _abort_locked(root: Path, args) -> None:
    base, remote = integration_defaults(root, args)
    branch = _require_feature_rm_branch_or_exit(root)
    # Reads roadmap/registry.yaml only; no git state changes before the check.
    codename, _reg_before, entry, _nodes = resolve_feature_rm_registry_context(root, branch)
    node_id = entry["node_id"]
    _assert_no_tracked_changes(root, base)
    _refuse_park_misuse(root, branch, park=args.park, force=args.force)
    _refuse_running_worker(root)
    if _holds_base_elsewhere(root, base):
        _abort_while_base_is_held(root, remote, base, branch, codename, node_id, args)
        return
    _exit_if_base_checked_out_elsewhere(root, base, branch, node_id)
    _abort_on_this_checkout(root, remote, base, branch, codename, node_id, args)


if __name__ == "__main__":
    main()
