"""Review evidence: READY verifier results are checked, and approvals can be required to re-run.

From the "SRE for AI" triage: a claim
the executor declared is reported as such, and a reviewer's "tested" rung can be
made mandatory by policy.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from tests.support.decisions import add_args, run_decisions
from tests.support.milestone import make_milestone_repo
from tests.support.review import commit_file, make_review_repo, review_text, git

from specy_road.bundled_scripts import review_cli
from specy_road.bundled_scripts import review_packet as rp
from specy_road.orchestration_config import parse_orchestration_text
from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.review_target import resolve_target
from tests.support.same.run_651387813ee4 import run

ONE_AI = """version: 1
roster:
  - {id: human, family: human, roles: [coordinator, reviewer]}
  - {id: opus, family: anthropic, roles: [reviewer]}
"""




def _ready(repo: Path, verify: str) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\ncommit: {git(repo, 'rev-parse', 'HEAD')}\n"
        f"base: {git(repo, 'rev-parse', 'dev')}\nchanged_paths: [src/a.py]\n{verify}---\n"
    )


def _status(repo: Path, capsys) -> dict:
    capsys.readouterr()
    code = run("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    st = json.loads(capsys.readouterr().out)["nodes"][0]
    assert code == (0 if st["policy_met"] else 1), st["state"]
    return st


FAILED = "verify:\n  - {cmd: 'false', exit: 1, tail: boom}\n  - {cmd: pytest, exit: 0}\n"
PASSED = "verify:\n  - {cmd: pytest, exit: 0, tail: '9 passed'}\n"


# --- S1: verifier evidence ------------------------------------------------------

def test_status_lists_a_failing_verifier(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    st = _status(repo, capsys)
    assert "READY-exec.md (executor-reported): verifier `false` exited 1" in st["problems"]
    assert not any("pytest" in p for p in st["problems"])


def test_status_lists_missing_verifier_evidence(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, "")
    st = _status(repo, capsys)
    assert "READY-exec.md (executor-reported): no verifier evidence recorded (verify is empty)" in st["problems"]


def test_a_failing_verifier_does_not_change_state(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    assert _status(repo, capsys)["state"] == "in-review"


def test_packet_marks_failing_and_missing_verifiers(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "### `false` → exit 1  **← verifier failed**" in text
    assert "### `pytest` → exit 0\n" in text
    _ready(repo, "")
    assert "**No verifier evidence recorded.**" in rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])


def test_passing_verifiers_add_no_problem(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, PASSED)
    assert not any(p.startswith("READY-") for p in _status(repo, capsys)["problems"])
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "verifier failed" not in text and "No verifier evidence" not in text


# --- S3: policy.reviewer_reruns_required -----------------------------------------

RERUNS_ON = ONE_AI + "policy:\n  reviewer_reruns_required: true\n"
NO_RERUN = "does not count — approved without re-running a command (policy.reviewer_reruns_required)"


def _review(repo: Path, model: str = "opus", rerun: list[str] | None = None, verdict: str = "approve") -> str:
    text = review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict=verdict)
    if rerun:
        text = text.replace("commands_rerun: []", "commands_rerun: " + json.dumps(rerun))
    return text


def _gate(repo: Path, text: str, model: str = "opus"):
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"REVIEW-{model}.md").write_text(text)
    t = resolve_target(repo, "M1.1")
    return evaluate_gate(repo, t.node, t.commit, branch=(t.entry or {}).get("branch"))


def test_reruns_required_rejects_an_approval_without_a_rerun(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    gate = _gate(repo, _review(repo))
    assert not gate.passed and not gate.approvals
    assert f"REVIEW-opus.md: {NO_RERUN}" in gate.problems()


def test_reruns_required_counts_an_approval_with_a_rerun(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    assert _gate(repo, _review(repo, rerun=["pytest"])).passed


def test_reruns_off_counts_as_before(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    assert _gate(repo, _review(repo)).passed


def test_reruns_required_exempts_the_interactive_human_approval(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    assert _gate(repo, _review(repo, model="human"), model="human").passed


def test_review_record_refuses_an_approval_without_a_rerun(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    notes = repo.parent / "notes.md"
    notes.write_text(_review(repo))
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "approve",
                "--file", str(notes), "--repo-root", str(repo)) == 1
    assert "approved without re-running a command" in capsys.readouterr().err
    notes.write_text(_review(repo, rerun=["pytest"]))
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "approve",
                "--file", str(notes), "--repo-root", str(repo)) == 0


def test_validate_checks_the_reruns_key_type() -> None:
    assert parse_orchestration_text(RERUNS_ON)[1] is None
    _data, err = parse_orchestration_text(ONE_AI + "policy:\n  reviewer_reruns_required: 'yes'\n")
    assert err and "reviewer_reruns_required" in err


# --- M3.17: failing READY verifiers gate unless marked pre-existing ----------------


def _review_with_preexisting(repo: Path, *, pre: list[str], verdict: str = "approve") -> str:
    text = _review(repo, verdict=verdict)
    block = "verify_pre_existing: " + json.dumps(pre) + "\n"
    return text.replace("commands_rerun: []\n", "commands_rerun: []\n" + block)


def test_failing_verifier_blocks_even_when_reviews_pass(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    assert _gate(repo, _review(repo)).passed is False
    st = _status(repo, capsys)
    assert not st["policy_met"]
    assert any("verifier `false` exited 1" in p for p in st["problems"])


def test_pre_existing_marker_on_approve_clears_verifier_block(tmp_path: Path, capsys) -> None:
    """Since M9.8 the marker clears the block only once check-pre-existing reproduced it."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    gate = _gate(repo, _review_with_preexisting(repo, pre=["false"]))
    assert "READY-exec.md (executor-reported): verifier `false` exited 1 (unverified)" in gate.problems()
    assert run("review", "check-pre-existing", "M1.1", "--repo-root", str(repo)) == 0
    st = _status(repo, capsys)
    assert st["policy_met"]
    assert not any("verifier `false`" in p for p in st["problems"])


def test_pre_existing_marker_on_block_is_ignored(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    text = _review_with_preexisting(repo, pre=["false"], verdict="block")
    gate = _gate(repo, text)
    assert not gate.passed
    assert gate.blocks
    assert any("verifier `false` exited 1" in p for p in gate.problems())


def test_no_ready_file_does_not_add_verifier_problems(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    assert _gate(repo, _review(repo)).passed
    st = _status(repo, capsys)
    assert st["policy_met"]
    assert not any("verifier" in p for p in st["problems"])


def test_empty_verify_is_reported_but_does_not_block_with_an_approval(
    tmp_path: Path, capsys
) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, "")
    assert _gate(repo, _review(repo)).passed
    st = _status(repo, capsys)
    assert st["policy_met"]
    assert "READY-exec.md (executor-reported): no verifier evidence recorded (verify is empty)" in st["problems"]


# --- M9.4: executor blocked_on ---------------------------------------------------


BLOCKED_ON = (
    "blocked_on:\n"
    "  - {acceptance: A1, reason: would require weakening an existing test}\n"
    "  - {acceptance: A2, reason: baseline cap too low}\n"
)


def _ready_blocked(repo: Path) -> None:
    _ready(repo, PASSED + BLOCKED_ON)


def test_handoff_status_executor_blocked_lists_entries_and_exits_one(
    tmp_path: Path, capsys
) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready_blocked(repo)
    capsys.readouterr()
    code = run("handoff", "status", "M1.1", "--repo-root", str(repo))
    out = capsys.readouterr().out
    assert code == 1
    assert "executor_blocked" in out
    assert "A1: would require weakening an existing test" in out
    assert "A2: baseline cap too low" in out


def test_handoff_status_executor_blocked_json(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready_blocked(repo)
    capsys.readouterr()
    code = run("handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    st = json.loads(capsys.readouterr().out)["nodes"][0]
    assert code == 1
    assert st["state"] == "executor_blocked"
    assert st["executor_blocked"] == [
        "A1: would require weakening an existing test",
        "A2: baseline cap too low",
    ]


def test_executor_blocked_keeps_gate_unmet_even_with_approval(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready_blocked(repo)
    gate = _gate(repo, _review(repo))
    assert not gate.passed
    assert any("blocked on A1" in p for p in gate.problems())
    assert any("blocked on A2" in p for p in gate.problems())


def test_a_stale_blocked_ready_does_not_block_a_later_commit(tmp_path: Path, capsys) -> None:
    """blocked_on binds to the READY commit: a later implementation commit is judged on its own."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready_blocked(repo)
    commit_file(repo, "src/b.py", "b = 1\n", "address the block")
    gate = _gate(repo, _review(repo))
    assert gate.passed, gate.problems()
    assert not any("blocked on" in p for p in gate.problems())
    st = _status(repo, capsys)
    assert st["state"] == "approved" and st["executor_blocked"] == []


def test_executor_blocked_outranks_a_reviewer_block_and_escalation(tmp_path: Path, capsys) -> None:
    """A3 holds even when a counted review blocks and the loop is escalated; both stay reported."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI + "policy: {escalate_review_rounds: 1}\n")
    notes = repo.parent / "notes.md"
    text = review_text(git(repo, "rev-parse", "HEAD"), model="opus", verdict="block", a1="fail")
    front, _body = text.rsplit("---\n", 1)
    notes.write_text(front + "---\n" + "round 1: the heading case still warns\n")
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "block",
                "--file", str(notes), "--repo-root", str(repo)) == 0
    _ready_blocked(repo)
    st = _status(repo, capsys)
    assert st["state"] == "executor_blocked"
    assert st["executor_blocked"] == [
        "A1: would require weakening an existing test",
        "A2: baseline cap too low",
    ]
    assert st["escalation"] is not None
    assert [r["verdict"] for r in st["reviews"]] == ["block"]


# --- M16.8.36: a criterion only the owner can settle ----------------------------

TWO_AI = ONE_AI + "  - {id: sol, family: openai, roles: [reviewer]}\n"
REASON = "needs a GPU the leaf does not have"
OWNER = f"owner-decision A2: {REASON}"
DISPUTE = {"reviewer": "opus", "acceptance": "A2", "reason": REASON, "next_actor": "owner"}
DISPUTE_LINE = f"criterion dispute: M1.1 A2, filed by opus: {REASON}; next actor: owner"


def _file(repo: Path, capsys, *, model: str = "opus", verdict: str = "block",
          changes: tuple = (OWNER,), a2: str = "fail") -> tuple[int, str]:
    """``review record`` of a record whose ``required_changes`` are ``changes``;
    ``(exit, stderr)``."""
    notes = repo.parent / f"notes-{model}.md"
    notes.write_text(review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict=verdict,
                                 acceptance={"A1": "pass", "A2": a2},
                                 required_changes=list(changes)))
    capsys.readouterr()
    code = run("review", "record", "M1.1", "--model", model, "--verdict", verdict,
               "--file", str(notes), "--repo-root", str(repo))
    return code, capsys.readouterr().err


@pytest.mark.parametrize("changes", [
    (OWNER,),
    (OWNER, "Cover the empty roster"),
    ("Owner-decision A9: not the reserved token, so ordinary text",),
])
def test_review_record_files_an_owner_decision_beside_ordinary_changes(
        tmp_path: Path, capsys, changes) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    code, err = _file(repo, capsys, changes=changes)
    assert code == 0, err
    st = _status(repo, capsys)
    assert st["criterion_disputes"] == ([DISPUTE] if changes[0] == OWNER else [])


NOT_THE_FORM = "is not `owner-decision A<n>: <reason>`"


@pytest.mark.parametrize(("changes", "a2", "verdict", "why"), [
    (("owner-decision: needs a GPU",), "fail", "block", NOT_THE_FORM),
    (("owner-decision A2 needs a GPU",), "fail", "block", NOT_THE_FORM),
    (("owner-decision A9: needs a GPU",), "fail", "block", "A9 is not in the brief"),
    (("owner-decision A2:   ",), "fail", "block", "gives no reason"),
    ((OWNER,), "pass", "block", "A2 is marked 'pass', not 'fail'"),
    ((OWNER,), "n/a", "block", "A2 is marked 'n/a', not 'fail'"),
    ((OWNER,), "pass", "approve", "approve with required_changes listed; use block"),
])
def test_review_record_refuses_a_bad_owner_decision_and_keeps_the_record(
        tmp_path: Path, capsys, changes, a2, verdict, why) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    assert _file(repo, capsys, changes=("Cover the empty roster",))[0] == 0
    before = (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").read_bytes()
    code, err = _file(repo, capsys, changes=changes, a2=a2, verdict=verdict)
    assert code == 1 and why in err
    assert (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").read_bytes() == before


def test_review_record_refuses_an_owner_decision_on_a_milestone(tmp_path: Path, capsys) -> None:
    repo = make_milestone_repo(tmp_path, orchestration=TWO_AI)
    data = {"node_id": "M2", "model": "sol", "date": "2026-11-02", "verdict": "block",
            "commit": git(repo, "rev-parse", "dev"), "acceptance": {},
            "findings": {"correctness": [], "regression": [], "boundary": [],
                         "test_integrity": []},
            "commands_rerun": [], "required_changes": ["owner-decision A1: no such input"],
            "fresh_session": True, "authored_fix": False, "is_coordinator": False}
    notes = tmp_path / "notes.md"
    notes.write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\nnotes\n")
    assert run("review", "record", "M2", "--model", "sol", "--verdict", "block",
               "--file", str(notes), "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert "an `owner-decision` entry belongs to a leaf's review, not a milestone's" in err
    assert not (reviews_dir(repo, "M2") / "REVIEW-sol.md").exists()


def _close_ordinary_question(repo: Path) -> None:
    assert run_decisions(add_args(repo, "--id", "D1")) == 0
    close = ["decisions", "close", "D1", "--answer", "json", "--repo-root", str(repo)]
    assert run_decisions(close) == 0


@pytest.mark.parametrize("case", ["no budget", "beside an approval", "after a closed question"])
def test_status_names_the_live_dispute_and_the_gate_stays_held(
        tmp_path: Path, capsys, case) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_AI)
    assert _file(repo, capsys)[0] == 0
    if case == "beside an approval":
        assert _file(repo, capsys, model="sol", verdict="approve", changes=(), a2="pass")[0] == 0
    if case == "after a closed question":
        _close_ordinary_question(repo)
    st = _status(repo, capsys)
    assert st["state"] == "blocked" and not st["policy_met"] and "fix_round_budget" not in st
    assert st["criterion_disputes"] == [DISPUTE]
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) == 1
    assert DISPUTE_LINE in capsys.readouterr().out


@pytest.mark.parametrize(("policy", "state"), [
    ("policy: {max_fix_rounds: 1}\n", "fix_round_budget_spent"),
    ("policy: {escalate_review_rounds: 1}\n", "escalated"),
    ("", "executor_blocked"),
])
def test_a_dispute_keeps_the_state_precedence(tmp_path: Path, capsys, policy, state) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_AI + policy)
    assert _file(repo, capsys)[0] == 0
    if state == "executor_blocked":
        _ready_blocked(repo)
    st = _status(repo, capsys)
    assert st["state"] == state and st["criterion_disputes"] == [DISPUTE]


def _hand_written(repo: Path, model: str, a2: str) -> None:
    text = review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict="block",
                       acceptance={"A1": "pass", "A2": a2}, required_changes=[OWNER])
    (reviews_dir(repo, "M1.1") / f"REVIEW-{model}.md").write_text(text)


@pytest.mark.parametrize("case", ["stale", "not counting", "settled", "passing A#"])
def test_records_that_are_not_live_supply_no_dispute(
        tmp_path: Path, capsys, monkeypatch, case) -> None:
    monkeypatch.delenv("SPECY_ROAD_ORCHESTRATION_ROLE", raising=False)   # the manual coordinator
    repo = make_review_repo(tmp_path, orchestration=TWO_AI)
    assert _file(repo, capsys)[0] == 0
    if case == "stale":
        commit_file(repo, "src/b.py", "b = 1\n", "a later commit")
    if case == "not counting":   # grok is not on the roster
        (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").unlink()
        _hand_written(repo, "grok", "fail")
    if case == "settled":
        assert run("review", "operator-decision", "M1.1", "--decision", "approve",
                   "--quote", "approved", "--session", "s-1", "--repo-root", str(repo)) == 0
    if case == "passing A#":
        _hand_written(repo, "opus", "pass")
    st = _status(repo, capsys)
    assert st["criterion_disputes"] == []
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) in (0, 1)
    assert "criterion dispute" not in capsys.readouterr().out


def test_a_hand_written_blocked_ready_at_the_base_commit_reports_executor_blocked(
        tmp_path: Path, capsys) -> None:
    """The pickup check's hand-off: nothing committed on the branch, and the READY written by
    hand from the template."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    git(repo, "reset", "-q", "--hard", "dev")
    base = git(repo, "rev-parse", "dev")
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\ncommit: '{base}'\n"
        f"base: '{base}'\nchanged_paths: []\n"
        f"blocked_on:\n  - {{acceptance: A2, reason: {REASON}}}\n---\n")
    st = _status(repo, capsys)
    assert st["state"] == "executor_blocked"
    assert st["executor_blocked"] == [f"A2: {REASON}"]
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) == 1
    out = capsys.readouterr().out
    assert "M1.1: executor_blocked" in out and f"A2: {REASON}" in out
