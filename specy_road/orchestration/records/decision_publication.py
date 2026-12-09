"""Publish validated decision entries by fast-forwarding the integration destination."""

from __future__ import annotations

import dataclasses
import os
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable

from specy_road.git_subprocess import git_code, git_out, git_text
from specy_road.nested_repos_land import checked_out_in, in_temp_worktree, move_ref
from specy_road.operator_decision import committed_decisions, integration
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.orchestration.records.decisions import DECISIONS_REL
from specy_road.review_policy_pin import committed_yaml, policy_source
from specy_road.review_target import full_sha


def role_refusal() -> str | None:
    """Why the launch role may not record a decision. One rule: unset is the manual coordinator, and
    the only set value accepted is exactly ``coordinator``; any other, including empty, padded or
    differently cased, is refused."""
    raw = os.environ.get(ROLE_ENV)
    if raw is not None and raw != "coordinator":
        return (f"{ROLE_ENV} is {raw!r}: only the coordinator records an operator decision (unset is the manual "
                "coordinator); an executor, reviewer or root-cause analyst may not")
    return None


def recorder(root: Path) -> str | None:
    """``<user.name> <<user.email>>`` from git config, or ``None`` when either is unset."""
    name, email = (git_text(["config", f"user.{k}"], root) for k in ("name", "email"))
    return f"{name} <{email}>" if name and email else None


def integration_preflight(root: Path, *, coordinator: bool = True) -> tuple[str | None, str | None]:
    """``(the integration ref, why a decision may not be recorded on it)``: the role rule, git
    identity, the policy source, then with a remote a fetch of the integration branch, or with none
    a clean holder of it."""
    if coordinator and (why := role_refusal()):
        return None, why
    if not recorder(root):
        return None, "git identity: set git user.name and user.email; the decision entry names who recorded it"
    remotes = (git_text(["remote"], root) or "").split()
    configured = str(committed_yaml(root, "HEAD", "roadmap/git-workflow.yaml").get("remote") or "origin")
    if configured in remotes:
        code, text = git_code(["fetch", "--", configured], root)
        if code:
            return None, f"git fetch {configured} failed: {text}"
    ref, err = policy_source(root)
    if ref is None:
        return None, err or "no integration branch to record the decision on"
    remote, ib = integration(ref)
    if remote:
        code, text = git_code(["fetch", "--", remote, f"refs/heads/{ib}:{ref}"], root)
        if code:
            return ref, f"git fetch {remote} {ib} failed: {text}"
        return policy_source(root)
    if (holder := checked_out_in(root, ib)) is not None:
        status = git_text(["status", "--porcelain", "--untracked-files=no"], holder)
        if status is None or status:
            return ref, (f"{ib} is checked out in {holder} with uncommitted changes (or an unreadable "
                         "status); commit or stash them there first")
    return ref, None


@dataclasses.dataclass
class Landed:
    """A ledger commit on the integration branch: the entry written, the commit and where it went,
    or why not (``error``: nothing was recorded)."""
    where: str
    entry: dict[str, Any] | None = None
    commit: str | None = None
    error: str | None = None


def _commit_proposal(tree: Path, tip: str, rel: str, message: str) -> tuple[str | None, str | None]:
    """Commit the proposed ledger bytes, then verify the parent and complete tree after hooks."""
    blob = git_text(["hash-object", "--no-filters", "--", rel], tree)
    if not blob or git_code(["add", "--", rel], tree)[0]:
        return None, f"could not stage {rel}"
    paths = git_out(["diff", "--cached", "--name-only", "--no-renames", "-z", tip], tree)
    if paths == "":
        return tip, None
    if paths != rel + "\0" or git_text(["rev-parse", f":{rel}"], tree) != blob:
        return None, f"the staged proposal differs from the validated ledger {rel}"
    expected = git_text(["write-tree"], tree)
    code, text = git_code(["commit", "-q", "-m", message, "--", rel], tree)
    if code:
        return None, f"the decision commit failed: {text}"
    new = full_sha(tree, "HEAD")
    parents = git_text(["show", "-s", "--format=%P %T", "HEAD"], tree)
    if not new or not expected or parents != f"{tip} {expected}":
        return None, "the decision commit's parent or tree differs from the validated ledger proposal"
    return new, None


def _prepare_ledger(tree: Path, out: Landed, write: Callable, message: Callable,
                    offered_digest: str | None) -> str | None:
    """Validate and commit one proposed ledger mutation at a detached integration tip."""
    from specy_road.runtime_paths import recorded_project_root

    project = recorded_project_root(tree) or tree
    rel = (project / DECISIONS_REL).relative_to(tree).as_posix()
    tip = full_sha(tree, "HEAD")
    try:
        existing = committed_decisions(project, tip)["entries"]
        entry = write(project)
    except ValueError as e:
        return (f"{e}; if the copied schema is outdated, run `specy-road upgrade --only schemas`, "
                "then review and publish the refreshed schema on integration")
    digest = entry.get("approval", {}).get("request_digest")
    if offered_digest and digest != offered_digest:
        return "the decision material changed during publication; review the new offer"
    prior = next((e for e in existing if digest and e.get("approval", {}).get("request_digest") == digest), None)
    if prior:
        out.entry, out.commit = prior, full_sha(tree, "HEAD")
        return None
    new, error = _commit_proposal(tree, tip, rel, message(entry))
    if error:
        return error
    if entry not in committed_decisions(project, new)["entries"]:
        return "the decision writer produced no matching validated ledger entry"
    out.entry, out.commit = entry, new
    return None


def _publish_ledger(root: Path, ref: str, tip: str, out: Landed) -> bool:
    """Publish and reconcile an uncertain outcome. Return true only for a retryable race."""
    remote, ib = integration(ref)
    destination = f"refs/heads/{ib}"
    if remote:
        code, text = git_code(["push", f"--force-with-lease={destination}:{tip}", "--", remote,
                               f"{out.commit}:{destination}"], root)
        if not code:
            return False
        out.error = f"git push {remote} to {destination} was refused: {text}"
        if git_code(["fetch", "--", remote, f"{destination}:{ref}"], root)[0]:
            out.error += "; destination unreadable; check publication before retrying"
            return False
    else:
        out.error = move_ref(root, destination, tip, out.commit, checked_out_in(root, ib),
                             "the decision commit")
        if not out.error:
            return False
    observed = full_sha(root, ref)
    if observed and git_code(["merge-base", "--is-ancestor", out.commit, observed], root)[0] == 0:
        try:
            matches = out.entry in committed_decisions(root, observed)["entries"]
        except ValueError as exc:
            out.error = str(exc)
            return False
        out.error = None if matches else f"published entry changed or disappeared at {observed}; inspect integration"
        return False
    return bool(observed and observed != tip and
                git_code(["merge-base", "--is-ancestor", tip, observed], root)[0] == 0)


@contextmanager
def decision_lock(root: Path):
    """Claim the shared repository lock, refusing immediately if another operation is busy."""
    from specy_road.repo_lock import RepoLockTimeout, pickup_finish_lock

    try:
        with pickup_finish_lock(root, operation="publish decision", timeout=0):
            yield
    except RepoLockTimeout as exc:
        raise ValueError(str(exc)) from exc


def commit_ledger_entry(root: Path, ref: str, write: Callable[[Path], dict[str, Any]],
                        message: Callable[[dict[str, Any]], str], *, locked: bool = False) -> Landed:
    """Revalidate and publish a ledger mutation on integration with three FF/CAS attempts."""
    remote, ib = integration(ref)
    out = Landed(where=f"{remote}/{ib}" if remote else f"local {ib}")
    try:
        with nullcontext() if locked else decision_lock(root):
            _publish_with_retries(root, ref, write, message, out)
    except ValueError as exc:
        out.error = str(exc)
    if out.error:
        out.entry = out.commit = None
    return out


def _publish_with_retries(root: Path, ref: str, write: Callable, message: Callable, out: Landed) -> None:
    from functools import partial

    digest = None
    for _attempt in range(3):
        checked, problem = integration_preflight(root, coordinator=False)
        if problem or checked != ref:
            out.error = problem or "the integration destination changed; re-run"
            break
        tip = full_sha(root, ref)
        prepare = partial(_prepare_ledger, out=out, write=write, message=message, offered_digest=digest)
        out.error = in_temp_worktree(root, tip, prepare)
        if out.error or out.commit == tip or not _publish_ledger(root, ref, tip, out):
            break
        digest = out.entry.get("approval", {}).get("request_digest")
    else:
        out.error = "integration advanced on all three publication attempts; re-run the same request"
