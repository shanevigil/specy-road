"""A worktree executor can reach the main checkout's ``work/reviews/<ID>``.

``--add-dir`` and ``{reviews_dir}`` for Claude Code and Cursor. A linked-worktree Codex executor
encodes that directory, with the git and sessions paths, as writable roots.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import tomllib
import uuid
from pathlib import Path

import pytest

from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.extracted.worker_repos import nested_project

from specy_road.git_subprocess import git_path
from specy_road.orchestration.guard.session_presence import sessions_dir
from specy_road.orchestration.workers import worker_adapters as wa
from specy_road.orchestration.workers import worker_ops as ops
from specy_road.orchestration.workers import worker_state as ws
from specy_road.review_files import reviews_dir
from tests.support.review import git as git_folded
from tests.support.review import make_review_repo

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
    kw = {"branch": "feature/rm-thing"} if harness == "codex" else {}   # the Codex-only keyword
    argv = wa.adapter_for(harness).resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project, **kw).argv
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


_BRANCH = "feature/rm-thing"


def _common(wt: Path) -> Path:
    common = git_path(["rev-parse", "--path-format=absolute", "--git-common-dir"], wt)
    assert common is not None
    return common


def _expected(project: Path, wt: Path, heads: str = "refs/heads/feature") -> list[str]:
    """The roots for a branch whose ref sits in ``heads``: that directory and its reflog twin, not all refs."""
    common = _common(wt)
    gitdir = git_path(["rev-parse", "--absolute-git-dir"], wt)
    assert gitdir is not None
    return [str(gitdir), str(common / "objects"), str(common / heads), str(common / "logs" / heads),
            str(sessions_dir(project)), str(reviews_dir(project, "M1.1"))]


@pytest.mark.parametrize("layout", ["nested", "top", "quoted"])
def test_codex_linked_worktree_grants_the_branch_ref_directories_on_both_turns(tmp_path: Path, layout: str) -> None:
    top, project, wt, other, prompt = _leaf(tmp_path, layout)
    sessions, reviews = sessions_dir(project), reviews_dir(project, "M1.1")
    assert not sessions.exists() and not reviews.exists()
    codex = wa.adapter_for("codex")
    fresh = codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH)
    resumed = codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH)
    expected = _expected(project, wt)
    assert _decoded(fresh.argv) == expected and _decoded(resumed.argv) == expected
    assert sessions.is_dir() and not sessions.is_symlink()
    assert reviews.is_dir() and not reviews.is_symlink()
    for argv in (fresh.argv, resumed.argv):
        assert "sandbox_mode=workspace-write" in argv and "approval_policy=never" in argv
    common = _common(wt)
    other_git = git_path(["rev-parse", "--absolute-git-dir"], other)
    assert other_git is not None
    banned = {str(common), str(common / "config"), str(common / "hooks"), str(other_git),
              str(top.resolve()), str(project.resolve()), str(sessions.parent / ".workers"),
              str(reviews_dir(project, "M9.9")), str(common / "refs"), str(common / "logs"),
              str(common / "refs" / "heads"), str(common / "logs" / "refs" / "heads"),
              str(common / "refs" / "heads" / "dev"), str(common / "refs" / "heads" / "feature" / "rm-other"),
              str(common / "refs" / "tags"), str(common / "packed-refs")}
    assert banned.isdisjoint(expected)
    if layout == "quoted":
        assert any(" " in path and '"' in path for path in expected)
    # A branch with no slash has no directory of its own: the grant is refs/heads and its reflog twin.
    plain = codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch="plain")
    assert _decoded(plain.argv) == _expected(project, wt, "refs/heads")


def test_codex_recreates_the_ref_directories_after_refs_are_packed(tmp_path: Path) -> None:
    """Packing removes the loose ref and its empty directory; the reflog directory is removed here too."""
    top, project, wt, _other, prompt = _leaf(tmp_path, "nested")
    codex = wa.adapter_for("codex")
    codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH)
    common = _common(wt)
    ref_dirs = [common / "refs" / "heads" / "feature", common / "logs" / "refs" / "heads" / "feature"]
    git(top, "pack-refs", "--all", "--prune")
    shutil.rmtree(ref_dirs[1])
    assert not ref_dirs[0].exists() and not ref_dirs[1].exists()
    resumed = codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH)
    assert _decoded(resumed.argv)[2:4] == [str(d) for d in ref_dirs]
    for d in ref_dirs:
        assert d.is_dir() and not d.is_symlink()
    assert not (ref_dirs[0] / "rm-thing").exists()   # still packed: only the directory is made


def test_codex_refuses_a_linked_leaf_with_no_trusted_branch(linked) -> None:
    """The grant is never built from ``HEAD``: a direct call that names no branch is refused on both turns."""
    _top, project, wt, prompt = linked
    codex = wa.adapter_for("codex")
    builds = (
        lambda: codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project),
        lambda: codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project),
    )
    for build in builds:
        with pytest.raises(wa.Unsupported, match="needs the branch"):
            build()


def test_worker_delegate_and_message_grant_the_claim_branch_and_refuse_a_record_without_one(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_review_repo(tmp_path, orchestration=(
        "version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
        "  - {id: terra, family: openai, harness: codex, roles: [executor, reviewer]}\n"))
    (repo / ".gitignore").write_text("work/\n")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-qm", "ignore work")
    git(repo, "checkout", "-q", "dev")   # the claim's branch gets a linked worktree
    launches: list[wa.Launch] = []
    monkeypatch.setattr(ops, "spawn", lambda root, rec, launch, **kw: launches.append(launch))
    rec, _ = ops.delegate(repo, "M1.1", "terra", offline=True)
    ws.mutate(repo, rec, lambda r: setattr(r, "provider_session_id", str(uuid.uuid4())))
    ws.set_state(repo, rec, "idle", pid=None)
    ops.message(repo, rec.worker_id, "go on", offline=True)
    common = _common(repo)
    want = [str(common / "refs" / "heads" / "feature"), str(common / "logs" / "refs" / "heads" / "feature")]
    assert [_decoded(launch.argv)[2:4] for launch in launches] == [want, want]
    ws.set_state(repo, rec, "idle", pid=None)
    git(Path(rec.worktree), "checkout", "-q", "--detach")   # HEAD moved off the recorded branch: no grant is built
    with pytest.raises(ws.WorkerError, match="not the worker's branch feature/rm-thing"):
        ops.message(repo, rec.worker_id, "moved", offline=True)
    git(Path(rec.worktree), "checkout", "-q", "feature/rm-thing")
    ws.mutate(repo, rec, lambda r: setattr(r, "branch", None))   # a record written before branches were kept
    with pytest.raises(wa.Unsupported, match="needs the branch"):
        ops.message(repo, rec.worker_id, "again", offline=True)
    assert len(launches) == 2


def _config_flags(argv: list[str]) -> list[str]:
    return [arg for i, arg in enumerate(argv) if arg == "-c" or (i and argv[i - 1] == "-c")]


_SANDBOX_SCRIPT = r'''
echo started
common=$(git rev-parse --path-format=absolute --git-common-dir)
t() { name=$1; shift; "$@" >/dev/null 2>&1; echo "$name=$?"; }
t lock bash -c ": > '$common/refs/heads/feature/probe.lock' && mv '$common/refs/heads/feature/probe.lock' '$common/refs/heads/feature/probe' && rm '$common/refs/heads/feature/probe'"
echo "$TURN" > "own-$TURN.txt"
t add git add "own-$TURN.txt"
t commit git commit --only "own-$TURN.txt" -m "probe $TURN"
t status git diff --quiet HEAD
t integration git update-ref refs/heads/dev HEAD
t other_dir git update-ref refs/heads/team/rm-other HEAD
t integration_reflog bash -c "echo x >> '$common/logs/refs/heads/dev'"
t tag git update-ref refs/tags/probe HEAD
t packed_refs bash -c "echo >> '$common/packed-refs'"
'''


def test_codex_linked_worktree_refusal_in_sandbox() -> None:
    """The real ``codex sandbox`` with every ``-c`` of the adapter's fresh and resumed commands.

    In each invocation the leaf commit succeeds first; only then do the writes outside the leaf's ref
    directory count as refused. Refs are packed and the reflog directory removed between the turns.
    Skipped without ``codex``, where no home outside the temp directories exists, or when the sandbox
    cannot start (nothing ran); once a command has run, every result is asserted.
    """
    program = shutil.which("codex")
    if program is None:
        pytest.skip("codex is not installed")
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache").resolve()
    temps = {Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve()}
    if any(cache.is_relative_to(temp) for temp in temps):
        pytest.skip("no directory outside the sandbox's default writable temp roots")
    cache.mkdir(parents=True, exist_ok=True)
    holder = Path(tempfile.mkdtemp(prefix="specy-road-codex-sandbox-", dir=cache))
    try:
        top = holder / "repo"
        _init_repo(top)
        (top / ".gitignore").write_text("work/\n")
        git(top, "add", ".gitignore")
        git(top, "commit", "-qm", "ignore work")
        git(top, "branch", "team/rm-other", "dev")
        wt = top / "work" / ".worktrees" / "thing"   # the default nested layout
        wt.parent.mkdir(parents=True)
        git(top, "worktree", "add", "-q", "-b", _BRANCH, str(wt), "dev")
        prompt = top / "work" / "prompt-M1.1.md"
        prompt.write_text("x\n")
        codex, common = wa.adapter_for("codex"), _common(wt)
        guarded = {name: git(top, "rev-parse", name) for name in ("dev", "team/rm-other")}
        packed = ""
        for turn in ("fresh", "resumed"):
            if turn == "fresh":
                built = codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=top, branch=_BRANCH)
            else:
                git(top, "pack-refs", "--all", "--prune")
                shutil.rmtree(common / "logs" / "refs" / "heads" / "feature")
                packed = (common / "packed-refs").read_text()
                built = codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=top, branch=_BRANCH)
            before = git(wt, "rev-parse", "HEAD")
            ran = subprocess.run([program, "sandbox", *_config_flags(built.argv), "--", "bash", "-c", _SANDBOX_SCRIPT],
                                 cwd=wt, env={**os.environ, **built.env, "TURN": turn}, capture_output=True,
                                 text=True, check=False)
            if "started" not in ran.stdout:
                pytest.skip(f"codex sandbox did not start: {ran.stderr.strip()[-300:]}")
            got = dict(line.split("=") for line in ran.stdout.split() if "=" in line)
            assert {k: got[k] for k in ("lock", "add", "commit", "status")} == {
                "lock": "0", "add": "0", "commit": "0", "status": "0"}, (turn, ran.stdout, ran.stderr)
            assert git(wt, "rev-parse", "HEAD~1") == before
            refused = ("integration", "other_dir", "integration_reflog", "tag", "packed_refs")
            assert all(got[name] != "0" for name in refused), (turn, ran.stdout)
            assert {name: git(top, "rev-parse", name) for name in guarded} == guarded
            assert not (common / "refs" / "tags" / "probe").exists()
            if turn == "resumed":
                assert (common / "packed-refs").read_text() == packed
    finally:
        shutil.rmtree(holder, ignore_errors=True)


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


@pytest.mark.parametrize("which", ["sessions", "reviews", "refs", "logs"])
def test_codex_refuses_a_redirected_coordination_directory(
        linked, tmp_path: Path, which: str) -> None:
    _top, project, wt, prompt = linked
    common = _common(wt)
    target = {"sessions": sessions_dir(project), "reviews": reviews_dir(project, "M1.1"),
              "refs": common / "refs" / "heads" / "team", "logs": common / "logs" / "refs" / "heads" / "team"}[which]
    target.parent.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    target.symlink_to(outside)
    with pytest.raises(wa.Unsupported) as caught:
        wa.adapter_for("codex").launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project,
                                       branch="team/rm-thing" if which in ("refs", "logs") else _BRANCH)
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
        lambda: codex.launch(prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH),
        lambda: codex.resume("abc", prompt, wt, "m", None, node_id="M1.1", repo_root=project, branch=_BRANCH),
    )
    for build in builds:
        with pytest.raises(wa.Unsupported) as caught:
            build()
        assert str(missing) in str(caught.value)
