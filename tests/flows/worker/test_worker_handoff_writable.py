"""A worktree executor can reach the main checkout's ``work/reviews/<ID>``.

``--add-dir`` and ``{reviews_dir}`` for Claude Code and Cursor. A linked-worktree Codex executor
encodes that directory, with the git and sessions paths, as writable roots.
"""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path

import pytest

from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.extracted.worker_repos import nested_project

from specy_road.git_subprocess import git_path
from specy_road.orchestration.guard.session_presence import sessions_dir
from specy_road.orchestration.workers import worker_adapters as wa
from specy_road.review_files import reviews_dir
from tests.support.review import git as git_folded

_ROOTS = "sandbox_workspace_write.writable_roots="


@pytest.fixture
def linked(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """``(git root, project root, linked worktree, prompt file)``."""
    top, project = nested_project(tmp_path)
    git(top, "checkout", "-q", "dev")
    wt = tmp_path / "wt"
    git(top, "worktree", "add", "-q", str(wt), "feature/rm-thing")
    prompt = project / "work" / "prompt-M1.1-executor-x.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("x\n")
    return top, project, wt, prompt


def _added(argv: list[str]) -> str | None:
    return argv[argv.index("--add-dir") + 1] if "--add-dir" in argv else None


@pytest.mark.parametrize("harness", ["cursor"])   # claude: test_worker_m310; codex: roots below
def test_default_launch_adds_the_handoff_dir_only_in_a_linked_worktree(linked, harness: str) -> None:
    top, project, wt, prompt = linked
    a = wa.adapter_for(harness)
    assert _added(a.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project).argv) == str(
        reviews_dir(project, "M1.1"))
    assert _added(a.launch(prompt, top, "m", None, node_id="M1.1", repo_root=project).argv) is None


@pytest.mark.parametrize("harness, expected", [("claude-code", True), ("cursor", True), ("codex", False)])
def test_default_resume_adds_the_handoff_dir_where_the_harness_documents_it(linked, harness: str, expected: bool) -> None:
    _top, project, wt, prompt = linked
    argv = wa.adapter_for(harness).resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project).argv
    assert _added(argv) == (str(reviews_dir(project, "M1.1")) if expected else None)


def test_claude_add_dir_does_not_swallow_the_stdin_instruction(linked) -> None:
    """``--add-dir`` takes several values in Claude Code: an option must follow it, not the instruction."""
    _top, project, wt, prompt = linked
    a = wa.adapter_for("claude-code")
    for argv in (a.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project).argv,
                 a.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project).argv):
        assert argv[argv.index("--add-dir") + 2].startswith("--")
        assert argv[-1] == wa.STDIN_INSTRUCTION


@pytest.mark.parametrize("harness", ["claude-code", "codex", "cursor", "generic"])
@pytest.mark.parametrize("word", ["{reviews_dir}", '"{reviews_dir}"', "'{reviews_dir}'"])
def test_custom_cli_receives_the_handoff_dir_as_one_argument(linked, harness: str, word: str) -> None:
    _top, project, wt, prompt = linked
    cli = f"printf '%s\\n' --add-dir {word} {{prompt}}"
    launch = wa.adapter_for(harness).launch(prompt, wt, "m", cli, node_id="M1.1", repo_root=project)
    assert not any(a.startswith(_ROOTS) for a in launch.argv)
    out = subprocess.run(launch.argv, capture_output=True, text=True, check=True).stdout.splitlines()
    assert out == ["--add-dir", str(reviews_dir(project, "M1.1")), str(prompt)]


def test_custom_cli_resume_receives_the_handoff_dir(linked) -> None:
    _top, project, wt, prompt = linked
    cli = "printf '%s\\n' {session_flag} --add-dir {reviews_dir} {prompt}"
    launch = wa.adapter_for("claude-code").resume("abc", prompt, wt, "m", cli, node_id="M1.1", repo_root=project)
    out = subprocess.run(launch.argv, capture_output=True, text=True, check=True).stdout.splitlines()
    assert out == ["--resume", "abc", "--add-dir", str(reviews_dir(project, "M1.1")), str(prompt)]


@pytest.mark.parametrize("cli, node_id", [
    ("run --add-dir={reviews_dir} {prompt}", "M1.1"),   # part of a larger word: its quoting would land inside it
    ("run --add-dir {reviews_dir} {prompt}", None),     # no leaf to resolve the directory for
])
def test_custom_cli_reviews_dir_is_refused_when_it_cannot_be_substituted(linked, cli: str, node_id: str | None) -> None:
    _top, project, wt, prompt = linked
    with pytest.raises(wa.Unsupported, match=r"\{reviews_dir\}"):
        wa.adapter_for("codex").launch(prompt, wt, "m", cli, node_id=node_id, repo_root=project)







# Worker hand-off, reconcile reporting, sync/list messages, and the merge finish notice.

def test_claude_passes_add_dir_only_in_a_linked_worktree(tmp_path: Path) -> None:
    top, project = nested_project(tmp_path)
    git_folded(top, "checkout", "-q", "dev")
    wt = tmp_path / "wt"
    git_folded(top, "worktree", "add", "-q", str(wt), "feature/rm-thing")
    prompt = project / "work" / "prompt-M1.1-executor-opus.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("x\n")
    handoff = reviews_dir(project, "M1.1")
    linked = wa.adapter_for("claude-code").launch(
        prompt, wt, "m", None, node_id="M1.1", repo_root=project,
    )
    assert "--add-dir" in linked.argv
    assert str(handoff) == linked.argv[linked.argv.index("--add-dir") + 1]
    main = wa.adapter_for("claude-code").launch(
        prompt, top, "m", None, node_id="M1.1", repo_root=project,
    )
    assert "--add-dir" not in main.argv


def _decoded(argv: list[str]) -> list[str]:
    index, = (i for i, arg in enumerate(argv) if arg.startswith(_ROOTS))
    assert index > 0 and argv[index - 1] == "-c"
    assert "--add-dir" not in argv
    return tomllib.loads(argv[index])["sandbox_workspace_write"]["writable_roots"]


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "dev")
    git(path, "config", "user.email", "t@e.com")
    git(path, "config", "user.name", "T")
    (path / "f.txt").write_text("x\n")
    git(path, "add", "f.txt")
    git(path, "commit", "-qm", "init")


def _leaf(tmp_path: Path, layout: str) -> tuple[Path, Path, Path, Path, Path]:
    """``(main, project, worktree, other worktree, prompt)`` for one layout."""
    if layout == "nested":
        top, project = nested_project(tmp_path)
        git(top, "checkout", "-q", "dev")
        holder = tmp_path
    else:
        holder = tmp_path / 'a b"c' if layout == "quoted" else tmp_path
        top = project = holder / "repo"
        _init_repo(top)
    wt, other = holder / "wt", holder / "other"
    if layout == "nested":
        git(top, "worktree", "add", "-q", str(wt), "feature/rm-thing")
        git(top, "worktree", "add", "-q", "-b", "feature/rm-other", str(other), "dev")
    else:
        git(top, "worktree", "add", "-q", "-b", "feature/rm-thing", str(wt), "dev")
        git(top, "worktree", "add", "-q", "-b", "feature/rm-other", str(other), "dev")
    prompt = project / "work" / "prompt-M1.1.md"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text("x\n")
    return top, project, wt, other, prompt


def _expected(project: Path, wt: Path) -> list[str]:
    common = git_path(["rev-parse", "--path-format=absolute", "--git-common-dir"], wt)
    gitdir = git_path(["rev-parse", "--absolute-git-dir"], wt)
    assert common is not None and gitdir is not None
    return [str(gitdir), str(common / "objects"), str(common / "refs"), str(common / "logs"),
            str(sessions_dir(project)), str(reviews_dir(project, "M1.1"))]


@pytest.mark.parametrize("layout", ["nested", "top", "quoted"])
def test_codex_linked_worktree_grants_six_roots_on_both_turns(tmp_path: Path, layout: str) -> None:
    top, project, wt, other, prompt = _leaf(tmp_path, layout)
    sessions, reviews = sessions_dir(project), reviews_dir(project, "M1.1")
    assert not sessions.exists() and not reviews.exists()
    codex = wa.adapter_for("codex")
    fresh = codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project)
    resumed = codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project)
    expected = _expected(project, wt)
    assert _decoded(fresh.argv) == expected and _decoded(resumed.argv) == expected
    assert sessions.is_dir() and not sessions.is_symlink()
    assert reviews.is_dir() and not reviews.is_symlink()
    for argv in (fresh.argv, resumed.argv):
        assert "sandbox_mode=workspace-write" in argv and "approval_policy=never" in argv
    common = git_path(["rev-parse", "--path-format=absolute", "--git-common-dir"], wt)
    other_git = git_path(["rev-parse", "--absolute-git-dir"], other)
    assert common is not None and other_git is not None
    banned = {str(common), str(common / "config"), str(common / "hooks"), str(other_git),
              str(top.resolve()), str(project.resolve()), str(sessions.parent / ".workers"),
              str(reviews_dir(project, "M9.9"))}
    assert banned.isdisjoint(expected)
    if layout == "quoted":
        assert any(" " in path and '"' in path for path in expected)


def test_codex_skips_the_grant_without_a_linked_leaf(linked) -> None:
    top, project, wt, prompt = linked
    codex = wa.adapter_for("codex")
    turns = (
        codex.launch(prompt, top, "m", None, node_id="M1.1", repo_root=project),
        codex.launch(prompt, wt, "m", None, repo_root=project),
        codex.launch(prompt, wt, "m", None, node_id="M1.1"),
        codex.resume("abc", prompt, top, "m", None, node_id="M1.1", repo_root=project),
    )
    for launch in turns:
        assert not any(a.startswith(_ROOTS) for a in launch.argv)
    assert "sandbox_mode=workspace-write" in turns[0].argv
    assert "approval_policy=never" in turns[0].argv


def test_codex_reviewer_stays_read_only(tmp_path: Path) -> None:
    prompt = tmp_path / "p.md"
    prompt.write_text("x\n")
    codex = wa.adapter_for("codex")
    reviews = tmp_path / "reviews"
    fresh = codex.reviewer_launch(prompt, "m", reviews)
    resumed = codex.reviewer_launch(prompt, "m", reviews, session=("tid", True))
    for launch in (fresh, resumed):
        assert "sandbox_mode=read-only" in launch.argv
        assert "sandbox_mode=workspace-write" not in launch.argv
        assert not any(a.startswith(_ROOTS) for a in launch.argv)


@pytest.mark.parametrize("which", ["sessions", "reviews"])
def test_codex_refuses_a_redirected_coordination_directory(
        linked, tmp_path: Path, which: str) -> None:
    _top, project, wt, prompt = linked
    target = sessions_dir(project) if which == "sessions" else reviews_dir(project, "M1.1")
    target.parent.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    target.symlink_to(outside)
    with pytest.raises(wa.Unsupported) as caught:
        wa.adapter_for("codex").launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project)
    assert "symlink" in str(caught.value) and str(target) in str(caught.value)
    assert list(outside.iterdir()) == []


def test_codex_refuses_when_a_linked_git_dir_cannot_be_resolved(tmp_path: Path) -> None:
    wt = tmp_path / "wt"
    wt.mkdir()
    missing = tmp_path / "no" / "such" / "worktrees" / "leaf"
    (wt / ".git").write_text(f"gitdir: {missing}\n")
    project = tmp_path / "proj"
    project.mkdir()
    prompt = project / "p.md"
    prompt.write_text("x\n")
    codex = wa.adapter_for("codex")
    builds = (
        lambda: codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project),
        lambda: codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project),
    )
    for build in builds:
        with pytest.raises(wa.Unsupported) as caught:
            build()
        assert str(missing) in str(caught.value)
