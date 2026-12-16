"""Pre-release §5 findings: merge landing from a delegate worktree."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.support.review import commit_file, delegate_layout, git

from specy_road.bundled_scripts import finish_task


def _finish(repo: Path) -> int:
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(repo)])
        raise SystemExit(0)
    return e.value.code or 0


@pytest.mark.slow
def test_finish_lands_merge_in_the_worktree_that_holds_the_integration_branch(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, leaf, bare = delegate_layout(tmp_path, monkeypatch)
    assert _finish(leaf) == 0
    assert "[ok] merged feature/rm-thing into dev and pushed to origin" in capsys.readouterr().out
    tip = git(leaf, "rev-parse", "feature/rm-thing")
    git(bare, "merge-base", "--is-ancestor", tip, "dev")
    assert git(repo, "rev-parse", "HEAD") == git(bare, "rev-parse", "dev")
    assert git(repo, "status", "--porcelain") == ""
    assert git(leaf, "status", "--porcelain") == ""


def test_finish_refuses_before_bookkeeping_when_that_worktree_is_dirty(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    repo, leaf, _bare = delegate_layout(tmp_path, monkeypatch)
    before = git(leaf, "rev-parse", "HEAD")
    (repo / "roadmap" / "git-workflow.yaml").write_text("# coordinator edit\n")
    assert _finish(leaf) == 1
    assert f"'dev' is checked out in {repo} with uncommitted changes" in capsys.readouterr().err
    assert git(leaf, "rev-parse", "HEAD") == before
    assert git(repo, "status", "--porcelain") == "M roadmap/git-workflow.yaml"
    git(repo, "checkout", "--", "roadmap/git-workflow.yaml")
    git(repo, "checkout", "-q", "--detach")
    holder = tmp_path / "holder"
    git(repo, "worktree", "add", "-q", str(holder), "dev")
    shutil.rmtree(holder)   # still listed as holding dev; git status cannot run there
    assert _finish(leaf) == 1
    assert f"could not read the status of {holder}" in capsys.readouterr().err
    assert git(leaf, "rev-parse", "HEAD") == before


def test_abort_from_a_delegated_leaf_refuses_cleanly_while_the_base_is_held_elsewhere(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Commits not on the remote are refused before any commit or push.

    The refusal names --park and --force.
    """
    from specy_road.bundled_scripts import abort_task_pickup

    repo, leaf, bare = delegate_layout(tmp_path, monkeypatch)
    before = git(bare, "rev-parse", "dev")
    with pytest.raises(SystemExit) as e:
        abort_task_pickup.main(["--repo-root", str(leaf)])
    err = capsys.readouterr().err
    assert e.value.code == 1
    assert "--park" in err and "--force" in err
    assert "is checked out in" not in err
    assert git(repo, "branch", "--show-current") == "dev"
    assert git(leaf, "branch", "--show-current") == "feature/rm-thing"
    assert git(bare, "rev-parse", "dev") == before
