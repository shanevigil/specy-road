"""mark-implementation-reviewed enforces the review gate from orchestration policy."""

from __future__ import annotations

import hashlib
import json
import shlex
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from tests.support.extracted.review_cli import ONE_AI
from tests.support.review import NODE, advance_dev, commit_file, diverge, git, make_review_repo, review_text
from tests.support.extracted.review_gate import TWO_FAMILIES

from specy_road import cli
from specy_road.bundled_scripts import mark_implementation_reviewed as mir
from specy_road.review_files import review_path, reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.review_target import resolve_target


def _repo(tmp_path: Path, **kw) -> Path:
    repo = make_review_repo(tmp_path, **kw)
    (repo / "work").mkdir()
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Summary\nDid it.\n")
    return repo


def _run(repo: Path, *args: str) -> int:
    with pytest.raises(SystemExit) as e:
        mir.main([*args, "--repo-root", str(repo)])
        raise SystemExit(0)
    return e.value.code or 0


def _review_state(repo: Path) -> str:
    reg = yaml.safe_load((repo / "roadmap" / "registry.yaml").read_text())
    return reg["entries"][0]["implementation_review"]


def _record(repo: Path, model: str) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"REVIEW-{model}.md").write_text(review_text(git(repo, "rev-parse", "HEAD"), model=model))


def _failing_ready(repo: Path) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\n"
        f"commit: {git(repo, 'rev-parse', 'HEAD')}\nbase: {git(repo, 'rev-parse', 'dev')}\n"
        "changed_paths: [src/a.py]\nverify:\n  - {cmd: 'false', exit: 1, tail: boom}\n---\n"
    )

#: The delegated mark's last line, spelled out here so a reworded production line fails these tests.
NOT_LANDED = ("NOT LANDED YET: the mark merged and pushed nothing; land each marked leaf with "
              "specy-road finish-this-task in its checkout.")


def test_yes_without_reviews_refuses(tmp_path: Path, capsys, monkeypatch) -> None:
    repo = _repo(tmp_path)
    monkeypatch.delenv("SPECY_ROAD_SILENCE_DEPRECATIONS", raising=False)
    assert _run(repo, "--yes") == 1
    err = capsys.readouterr().err
    assert "review gate is not met" in err
    assert "--yes only stamps a gate" in err
    warning = ("warning: `specy-road mark-implementation-reviewed --yes` is deprecated; "
               "use `specy-road finish-this-task --delegated-mark-for-closure`.\n")
    assert err.count(warning) == 1
    monkeypatch.setenv("SPECY_ROAD_SILENCE_DEPRECATIONS", "1")
    assert _run(repo, "--yes") == 1
    assert capsys.readouterr().err == err.replace(warning, "")
    assert _review_state(repo) == "pending"


def test_delegated_mark_without_reviews_refuses(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    assert cli.run(["finish-this-task", "--delegated-mark-for-closure", "--repo-root", str(repo)]) == 1
    captured = capsys.readouterr()
    err = captured.err
    assert "review gate is not met" in err and "NOT LANDED YET" not in captured.out
    # An agent runs this: the refusal names the person's command, never the terminal prompt's confirm wording.
    assert "specy-road approve-implementation M1.1" in err and "Confirm with" not in err
    assert _review_state(repo) == "pending" and git(repo, "rev-parse", "HEAD") == head


@pytest.mark.parametrize("command", [
    ["finish-this-task", "--delegated-mark-for-closure"], ["mark-implementation-reviewed", "--yes"],
])
def test_yes_with_recorded_reviews_commits_with_trailers(tmp_path: Path, capsys, command) -> None:
    repo = _repo(tmp_path, orchestration=TWO_FAMILIES)
    impl = git(repo, "rev-parse", "HEAD")
    _record(repo, "opus")
    _record(repo, "sol")
    integration = git(repo, "rev-parse", "dev")
    assert cli.run([*command, "--repo-root", str(repo)]) == 0
    captured = capsys.readouterr()
    out = captured.out
    delegated = command[0] == "finish-this-task"
    assert ("gate met by agent reviews under the review policy (no person approved)" in out.splitlines()) == delegated
    # The delegated mark ends by saying nothing landed; the deprecated route's output is unchanged.
    assert (out.splitlines()[-1] == NOT_LANDED) == delegated and ("NOT LANDED YET" in out) == delegated
    assert git(repo, "rev-parse", "dev") == integration
    assert git(repo, "branch", "--show-current") == "feature/rm-thing"
    assert "Summary file: work/implementation-summary-M1.1.md" in out and "Did it." not in out   # nobody reads it
    assert _review_state(repo) == "approved"
    msg = git(repo, "log", "-1", "--format=%B")
    assert f"Reviewed-by: opus (anthropic) pass {impl}" in msg
    assert f"Reviewed-by: sol (openai) pass {impl}" in msg
    # The gate's own registry-only commit does not make the reviews stale.
    target = resolve_target(repo, "M1.1", "HEAD")
    assert target.commit == impl
    assert evaluate_gate(repo, target.node, target.commit).passed


@pytest.mark.parametrize("command", ["mark-implementation-reviewed", "approve-implementation"])
def test_plain_solo_decision_publishes_and_stamps(tmp_path: Path, monkeypatch, capsys, command) -> None:
    repo = _repo(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    advance_dev(repo, NODE["planning_dir"], "## Tier\nplain\n")
    git(repo, "merge", "-q", "--no-edit", "dev")
    before = git(repo, "rev-parse", "dev")
    monkeypatch.setattr("builtins.input", lambda _prompt="": pytest.fail("stale offer prompted"))
    assert cli.run([command, "--expect", "0" * 64, "--repo-root", str(repo)]) == 1
    stale = capsys.readouterr()
    assert "the request digest differs" in stale.err and git(repo, "rev-parse", "dev") == before
    remedy, = [line for line in stale.out.splitlines() if line.startswith("specy-road approve-implementation")]
    _, _, *args = shlex.split(remedy)
    replies = iter(["accept"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(replies))
    assert cli.run([command, *args]) == 0
    out = capsys.readouterr().out
    assert "Did it." in out and "+print('a')" in out and "approval shortfall: need 1, have 0" in out
    assert not review_path(repo, "M1.1", "human").exists()
    entry, = yaml.safe_load(git(repo, "show", "dev:roadmap/decisions.yaml"))["entries"]
    assert entry["approval"]["quote"] == "accept"
    assert entry["approval"]["locator"].startswith(command + " ")
    saved = ["--expect", entry["approval"]["request_digest"], "--repo-root", str(repo)]
    stamp, published = git(repo, "rev-parse", "HEAD"), git(repo, "rev-parse", "dev")
    monkeypatch.setattr("builtins.input", lambda _: "q")
    assert cli.run(["mark-implementation-reviewed", *saved]) == 0
    assert "[w] Show Walkthrough" in capsys.readouterr().out
    assert cli.run(["approve-implementation", *saved]) == 0
    replay = capsys.readouterr().out
    assert "already stamped" in replay and entry["id"] in replay
    assert git(repo, "rev-parse", "HEAD") == stamp and git(repo, "rev-parse", "dev") == published
    account = (repo / "work/implementation-summary-M1.1.md").read_bytes()
    assert entry["approval"]["provenance"] == [{"source_class": "executor’s local account, uncommitted",
                                                "byte_digest": hashlib.sha256(account).hexdigest()}]
    assert _review_state(repo) == "approved"
    assert "Reviewed-by: human" not in git(repo, "log", "-1", "--format=%B")

    git(repo, "merge", "-q", "--no-edit", "dev")
    merge = git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD^1") == stamp
    assert git(repo, "rev-parse", "HEAD^2") == published
    for retry in (["approve-implementation", "M1.1"],
                  ["finish-this-task", "--delegated-mark-for-closure", "--recorded-batch", published]):
        assert cli.run([*retry, "--repo-root", str(repo)]) == 0
        report = capsys.readouterr().out
        assert "already stamped" in report and entry["id"] in report and published in report
        assert git(repo, "rev-parse", "HEAD") == merge and git(repo, "rev-parse", "dev") == published


@pytest.mark.parametrize("command", [
    ["finish-this-task", "--delegated-mark-for-closure"], ["mark-implementation-reviewed", "--yes"],
])
def test_recorded_batch_resumes_a_claim_from_another_checkout(tmp_path: Path, monkeypatch, capsys, command) -> None:
    from specy_road import review_lock
    from specy_road.review_override import over_block_preflight, record_over_block
    from tests.support.review import make_layout_finish_repo

    top, repo = make_layout_finish_repo(tmp_path, "nested")
    checkout = tmp_path / "coordinator"
    git(top, "worktree", "add", "-q", str(checkout), "dev")
    coordinator = checkout / repo.relative_to(top)
    branch = "feature/rm-thing"
    before = git(repo, "rev-parse", "HEAD")
    gate = evaluate_gate(repo, NODE, before, branch=branch)
    gate, ref, why = over_block_preflight(repo, NODE, gate, branch)
    assert not why
    result = record_over_block(repo, NODE, gate, ref, "I accept the shortfall", branch, session="test terminal")
    assert not result.landed.error
    oid = result.landed.commit
    args = [*command, "--repo-root", str(coordinator), "--recorded-batch", oid]

    assert _run(coordinator, "--recorded-batch", oid) == 2
    assert _run(coordinator, "--yes", "--recorded-batch", before) == 1
    side = git(coordinator, "commit-tree", f"{oid}^{{tree}}", "-p", f"{oid}^", "-m", "a copy of the receipt")
    git(coordinator, "merge", "-q", "--no-ff", "-m", "merge independent work", side)
    handoff = reviews_dir(repo, "M1.1")
    assert not handoff.exists()
    assert _run(coordinator, "--yes", "--recorded-batch", side, "--allow-missing-summary") == 1
    assert not handoff.exists() and git(repo, "rev-parse", "HEAD") == before
    commit_file(coordinator, "doc.txt", "separate change", "document usage")
    integration_tip = git(coordinator, "rev-parse", "HEAD")
    assert _run(coordinator, "--yes", "--recorded-batch", integration_tip) == 1
    git(repo, "switch", "-q", "--detach")
    assert cli.run(args) == 1
    assert "no checked-out worktree" in capsys.readouterr().out
    git(repo, "switch", "-q", branch)
    duplicate = tmp_path / "duplicate"
    git(repo, "worktree", "add", "-q", "--force", str(duplicate), branch)
    assert cli.run([*args, "--allow-missing-summary"]) == 1
    assert "checked out in multiple worktrees" in capsys.readouterr().out
    assert not handoff.exists() and git(duplicate, "rev-parse", "HEAD") == before
    git(duplicate, "switch", "-q", "--detach")
    monkeypatch.setattr(review_lock, "FILING_WAIT", 0)
    with review_lock.review_run_lock(reviews_dir(repo, "M1.1")):
        assert cli.run([*args, "--allow-missing-summary"]) == 1
    assert "holds work/reviews/M1.1" in capsys.readouterr().out
    assert cli.run(args) == 1
    pending = capsys.readouterr()
    assert "M1.1: pending" in pending.out and "NOT LANDED YET" not in pending.out
    assert "gate met by agent reviews under the review policy (no person approved)" not in pending.out
    assert f"finish-this-task --delegated-mark-for-closure --recorded-batch {oid}" in pending.err
    summary = repo / "work/implementation-summary-M1.1.md"
    outside = tmp_path / "other-account"
    outside.write_text("unrelated account")
    summary.symlink_to(outside)
    assert cli.run(args) == 1
    assert "symlink" in capsys.readouterr().out and outside.read_text() == "unrelated account"
    summary.unlink()
    assert git(repo, "rev-parse", "HEAD") == before
    assert cli.run([*args, "--allow-missing-summary"]) == 0
    captured = capsys.readouterr()
    assert "M1.1: stamped" in captured.out and _review_state(repo) == "approved"
    delegated = command[0] == "finish-this-task"
    assert (captured.out.splitlines()[-1] == NOT_LANDED) == delegated
    assert "missing" in captured.err and "--allow-missing-summary" in captured.err
    success = "approved (person decision D1)"
    assert success in captured.out
    stamp = git(repo, "rev-parse", "HEAD")
    changed = git(top, "diff-tree", "--no-commit-id", "--name-only", "-r", stamp)
    assert changed == (repo.relative_to(top) / "roadmap/registry.yaml").as_posix()
    assert cli.run(args) == 0
    out = capsys.readouterr().out
    assert "M1.1: already stamped" in out
    assert success in out and (out.splitlines()[-1] == NOT_LANDED) == delegated
    assert git(repo, "rev-parse", "HEAD") == stamp and git(coordinator, "rev-parse", "HEAD") == integration_tip


def test_passing_leaf_menu_and_canonical_approval(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    tip = git(repo, "rev-parse", "HEAD")
    integration = git(repo, "rev-parse", "dev")
    root = ["--repo-root", str(repo)]
    legacy = ["mark-implementation-reviewed", *root]
    assert cli.run(["approve-implementation", *root]) == 1
    assert "approve-implementation ID --expect HASH --quote WORDS --session LOCATOR" in capsys.readouterr().err
    assert cli.run(legacy) == 1
    assert "not a TTY" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    with monkeypatch.context() as worker:
        worker.setenv("SPECY_ROAD_WORKER_ID", "worker")
        worker.setattr("builtins.input", lambda _: pytest.fail("worker should not see an actionable prompt"))
        assert cli.run(legacy) == 1
        assert "finish-this-task --delegated-mark-for-closure" in capsys.readouterr().err
        assert git(repo, "rev-parse", "HEAD") == tip and git(repo, "rev-parse", "dev") == integration
    assert cli.run([*legacy, "--expect", "0" * 64]) == 1
    assert "request digest differs" in capsys.readouterr().err
    monkeypatch.setattr("builtins.input", lambda _: "q")
    assert cli.run(legacy) == 0
    def eof(_):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert cli.run(legacy) == 0
    assert git(repo, "rev-parse", "HEAD") == tip and _review_state(repo) == "pending"
    replies = iter(["w", "a"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    assert cli.run(legacy) == 0
    assert "No ## Walkthrough section" in capsys.readouterr().out
    assert _review_state(repo) == "approved" and git(repo, "rev-parse", "dev") == integration


def test_delegated_modes_refuse_explicit_finish_options_before_writing(tmp_path: Path) -> None:
    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    tip = git(repo, "rev-parse", "HEAD")
    for mode in (["--delegated-mark-for-closure"], ["--delegated-close", "M1"]):
        for option in (["--push"], ["--remote", "origin"], ["--on-complete", "pr"],
                       ["--override-on-complete"], ["--delete-branch"], ["--land-check-cmd", "true"],
                       ["--migrate-open-questions"], ["--no-cleanup-work"], ["--allow-empty-implementation"],
                       ["--allow-scaffold-planning"], ["--no-milestone-rollup"]):
            assert cli.run(["finish-this-task", *mode, *option, "--repo-root", str(repo)]) == 2
    assert git(repo, "rev-parse", "HEAD") == tip and _review_state(repo) == "pending"


def test_review_disabled_delegated_mark_keeps_legacy_noop(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    config = repo / "roadmap/git-workflow.yaml"
    advance_dev(repo, "roadmap/git-workflow.yaml",
                config.read_text().replace("require_implementation_review_before_finish: true",
                                           "require_implementation_review_before_finish: false"))
    git(repo, "merge", "-q", "--no-edit", "dev")
    tip = git(repo, "rev-parse", "HEAD")
    for command in (["finish-this-task", "--delegated-mark-for-closure"], ["mark-implementation-reviewed", "--yes"]):
        assert cli.run([*command, "--repo-root", str(repo)]) == 0
        captured = capsys.readouterr()
        assert "nothing to do" in captured.err
        assert "gate met by agent reviews under the review policy (no person approved)" not in captured.out
        assert "NOT LANDED YET" not in captured.out
    root = ["--repo-root", str(repo)]
    assert cli.run(["mark-implementation-reviewed", "M1.1", "--yes", *root]) == 0
    assert "nothing to do" in capsys.readouterr().err
    assert cli.run(["finish-this-task", "--delegated-close", "M1.1", *root]) == 1
    assert "finish-this-task --delegated-mark-for-closure" in capsys.readouterr().err
    assert git(repo, "rev-parse", "HEAD") == tip and _review_state(repo) == "pending"


def test_interactive_quit_leaves_everything_unchanged(tmp_path: Path, monkeypatch) -> None:
    repo = _repo(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "q")
    assert _run(repo) == 0
    assert not review_path(repo, "M1.1", "human").exists()
    assert _review_state(repo) == "pending"


@pytest.mark.parametrize("case", ["team", "trust"])
def test_team_shortfall_and_trust_decisions_require_words(tmp_path: Path, monkeypatch, capsys, case) -> None:
    repo = _repo(tmp_path, orchestration=TWO_FAMILIES if case == "team" else None)
    if case == "trust":
        advance_dev(repo, NODE["planning_dir"], "## Tier\ntrust boundary\n")
        git(repo, "merge", "-q", "--no-edit", "dev")
    before = git(repo, "rev-parse", "dev")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "accept")
    assert _run(repo) == 1
    seen = capsys.readouterr()
    assert "your own words" in seen.err
    if case == "team":
        assert "need 2 distinct-family reviews" in seen.out
        assert "opus (anthropic)" in seen.out and "sol (openai)" in seen.out
    assert git(repo, "rev-parse", "dev") == before and _review_state(repo) == "pending"


def test_operator_settles_the_missing_second_family(tmp_path: Path, monkeypatch) -> None:
    repo = _repo(tmp_path, orchestration=TWO_FAMILIES)
    _record(repo, "opus")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "accept I accept the missing family")
    assert _run(repo) == 0
    assert _review_state(repo) == "approved"


def _assert_finish_handoff(err: str) -> None:
    status = err.index("specy-road review status M1.1")
    earned = err.index("specy-road finish-this-task --delegated-mark-for-closure")
    personal = err.index("specy-road approve-implementation M1.1`")
    chat = err.index('specy-road approve-implementation M1.1 --expect <digest> --quote "<their words>" --session <locator>')
    assert status < earned < personal < chat
    assert "The leaf's executor does not." in err


def test_finish_reevaluates_a_legacy_stamp(tmp_path: Path, capsys) -> None:
    from specy_road.bundled_scripts import finish_task

    repo = _repo(tmp_path)
    assert cli.run(["finish-this-task", "--repo-root", str(repo)]) == 1
    ordinary = capsys.readouterr().err
    assert "implementation review is required before finish-this-task" in ordinary
    _assert_finish_handoff(ordinary)
    before = git(repo, "rev-parse", "HEAD")
    record = review_path(repo, NODE["id"], "human")
    record.parent.mkdir(parents=True)
    record.write_text(review_text(before, model="human", is_coordinator=True))
    reg = repo / "roadmap/registry.yaml"
    reg.write_text(reg.read_text().replace("implementation_review: pending", "implementation_review: approved"))
    git(repo, "add", "roadmap/registry.yaml")
    git(repo, "commit", "-qm", "chore(rm-thing): mark implementation reviewed")
    with pytest.raises(SystemExit) as error:
        finish_task.main(["--repo-root", str(repo)])
    err = capsys.readouterr().err
    assert error.value.code == 1 and "have 0" in err
    _assert_finish_handoff(err)
    assert git(repo, "rev-parse", "HEAD^") == before and record.is_file()


@pytest.mark.parametrize("personal", [False, True], ids=["delegated-mark", "person-signoff"])
def test_finish_refuses_work_committed_after_approval(tmp_path: Path, monkeypatch, capsys, personal) -> None:
    """Finishing a new candidate requires fresh review even when the prior registry row is approved."""
    from specy_road.bundled_scripts import finish_task as ft

    same_second = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr("specy_road.clock.utc_now", lambda: same_second)
    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    assert _run(repo, "--yes") == 0
    entry = {"implementation_review": "approved"}
    ft.impl_review_or_exit(repo, entry, NODE)  # the gate commit alone does not count as new work

    commit_file(repo, "src/late.py", "x\n", "late change")
    with pytest.raises(SystemExit) as e:
        ft.impl_review_or_exit(repo, entry, NODE)
    assert e.value.code == 1
    assert "no longer holds at this commit" in capsys.readouterr().err

    candidate = git(repo, "rev-parse", "HEAD")
    _record(repo, "opus")
    mark = ["finish-this-task", "--delegated-mark-for-closure", "--repo-root", str(repo)]
    if personal:
        assert cli.run(["review", "status", "M1.1", "--repo-root", str(repo), "--json"]) == 0
        card, = json.loads(capsys.readouterr().out)["groups"]
        assert card["request"]["items"][0]["action"] == "leaf-signoff"
        mark = [*card["argv"][1:], "--quote", "I sign off on the reviewed change", "--session", "turn 2"]
    assert cli.run(mark) == 0
    stamp = git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD^") == candidate
    assert git(repo, "diff", "--name-only", candidate, stamp) == "roadmap/registry.yaml"
    assert f"Reviewed-by: opus (anthropic) pass {candidate}" in git(repo, "log", "-1", "--format=%B")
    integration = git(repo, "rev-parse", "dev")
    capsys.readouterr()
    assert cli.run(mark) == 0
    replay = capsys.readouterr().out
    assert "already stamped" in replay and git(repo, "rev-parse", "HEAD") == stamp
    assert (replay.splitlines()[-1] == NOT_LANDED) != personal   # a person's approval command is not the mark
    assert git(repo, "rev-parse", "dev") == integration
    if personal:
        entry, = yaml.safe_load(git(repo, "show", "dev:roadmap/decisions.yaml"))["entries"]
        assert entry["approval"]["action"] == "leaf-signoff"
        assert entry["id"] in replay and integration in replay


def test_yes_refuses_a_failing_ready_verifier(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    _failing_ready(repo)
    assert _run(repo, "--yes") == 1
    captured = capsys.readouterr()
    assert "review gate is not met" in captured.err
    assert "verifier `false` exited 1" in captured.out
    assert _review_state(repo) == "pending"


def _blocked_on_ready(repo: Path, commit: str | None = None) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\n"
        f"commit: {commit or git(repo, 'rev-parse', 'HEAD')}\nbase: {git(repo, 'rev-parse', 'dev')}\n"
        "changed_paths: [src/a.py]\nverify:\n  - {cmd: pytest, exit: 0}\n"
        "blocked_on:\n  - {acceptance: A1, reason: cannot meet without weakening tests}\n---\n"
    )


def test_yes_refuses_while_ready_declares_blocked_on(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    _blocked_on_ready(repo)
    assert _run(repo, "--yes") == 1
    captured = capsys.readouterr()
    assert "review gate is not met" in captured.err
    assert "blocked on A1" in captured.out
    assert _review_state(repo) == "pending"


def test_finish_refuses_a_failing_ready_verifier(tmp_path: Path, monkeypatch, capsys) -> None:
    from specy_road.bundled_scripts import finish_task as ft

    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    _failing_ready(repo)
    with pytest.raises(SystemExit) as e:
        ft.impl_review_or_exit(repo, {"implementation_review": "approved"}, NODE)
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "no longer holds at this commit" in err
    assert "verifier `false` exited 1" in err


def test_finish_refuses_while_ready_declares_blocked_on(tmp_path: Path, capsys) -> None:
    """The public command: a passing reviewd row does not get past a READY that is blocked at the reviewed commit."""
    from specy_road.bundled_scripts import finish_task

    repo = _repo(tmp_path, orchestration=ONE_AI)
    _record(repo, "opus")
    reviewed = git(repo, "rev-parse", "HEAD")
    assert _run(repo, "--yes") == 0
    _blocked_on_ready(repo, commit=reviewed)  # the approval commit is bookkeeping, not new work
    before = git(repo, "rev-parse", "HEAD")
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(repo)])
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "no longer holds at this commit" in err
    assert "blocked on A1" in err
    assert git(repo, "rev-parse", "HEAD") == before


@pytest.mark.parametrize("case", ["clean", "bookkeeping", "code"])
def test_yes_refuses_while_a_trial_merge_conflicts_on_code(tmp_path: Path, capsys, case: str) -> None:
    repo = _repo(tmp_path, orchestration=TWO_FAMILIES)
    diverge(repo, case)
    _record(repo, "opus")
    _record(repo, "sol")
    head = git(repo, "rev-parse", "HEAD")
    refused = case == "code"
    assert _run(repo, "--yes") == (1 if refused else 0)
    assert ("trial merge conflicts on src/a.py" in capsys.readouterr().err) == refused
    assert _review_state(repo) == ("pending" if refused else "approved")
    assert (git(repo, "rev-parse", "HEAD") == head) == refused   # no bookkeeping commit when refused



# Routing parity between `prompt`, `orchestrate plan` and `worker delegate`; a signing failure in
# `mark-implementation-reviewed`; skill and stub edge cases in `refresh-stubs`; a stale brainstorm
# decision; and `models show` printing `harness/model`.

def test_signed_human_only_project_requires_an_agent_signer_or_changed_policy(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration="version: 1\nroster:\n  - {id: human, family: human, "
                            "roles: [coordinator, reviewer], public_key: 'ssh-ed25519 AAAA'}\n"
                            "policy: {reviewers_required: 1, signed_reviews: true}\n")
    before = git(repo, "show-ref")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p="": pytest.fail("signed shortfall prompted"))
    assert _run(repo, "--allow-missing-summary") == 1
    error = capsys.readouterr().err
    assert "eligible agent signer" in error and "explicitly change the review policy" in error
    assert _run(repo, "--sign-key", str(tmp_path / "no-such-key")) == 1
    assert "review record --sign-key PATH" in capsys.readouterr().err
    assert git(repo, "show-ref") == before and _review_state(repo) == "pending"
    assert not review_path(repo, "M1.1", "human").exists()


# Evidence the gate, the packet and reconcile rely on.
# A rename or copy into a touch zone is also a change outside it, in `worker reconcile`, the
# review packet and the finish-time check.
# A READY under `work/reviews/<node>/` naming another node or branch never feeds `handoff status`,
# the packet or completion.
# The Markdown notes are bound to the signed front matter (`notes_sha256`); `verify` rejects a
# mismatched identity on its own; the packet labels committed, working-tree and missing summaries
# distinctly.
# Deprecated mark signing refuses before writing and directs agent signers to review record.

@pytest.mark.parametrize("changed", ["verifier", "HEAD"])
def test_post_write_gate_failure_prints_its_problems(tmp_path: Path, monkeypatch, capsys, changed) -> None:
    """An advance or fresh hold after publication leaves the decision committed and the stamp pending."""
    repo = _repo(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p="": "accept I accept the missing review")
    resolve = mir.resolve_target_or_exit

    def after_publication(root, *args, **kwargs):
        if git(repo, "log", "-1", "--format=%s", "dev").startswith("roadmap: publish"):
            if changed == "verifier":
                _failing_ready(repo)
            else:
                commit_file(repo, "src/later.py", "x = 1\n", "advance after decision")
        return resolve(root, *args, **kwargs)

    monkeypatch.setattr(mir, "resolve_target_or_exit", after_publication)
    assert _run(repo) == 1
    captured = capsys.readouterr()
    problem = "verifier `false` exited 1" if changed == "verifier" else "need 1 reviews at this commit, have 0"
    assert problem in captured.out and "was not stamped" in captured.err
    assert "leaf-outcome" in git(repo, "show", "dev:roadmap/decisions.yaml")
    assert _review_state(repo) == "pending"


def test_the_pre_finish_hook_flow_stamps_an_earned_approval_and_refuses_an_operator_decision(
        tmp_path: Path, monkeypatch, capsys) -> None:
    """M16.8.43 A2: under the pre-finish hook's ``reviewer`` role the documented packet, status and ``--yes`` steps
    work, and an operator decision is refused before it writes anything."""
    from specy_road.bundled_scripts import review_cli
    from tests.support.cli import run_main

    repo = _repo(tmp_path, orchestration=TWO_FAMILIES)
    monkeypatch.setenv("SPECY_ROAD_ORCHESTRATION_ROLE", "reviewer")
    assert run_main(review_cli, "review", "packet", "M1.1", "--repo-root", str(repo)) == 0
    _record(repo, "opus")
    _record(repo, "sol")
    assert run_main(review_cli, "review", "status", "M1.1", "--repo-root", str(repo)) == 0
    ledger = repo / "roadmap" / "decisions.yaml"
    before = ledger.read_bytes() if ledger.exists() else None
    assert run_main(review_cli, "review", "operator-decision", "M1.1", "--decision", "approve", "--quote", "ok",
                    "--session", "s", "--repo-root", str(repo)) == 1
    assert "only the coordinator records an operator decision" in capsys.readouterr().err
    assert (ledger.read_bytes() if ledger.exists() else None) == before
    assert _run(repo, "--yes") == 0 and _review_state(repo) == "approved"


@pytest.mark.slow
@pytest.mark.parametrize(("signed_off", "failure", "legacy"), [
    (False, "hook", False), (True, "hook", False), (False, "index-lock", False), (False, "hook", True),
])
def test_a_refused_registry_commit_keeps_the_decision_and_says_how_to_finish(
    tmp_path: Path, monkeypatch, capsys, signed_off, failure, legacy,
) -> None:
    leaf = _repo(tmp_path, orchestration=ONE_AI)
    integration = tmp_path / "integration checkout"
    git(leaf, "worktree", "add", "-q", str(integration), "dev")
    with (leaf / ".git/info/exclude").open("a") as excludes:
        excludes.write("\nwork/\n")
    if signed_off:
        registry = "roadmap/registry.yaml"
        commit_file(leaf, registry, (leaf / registry).read_text() + "# registered here\n",
                    "chore(rm-thing): register as in-progress")
    _record(leaf, "opus")
    if not signed_off:
        record = review_path(leaf, "M1.1", "opus")
        text = review_text(git(leaf, "rev-parse", "HEAD"), model="opus", verdict="block", a1="fail")
        record.write_text(text.replace("correctness: []", "correctness: [A1 regressed]"))
    registry = leaf / "roadmap/registry.yaml"
    before, index = registry.read_bytes(), git(leaf, "ls-files", "--stage")
    head, parent = git(leaf, "rev-parse", "HEAD"), git(integration, "rev-parse", "HEAD")
    fault = leaf / (".git/hooks/pre-commit" if failure == "hook" else ".git/index.lock")
    if failure == "hook":
        fault.write_text("#!/bin/sh\ngit diff --cached --name-only | grep -q registry.yaml && exit 1\nexit 0\n")
        fault.chmod(0o755)
    else:
        fault.write_text("another index writer")

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "y" if signed_off else "accept false alarm, ship it")
    command = (["mark-implementation-reviewed", "--repo-root", str(leaf)] if legacy else
               ["approve-implementation", "M1.1", "--repo-root", str(integration)])
    assert cli.run(command) == 1
    pending = capsys.readouterr()
    publication = git(integration, "rev-parse", "HEAD")
    assert git(integration, "rev-parse", "HEAD^") == parent
    entry, = yaml.safe_load((integration / "roadmap/decisions.yaml").read_text())["entries"]
    assert entry["approval"]["effect"]["candidate"] == head
    assert entry["approval"]["action"] == ("leaf-signoff" if signed_off else "leaf-outcome")
    if not signed_off:
        block, = entry["approval"]["effect"]["blocks"]
        assert block["reviewer"] == "opus" and "correctness: A1 regressed" in block["findings"]
    assert "M1.1: pending" in pending.out and entry["id"] in pending.out and publication in pending.out
    assert "feature/rm-thing" in pending.out and str(leaf) in pending.out
    assert f"--recorded-batch {publication}" in pending.err and str(leaf) in pending.err
    retry, = [shlex.split(line)[1:] for line in pending.out.splitlines()
              if line.startswith("specy-road approve-implementation") and "--expect" not in line]
    assert registry.read_bytes() == before and git(leaf, "ls-files", "--stage") == index
    assert not git(leaf, "status", "--porcelain") and git(leaf, "rev-parse", "HEAD") == head
    if failure == "index-lock":
        assert fault.read_text() == "another index writer"
    fault.unlink()
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("a published decision requires no new confirmation"))
    assert cli.run(retry) == 0
    stamped = capsys.readouterr().out
    assert "M1.1: stamped" in stamped and entry["id"] in stamped and publication in stamped
    assert git(leaf, "diff", "--name-only", head, "HEAD") == "roadmap/registry.yaml"
    (leaf / "work/implementation-summary-M1.1.md").unlink()
    assert cli.run(retry) == 0
    replay = capsys.readouterr().out
    assert "already stamped" in replay and entry["id"] in replay and publication in replay
    assert cli.run(["finish-this-task", "--delegated-mark-for-closure", "--repo-root", str(leaf)]) == 0
    delegated = capsys.readouterr().out
    actor = "a person signed off" if signed_off else "approved (person decision"
    assert "already stamped" in delegated and actor in delegated and entry["id"] in delegated
    assert git(leaf, "rev-parse", "HEAD^") == head and git(integration, "rev-parse", "HEAD") == publication


@pytest.mark.parametrize("lifecycle", ["finish-this-task", "abort-task-pickup"])
def test_pending_stamp_defers_to_the_checkouts_lifecycle(tmp_path, monkeypatch, capsys, lifecycle):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import contextmanager
    from threading import Event

    from specy_road.bundled_scripts import abort_task_pickup, finish_task
    from specy_road.repo_lock import pickup_finish_lock
    from tests.support.review import delegate_layout

    coordinator, leaf, remote = delegate_layout(tmp_path, monkeypatch)
    workflow = "roadmap/git-workflow.yaml"
    commit_file(coordinator, workflow, (coordinator / workflow).read_text() +
                "require_implementation_review_before_finish: true\n", "require review")
    git(coordinator, "push", "-q", "origin", "dev")
    git(leaf, "merge", "-q", "--no-edit", "dev")
    git(leaf, "push", "-q", "origin", "HEAD")
    head = git(leaf, "rev-parse", "HEAD")
    command = ["approve-implementation", "M1.1", "--repo-root", str(coordinator)]
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "accept the missing review")
    assert cli.run(command) == 1
    publication = git(remote, "rev-parse", "dev")
    assert "M1.1: pending" in capsys.readouterr().out
    arrived, release = Event(), Event()

    @contextmanager
    def hold_lifecycle(*args, **kwargs):
        with pickup_finish_lock(*args, **kwargs):
            arrived.set()
            assert release.wait(20)
            yield

    abort = lifecycle == "abort-task-pickup"
    monkeypatch.setattr(abort_task_pickup if abort else finish_task, "pickup_finish_lock", hold_lifecycle)
    with ThreadPoolExecutor(max_workers=2) as pool:
        options = ["--force"] if abort else []
        running = pool.submit(cli.run, [lifecycle, *options, "--repo-root", str(leaf)])
        try:
            assert arrived.wait(10)
            retry = pool.submit(cli.run, command)
            assert retry.result(timeout=10) == 1
            pending = capsys.readouterr().out
            assert "M1.1: pending" in pending and publication in pending and lifecycle in pending
            assert "feature/rm-thing" in pending and str(leaf) in pending
            assert git(leaf, "rev-parse", "HEAD") == head and git(remote, "rev-parse", "dev") == publication
        finally:
            release.set()
        result = running.result(timeout=30)
    if abort:
        assert result == 0
        assert cli.run(command) == 1
        assert "claim" in capsys.readouterr().err
    else:
        assert result != 0
        summary = leaf / "work/implementation-summary-M1.1.md"
        summary.parent.mkdir(exist_ok=True)
        summary.write_text("Completed implementation.\n")
        assert cli.run(command) == 0 and "M1.1: stamped" in capsys.readouterr().out
    entries = yaml.safe_load(git(remote, "show", "dev:roadmap/decisions.yaml"))["entries"]
    assert len(entries) == 1 and entries[0]["approval"]["effect"]["candidate"] == head


@pytest.mark.parametrize("change", ["competing-stamp", "busy-publication"])
def test_direct_signoff_refuses_when_the_stamp_or_lock_changes_during_confirmation(
    tmp_path, monkeypatch, capsys, change,
):
    from contextlib import ExitStack

    from specy_road.repo_lock import pickup_finish_lock

    leaf = _repo(tmp_path, orchestration=ONE_AI)
    _record(leaf, "opus")
    integration = tmp_path / "integration"
    git(leaf, "worktree", "add", "-q", str(integration), "dev")
    before = git(integration, "rev-parse", "HEAD")
    with ExitStack() as held:
        def answer(_prompt):
            if change == "competing-stamp":
                assert cli.run(["finish-this-task", "--delegated-mark-for-closure", "--repo-root", str(leaf)]) == 0
            else:
                held.enter_context(pickup_finish_lock(leaf, operation="another publication", timeout=0))
            return "y"

        monkeypatch.setattr("sys.stdin.isatty", lambda: True)
        monkeypatch.setattr("builtins.input", answer)
        assert cli.run(["approve-implementation", "M1.1", "--repo-root", str(integration)]) == 1
    refused = capsys.readouterr()
    assert "M1.1" in refused.err and git(integration, "rev-parse", "HEAD") == before
    assert not (integration / "roadmap/decisions.yaml").exists()
    assert _review_state(leaf) == ("approved" if change == "competing-stamp" else "pending")


def test_nested_selection_from_another_claim_and_a_marker_free_clone(tmp_path, monkeypatch, capsys):
    import json
    from tests.support.extracted.grind_status import claim, node
    from tests.support.review import make_layout_finish_repo

    top, leaf = make_layout_finish_repo(tmp_path, "nested")
    prefix = leaf.relative_to(top)
    integration = tmp_path / "integration"
    git(top, "worktree", "add", "-q", str(integration), "dev")
    project = integration / prefix
    chunk_path = project / "roadmap/phases/M1.json"
    chunk = json.loads(chunk_path.read_text())
    chunk["nodes"].append(node("M1.2", status="In Progress"))
    commit_file(project, "roadmap/phases/M1.json", json.dumps(chunk), "add second leaf")
    registry = yaml.safe_load((project / "roadmap/registry.yaml").read_text())
    second = claim("M1.2")
    registry["entries"].append(second)
    commit_file(project, "roadmap/registry.yaml", yaml.safe_dump(registry), "claim second leaf")
    elsewhere = tmp_path / "other leaf"
    git(top, "worktree", "add", "-q", "-b", second["branch"], str(elsewhere), "dev")
    caller = elsewhere / prefix
    commit_file(caller, "src/M1.2.py", "done = True\n", "implement second leaf")
    before = git(top, "rev-parse", "dev")
    summary = leaf / "work/implementation-summary-M1.1.md"
    summary.parent.mkdir(exist_ok=True)
    summary.write_text("Implemented the change.\n")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "accept the unsigned shortfall")
    assert cli.run(["approve-implementation", "--repo-root", str(project)]) == 1
    assert "review status" in capsys.readouterr().err and git(top, "rev-parse", "dev") == before
    with monkeypatch.context() as cancel:
        cancel.setattr("builtins.input", lambda _: "q")
        assert cli.run(["approve-implementation", "--repo-root", str(caller)]) == 0
        assert "M1.2: cancelled" in capsys.readouterr().out and git(top, "rev-parse", "dev") == before
    imported = tmp_path / "checkout of remote claim"
    git(tmp_path, "clone", "-q", "-b", "feature/rm-thing", str(top), str(imported))
    git(imported, "remote", "set-head", "origin", "dev")
    git(imported, "config", "user.name", "Reader")
    git(imported, "config", "user.email", "reader@example.com")
    with monkeypatch.context() as no_confirmation:
        no_confirmation.setattr("builtins.input", lambda _: pytest.fail("a remote copy cannot attest zero reviews"))
        assert cli.run(["approve-implementation", "M1.1", "--repo-root", str(imported / prefix)]) == 1
        assert "review evidence is not readable here" in capsys.readouterr().err
    assert cli.run(["approve-implementation", NODE["node_key"], "--repo-root", str(caller)]) == 0
    assert "M1.1: stamped" in capsys.readouterr().out
    publication = git(top, "rev-parse", "dev")
    assert git(top, "rev-parse", "dev^") == before
    clone = tmp_path / "reader"
    git(tmp_path, "clone", "-q", "-b", "dev", str(top), str(clone))
    git(clone, "remote", "set-head", "origin", "dev")
    git(clone, "config", "user.name", "Reader")
    git(clone, "config", "user.email", "reader@example.com")
    reader = clone / prefix
    assert not (reader / "work/reviews").exists()
    cli.run(["review", "status", "M1.1", "--json", "--repo-root", str(reader)])
    data = json.loads(capsys.readouterr().out)
    assert not data["groups"] and publication in json.dumps(data)
    assert "review evidence is not readable here" in json.dumps(data)
    assert cli.run(["approve-implementation", "M1.1", "--repo-root", str(reader)]) == 1
    reason = capsys.readouterr().err
    assert "review evidence is not readable here" in reason and "feature/rm-thing" in reason
    assert git(clone, "rev-parse", "HEAD") == publication
