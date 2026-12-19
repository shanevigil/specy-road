"""Tests for finish-this-task work/ artifact cleanup."""

from __future__ import annotations

from tests.support import REPO
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from specy_road.finish_modes import close_merged_checkout
from specy_road.finish_work_artifacts import (
    cleanup_work_artifacts,
    warn_if_pr_body_tracked,
    work_artifact_rel_paths,
    worker_logs_to_stage,
)
from specy_road.git_workflow_config import (
    cleanup_work_artifacts_on_finish,
    should_cleanup_work_artifacts_on_finish,
)


def test_work_artifact_rel_paths() -> None:
    assert work_artifact_rel_paths("M1.1") == (
        "work/brief-M1.1.md",
        "work/prompt-M1.1.md",
        "work/implementation-summary-M1.1.md",
    )


def test_cleanup_work_artifacts_removes_untracked_files(tmp_path, capsys) -> None:
    root, outside = tmp_path / "app", tmp_path / "outside"
    (root / "work").mkdir(parents=True)
    for name in (
        "brief-M1.1.md",
        "prompt-M1.1.md",
        "implementation-summary-M1.1.md",
    ):
        (root / "work" / name).write_text("x", encoding="utf-8")
    tracked = cleanup_work_artifacts(root, "M1.1")
    assert tracked == []
    for name in (
        "brief-M1.1.md",
        "prompt-M1.1.md",
        "implementation-summary-M1.1.md",
    ):
        assert not (root / "work" / name).is_file()
    # never committed, so the reviewed summary survives beside the reviews
    kept = root / "work" / "reviews" / "M1.1" / "implementation-summary-M1.1.md"
    assert kept.read_text(encoding="utf-8") == "x"
    # implementation_summary: local leaves it uncommitted on purpose: no "commit it" advice
    note = capsys.readouterr().out.split("kept a copy at", 1)[1].splitlines()[0]
    assert note.strip().endswith("beside the independent review records") and "commit" not in note
    kept.unlink()
    # a summary reached through a symlink -- the file, or work/ itself -- is never copied
    outside.mkdir()
    (outside / "implementation-summary-M1.1.md").write_text("secret", encoding="utf-8")
    (root / "work" / "implementation-summary-M1.1.md").symlink_to(outside / "implementation-summary-M1.1.md")
    cleanup_work_artifacts(root, "M1.1")
    assert "not copying" in capsys.readouterr().err and not kept.exists()
    shutil.rmtree(root / "work")
    (root / "work").symlink_to(outside)
    cleanup_work_artifacts(root, "M1.1")
    assert "not copying" in capsys.readouterr().err and not (outside / "reviews").exists()


@pytest.mark.parametrize("existing_archive", [False, True])
def test_cleanup_work_artifacts_tracked_paths_returned(tmp_path, existing_archive) -> None:
    (tmp_path / "work").mkdir(parents=True)
    (tmp_path / "work" / "brief-M1.1.md").write_text("a", encoding="utf-8")
    (tmp_path / "work" / "prompt-M1.1.md").write_text("b", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(tmp_path), "init"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "user.email", "a@b.c"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "user.name", "t"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "work/brief-M1.1.md"],
        check=True,
        capture_output=True,
    )
    (tmp_path / "work" / "implementation-summary-M1.1.md").write_text(
        "summary body", encoding="utf-8"
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "work/implementation-summary-M1.1.md"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-m", "init"],
        check=True,
        capture_output=True,
    )
    if existing_archive:
        archive = tmp_path / "work/done/implementation-summary-M1.1.md"
        archive.parent.mkdir()
        archive.write_text("older archive", encoding="utf-8")
        subprocess.run(["git", "add", "--", archive.relative_to(tmp_path)], cwd=tmp_path, check=True)
        (tmp_path / ".gitignore").write_text("work/done/\n")
    tracked = cleanup_work_artifacts(tmp_path, "M1.1")
    assert set(tracked) == {
        "work/brief-M1.1.md",
        "work/implementation-summary-M1.1.md",
        "work/done/implementation-summary-M1.1.md",
    }
    assert not (tmp_path / "work" / "brief-M1.1.md").is_file()
    assert not (tmp_path / "work" / "prompt-M1.1.md").is_file()
    assert not (tmp_path / "work" / "implementation-summary-M1.1.md").is_file()
    done = tmp_path / "work" / "done" / "implementation-summary-M1.1.md"
    assert done.read_text(encoding="utf-8") == "summary body"


def test_cleanup_work_artifacts_on_finish_defaults_true(tmp_path) -> None:
    assert cleanup_work_artifacts_on_finish(tmp_path) is True


def test_cleanup_work_artifacts_on_finish_false_in_yaml(tmp_path) -> None:
    (tmp_path / "roadmap").mkdir(parents=True)
    (tmp_path / "roadmap" / "git-workflow.yaml").write_text(
        "version: 1\n"
        "integration_branch: main\n"
        "remote: origin\n"
        "cleanup_work_artifacts_on_finish: false\n",
        encoding="utf-8",
    )
    assert cleanup_work_artifacts_on_finish(tmp_path) is False


def test_should_cleanup_work_artifacts_cli_overrides_yaml(tmp_path) -> None:
    (tmp_path / "roadmap").mkdir(parents=True)
    (tmp_path / "roadmap" / "git-workflow.yaml").write_text(
        "version: 1\n"
        "integration_branch: main\n"
        "remote: origin\n"
        "cleanup_work_artifacts_on_finish: false\n",
        encoding="utf-8",
    )
    assert should_cleanup_work_artifacts_on_finish(
        tmp_path,
        no_cleanup_work_cli=False,
    ) is False
    assert should_cleanup_work_artifacts_on_finish(
        tmp_path,
        no_cleanup_work_cli=True,
    ) is False
    (tmp_path / "roadmap" / "git-workflow.yaml").write_text(
        "version: 1\n"
        "integration_branch: main\n"
        "remote: origin\n"
        "cleanup_work_artifacts_on_finish: true\n",
        encoding="utf-8",
    )
    assert should_cleanup_work_artifacts_on_finish(
        tmp_path,
        no_cleanup_work_cli=True,
    ) is False
    assert should_cleanup_work_artifacts_on_finish(
        tmp_path,
        no_cleanup_work_cli=False,
    ) is True


def _init_repo(root) -> None:
    for args in (
        ["init"],
        ["config", "user.email", "a@b.c"],
        ["config", "user.name", "t"],
    ):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_pr_body_warning_fires_for_snapshots_from_earlier_tasks(tmp_path, capsys) -> None:
    """The repos that need this warning never track the node being finished.

    Its snapshot was written moments ago, so it is not in the index; what a
    pre-ignore-rule repo carries is committed snapshots from previous tasks.
    """
    _init_repo(tmp_path)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "pr-body-M1.1.md").write_text("old", encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "-f", "work/pr-body-M1.1.md"],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-m", "legacy snapshot"],
        check=True, capture_output=True,
    )
    # A different node is being finished now; its snapshot is untracked.
    (tmp_path / "work" / "pr-body-M2.7.md").write_text("new", encoding="utf-8")

    warn_if_pr_body_tracked(tmp_path)
    err = capsys.readouterr().err
    assert "work/pr-body-*.md" in err
    assert "git rm --cached" in err


def test_pr_body_warning_silent_when_nothing_is_tracked(tmp_path, capsys) -> None:
    _init_repo(tmp_path)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "pr-body-M1.1.md").write_text("x", encoding="utf-8")
    warn_if_pr_body_tracked(tmp_path)
    assert capsys.readouterr().err == ""


def _logs_repo(root, mode: str | None) -> None:
    _init_repo(root)
    (root / "roadmap").mkdir()
    (root / "roadmap" / "git-workflow.yaml").write_text(
        "version: 1\nintegration_branch: main\nremote: origin\n"
        + (f"track_worker_logs: {mode}\n" if mode else ""),
        encoding="utf-8",
    )
    logs = root / "work" / "worker-logs" / "M1.1"
    logs.mkdir(parents=True)
    (logs / "w-0001.events.jsonl").write_text('{"seq": 1}\n', encoding="utf-8")


def test_worker_logs_are_staged_when_tracked_and_survive_cleanup(tmp_path) -> None:
    _logs_repo(tmp_path, '"events"')
    staged = worker_logs_to_stage(tmp_path, "M1.1")
    assert staged == ["work/worker-logs/M1.1"]
    cleanup_work_artifacts(tmp_path, "M1.1")   # the session documents go; the logs are not among them
    assert (tmp_path / "work" / "worker-logs" / "M1.1" / "w-0001.events.jsonl").is_file()
    subprocess.run(["git", "-C", str(tmp_path), "add", *staged], check=True, capture_output=True)
    names = subprocess.run(["git", "-C", str(tmp_path), "diff", "--cached", "--name-only"],
                           check=True, capture_output=True, text=True).stdout.split()
    assert names == ["work/worker-logs/M1.1/w-0001.events.jsonl"]


def test_worker_logs_are_not_staged_when_off_or_absent(tmp_path) -> None:
    for i, mode in enumerate((None, "off", '"off"')):   # absent, bare (YAML false), quoted
        root = tmp_path / f"r{i}"
        root.mkdir()
        _logs_repo(root, mode)
        assert worker_logs_to_stage(root, "M1.1") == []
        assert worker_logs_to_stage(root, "M9.9") == []


def test_worker_logs_a_consumer_ignores_are_skipped_with_a_warning(tmp_path, capsys) -> None:
    _logs_repo(tmp_path, '"full"')
    (tmp_path / ".gitignore").write_text("/work/*\n", encoding="utf-8")
    assert worker_logs_to_stage(tmp_path, "M1.1") == []
    assert "!work/worker-logs/" in capsys.readouterr().err


READY_WRITER = """import sys
open(sys.argv[1], "w").write(sys.argv[2])
print("done", flush=True)
"""


def _status(check: str, where) -> str:
    return subprocess.run(check, shell=True, cwd=where, capture_output=True, text=True, check=True).stdout


def _config_on_dev(repo: Path, text: str) -> None:
    """``roadmap/git-workflow.yaml`` committed on the integration branch and merged into the leaf: a leaf's own
    change to it is a steering file finish refuses (M21.7)."""
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "dev"], check=True)
    (repo / "roadmap" / "git-workflow.yaml").write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", "config"], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "feature/rm-thing"], check=True)
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-edit", "dev"], check=True)


def _opt_in_after_the_block(repo: Path) -> None:
    """The managed block ignores ``work/*`` (M22.65): a project that commits worker logs and summaries
    re-includes them after it, so finish commits the logs and its ignored-logs warning does not fire."""
    from specy_road.agent_ignores import apply_agent_ignores

    apply_agent_ignores(repo)
    with (repo / ".gitignore").open("a", encoding="utf-8") as fh:
        fh.write("!work/worker-logs/\n!work/implementation-summary-*.md\n!work/done/\n")


@pytest.mark.slow
def test_an_opted_in_completed_worker_goes_through_review_to_finish(tmp_path, monkeypatch, capsys) -> None:
    """R1: the logs the wrapper mirrors after READY pass both clean-tree checks, and finish commits them."""
    import re
    import sys

    import pytest

    from tests.helpers import REPO
    from tests.support.review import make_review_repo, review_text
    from tests.support.extracted.prerelease_s2 import ROSTER

    from specy_road.orchestration.workers import worker_adapters as wa
    from specy_road.orchestration.workers import worker_runner as wr
    from specy_road.orchestration.workers import worker_state as ws
    from specy_road.bundled_scripts import finish_task
    from specy_road.bundled_scripts import mark_implementation_reviewed as mir
    from specy_road.bundled_scripts.role_prompt import build_prompt
    from specy_road.orchestration.role_prompt_rca import precondition
    from specy_road.review_files import PACKET_NAME, reviews_dir
    from specy_road.review_target import resolve_target

    monkeypatch.setenv("PYTHONPATH", str(REPO))   # finish runs validate/export/digest as subprocesses
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _config_on_dev(repo, "version: 1\nintegration_branch: dev\nremote: origin\n"
                         "require_implementation_review_before_finish: true\ntrack_worker_logs: \"events\"\n")
    _opt_in_after_the_block(repo)
    (repo / "work").mkdir()
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Added\n\nnone\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "executor: summary"], check=True)
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    ready = reviews_dir(repo, "M1.1") / "READY-exec.md"
    ready.parent.mkdir(parents=True)
    script = tmp_path / "ready.py"
    script.write_text(READY_WRITER)
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "dev"], check=True,
                          capture_output=True, text=True).stdout.strip()
    text = (f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\ncommit: \"{head}\"\n"
            f"base: \"{base}\"\nchanged_paths: [src/a.py]\n---\n")
    rec = ws.create_record(repo, "M1.1", "generic", "exec", repo, branch="feature/rm-thing")
    wr.run(repo, rec.worker_id, wa.Launch([sys.executable, str(script), str(ready), text]))
    assert ws.load_record(repo, rec.worker_id).state == "completed"
    logs = f"work/worker-logs/M1.1/{rec.worker_id}.events.jsonl"
    assert (repo / logs).is_file()   # written after READY, as R1 found

    (reviews_dir(repo, "M1.1") / PACKET_NAME).write_text("# packet\n")
    prompt, _prof, err = build_prompt(repo, "M1.1", role="reviewer", model="rev")
    assert err is None
    reviewer = re.search(r"or `(git status [^`]+)` lists changes you did not make", prompt).group(1)
    executor = re.search(r"or `(git status [^`]+)` lists changes you did not make",
                         "\n".join(precondition("executor", "M1.1", resolve_target(repo, "M1.1"), tmp_path))).group(1)
    assert _status(reviewer, repo) == "" and _status(executor, repo) == ""
    stray = repo / "work" / "worker-logs" / "M1.2" / "w-0009.events.jsonl"   # another leaf's logs still count
    stray.parent.mkdir(parents=True)
    stray.write_text("{}\n")
    assert "work/worker-logs/M1.2/" in _status(reviewer, repo) and "work/worker-logs/M1.2/" in _status(executor, repo)
    stray.unlink()
    stray.parent.rmdir()

    (reviews_dir(repo, "M1.1") / "REVIEW-rev.md").write_text(review_text(head, model="rev"))
    with pytest.raises(SystemExit) as e:
        mir.main(["--yes", "--repo-root", str(repo)])
        raise SystemExit(0)
    assert (e.value.code or 0) == 0
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(repo)])
        raise SystemExit(0)
    assert (e.value.code or 0) == 0 and "!work/worker-logs/" not in (err := capsys.readouterr().err), err
    committed = subprocess.run(["git", "-C", str(repo), "show", "--name-only", "--format=%s", "HEAD"],
                               check=True, capture_output=True, text=True).stdout
    assert committed.startswith("chore(rm-thing): complete, deregister") and logs in committed
    assert (repo / "work" / "done" / "implementation-summary-M1.1.md").read_text(
        encoding="utf-8"
    ) == "## Added\n\nnone\n"
    assert not (repo / "work" / "implementation-summary-M1.1.md").exists()
    assert "work/done/implementation-summary-M1.1.md" in committed.splitlines()


@pytest.mark.slow
def test_finish_archives_committed_summary_in_bookkeeping_commit(
    tmp_path, monkeypatch,
) -> None:
    """A1: finish moves a tracked summary to work/done/ in the bookkeeping commit."""
    import pytest

    from tests.helpers import REPO
    from tests.support.extracted.review_cli import ONE_AI
    from tests.support.review import make_review_repo, review_text, git

    from specy_road.bundled_scripts import finish_task
    from specy_road.bundled_scripts import mark_implementation_reviewed as mir
    from specy_road.review_files import reviews_dir

    monkeypatch.setenv("PYTHONPATH", str(REPO))
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    (repo / "work").mkdir(exist_ok=True)
    summary_text = "## Summary\n\nShipped.\n"
    (repo / "work" / "implementation-summary-M1.1.md").write_text(
        summary_text, encoding="utf-8"
    )
    (repo / "work" / "brief-M1.1.md").write_text("# brief\n", encoding="utf-8")
    (repo / "work" / "prompt-M1.1.md").write_text("# prompt\n", encoding="utf-8")
    git(repo, "add", "work/implementation-summary-M1.1.md")
    git(repo, "commit", "-qm", "executor: summary")
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").parent.mkdir(parents=True, exist_ok=True)
    (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").write_text(review_text(head, model="opus"))
    with pytest.raises(SystemExit) as e:
        mir.main(["--yes", "--repo-root", str(repo)])
        raise SystemExit(0)
    assert (e.value.code or 0) == 0
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(repo)])
        raise SystemExit(0)
    assert (e.value.code or 0) == 0
    done = repo / "work" / "done" / "implementation-summary-M1.1.md"
    assert done.read_text(encoding="utf-8") == summary_text
    assert not (repo / "work" / "implementation-summary-M1.1.md").exists()
    assert not (repo / "work" / "brief-M1.1.md").exists()
    names = subprocess.run(
        ["git", "-C", str(repo), "show", "--name-only", "--format=", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    assert "work/done/implementation-summary-M1.1.md" in names


def _git(repo, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _linked(tmp_path, shape: str):
    """``(main project, leaf project)`` with the leaf a linked worktree."""
    top = tmp_path / "main"
    top.mkdir()
    _git(top, "init", "-q", "-b", "dev")
    _git(top, "config", "user.email", "t@e.com")
    _git(top, "config", "user.name", "T")
    project = top / "sr" if shape == "nested" else top
    if shape == "nested":
        project.mkdir()
    (project / "README.md").write_text("x\n", encoding="utf-8")
    _git(top, "add", "-A")
    _git(top, "commit", "-qm", "init")
    leaf = tmp_path / "leaf"
    _git(top, "worktree", "add", "-q", "-b", "feature/rm-thing", str(leaf), "dev")
    return project, leaf / "sr" if shape == "nested" else leaf


def _prefix(shape: str) -> str:
    return "sr/" if shape == "nested" else ""


_STILL_ON = "[ok] this checkout is still on feature/rm-thing (landed into dev); next: "


def _other_worktree_line(main: Path, worktree: Path) -> str:
    """Finish's last line in a linked worktree that is not the leaf's pickup worktree."""
    remove = shlex.join(["git", "-C", str(main.resolve()), "worktree", "remove", str(worktree.resolve())])
    return (_STILL_ON + "remove each repository worktree inside this one first "
            f"(git -C <repository> worktree remove <dir>), then this worktree with {remove}")


@pytest.mark.parametrize("shape", ["embedded", "nested"])
@pytest.mark.parametrize("kind", ["untracked", "tracked", "symlink", "work_link"])
def test_linked_worktree_main_checkout_pickup_files(tmp_path, shape: str, kind: str, capsys) -> None:
    """Untracked main copies go; a tracked copy, a symlink alias and a symlinked work/ stay.

    The checkout line that follows names the worktree's git root, not the project directory inside it.
    """
    project, leaf = _linked(tmp_path, shape)
    work = project / "work"
    brief, prompt = work / "brief-M1.1.md", work / "prompt-M1.1.md"
    notes = project / "notes.md"
    notes.write_text("target\n", encoding="utf-8")
    top = project if shape == "embedded" else project.parent
    if kind == "work_link":
        real = project / "elsewhere"
        real.mkdir()
        (real / "brief-M1.1.md").write_text("stay\n", encoding="utf-8")
        work.symlink_to(real, target_is_directory=True)
    elif kind == "tracked":
        work.mkdir()
        brief.write_text("tracked\n", encoding="utf-8")
        prompt.write_text("tracked\n", encoding="utf-8")
        _git(top, "add", "-A")
        _git(top, "commit", "-qm", "track briefs")
    elif kind == "symlink":
        work.mkdir()
        _git(top, "add", "notes.md" if shape == "embedded" else "sr/notes.md")
        _git(top, "commit", "-qm", "target")
        brief.symlink_to(notes)
        prompt.write_text("drop\n", encoding="utf-8")
    else:
        work.mkdir()
        brief.write_text("brief\n", encoding="utf-8")
        prompt.write_text("prompt\n", encoding="utf-8")
    (work / "notes.md").write_text("other\n", encoding="utf-8")
    close_merged_checkout(   # resolved, as the CLI passes it
        leaf.resolve(), node_id="M1.1", branch="feature/rm-thing", ib="dev", on_mode="merge",
        delete_branch=False, cleanup=True,
    )
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == _other_worktree_line(tmp_path / "main", tmp_path / "leaf")
    other = work / "notes.md"
    assert other.is_file() and other.read_text(encoding="utf-8") == "other\n"
    if kind == "untracked":
        assert not brief.exists() and not prompt.exists()
        assert f"[ok] removed {_prefix(shape)}work/brief-M1.1.md" in out
        assert f"[ok] removed {_prefix(shape)}work/prompt-M1.1.md" in out
    elif kind == "tracked":
        assert brief.read_text(encoding="utf-8") == "tracked\n"
        assert prompt.read_text(encoding="utf-8") == "tracked\n"
        assert "removed" not in out
    elif kind == "symlink":
        assert brief.is_symlink() and brief.read_text(encoding="utf-8") == "target\n"
        assert notes.read_text(encoding="utf-8") == "target\n"
        assert not prompt.exists()
    else:
        assert work.is_symlink()
        assert (project / "elsewhere" / "brief-M1.1.md").read_text(encoding="utf-8") == "stay\n"
        assert "removed" not in out


@pytest.mark.slow
@pytest.mark.parametrize("shape", ["embedded", "nested"])
def test_finish_from_a_linked_worktree_removes_main_copies_after_landing(
    tmp_path, monkeypatch, capsys, shape: str,
) -> None:
    """A landing from the leaf's pickup worktree removes the main checkout's untracked brief and prompt.

    Its last line names the command that removes that worktree, from the main checkout's project root.
    """
    from tests.support.review import git, make_layout_finish_repo, prepare_layout_merge_mode_remote

    from specy_road.bundled_scripts import finish_task

    monkeypatch.setenv("PYTHONPATH", str(REPO))   # finish runs validate/export/digest as subprocesses
    top, project = make_layout_finish_repo(tmp_path, shape)
    prepare_layout_merge_mode_remote(top, project, tmp_path)
    git(top, "checkout", "-q", "dev")
    work = project / "work"
    work.mkdir(exist_ok=True)
    (work / "brief-M1.1.md").write_text("brief\n", encoding="utf-8")
    (work / "prompt-M1.1.md").write_text("prompt\n", encoding="utf-8")
    (work / "notes.md").write_text("keep\n", encoding="utf-8")
    with (top / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write(f"/{_prefix(shape)}work/.worktrees/\n")   # as init project's ignore lines do
    worktree = work / ".worktrees" / "thing"   # where pickup puts the leaf's worktree
    git(top, "worktree", "add", "-q", str(worktree), "feature/rm-thing")
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(worktree / _prefix(shape))])
        raise SystemExit(0)
    captured = capsys.readouterr()
    assert (e.value.code or 0) == 0, captured.err
    assert not (work / "brief-M1.1.md").exists()
    assert not (work / "prompt-M1.1.md").exists()
    assert (work / "notes.md").read_text(encoding="utf-8") == "keep\n"
    prune = shlex.join(["specy-road", "worktree", "prune", "M1.1", "--repo-root", str(project.resolve())])
    assert captured.out.splitlines()[-1] == (
        _STILL_ON + f"remove this worktree with {prune} (it removes nested repositories' worktrees with it "
        "and names any other repository's worktree inside to remove first)"
    )


@pytest.mark.slow
def test_pr_finish_from_a_linked_worktree_keeps_main_checkout_copies(tmp_path, monkeypatch, capsys) -> None:
    """A pr finish removes the main checkout's untracked brief and prompt and prints no checkout line."""
    from tests.support.review import commit_file, delegate_layout

    from specy_road.bundled_scripts import finish_task

    repo, leaf, _bare = delegate_layout(tmp_path, monkeypatch)
    workflow = (repo / "roadmap" / "git-workflow.yaml").read_text(encoding="utf-8")
    commit_file(   # on the integration branch: a leaf's own change to it is a steering file
        repo, "roadmap/git-workflow.yaml",
        workflow.replace("on_complete: merge\n", "on_complete: pr\n"),
        "pr mode",
    )
    subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "dev"], check=True)
    subprocess.run(["git", "-C", str(leaf), "merge", "-q", "--no-edit", "dev"], check=True)
    work = repo / "work"
    work.mkdir(exist_ok=True)
    (work / "brief-M1.1.md").write_text("brief\n", encoding="utf-8")
    (work / "prompt-M1.1.md").write_text("prompt\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(leaf)])
        raise SystemExit(0)
    captured = capsys.readouterr()
    assert (e.value.code or 0) == 0, captured.out + captured.err
    assert not (work / "brief-M1.1.md").exists()
    assert not (work / "prompt-M1.1.md").exists()
    assert "this checkout is still on" not in captured.out


@pytest.mark.slow
def test_finish_refused_at_landing_keeps_main_checkout_copies(tmp_path, monkeypatch, capsys) -> None:
    """A landing that fails leaves the main checkout's untracked brief and prompt."""
    from tests.support.review import delegate_layout

    from specy_road.bundled_scripts import finish_task

    repo, leaf, _bare = delegate_layout(tmp_path, monkeypatch)
    work = repo / "work"
    work.mkdir(exist_ok=True)
    (work / "brief-M1.1.md").write_text("brief\n", encoding="utf-8")
    (work / "prompt-M1.1.md").write_text("prompt\n", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(leaf), "--land-check-cmd", "false"])
    assert e.value.code == 1
    captured = capsys.readouterr()
    assert "land check failed" in captured.out + captured.err
    assert "this checkout is still on" not in captured.out
    assert (work / "brief-M1.1.md").read_text(encoding="utf-8") == "brief\n"
    assert (work / "prompt-M1.1.md").read_text(encoding="utf-8") == "prompt\n"


def _finish(leaf, capsys, *extra: str) -> str:
    from specy_road.bundled_scripts import finish_task

    with pytest.raises(SystemExit) as caught:
        finish_task.main(["--repo-root", str(leaf), *extra])
    out = capsys.readouterr().out
    assert (caught.value.code or 0) == 0, out
    return out


@pytest.mark.slow
def test_linked_worktree_merge_retry_clears_main_copies_and_names_the_branch(
    tmp_path, monkeypatch, capsys,
) -> None:
    """A later merge finish removes the main copies and ends on the checkout line, landed or already merged.

    A ``--delete-branch`` retry against a stale local ``dev``, whose config turns cleanup off, leaves
    this checkout there; it still removes them, as the branch's config says, and prints no checkout line.
    """
    from tests.support.review import commit_file, delegate_layout, git

    from specy_road.bundled_scripts import finish_task

    repo, leaf, bare = delegate_layout(tmp_path, monkeypatch)
    workflow = (repo / "roadmap" / "git-workflow.yaml").read_text(encoding="utf-8")
    stale_dev = commit_file(
        repo, "roadmap/git-workflow.yaml",
        workflow + "cleanup_work_artifacts_on_finish: false\n", "stale config",
    )
    git(repo, "reset", "-q", "--hard", "HEAD~1")
    work = repo / "work"
    work.mkdir(exist_ok=True)
    brief, prompt = work / "brief-M1.1.md", work / "prompt-M1.1.md"
    brief.write_text("brief\n", encoding="utf-8")
    prompt.write_text("prompt\n", encoding="utf-8")
    (work / "notes.md").write_text("keep\n", encoding="utf-8")
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    monkeypatch.setattr(finish_task, "merge_undo_snapshot", lambda *_a, **_k: None)
    with pytest.raises(SystemExit) as failed:
        finish_task.main(["--repo-root", str(leaf)])
    assert failed.value.code == 1
    assert brief.is_file() and prompt.is_file()
    hook.unlink()
    guidance = _other_worktree_line(repo, leaf)
    landed = _finish(leaf, capsys)
    assert "[ok] merged feature/rm-thing into dev and pushed to origin" in landed
    assert not brief.exists() and not prompt.exists()
    assert landed.rstrip().endswith(guidance)
    brief.write_text("again\n", encoding="utf-8")
    prompt.write_text("again\n", encoding="utf-8")
    again = _finish(leaf, capsys)
    assert "[ok] feature/rm-thing is already merged into dev on origin; nothing to do" in again
    assert not brief.exists() and not prompt.exists()
    assert (work / "notes.md").read_text(encoding="utf-8") == "keep\n"
    assert again.rstrip().endswith(guidance)
    git(repo, "reset", "-q", "--hard", stale_dev)
    brief.write_text("stale\n", encoding="utf-8")
    prompt.write_text("stale\n", encoding="utf-8")
    deleted = _finish(leaf, capsys, "--delete-branch")
    assert "[ok] feature/rm-thing is already merged into dev on origin" in deleted
    assert git(leaf, "rev-parse", "HEAD") == stale_dev
    assert not brief.exists() and not prompt.exists()
    assert "this checkout is still on" not in deleted


@pytest.mark.slow
def test_linked_worktree_rollup_retry_clears_main_copies(tmp_path, monkeypatch, capsys) -> None:
    """A rollup retry that lands removes the main copies and does not print the checkout line."""
    import json

    from tests.support.review import commit_file, delegate_layout, git

    from specy_road.bundled_scripts import finish_task
    from specy_road.milestone_session import milestone_session_path, write_milestone_session

    repo, leaf, bare = delegate_layout(tmp_path, monkeypatch)
    chunk = repo / "roadmap" / "phases" / "M1.json"
    doc = json.loads(chunk.read_text(encoding="utf-8"))
    leaf_node = doc["nodes"][0]
    leaf_node["parent_id"] = "M1"
    parent = {
        "id": "M1", "node_key": "22222222-2222-5222-8222-222222222222",
        "codename": "roll", "title": "Roll", "type": "milestone",
        "parent_id": None, "sibling_order": 1, "status": "In Progress",
        "dependencies": [], "touch_zones": [], "goal": "Roll the leaves up.",
        "planning_dir": "planning/M1_roll_22222222-2222-5222-8222-222222222222.md",
        "milestone_execution": {
            "state": "active", "rollup_branch": "feature/rm-roll",
            "integration_branch": "dev", "remote": "origin",
        },
    }
    doc["nodes"] = [parent, leaf_node]
    commit_file(repo, "roadmap/phases/M1.json", json.dumps(doc), "parent milestone")
    commit_file(repo, parent["planning_dir"], "# M1 Roll\n\n## Intent\n\nRoll up.\n", "parent sheet")
    git(repo, "branch", "feature/rm-roll")
    git(repo, "push", "-q", "origin", "dev", "feature/rm-roll")
    git(leaf, "merge", "-q", "--no-edit", "dev")
    write_milestone_session(
        milestone_session_path(leaf / "work"),
        parent_node_id="M1", parent_codename="roll",
        integration_branch="dev", remote="origin",
    )
    git(repo, "checkout", "-q", "-b", "park")
    work = repo / "work"
    work.mkdir(exist_ok=True)
    brief, prompt = work / "brief-M1.1.md", work / "prompt-M1.1.md"
    brief.write_text("brief\n", encoding="utf-8")
    prompt.write_text("prompt\n", encoding="utf-8")
    (work / "notes.md").write_text("keep\n", encoding="utf-8")
    hook = bare / "hooks" / "pre-receive"
    hook.write_text(
        "#!/bin/sh\nwhile read old new ref; do\n"
        "  case $ref in refs/heads/feature/rm-roll) exit 1 ;; esac\ndone\nexit 0\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    with pytest.raises(SystemExit) as failed:
        finish_task.main(["--repo-root", str(leaf)])
    assert failed.value.code == 1
    assert brief.is_file() and prompt.is_file()
    hook.unlink()
    capsys.readouterr()
    git(leaf, "checkout", "-q", "feature/rm-thing")
    out = _finish(leaf, capsys)
    assert "landing it on feature/rm-roll" in out
    assert not brief.exists() and not prompt.exists()
    assert (work / "notes.md").read_text(encoding="utf-8") == "keep\n"
    assert "this checkout is still on" not in out
