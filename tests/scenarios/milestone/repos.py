"""Throwaway repos for the milestone scenarios.

Public on purpose: a scenario test calls these instead of a private helper.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from specy_road.milestone_chunk_io import (
    build_active_milestone_execution,
    write_milestone_execution,
)
from specy_road.registry_yaml import registry_path, write_registry
from tests.support.milestone import KEYS, chunk_path, make_milestone_repo
from tests.support.same.git_84c8ad8f55f9 import git

PARENT = "M2"
CODENAME = "milestone-two"
ROLLUP = f"feature/rm-{CODENAME}"
INTEGRATION = "dev"
REMOTE = "origin"
LEAF = "feature/rm-alpha"
# The full-review hold is on by default and keeps a finished milestone's rollup
# off Complete. These scenarios are about the session and reconcile plans, so
# the hold is off and the rollup follows the leaves.
HOLD_OFF = "version: 1\npolicy: {milestone_full_review: false}\n"


def set_parent_codename(root: Path) -> None:
    """Give the parent a codename and the planning filename that must match it."""
    path = chunk_path(root)
    doc = json.loads(path.read_text(encoding="utf-8"))
    parent = next(node for node in doc["nodes"] if node["id"] == PARENT)
    parent["codename"] = CODENAME
    old = root / parent["planning_dir"]
    parent["planning_dir"] = f"planning/{PARENT}_{CODENAME}_{KEYS[PARENT]}.md"
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    (root / parent["planning_dir"]).parent.mkdir(parents=True, exist_ok=True)
    old.rename(root / parent["planning_dir"])


def push_origin(root: Path, branch: str) -> None:
    """A bare ``origin`` the session sync and the rollup git steps can fetch."""
    bare = root.parent / "remote.git"
    if not bare.exists():
        subprocess.check_call(["git", "init", "--bare", "-q", str(bare)])
        git(root, "remote", "add", REMOTE, str(bare))
    git(root, "push", "-q", "-u", REMOTE, branch)


def milestone_repo(tmp_path: Path, *, land: bool, held: int = 1, profiles: int = 0,
                   publish: bool = True) -> Path:
    """The M2 graph on ``dev``, published to ``origin`` unless ``publish`` is false.

    ``held`` is how many finished milestones stay short of Complete: M2, then M3, M4, …
    ``profiles`` writes that many committed profiles and roster entries (``r0`` … and ``p0`` …).
    Every entry's ``harness_model`` is the last profile, so a match scans the whole set.
    """
    root = make_milestone_repo(tmp_path, land=land)
    set_parent_codename(root)
    if held > 1:
        _add_held_milestones(root, held - 1)
    if profiles:
        _write_profiles(root, profiles)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "codename the milestone")
    if publish:
        push_origin(root, INTEGRATION)
    return root


def _held_node(nid: str, parent: str | None, kind: str, status: str, serial: int,
               codename: str) -> dict:
    key = f"60000000-0000-4000-8000-{serial:012d}"
    return {"id": nid, "node_key": key, "parent_id": parent, "type": kind, "title": f"Node {nid}",
            "codename": codename, "planning_dir": f"planning/{nid}_{codename}_{key}.md",
            "status": status, "touch_zones": ["src"], "dependencies": []}


def _add_held_milestones(root: Path, extra: int) -> None:
    """``extra`` more milestones after M2, each with two Complete leaves and its own status not Complete."""
    path = chunk_path(root)
    doc = json.loads(path.read_text(encoding="utf-8"))
    serial = 1
    for n in range(extra):
        index = 3 + n
        mid = f"M{index}"
        nodes = [
            _held_node(mid, None, "phase", "Not Started", serial, f"m{index}"),
            _held_node(f"M{index}.1", mid, "task", "Complete", serial + 1, f"m{index}-1"),
            _held_node(f"M{index}.2", mid, "task", "Complete", serial + 2, f"m{index}-2"),
        ]
        serial += 3
        doc["nodes"].extend(nodes)
        for node in nodes:
            sheet = root / node["planning_dir"]
            sheet.parent.mkdir(parents=True, exist_ok=True)
            sheet.write_text(f"# {node['id']}\n\n## Intent\n\nDo it.\n\n## References\n", encoding="utf-8")
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _profile_text(api: str) -> str:
    return (
        "---\n"
        "profile_schema: 2\n"
        "family: f\n"
        f"model: {api}\n"
        f"api_id: {api}\n"
        "version_rank: latest\n"
        "researched: 2026-10-30\n"
        "access: {}\n"
        "role_fit: {}\n"
        "---\n"
    )


def _write_profiles(root: Path, count: int) -> None:
    """``count`` committed profiles and roster entries. ``harness_model`` is the last profile's id."""
    last = f"p{count - 1}"
    lines = ["version: 1", "roster:"]
    for i in range(count):
        api = f"p{i}"
        path = root / "model-profiles" / "f" / f"{api}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_profile_text(api), encoding="utf-8")
        lines += [f"  - id: r{i}", f"    family: fam-r{i}", "    roles: [reviewer]", f"    harness_model: {last}"]
    lines += ["policy:", "  reviewers_required: 1", "  reviewers_distinct_families: true",
              "  milestone_full_review: true", ""]
    (root / "roadmap" / "orchestration.yaml").write_text("\n".join(lines), encoding="utf-8")


def active_execution() -> dict:
    return build_active_milestone_execution(
        rollup_branch=ROLLUP,
        integration_branch=INTEGRATION,
        remote=REMOTE,
    )


def parent_node(root: Path) -> dict:
    doc = json.loads(chunk_path(root).read_text(encoding="utf-8"))
    return next(node for node in doc["nodes"] if node["id"] == PARENT)


def landed_milestone(tmp_path: Path, *, state: str) -> Path:
    """Both leaves Complete, and ``milestone_execution.state`` set to ``state``."""
    root = make_milestone_repo(tmp_path, orchestration=HOLD_OFF, land=True)
    doc = active_execution()
    doc["state"] = state
    write_milestone_execution(root, PARENT, doc)
    return root


def bookkeeping_repo(tmp_path: Path) -> Path:
    """``dev`` with one registry claim for ``alpha``, and ``origin`` at that tip."""
    bare = tmp_path / "remote.git"
    subprocess.check_call(["git", "init", "--bare", "-q", str(bare)])
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", INTEGRATION)
    git(repo, "config", "user.email", "t@e.com")
    git(repo, "config", "user.name", "T")
    git(repo, "remote", "add", REMOTE, str(bare))
    path = registry_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_registry(
        path,
        {
            "version": 1,
            "entries": [
                {
                    "codename": "alpha",
                    "node_id": "M2.1",
                    "branch": LEAF,
                    "touch_zones": ["src/"],
                    "started": "2026-09-01",
                }
            ],
        },
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "register alpha")
    git(repo, "push", "-q", "-u", REMOTE, INTEGRATION)
    return repo
