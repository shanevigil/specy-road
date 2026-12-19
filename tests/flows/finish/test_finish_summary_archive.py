"""finish-this-task archive of a committed implementation summary."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tests.helpers import REPO
from tests.support.review import make_layout_finish_repo, review_text, git

from specy_road.agent_ignores import apply_agent_ignores
from specy_road.bundled_scripts import finish_task
from specy_road.bundled_scripts import mark_implementation_reviewed as mir
from specy_road.bundled_scripts.upgrade import run_upgrade
from specy_road.review_files import reviews_dir


ACTIVE = "work/implementation-summary-M1.1.md"
ARCHIVE = "work/done/implementation-summary-M1.1.md"
SUMMARY = b"## Summary\r\n\r\nShipped.\r\n"
ROSTER = """version: 1
roster:
  - {id: opus, family: anthropic, roles: [reviewer]}
  - {id: sol, family: openai, roles: [reviewer]}
policy: {reviewers_required: 2, reviewers_distinct_families: true}
"""
RC6 = """# >>> specy-road managed block — do not edit inside <<<
{p}.specyrd/cache/
{p}work/*
!{p}work/README.md
!{p}work/.gitkeep
!{p}work/*.template.md
{p}roadmap/orchestration.local.yaml
{p}roadmap/decisions.local.yaml
{p}.specyrd/AGENTS.local.md
# >>> end specy-road managed block <<<
"""


def review_and_finish(project: Path, capsys) -> str:
    """Mark and finish with one historical and one current passing review from distinct families."""
    head = git(project, "rev-parse", "HEAD")
    handoffs = reviews_dir(project, "M1.1")
    handoffs.mkdir(parents=True, exist_ok=True)
    for model, verdict in (("opus", "approve"), ("sol", "pass")):
        record = handoffs / f"REVIEW-{model}.md"
        record.write_text(review_text(head, model=model, verdict=verdict))
    for command, options in ((mir.main, ["--yes"]), (finish_task.main, [])):
        with pytest.raises(SystemExit) as exc:
            command([*options, "--repo-root", str(project)])
            raise SystemExit(0)
        err = capsys.readouterr().err
        assert (exc.value.code or 0) == 0, err
    assert git(project, "show", "-s", "--format=%s", "HEAD").startswith("chore(rm-thing): complete, deregister")
    assert not (project / ACTIVE).exists()
    assert not git(project, "ls-tree", "--name-only", "HEAD", "--", ACTIVE)
    return err


def claimed_repo(tmp_path, layout, *, local=False):
    """Create the claimed branch with the same reviewer roster on its integration branch."""
    top, project = make_layout_finish_repo(tmp_path, layout)
    git(top, "checkout", "-q", "dev")
    (project / "roadmap/orchestration.yaml").write_text(ROSTER)
    git(project, "add", "roadmap/orchestration.yaml")
    if local:
        with (project / "roadmap/git-workflow.yaml").open("a") as stream:
            stream.write("implementation_summary: local\n")
        git(project, "add", "roadmap/git-workflow.yaml")
    git(top, "commit", "-qm", "review policy")
    git(top, "checkout", "-q", "feature/rm-thing")
    git(top, "merge", "-q", "--no-edit", "dev")
    (project / ACTIVE).parent.mkdir(exist_ok=True)
    (project / ACTIVE).write_bytes(SUMMARY)
    return top, project, "sr/" if layout == "nested" else ""


@pytest.mark.slow
@pytest.mark.parametrize("layout", ["embedded", "nested"])
def test_ignored_rc6_summary_survives_upgrade_and_finish(tmp_path, monkeypatch, capsys, layout):
    """Preview and apply a released block independently of the current writer, then archive evidence."""
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    top, project, prefix = claimed_repo(tmp_path, layout)
    (top / ".gitignore").write_text(RC6.format(p=prefix))
    git(top, "add", ".gitignore")
    git(top, "commit", "-qm", "old rules")
    assert git(project, "check-ignore", "--", ACTIVE) == ACTIVE
    assert not git(project, "ls-files", "--", ACTIVE)
    index = (top / ".git/index").read_bytes()
    assert run_upgrade(project, dry_run=True, verbose=True) == 0
    preview = capsys.readouterr().out
    assert preview.count("Would update `.gitignore`") == 1
    notice = next(line for line in preview.splitlines() if "Would update `.gitignore`" in line)
    # Only the active summary exists: the archived path is neither counted nor listed.
    assert prefix + ACTIVE in notice and prefix + ARCHIVE not in notice
    assert "visibility of 1 existing implementation summary " in notice
    assert preview.index("== notices") < preview.index(notice)
    assert (top / ".git/index").read_bytes() == index
    assert (project / ACTIVE).read_bytes() == SUMMARY
    assert run_upgrade(project) == 0
    assert capsys.readouterr().out.count("Updated `.gitignore`") == 1
    git(top, "add", "--", ".", f":(exclude){prefix}{ACTIVE}")
    git(top, "commit", "-qm", "upgrade rules")
    git(project, "add", "--", ACTIVE)
    git(project, "commit", "-qm", "executor summary")
    review_and_finish(project, capsys)
    assert subprocess.check_output(["git", "show", f"HEAD:{prefix}{ARCHIVE}"], cwd=top) == SUMMARY


@pytest.mark.slow
@pytest.mark.parametrize("local", [False, True], ids=["archive-only", "local"])
@pytest.mark.parametrize("layout", ["embedded", "nested"])
def test_finish_still_commits_when_work_done_is_gitignored(
    tmp_path, monkeypatch, capsys, local, layout,
) -> None:
    """Apply the local archive opt-in to an equivalent checkout before it goes through review."""
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    advice = ""
    for attempt in range(2 if local else 1):
        top, project, prefix = claimed_repo(tmp_path / str(attempt), layout, local=local)
        ignore = top / ".gitignore"
        git(project, "add", "--", ACTIVE)
        git(project, "commit", "-qm", "executor summary")
        if local:
            apply_agent_ignores(top, prefix)
            git(top, "add", ".cursorindexingignore")
            if advice:
                with ignore.open("a") as stream:
                    stream.write(advice + "\n")
        else:
            ignore.write_text(f"/{prefix}work/*\n!/{prefix}work/implementation-summary-*.md\n")
        git(top, "add", ".gitignore")
        git(top, "commit", "-qm", "pre-review rules")
        err = review_and_finish(project, capsys)
        archive = prefix + ARCHIVE
        if advice:
            assert subprocess.check_output(["git", "show", f"HEAD:{archive}"], cwd=top) == SUMMARY
            new = "work/implementation-summary-M1.2.md"
            assert git(project, "check-ignore", "--no-index", "--", new) == new
        else:
            assert not (project / ARCHIVE).exists()
            assert archive not in git(top, "show", "--name-only", "--format=", "HEAD").splitlines()
            assert archive in err and f"!{prefix}work/done/" in err
            if local:
                assert (f"[warn] The archive path {archive} is ignored. With normal cleanup, this bookkeeping "
                        "commit removes the tracked active summary. To archive tracked summaries on a future "
                        "finish, add the following line below the managed block in the Git-root .gitignore:") in err
                advice, = [line for line in err.splitlines() if line.startswith("!")]
                assert advice == f"!{prefix}work/done/"
