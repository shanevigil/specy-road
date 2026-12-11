"""Load merged roadmap nodes from a git ref (git show blobs, no checkout)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import yaml

from specy_road.git_subprocess import GitError, git_ok, git_root, run_bytes
from specy_road.ignore_report import scratch_git_env
from specy_road.runtime_paths import project_prefix
from specy_road.registry_remote_overlay_merge import PER_SHOW_TIMEOUT_S
from specy_road.roadmap_json import nodes_from_chunk_doc


def _parse_chunk_json(text: str) -> list[dict[str, Any]] | None:
    """Parse chunk JSON, or ``None`` if it is not a chunk this repo understands."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    nodes = nodes_from_chunk_doc(data)
    if not nodes and isinstance(data, list) and data:
        return None  # a non-empty list holding no objects is not a chunk
    return nodes


def load_roadmap_nodes_at_ref(
    repo_root: Path, ref: str
) -> list[dict[str, Any]] | None:
    """
    Return merged roadmap ``nodes`` at ``ref`` (e.g. ``origin/feature/rm-x``).

    ``None`` if the ref is missing, manifest/chunks unreadable, or parse fails.
    """
    manifest_spec = f"{ref}:./roadmap/manifest.json"   # ./ = project-root relative (nested layout)
    ok, blob = git_ok(["show", manifest_spec], repo_root, PER_SHOW_TIMEOUT_S)
    if not ok or not (blob or "").strip():
        return None
    try:
        doc = json.loads(blob)
    except json.JSONDecodeError:
        return None
    if not isinstance(doc, dict):
        return None
    includes = doc.get("includes")
    if not isinstance(includes, list):
        return None
    all_nodes: list[dict[str, Any]] = []
    for rel in includes:
        if not isinstance(rel, str) or not rel.strip():
            continue
        chunk_path = Path(rel)
        if chunk_path.is_absolute() or ".." in chunk_path.parts:
            return None
        rel_posix = (Path("roadmap") / chunk_path).as_posix()
        ok_c, chunk_blob = git_ok(
            ["show", f"{ref}:./{rel_posix}"],   # ./ = project-root relative (nested layout)
            repo_root,
            PER_SHOW_TIMEOUT_S,
        )
        if not ok_c or not (chunk_blob or "").strip():
            return None
        nodes = _parse_chunk_json(chunk_blob)
        if nodes is None:
            return None
        all_nodes.extend(nodes)
    return all_nodes


def _tree_entries(root: Path, ref: str) -> dict[str, bytes]:
    """Git-root names and exact mode/type/object triples, including non-UTF-8 paths."""
    raw = run_bytes(["ls-tree", "-r", "--full-tree", "-z", ref], root)
    if not raw.ok:
        raise ValueError(f"cannot read tree {ref}")
    entries = {}
    for record in filter(None, raw.out.split(b"\0")):
        metadata, path = record.split(b"\t", 1)
        entries[os.fsdecode(path)] = metadata
    return entries


def _inherited(base, first, second, result) -> bool:
    """Independent changes from both parents survive; overlapping changes must agree."""
    if first == second or second == base:
        return result == first
    return first == base and result == second


def _keyed_document(root: Path, entry: bytes, registry: bool) -> dict:
    """Split a registry or chunk into its envelope and independently mergeable records."""
    blob = run_bytes(["cat-file", "blob", entry.split()[-1].decode("ascii")], root)
    if not blob.ok:
        raise ValueError("unreadable blob")
    doc = yaml.safe_load(blob.out) if registry else json.loads(blob.out)
    field, identity = ("entries", "codename") if registry else ("nodes", "node_key")
    if isinstance(doc, dict) and isinstance(doc.get(field), list):
        rows = doc.pop(field)
        envelope = doc
    elif not registry and isinstance(doc, list):
        rows, envelope = doc, []
    elif not registry and isinstance(doc, dict) and "id" in doc:
        rows, envelope = [doc], "single"
    else:
        raise ValueError(f"missing {field}")
    records = {None: yaml.safe_dump(envelope, sort_keys=True)}
    for row in rows:
        key = row.get(identity) if isinstance(row, dict) else None
        if not isinstance(key, str) or not key or key in records:
            raise ValueError(f"missing or repeated {identity}")
        records[key] = yaml.safe_dump(row, sort_keys=True)
    return records


def _records_problem(root: Path, path: str, entries: list[bytes | None], registry: bool) -> str | None:
    """Compare conflict resolutions by stable identity, preserving deletions and metadata."""
    if any(item and not item.startswith(b"100644 blob ") for item in entries):
        return f"{path}: overlapping change to file mode, type or presence"
    try:
        docs = [_keyed_document(root, item, registry) if item else {} for item in entries]
    except (ValueError, yaml.YAMLError) as exc:
        return f"{path}: {exc}"
    for key in set().union(*docs):
        if not _inherited(*(doc.get(key) for doc in docs)):
            return f"{path}: merge changes record {key!r}"
    return None


_VIEW_COMMANDS = {"roadmap.md": "export", "roadmap-context.md": "digest"}


def _render_checkout(root: Path, commit: str, scratch: Path, env: dict[str, str]) -> Path:
    """Check out the committed bytes with the same refs, without project hooks or filters."""
    tree = scratch / "tree"
    tree.mkdir()
    db = tree / ".git"

    def git(args: list[str], cwd: Path = tree) -> bytes:
        return run_bytes(args, cwd, env=env).checked(args)

    # Mirror the refs for history-dependent digest sections. A shared local clone
    # borrows objects, but has its own hooks, attributes, config, index and HEAD.
    top = git_root(root)
    if top is None:
        raise ValueError("cannot locate the Git root")
    git(["clone", "--mirror", "--shared", "--template=", str(top), str(db)])
    git(["config", "core.bare", "false"])
    git(["config", "--remove-section", "remote.origin"])
    for remote in git(["remote"], root).splitlines():
        git(["config", f"remote.{os.fsdecode(remote)}.url", "."])
    info = db / "info"
    info.mkdir(exist_ok=True)
    (info / "attributes").write_text("* -filter -ident -text -crlf !eol !working-tree-encoding\n")
    git(["-c", "core.hooksPath=" + os.devnull, "-c", "core.symlinks=false",
         "checkout", "-q", "--detach", commit])
    return tree


def _generated_problem(root: Path, commit: str, prefix: str, names: list[str]) -> str | None:
    """Run the installed generators against an isolated checkout of the actual candidate."""
    with tempfile.TemporaryDirectory(prefix="specy-road-review-") as tmp:
        scratch = Path(tmp)
        env = scratch_git_env(scratch)
        try:
            tree = _render_checkout(root, commit, scratch, env)
        except (GitError, ValueError, OSError) as exc:
            return f"cannot check generated views at {commit[:12]}: {exc}"
        # Start from the running toolkit. Files being reviewed are renderer input
        # and must never enter the Python module search path.
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
        for name in names:
            argv = [sys.executable, "-P", "-m", "specy_road.cli", _VIEW_COMMANDS[name],
                    "--check", "--repo-root", str(tree / prefix)]
            if subprocess.run(argv, cwd=scratch, capture_output=True, env=env, check=False).returncode:
                return f"{prefix}{name}: differs from regeneration at {commit[:12]}"
        return None


def merge_reconciliation_problem(root: Path, first: str, second: str, result: str,
                                 node: dict) -> str | None:
    """Prove a two-parent merge preserves both trees and the reviewed leaf's full keyed record."""
    ok, bases = git_ok(["merge-base", "--all", first, second], root)
    if not ok or len(bases.split()) != 1:
        return "merge parents have no unique merge base"
    refs = [bases.strip(), first, second, result]
    try:
        trees = [_tree_entries(root, ref) for ref in refs]
        manifest = run_bytes(["show", f"{result}:./roadmap/manifest.json"], root)
        includes = json.loads(manifest.out)["includes"]
        if not isinstance(includes, list) or not all(isinstance(rel, str) for rel in includes):
            return "invalid roadmap manifest includes"
    except (ValueError, KeyError, TypeError) as exc:
        return f"cannot read committed roadmap: {exc}"
    if problem := _graph_problem(root, refs, node.get("node_key")):
        return problem
    return _merged_paths_problem(root, result, includes, trees)


def _graph_problem(root: Path, refs: list[str], leaf_key: str | None) -> str | None:
    """Match nodes across chunk moves, rejecting collisions and changed leaf contracts."""
    graphs = []
    for ref in refs:
        nodes = load_roadmap_nodes_at_ref(root, ref)
        if nodes is None:
            return f"{ref[:12]}: unreadable roadmap graph"
        graph = {}
        for node in nodes:
            key = node.get("node_key")
            if not isinstance(key, str) or not key or key in graph:
                return f"{ref[:12]}: missing or repeated node_key"
            graph[key] = json.dumps(node, sort_keys=True)
        graphs.append(graph)
    if leaf_key not in graphs[1] or graphs[1][leaf_key] != graphs[-1].get(leaf_key):
        return f"reviewed leaf {leaf_key} changed in the merge"
    for key in set().union(*graphs):
        if not _inherited(*(graph.get(key) for graph in graphs)):
            return f"merge lost or introduced roadmap record {key}"
    return None


def _merged_paths_problem(root: Path, result: str, includes: list[str],
                          trees: list[dict[str, bytes]]) -> str | None:
    """Check ordinary entries exactly, and verify the two supported resolution formats."""
    prefix = project_prefix(root)
    registry = prefix + "roadmap/registry.yaml"
    chunks = {prefix + "roadmap/" + rel for rel in includes}
    views = {prefix + name for name in _VIEW_COMMANDS}
    check_views = []
    for path in sorted(set().union(*trees)):
        entries = [tree.get(path) for tree in trees]
        if path in views:
            if entries[-1] is None or not entries[-1].startswith(b"100644 blob "):
                return f"{path}: generated view missing or mode changed"
            check_views.append(path[len(prefix):])
        elif not _inherited(*entries):
            if path not in chunks and path != registry:
                return f"{path}: merge lost or introduced content, type or mode"
            if why := _records_problem(root, path, entries, path == registry):
                return why
    return _generated_problem(root, result, prefix, check_views) if check_views else None
