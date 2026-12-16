"""Two lanes finishing against one integration branch must both land.

``roadmap/registry.yaml`` is a keyed collection landed by a text merge, which
either conflicts (leaving the finish half-done, the claim never cleared) or
succeeds while keeping a row a lane removed. These tests pin the resolved
post-condition instead: integration's registry minus the finishing row,
whatever the feature branch's stale copy happens to say.
"""

from __future__ import annotations

import subprocess
from uuid import NAMESPACE_DNS, uuid5

import pytest
import yaml
from pathlib import Path

from specy_road.finish_land_deterministic import (
    codename_from_branch,
    merge_feature_deterministically,
)
from specy_road.finish_land_integration import land_merge_feature_into_integration
from specy_road.milestone_rollup_git import cherry_pick_bookkeeping_to_integration
from tests.helpers import script_subprocess_env
from tests.support.cli import run_cli
from tests.support.extracted.review_override import ROSTER
from tests.support.review import NODE, make_layout_finish_repo, review_text
from specy_road.roadmap_chunk_utils import load_json_chunk, write_json_chunk
from specy_road.registry_yaml import read_registry, registry_path, write_registry
from tests.support.same.commit_553cf5f7a1bf import commit
from tests.support.same.git_df16ee62bf81 import git
from tests.support.extracted.finish_merge_mode import bootstrap


def _out(repo: Path, *args: str) -> str:
    """Stripped stdout of a git command, for asserting on repo state."""
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True
    ).stdout.strip()


def _entry(codename: str) -> dict:
    return {
        "codename": codename,
        "node_id": f"M1.{codename[0]}",
        "branch": f"feature/rm-{codename}",
        "touch_zones": ["src/"],
        "started": "2026-09-01",
    }


def _write_rows(repo: Path, *codenames: str) -> None:
    path = registry_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_registry(path, {"version": 1, "entries": [_entry(c) for c in codenames]})


def _rows(repo: Path) -> set[str]:
    entries = read_registry(registry_path(repo)).get("entries") or []
    return {e["codename"] for e in entries}


def _seed(repo: Path, *codenames: str) -> None:
    """Put a registry with these claims on the integration branch and push it."""
    _write_rows(repo, *codenames)
    commit(repo, "register claims")
    git(repo, "push", "-q", "origin", "master")


def _lane(repo: Path, codename: str, *remaining: str) -> None:
    """Branch a lane off master and give it a bookkeeping commit."""
    git(repo, "checkout", "-q", "master")
    git(repo, "checkout", "-q", "-b", f"feature/rm-{codename}")
    _write_rows(repo, *remaining)
    commit(repo, f"chore(rm-{codename}): complete, deregister")


def _land(repo: Path, codename: str) -> tuple[bool, str]:
    git(repo, "checkout", "-q", f"feature/rm-{codename}")
    return land_merge_feature_into_integration(
        repo,
        remote="origin",
        integration_branch="master",
        feature_branch=f"feature/rm-{codename}",
    )


def test_two_lanes_finishing_different_leaves_both_land(tmp_path: Path) -> None:
    """The report's headline failure: concurrent finishes minutes apart."""
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha", "beta")
    # Both lanes branch from the same registry and each drops only its own row,
    # so each one's copy still claims the other's leaf is in flight.
    _lane(repo, "alpha", "beta")
    _lane(repo, "beta", "alpha")

    ok, err = _land(repo, "alpha")
    assert ok, err
    ok, err = _land(repo, "beta")
    assert ok, err

    git(repo, "checkout", "-q", "master")
    assert _rows(repo) == set()


def test_the_stale_feature_copy_never_resurrects_a_row(tmp_path: Path) -> None:
    """Landed content is integration's, not the feature branch's snapshot.

    The dangerous half of the bug needs no conflict to appear: the feature
    branch's registry is stale by construction, so a merge that simply trusted
    it could revive a claim another lane cleared or drop one it registered.
    """
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha", "stale")
    _lane(repo, "alpha", "stale")  # feature copy still holds `stale`

    # Meanwhile integration moves on: `stale` is cleared, `gamma` registered.
    git(repo, "checkout", "-q", "master")
    _write_rows(repo, "alpha", "gamma")
    commit(repo, "another lane lands, and a new pickup registers")
    git(repo, "push", "-q", "origin", "master")

    ok, err = _land(repo, "alpha")
    assert ok, err
    git(repo, "checkout", "-q", "master")
    assert _rows(repo) == {"gamma"}


def test_a_conflicting_registry_is_resolved_and_the_merge_lands(
    tmp_path: Path, capsys
) -> None:
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha", "beta", "charlie")
    _lane(repo, "beta", "alpha", "charlie")
    # Integration removes the row adjacent to the one the lane removed, so a
    # plain text merge of these two registries conflicts.
    git(repo, "checkout", "-q", "master")
    _write_rows(repo, "beta", "charlie")
    commit(repo, "adjacent row removed on integration")
    git(repo, "push", "-q", "origin", "master")

    ok, err = _land(repo, "beta")
    assert ok, err
    git(repo, "checkout", "-q", "master")
    assert _rows(repo) == {"charlie"}
    assert _out(repo, "status", "--porcelain") == ""


def test_a_row_already_absent_is_not_an_error(tmp_path: Path) -> None:
    """A retried finish must not fail because its post-condition already holds."""
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha", "beta")
    _lane(repo, "alpha", "beta")
    git(repo, "checkout", "-q", "master")
    _write_rows(repo, "beta")  # someone already cleared alpha here
    commit(repo, "claim already released")
    git(repo, "push", "-q", "origin", "master")

    ok, err = _land(repo, "alpha")
    assert ok, err
    git(repo, "checkout", "-q", "master")
    assert _rows(repo) == {"beta"}


def test_a_conflict_outside_the_deterministic_paths_still_fails(
    tmp_path: Path,
) -> None:
    """F-012 is untouched: a real source conflict is still a hard failure."""
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha")
    git(repo, "checkout", "-q", "-b", "feature/rm-alpha")
    (repo / "src.py").write_text("lane\n")
    commit(repo, "lane edits source")
    git(repo, "checkout", "-q", "master")
    (repo / "src.py").write_text("integration\n")
    commit(repo, "integration edits the same source")
    git(repo, "push", "-q", "origin", "master")
    before = _out(repo, "rev-parse", "master")

    ok, err = _land(repo, "alpha")
    assert ok is False
    assert err.startswith("git merge feature/rm-alpha into master failed")
    # Recovery must be complete: nothing half-merged, nothing moved.
    assert _out(repo, "rev-parse", "--abbrev-ref", "HEAD") == (
        "feature/rm-alpha"
    )
    assert _out(repo, "status", "--porcelain") == ""
    assert _out(repo, "rev-parse", "master") == before


def test_the_feature_merge_is_never_a_fast_forward(tmp_path: Path) -> None:
    """A ff would make the stale feature copy integration's tip verbatim."""
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha")
    _lane(repo, "alpha")
    ok, err = _land(repo, "alpha")
    assert ok, err
    git(repo, "checkout", "-q", "master")
    assert _out(repo, "rev-parse", "-q", "--verify", "HEAD^2")


def test_a_repo_without_a_registry_still_merges(tmp_path: Path) -> None:
    repo, _bare = bootstrap(tmp_path)
    git(repo, "checkout", "-q", "master")
    ok, err = merge_feature_deterministically(
        repo, integration_branch="master", feature_branch="feature/rm-x"
    )
    assert ok, err
    assert not registry_path(repo).exists()
    assert not (repo / "roadmap.md").exists()


def test_codename_from_branch() -> None:
    assert codename_from_branch("feature/rm-alpha") == "alpha"
    assert codename_from_branch("feature/other") is None
    assert codename_from_branch("feature/rm-") is None


def _rollup(repo: Path, codename: str, sha: str) -> tuple[bool, str]:
    return cherry_pick_bookkeeping_to_integration(
        repo,
        remote="origin",
        integration_branch="master",
        bookkeeping_commit=sha,
        leaf_branch=f"feature/rm-{codename}",
    )


def test_two_lanes_rolling_up_bookkeeping_both_land(tmp_path: Path) -> None:
    """The milestone path cherry-picks, which is a 3-way merge just the same."""
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha", "beta")
    _lane(repo, "alpha", "beta")
    alpha_sha = _out(repo, "rev-parse", "HEAD")
    _lane(repo, "beta", "alpha")
    beta_sha = _out(repo, "rev-parse", "HEAD")

    ok, err = _rollup(repo, "alpha", alpha_sha)
    assert ok, err
    git(repo, "push", "-q", "origin", "master")
    ok, err = _rollup(repo, "beta", beta_sha)
    assert ok, err

    git(repo, "checkout", "-q", "master")
    assert _rows(repo) == set()


def test_a_rollup_conflict_outside_the_deterministic_paths_still_fails(
    tmp_path: Path,
) -> None:
    repo, _bare = bootstrap(tmp_path)
    _seed(repo, "alpha")
    git(repo, "checkout", "-q", "-b", "feature/rm-alpha")
    (repo / "src.py").write_text("lane\n")
    commit(repo, "lane edits source")
    sha = _out(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "master")
    (repo / "src.py").write_text("integration\n")
    commit(repo, "integration edits the same source")
    git(repo, "push", "-q", "origin", "master")
    before = _out(repo, "rev-parse", "master")

    ok, err = _rollup(repo, "alpha", sha)
    assert ok is False
    assert "cherry-pick" in err
    assert _out(repo, "status", "--porcelain") == ""
    assert _out(repo, "rev-parse", "master") == before


def _filed_node(project: Path, node_id: str, codename: str, order: int, kind: str = "task") -> dict:
    key = str(uuid5(NAMESPACE_DNS, codename))
    sheet = f"planning/{node_id}_{codename}_{key}.md"
    (project / sheet).write_text(f"# {codename}\n\n## Intent\n\nDescribe {codename}.\n")
    return {**NODE, "id": node_id, "node_key": key, "codename": codename,
            "type": kind, "title": codename, "planning_dir": sheet, "sibling_order": order,
            "touch_zones": [codename], "status": "Not Started"}


def _node_claim(node: dict, template: dict) -> dict:
    return {**template, "node_id": node["id"], "codename": node["codename"],
            "branch": "feature/rm-" + node["codename"], "touch_zones": node["touch_zones"]}


def _review_graph_retry(project: Path, notes: Path, command) -> None:
    result = command(project, "finish-this-task", "--on-complete", "auto", "--override-on-complete",
                     "--land-check-cmd", "exit 1")
    assert result.returncode and "merge pending" in result.stderr, result.stderr
    (project / "src/test_module.py").write_text("assert True\n")
    git(project, "add", "src/test_module.py")
    git(project, "commit", "-qm", "fix test on the completed feature")
    notes.write_text(review_text(_out(project, "rev-parse", "HEAD"), model="opus"))
    result = command(project, "review", "record", "M1.1", "--ref", "feature/rm-thing",
                     "--model", "opus", "--verdict", "approve", "--file", str(notes))
    assert result.returncode == 0, result.stderr


@pytest.mark.slow
@pytest.mark.parametrize("registry", ["claimed", "released", "malformed", "reviewed-descendant"])
def test_linked_finish_resolves_registry_before_milestone_rollup(tmp_path: Path, registry: str) -> None:
    """Land the last leaf under a held milestone as integration files nodes and changes claims."""
    main, project = make_layout_finish_repo(tmp_path, "nested")
    git(main, "switch", "dev")
    workflow = project / "roadmap/git-workflow.yaml"
    workflow.write_text(workflow.read_text() + "on_complete: merge\nland: local\n")
    policy = yaml.safe_load(ROSTER)
    policy["policy"]["milestone_full_review"] = True
    (project / "roadmap/orchestration.yaml").write_text(yaml.safe_dump(policy))
    (project / ".gitignore").write_text("work/reviews/\n.specyrd/cache/\n")

    def command(root: Path, *args: str):
        return run_cli([*args, "--repo-root", str(root)], cwd=root, env=script_subprocess_env())

    chunk = project / "roadmap/phases/M1.json"
    nodes = [_filed_node(project, "M1", "parent", 1, "milestone"), {**NODE, "parent_id": "M1"},
             _filed_node(project, "M2", "adjacent", 2), _filed_node(project, "M3", "updated", 3)]
    write_json_chunk(chunk, nodes)
    doc = read_registry(registry_path(project))
    thing = doc["entries"][0]
    doc["entries"] = [_node_claim(nodes[2], thing), thing, _node_claim(nodes[3], thing)]
    write_registry(registry_path(project), doc)
    (project / "roadmap-context.md").write_text("previous digest\n")
    commit(main, "file milestone and adjacent claims")
    leaf = tmp_path / "leaf"
    git(main, "worktree", "add", "-q", str(leaf), "feature/rm-thing")
    branch = leaf / "sr"
    git(leaf, "merge", "--no-edit", "dev")
    candidate = _out(leaf, "rev-parse", "HEAD")
    notes = tmp_path / "notes.md"
    notes.write_text(review_text(candidate, model="opus"))
    for args in [("review", "record", "M1.1", "--model", "opus", "--verdict", "approve", "--file", str(notes)),
                 ("mark-implementation-reviewed", "--yes", "--allow-missing-summary")]:
        result = command(branch, *args)
        assert result.returncode == 0, result.stderr + result.stdout
    if registry == "reviewed-descendant":
        _review_graph_retry(branch, notes, command)
    # A nearby field conflicts with finish's status edit. This graph was inherited on the leaf.
    nodes[1]["sibling_order"] = 4
    nodes.append(_filed_node(project, "M4", "new-claim", 4))
    write_json_chunk(chunk, nodes)
    updated = {**_node_claim(nodes[3], thing), "touch_zones": ["updated", "notes/"]}
    doc["entries"] = [updated, _node_claim(nodes[4], thing)]
    expected = list(doc["entries"])
    if registry in ("claimed", "reviewed-descendant"):
        doc["entries"].insert(1, thing)
    write_registry(registry_path(project), doc)
    if registry == "malformed":
        registry_path(project).write_text("entries: [\n")
    (project / "roadmap-context.md").write_text("integration digest\n")
    commit(main, "file another node and update claims")
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(main), str(bare))
    git(main, "remote", "add", "origin", str(bare))
    git(main, "fetch", "-q", "origin")
    git(main, "remote", "set-head", "origin", "dev")
    before = {repo: _out(repo, "show-ref") for repo in [main, bare]}
    result = command(branch, "finish-this-task")
    if registry == "malformed":
        assert result.returncode != 0
        assert "roadmap/registry.yaml" in result.stderr and "dev" in result.stderr
        assert before == {repo: _out(repo, "show-ref") for repo in before}
        for tree in (main, leaf):
            assert _out(tree, "status", "--porcelain") == ""
            assert not _out(tree, "rev-parse", "-q", "--verify", "MERGE_HEAD")
        assert read_registry(registry_path(branch))["entries"][1]["implementation_review"] == "approved"
        return
    assert result.returncode == 0, result.stderr + result.stdout
    assert read_registry(registry_path(project)) == {**doc, "entries": expected}
    landed = {n["id"]: n for n in load_json_chunk(chunk)}
    assert landed["M1.1"]["status"] == "Complete"
    assert landed["M1"]["status"] == "Not Started"
    assert landed["M4"] == nodes[4]
    assert "roadmap/phases/M1.json resolved to" in _out(main, "show", "-s", "--format=%B", "HEAD")
    for args in [("validate",), ("export", "--check"), ("digest", "--check")]:
        result = command(project, *args)
        assert result.returncode == 0, result.stdout + result.stderr
