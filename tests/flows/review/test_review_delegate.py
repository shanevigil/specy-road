"""``specy-road review delegate``: a rostered reviewer run on a fake claude-code harness (M11.7).

The fake (tests/review_delegate_helpers.py) answers as a launched reviewer does since M8.3: a final JSON object
specy-road files as the record.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

from tests.helpers import script_subprocess_env
from tests.review_delegate_helpers import (CAPACITY, delegate_repo, delegate_roster, fake_calls, fake_prompts, launches,
                                           set_steps, verdict_step)
from tests.support.review import NODE, commit_file, make_review_repo, review_output, git
from tests.support.cli import run_cli, run_main, run_module

from specy_road.bundled_scripts import review_cli, role_prompt
from specy_road.bundled_scripts.review_packet import build_packet
from specy_road.orchestration import role_prompt_cli
from specy_road.review_delegate import DelegateError, capacity_error, delegate, load_run
from specy_road.review_gate import evaluate_gate
from specy_road.review_model_check import MISMATCH_REASON
from specy_road.review_record_write import review_run_lock
from specy_road.reviewer_run_failure import save_run, run_path, turn_capacity_error
from specy_road.review_files import reviews_dir
from specy_road import review_files as rf
from specy_road.orchestration.workers.worker_adapters import ClaudeCode
from tests.support.same.run_651387813ee4 import run as run_fn
from tests.support.review import review_text
from specy_road.review_files import PACKET_NAME, review_path
from tests.support.same.run_651387813ee4 import run



PERSON = "A person can decide it in their own terminal: specy-road approve-implementation M1.1"


def _delegate(repo: Path, *extra: str) -> int:
    return run_fn("review", "delegate", "M1.1", "--model", "opus", "--backoff", "0", *extra, "--repo-root", str(repo))


def _status(repo: Path, capsys) -> dict:
    capsys.readouterr()
    run_fn("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    return json.loads(capsys.readouterr().out)["nodes"][0]


@pytest.mark.parametrize("verdict", ["pass", "approve"])
def test_success_builds_the_prompt_launches_and_records_the_session(
        tmp_path: Path, capsys, monkeypatch, verdict: str) -> None:
    roster = delegate_roster("{fake} {prompt} {session_flag}").replace(
        "harness: claude-code,", 'harness: claude-code, preflight: "env > PREFLIGHT-ENV",')
    repo, spec = delegate_repo(tmp_path, roster)
    set_steps(repo, spec, verdict_step(repo, verdict))
    monkeypatch.setenv("SPECY_ROAD_ORCHESTRATION_ROLE", "other")
    assert _delegate(repo, "--json") == 0
    assert "SPECY_ROAD_ORCHESTRATION_ROLE=reviewer" in (repo / "PREFLIGHT-ENV").read_text().splitlines()
    captured = capsys.readouterr()
    notices = [line for line in captured.err.splitlines() if "verdict 'approve' is deprecated" in line]
    assert len(notices) == int(verdict == "approve")
    run = json.loads(captured.out)
    assert run["state"] == "complete" and run["harness"] == "claude-code" and run["reason"] is None
    assert run["commit"] == git(repo, "rev-parse", "HEAD") and len(run["attempts"]) == 1
    call = launches(fake_calls(spec), "--session-id")[-1]          # the fresh launch, by its argv
    assert call[1] == "--session-id" and run["session_id"] == call[2]   # chosen up front, reported back
    prompt = Path(call[0]).read_text()
    assert "## Your role: reviewer" in prompt and "# Review packet" in prompt
    assert load_run(repo, "M1.1", "opus")["session_id"] == call[2]
    assert Path(run["log"]).is_file()
    st = _status(repo, capsys)
    assert st["review_runs"][0]["state"] == "complete" and st["review_runs"][0]["current"]


@pytest.fixture
def linked_delegate(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A coordinator on dev and a reviewer in a linked leaf, configured for local landing."""
    roster = delegate_roster("{fake} {prompt} {session_flag}").replace(
        "version: 1", "version: 1\npolicy: {reviewers_required: 1}")
    main, spec = delegate_repo(tmp_path, roster)
    git(main, "switch", "dev")
    workflow = main / "roadmap/git-workflow.yaml"
    commit_file(main, "roadmap/git-workflow.yaml", workflow.read_text() + "on_complete: merge\nland: local\n",
                "land locally")
    commit_file(main, ".gitignore", "app/\nwork/\n.specyrd/cache/\n", "ignore personal repositories and work")
    leaf = tmp_path / "leaf"
    git(main, "worktree", "add", "-q", str(leaf), "feature/rm-thing")
    git(leaf, "merge", "--no-edit", "dev")
    (leaf / "work").mkdir(exist_ok=True)
    (leaf / "work/implementation-summary-M1.1.md").write_text("Updated src/a.py.\n")
    git(main, "clone", "-q", ".", "app")
    return main, leaf, spec


def _review_status(checkout: Path, *extra: str) -> dict:
    result = run_cli(["review", "status", "M1.1", "--json", *extra], cwd=checkout)
    return json.loads(result.stdout)["nodes"][0]


def _mark_delegated(main: Path, leaf: Path, reviewed: str) -> None:
    for checkout in (main, leaf):
        node = _review_status(checkout)
        assert node["policy_met"] and node["commit"] == reviewed, node
    marked = run_cli(["mark-implementation-reviewed", "--yes"], cwd=leaf)
    assert marked.returncode == 0, marked.stderr + marked.stdout
    assert _review_status(main)["commit"] == reviewed


@pytest.mark.parametrize("missing", [False, True])
def test_delegate_binds_the_leaf_copy_of_a_covered_repository(linked_delegate, missing: bool) -> None:
    main, leaf, spec = linked_delegate
    chunk = "roadmap/phases/M1.json"
    nodes = json.loads((leaf / chunk).read_text())
    nodes["nodes"][0]["touch_zones"].append("app/src.py")
    commit_file(leaf, chunk, json.dumps(nodes), "add app to the reviewed node")
    reviewed = commit_file(leaf, "src/a.py", "print('reviewed')\n", "implement the claimed change")
    app_head = git(main / "app", "rev-parse", "HEAD")
    if not missing:
        git(leaf, "clone", "-q", str(main / "app"), "app")
        git(main / "app", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit",
            "--allow-empty", "-qm", "main-only change")
    set_steps(main, spec, verdict_step(leaf))
    rc = _delegate(main, "--worktree", str(leaf))
    if missing:
        assert rc == 1
        assert "app" in load_run(main, "M1.1", "opus")["reason"]
        assert not review_path(main, "M1.1", "opus").exists()
        return
    assert rc == 0
    record = rf.load_review(review_path(main, "M1.1", "opus"))
    assert record.data["sibling_heads"] == {"app": app_head}
    (main / "app" / "personal-notes").write_text("local changes\n")
    _mark_delegated(main, leaf, reviewed)
    git(main, "worktree", "remove", "--force", str(leaf))
    removed = _review_status(main, "--ref", reviewed)
    assert not removed["policy_met"] and "app" in removed["policy"] and "re-review" in removed["policy"]
    git(main, "worktree", "add", "-b", "replacement", str(leaf), reviewed)
    git(leaf, "clone", "-q", str(main / "app"), "app")
    git(leaf / "app", "checkout", "-q", "--detach", app_head)
    assert git(leaf / "app", "status", "--porcelain") == ""
    for checkout in (main, leaf):
        reused = _review_status(checkout, "--ref", reviewed)
        assert not reused["policy_met"]
        assert "app" in reused["policy"] and "branch" in reused["policy"] and "re-review" in reused["policy"]


def test_delegate_lands_with_a_dirty_personal_clone_in_main(linked_delegate) -> None:
    main, leaf, spec = linked_delegate
    reviewed = commit_file(leaf, "src/a.py", "print('reviewed')\n", "implement the claimed change")
    (main / "app/personal-notes").write_text("keep me\n")
    set_steps(main, spec, verdict_step(leaf))
    assert _delegate(main, "--worktree", str(leaf)) == 0
    _mark_delegated(main, leaf, reviewed)
    finished = run_cli(["finish-this-task"], cwd=leaf, env=script_subprocess_env())
    assert finished.returncode == 0, finished.stderr + finished.stdout
    assert git(main, "merge-base", "--is-ancestor", reviewed, "dev") == ""
    assert json.loads((main / "roadmap/phases/M1.json").read_text())["nodes"][0]["status"] == "Complete"
    assert yaml.safe_load((main / "roadmap/registry.yaml").read_text())["entries"] == []
    assert (main / "app/personal-notes").read_text() == "keep me\n"
    if leaf.exists():
        git(main, "worktree", "remove", "--force", str(leaf))
    assert _review_status(main, "--ref", reviewed)["policy_met"]
    (main / "app").rename(main / "renamed")
    assert _review_status(main, "--ref", reviewed)["policy_met"]
    (main / "renamed").rename(main.parent / "personal")
    assert _review_status(main, "--ref", reviewed)["policy_met"]
    git(main, "clone", "-q", str(main.parent / "personal"), "app")
    assert _review_status(main, "--ref", reviewed)["policy_met"]


def test_a_capacity_error_is_retried_with_backoff_and_resumes_the_session(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"error": CAPACITY, "exit": 1}, {"error": CAPACITY, "exit": 1}, verdict_step(repo))
    waits: list[float] = []
    run = delegate(repo, "M1.1", "opus", retries=3, backoff=2.0, sleep=waits.append)
    assert run["state"] == "complete"
    assert [a["capacity"] for a in run["attempts"]] == [True, True, False]
    assert waits == [2.0, 4.0]                              # doubling, between attempts only
    sid, resumed = run["session_id"], launches(fake_calls(spec), "--resume")   # selected by argv, never counted
    assert any(c[c.index("--session-id") + 1] == sid for c in launches(fake_calls(spec), "--session-id"))
    assert resumed and all(c[c.index("--resume") + 1] == sid for c in resumed)   # each retry resumes that session
    assert all("Continue the review" in Path(c[0]).read_text() for c in resumed)


def test_a_retry_never_files_an_earlier_attempts_answer(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    # the first attempt says a valid verdict, then fails on capacity; only the last attempt's output is read
    first = {"say": json.dumps(verdict_step(repo)["answer"]), "error": CAPACITY, "exit": 1}
    set_steps(repo, spec, first, {"raw": "not a verdict"})
    run = delegate(repo, "M1.1", "opus", retries=1, backoff=0, sleep=lambda _s: None)
    assert [a["capacity"] for a in run["attempts"]] == [True, False, False] and run["outcome"] == "rerun"
    assert [a.get("repair", False) for a in run["attempts"]] == [False, False, True]   # M21.42: one repair launch
    assert run["refusal_kind"] == "parse" and run["refusal"] in fake_prompts(spec)[-1]
    assert not (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").exists()


@pytest.mark.slow
def test_one_leafs_reviewer_runs_take_turns(tmp_path: Path) -> None:
    """Moved from tests/flows/review/test_review_record_write.py (file limit): a refused launch writes none of the run's files."""
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, verdict_step(repo))
    reviews = reviews_dir(repo, "M1.1")
    with review_run_lock(reviews), pytest.raises(DelegateError, match="another reviewer run of M1.1 is in progress"):
        delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["state"] == "complete"
    (reviews / "OUTPUT-opus.json").write_text("the active turn's answer")
    files = sorted(p for p in (repo / "work").rglob("*") if p.is_file())
    kept = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in files}   # prompts, run record, answer, schema, record
    with review_run_lock(reviews):   # as the active run holds it
        with pytest.raises(DelegateError, match="in progress"):
            delegate(repo, "M1.1", "opus", sleep=lambda s: None)
        assert run_main(role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "--channel", "cli", "--run",
                        "--repo-root", str(repo)) == 1
    assert sorted(p for p in (repo / "work").rglob("*") if p.is_file()) == files
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in files} == kept


def test_capacity_retries_are_bounded_and_end_incomplete(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"error": CAPACITY, "exit": 1})
    assert _delegate(repo, "--retries", "2") == 1
    run = load_run(repo, "M1.1", "opus")
    assert [a["capacity"] for a in run["attempts"]] == [True, True, True]
    assert run["state"] == "incomplete" and "capacity error after 3 attempt(s)" in run["reason"]
    assert "incomplete" in capsys.readouterr().out


@pytest.mark.slow
def test_a_run_that_writes_no_record_is_incomplete_and_never_shows_the_old_verdict(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, verdict_step(repo, "block"))
    capsys.readouterr()
    assert _delegate(repo) == 0
    err = capsys.readouterr().err   # an agent's log: the person's command, never the prompt's confirm wording
    assert f"The review gate is not met. {PERSON}" in err and "Confirm with" not in err
    assert _status(repo, capsys)["state"] == "blocked"
    commit_file(repo, "src/a.py", "print('fixed')\n", "fix")       # the executor answers the block
    set_steps(repo, spec, {"error": CAPACITY, "exit": 1})
    assert _delegate(repo, "--retries", "0") == 1
    assert "approve-implementation" not in capsys.readouterr().err   # no verdict: nothing to decide
    st = _status(repo, capsys)
    assert st["state"] != "blocked" and st["reviews"] == []          # the old block is not this commit's verdict
    assert any("REVIEW-opus.md: reviewed" in p and "re-review" in p for p in st["problems"])
    assert any("RUN-opus.json: opus's delegated review of this commit is incomplete" in p for p in st["problems"])
    capsys.readouterr()
    run_fn("handoff", "status", "M1.1", "--repo-root", str(repo))
    out = capsys.readouterr().out
    assert "RUN-opus.json: incomplete run by opus at " + git(repo, "rev-parse", "HEAD")[:12] in out
    run_fn("review", "list", "M1.1", "--repo-root", str(repo))
    out = capsys.readouterr().out
    assert "REVIEW-opus.md: block by opus" in out and "stale: not the commit under review" in out
    head = git(repo, "rev-parse", "HEAD")
    (reviews_dir(repo, "M1.1") / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\ncommit: {head}\n"
        f"base: {git(repo, 'rev-parse', 'dev')}\nchanged_paths: [src/a.py]\n"
        "verify:\n  - {cmd: 'false', exit: 1, tail: boom}\n---\n")
    set_steps(repo, spec, verdict_step(repo, "block"))
    capsys.readouterr()
    assert _delegate(repo) == 0
    err = capsys.readouterr().err   # a decision cannot clear the failed verifier: named before the command
    assert "a person's decision cannot meet it until this is resolved: " in err
    assert f"If it is still unmet after that, {PERSON[0].lower()}{PERSON[1:]}" in err
    older = review_output(git(repo, "rev-parse", "HEAD~1"), model="opus", verdict="block", a1="fail")
    set_steps(repo, spec, {"model": "opus", "answer": older})
    assert _delegate(repo, "--ref", "HEAD~1") == 0   # the command would decide the current commit, not this one
    assert "approve-implementation" not in capsys.readouterr().err
    set_steps(repo, spec, verdict_step(repo, "block"))
    registry = repo / "roadmap" / "registry.yaml"   # no claim: no current commit under review to decide
    registry.write_text(yaml.safe_dump({"version": 1, "entries": []}))
    assert _delegate(repo, "--ref", "feature/rm-thing") == 0
    assert "approve-implementation" not in capsys.readouterr().err


@pytest.mark.slow
def test_a_clean_exit_without_a_record_is_incomplete(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert run["state"] == "incomplete" and run["outcome"] == "rerun"
    no_json = "rerun requested: the final message holds no JSON object"
    assert run["reason"] == f"{no_json}; after the repair turn, {no_json}"   # M21.42: both reasons
    assert [a.get("repair", False) for a in run["attempts"]] == [False, True]   # one repair launch, no capacity retry
    assert run["refusal_kind"] == "parse" and run["refusal"] in fake_prompts(spec)[1]
    assert not (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").exists()


@pytest.mark.slow
def test_resume_continues_the_recorded_session(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {}, {}, verdict_step(repo))   # M21.42: no JSON twice (the turn and its one repair)
    assert _delegate(repo) == 1
    first = load_run(repo, "M1.1", "opus")
    assert [a.get("repair", False) for a in first["attempts"]] == [False, True]
    assert first["refusal_kind"] == "parse" and first["refusal"] in fake_prompts(spec)[1]
    sid = first["session_id"]
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "docs/progress.md", "advanced", "advance integration")
    integrated = git(repo, "rev-parse", "dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    # A freshly generated shared packet can still be new to this reviewer's session.
    packet = reviews_dir(repo, "M1.1") / PACKET_NAME
    packet.write_text(build_packet(repo, "M1.1", ref=None, verify_cmds=[]))
    assert _delegate(repo, "--resume") == 0
    assert f"integration at `{integrated}`" in fake_prompts(spec)[-1]
    assert any(c[c.index("--resume") + 1] == sid for c in launches(fake_calls(spec), "--resume"))
    commit_file(repo, "src/a.py", "print('moved')\n", "moved")
    capsys.readouterr()
    assert _delegate(repo, "--resume") == 1                           # the session reviewed another commit
    assert "delegate without --resume" in capsys.readouterr().err


def test_an_unsafe_recorded_session_id_is_refused_without_a_traceback(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    save_run(run_path(repo, "M1.1", "opus"), {"harness": "claude-code", "commit": git(repo, "rev-parse", "HEAD"),
                                           "session_id": "x; rm -rf ~"})
    assert _delegate(repo, "--resume") == 1
    assert "has whitespace or shell metacharacters" in capsys.readouterr().err
    assert not spec.with_name("calls.json").exists()                     # nothing was launched


def test_refusals(tmp_path: Path, capsys) -> None:
    repo, _spec = delegate_repo(tmp_path)
    assert run_fn("review", "delegate", "M1.1", "--model", "nobody", "--repo-root", str(repo)) == 1
    assert "not in the roster" in capsys.readouterr().err
    assert run_fn("review", "delegate", "M1.1", "--model", "human", "--repo-root", str(repo)) == 1
    assert "Only agents review" in capsys.readouterr().err
    assert load_run(repo, "M1.1", "human") is None
    # M21.21: a generic entry with no channels.cli is refused as `prompt --channel cli` refuses it, before --resume
    assert run_fn("review", "delegate", "M1.1", "--model", "plain", "--resume", "--repo-root", str(repo)) == 1
    assert "a generic reviewer needs a roster channels.cli" in capsys.readouterr().err
    (tmp_path / "gen").mkdir()
    repo, _spec = delegate_repo(tmp_path / "gen", delegate_roster("{fake} {prompt}").replace(
        "{id: plain, family: openai, roles: [reviewer]}", "{id: plain, family: openai, roles: [reviewer], "
        "channels: {cli: 'true {prompt}'}}"))
    assert run_fn("review", "delegate", "M1.1", "--model", "plain", "--resume", "--repo-root", str(repo)) == 2
    assert "unsupported by generic: resume" in capsys.readouterr().err

def test_a_chore_reviewer_keeps_its_launch_that_a_leaf_reviewer_is_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M21.21: the prompt launcher's reviewer checks are for roadmap reviews; a chore reviewer's launch is unchanged."""
    from specy_road import review_delegate   # noqa: PLC0415
    from specy_road.bundled_scripts import chore_cli   # noqa: PLC0415
    from tests.support.harness import FAKE as WORKER_FAKE, worker_roster  # noqa: PLC0415

    script = tmp_path / "fake.py"
    script.write_text(WORKER_FAKE)
    codex = ("  - {id: terra, family: openai, roles: [reviewer], harness: codex}\n"
             "  - {id: luna, family: openai, roles: [reviewer], harness: codex, channels: {cli: 'true {prompt}'}}\n")
    roster = worker_roster(f"{sys.executable} {script} {{prompt}} --force").replace("policy:", codex + "policy:")
    repo = make_review_repo(tmp_path, orchestration=roster)
    (repo / ".gitignore").write_text("work/\n")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-qm", "ignore work")
    with pytest.raises(DelegateError, match="passes --force, which lets it write"):
        delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    with pytest.raises(SystemExit) as e:
        chore_cli.main(["chore", "start", "fix-env", "--task", "Repair", "--zone", "src", "--review",
                        "--repo-root", str(repo)])
    assert not e.value.code
    run = delegate(repo, "fix-env", "opus", sleep=lambda s: None)
    assert run["attempts"] and run["attempts"][0].get("exit") == 0
    # A Codex chore reviewer runs the executor command: in a linked worktree its ref grant is the chore
    # branch's directory, and refs/heads itself when the branch has no slash.
    seen: list = []
    turns = iter(["t-1", None, None, None])
    monkeypatch.setattr(review_delegate, "delegate_turn", lambda _a, _h, _log, _cwd, launch: seen.append(launch) or {
        "session_id": next(turns), "exit": 1, "errors": [CAPACITY], "tail": [], "log_start": 0, "log_end": 0,
        "log_sha256": ""})
    common = repo / ".git"

    def ref_roots(launch) -> list[str]:
        value, = (arg for arg in launch.argv if arg.startswith("sandbox_workspace_write.writable_roots="))
        return yaml.safe_load(value.split("=", 1)[1])[2:4]

    # A custom reviewer command with no {session} resumes with the default command, on the leaf's branch.
    git(repo, "checkout", "-q", "dev")
    leaf = tmp_path / "leaf"
    git(repo, "worktree", "add", "-q", str(leaf), "feature/rm-thing")
    delegate(repo, "M1.1", "luna", retries=1, backoff=0, worktree=leaf, sleep=lambda s: None)
    assert seen[1].argv[1:3] == ["exec", "resume"]
    assert ref_roots(seen[1]) == [str(common / "refs/heads/feature"), str(common / "logs/refs/heads/feature")]
    for slug, branch, heads in (("fix-a", "chores/fix-a", "refs/heads/chores"), ("fix-b", "fixb", "refs/heads")):
        wt = tmp_path / slug
        git(repo, "worktree", "add", "-q", "-b", branch, str(wt), "dev")
        with pytest.raises(SystemExit) as e:
            chore_cli.main(["chore", "start", slug, "--task", "Repair", "--zone", "src", "--review",
                            "--worktree", str(wt), "--repo-root", str(repo)])
        assert not e.value.code
        delegate(repo, slug, "terra", retries=0, sleep=lambda s: None)
        assert ref_roots(seen[-1]) == [str(common / heads), str(common / "logs" / heads)]


@pytest.mark.parametrize("flag,value", [("--retries", "-1"), ("--retries", "1.5"), ("--backoff", "-1"),
                                        ("--backoff", "nan"), ("--backoff", "inf")])
def test_invalid_retry_controls_are_refused_before_any_launch(tmp_path: Path, capsys, flag: str, value: str) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"error": CAPACITY, "exit": 1})
    assert run_fn("review", "delegate", "M1.1", "--model", "opus", flag, value, "--repo-root", str(repo)) == 2
    assert f"argument {flag}" in capsys.readouterr().err
    assert not spec.with_name("calls.json").exists() and load_run(repo, "M1.1", "opus") is None


def test_zero_retries_still_makes_the_first_attempt_and_ends_incomplete(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"error": CAPACITY, "exit": 1})
    assert _delegate(repo, "--retries", "0", "--json") == 1             # --backoff 0: no wait, no crash
    run = json.loads(capsys.readouterr().out)
    assert [a["capacity"] for a in run["attempts"]] == [True]
    assert run["state"] == "incomplete" and "capacity error after 1 attempt(s)" in run["reason"]


def test_bare_reviewer_launch_tracks_a_session_only_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    prompt = tmp_path / "p.md"
    prompt.write_text("x")
    plain = ClaudeCode().reviewer_launch(prompt, "m", tmp_path)
    assert "--output-format" not in plain.argv and plain.session_id is None
    fresh = ClaudeCode().reviewer_launch(prompt, "m", tmp_path, session=("s1", False))
    assert fresh.argv[3:8] == ["--bare", "--session-id", "s1", "--output-format", "stream-json"]
    assert fresh.session_id == "s1" and fresh.launch_mode == "bare"
    assert ClaudeCode().reviewer_launch(prompt, "m", tmp_path, session=("s1", True)).argv[4:6] == ["--resume", "s1"]


USAGE_LIMIT = "You've hit your usage limit for Opus. Try again after 11pm."


def test_handoff_policy_line_names_a_usage_limit_reviewer_failure(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"error": USAGE_LIMIT, "exit": 1})
    assert _delegate(repo, "--retries", "0") == 1
    st = _status(repo, capsys)
    assert st["policy_met"] is False
    assert "reviewer failure (opus):" in st["policy"] and "usage limit" in st["policy"].lower()
    events = st["review_runs"][0]["events"]
    assert events[-1]["type"] == "reviewer-failure" and "usage limit" in events[-1]["error"].lower()


@pytest.mark.slow
def test_successful_delegate_run_has_no_reviewer_failure_event(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, verdict_step(repo))
    assert _delegate(repo) == 0
    run = _status(repo, capsys)["review_runs"][0]
    assert run["state"] == "complete" and not run.get("events")


def test_prompt_cli_channel_records_usage_limit_and_shows_it_on_the_gate_line(tmp_path: Path, capsys, monkeypatch) -> None:

    script = tmp_path / "fake_cli.py"
    script.write_text(
        "import sys\nprint(sys.argv[1], flush=True)\nprint(\"You've hit your usage limit\", file=sys.stderr)\n"
        "raise SystemExit(1)\n"
    )
    cli = f"{sys.executable} {{prompt}}"
    repo = make_review_repo(tmp_path, orchestration=delegate_roster(cli.replace("{prompt}", script.as_posix() + " {prompt}")))
    (reviews_dir(repo, "M1.1")).mkdir(parents=True, exist_ok=True)
    (reviews_dir(repo, "M1.1") / "PACKET.md").write_text("# Review packet\n\n**Commit under review:** HEAD\n")
    assert run_main(role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "--channel", "cli", "--run",
                    "--repo-root", str(repo)) == 1
    run = load_run(repo, "M1.1", "opus")
    assert run["source"] == "prompt-cli" and run["state"] == "incomplete"
    assert run["events"][-1]["type"] == "reviewer-failure" and "usage limit" in run["events"][-1]["error"].lower()
    st = _status(repo, capsys)
    assert "reviewer failure (opus):" in st["policy"] and "usage limit" in st["policy"].lower()


def test_capacity_error_reads_provider_wording() -> None:
    assert capacity_error(["ok", CAPACITY])
    assert capacity_error(["429 Too Many Requests"]) and capacity_error(["You've hit your usage limit"])
    assert capacity_error(["RESOURCE_EXHAUSTED"]) and not capacity_error(["SyntaxError: bad input"])


def test_review_text_that_mentions_capacity_is_not_a_capacity_error(tmp_path: Path) -> None:
    said = "Capacity and quota handling look right; the rate limit retry is covered (429 too)."
    assert not capacity_error([said.replace("rate limit retry", "retry").replace(" (429 too)", "")])
    assert turn_capacity_error([], [json.dumps({"type": "assistant", "text": said}), "done"]) is None
    assert turn_capacity_error([], [said, "Error: 429 Too Many Requests", ""]) == "Error: 429 Too Many Requests"
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"say": said, "exit": 1})
    run = delegate(repo, "M1.1", "opus", retries=3, backoff=0, sleep=lambda _s: None)
    assert [a["capacity"] for a in run["attempts"]] == [False]   # no retry
    assert run["state"] == "incomplete" and "capacity" not in run["reason"]
    assert said not in run["events"][-1]["error"]


def test_prompt_cli_exception_closes_the_run_incomplete(tmp_path: Path, monkeypatch) -> None:

    repo, _spec = delegate_repo(tmp_path)

    def boom(*_a, **_k):
        raise RuntimeError("harness exploded")

    monkeypatch.setattr(role_prompt_cli, "run_reviewer_channel", boom)
    with pytest.raises(RuntimeError, match="harness exploded"):
        role_prompt.main(["M1.1", "--model", "opus", "--role", "reviewer", "--channel", "cli", "--run",
                          "--repo-root", str(repo)])
    run = load_run(repo, "M1.1", "opus")
    assert run["state"] == "incomplete" and run["ended_at"]
    assert run["events"][-1]["type"] == "reviewer-failure"
    assert "interrupted: harness exploded" in run["events"][-1]["error"]


def test_review_cli_module_main_prints_usage() -> None:
    done = run_module("specy_road.bundled_scripts.review_cli", ["-h"], env=script_subprocess_env())
    assert done.returncode == 0
    assert "usage:" in done.stdout.lower()


# --- M15.31: delegated reviewer model id, refusal, and harness-reported model check -----------------------------

NO_PROFILE_ROSTER = ("version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
                     "  - {id: label-reviewer, family: anthropic, roles: [reviewer], harness: claude-code}\n")


@pytest.mark.slow
def test_delegate_passes_the_roster_id_when_the_entry_has_no_profile(tmp_path: Path, monkeypatch) -> None:
    import os

    repo = make_review_repo(tmp_path, orchestration=NO_PROFILE_ROSTER)
    reviews_dir(repo, "M1.1").mkdir(parents=True, exist_ok=True)
    (reviews_dir(repo, "M1.1") / "PACKET.md").write_text("# Review packet\n\n**Commit under review:** HEAD\n")
    bin_dir, calls = tmp_path / "bin", tmp_path / "calls.jsonl"
    bin_dir.mkdir()
    fake_claude = """#!{python}
import json, sys
open({calls!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({{"type": "system", "subtype": "init", "session_id": "s-1", "model": "label-reviewer"}}), flush=True)
ans = {answer!r}
print(json.dumps({{"type": "result", "subtype": "success", "result": ans, "session_id": "s-1"}}), flush=True)
"""
    answer = json.dumps(review_output(git(repo, "rev-parse", "HEAD"), model="label-reviewer"))
    (bin_dir / "claude").write_text(fake_claude.format(python=sys.executable, calls=str(calls), answer=answer))
    (bin_dir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    assert delegate(repo, "M1.1", "label-reviewer", retries=0, backoff=0)["state"] == "complete"
    argv = json.loads(calls.read_text().splitlines()[0])
    assert argv[argv.index("--model") + 1] == "label-reviewer"


@pytest.mark.slow
def test_delegate_records_model_mismatch_and_the_gate_excludes_the_approval(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    step = verdict_step(repo, model="opus")
    step["model"] = "gpt-5.6-sol"
    set_steps(repo, spec, step)
    assert _delegate(repo) == 0
    assert MISMATCH_REASON in capsys.readouterr().err
    run = load_run(repo, "M1.1", "opus")
    assert run["requested_model"] == "opus" and run["reported_model"] == "gpt-5.6-sol"
    rec = rf.load_review(rf.review_path(repo, "M1.1", "opus"), ["A1", "A2"])
    assert rec.ok and rec.data["harness_model"] == "gpt-5.6-sol" and rec.data["model_mismatch"] is True
    head = git(repo, "rev-parse", "HEAD")
    gate = evaluate_gate(repo, NODE, head)
    assert not gate.passed
    assert any(MISMATCH_REASON in why for _r, why in gate.ineligible)
    capsys.readouterr()
    run_fn("review", "list", "M1.1", "--repo-root", str(repo))
    assert MISMATCH_REASON in capsys.readouterr().out





def _delegate_folded(repo: Path) -> int:
    return run("review", "delegate", "M1.1", "--model", "opus", "--backoff", "0", "--retries", "0",
                "--repo-root", str(repo))



# A1 — delegate builds a missing or other-commit packet


# Delegate builds a missing packet, the packet skips ignored evidence and numbers suppressions at
# the commit, refusals quote the line, and superseded failed runs say so.

def test_delegate_builds_the_packet_when_none_exists(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    packet = reviews_dir(repo, "M1.1") / PACKET_NAME
    packet.unlink()
    set_steps(repo, spec, verdict_step(repo))
    assert _delegate_folded(repo) == 0
    head = git(repo, "rev-parse", "HEAD")
    assert f"**Commit under review:** `{head}`" in packet.read_text()
    err = capsys.readouterr().err
    assert f"review packet is missing: built {packet} ({packet.stat().st_size} bytes) for {head[:12]}" in err
    assert load_run(repo, "M1.1", "opus")["state"] == "complete"



def test_delegate_rebuilds_a_packet_built_for_another_commit(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    packet = reviews_dir(repo, "M1.1") / PACKET_NAME
    old = git(repo, "rev-parse", "HEAD~1")
    packet.write_text(f"# Review packet\n\n- **Commit under review:** `{old}` (`x`)\n")
    set_steps(repo, spec, verdict_step(repo))
    assert _delegate_folded(repo) == 0
    head = git(repo, "rev-parse", "HEAD")
    assert f"**Commit under review:** `{head}`" in packet.read_text()
    assert f"review packet was built for {old[:12]}, not {head[:12]}: built {packet}" in capsys.readouterr().err



@pytest.mark.parametrize("tampered", [False, True])
def test_delegate_keeps_a_packet_for_the_commit_under_review(tmp_path: Path, capsys, tampered) -> None:
    repo, spec = delegate_repo(tmp_path)
    packet = reviews_dir(repo, "M1.1") / PACKET_NAME
    text = build_packet(repo, "M1.1", ref=None, verify_cmds=["echo cached-evidence"])
    packet.write_text(text.replace("a.py exists", "cached substitution") if tampered else text)
    set_steps(repo, spec, verdict_step(repo))
    assert _delegate_folded(repo) == 0
    if tampered:
        assert "- **A1:** a.py exists" in fake_prompts(spec)[-1]
        assert "cached substitution" not in packet.read_text()
    else:
        assert packet.read_text() == text and "review packet" not in capsys.readouterr().err



# A5 — a failed run superseded by a record filed later at the same commit


@pytest.mark.slow
def test_a_failed_run_is_marked_superseded_by_a_later_record(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"raw": "not a verdict"})
    assert _delegate_folded(repo) == 1
    assert load_run(repo, "M1.1", "opus")["state"] == "incomplete"
    capsys.readouterr()
    run("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    before = json.loads(capsys.readouterr().out)["nodes"][0]
    assert any("delegated review of this commit is incomplete" in p for p in before["problems"])
    notes = repo.parent / "notes-opus.md"
    notes.write_text(review_text(git(repo, "rev-parse", "HEAD"), model="opus"))
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "approve", "--file", str(notes),
                "--repo-root", str(repo)) == 0
    capsys.readouterr()
    assert run("review", "list", "M1.1", "--repo-root", str(repo)) == 0
    out = capsys.readouterr().out
    assert "RUN-opus.json: incomplete run by opus" in out
    assert "— superseded: REVIEW-opus.md was filed later at this commit" in out
    run("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    st = json.loads(capsys.readouterr().out)["nodes"][0]
    assert st["review_runs"][0]["superseded"] == "REVIEW-opus.md"
    assert not any("delegated review of this commit is incomplete" in p for p in st["problems"])
    assert "reviewer failure" not in st["policy"]
    run("handoff", "status", "M1.1", "--repo-root", str(repo))
    assert "— superseded: REVIEW-opus.md was filed later at this commit" in capsys.readouterr().out



def test_a_record_filed_before_the_failed_run_does_not_supersede_it(tmp_path: Path, capsys) -> None:
    repo, spec = delegate_repo(tmp_path)
    path = review_path(repo, "M1.1", "opus")
    path.write_text(review_text(git(repo, "rev-parse", "HEAD"), model="opus"))
    import os
    os.utime(path, (1_000_000_000, 1_000_000_000))       # filed long before the run
    set_steps(repo, spec, {"raw": "not a verdict"})
    _delegate_folded(repo)
    capsys.readouterr()
    run("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    st = json.loads(capsys.readouterr().out)["nodes"][0]
    assert st["review_runs"][0]["superseded"] is None


# --- M22.88: an invalid_request_error is a toolkit fault, not a rerun ---------------------------------------------

_CODEX_ROSTER = (
    "version: 1\nroster:\n"
    "  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
    "  - {id: sol, family: openai, roles: [reviewer], harness: codex, "
    "channels: {cli: '{fake} {prompt} {session}'}}\n"
)
_REFUSAL = (
    'unexpected status 400 Bad Request: {"error":{"message":'
    '"$ref cannot have sibling keyword description in strict schemas",'
    '"type":"invalid_request_error","param":"text.format.schema","code":"invalid_json_schema"}}'
)


def _codex_stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events)


def _turn_failed(message: str, *, invalid: bool = False) -> str:
    error: dict = {"message": message}
    if invalid:
        error["type"] = "invalid_request_error"
    return _codex_stream(
        {"type": "thread.started", "thread_id": "t-1"},
        {"type": "turn.started"},
        {"type": "error", "message": message},
        {"type": "turn.failed", "error": error},
    )


def _sol_run(tmp_path: Path, *steps: dict, retries: int = 3) -> tuple[Path, dict]:
    repo, spec = delegate_repo(tmp_path, _CODEX_ROSTER)
    set_steps(repo, spec, *steps)
    return repo, delegate(repo, "M1.1", "sol", retries=retries, backoff=0, sleep=lambda _s: None)


@pytest.mark.parametrize("case", ["invalid-request", "usage-limit", "unfinished"])
def test_an_invalid_request_refusal_is_a_toolkit_fault_and_is_not_retried(tmp_path: Path, case: str, capsys) -> None:
    """Codex prints invalid_request_error on error and turn.failed. A usage limit or an unfinished turn stays as it is."""
    if case == "invalid-request":
        repo, run = _sol_run(tmp_path, {"plain": True, "raw": _turn_failed(_REFUSAL, invalid=True), "exit": 0})
        assert run["state"] == "toolkit_fault" and run["outcome"] == "toolkit_fault"
        assert len(run["attempts"]) == 1 and not run["attempts"][0].get("repair")
        assert "rerun requested" not in run["reason"] and run["reason"].startswith("toolkit fault:")
        assert "invalid_request_error" in run["reason"] and "$ref cannot have sibling" in run["reason"]
        assert run["events"][-1]["type"] == "reviewer-failure" and "$ref cannot have sibling" in run["events"][-1]["error"]
        assert not Path(run["log"]).with_name("REVIEW-sol.md").exists()
        capsys.readouterr()
        assert run_fn("handoff", "status", "M1.1", "--repo-root", str(repo)) == 1
        text = capsys.readouterr().out
        lines = text.splitlines()
        fault = next(line for line in lines if "toolkit_fault run by sol" in line)
        problem = next(line for line in lines if line.startswith("  - ") and "toolkit fault" in line)
        policy = next(line for line in lines if line.strip().startswith("policy:"))
        assert "$ref cannot have sibling" in fault and "$ref cannot have sibling" in problem
        assert "reviewer failure (sol):" in policy and "$ref cannot have sibling" in policy
        assert "review delegate" not in problem and "--resume" not in problem and "rerun" not in problem
        return
    if case == "usage-limit":
        limited = _codex_stream({"type": "turn.failed", "error": {"message":
                                "You've hit your usage limit. try again in 1 hour"}})
        _repo, run = _sol_run(tmp_path, *({"plain": True, "raw": limited, "exit": 1},) * 3, retries=2)
        assert [a["capacity"] for a in run["attempts"]] == [True, True, True]
        assert run["state"] == "incomplete" and "capacity error after 3 attempt(s)" in run["reason"]
        assert run["outcome"] != "toolkit_fault"
        return
    raw = _turn_failed("the model stopped")
    _repo, run = _sol_run(tmp_path, {"plain": True, "raw": raw, "exit": 0}, {"plain": True, "raw": raw, "exit": 0})
    assert run["state"] == "incomplete" and run["outcome"] == "rerun"
    assert [a.get("repair", False) for a in run["attempts"]] == [False, True]
    assert "rerun requested" in run["reason"] and "toolkit fault" not in run["reason"]
