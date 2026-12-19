"""Pre-release §2 findings: reviewer precondition, merge-landing retry, work/ file cleanup."""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.helpers import REPO
from tests.support.review import commit_file, delegate_layout, make_review_repo, git, review_text

from specy_road.bundled_scripts import finish_task
from specy_road.bundled_scripts.role_prompt import build_prompt
from specy_road.review_files import PACKET_NAME, reviews_dir
from tests.support.extracted.prerelease_s2 import ROSTER



def test_reviewer_precondition_ignores_bookkeeping_but_not_source_changes(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    (repo / "work").mkdir()
    tracked = repo / "work" / "README.md"
    tracked.write_text("# tracked work file\n")
    git(repo, "add", "work/README.md")
    git(repo, "commit", "-qm", "tracked work file")
    (repo / "work" / "brief-M1.1.md").write_text("# brief\n")                 # do-next-available-task
    (repo / "work" / "implementation-summary-M1.1.md").write_text("Did it.\n")  # the executor
    (repo / "work" / "prompt-M1.1.md").write_text("# coordinator prompt\n")
    (repo / "work" / "prompt-M1.1-reviewer-rev.md").write_text("# prompt\n")   # the coordinator's
    reviews_dir(repo, "M1.1").mkdir(parents=True)
    (reviews_dir(repo, "M1.1") / PACKET_NAME).write_text("# packet\n")
    text, _prof, err = build_prompt(repo, "M1.1", role="reviewer", model="rev")
    assert err is None
    check = re.search(r"or `(git status [^`]+)` lists changes you did not make", text).group(1)

    def dirty(where: Path) -> str:
        return subprocess.run(check, shell=True, cwd=where, capture_output=True, text=True, check=True).stdout

    assert dirty(repo) == ""
    tracked.write_text("# changed tracked work file\n")
    assert dirty(repo) == " M work/README.md\n"   # work/ is not wholly hidden
    tracked.write_text("# tracked work file\n")
    other_prompt = repo / "work" / "prompt-M1.2.md"
    other_prompt.write_text("# another leaf\n")
    assert dirty(repo) == "?? work/prompt-M1.2.md\n"   # only this leaf's prompts are bookkeeping
    other_prompt.unlink()
    (repo / "src" / "b.py").write_text("x = 1\n")
    assert dirty(repo) == "?? src/b.py\n"
    assert dirty(repo / "work") == "?? src/b.py\n"   # the same from a subdirectory (pathspecs are top-anchored)


def _finish(repo: Path, *args: str) -> int:
    with pytest.raises(SystemExit) as e:
        finish_task.main([*args, "--repo-root", str(repo)])
        raise SystemExit(0)
    return e.value.code or 0


@pytest.mark.slow
def test_rerunning_finish_retries_a_failed_merge_landing(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("PYTHONPATH", str(REPO))   # finish runs validate/export/digest as subprocesses
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "roadmap/git-workflow.yaml",
                "version: 1\nintegration_branch: dev\nremote: origin\non_complete: merge\n", "merge mode")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-edit", "dev")
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "fetch", "-q", "origin")
    git(repo, "remote", "set-head", "origin", "dev")   # as clone does; fetch does it only from git 2.48
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")   # the landing's push is refused
    hook.chmod(0o755)
    # A branch an earlier finish (before M15.40's undo) left on its bookkeeping commit.
    monkeypatch.setattr(finish_task, "merge_undo_snapshot", lambda *_a: None)
    assert _finish(repo) == 1
    err = capsys.readouterr().err
    assert "run `specy-road finish-this-task --on-complete merge` again" in err
    assert "--verdict pass" in err
    hook.unlink()
    finished = git(repo, "rev-parse", "HEAD")
    commit_file(repo, "src/late.py", "x = 2\n", "after review")   # never reviewed
    landed_before = git(bare, "rev-parse", "dev")
    assert _finish(repo) == 1
    err = capsys.readouterr().err
    assert "new commits need review" in err
    assert "--verdict pass" in err
    assert git(bare, "rev-parse", "dev") == landed_before   # nothing pushed
    git(repo, "reset", "-q", "--hard", finished)
    (repo / "src" / "amended.py").write_text("x = 3\n")   # amended into the finish commit itself
    git(repo, "add", "src/amended.py")
    git(repo, "commit", "-q", "--amend", "--no-edit")
    assert _finish(repo) == 1
    err = capsys.readouterr().err
    assert "new commits need review" in err
    assert "specy-road review status M1.1 --ref feature/rm-thing" in err
    git(repo, "reset", "-q", "--hard", finished)
    assert _finish(repo) == 0
    assert "[ok] merged feature/rm-thing into dev and pushed to origin" in capsys.readouterr().out
    git(bare, "merge-base", "--is-ancestor", git(repo, "rev-parse", "feature/rm-thing"), "dev")
    assert _finish(repo) == 0   # a further re-run lands nothing and says so
    assert "already merged into dev on origin; nothing to do" in capsys.readouterr().out


_BRANCH = "feature/rm-thing"
_CHECK = 'git rev-parse HEAD > "$LAND_RECEIPT" && test -e "$CHECK_PASSES"'
_MERGE = ["--on-complete", "merge", "--override-on-complete"]


def _status_at(repo, ref):
    doc = json.loads(git(repo, "show", f"{ref}:roadmap/phases/M1.json"))
    registry = yaml.safe_load(git(repo, "show", f"{ref}:roadmap/registry.yaml"))
    return doc["nodes"][0]["status"], [row["node_id"] for row in registry["entries"]]


def _reviewed_landing(tmp_path, monkeypatch, land):
    """Prepare a still-claimed, twice-stamped feature and a strict landing with a clean holder."""
    from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
    from specy_road.bundled_scripts import mark_implementation_reviewed
    from tests.support.cli import run_cli
    from tests.support.extracted.review_override import ROSTER as two_family_roster

    monkeypatch.delenv(ROLE_ENV, raising=False)
    holder, leaf, bare = delegate_layout(tmp_path, monkeypatch)
    roster = yaml.safe_load(two_family_roster)
    roster["policy"].update(reviewers_required=2, reviewers_distinct_families=True)
    commit_file(holder, "roadmap/orchestration.yaml", yaml.safe_dump(roster), "review policy")
    monkeypatch.setenv("LAND_RECEIPT", str(tmp_path / "receipt"))
    monkeypatch.setenv("CHECK_PASSES", str(tmp_path / "passes"))
    workflow = holder / "roadmap/git-workflow.yaml"
    settings = yaml.safe_load(workflow.read_text())
    settings.update(on_complete="auto", land=land, require_implementation_review_before_finish=True,
                    checks=[{"name": "tests", "when": "land", "run": _CHECK}])
    commit_file(holder, "roadmap/git-workflow.yaml", yaml.safe_dump(settings), "configure landing")
    git(holder, "push", "-q", "origin", "dev")
    git(leaf, "merge", "--no-edit", "dev")

    def cli(*args):
        return run_cli([*args, "--repo-root", str(leaf)], cwd=leaf)

    def record(model, verdict="approve"):
        candidate = git(leaf, "rev-parse", "HEAD")
        notes = tmp_path / f"{model}.md"
        notes.write_text(review_text(candidate, model=model, verdict=verdict,
                                     a1="fail" if verdict == "block" else "pass"))
        result = cli("review", "record", "M1.1", "--ref", _BRANCH, "--model", model,
                     "--verdict", verdict, "--file", str(notes))
        assert result.returncode == 0, result.stderr

    record("sol")
    record("opus")
    mark = ("mark-implementation-reviewed", "--yes", "--allow-missing-summary")
    with monkeypatch.context() as clock:
        clock.setattr(mark_implementation_reviewed, "utc_now_iso", lambda: "2026-01-01T00:00:00+00:00")
        result = cli(*mark)
    assert result.returncode == 0, result.stderr
    stamp = git(leaf, "rev-parse", "HEAD")
    workflow.write_text("# edits held by the coordinator\n")
    refused = cli("finish-this-task", *_MERGE)
    assert refused.returncode and "uncommitted changes" in refused.stderr
    assert workflow.read_text() == "# edits held by the coordinator\n"
    assert git(leaf, "rev-parse", "HEAD") == stamp
    git(holder, "restore", "--", "roadmap/git-workflow.yaml")
    result = cli(*mark)
    assert result.returncode == 0, result.stderr
    current = cli("review", "status", "M1.1", "--ref", _BRANCH, "--json")
    assert current.returncode == 0, current.stderr
    assert json.loads(current.stdout)["records"]["commit"] == git(leaf, "rev-parse", f"{stamp}^")
    return holder, leaf, bare, cli, record


@pytest.mark.parametrize("source_edit", [False, True])
def test_strict_finish_after_repeated_marks(tmp_path, monkeypatch, source_edit):
    """The existing evidence survives real stamps and becomes stale on the next source edit."""
    holder, leaf, _, cli, record = _reviewed_landing(tmp_path, monkeypatch, "local")
    (tmp_path / "passes").touch()
    if source_edit:
        tip = commit_file(leaf, "src/a.py", "print('updated')\n", "change reviewed source")
        result = cli("finish-this-task", *_MERGE)
        assert result.returncode and tip in result.stderr and "--ref" in result.stderr
        assert _status_at(holder, "dev") == ("In Progress", ["M1.1"])
        record("sol")
        record("opus")
    result = cli("finish-this-task", *_MERGE)
    assert result.returncode == 0, result.stderr
    assert _status_at(holder, "dev") == ("Complete", [])


@pytest.mark.slow
@pytest.mark.parametrize("land", ["local", "push"])
def test_land_reviewed_fix_after_auto_fallback(tmp_path, monkeypatch, land):
    """Only current independent evidence releases the descendant of an unlanded finish."""
    holder, leaf, bare, cli, record = _reviewed_landing(tmp_path, monkeypatch, land)
    initial = cli("finish-this-task")
    assert initial.returncode and "merge pending" in initial.stderr, initial.stderr
    assert _status_at(holder, "dev") == ("In Progress", ["M1.1"])
    assert _status_at(leaf, "HEAD") == ("Complete", [])
    finish = git(leaf, "rev-parse", "HEAD")
    dest = commit_file(holder, "dispatcher.txt", "new work\n", "advance destination")
    git(holder, "push", "-q", "origin", "dev")
    git(leaf, "merge", "--no-edit", "dev")
    candidate = commit_file(leaf, "src/test_a.py", "assert True\n", "fix failing test")

    original_status = git(leaf, "status", "--porcelain", "-uall")

    def refusal():
        result = cli("finish-this-task", *_MERGE)
        assert result.returncode and candidate in result.stderr, result.stderr
        assert git(leaf, "rev-parse", "HEAD") == candidate
        assert git(holder, "rev-parse", "HEAD") == git(bare, "rev-parse", "dev") == dest
        assert git(holder, "status", "--porcelain") == ""
        assert git(leaf, "status", "--porcelain", "-uall") == original_status
        return result.stderr

    assert "--ref" in refusal()
    record("sol")
    assert "--ref" in refusal()
    record("opus")
    candidate = commit_file(leaf, "src/test_a.py", "assert 2 > 1\n", "supersede reviewed test")
    assert "--ref" in refusal()
    record("sol")
    record("opus", "block")
    assert "block" in refusal()
    record("opus")
    message = refusal()
    assert _CHECK in message
    command = re.search(r"run `specy-road (finish-this-task[^`]*)` again", message)
    assert command, message
    (tmp_path / "passes").touch()
    # The printed retry never names the acknowledgement flag; the person adds it, as they would run it.
    assert "--override-on-complete" not in command[1]
    result = cli(*shlex.split(command[1]), "--override-on-complete")
    assert result.returncode == 0, result.stderr
    landed = git(holder, "rev-parse", "dev")
    assert (tmp_path / "receipt").read_text().strip() == landed
    assert git(holder, "rev-parse", "dev^2") == candidate
    assert git(bare, "rev-parse", "dev") == (landed if land == "push" else dest)
    assert _status_at(holder, "dev") == ("Complete", [])
    assert git(holder, "log", "--format=%H", "--fixed-strings",
               "--grep=chore(rm-thing): complete, deregister", "dev") == finish
    assert cli("finish-this-task", *_MERGE).returncode == 0
    assert git(holder, "rev-parse", "dev") == landed
    commit_file(leaf, "src/late.py", "x = 1\n", "work after successful publication")
    record("sol")
    record("opus")
    assert cli("finish-this-task", *_MERGE).returncode != 0
    assert git(holder, "rev-parse", "dev") == landed
    assert git(bare, "rev-parse", "dev") == (landed if land == "push" else dest)
