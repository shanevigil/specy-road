"""Match ``feature/rm-<codename>`` to ``roadmap/registry.yaml`` and roadmap nodes."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from specy_road.roadmap_index import RoadmapIndex
from specy_road.roadmap_load import load_roadmap
from specy_road.registry_yaml import REGISTRY_REL, read_registry, registry_path
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.git_changed_paths import diff_paths
from specy_road.git_subprocess import git_text
from specy_road.operator_decision import committed_claim
from specy_road.registry_remote_overlay_merge import PER_SHOW_TIMEOUT_S, read_registry_at_ref
from specy_road.finish_work_artifacts import work_artifact_rel_paths
from specy_road.finish_land_roadmap_graph import BOOKKEEPING_SUBJECT
from specy_road.on_complete_session import on_complete_session_path
from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref
from specy_road.runtime_paths import project_prefix
from specy_road.workflow_prefs import archived_implementation_summary_rel

RetryCheck = Callable[..., None]

_Context = tuple[str, dict[str, Any], dict[str, Any], list[dict[str, Any]]]


def resolve_feature_rm_registry_context(repo_root: Path, branch: str) -> _Context:
    """Return (codename, registry_doc, entry, nodes) or raise SystemExit."""
    codename = branch[len("feature/rm-"):]
    reg = read_registry(registry_path(repo_root))
    entries = reg.get("entries") or []
    entry = next((e for e in entries if e.get("codename") == codename), None)
    if not entry:
        print(
            f"error: no registry entry for codename '{codename}'.",
            file=sys.stderr,
        )
        print("  Is roadmap/registry.yaml up to date?", file=sys.stderr)
        raise SystemExit(1)
    node_id = entry["node_id"]
    nodes = load_roadmap(repo_root)["nodes"]
    if not any(n["id"] == node_id for n in nodes):
        print(
            f"error: node '{node_id}' not found in roadmap.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if any(
        isinstance(n.get("parent_id"), str) and n.get("parent_id") == node_id
        for n in nodes
    ):
        print(
            f"error: registry entry for '{node_id}' is not a leaf claim.",
            file=sys.stderr,
        )
        print(
            "  Roadmap feature commands only support leaf-scoped claims "
            "(feature/rm-<leaf-codename>).",
            file=sys.stderr,
        )
        raise SystemExit(1)
    reg_branch = entry.get("branch")
    if not reg_branch:
        print(
            "error: registry entry is missing 'branch' — "
            "fix roadmap/registry.yaml.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if reg_branch != branch:
        print(
            f"error: registry says branch {reg_branch!r} "
            f"but HEAD is {branch!r}.",
            file=sys.stderr,
        )
        print(
            "  Check out the feature branch that matches the registry, "
            "or fix the entry.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return codename, reg, entry, nodes


def _node_for_codename(nodes: list[dict], codename: str) -> dict | None:
    return next(
        (n for n in nodes if n.get("codename") == codename and n.get("id")),
        None,
    )


def finish_already_done_on_branch(repo_root: Path, branch: str) -> dict | None:
    """Return the leaf when finish already ran here: no registry row, status Complete."""
    if not branch.startswith("feature/rm-"):
        return None
    codename = branch[len("feature/rm-") :]
    reg = read_registry(registry_path(repo_root))
    if any(e.get("codename") == codename for e in reg.get("entries") or []):
        return None
    node = _node_for_codename(load_roadmap(repo_root)["nodes"], codename)
    if node is None:
        return None
    if (node.get("status") or "").lower() != "complete":
        return None
    return node


def _finish_paths(root: Path, parent: str, commit: str, node_id: str) -> None:
    """Check finish-owned destinations against the manifest that existed at finish."""
    manifest = git_text(["show", f"{parent}:./roadmap/manifest.json"], root)
    chunks = json.loads(manifest or "{}").get("includes", [])
    graph = {REGISTRY_REL.as_posix(), *(f"roadmap/{rel}" for rel in chunks)}
    removed = {*work_artifact_rel_paths(node_id), on_complete_session_path(Path("work"), node_id).as_posix()}
    allowed = graph | removed | {*GENERATED_COMMITTED, archived_implementation_summary_rel(node_id)}
    # Registry and chunks are rewritten in place. Cleanup may remove a tracked link.
    if git_text(["diff", "--summary", parent, commit, "--", *sorted(graph)], root) != "":
        raise ValueError(f"{commit} changed the type, mode or location of a roadmap file")
    if diff_paths(root, "--no-renames", "--diff-filter=AMT", parent, commit, "--", *sorted(removed)) != []:
        raise ValueError(f"{commit} wrote an active work file that finish only removes")
    prefix = project_prefix(root)
    paths = diff_paths(root, parent, commit)
    if paths is None:
        raise ValueError(f"cannot inspect the paths changed by {commit}")
    for path in paths:
        rel = path.removeprefix(prefix)
        if not path.startswith(prefix) or not (
            rel in allowed or rel.startswith(f"work/worker-logs/{node_id}/")
        ):
            raise ValueError(f"{commit} changed {path}, outside finish bookkeeping")


def _finish_graph(root: Path, parent: str, commit: str, node: dict) -> None:
    """Only the finishing leaf and its ancestors may gain Complete in this step."""
    before = load_roadmap_nodes_at_ref(root, parent)
    after = load_roadmap_nodes_at_ref(root, commit)
    if not before or not after or len(before) != len(after):
        raise ValueError(f"cannot match the roadmap nodes across {commit}")
    by_id = RoadmapIndex(before).by_id
    lineage = set()
    current = by_id.get(node["id"])
    while current and current["id"] not in lineage:
        lineage.add(current["id"])
        current = by_id.get(current.get("parent_id"))
    for old, new in zip(before, after, strict=True):
        if old["id"] == node["id"] and new.get("status") != "Complete":
            raise ValueError(f"{commit} did not complete {node['id']}")
        if new == old or (old["id"] in lineage and new == {**old, "status": "Complete"}):
            continue
        raise ValueError(f"{commit} changed roadmap content for {old['id']}")


def registry_claim_origin(root: Path, ref: str, row: dict) -> str:
    """Find the start of an uninterrupted claim on a legacy first-parent registry history."""
    from specy_road.finish_land_deterministic import destination_registry

    history = git_text(["log", "--first-parent", "--format=%H %P", ref, "--",
                        REGISTRY_REL.as_posix()], root)
    fields = ("node_id", "codename", "branch")
    for line in (history or "").splitlines():
        commit, *parents = line.split()
        if not parents:
            return commit
        before = destination_registry(root, parents[0]) or {}
        if not any(all(other.get(k) == row[k] for k in fields)
                   for other in before.get("entries", [])):
            return commit
    raise ValueError(f"cannot trace the registration of {row['branch']} at {ref}")


def original_finish(root: Path, branch: str, tip: str, node: dict) -> tuple[str, dict, str | None]:
    """Prove the feature's own first-parent completion and exact deregistration."""
    subject = BOOKKEEPING_SUBJECT.format(codename=node["codename"])
    history = git_text(["log", "--first-parent", "--format=%H %P%x09%s", "--fixed-strings",
                        f"--grep={subject}", tip], root) or ""
    for line in history.splitlines():
        refs, _, title = line.partition("\t")
        if title == subject:
            break
    else:
        raise ValueError(f"{branch} has no first-parent finish for {node['id']}")
    shas = refs.split()
    if len(shas) != 2:
        raise ValueError(f"{shas[0]} is not a one-parent finish")
    commit, parent = shas
    claimed, row, registration = committed_claim(root, parent, node, branch)
    before, after = (read_registry_at_ref(root, rev, PER_SHOW_TIMEOUT_S)
                     for rev in (parent, commit))
    if (not before or row.get("codename") != node["codename"]
            or claimed.get("codename") != node["codename"]
            or row.get("node_key", node["node_key"]) != node["node_key"]):
        raise ValueError(f"{parent} has no matching registration for {branch}")
    expected = {**before, "entries": [other for other in before["entries"] if other != row]}
    if after != expected:
        raise ValueError(f"{commit} did not remove exactly {branch}'s own registry row")
    _finish_paths(root, parent, commit, node["id"])
    _finish_graph(root, parent, commit, node)
    return commit, row, registration


def report_finish_already_done_on_branch(
    repo_root: Path,
    branch: str,
    on_complete: str | None = None,
    *,
    delete_branch: bool = False,
    no_milestone_rollup: bool = False,
    land_check_cmd: str | None = None,
    push_remote: str | None = None,
    retry_check: RetryCheck | None = None,
) -> None:
    """Explain a repeat ``finish-this-task`` after bookkeeping already committed.

    In merge mode the earlier run's landing may have failed after its
    bookkeeping commit; the re-run its error asks for retries the landing.
    """
    from specy_road.finish_milestone_rollout import retry_milestone_rollup_landing
    from specy_road.finish_modes import print_pr_gated_state, retry_merge_landing
    from specy_road.git_workflow_config import (
        resolve_integration_defaults,
        resolve_on_complete,
    )

    node = finish_already_done_on_branch(repo_root, branch)
    if node is None:
        return
    node_id = node["id"]
    if retry_milestone_rollup_landing(
        repo_root, node_id=node_id, branch=branch, delete_branch=delete_branch,
        no_milestone_rollup=no_milestone_rollup, push_remote=push_remote,
    ):
        raise SystemExit(0)
    ib, remote, _ = resolve_integration_defaults(
        repo_root, explicit_base=None, explicit_remote=None
    )
    # The session sidecar went with the bookkeeping commit; the CLI, env and
    # git-workflow.yaml still say which mode this leaf finishes in.
    if resolve_on_complete(repo_root, cli=on_complete, session=None) == "merge":
        print(f"[info] {node_id} is already Complete on {branch}; landing it on {ib}.")
        retry_merge_landing(
            repo_root, branch=branch, ib=ib, remote=remote, delete_branch=delete_branch,
            land_check_cmd=land_check_cmd, push_remote=push_remote, retry_check=retry_check,
            no_milestone_rollup=no_milestone_rollup,
        )
    print(
        f"[info] {node_id} is already Complete on {branch}; "
        "finish-this-task ran on this branch and released the registry row here."
    )
    print(
        "  Do not run finish again — open or merge the PR to close the node on "
        f"{ib}."
    )
    print_pr_gated_state(node_id=node_id, branch=branch, integration_branch=ib)
    raise SystemExit(0)


def resolve_feature_rm_registry_context_for_finish(
    repo_root: Path,
    branch: str,
    on_complete: str | None = None,
    *,
    delete_branch: bool = False,
    no_milestone_rollup: bool = False,
    land_check_cmd: str | None = None,
    push_remote: str | None = None,
    retry_check: RetryCheck | None = None,
) -> _Context:
    """Like :func:`resolve_feature_rm_registry_context`, with a repeat-finish hint."""
    if branch.startswith("feature/rm-"):
        codename = branch[len("feature/rm-") :]
        entries = read_registry(registry_path(repo_root)).get("entries") or []
        if codename and not any(e.get("codename") == codename for e in entries):
            if finish_already_done_on_branch(repo_root, branch):
                report_finish_already_done_on_branch(
                    repo_root, branch, on_complete, delete_branch=delete_branch,
                    no_milestone_rollup=no_milestone_rollup, land_check_cmd=land_check_cmd,
                    push_remote=push_remote, retry_check=retry_check,
                )
    return resolve_feature_rm_registry_context(repo_root, branch)
