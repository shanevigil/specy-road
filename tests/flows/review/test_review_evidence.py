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

from specy_road import cli
from specy_road.orchestration.records.decisions import committed_decisions
from tests.support.extracted.grind_status import branch_with, claim, node

from tests.support.extracted.review_defer import human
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

    _gate(repo, _review(repo, verdict="pass"))
    git(repo, "checkout", "-q", "dev")
    options = ["--repo-root", str(repo), "--json"]
    assert cli.run(["review", "status", "M1.1", *options]) == 1
    scoped = json.loads(capsys.readouterr().out)
    assert not scoped["groups"]
    assert "READY-exec.md (executor-reported): verifier `false` exited 1" in scoped["nodes"][0]["problems"]


@pytest.mark.parametrize("selection", [("M1.2",), ()], ids=["childless-milestone", "all-claims"])
def test_only_the_outstanding_leaf_offer_can_be_published(tmp_path, capsys, selection):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    git(repo, "checkout", "-q", "dev")
    chunk = "roadmap/phases/M1.json"
    graph = json.loads((repo / chunk).read_text())
    graph["nodes"].append(node("M1.2", typ="milestone", status="In Progress"))
    commit_file(repo, chunk, json.dumps(graph), "Add a childless milestone")
    registry = "roadmap/registry.yaml"
    claims = yaml.safe_load((repo / registry).read_text())
    new_claim = claim("M1.2")
    claims["entries"].append(new_claim)
    commit_file(repo, registry, yaml.safe_dump(claims), "Claim M1.2")
    branch_with(repo, new_claim["codename"], path="src/M1.2.py")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "rebase", "-q", "dev")
    _ready(repo, FAILED)
    _gate(repo, _review(repo, verdict="pass"))
    git(repo, "checkout", "-q", "dev")
    options = ["--repo-root", str(repo), "--json"]
    cli.run(["review", "status", *selection, *options])
    card, = json.loads(capsys.readouterr().out)["groups"]
    assert [item["material"]["node"] for item in card["request"]["items"]] == ["M1.2"]
    assert cli.run([*card["argv"][1:], "--quote", "I approve", "--session", "turn 1"]) == 1
    assert "M1.2: pending" in capsys.readouterr().out
    receipt, = committed_decisions(repo, "dev")["entries"]
    assert receipt["node"] == "M1.2" and receipt["approval"]["request_digest"] == card["request_digest"]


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
NO_RERUN = "does not count — passed without re-running a command (policy.reviewer_reruns_required)"


INSPECTION = {"kind": "inspection", "description": "Read the packet"}
ATTEMPT = {"kind": "attempted", "command": "pytest", "reason": "Shell refused"}


def _review(repo: Path, model: str = "opus", verdict: str = "approve", **fields) -> str:
    return review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict=verdict, **fields)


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


@pytest.mark.parametrize("code", [0, 7])
def test_reruns_required_counts_an_approval_with_a_rerun(tmp_path: Path, capsys, code: int) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    entry = {"kind": "executed", "command": "pytest", "exit_code": code}
    assert _gate(repo, _review(repo, command_evidence=[entry])).passed
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) == 0
    assert f"exit {code}" in capsys.readouterr().out


@pytest.mark.parametrize("entries", [[], [ATTEMPT], [INSPECTION, ATTEMPT]])
def test_reruns_off_counts_as_before(tmp_path: Path, capsys, entries: list) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    notes = tmp_path / "notes.md"
    notes.write_text(_review(repo, command_evidence=entries))
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "pass",
               "--file", str(notes), "--repo-root", str(repo)) == 0
    status = _status(repo, capsys)
    assert status["policy_met"]
    counts = status["reviews"][0]["evidence_counts"]
    assert (counts["inspections"], counts["attempts"], counts["executions"]) == (
        entries.count(INSPECTION), entries.count(ATTEMPT), 0)
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) == 0
    output = capsys.readouterr().out
    assert f"{entries.count(INSPECTION)} inspection" in output
    assert f"{entries.count(ATTEMPT)} attempt" in output and "0 executions" in output


@pytest.mark.parametrize("fields", [
    {"exit_code": True}, {"exit_code": "0"}, {"exit_code": 0.0}, {"exit_code": 0.5}, {},
    {"command": "", "exit_code": 0},
])
def test_invalid_execution_cannot_satisfy_the_gate(tmp_path: Path, fields: dict) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    entry = {"kind": "executed", "command": "pytest", **fields}
    assert not _gate(repo, _review(repo, command_evidence=[entry])).passed

    permissive = make_review_repo(tmp_path / "policy-off", orchestration=ONE_AI)
    notes = tmp_path / "notes.md"
    notes.write_text(_review(permissive, command_evidence=[entry]))
    assert run("review", "record", "M1.1", "--model", "opus", "--verdict", "pass",
               "--file", str(notes), "--repo-root", str(permissive)) == 1
    assert not (reviews_dir(permissive, "M1.1") / "REVIEW-opus.md").exists()


def test_old_human_record_cannot_satisfy_reruns_required(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    assert not _gate(repo, _review(repo, model="human"), model="human").passed


@pytest.mark.parametrize("verdict", ["approve", "pass"])
def test_review_record_refuses_an_approval_without_a_rerun(
        tmp_path: Path, capsys, verdict: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=RERUNS_ON)
    notes = repo.parent / "notes.md"
    args = ("review", "record", "M1.1", "--model", "opus", "--verdict", verdict,
            "--file", str(notes), "--repo-root", str(repo))
    notes.write_text(_review(repo, verdict=verdict))
    assert run(*args) == 1
    assert "passed without re-running a command" in capsys.readouterr().err
    notes.write_text(_review(repo, verdict=verdict, command_evidence=[INSPECTION, ATTEMPT]))
    assert run(*args) == 1
    error = capsys.readouterr().err
    assert "needs a classified execution" in error and "0 executions" in error
    execution = {"kind": "executed", "command": "pytest", "exit_code": 7}
    notes.write_text(_review(repo, verdict=verdict, command_evidence=[execution]))
    assert run(*args) == 0
    assert _status(repo, capsys)["policy_met"]
    assert cli.run(["finish-this-task", "--delegated-mark-for-closure",
                    "--allow-missing-summary", "--repo-root", str(repo)]) == 0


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


@pytest.mark.parametrize("verdict", ["approve", "pass"])
def test_pre_existing_marker_on_approve_clears_verifier_block(
        tmp_path: Path, capsys, verdict: str) -> None:
    """Since M9.8 the marker clears the block only once check-pre-existing reproduced it."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _ready(repo, FAILED)
    gate = _gate(repo, _review_with_preexisting(repo, pre=["false"], verdict=verdict))
    assert "READY-exec.md (executor-reported): verifier `false` exited 1 (unverified)" in gate.problems()
    assert run("review", "check-pre-existing", "M1.1", "--repo-root", str(repo)) == 0
    st = _status(repo, capsys)
    assert st["policy_met"]
    assert not any("verifier `false`" in p for p in st["problems"])


@pytest.mark.parametrize("policy", [ONE_AI, RERUNS_ON])
def test_pre_existing_marker_on_block_is_ignored(tmp_path: Path, policy: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=policy)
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


def test_owner_decision_filing_preserves_the_counted_record_on_refusal(tmp_path, capsys):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    tip = git(repo, "rev-parse", "HEAD")
    notes = tmp_path / "candidate.md"
    argv = ("review", "record", "M1.1", "--model", "opus", "--file", str(notes), "--repo-root", str(repo))
    reason = "the signed input is unavailable"
    changes = [f"owner-decision A2: {reason}", "Correct the path"]
    candidate = dict(acceptance={"A1": "pass", "A2": "fail"}, required_changes=changes)
    notes.write_text(review_text(tip, model="opus", verdict="block", **candidate))
    assert run(*argv, "--verdict", "block") == 0
    filed = reviews_dir(repo, "M1.1") / "REVIEW-opus.md"
    original = filed.read_bytes()
    assert _status(repo, capsys)["criterion_disputes"] == [
        {"reviewer": "opus", "acceptance": "A2", "reason": reason, "next_actor": "owner"}]
    assert run("review", "status", "M1.1", "--repo-root", str(repo)) == 1
    output = capsys.readouterr().out
    assert "M1.1" in output and f"opus requests an owner decision on A2: {reason}" in output
    for entry, outcome, verdict in [
        ("owner-decision", "fail", "block"), ("owner-decision A3: reason", "fail", "block"),
        ("owner-decision A2:  ", "fail", "block"), (changes[0], "pass", "block"),
        (changes[0], "n/a", "block"), (changes[0], "pass", "approve"),
    ]:
        notes.write_text(review_text(tip, model="opus", verdict=verdict, required_changes=[entry],
                                     acceptance={"A1": "pass", "A2": outcome}))
        assert run(*argv, "--verdict", verdict) != 0
        assert filed.read_bytes() == original
    # The gate still reads hand-edited records and checks reviewer eligibility and the failed criterion.
    filed.write_text(review_text(tip, model="opus", verdict="block", required_changes=changes))
    assert _status(repo, capsys)["criterion_disputes"] == []
    unrostered = filed.with_name("REVIEW-off-roster.md")
    unrostered.write_text(review_text(tip, model="off-roster", verdict="block", **candidate))
    assert _status(repo, capsys)["criterion_disputes"] == []
    ordinary = ["Explain owner-decision in the guide", "Owner-decision A2: ordinary text"]
    notes.write_text(review_text(tip, model="opus", verdict="block", required_changes=ordinary))
    assert run(*argv, "--verdict", "block") == 0
    assert _status(repo, capsys)["criterion_disputes"] == []


def test_pickup_block_at_base_needs_no_implementation_commit(tmp_path, capsys):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    git(repo, "reset", "--hard", "dev")
    _ready(repo, BLOCKED_ON)
    handoff = reviews_dir(repo, "M1.1") / "READY-exec.md"
    handoff.write_text(handoff.read_text().replace("changed_paths: [src/a.py]", "changed_paths: []"))
    for opts in ([], ["--json"]):
        assert run("review", "status", "M1.1", "--repo-root", str(repo), *opts) == 1
        out = capsys.readouterr().out
        assert "executor_blocked" in out and "A2: baseline cap too low" in out


def test_reserved_change_refused_on_milestone_with_failed_criterion(tmp_path, capsys):
    from tests.support.milestone import chunk_path, make_milestone_repo

    repo = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    chunk = chunk_path(repo)
    graph = json.loads(chunk.read_text())
    graph["nodes"][0]["acceptance"] = ["Integrated result"]
    tip = commit_file(repo, str(chunk.relative_to(repo)), json.dumps(graph), "set milestone criterion")
    record = tmp_path / "notes.md"
    record.write_text(review_text(tip, node_id="M2", model="opus", verdict="block",
                                  acceptance={"A1": "fail"}, required_changes=["owner-decision A1: missing input"]))
    assert run("review", "record", "M2", "--model", "opus", "--file", str(record),
               "--verdict", "block", "--repo-root", str(repo)) == 1
    assert "for a failed acceptance item on a blocked leaf" in capsys.readouterr().err


def test_settled_owner_dispute_no_longer_needs_a_decision(tmp_path, capsys):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    commit_file(repo, "work/implementation-summary-M1.1.md", "## Summary\nDid it.\nAll of it.\n", "summary")
    tip = commit_file(repo, "src/a.py", "print('b')\n", "edit")
    findings = {"correctness": ["src/a.py:1 prints b"], "regression": [], "boundary": [], "test_integrity": []}
    text = review_text(tip, model="opus", verdict="block", a1="fail", findings=findings,
                       required_changes=["owner-decision A1: input unavailable"])
    assert _gate(repo, text).blocks
    person = "A person decides, in their own terminal, with the command below. Their own words are required."
    short = f"What changed: work/implementation-summary-M1.1.md at {tip[:12]}, 3 lines (review status --full prints it)"
    shown = {}
    for extra in ("", "--full", "--decision=accept-with-limits"):
        capsys.readouterr()
        assert run("review", "status", "M1.1", *extra.split(), "--repo-root", str(repo)) == 1
        shown[extra] = out = capsys.readouterr().out
        assert "Confirm with" not in out   # an agent may be reading: the person's step, never the prompt's answer
        assert 0 < out.index(f"opus @ {tip}: correctness: src/a.py:1 prints b") < out.index("What changed: ")   # findings first
    assert short in shown[""] and "Did it." not in shown[""] and person in shown[""]
    assert "What changed: ## Summary\nDid it.\nAll of it.\n" in shown["--full"] and person in shown["--full"]
    limited = shown["--decision=accept-with-limits"]   # its quoted command has no prompt: only the confirm line goes
    assert short in limited and person not in limited and "Selected offer digest: " in limited
    assert "approve-implementation M1.1 --with-limits --expect " in limited and "Effect: record accept-with-limits" in limited
    assert cli.run(["grind-session", "--status", "--json", "--until", "M1.1", "--repo-root", str(repo)]) == 0
    card = "\n".join(json.loads(capsys.readouterr().out)["groups"][0]["lines"])   # grind and GUI text is unchanged
    assert "Did it.\nAll of it." in card and "Confirm with accept followed by your words, or q to cancel." in card
    assert card.index("What changed: ") < card.index(f"opus @ {tip}: ")
    assert run("review", "operator-decision", "M1.1", "--decision", "approve", "--session", "chat",
               "--expect", "stale", "--quote", "accept this commit", "--repo-root", str(repo)) == 1
    out, err = capsys.readouterr()   # the coordinator's transcription path: the same card, in an agent's log
    assert "the request digest differs" in err and person in out and "Confirm with" not in out
    before = git(repo, "rev-parse", "dev")
    assert run("review", "operator-decision", "M1.1", "--decision", "approve", "--session", "chat",
               "--quote", "accept this commit", "--repo-root", str(repo)) == 1
    refusal = capsys.readouterr().err
    assert "--expect" in refusal and "specy-road review status M1.1" in refusal
    assert git(repo, "rev-parse", "dev") == before
    assert run("review", "status", "M1.1", "--json", "--repo-root", str(repo)) == 1
    digest = json.loads(capsys.readouterr().out)["groups"][0]["request_digest"]
    assert run("review", "operator-decision", "M1.1", "--decision", "approve", "--session", "chat",
               "--expect", digest, "--quote", "accept this commit", "--repo-root", str(repo)) == 0
    st = _status(repo, capsys)
    assert st["policy_met"] and st["criterion_disputes"] == []


def test_deferred_dispute_clears_after_spent_budget(tmp_path, capsys, human):
    from tests.support.extracted.review_defer import BUDGET, forge_closed_deferral, item, two_fail_round
    from tests.support.extracted.review_rca import ROSTER, block_round

    repo = make_review_repo(tmp_path, orchestration=ROSTER + BUDGET)
    block_round(repo, 1)
    two_fail_round(repo, 2, correctness=False)
    head = git(repo, "rev-parse", "HEAD")
    review = reviews_dir(repo, "M1.1") / "REVIEW-opus.md"
    review.write_text(review.read_text().replace("- fix\n", "- 'owner-decision A1: CRLF input unavailable'\n"))
    before = _status(repo, capsys)
    assert before["state"] == "fix_round_budget_spent" and before["criterion_disputes"]
    forge_closed_deferral(repo, [item(head)])
    entry, = committed_decisions(repo, git(repo, "rev-parse", "dev"))["entries"]
    assert (entry["kind"], entry["status"]) == ("decision", "closed")
    assert {"channel", "decided_by", "approval"}.isdisjoint(entry)
    capsys.readouterr()
    assert cli.run(["review", "status", "M1.1", "--json", "--repo-root", str(repo)]) == 1
    status, = json.loads(capsys.readouterr().out)["nodes"]
    assert status["commit"] == head
    opus, = [r for r in status["reviews"] if r["model"] == "opus"]
    assert (opus["verdict"], opus["counted"]) == ("block", True)
    assert status["criterion_disputes"] == before["criterion_disputes"]
    assert cli.run(["decisions", "accept-deferral", "M1.1", "--rca", "RCA-2.md",
                    "--repo-root", str(repo)]) == 0
    assert _status(repo, capsys)["criterion_disputes"] == []


def test_one_block_has_the_same_digest_for_mark_status_and_pm(tmp_path, monkeypatch, capsys):
    import shlex

    pytest.importorskip("fastapi")
    from specy_road.bundled_scripts import mark_implementation_reviewed
    from tests.support.extracted.gui_app_pm_decisions import (
        approve, block, client, layout, leaf_offer, ledger_at,
    )
    from tests.support.same.exit_a673d831c5ea import exit_fn

    project = layout(tmp_path, monkeypatch, remote=False)
    block(project)
    assert run("review", "status", "M1.1", "--json", "--repo-root", str(project.run)) == 1
    group, = json.loads(capsys.readouterr().out)["groups"]
    digest = group["request_digest"]
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "q")
    args = ["--allow-missing-summary", "--repo-root", str(project.leaf), "--expect", digest]
    assert exit_fn(mark_implementation_reviewed.main, args) == 0
    command, = (line for line in capsys.readouterr().out.splitlines()
                if line.startswith("specy-road approve-implementation "))
    words = shlex.split(command)
    assert words[words.index("--expect") + 1] == digest

    pm = client()
    response = approve(pm, leaf_offer(pm))
    assert response.status_code == 200, response.text
    entry = ledger_at(project, response.json()["integration_commit"])[response.json()["id"]]
    assert entry["approval"]["request_digest"] == digest


def test_person_signoff_leaves_human_criterion_and_later_block_open(tmp_path, capsys):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    git(repo, "checkout", "-q", "dev")
    path = "roadmap/phases/M1.json"
    graph = json.loads((repo / path).read_text())
    graph["nodes"][0]["acceptance"][-1] = "human: approve the final wording"
    commit_file(repo, path, json.dumps(graph), "Add a criterion for a person")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "rebase", "-q", "dev")
    (repo / "work").mkdir(exist_ok=True)
    (repo / "work/implementation-summary-M1.1.md").write_text("## Summary\nImplemented.\n")
    gate = _gate(repo, _review(repo, verdict="pass", acceptance={"A1": "pass", "A2": "n/a"}))
    assert gate.passed, gate.problems()
    cli.run(["review", "status", "M1.1", "--repo-root", str(repo), "--json"])
    card, = json.loads(capsys.readouterr().out)["groups"]
    assert cli.run([*card["argv"][1:], "--quote", "I approve this change", "--session", "turn 9"]) == 0
    receipt, = committed_decisions(repo, "dev")["entries"]
    assert receipt["approval"]["action"] == "leaf-signoff"
    assert cli.run(["finish-this-task", "--repo-root", str(repo)]) == 1
    assert "no person's decision: A2" in capsys.readouterr().err
    later = _gate(repo, review_text(resolve_target(repo, "M1.1").commit, model="opus", verdict="block",
                                    acceptance={"A1": "fail", "A2": "n/a"}))
    assert later.blocks, later.problems()
    assert cli.run(["review", "status", "M1.1", "--json", "--repo-root", str(repo)]) == 1
    shown = json.loads(capsys.readouterr().out)
    assert not shown["nodes"][0]["policy_met"]
    offers = [item for group in shown["groups"] for item in group["request"]["items"]]
    assert any(item["action"] == "leaf-outcome" and item["effect"]["blocks"] for item in offers)
    assert any("opus" in problem and "block" in problem for problem in shown["nodes"][0]["problems"])
    assert committed_decisions(repo, "dev")["entries"] == [receipt]


@pytest.mark.parametrize("quote", ["decline", "looks good", "accept"])
def test_unconfirmed_transcription_refuses_without_publishing(tmp_path, capsys, quote):
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    opts = ["--repo-root", str(repo)]
    cli.run(["review", "status", "M1.1", "--json", *opts])
    group, = json.loads(capsys.readouterr().out)["groups"]
    before = git(repo, "show-ref")
    assert cli.run([*group["argv"][1:], "--quote", quote, "--session", "turn 9"]) == 1
    assert "displayed" in capsys.readouterr().err
    assert git(repo, "show-ref") == before
