"""A leaf's review policy is pinned at claim (M21.30, CR1): the CR1 sequence as a table.

The claim is pickup's registration commit on ``dev`` carrying the ``Review-policy:`` trailer; the feature branch
is rebased onto it, as pickup branches from it. Policy changes are then committed on ``dev`` (the integration
branch the gate reads), as the CR1 executor did.
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
import yaml

from tests.review_delegate_helpers import delegate_repo, set_steps, verdict_step
from tests.support.review import NODE, commit_file, make_review_repo, review_text, git
from tests.support.extracted.review_gate import TWO_FAMILIES

from specy_road import cli
from specy_road.bundled_scripts import finish_task, mark_implementation_reviewed, review_cli
from specy_road.operator_decision import canonical_digest
from specy_road.orchestration.records.decisions import committed_decisions
from specy_road.registration_pickup_commit import registration_commit_message
from specy_road.roadmap_load import load_roadmap
from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.review_policy_pin import ACCEPTANCE_NAME, pin_of, pin_problem, pinned_message, policy_digest
from tests.support.same.exit_a673d831c5ea import exit_fn
from tests.support.same.gate_9f3572d00caf import gate as gate_fn
from tests.support.extracted.review_policy_pin import SUBJECT, fixture_digest, seed_legacy_receipt

ORCH = "roadmap/orchestration.yaml"
WORKFLOW = "roadmap/git-workflow.yaml"
#: CR1: an executor-only roster entry gains the reviewer role on the integration branch after the claim.
CR1_ROSTER = TWO_FAMILIES.replace("{id: composer, family: cursor, roles: [executor]}",
                                  "{id: composer, family: cursor, roles: [executor, reviewer]}")
KEYED = TWO_FAMILIES.replace("{id: opus, family: anthropic, roles: [reviewer]}",
                             "{id: opus, family: anthropic, roles: [reviewer], public_key: 'ssh-ed25519 AAAAone'}")
SWITCH_OFF = "version: 1\nintegration_branch: dev\nremote: origin\nrequire_implementation_review_before_finish: false\n"


def _claim(repo: Path, message: str | None = None) -> None:
    """Pickup's registration commit on ``dev`` (pinned by default), then the feature branch on top of it."""
    git(repo, "checkout", "-q", "dev")
    git(repo, "commit", "-q", "--allow-empty", "-m", message or pinned_message(repo, SUBJECT))
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "rebase", "-q", "dev")


def _write(path: Path, content: str | bytes | None) -> None:
    """``content`` at ``path``; ``None`` puts a directory there instead (a file that cannot be read as one)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        path.unlink(missing_ok=True)
        path.mkdir()
        (path / "x").write_text("x")
    else:
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))


def _on_dev(repo: Path, rel: str, content: str | bytes | None, *, merge: bool = False) -> None:
    git(repo, "checkout", "-q", "dev")
    _write(repo / rel, content)
    git(repo, "add", "-A", "--", rel)
    git(repo, "commit", "-qm", f"chore: edit {rel}")
    git(repo, "checkout", "-q", "feature/rm-thing")
    if merge:
        git(repo, "rebase", "-q", "dev")


def _approve(repo: Path) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    for model in ("opus", "sol"):
        (d / f"REVIEW-{model}.md").write_text(review_text(git(repo, "rev-parse", "HEAD"), model=model))


def _repo(tmp_path: Path, orchestration: str = TWO_FAMILIES, *, pin: str | None = None) -> Path:
    repo = make_review_repo(tmp_path, orchestration=orchestration)
    (repo / "work").mkdir()
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Summary\nDid it.\n")
    _claim(repo, pin)
    return repo






def _accept(repo: Path, monkeypatch, *, tty: bool, typed: str = "accept") -> int:
    return _run_review(monkeypatch, ["review", "accept-policy", "M1.1", "--repo-root", str(repo)], tty=tty, typed=typed)


def _tree(repo: Path) -> tuple[str, str, str]:
    return (git(repo, "rev-parse", "HEAD"), (repo / "roadmap" / "registry.yaml").read_text(),
            (repo / "roadmap" / "phases" / "M1.json").read_text())


def test_claim_pins_the_policy_at_head_and_keeps_the_subject(tmp_path: Path) -> None:
    orchestration = TWO_FAMILIES.replace("policy: {", "policy: {max_workers: 4, ")
    repo = _repo(tmp_path, orchestration)
    head = git(repo, "rev-parse", "dev^")
    subject, _, rest = git(repo, "log", "-1", "--format=%B", "dev").partition("\n")
    expected = fixture_digest(TWO_FAMILIES)
    assert subject == SUBJECT
    assert fixture_digest(orchestration) != expected
    assert rest.strip() == f"Review-policy: sha256:{expected} at {head}"
    assert pin_of(repo, "thing", "HEAD") == (expected, head)



@pytest.mark.parametrize("historical", [False, True])
def test_pickup_and_finish_on_release_with_scalar_main(tmp_path, monkeypatch, capsys, historical):
    from tests.support.pickup import FEATURE, make_pickup_project, run_pickup, run_specy_road

    repo = make_pickup_project(tmp_path, "require_implementation_review_before_finish: true\n")
    rules = ("version: 1\nroster:\n  - {id: opus, family: anthropic, roles: [reviewer]}\n"
             "policy: {reviewers_required: 1}")
    scheduled = rules.replace("policy: {", "policy: {max_workers: 4, ")
    claimed_at = commit_file(repo, ORCH, scheduled, "configure review and capacity")
    git(repo, "checkout", "-qb", "release")
    git(repo, "push", "-qu", "origin", "main", "release")
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "release")
    pickup = run_pickup(repo)
    assert pickup.returncode == 0, pickup.stderr
    body = git(repo, "log", "-1", "--format=%B", "release")
    subject = registration_commit_message("leaf-one", include_ci_skip=True)
    assert body == f"{subject}\n\nReview-policy: sha256:{fixture_digest(rules)} at {claimed_at}"
    if historical:
        # Recreate the registration written by a client that hashed every committed field.
        raw = body.replace(fixture_digest(rules), fixture_digest(scheduled))
        registration = git(repo, "commit-tree", "release^{tree}", "-p", "release", "-m", raw)
        git(repo, "branch", "-f", "release", registration)
        git(repo, "checkout", "-q", "-B", FEATURE, registration)
    git(repo, "push", "-q", "origin", "release")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "release")
    capacity = scheduled.replace("max_workers: 4", "max_workers: 6")
    commit_file(repo, ORCH, capacity, "raise worker limit")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", FEATURE)
    candidate = commit_file(repo, "src/result.py", "value = 1\n", "implement leaf")
    folder = reviews_dir(repo, "M1")
    folder.mkdir(parents=True, exist_ok=True)
    record = review_text(candidate, model="opus", node_id="M1", acceptance={})
    (folder / "REVIEW-opus.md").write_text(record)
    (repo / "work/implementation-summary-M1.md").write_text("## Summary\nImplemented leaf.\n")
    status = run_specy_road(repo, "review", "status", "M1", "--json")
    node = json.loads(status.stdout)["nodes"][0]
    assert node["policy_met"] and node["policy_pin"] is None, node["problems"]
    for selection in ("M1", "--all-open"):
        args = ["review", "accept-policy", selection, "--repo-root", str(repo)]
        assert _run_review(monkeypatch, args, tty=True) == 0
        assert "nothing to accept" in capsys.readouterr().out
    git(repo, "checkout", "-q", "main")
    retained = capacity.replace("reviewers_required: 1", "reviewers_required: 2")
    commit_file(repo, ORCH, retained, "require two reviewers")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", FEATURE)
    held = run_specy_road(repo, "review", "status", "M1", "--json")
    problems = json.loads(held.stdout)["nodes"][0]["problems"]
    assert any("policy.reviewers_required 1 -> 2" in problem for problem in problems)
    git(repo, "checkout", "-q", "main")
    main = commit_file(repo, ORCH, capacity, "restore approved review rule")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", FEATURE)
    mark = run_specy_road(repo, "mark-implementation-reviewed", "--yes")
    assert mark.returncode == 0, mark.stderr
    finish = run_specy_road(repo, "finish-this-task")
    assert finish.returncode == 0, finish.stderr
    assert git(repo, "rev-parse", "origin/main") == main
    assert git(repo, "merge-base", "origin/release", candidate) == candidate


# (case, orchestration at claim, edit on dev after the claim, expected problem text or None for a pass)
PAUSED = TWO_FAMILIES.replace("id: opus,", "id: opus, available: false,")
GATE_CASES = [
    ("unchanged", TWO_FAMILIES, None, None),
    *((key, TWO_FAMILIES, (ORCH, TWO_FAMILIES.replace("policy: {", f"policy: {{{key}: {value}, ")),
       f"policy.{key}") for key, value in [
           ("escalate_same_acceptance_blocks", 3), ("escalate_review_rounds", 4),
           ("escalate_when_converging", "true"), ("max_fix_rounds", 5),
           ("milestone_full_review", "true"),
       ]),
    ("filing policy spelling changed",
     TWO_FAMILIES.replace("policy: {", "policy: {count_human_filed_reviews: true, "),
     (ORCH, TWO_FAMILIES.replace("policy: {", "policy: {count_unsigned_hand_filed_evidence: true, ")),
     "policy.count_unsigned_hand_filed_evidence"),
    ("cr1 roster gains reviewer", TWO_FAMILIES, (ORCH, CR1_ROSTER),
     'roster composer.roles ["executor"] -> ["executor","reviewer"]'),
    ("public_key changed", KEYED, (ORCH, KEYED.replace("AAAAone", "AAAAtwo")), "roster opus.public_key"),
    ("quoted dates hash equal", TWO_FAMILIES,
     (ORCH, TWO_FAMILIES.replace("2026-01-01", "'2026-01-01'").replace("2026-12-31", "'2026-12-31'")), None),
    ("pause plus routing", TWO_FAMILIES,
     (ORCH, PAUSED.replace("available: false", "available: false, routing: fixed")),
     "roster opus.routing"),
    ("pause plus harness", TWO_FAMILIES,
     (ORCH, PAUSED.replace("available: false", "available: false, harness: generic")),
     "roster opus.harness"),
    ("pause plus key", KEYED,
     (ORCH, KEYED.replace("AAAAone'", "AAAAtwo', available: false")), "roster opus.public_key"),
    ("pause plus role", TWO_FAMILIES,
     (ORCH, CR1_ROSTER.replace("id: opus,", "id: opus, available: false,")), "roster composer.roles"),
    ("capacity plus count", TWO_FAMILIES,
     (ORCH, TWO_FAMILIES.replace("reviewers_required: 2", "max_workers: 4, reviewers_required: 1")),
     "policy.reviewers_required 2 -> 1"),
    ("substitution changed", TWO_FAMILIES,
     (ORCH, TWO_FAMILIES.replace("2026-12-31", "2027-01-01")), "substitutions changed"),
    ("roster order changed", TWO_FAMILIES,
     (ORCH, TWO_FAMILIES.replace("id: opus,", "id: TEMP,").replace("id: sonnet,", "id: opus,")
      .replace("id: TEMP,", "id: sonnet,")), "changed in order"),
    ("one line per change", TWO_FAMILIES, (ORCH, CR1_ROSTER.replace("reviewers_required: 2", "reviewers_required: 1")),
     '-> ["executor","reviewer"]\n      policy.reviewers_required 2 -> 1\n'),
]


@pytest.mark.parametrize(("case", "orchestration", "edit", "problem"), GATE_CASES, ids=[c[0] for c in GATE_CASES])
def test_gate_judges_by_the_policy_pinned_at_claim(tmp_path: Path, capsys, case, orchestration, edit, problem) -> None:
    repo = _repo(tmp_path, orchestration)
    if edit:
        _on_dev(repo, *edit)
    _approve(repo)
    gate = gate_fn(repo)
    assert gate.passed is (problem is None), gate.problems()
    if problem:
        assert problem in gate.policy_pin and gate.policy_pin in gate.problems()
        exit_fn(review_cli.main, ["review", "status", "M1.1", "--json", "--repo-root", str(repo)])
        problems = json.loads(capsys.readouterr().out)["nodes"][0]["problems"]
        assert gate.policy_pin in problems and "'Review policy pinned at claim'" in gate.policy_pin
        assert "max_workers" not in gate.policy_pin and ".available" not in gate.policy_pin


@pytest.mark.parametrize(("field", "first", "second"), [
    ("max_workers", 4, 6), ("stall_after_seconds", 600, 900), ("garden_cadence_days", 4, 6),
    ("quality_window", 10, 20), ("quality_area_depth", 1, 2), ("quality_threshold", 0.2, 0.4),
    ("quality_routing", True, False), ("billing_route", "subscription", "api"),
    ("available", False, True), ("paused_until", "2099-01-01", "2099-01-02"),
    ("unavailable_until", "2099-01-01", "2099-01-02"),
])
def test_scheduling_edits_leave_the_pin_clear(tmp_path, capsys, field, first, second):
    doc = yaml.safe_load(TWO_FAMILIES)
    roster_field = field in {"billing_route", "available", "paused_until", "unavailable_until"}
    if not roster_field:
        del doc["policy"]
    repo = _repo(tmp_path, yaml.safe_dump(doc))
    _approve(repo)
    (reviews_dir(repo, "M1.1") / "REVIEW-sol.md").unlink()
    for value in (first, second, None):
        targets = [row for row in doc["roster"] if row["id"] in ("opus", "sol")] if roster_field else [
            doc.setdefault("policy", {})]
        for target in targets:
            if value is None:
                del target[field]
            else:
                target[field] = value
        _on_dev(repo, ORCH, yaml.safe_dump(doc))
        exit_fn(review_cli.main, ["review", "status", "M1.1", "--json", "--repo-root", str(repo)])
        status = json.loads(capsys.readouterr().out)["nodes"][0]
        assert status["policy_pin"] is None, status["problems"]
        assert [row["model"] for row in status["reviews"] if row["counted"]] == ["opus"]
        if roster_field and field != "billing_route" and value == first:
            reasons = {row["model"]: row["reason"] for row in status["reviewer_eligibility"]}
            assert "unavailable" in reasons["opus"] and "unavailable" in reasons["sol"]


def test_cr1_change_refuses_mark_reviewed_and_finish_writing_nothing(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    _on_dev(repo, ORCH, CR1_ROSTER)
    _approve(repo)
    before = _tree(repo)
    assert exit_fn(mark_implementation_reviewed.main, ["--yes", "--repo-root", str(repo)]) == 1
    err = "".join(capsys.readouterr())   # the gate's problems print to stdout, the refusal to stderr
    assert "review policy changed on refs/heads/dev since M1.1 was claimed" in err
    assert "The review rules changed after this work started" in err
    assert "specy_road.review_policy_pin" in err
    assert err.index("The review rules changed after this work started") < err.index("roster composer.roles")
    assert "a human accepts it with `specy-road decisions accept-policy M1.1` in a terminal" in err
    assert exit_fn(finish_task.main, ["--repo-root", str(repo)]) == 1
    assert "roster composer.roles" in capsys.readouterr().err
    assert _tree(repo) == before


def test_review_switch_turned_off_after_claim_refuses_finish_before_bookkeeping(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    _on_dev(repo, WORKFLOW, SWITCH_OFF, merge=True)   # off everywhere, so review_required alone would skip review
    before = _tree(repo)
    assert exit_fn(finish_task.main, ["--repo-root", str(repo)]) == 1
    assert "require_implementation_review_before_finish true -> false" in capsys.readouterr().err
    assert _tree(repo) == before


def test_accept_policy_needs_a_terminal_then_the_gate_passes(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = _repo(tmp_path)
    _on_dev(repo, ORCH, CR1_ROSTER)
    cause = git(repo, "rev-parse", "dev")
    _on_dev(repo, ORCH, CR1_ROSTER.replace("policy: {", "policy: {max_workers: 4, "))
    _approve(repo)
    acceptance = reviews_dir(repo, "M1.1") / ACCEPTANCE_NAME
    assert _accept(repo, monkeypatch, tty=False) == 1
    assert "a human accepts a review policy change in a terminal; nothing was written" in capsys.readouterr().err
    monkeypatch.setenv("CODEX_THREAD_ID", "t-1")   # a harness at a terminal is not the person (M16.8.43 A3)
    assert _accept(repo, monkeypatch, tty=True) == 1 and not acceptance.exists()
    assert "this command runs under harness codex; nothing was written" in capsys.readouterr().err
    monkeypatch.delenv("CODEX_THREAD_ID")
    assert _accept(repo, monkeypatch, tty=True, typed="M9.9") == 1
    assert not acceptance.exists()
    assert _accept(repo, monkeypatch, tty=True) == 0
    out = capsys.readouterr().out
    assert "roster composer.roles" in out
    assert "The review rules changed after this work started" in out
    assert "specy_road.review_policy_pin" in out
    assert out.index("The review rules changed after this work started") < out.index("roster composer.roles")
    assert not acceptance.exists()
    assert _acceptance(repo, "M1.1")["accepted_sha256"] == policy_digest(repo, "dev")[0]
    assert gate_fn(repo).passed
    receipt, = committed_decisions(repo, "dev")["entries"]
    item, = receipt["approval"]["request"]["items"]
    assert item["material"]["changes"] == [{"key": "roster composer.roles", "old": ["executor"],
                                            "new": ["executor", "reviewer"], "commit": cause}]
    registration = receipt["approval"]["registration_commit"]
    _claim(repo, git(repo, "log", "-1", "--format=%B", registration))
    _approve(repo)
    exit_fn(review_cli.main, ["review", "status", "M1.1", "--json", "--repo-root", str(repo)])
    status = json.loads(capsys.readouterr().out)["nodes"][0]
    assert any("roster composer.roles" in problem for problem in status["problems"])



_CHANGED = "review policy changed on refs/heads/dev since M1.1 was claimed"
_INVALID = "an invalid acceptance never counts"
# (case, policy changed after the claim, how the filed acceptance is changed or None for a second policy edit,
#  expected problem text). An invalid file is a problem whether or not the policy changed.
ACCEPTANCE_CASES = [
    ("schema-invalid", True, lambda d: {**d, "extra": 1}, _INVALID),
    ("schema-invalid, policy unchanged", False, lambda d: {**d, "extra": 1}, _INVALID),
    ("another node", True, lambda d: {**d, "node_id": "M9.9"}, _INVALID),
    ("another node, policy unchanged", False, lambda d: {**d, "node_id": "M9.9"}, _INVALID),
    ("pinned digest mismatch", True, "old_digest", _CHANGED),
    ("wrong causal commit", True, "changes", _CHANGED),
    ("accepted digest mismatch", True, "new_digest", _CHANGED),
    ("second edit after acceptance", True, None, _CHANGED),
]


@pytest.mark.parametrize(("case", "changed", "change", "problem"), ACCEPTANCE_CASES,
                         ids=[c[0] for c in ACCEPTANCE_CASES])
def test_an_acceptance_counts_only_for_its_node_and_digests(tmp_path: Path, monkeypatch, case, changed, change,
                                                            problem) -> None:
    repo = _repo(tmp_path)
    _on_dev(repo, ORCH, CR1_ROSTER)
    _approve(repo)
    assert _accept(repo, monkeypatch, tty=True) == 0
    acceptance = reviews_dir(repo, "M1.1") / ACCEPTANCE_NAME
    if not changed:   # the integration branch goes back to the pinned policy; the acceptance file stays
        _on_dev(repo, ORCH, TWO_FAMILIES)
    if change is None:
        _on_dev(repo, ORCH, CR1_ROSTER.replace("reviewers_required: 2", "reviewers_required: 1"))
    elif isinstance(change, str):
        doc = committed_decisions(repo, "dev")
        approval = doc["entries"][0]["approval"]
        item = approval["request"]["items"][0]
        if change == "changes":
            item["material"]["changes"][0]["commit"] = git(repo, "rev-parse", "HEAD")
        else:
            approval["effect"][change] = "0" * 64
            item["effect"][change] = approval["effect"][change]
        approval["item_digest"] = canonical_digest(item)
        approval["request_digest"] = canonical_digest(approval["request"])
        _on_dev(repo, "roadmap/decisions.yaml", yaml.safe_dump(doc))
    else:
        new = change({**_acceptance(repo, "M1.1"), "user": "operator", "at": "today"})
        acceptance.write_text(yaml.safe_dump(new))
    gate = gate_fn(repo)
    assert not gate.passed and problem in gate.policy_pin
    before = _tree(repo)
    assert exit_fn(finish_task.main, ["--repo-root", str(repo)]) == 1
    assert _tree(repo) == before


_DEEP = "[" * 5000 + "]" * 5000
# The module's one rule for unreadable input, as a table: (failure kind, as the committed policy, as the acceptance
# file). ``None`` puts a directory where the file should be. Every cell: a gate problem, and every command refuses
# with a clean non-zero exit, never a traceback.
UNREADABLE_KINDS = [
    ("impossible unquoted date", TWO_FAMILIES.replace("2026-12-31", "2026-99-99"), "at: 2026-99-99\n"),
    ("non-UTF-8 bytes", TWO_FAMILIES.encode("utf-8") + b"# \xff\xfe\n", b"node_id: M1.1\n\xff\xfe\n"),
    ("YAML syntax error", "roster: [\n", "node_id: [\n"),
    ("wrong top-level type", "- a\n- b\n", "- a\n- b\n"),
    ("wrong shape inside", "version: 1\nroster: [1]\npolicy: 1\n", "node_id: [1]\n"),
    ("mixed-type keys", "version: 1\npolicy: {1: a, b: c}\n", "{1: a, node_id: M1.1}\n"),
    ("deeply nested input", f"version: 1\nsubstitutions: {_DEEP}\n", _DEEP + "\n"),
    ("unreadable file", None, None),
]
#: Acceptance-only presence failures (M22.19): a dangling link, and an unreadable parent (``PermissionError`` stubbed).
DANGLING, NO_ACCESS = "dangling link", "unreadable parent"
UNREADABLE_CASES = [(kind, where, content) for kind, policy, acceptance in UNREADABLE_KINDS
                    for where, content in (("committed policy", policy), ("acceptance file", acceptance))] + [
    (DANGLING, "acceptance file", DANGLING), (NO_ACCESS, "acceptance file", NO_ACCESS)]


def _plant_acceptance(path: Path, content: str | bytes | None, monkeypatch) -> None:
    if content == DANGLING:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(path.parent / "nowhere.yaml")
    elif content == NO_ACCESS:
        real = {name: getattr(Path, name) for name in ("stat", "lstat")}

        def denied(name):
            def stat(self, *a, **kw):
                if self.name == ACCEPTANCE_NAME:
                    raise PermissionError(13, "Permission denied", str(self))
                return real[name](self, *a, **kw)
            return stat
        for name in real:
            monkeypatch.setattr(Path, name, denied(name))
    else:
        _write(path, content)


@pytest.mark.slow
@pytest.mark.parametrize(("kind", "where", "content"), UNREADABLE_CASES,
                         ids=[f"{k} in {w}" for k, w, _ in UNREADABLE_CASES])
def test_unreadable_input_is_a_problem_and_every_command_refuses_cleanly(tmp_path: Path, monkeypatch, capsys,
                                                                       kind, where, content) -> None:
    repo = _repo(tmp_path)
    if where == "committed policy":
        _on_dev(repo, ORCH, content)
    else:
        _plant_acceptance(reviews_dir(repo, "M1.1") / ACCEPTANCE_NAME, content, monkeypatch)
    _approve(repo)
    gate = gate_fn(repo)
    expected = "review policy pin of M1.1 cannot be checked" if where == "committed policy" else _INVALID
    assert not gate.passed and expected in gate.policy_pin
    before = _tree(repo)
    assert exit_fn(mark_implementation_reviewed.main, ["--yes", "--repo-root", str(repo)]) == 1
    assert exit_fn(finish_task.main, ["--repo-root", str(repo)]) == 1
    if where == "committed policy":
        assert _accept(repo, monkeypatch, tty=True) == 1
        assert not (reviews_dir(repo, "M1.1") / ACCEPTANCE_NAME).exists()
        git(repo, "checkout", "-q", "dev")   # a claim on the unreadable policy is refused too
        with pytest.raises(SystemExit) as e:
            pinned_message(repo, SUBJECT)
        assert e.value.code == 1
        git(repo, "checkout", "-q", "feature/rm-thing")
    assert "Traceback" not in "".join(capsys.readouterr())
    assert _tree(repo) == before


@pytest.mark.parametrize(("case", "message", "problem"), [
    ("unpinned claim is judged as today", SUBJECT, None),
    ("digest from current policy", "current", "recorded digest differs"),
    ("unreadable pinned object", f"{SUBJECT}\n\nReview-policy: sha256:{'0' * 64} at {'f' * 40}", "trailer"),
    ("unparsable trailer", f"{SUBJECT}\n\nReview-policy: sha256:zz at nowhere", "trailer"),
])
def test_registration_commit_trailer(tmp_path: Path, capsys, case, message, problem) -> None:
    repo = _repo(tmp_path, pin=message if message != "current" else None)
    if message == "current":
        pinned = git(repo, "rev-parse", "dev")
        _claim(repo, f"{SUBJECT}\n\nReview-policy: sha256:{fixture_digest(CR1_ROSTER)} at {pinned}")
    _on_dev(repo, ORCH, CR1_ROSTER)
    _approve(repo)
    gate = gate_fn(repo)
    assert gate.passed is (problem is None), gate.problems()
    if problem:
        assert problem in gate.policy_pin
        exit_fn(review_cli.main, ["review", "status", "M1.1", "--json", "--repo-root", str(repo)])
        assert gate.policy_pin in json.loads(capsys.readouterr().out)["nodes"][0]["problems"]


def _add_claimed_leaf(repo: Path, node_id: str, codename: str, node_key: str, *,
                      message: str | None = None) -> None:
    """On ``dev``: add ``node_id``, pin the policy, then one commit on ``feature/rm-<codename>``.

    ``message`` replaces the pinned registration commit (an absent or malformed trailer).
    """
    git(repo, "checkout", "-q", "dev")
    chunk = repo / "roadmap" / "phases" / "M1.json"
    doc = json.loads(chunk.read_text())
    doc["nodes"].append({**NODE, "id": node_id, "codename": codename, "title": codename, "node_key": node_key,
                         "sibling_order": len(doc["nodes"]) + 1,
                         "planning_dir": f"planning/{node_id}_{codename}_{node_key}.md"})
    chunk.write_text(json.dumps(doc), encoding="utf-8")
    reg_path = repo / "roadmap" / "registry.yaml"
    reg = yaml.safe_load(reg_path.read_text())
    reg["entries"].append({"codename": codename, "node_id": node_id, "branch": f"feature/rm-{codename}",
                           "touch_zones": ["src"], "implementation_review": "pending"})
    reg_path.write_text(yaml.safe_dump(reg), encoding="utf-8")
    git(repo, "add", "-A", "--", "roadmap/phases/M1.json", "roadmap/registry.yaml")
    git(repo, "commit", "-qm", f"chore: add {node_id}")
    if message is None:
        message = pinned_message(repo, registration_commit_message(codename, include_ci_skip=True))
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    git(repo, "checkout", "-q", "-b", f"feature/rm-{codename}")
    _write(repo / "src" / f"{codename}.py", "x\n")
    git(repo, "add", f"src/{codename}.py")
    git(repo, "commit", "-qm", f"impl {codename}")


def _leaves_at_three_policies(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """M1.1 pinned at the first policy, M1.2 and M1.4 at the second, M1.3 at the policy on ``dev`` now."""
    repo = _repo(tmp_path)
    _on_dev(repo, ORCH, CR1_ROSTER)
    _add_claimed_leaf(repo, "M1.2", "other", "22222222-2222-5222-8222-222222222222")
    _add_claimed_leaf(repo, "M1.4", "also", "44444444-4444-5444-8444-444444444444")
    git(repo, "checkout", "-q", "dev")
    _write(repo / ORCH, CR1_ROSTER.replace("reviewers_required: 2", "reviewers_required: 1"))
    git(repo, "add", "-A", "--", ORCH)
    git(repo, "commit", "-qm", "chore: edit orchestration")
    _add_claimed_leaf(repo, "M1.3", "same", "33333333-3333-5333-8333-333333333333")
    pins = {
        "M1.1": pin_of(repo, "thing", "feature/rm-thing")[0],
        "M1.2": pin_of(repo, "other", "feature/rm-other")[0],
        "M1.4": pin_of(repo, "also", "feature/rm-also")[0],
        "M1.3": pin_of(repo, "same", "feature/rm-same")[0],
    }
    return repo, pins


def _run_review(monkeypatch, argv: list[str], *, tty: bool, typed: str = "",
                prompts: list[str] | None = None) -> int:
    monkeypatch.setattr("sys.stdin.isatty", lambda: tty)

    def _typed(prompt: str = "") -> str:
        if prompts is not None:
            prompts.append(prompt)
        return typed

    monkeypatch.setattr("builtins.input", _typed)
    return cli.run(argv)


_OTHER = "22222222-2222-5222-8222-222222222222"
_UNPINNED = "55555555-5555-5555-8555-555555555555"
_ABSENT = "66666666-6666-5666-8666-666666666666"
_BADPIN = "77777777-7777-5777-8777-777777777777"


def _drop_registered_branch(repo: Path, branch: str, *, remote_only: bool = False) -> None:
    """Drop the local ref and, unless ``remote_only``, the origin remote-tracking ref too."""
    if git(repo, "rev-parse", "--abbrev-ref", "HEAD") == branch:
        git(repo, "checkout", "-q", "dev")
    sha = git(repo, "rev-parse", branch)
    tracking = f"refs/remotes/origin/{branch}"
    git(repo, "update-ref", tracking, sha)
    git(repo, "branch", "-D", branch)
    if not remote_only:
        git(repo, "update-ref", "-d", tracking)


def _append_registry(repo: Path, entry: dict) -> None:
    path = repo / "roadmap" / "registry.yaml"
    reg = yaml.safe_load(path.read_text())
    reg["entries"].append(entry)
    path.write_text(yaml.safe_dump(reg), encoding="utf-8")


def _mixed_claims(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """One missing branch, differing pins, one remote-only differing pin, a match and no pin."""
    repo, pins = _leaves_at_three_policies(tmp_path)
    bare = registration_commit_message("unpinned", include_ci_skip=True)
    _add_claimed_leaf(repo, "M1.5", "unpinned", _UNPINNED, message=bare)
    _add_claimed_leaf(repo, "M1.6", "absent", _ABSENT)
    _drop_registered_branch(repo, "feature/rm-other", remote_only=True)
    _drop_registered_branch(repo, "feature/rm-absent")
    return repo, pins


def _nothing_to_write(tmp_path: Path, case: str) -> tuple[Path, tuple[str, ...]]:
    """``(repo, skipped ids)`` for a batch that should write no acceptance file."""
    repo = _repo(tmp_path)
    if case == "all unavailable":
        _add_claimed_leaf(repo, "M1.2", "other", _OTHER)
        _drop_registered_branch(repo, "feature/rm-thing")
        _drop_registered_branch(repo, "feature/rm-other")
        return repo, ("M1.1", "M1.2")
    if case == "unavailable plus matching":
        _on_dev(repo, ORCH, CR1_ROSTER)
        _add_claimed_leaf(repo, "M1.2", "other", _OTHER)
        _drop_registered_branch(repo, "feature/rm-thing")
        return repo, ("M1.1",)
    bare = registration_commit_message("other", include_ci_skip=True)
    _add_claimed_leaf(repo, "M1.2", "other", _OTHER, message=bare)
    return repo, ()


def _readable_then_hidden(tmp_path: Path) -> Path:
    """M1.1 differs, then M1.2's branch is removed, so a later bad entry is last."""
    repo = _repo(tmp_path)
    _on_dev(repo, ORCH, CR1_ROSTER)
    _add_claimed_leaf(repo, "M1.2", "other", _OTHER)
    _drop_registered_branch(repo, "feature/rm-other")
    return repo


def test_accept_policy_all_open_groups_each_change_once(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, pins = _leaves_at_three_policies(tmp_path)
    current = policy_digest(repo, "dev")[0]
    assert pins["M1.1"] != pins["M1.2"] == pins["M1.4"] != current == pins["M1.3"]
    base = ["review", "accept-policy", "--repo-root", str(repo)]
    assert _run_review(monkeypatch, [*base, "--all-open"], tty=False) == 1
    assert "a human accepts a review policy change in a terminal; nothing was written" in capsys.readouterr().err
    assert _run_review(monkeypatch, [*base, "M1.1", "--all-open"], tty=True) == 1
    assert "not both and not neither" in capsys.readouterr().err
    assert _run_review(monkeypatch, base, tty=True) == 1
    assert "not both and not neither" in capsys.readouterr().err
    assert _run_review(monkeypatch, [*base, "--all-open", "--ref", "dev"], tty=True) == 1
    assert "--ref is for one node" in capsys.readouterr().err
    assert _run_review(monkeypatch, [*base, "--all-open"], tty=True, typed="no") == 1
    wrong = capsys.readouterr()
    out = wrong.out
    assert "The review rules changed after this work started" in out
    assert "specy_road.review_policy_pin" in out
    assert out.index("The review rules changed after this work started") < out.index("roster composer.roles")
    assert out.count("roster composer.roles") == 1
    assert out.count("policy.reviewers_required 2 -> 1") == 2
    assert "M1.2, M1.4:" in out and "M1.3" not in out
    assert "not accepted; nothing was written" in wrong.err
    for nid in ("M1.1", "M1.2", "M1.3", "M1.4"):
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()
    assert _run_review(monkeypatch, [*base, "--all-open"], tty=True, typed="accept") == 0
    for nid in ("M1.1", "M1.2", "M1.4"):
        data = _acceptance(repo, nid)
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()
        assert data["node_id"] == nid and data["pinned_sha256"] == pins[nid] and data["accepted_sha256"] == current
    assert not (reviews_dir(repo, "M1.3") / ACCEPTANCE_NAME).exists()
    nodes = {n["id"]: n for n in load_roadmap(repo)["nodes"]}
    assert pin_problem(repo, nodes["M1.1"], "feature/rm-thing") is None


def _acceptance(repo: Path, node_id: str) -> dict:
    entry = next(e for e in committed_decisions(repo, "dev")["entries"] if e["node"] == node_id)
    effect = entry["approval"]["effect"]
    return {"node_id": node_id, "pinned_sha256": effect["old_digest"], "accepted_sha256": effect["new_digest"]}


def test_all_open_names_a_missing_branch_and_accepts_readable_changes(
    tmp_path: Path, monkeypatch, capsys,
) -> None:
    """A mixed batch skips a branch with neither ref and writes only the confirmed ids."""
    repo, pins = _mixed_claims(tmp_path)
    refs = git(repo, "show-ref")
    assert "refs/heads/feature/rm-absent" not in refs
    assert "refs/remotes/origin/feature/rm-absent" not in refs
    assert "refs/heads/feature/rm-other" not in refs
    assert "refs/remotes/origin/feature/rm-other" in refs
    token = "accept"
    prompts: list[str] = []
    before: list[str] = []
    argv = ["review", "accept-policy", "--all-open", "--repo-root", str(repo)]
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    def _typed(prompt: str = "") -> str:
        before.append(capsys.readouterr().out)
        prompts.append(prompt)
        return token

    monkeypatch.setattr("builtins.input", _typed)
    assert exit_fn(review_cli.main, argv) == 0
    out = before[0]
    assert "skipped M1.6:" in out
    absent = "registered branch 'feature/rm-absent' is neither a local branch nor "
    assert absent in out and "origin/feature/rm-absent." in out
    retry = "`specy-road decisions accept-policy M1.6` in a clone that has the branch"
    assert f"run `git fetch`, or {retry}" in out
    for line in out.splitlines():
        if "M1.6" in line:
            assert "pinned" not in line
    assert prompts == ["Type accept to confirm the displayed policy changes: "]
    current = policy_digest(repo, "dev")[0]
    for nid in ("M1.1", "M1.2", "M1.4"):
        data = _acceptance(repo, nid)
        assert data["node_id"] == nid
        assert data["pinned_sha256"] == pins[nid]
        assert data["accepted_sha256"] == current
    for nid in ("M1.3", "M1.5", "M1.6"):
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()
    assert "M1.3" not in out and "M1.5" not in out


@pytest.mark.parametrize(
    "case", ["all unavailable", "unavailable plus matching", "matching or absent"],
)
def test_all_open_with_nothing_to_write(tmp_path: Path, monkeypatch, capsys, case: str) -> None:
    """No prompt and no file: skips exit 1, and a fully readable unchanged batch exits 0."""
    repo, skipped = _nothing_to_write(tmp_path, case)
    prompts: list[str] = []
    argv = ["review", "accept-policy", "--all-open", "--repo-root", str(repo)]
    monkeypatch.setenv("SPECY_ROAD_SILENCE_DEPRECATIONS", "1" if skipped else "0")
    code = _run_review(monkeypatch, argv, tty=True, prompts=prompts)
    out, err = capsys.readouterr()
    notice = "warning: `specy-road review accept-policy` is deprecated; use `specy-road decisions accept-policy`.\n"
    assert prompts == [] and err == ("" if skipped else notice)
    for nid in ("M1.1", "M1.2"):
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()
    if skipped:
        assert code == 1 and "nothing to accept" not in out
        for nid in skipped:
            assert f"skipped {nid}:" in out
    else:
        assert code == 0 and "nothing to accept" in out and "skipped " not in out


@pytest.mark.parametrize("case", ["unknown node", "malformed pin"])
def test_all_open_other_scan_errors_write_nothing(
    tmp_path: Path, monkeypatch, capsys, case: str,
) -> None:
    """A later unknown node or bad trailer still refuses the batch before any prompt."""
    repo = _readable_then_hidden(tmp_path)
    if case == "unknown node":
        _append_registry(repo, {
            "codename": "missing", "node_id": "M9.9", "branch": "feature/rm-missing",
            "touch_zones": ["src"], "implementation_review": "pending",
        })
        git(repo, "add", "roadmap/registry.yaml")
        git(repo, "commit", "-qm", "Register unknown node")
        needle, ids = "M9.9 has no unique matching identity", ("M1.1", "M1.2", "M9.9")
    else:
        bad = registration_commit_message("badpin", include_ci_skip=True)
        _add_claimed_leaf(
            repo, "M1.7", "badpin", _BADPIN,
            message=f"{bad}\n\nReview-policy: sha256:zz at nowhere",
        )
        needle, ids = "does not parse", ("M1.1", "M1.2", "M1.7")
    prompts: list[str] = []
    argv = ["review", "accept-policy", "--all-open", "--repo-root", str(repo)]
    assert _run_review(monkeypatch, argv, tty=True, typed="M1.1", prompts=prompts) == 1
    err = capsys.readouterr().err
    assert needle in err and "nothing was written" in err
    assert prompts == []
    for nid in ids:
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()


def test_confirmation_and_single_node_still_write_nothing(
    tmp_path: Path, monkeypatch, capsys,
) -> None:
    """A wrong token, a non-terminal, and one unavailable id each exit 1 with no file."""
    repo, _pins = _mixed_claims(tmp_path)
    argv = ["review", "accept-policy", "--all-open", "--repo-root", str(repo)]
    prompts: list[str] = []
    wrong = "M1.1 M1.2 M1.4 M1.6"
    assert _run_review(monkeypatch, argv, tty=True, typed=wrong, prompts=prompts) == 1
    caught = capsys.readouterr()
    prompt = "Type accept to confirm the displayed policy changes: "
    assert prompts == [prompt]
    assert "not accepted; nothing was written" in caught.err
    assert _run_review(monkeypatch, argv, tty=False) == 1
    terminal = "a human accepts a review policy change in a terminal; nothing was written"
    assert terminal in capsys.readouterr().err
    one = ["review", "accept-policy", "M1.6", "--repo-root", str(repo)]
    assert _run_review(monkeypatch, one, tty=True, typed="M1.6") == 1
    err = capsys.readouterr().err
    missing = "registered branch 'feature/rm-absent' is neither a local branch nor "
    assert missing in err and "origin/feature/rm-absent" in err
    assert "run git fetch, or pass --ref" in err and "nothing was written" in err
    for nid in ("M1.1", "M1.2", "M1.3", "M1.4", "M1.5", "M1.6"):
        assert not (reviews_dir(repo, nid) / ACCEPTANCE_NAME).exists()


def test_review_delegate_on_a_pinned_claim_is_unaffected(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    _claim(repo)
    set_steps(repo, spec, verdict_step(repo))
    assert exit_fn(review_cli.main, ["review", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)]) == 0
    assert gate_fn(repo).policy_pin is None


@pytest.mark.parametrize("quoted", [False, True])
def test_selected_legacy_receipts_publish_together_and_replay(tmp_path, monkeypatch, capsys, quoted):
    repo, pins = _leaves_at_three_policies(tmp_path)
    scheduled = git(repo, "show", f"dev:{ORCH}").replace("policy: {", "policy: {max_workers: 4, ")
    _on_dev(repo, ORCH, scheduled)
    before = git(repo, "rev-parse", "dev")
    for nid in ("M1.1", "M1.2"):
        seed_legacy_receipt(repo, nid, pins[nid], policy_digest(repo, before)[0])
    assert pin_problem(repo, NODE, "feature/rm-thing")
    args = ["decisions" if quoted else "review", "accept-policy", "M1.2", "M1.1", "--repo-root", str(repo)]
    words = "  Accept both displayed policy changes.  "
    if quoted:
        assert _run_review(monkeypatch, [*args, "--expect", "0" * 64], tty=True) == 1
        digest = re.search(r"Request digest: ([0-9a-f]{64})", capsys.readouterr().out)[1]
        monkeypatch.setenv("CODEX_THREAD_ID", "thread-7")
        quote_args = ["--quote", words, "--session", "turn 3"]
        assert _run_review(monkeypatch, [*args, *quote_args], tty=False) == 1
        assert _run_review(monkeypatch, [*args, *quote_args, "--expect", digest[:12]], tty=False) == 1
        args.extend([*quote_args, "--expect", digest])
        monkeypatch.setenv("SPECY_ROAD_WORKER_ID", "w-01")
        monkeypatch.setenv("SPECY_ROAD_ORCHESTRATION_ROLE", "coordinator")
        assert _run_review(monkeypatch, args, tty=False) == 1
        assert git(repo, "rev-parse", "dev") == before
        monkeypatch.delenv("SPECY_ROAD_WORKER_ID")
    assert _run_review(monkeypatch, args, tty=not quoted, typed="accept") == 0
    published = git(repo, "rev-parse", "dev")
    assert git(repo, "rev-parse", "dev^") == before
    entries = committed_decisions(repo, published)["entries"]
    assert {e["node"] for e in entries} == {"M1.1", "M1.2"}
    digest = entries[0]["approval"]["request_digest"]
    receipt = capsys.readouterr().out.splitlines()[-1]
    policy = git(repo, "show", f"dev:{ORCH}").replace("id: sonnet,", "id: sonnet, available: false,")
    _on_dev(repo, ORCH, policy)
    head = git(repo, "rev-parse", "dev")
    assert _run_review(monkeypatch, [*args, "--expect", digest], tty=True) == 0
    assert receipt == capsys.readouterr().out.strip()
    assert git(repo, "rev-parse", "dev") == head
    clone = tmp_path / "clone"
    git(repo, "clone", "-q", "-b", "dev", str(repo), str(clone))
    git(clone, "remote", "set-head", "origin", "dev")
    assert pin_problem(clone, NODE, "origin/feature/rm-thing") is None
    if not quoted:
        # Recreate the earlier terminal receipt, before policy cards bound candidate and findings.
        request = entries[0]["approval"]["request"]
        for item, entry in zip(request["items"], entries, strict=True):
            item["effect"]["new_digest"] = fixture_digest(scheduled)
            entry["approval"]["effect"]["new_digest"] = fixture_digest(scheduled)
            changes = item["material"]["changes"]
            changes.append({"key": "policy.max_workers", "old": None, "new": 4, "commit": before})
            changes.sort(key=lambda change: change["key"])
            del item["material"]["consequences"][5:]
            entry["approval"]["item_digest"] = canonical_digest(item)
        legacy_digest = canonical_digest(request)
        for entry in entries:
            entry["approval"]["request_digest"] = legacy_digest
        _on_dev(repo, "roadmap/decisions.yaml", yaml.safe_dump({"version": 1, "entries": entries}))
        original = git(repo, "rev-parse", "dev")
        assert _run_review(monkeypatch, [*args, "--expect", legacy_digest], tty=True) == 0
        assert original in capsys.readouterr().out and git(repo, "rev-parse", "dev") == original
    if quoted:
        monkeypatch.delenv("CODEX_THREAD_ID")
        monkeypatch.delenv("SPECY_ROAD_ORCHESTRATION_ROLE")
        capsys.readouterr()
        exit_fn(review_cli.main, ["review", "status", "M1.2", "--json", "--repo-root", str(clone)])
        receipt, = json.loads(capsys.readouterr().out)["quoted_decisions"]
        assert receipt["publication"] == published and canonical_digest(receipt["request"]) == digest
        assert receipt["observed_oid"] == before and receipt["recorded_utc"]
        assert receipt["recorder"] == "T <t@e.com>"
        assert receipt["effect"]["new_digest"] == policy_digest(repo, before)[0]
        assert receipt["quote"] == words and receipt["locator"] == "turn 3"
        assert (receipt["observed_harness"], receipt["observed_thread"]) == ("codex", "thread-7")
        assert receipt["channel"] == "coordinator-transcription"
        assert receipt["attestation"] == "recorder-attested; independent message unavailable"


@pytest.mark.parametrize("advance", ["unrelated", "new claim", "skipped branch", "count"])
def test_policy_batch_rechecks_the_displayed_scope_and_count(tmp_path, monkeypatch, capsys, advance):
    repo, _ = _mixed_claims(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    def answer(prompt):
        if advance == "unrelated":
            _on_dev(repo, "notes.txt", "Independent work")
        elif advance == "new claim":
            _add_claimed_leaf(repo, "M1.7", "later", _BADPIN)
        elif advance == "skipped branch":
            git(repo, "branch", "feature/rm-absent", "dev")
        else:
            git(repo, "checkout", "-q", "feature/rm-thing")
            _approve(repo)
        return "accept"
    monkeypatch.setattr("builtins.input", answer)
    args = ["review", "accept-policy", "--all-open", "--repo-root", str(repo)]
    result = exit_fn(review_cli.main, args)
    out = capsys.readouterr().out
    assert re.search(r"Resulting count: \d+/\d+ passing reviews\.", out)
    digests = re.findall(r"Request digest: ([0-9a-f]{64})", out)
    entries = committed_decisions(repo, "dev")["entries"]
    if advance == "unrelated":
        assert result == 0 and len(entries) == 3
        assert entries[0]["approval"]["request_digest"] == digests[0]
    else:
        assert result == 1 and not entries
        assert len(set(digests)) == 2

def test_policy_selection_fetches_before_reporting_an_unchanged_pin(tmp_path, monkeypatch, capsys):
    repo = _repo(tmp_path)
    remote = tmp_path / "origin.git"
    git(repo, "clone", "--bare", "-q", str(repo), str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "fetch", "-q", "origin")
    git(repo, "remote", "set-head", "origin", "dev")
    peer = tmp_path / "publisher"
    git(repo, "clone", "-q", "-b", "dev", str(remote), str(peer))
    for key in ("user.name", "user.email"):
        git(peer, "config", key, git(repo, "config", key))
    (peer / ORCH).write_text(CR1_ROSTER)
    git(peer, "commit", "-qam", "Require independent review", "-m", "Keep a second reviewer available.")
    git(peer, "push", "-q", "origin", "dev")
    before = git(peer, "rev-parse", "dev")
    assert git(repo, "rev-parse", "origin/dev") != before
    args = ["review", "accept-policy", "M1.1", "--repo-root", str(repo), "--expect"]
    assert _run_review(monkeypatch, [*args, "0" * 64], tty=True, typed="accept") == 1
    output = capsys.readouterr().out
    assert before in output and "Keep a second reviewer available." in output
    assert all(label in output for label in ("Context:", "What changed:", "Reason:", "Effect:", "Alternative:"))
    command, = [line for line in output.splitlines() if line.startswith("specy-road decisions accept-policy ")]
    digest = re.search(r"Request digest: ([0-9a-f]{64})", output)[1]
    assert shlex.split(command) == ["specy-road", "decisions", *args[1:], digest]
    assert git(remote, "rev-parse", "dev") == before
    candidate = git(repo, "rev-parse", "feature/rm-thing")
    commit_file(repo, "src/next.py", "changed = True", "Advance candidate")
    quoted = [*args, digest, "--quote", "Accept this change", "--session", "chat 3"]
    assert _run_review(monkeypatch, [*quoted, "--ref", candidate], tty=False) == 1
    assert _run_review(monkeypatch, quoted, tty=False) == 1
    assert git(remote, "rev-parse", "dev") == before
    git(repo, "checkout", "-q", "--detach", candidate)
    git(repo, "branch", "-f", "feature/rm-thing", candidate)
    assert _run_review(monkeypatch, [*args, digest], tty=True, typed="accept") == 0
    assert git(remote, "rev-parse", "dev^") == before


def test_leaf_group_partial_stamps_and_replays_from_integration(tmp_path, monkeypatch, capsys):
    from specy_road.bundled_scripts import mark_implementation_reviewed as mark

    repo = _repo(tmp_path)
    _add_claimed_leaf(repo, "M1.2", "other", _OTHER)
    git(repo, "checkout", "-q", "dev")
    one, two = tmp_path / "first leaf", tmp_path / "second leaf"
    git(repo, "worktree", "add", "-q", str(one), "feature/rm-thing")
    git(repo, "worktree", "add", "-q", str(two), "feature/rm-other")
    before = git(repo, "rev-parse", "HEAD")
    status = ["review", "status", "--json", "--repo-root", str(repo)]
    assert exit_fn(review_cli.main, status) == 0
    group, = json.loads(capsys.readouterr().out)["groups"]
    assert exit_fn(review_cli.main, [*status, "M1.2", "M1.1"]) == 0
    assert json.loads(capsys.readouterr().out)["groups"] == [group]
    assert not (repo / "work/reviews").exists()
    assert {i["material"]["node"] for i in group["request"]["items"]} == {"M1.1", "M1.2"}
    command = [*group["argv"][1:], "--quote", "I accept these two shortfalls", "--session", "conversation"]
    assert _run_review(monkeypatch, command, tty=False) == 1
    publication = git(repo, "rev-parse", "HEAD")
    assert git(repo, "rev-parse", "HEAD^") == before
    assert {e["node"] for e in committed_decisions(repo, publication)["entries"]} == {"M1.1", "M1.2"}
    capsys.readouterr()
    dirty = two / "uncommitted.txt"
    dirty.write_text("leave this alone")
    args = ["--yes", "--recorded-batch", publication, "--allow-missing-summary", "--repo-root", str(repo)]
    assert exit_fn(mark.main, args) == 1
    text = capsys.readouterr().out
    assert "M1.1: stamped" in text and "M1.2: pending" in text
    assert dirty.read_text() == "leave this alone"
    first_stamp = git(one, "rev-parse", "HEAD")
    parked = tmp_path / "parked claim"
    two.rename(parked)
    git(tmp_path, "clone", "-q", "-b", "feature/rm-other", str(repo), str(two))
    foreign_head = git(two, "rev-parse", "HEAD")
    assert exit_fn(mark.main, args) == 1
    assert "different repository" in capsys.readouterr().out
    assert git(two, "rev-parse", "HEAD") == foreign_head and not (two / "work").exists()
    two.rename(tmp_path / "separate clone")
    parked.rename(two)
    dirty.unlink()
    assert exit_fn(mark.main, args) == 0
    text = capsys.readouterr().out
    assert "M1.1: already stamped" in text and "M1.2: stamped" in text
    assert git(one, "rev-parse", "HEAD") == first_stamp
    assert _run_review(monkeypatch, command, tty=False) == 0
    assert publication in capsys.readouterr().out and git(repo, "rev-parse", "HEAD") == publication
    review_dir = reviews_dir(one, "M1.1")
    candidate = git(one, "rev-parse", "HEAD^")
    for reviewer in ("opus", "sol"):
        (review_dir / f"REVIEW-{reviewer}.md").write_text(review_text(candidate, model=reviewer))
    assert exit_fn(mark.main, args) == 0
    assert "M1.1: already stamped" in capsys.readouterr().out and git(one, "rev-parse", "HEAD") == first_stamp


@pytest.mark.parametrize("change_after_input", [False, True])
def test_direct_group_settles_only_the_displayed_candidates(tmp_path, monkeypatch, capsys,
                                                            change_after_input):
    repo = _repo(tmp_path)
    _add_claimed_leaf(repo, "M1.2", "other", _OTHER)
    before = git(repo, "rev-parse", "dev")
    feature = tmp_path / "other claim"
    git(repo, "checkout", "-q", "dev")
    git(repo, "worktree", "add", "-q", str(feature), "feature/rm-other")
    status = ["review", "status", "M1.2", "M1.1", "--json", "--repo-root", str(repo)]
    assert exit_fn(review_cli.main, status) == 0
    group, = json.loads(capsys.readouterr().out)["groups"]
    direct = group["argv"][1:]
    with monkeypatch.context() as agent:
        agent.setenv("CODEX_THREAD_ID", "worker-session")
        assert _run_review(agent, direct, tty=True, typed="accept both") == 1
    assert git(repo, "rev-parse", "dev") == before

    def confirm(prompt):
        if change_after_input:
            commit_file(feature, "src/other.py", "new candidate", "revise second leaf")
        return "accept both"

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", confirm)
    result = cli.run(direct)
    if change_after_input:
        assert result == 1 and git(repo, "rev-parse", "dev") == before
        assert not committed_decisions(repo, "dev")["entries"]
    else:
        assert (result, git(repo, "rev-parse", "dev^"), "M1.1: pending" in capsys.readouterr().out) == (1, before, True)
        entries = committed_decisions(repo, "dev")["entries"]
        assert {entry["node"] for entry in entries} == {"M1.1", "M1.2"}
        assert all(e["approval"]["request_digest"] == group["request_digest"] for e in entries)
