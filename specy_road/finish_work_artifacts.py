"""Lifecycle of the ``work/`` session files that finish-this-task cleans up.

Split out of ``bundled_scripts/finish_task`` to keep that module under the
repo's per-file line cap; the ``finish_*`` modules follow the same pattern.

Nothing here touches the index. Tracked session files are unlinked (or a
tracked implementation summary is moved under ``work/done/``) and their repo-
relative paths returned, so the caller can fold those changes into the
bookkeeping commit it is already assembling — an unlinked-but-tracked path that
never reaches a commit leaves a dirty worktree that the next checkout silently
restores.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from specy_road.workflow_prefs import (
    archived_implementation_summary_rel, configured_summary, ignored_paths, summary_advice,
)
from specy_road import safe_write
from specy_road.git_subprocess import git_ok
from specy_road.git_workflow_config import WORKER_LOGS_REL, track_worker_logs
from specy_road.review_files import reviews_root
from specy_road.runtime_paths import project_prefix
from specy_road.orchestration.workers.worker_adapter_base import linked_worktree


def work_artifact_rel_paths(node_id: str) -> tuple[str, str, str]:
    """Session documents removed on finish (``pr-body-`` is excluded on purpose).

    The PR-body snapshot has to survive until ``gh pr create --body-file`` has
    run, and finish-this-task has no hook for "the PR was opened".
    """
    return (
        f"work/brief-{node_id}.md",
        f"work/prompt-{node_id}.md",
        f"work/implementation-summary-{node_id}.md",
    )


def is_git_tracked(repo_root: Path, pathspec: str) -> bool:
    """True when git tracks anything matching ``pathspec`` (git pathspec globs allowed)."""
    r = subprocess.run(
        ["git", "ls-files", "--", pathspec],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return bool((r.stdout or "").strip())


PR_BODY_PATHSPEC = "work/pr-body-*.md"


def warn_if_pr_body_tracked(repo_root: Path) -> None:
    """Point a repo that tracks the snapshots at the ignore rule.

    Matches the whole ``work/pr-body-*.md`` family rather than the node being
    finished: this node's snapshot was written moments ago and so is never in
    the index yet, while a project scaffolded before the ignore rule shipped is
    carrying committed snapshots from earlier tasks. Checking only the current
    node would leave exactly the repos that need this warning without one.
    """
    if not is_git_tracked(repo_root, PR_BODY_PATHSPEC):
        return
    print(
        f"[warn] git tracks {PR_BODY_PATHSPEC}. Those are regenerated snapshots "
        "of the brief plus the implementation summary, so tracking them "
        "duplicates both in history on every finish. Add "
        f"'{PR_BODY_PATHSPEC}' to .gitignore, then run "
        f"'git rm --cached {PR_BODY_PATHSPEC}' once.",
        file=sys.stderr,
    )


def _archive_tracked_summary(root_r: Path, node_id: str) -> list[str]:
    """Move a tracked summary to ``work/done/``; return paths for ``git add``."""
    rel = f"work/implementation-summary-{node_id}.md"
    if not is_git_tracked(root_r, rel):
        return []
    src = root_r / rel
    if not src.is_file():
        return []
    dst_rel = archived_implementation_summary_rel(node_id)
    if rule := ignored_paths(root_r, [dst_rel], use_index=True).get(dst_rel):
        local = configured_summary(root_r) == "local"
        advice = summary_advice(root_r, dst_rel, rule, local=local)
        print(f"[warn] Deciding rule: {rule}.", file=sys.stderr)
        print(f"[warn] The archive path {project_prefix(root_r)}{dst_rel} is ignored. "
              "With normal cleanup, this bookkeeping commit removes the tracked active summary. "
              f"To archive tracked summaries on a future finish, {advice}",
              file=sys.stderr)
        if not local:
            print("Set implementation_summary: local to keep new summaries local.", file=sys.stderr)
        return []
    dst = root_r / dst_rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    print(f"[ok] archived {rel} to {dst_rel} (tracked — staging move)")
    return [rel, dst_rel]


def removal_target(root_r: Path, rel: str) -> Path | None:
    """The file :func:`remove_work_file` deletes for ``rel``, or ``None`` when it deletes nothing.

    ``rel`` is resolved, so for a symlink this is its target, and only a target
    inside the repo counts.
    """
    path = (root_r / rel).resolve()
    if not path.is_file():
        return None
    try:
        path.relative_to(root_r)
    except ValueError:
        return None
    return path


def remove_work_file(root_r: Path, rel: str) -> bool | None:
    """Delete ``rel`` under the repo root. True when tracked, None when absent."""
    path = removal_target(root_r, rel)
    if path is None:
        return None
    tracked = is_git_tracked(root_r, rel)
    path.unlink()
    if tracked:
        print(f"[ok] removed {rel} (tracked — staging deletion)")
    else:
        print(f"[ok] removed {rel}")
    return tracked


def _keep_untracked_summary(root_r: Path, node_id: str) -> None:
    """Copy a never-committed summary beside the independent review records.

    The summary is the evidence the reviewers judged; when the executor did not
    commit it, deleting it would leave it in no commit and no file.
    """
    rel = f"work/implementation-summary-{node_id}.md"
    src = root_r / rel
    if not src.is_file() or is_git_tracked(root_r, rel):
        return
    if src.is_symlink() or not src.resolve().is_relative_to(root_r):
        print(f"[warn] {rel} is a symlink or resolves outside the repo; not copying "
              "it to work/reviews/", file=sys.stderr)
        return
    reviews = reviews_root(root_r)   # the main checkout's work/reviews, walked from its project root
    dst = safe_write.copy(reviews.parents[1], src, reviews / node_id / src.name)
    print(f"[note] {rel} is in no commit; kept a copy at {dst} "
          "beside the independent review records")


def _main_git_root(repo_root: Path) -> Path | None:
    """The main checkout's git root when ``repo_root`` is a linked worktree, else ``None``."""
    from specy_road.git_subprocess import git_text

    if not linked_worktree(repo_root):
        return None
    common = git_text(["rev-parse", "--path-format=absolute", "--git-common-dir"], repo_root)
    if not common or Path(common).name != ".git":
        return None
    return Path(common).parent


def _symlink_on_path(root: Path, rel: str) -> bool | None:
    """True when a component of ``rel`` is a symlink; ``None`` when that cannot be established."""
    cursor = root
    try:
        for part in Path(rel).parts:
            cursor = cursor / part
            if cursor.is_symlink():
                return True
    except OSError:
        return None
    return False


def remove_main_checkout_pickup_files(repo_root: Path, node_id: str) -> None:
    """From a linked worktree, remove the main checkout's untracked brief and prompt.

    Only a regular file git does not track, under the project's ``work/``
    (``project_prefix``, so ``sr/work/`` in a nested layout). A symlink anywhere
    on that path, a symlinked ``work/`` directory, a tracked copy, and a file
    whose tracking git cannot establish are left alone. Each removal is printed.
    """
    main = _main_git_root(repo_root)
    if main is None:
        return
    prefix = project_prefix(repo_root)
    for name in (f"brief-{node_id}.md", f"prompt-{node_id}.md"):
        rel = f"{prefix}work/{name}"
        if _symlink_on_path(main, rel) is not False:
            continue
        path = main / rel
        try:
            regular = path.is_file()
        except OSError:
            continue
        if not regular:
            continue
        ok, listed = git_ok(["ls-files", "--", rel], main)
        if not ok or listed:
            continue
        path.unlink()
        print(f"[ok] removed {rel}")


def cleanup_work_artifacts(repo_root: Path, node_id: str) -> list[str]:
    """Remove session documents; return repo-relative paths for the bookkeeping ``git add``."""
    need_add: list[str] = []
    root_r = repo_root.resolve()
    _keep_untracked_summary(root_r, node_id)
    summary_rel = f"work/implementation-summary-{node_id}.md"
    archived = _archive_tracked_summary(root_r, node_id)
    need_add.extend(archived)
    for rel in work_artifact_rel_paths(node_id):
        if archived and rel == summary_rel:
            continue
        if remove_work_file(root_r, rel):
            need_add.append(rel)
    return need_add


def cleanup_session_sidecar(repo_root: Path, sess_path: Path | None) -> list[str]:
    """Remove ``work/.on-complete-<NODE>.yaml``; return tracked paths to stage.

    Called from the bookkeeping phase rather than the on_complete tail so that a
    tracked copy lands in that commit. Removing it afterwards would only ever
    leave an uncommitted deletion, which the next checkout silently restores.

    The sidecar is internal handoff state rather than a document, so it goes
    regardless of ``--no-cleanup-work``.
    """
    root_r = repo_root.resolve()
    rel = _sidecar_rel(root_r, sess_path)
    return [rel] if rel is not None and remove_work_file(root_r, rel) else []


def _sidecar_rel(root_r: Path, sess_path: Path | None) -> str | None:
    if sess_path is None:
        return None
    try:
        return sess_path.resolve().relative_to(root_r).as_posix()
    except ValueError:
        # A work/ symlink pointing outside the tree. Not ours to delete, and
        # raising here would abort a half-applied bookkeeping phase.
        return None


def cleanup_paths(repo_root: Path, node_id: str, sess_path: Path | None) -> list[str]:
    """Repo-relative paths the finish cleanup may delete or move (M15.40's undo snapshots them).

    Each session document and the sidecar as named (a tracked summary is moved
    to ``work/done/`` as is, link or file), plus the :func:`removal_target` that
    :func:`remove_work_file` deletes when that differs (a symlink's target).
    """
    root_r = repo_root.resolve()
    rels = list(work_artifact_rel_paths(node_id))
    sidecar = _sidecar_rel(root_r, sess_path)
    if sidecar is not None:
        rels.append(sidecar)
    out: list[str] = []
    for rel in rels:
        target = removal_target(root_r, rel)
        for p in (rel, None if target is None else target.relative_to(root_r).as_posix()):
            if p is not None and p not in out:
                out.append(p)
    return out


def worker_logs_to_stage(repo_root: Path, node_id: str) -> list[str]:
    """``work/worker-logs/<NODE_ID>/`` to stage with the leaf when ``track_worker_logs`` is on.

    Independent of ``--no-cleanup-work``, and never deleted: the logs are the
    audit trail the project opted into, not session documents. A consumer
    ``.gitignore`` that covers the directory wins; ``git add`` would refuse it.
    """
    rel = f"{WORKER_LOGS_REL}/{node_id}"
    d = repo_root / rel
    if track_worker_logs(repo_root) == "off" or not d.is_dir() or not any(d.iterdir()):
        return []
    ignored = subprocess.run(["git", "check-ignore", "-q", "--", rel], cwd=repo_root, check=False)
    if ignored.returncode == 0:
        print(f"[warn] track_worker_logs is on but .gitignore covers {rel}; not committing "
              f"the worker logs. Add '!{WORKER_LOGS_REL}/' after the rule that ignores it.",
              file=sys.stderr)
        return []
    return [rel]
