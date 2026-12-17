"""M15.40: a failed merge landing reports last and undoes its bookkeeping commit.

finish-this-task runs in a sandbox with a bare ``origin`` and a passing land
check, stdout and stderr merged into one pipe (as ``finish-this-task 2>&1 | tee``).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

from specy_road.finish_bookkeeping_undo import (
    BookkeepingSnapshot,
    snapshot_bookkeeping,
    undo_bookkeeping,
)
import specy_road.bundled_scripts.finish_task as ft
import specy_road.finish_modes as fm
from specy_road.checks_config import check_commands
from specy_road.finish_land_integration import run_land_checks
from specy_road.finish_modes import merge_landing_failed

from tests.helpers import REPO
from tests.support.cli import run_cli, run_in_process
from tests.support.review import commit_file, git
from tests.support.extracted.finish_merge_mode import merge_mode_finish_repo

BRANCH = "feature/rm-thing"
CHECK = "echo LAND-CHECK-OUTPUT; echo '3 passed'"
BRIEF = b"# brief M1.1\n\nbytes \xe2\x80\x94 kept\n"
SUMMARY = "# summary M1.1\n\nwhat changed\n"

def _raising_landing(repo, *, land_check_cmd, **_kw):
    """``land_on_integration`` replaced: runs the real land check (its output streams first), then raises."""
    cmds = check_commands(Path(repo), "land", cli=land_check_cmd)
    assert run_land_checks(Path(repo), cmds) is None
    raise OSError("simulated landing crash")


def _repo(tmp_path: Path, monkeypatch, *, brief_link: bool = False) -> tuple[Path, Path]:
    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "dev")   # the integration branch's config: a leaf's change to it is a steering file (M21.7)
    commit_file(
        repo, "roadmap/git-workflow.yaml",
        "version: 1\nintegration_branch: dev\nremote: origin\non_complete: merge\n"
        f"land_check_cmd: {CHECK!r}\n",
        "land check",
    )
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-edit", "dev")
    commit_file(repo, "work/implementation-summary-M1.1.md", SUMMARY, "summary")
    if brief_link:   # an ignored brief symlink to an untracked file in the repo: cleanup deletes the target
        commit_file(repo, ".gitignore", (repo / ".gitignore").read_text() + "work/brief-M1.1.md\n", "ignore")
        (repo / "notes").mkdir()
        (repo / "notes" / "brief.md").write_bytes(BRIEF)
        (repo / "work" / "brief-M1.1.md").symlink_to("../notes/brief.md")
    else:
        (repo / "work" / "brief-M1.1.md").write_bytes(BRIEF)
    return repo, bare


def _run(repo: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    """``specy-road <argv>`` in this process, stdout and stderr in one stream."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO)
    return run_in_process(
        ["specy-road", *argv, "--repo-root", str(repo)], cwd=repo, env=env, stderr_to_stdout=True
    )


def _assert_reported_last_and_undone(
    repo: Path, result, pre: str, reason: str, retry_args: list[str] | None = None,
) -> None:
    out = result.stdout
    assert result.returncode == 1, out
    lines = out.splitlines()
    check_at = max(i for i, line in enumerate(lines) if line.strip() == "3 passed")
    errors = [i for i, line in enumerate(lines) if line.startswith("error:")]
    assert errors and errors[-1] > check_at, out
    ours = [i for i in errors if lines[i].startswith("error: could not land merge to dev:")]
    assert len(ours) == 1 and ours[0] > check_at, out
    assert reason in lines[ours[0]], out   # the reason is on that one line (A1)
    after = [line for line in lines[ours[0] + 1:] if line.strip()]
    assert len(after) == 1 and after[0].startswith("--on-complete merge cannot fall back"), out
    advice = re.search(r"run `specy-road (finish-this-task[^`]*)` again", out)
    assert advice, out
    assert sorted(shlex.split(advice[1])) == sorted(["finish-this-task", *(retry_args or [])])
    assert "[ok] merged" not in out
    # The branch, its claim and the work files are as they were before finish.
    assert git(repo, "branch", "--show-current") == BRANCH
    assert git(repo, "rev-parse", BRANCH) == pre
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    reg = yaml.safe_load(git(repo, "show", f"{BRANCH}:roadmap/registry.yaml"))
    assert any(e.get("codename") == "thing" for e in reg["entries"])
    assert (repo / "work" / "brief-M1.1.md").read_bytes() == BRIEF   # through a symlink too
    assert (repo / "work" / "implementation-summary-M1.1.md").read_text() == SUMMARY
    assert not (repo / "work" / "done" / "implementation-summary-M1.1.md").exists()


def _rollback_holder(repo, tmp_path, failure):
    """Capture the linked holder and the feature's pre-existing generated and work files."""
    # A coordinator checkout may have locally rendered views that Git does not track.
    with (repo / ".git/info/exclude").open("a") as ignored:
        ignored.write("\n/roadmap.md\n/roadmap-context.md\n/dispatcher-notes\n")
    holder = tmp_path / "holder"
    git(repo, "worktree", "add", "-q", str(holder), "dev")
    (holder / "roadmap-context.md").write_bytes(b"dispatcher digest\r\n")
    (holder / "dispatcher-notes").write_bytes(b"local notes\n")
    (repo / "roadmap-context.md").write_bytes(b"feature digest before finish\r\n")
    review_copy = repo / "work/reviews/M1.1/implementation-summary-M1.1.md"
    review_copy.parent.mkdir(parents=True, exist_ok=True)
    review_copy.write_text("previous review copy\n")
    if failure == "merge-commit":
        git(repo, "rm", "--cached", "work/implementation-summary-M1.1.md")
        git(repo, "commit", "-qm", "keep the active summary local")
    local = git(holder, "rev-parse", "HEAD")
    before = {rel: _state(holder / rel) for rel in (
        "roadmap/registry.yaml", "roadmap/phases/M1.json", "roadmap.md",
        "roadmap-context.md", "dispatcher-notes",
    )}
    assert git(holder, "status", "--porcelain") == ""
    index = git(holder, "ls-files", "--stage")
    return holder, local, before, index, review_copy


@pytest.mark.slow
@pytest.mark.parametrize("failure", ["push", "check", "merge-commit"])
def test_push_rejected_by_remote_reports_last_and_undoes(
    tmp_path: Path, monkeypatch, failure: str,
) -> None:
    """The destination rolls back its fast-forward, resolved files and generated views on every failure."""
    repo, bare = _repo(tmp_path, monkeypatch)
    holder, local, before, index, review_copy = _rollback_holder(repo, tmp_path, failure)
    peer = tmp_path / "peer"
    git(tmp_path, "clone", "-q", "--branch", "dev", str(bare), str(peer))
    git(peer, "config", "user.email", "peer@example.invalid")
    git(peer, "config", "user.name", "Peer")
    remote = commit_file(peer, "peer.txt", "parallel work\n", "advance remote integration")
    git(peer, "push", "-q", "origin", "HEAD:refs/heads/dev")
    assert remote != local
    hook = bare / "hooks" / "update"
    hook.write_text(
        '#!/bin/sh\nif test "$1" = refs/heads/dev; then\n'
        "  echo 'fatal error in commit_refs' >&2\n  exit 1\nfi\n"
    )
    hook.chmod(0o755)
    pre = git(repo, "rev-parse", "HEAD")
    dev_before = git(bare, "rev-parse", "dev")
    feature_before = git(bare, "rev-parse", BRANCH)
    merge_hook = repo / ".git/hooks/pre-commit"
    if failure == "merge-commit":
        # Refuse the merge commit after finish resolves and stages the merged registry.
        merge_hook.write_text(
            "#!/bin/sh\ngit rev-parse -q --verify MERGE_HEAD >/dev/null || exit 0\n"
            "git show :roadmap/registry.yaml | grep -q 'codename: thing' && exit 0\n"
            "echo 'integration commit refused' >&2\nexit 1\n"
        )
        merge_hook.chmod(0o755)
    options = ["--land-check-cmd", f"{CHECK}; exit 1", "--no-milestone-rollup"] if failure == "check" else []
    result = _run(repo, ["finish-this-task", "--push", *options])
    if failure == "merge-commit":
        assert result.returncode == 1 and "integration commit refused" in result.stdout
        assert git(repo, "rev-parse", "HEAD") == pre
        assert (repo / "work/brief-M1.1.md").read_bytes() == BRIEF
        assert (repo / "work/implementation-summary-M1.1.md").read_text() == SUMMARY
        merge_hook.unlink()
    else:
        reason = "land check" if failure == "check" else "remote rejected"
        retry_args = ["--push", "--remote", "origin", *options]
        _assert_reported_last_and_undone(repo, result, pre, reason, retry_args)
    assert git(bare, "rev-parse", "dev") == dev_before
    assert git(bare, "rev-parse", BRANCH) == feature_before
    assert git(holder, "symbolic-ref", "--short", "HEAD") == "dev"
    assert git(holder, "rev-parse", "HEAD") == local
    assert git(holder, "ls-files", "--stage") == index
    assert git(holder, "ls-files", "-u") == git(holder, "status", "--porcelain") == ""
    assert subprocess.run(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], cwd=holder).returncode == 1
    assert {rel: _state(holder / rel) for rel in before} == before
    assert (repo / "roadmap-context.md").read_bytes() == b"feature digest before finish\r\n"
    assert review_copy.read_text() == "previous review copy\n"

    # Only accept a feature whose bookkeeping commit is already on remote dev.
    hook.write_text(
        f'#!/bin/sh\nif test "$1" = refs/heads/{BRANCH}; then\n'
        '  git merge-base --is-ancestor "$3" refs/heads/dev\nfi\n'
    )
    retried = _run(repo, ["finish-this-task", "--push"])
    assert retried.returncode == 0, retried.stdout
    assert git(bare, "rev-parse", BRANCH) == git(repo, "rev-parse", BRANCH)
    assert _node_status(bare, "dev") == "Complete"


@pytest.mark.slow
@pytest.mark.parametrize("peer_advances", [False, True])
def test_recover_feature_publication_after_integration_lands(
    tmp_path: Path, monkeypatch, peer_advances: bool,
) -> None:
    repo, bare = _repo(tmp_path, monkeypatch)
    publication = tmp_path / "publication.git"
    git(tmp_path, "clone", "-q", "--bare", str(bare), str(publication))
    git(repo, "remote", "add", "publication", str(publication))
    before = git(publication, "rev-parse", BRANCH)
    hook = publication / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    result = _run(repo, ["finish-this-task", "--push", "--remote", "publication"])
    assert result.returncode == 1, result.stdout
    assert "Traceback" not in result.stdout
    assert _node_status(bare, "dev") == "Complete"
    landed = git(bare, "rev-parse", "dev")
    feature = git(repo, "rev-parse", BRANCH)
    git(bare, "merge-base", "--is-ancestor", feature, landed)
    assert git(bare, "rev-parse", BRANCH) == git(publication, "rev-parse", BRANCH) == before
    error = next(line for line in result.stdout.splitlines() if line.startswith("error:"))
    assert "origin/dev" in error and landed in error
    assert f"publication/{BRANCH}" in error and before in error

    hook.unlink()
    if peer_advances:
        git(repo, "checkout", "-qb", "peer", before)
        commit_file(repo, "peer.txt", "peer work\n", "peer work")
        peer = git(repo, "rev-parse", "HEAD")
        git(repo, "push", "-q", "publication", f"HEAD:refs/heads/{BRANCH}")
        git(repo, "checkout", "-q", BRANCH)
    retry = re.search(r"`specy-road (finish-this-task [^`]*--push[^`]*)`", result.stdout)
    assert retry, result.stdout
    recovered = _run(repo, shlex.split(retry[1]))
    assert "Traceback" not in recovered.stdout
    if peer_advances:
        assert recovered.returncode != 0
        assert git(publication, "rev-parse", BRANCH) == peer
    else:
        assert recovered.returncode == 0, recovered.stdout
        assert git(publication, "rev-parse", BRANCH) == feature
    assert git(bare, "rev-parse", "dev") == landed


@pytest.mark.slow
def test_landing_exception_reports_last_and_undoes(tmp_path: Path, monkeypatch) -> None:
    """A4(b): land_on_integration raises OSError."""
    repo, _bare = _repo(tmp_path, monkeypatch)
    pre = git(repo, "rev-parse", "HEAD")
    monkeypatch.setattr(fm, "land_on_integration", _raising_landing)
    result = _run(repo, ["finish-this-task"])
    _assert_reported_last_and_undone(repo, result, pre, "OSError: simulated landing crash")


@pytest.mark.slow
def test_symlinked_brief_target_is_restored(tmp_path: Path, monkeypatch) -> None:
    """Review round 1: cleanup deletes a brief symlink's in-repo target, so the undo restores the target."""
    repo, bare = _repo(tmp_path, monkeypatch, brief_link=True)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    pre = git(repo, "rev-parse", "HEAD")
    result = _run(repo, ["finish-this-task"])
    _assert_reported_last_and_undone(repo, result, pre, "remote rejected")
    assert (repo / "work" / "brief-M1.1.md").is_symlink()
    assert (repo / "notes" / "brief.md").read_bytes() == BRIEF


def test_multiline_reason_is_one_error_line_and_kept_in_full(capsys) -> None:
    """A1: one outcome line; the full reason goes to stdout before it."""
    with pytest.raises(SystemExit):
        merge_landing_failed("dev", "first line\n  second line\n")
    out, err = capsys.readouterr()
    assert "  first line\n    second line" in out   # the full text, as git wrote it
    errors = [line for line in err.splitlines() if line.startswith("error:")]
    assert errors == ["error: could not land merge to dev: first line / second line"]


def _undo_repo(tmp_path: Path) -> tuple[Path, BookkeepingSnapshot]:
    """A branch with a snapshot taken, then a stand-in bookkeeping commit that changed f.txt and removed the brief."""
    repo = tmp_path / "u"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature/rm-x")
    git(repo, "config", "user.email", "t@e.com")
    git(repo, "config", "user.name", "T")
    commit_file(repo, "f.txt", "1\n", "base")
    (repo / "work").mkdir()
    (repo / "work" / "brief-X.md").write_bytes(BRIEF)
    snap = snapshot_bookkeeping(repo, branch="feature/rm-x", node_id="X", sess_path=None)
    assert snap is not None and snap.entries["work/brief-X.md"] == ("file", BRIEF)
    (repo / "work" / "brief-X.md").unlink()
    commit_file(repo, "f.txt", "2\n", "chore(rm-x): complete, deregister")
    return repo, snap


def test_reset_failure_keeps_untracked_files_and_names_the_reset(tmp_path: Path, capsys) -> None:
    """A2: the reset fails, so the commit is still on the branch; the brief is back regardless."""
    repo, snap = _undo_repo(tmp_path)
    (repo / "f.txt").write_text("3\n")   # a local change git reset --keep refuses to drop
    outcome = undo_bookkeeping(repo, snap)
    assert outcome.git_error and not outcome.unrestored
    assert (repo / "work" / "brief-X.md").read_bytes() == BRIEF
    with pytest.raises(SystemExit):
        merge_landing_failed("dev", "push failed", undo=outcome)
    err = capsys.readouterr().err
    assert "error: could not undo the bookkeeping commit: git reset --keep" in err
    assert "the commit is still on feature/rm-x; its untracked work files are back" in err
    assert f"run `git reset --keep {snap.pre_sha}`, then `specy-road finish-this-task`" in err


def test_restore_failure_after_reset_saves_a_copy(tmp_path: Path, capsys) -> None:
    """A2: the reset worked, so the message says so, and names the copy of the file it could not write."""
    repo, snap = _undo_repo(tmp_path)
    (repo / "work" / "brief-X.md").mkdir()   # writing the brief back now fails
    outcome = undo_bookkeeping(repo, snap)
    assert outcome.git_error is None and list(outcome.unrestored) == ["work/brief-X.md"]
    assert git(repo, "rev-parse", "HEAD") == snap.pre_sha
    saved = Path(outcome.unrestored["work/brief-X.md"].rsplit("saved at ", 1)[1])
    assert saved.read_bytes() == BRIEF
    with pytest.raises(SystemExit):
        merge_landing_failed("dev", "push failed", undo=outcome)
    err = capsys.readouterr().err
    assert f"undid the bookkeeping commit (feature/rm-x is back at {snap.pre_sha[:12]}" in err
    assert f"saved at {saved}" in err
    assert "still on" not in err
    assert "put each file named above back at its path, then run `specy-road finish-this-task`" in err




def _last_line(result) -> str:
    return [line for line in result.stdout.splitlines() if line.strip()][-1]


@pytest.mark.slow
@pytest.mark.parametrize("options", [
    [],
    ["--delete-branch"],
    ["--delete-branch", "--push", "--no-cleanup-work"],
    ["--delete-branch", "--land-check-cmd", CHECK],
])
def test_a_landed_finish_prints_its_outcome_last(tmp_path: Path, monkeypatch, options) -> None:
    """A landing still prints its outcome. With --delete-branch that line stays last; otherwise the checkout guidance is last."""
    repo, _bare = _repo(tmp_path, monkeypatch)
    result = _run(repo, ["finish-this-task", *options])
    assert result.returncode == 0, result.stdout
    outcome = f"[ok] merged {BRANCH} into dev and pushed to origin"
    if "--delete-branch" in options:
        assert _last_line(result) == outcome, result.stdout
        assert f"[ok] deleted local branch {BRANCH}" in result.stdout
    else:
        assert outcome in result.stdout
        assert _last_line(result) == (
            f"[ok] this checkout is still on {BRANCH} (landed into dev); next: git switch dev"
        ), result.stdout


@pytest.mark.slow
def test_a_retried_landing_prints_its_outcome_last(tmp_path: Path, monkeypatch) -> None:
    """A retry prints its outcome. With no --delete-branch the checkout guidance is last; with it the outcome stays last."""
    repo, bare = _repo(tmp_path, monkeypatch)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with monkeypatch.context() as mp:   # finish as a version before M15.40's undo ran it
        mp.setattr(ft, "merge_undo_snapshot", lambda *_a: None)
        assert _run(repo, ["finish-this-task"]).returncode == 1   # bookkeeping kept, as an older finish left it
    hook.unlink()
    landed = _run(repo, ["finish-this-task", "--on-complete", "merge"])
    assert landed.returncode == 0, landed.stdout
    assert f"[ok] merged {BRANCH} into dev and pushed to origin" in landed.stdout
    assert _last_line(landed) == (
        f"[ok] this checkout is still on {BRANCH} (landed into dev); next: git switch dev"
    ), landed.stdout
    again = _run(repo, ["finish-this-task", "--on-complete", "merge", "--delete-branch"])
    assert again.returncode == 0, again.stdout
    assert f"[ok] deleted local branch {BRANCH}" in again.stdout
    assert _last_line(again) == f"[ok] {BRANCH} is already merged into dev on origin", again.stdout


@pytest.mark.slow
def test_locally_modified_tracked_documents_come_back_as_they_were(tmp_path: Path, monkeypatch) -> None:
    """Review round 3: after a rejected push, tracked work documents carry their pre-finish bytes, not HEAD's."""
    repo, bare = _repo(tmp_path, monkeypatch)
    docs = ("work/brief-M1.1.md", "work/prompt-M1.1.md", "work/implementation-summary-M1.1.md")
    for rel in docs[:2]:
        commit_file(repo, rel, f"committed {rel}\n", f"track {rel}")
    local = {rel: f"local edit of {rel} — not committed\n".encode() for rel in docs}
    for rel, data in local.items():
        (repo / rel).write_bytes(data)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    pre = git(repo, "rev-parse", "HEAD")
    result = _run(repo, ["finish-this-task"])
    assert result.returncode == 1, result.stdout
    assert "[ok] undid the bookkeeping commit" in result.stdout, result.stdout
    assert git(repo, "rev-parse", BRANCH) == pre
    for rel, data in local.items():
        assert (repo / rel).read_bytes() == data, rel
    assert sorted(git(repo, "diff", "--name-only").splitlines()) == sorted(docs)   # modified, as before
    assert git(repo, "diff", "--cached", "--name-only") == ""
    assert not (repo / "work" / "done" / "implementation-summary-M1.1.md").exists()


def test_reset_failure_saves_modified_tracked_documents(tmp_path: Path, capsys) -> None:
    """The same class when the reset fails: a modified tracked document is saved and named, never lost."""
    repo = tmp_path / "t"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature/rm-x")
    git(repo, "config", "user.email", "t@e.com")
    git(repo, "config", "user.name", "T")
    commit_file(repo, "f.txt", "1\n", "base")
    commit_file(repo, "work/brief-X.md", "committed\n", "brief")
    (repo / "work" / "brief-X.md").write_bytes(BRIEF)   # modified, not committed
    snap = snapshot_bookkeeping(repo, branch="feature/rm-x", node_id="X", sess_path=None)
    assert snap is not None and snap.entries["work/prompt-X.md"] == ("absent", b"")
    git(repo, "rm", "-qf", "work/brief-X.md")
    commit_file(repo, "f.txt", "2\n", "chore(rm-x): complete, deregister")
    (repo / "f.txt").write_text("3\n")   # git reset --keep refuses
    outcome = undo_bookkeeping(repo, snap)
    assert outcome.git_error and list(outcome.unrestored) == ["work/brief-X.md"]
    saved = Path(outcome.unrestored["work/brief-X.md"].rsplit("saved at ", 1)[1])
    assert saved.read_bytes() == BRIEF
    with pytest.raises(SystemExit):
        merge_landing_failed("dev", "push failed", undo=outcome)
    err = capsys.readouterr().err
    assert f"saved at {saved}" in err
    assert f"run `git reset --keep {snap.pre_sha}`, put each saved file named above back at its path," in err


def _state(path: Path) -> tuple[str, str | bytes]:
    """What is at ``path``, without following a link."""
    if path.is_symlink():
        return ("link", os.readlink(path))
    return ("file", path.read_bytes()) if path.exists() else ("absent", b"")


_KINDS = {"file": (("file", b"committed A\n"), ("file", b"local B\n")),
          "link": (("link", "../tgt-a"), ("link", "../tgt-b"))}


def _put(path: Path, state: tuple[str, str | bytes]) -> None:
    if os.path.lexists(path):
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    if state[0] == "link":
        path.symlink_to(state[1])
    else:
        path.write_bytes(state[1])


def _checkout_hook(repo: Path, branch: str) -> None:
    """A post-checkout hook that fails after switching to the named branch."""
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(
        "#!/bin/sh\n"
        "ref=$(git symbolic-ref -q HEAD || true)\n"
        f"case $ref in refs/heads/{branch}) exit 1 ;; esac\n"
        "exit 0\n",
        encoding="utf-8",
    )
    hook.chmod(0o755)


def _set_land(repo: Path, land: str) -> None:
    """``land:`` on the integration branch, merged into the leaf: a leaf's own change to it is a steering file."""
    text = (repo / "roadmap" / "git-workflow.yaml").read_text(encoding="utf-8")
    if not text.endswith("\n"):
        text += "\n"
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "roadmap/git-workflow.yaml", f"{text}land: {land}\n", f"land: {land}")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", BRANCH)
    git(repo, "merge", "-q", "--no-edit", "dev")


def _clash(repo: Path) -> None:
    """A non-bookkeeping conflict, so the integration merge fails."""
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "src/clash.py", "dev = 1\n", "dev clash")
    git(repo, "checkout", "-q", BRANCH)
    commit_file(repo, "src/clash.py", "feature = 1\n", "feature clash")


def _separated(repo: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
    """``specy-road <argv>`` in this process, stdout and stderr apart."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO)
    return run_cli([*argv, "--repo-root", str(repo)], cwd=repo, env=env)


_CHECKOUT_WARNING = (
    "warning: landing succeeded, but checking out the feature branch failed; "
    f"run `git checkout {BRANCH}`"
)


def _node_status(repo: Path, ref: str) -> str:
    nodes = json.loads(git(repo, "show", f"{ref}:roadmap/phases/M1.json"))["nodes"]
    return next(n["status"] for n in nodes if n["id"] == "M1.1")


@pytest.mark.slow
@pytest.mark.parametrize("case", ["local", "push", "merge-fails", "integration-checkout-fails"])
def test_feature_checkout_failure_keeps_a_landed_finish(tmp_path: Path, monkeypatch, case: str) -> None:
    """A2: a post-checkout failure after a successful landing warns and keeps the bookkeeping.

    ``local`` and ``push`` exit 0: integration holds the completion, the feature
    branch keeps its bookkeeping commit, one stderr warning, no advice to run
    finish again. ``merge-fails``: the merge fails as well, so bookkeeping is undone.
    """
    repo, bare = _repo(tmp_path, monkeypatch)
    if case == "local":
        _set_land(repo, "local")
    if case == "merge-fails":
        _clash(repo)
    _checkout_hook(repo, "dev" if case == "integration-checkout-fails" else BRANCH)
    pre = git(repo, "rev-parse", "HEAD")
    remote_dev = git(bare, "rev-parse", "dev")
    result = _separated(repo, ["finish-this-task"])
    out = result.stdout + result.stderr
    if case == "integration-checkout-fails":
        assert result.returncode == 1 and "git checkout dev failed" in out
        assert git(repo, "symbolic-ref", "--short", "HEAD") == BRANCH
        assert git(repo, "rev-parse", "HEAD") == pre
        assert git(repo, "rev-parse", "dev") == git(bare, "rev-parse", "dev") == remote_dev
        return
    if case == "merge-fails":
        assert result.returncode == 1, out
        assert "src/clash.py" in out
        assert git(repo, "rev-parse", BRANCH) == pre
        assert "run `specy-road finish-this-task` again" in out
        reg = yaml.safe_load(git(repo, "show", f"{BRANCH}:roadmap/registry.yaml"))
        assert any(e.get("codename") == "thing" for e in reg["entries"])
        return
    assert result.returncode == 0, out
    checkout_lines = [ln for ln in result.stderr.splitlines() if f"git checkout {BRANCH}" in ln]
    assert checkout_lines == [_CHECKOUT_WARNING]
    assert "run `specy-road finish-this-task` again" not in out and "finish again" not in out
    assert git(repo, "rev-parse", BRANCH) != pre
    assert "complete, deregister" in git(repo, "log", "-1", "--format=%s", BRANCH)
    reg = yaml.safe_load(git(repo, "show", f"{BRANCH}:roadmap/registry.yaml"))
    assert not any(e.get("codename") == "thing" for e in reg.get("entries") or [])
    where = repo if case == "local" else bare
    assert _node_status(where, "dev") == "Complete"
    if case == "local":
        git(repo, "merge-base", "--is-ancestor", BRANCH, "dev")
        assert git(bare, "rev-parse", "dev") == remote_dev
        done = f"[ok] merged {BRANCH} into local dev (land: local); nothing pushed to origin"
    else:
        git(bare, "merge-base", "--is-ancestor", git(repo, "rev-parse", BRANCH), "dev")
        done = f"[ok] merged {BRANCH} into dev and pushed to origin"
    assert done in result.stdout
    # The hook fails after HEAD is already the feature branch, so the guidance is the final line.
    assert _last_line(result) == (
        f"[ok] this checkout is still on {BRANCH} (landed into dev); next: git switch dev"
    ), result.stdout


@pytest.mark.parametrize("tracked", [True, False], ids=["tracked", "untracked"])
@pytest.mark.parametrize("kind", ["file", "link"])
@pytest.mark.parametrize("changed", [True, False], ids=["changed", "unchanged"])
def test_undo_restores_the_exact_pre_finish_state(tmp_path: Path, tracked: bool, kind: str, changed: bool) -> None:
    """Review round 4: whatever the reset or a later write left at the path, the undo puts back the snapshot state.

    tracked: committed as A; ``changed`` edits it locally to B before finish
    (so the reset brings back A, which is wrong). untracked: B before finish;
    ``changed`` leaves A there after the bookkeeping commit. Links compare by target.
    """
    repo = tmp_path / "s"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "feature/rm-x")
    git(repo, "config", "user.email", "t@e.com")
    git(repo, "config", "user.name", "T")
    commit_file(repo, "f.txt", "1\n", "base")
    brief = repo / "work" / "brief-X.md"
    committed, local = _KINDS[kind]
    if tracked:
        _put(brief, committed)
        git(repo, "add", "work/brief-X.md")
        git(repo, "commit", "-qm", "track brief")
        if changed:
            _put(brief, local)
    else:
        _put(brief, local)
    before = _state(brief)
    snap = snapshot_bookkeeping(repo, branch="feature/rm-x", node_id="X", sess_path=None)
    assert snap is not None and snap.entries["work/brief-X.md"] == before
    if tracked:
        git(repo, "rm", "-qf", "work/brief-X.md")
    else:
        brief.unlink()
    commit_file(repo, "f.txt", "2\n", "chore(rm-x): complete, deregister")
    if not tracked and changed:
        _put(brief, committed)   # something else at the path when the undo runs
    outcome = undo_bookkeeping(repo, snap)
    assert outcome.git_error is None and not outcome.unrestored
    assert git(repo, "rev-parse", "HEAD") == snap.pre_sha
    assert _state(brief) == before
    assert _state(repo / "work" / "prompt-X.md") == ("absent", b"")


@pytest.mark.slow
def test_delete_branch_keeps_feature_on_separate_publication_remote(
    tmp_path: Path, monkeypatch,
) -> None:
    repo, origin = _repo(tmp_path, monkeypatch)
    publication = tmp_path / "publication.git"
    git(tmp_path, "clone", "--bare", str(origin), str(publication))
    git(repo, "remote", "add", "publication", str(publication))
    ref = f"refs/heads/{BRANCH}"
    assert git(origin, "rev-parse", ref) == git(publication, "rev-parse", ref)

    args = ["finish-this-task", "--push", "--remote", "publication", "--delete-branch"]
    result = _run(repo, args)

    assert result.returncode == 0, result.stdout
    assert git(origin, "for-each-ref", "--format=%(refname)", ref) == ""
    assert git(repo, "for-each-ref", "--format=%(refname)", ref) == ""
    assert git(publication, "rev-parse", ref) == git(origin, "rev-parse", "dev^2")


@pytest.mark.slow
@pytest.mark.parametrize("holder_layout", [False, True], ids=["switched", "holder"])
@pytest.mark.parametrize("failure", ["check", "push"])
def test_failed_landing_keeps_concurrent_tracked_edit(
    tmp_path: Path, monkeypatch, holder_layout: bool, failure: str,
) -> None:
    repo, bare = _repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "ordinary.txt", "original\n", "ordinary file")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", BRANCH)
    git(repo, "merge", "-q", "--no-edit", "dev")
    tree = repo
    if holder_layout:
        tree = tmp_path / "holder"
        git(repo, "worktree", "add", "-q", str(tree), "dev")
    local = git(repo, "rev-parse", "dev")
    remote = git(bare, "rev-parse", "dev")
    edited = b"person's edit\r\n"
    command = f"printf 'person\\047s edit\\r\\n' > {shlex.quote(str(tree / 'ordinary.txt'))}"
    if failure == "check":
        command += "; exit 1"
    else:
        hook = bare / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    result = _run(repo, ["finish-this-task", "--land-check-cmd", command])
    assert result.returncode == 1, result.stdout
    assert git(repo, "rev-parse", "dev") == local
    assert git(bare, "rev-parse", "dev") == remote
    assert (tree / "ordinary.txt").read_bytes() == edited
    if not holder_layout:
        assert git(repo, "branch", "--show-current") == BRANCH


@pytest.mark.slow
def test_failed_landing_reports_refused_reset_and_keeps_index(tmp_path: Path, monkeypatch) -> None:
    repo, bare = _repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "ordinary.txt", "original\n", "ordinary file")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", BRANCH)
    git(repo, "merge", "-q", "--no-edit", "dev")
    commit_file(repo, "ordinary.txt", "feature\n", "feature changes ordinary file")
    holder = tmp_path / "holder"
    git(repo, "worktree", "add", "-q", str(holder), "dev")
    local = git(holder, "rev-parse", "HEAD")
    remote = git(bare, "rev-parse", "dev")
    command = f"printf 'person edit\\n' > {shlex.quote(str(holder / 'ordinary.txt'))}; exit 1"
    result = _run(repo, ["finish-this-task", "--land-check-cmd", command])
    assert result.returncode == 1, result.stdout
    merge = git(holder, "rev-parse", "HEAD")
    assert merge != local
    assert git(holder, "rev-parse", "HEAD^1") == local
    assert git(bare, "rev-parse", "dev") == remote
    assert (holder / "ordinary.txt").read_bytes() == b"person edit\n"
    assert git(holder, "diff", "--cached") == ""
    assert "ordinary.txt" in result.stdout and local in result.stdout
    assert "merge commit" in result.stdout
    diagnostic = result.stdout.split("Resetting local", 1)[1].split("\n", 1)[0]
    assert "git reset" not in diagnostic and "git checkout" not in diagnostic
    assert "run `specy-road finish-this-task" in result.stdout
