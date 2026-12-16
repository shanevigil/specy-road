"""Publish validated decision entries by fast-forwarding the integration destination."""

from __future__ import annotations

import dataclasses
import json
import os
import shlex
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable

from specy_road.git_subprocess import git_code, git_out, git_text
from specy_road.merged_branch import merged_into
from specy_road.nested_repos import checked_out_in, in_temp_worktree, move_ref
from specy_road.operator_decision import integration
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.orchestration.records.decisions import DECISIONS_REL, committed_decisions
from specy_road.review_policy_pin import committed_yaml, policy_source
from specy_road.review_target import full_sha


def role_refusal() -> str | None:
    """Only a non-worker coordinator may record a decision. An unset role selects manual
    coordination. Every set role must be exactly ``coordinator``."""
    if "SPECY_ROAD_WORKER_ID" in os.environ:
        return "a worker cannot record an operator decision"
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
                         f"status): {status or 'status unreadable'}; commit or stash them there first")
    return ref, None


def integration_destination(root: Path, *, coordinator: bool = True) -> str:
    """The checked publication ref, raising the preflight refusal when unavailable."""
    ref, why = integration_preflight(root, coordinator=coordinator)
    if why or not ref:
        raise ValueError(why or "cannot resolve the integration destination")
    return ref


@dataclasses.dataclass
class Landed:
    """A ledger commit on the integration branch: the entry written, the commit and where it went,
    or why not. An unreadable destination preserves the proposed OID and receipt."""
    where: str
    entry: dict[str, Any] | None = None
    commit: str | None = None
    error: str | None = None


@dataclasses.dataclass
class DecisionProposal:
    """A ledger entry and the exact project files its approved effect produced."""
    entry: dict
    files: set[Path]


def _commit_proposal(tree: Path, tip: str, files: set[Path], message: str) -> tuple[str | None, str | None]:
    """Verify each proposed blob and the complete committed tree after hooks."""
    paths = sorted(path.relative_to(tree).as_posix() for path in files)
    blobs = {rel: git_text(["hash-object", "--no-filters", "--", rel], tree) for rel in paths}
    if not all(blobs.values()) or git_code(["add", "--", *paths], tree)[0]:
        return None, "could not stage the validated decision proposal"
    changed = git_out(["diff", "--cached", "--name-only", "--no-renames", "-z", tip], tree)
    if git_out(["diff", "--name-only", "-z"], tree) != "":
        return None, "the decision writer changed tracked files outside the validated proposal"
    if changed == "":
        return tip, None
    if changed is None or set(changed.rstrip("\0").split("\0")) - set(paths) or any(
        git_text(["rev-parse", f":{rel}"], tree) != blob for rel, blob in blobs.items()
    ):
        return None, "the staged proposal differs from the validated ledger or follow-ups"
    expected = git_text(["write-tree"], tree)
    code, text = git_code(["commit", "-q", "-m", message, "--", *paths], tree)
    if code:
        return None, f"the decision commit failed: {text}"
    new = full_sha(tree, "HEAD")
    parents = git_text(["show", "-s", "--format=%P %T", "HEAD"], tree)
    if not new or not expected or parents != f"{tip} {expected}":
        return None, "the decision commit's parent or tree differs from the validated ledger proposal"
    return new, None


def preview_ledger_entry(root: Path, oid: str, write: Callable[[Path, Path], str | None], *,
                         locked: bool = False) -> None:
    """Run a ledger writer in the recorded project of a locked, detached integration worktree."""
    from specy_road.runtime_paths import recorded_project_root

    def preview(tree: Path) -> str | None:
        try:
            return write(tree, recorded_project_root(tree) or tree)
        except ValueError as exc:
            raise ValueError(f"{exc}; if the copied schema is outdated, run `specy-road upgrade --only schemas`, "
                             "then inspect the refreshed schema and publish it on integration") from exc

    with decision_lock(root, locked=locked):
        if problem := in_temp_worktree(root, oid, preview):
            raise ValueError(problem)


def _check_milestone_tree(tree: Path, project: Path, tip: str, new: str, entry: dict) -> None:
    """Independently compare the committed chunks to the displayed status-only changes."""
    from specy_road.generated_files import GENERATED_COMMITTED
    from specy_road.git_changed_paths import ordinary_blob_paths
    from specy_road.operator_decision import committed_blob
    from specy_road.roadmap_chunk_utils import build_node_chunk_map, render_json_chunk
    from specy_road.roadmap_json import nodes_from_chunk_doc

    items = entry["approval"]["request"]["items"]
    if any(item["action"] != "milestone-outcome" or item["effect"]["candidate"] != tip for item in items):
        raise ValueError("milestone group differs from the reviewed parent or action")
    closures = {nid for item in items for nid in item["effect"]["closures"]}
    chunks = build_node_chunk_map(project)
    if closures - chunks.keys():
        raise ValueError("milestone proposal is missing an authorized closure")
    expected = {chunks[nid] for nid in closures}
    allowed = expected | {project / path for path in (*GENERATED_COMMITTED, DECISIONS_REL)}
    changed = ordinary_blob_paths(tree, tip, new)
    if changed is None or {tree / rel for rel in changed} - allowed:
        raise ValueError("milestone proposal changed a path outside the authorized closure")
    if git_out(["ls-files", "--others", "--exclude-standard"], tree) != "":
        raise ValueError("milestone writer left unexpected untracked paths")
    for chunk in expected:
        rel = chunk.relative_to(project).as_posix()
        prior = nodes_from_chunk_doc(json.loads(committed_blob(project, tip, rel) or "null"))
        if not prior:
            raise ValueError(f"cannot read the parent chunk {rel}")
        for node in prior:
            if node.get("id") in closures:
                node["status"] = "Complete"
        if committed_blob(project, new, rel) != render_json_chunk(prior):
            raise ValueError(f"{rel} differs from the authorized authored Complete changes")


def _introduced_group(root: Path, tip: str, new: str, existing: list, entry: dict) -> None:
    """Ensure a new implementation decision introduced exactly its displayed ledger members."""
    after = committed_decisions(root, new)["entries"]
    approval = entry["approval"]
    members = after[len(existing):]
    items = approval.get("request", {}).get("items", [])
    if (after[:len(existing)] != existing or not items or len(members) != len(items) or members[0] != entry
            or any(m.get("approval", {}).get("request_digest") != approval["request_digest"]
                   or m["approval"]["observed_oid"] != tip for m in members)):
        raise ValueError("the proposal did not append exactly the confirmed decision group")


def _prepare_ledger(root: Path, tip: str, out: Landed, write: Callable, message: Callable,
                    offered_digest: str | None) -> None:
    """Validate and commit one proposed ledger mutation at a detached integration tip."""
    def prepare(tree: Path, project: Path) -> str | None:
        existing = committed_decisions(project, tip)["entries"]
        proposal = write(project)
        entry = proposal.entry if isinstance(proposal, DecisionProposal) else proposal
        digest = entry.get("approval", {}).get("request_digest")
        if offered_digest and digest != offered_digest:
            return "the decision material changed during publication; inspect the new offer"
        prior = next((e for e in existing if digest and e.get("approval", {}).get("request_digest") == digest), None)
        if prior:
            out.entry, out.commit = prior, tip
            return None
        files = {project / DECISIONS_REL}
        if isinstance(proposal, DecisionProposal):
            files.update(proposal.files)
        new, error = _commit_proposal(tree, tip, files, message(entry))
        if error:
            return error
        if entry not in committed_decisions(project, new)["entries"]:
            return "the decision writer produced no matching validated ledger entry"
        action = entry.get("approval", {}).get("action")
        if action in {"leaf-signoff", "milestone-outcome"}:
            _introduced_group(project, tip, new, existing, entry)
        if action == "milestone-outcome":
            _check_milestone_tree(tree, project, tip, new, entry)
        out.entry, out.commit = entry, new
        return None

    preview_ledger_entry(root, tip, prepare, locked=True)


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
            digest = out.entry.get("approval", {}).get("request_digest")
            retry = ["specy-road", "review", "status", out.entry.get("node", ""), "--json",
                     "--repo-root", str(root.resolve())]
            out.error = (f"publication unknown: {out.commit}, request {digest}; destination unreadable. "
                         f"When {remote} is reachable, fetch it and reconcile with {shlex.join(retry)}.")
            return False
    else:
        out.error = move_ref(root, destination, tip, out.commit, checked_out_in(root, ib),
                             "the decision commit")
        if not out.error:
            return False
    observed = full_sha(root, ref)
    if observed and merged_into(root, out.commit, observed):
        try:
            matches = _published_proposal_matches(root, tip, out, observed)
        except ValueError as exc:
            out.error = str(exc)
            return False
        out.error = None if matches else f"published entry changed or disappeared at {observed}; inspect integration"
        return False
    return bool(observed and observed != tip and merged_into(root, tip, observed))


def _published_proposal_matches(root: Path, parent: str, out: Landed, observed: str) -> bool:
    """Reconcile every proposed receipt and milestone change against the fetched destination."""
    from specy_road.git_changed_paths import ordinary_blob_paths
    from specy_road.runtime_paths import project_prefix

    entries = committed_decisions(root, observed)["entries"]
    approval = out.entry.get("approval", {})
    if not approval:
        return out.entry in entries
    digest = approval["request_digest"]
    proposed = committed_decisions(root, out.commit)["entries"]
    group = [e for e in proposed if e.get("approval", {}).get("request_digest") == digest]
    if not group or group != [e for e in entries if e.get("approval", {}).get("request_digest") == digest]:
        return False
    if approval["action"] == "milestone-outcome":
        changed = ordinary_blob_paths(root, parent, out.commit)
        ledger = project_prefix(root) + DECISIONS_REL.as_posix()
        if changed is None:
            return False
        for path in changed:
            if path != ledger and git_code(["diff", "--quiet", out.commit, observed, "--", f":(top,literal){path}"], root)[0]:
                return False
    return True


@contextmanager
def decision_lock(root: Path, *, locked: bool = False):
    """Claim the shared repository lock, refusing immediately if another operation is busy."""
    from specy_road.repo_lock import RepoLockTimeout, pickup_finish_lock

    try:
        with nullcontext() if locked else pickup_finish_lock(root, operation="publish decision", timeout=0):
            yield
    except RepoLockTimeout as exc:
        raise ValueError(str(exc)) from exc


def commit_ledger_entry(root: Path, ref: str, write: Callable[[Path], dict[str, Any]],
                        message: Callable[[dict[str, Any]], str], *, locked: bool = False) -> Landed:
    """Revalidate and publish a ledger mutation on integration with three FF/CAS attempts."""
    remote, ib = integration(ref)
    out = Landed(where=f"{remote}/{ib}" if remote else f"local {ib}")
    try:
        with decision_lock(root, locked=locked):
            _publish_with_retries(root, ref, write, message, out)
    except ValueError as exc:
        out.error = str(exc)
    if out.error and not out.error.startswith("publication unknown:"):
        out.entry = out.commit = None
    return out


def _publish_with_retries(root: Path, ref: str, write: Callable, message: Callable, out: Landed) -> None:
    digest = None
    for _attempt in range(3):
        checked, problem = integration_preflight(root, coordinator=False)
        if problem or checked != ref:
            out.error = problem or "the integration destination changed; re-run"
            break
        tip = full_sha(root, ref)
        out.error = None
        _prepare_ledger(root, tip, out, write, message, digest)
        if out.commit == tip or not _publish_ledger(root, ref, tip, out):
            break
        digest = out.entry.get("approval", {}).get("request_digest")
    else:
        out.error = "integration advanced on all three publication attempts; re-run the same request"
