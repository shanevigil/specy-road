"""``roadmap/decisions.yaml`` ledger: add, list ordering, close, schema (M11.34)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from specy_road.bundled_scripts.role_prompt import build_prompt
from specy_road.orchestration.records.decisions import (
    read_decisions,
    recorded_on_sheet,
    schema_errors,
    write_decisions,
)
from specy_road.runtime_paths import specy_road_package_dir
from tests.helpers import DOGFOOD
from tests.support.decisions import SHEET, add_args, decisions_repo, run_decisions
from tests.move_node_helpers import base_fixture, commit_project, run_cli
from tests.support.extracted.decisions import SKILL



def test_add_writes_schema_valid_open_entry(tmp_path: Path) -> None:
    repo = decisions_repo(tmp_path)
    assert run_decisions(add_args(repo)) == 0
    doc = read_decisions(repo / "roadmap" / "decisions.yaml")
    assert len(doc["entries"]) == 1
    e = doc["entries"][0]
    assert e["id"] == "D1" and e["status"] == "open" and e["node"] == "M1.1"


def test_list_orders_by_needed_by(tmp_path: Path, capsys) -> None:
    repo = decisions_repo(tmp_path)
    assert run_decisions(add_args(
        repo, "--id", "Dlate", "--needed-by", "2026-12-01", "--asked", "2026-11-01",
        "--summary", "Late",
    )) == 0
    soon = [
        "decisions", "add", "--repo-root", str(repo), "M1.1",
        "--kind", "human-action", "--summary", "Soon", "--why", "y",
        "--option", "c|d", "--recommendation", "c", "--recommendation-reason", "s",
        "--default", "c", "--id", "Dsoon", "--needed-by", "2026-11-05", "--asked", "2026-11-02",
    ]
    none = [
        "decisions", "add", "--repo-root", str(repo), "M1.1",
        "--kind", "decision", "--summary", "No deadline", "--why", "z",
        "--option", "e|f", "--recommendation", "e", "--recommendation-reason", "t",
        "--default", "e", "--id", "Dnone", "--asked", "2026-10-01",
    ]
    assert run_decisions(soon) == 0
    assert run_decisions(none) == 0
    capsys.readouterr()

    assert run_decisions(["decisions", "list", "--repo-root", str(repo)]) == 0
    out = capsys.readouterr().out
    assert out.index("Dsoon") < out.index("Dlate") < out.index("Dnone")


def test_close_needs_no_planning_sheet_line(tmp_path: Path, capsys) -> None:
    """M22.69: a decision closes in the ledger alone; the committed sheet is not read or changed."""
    repo = decisions_repo(tmp_path)
    assert run_decisions(add_args(repo, "--id", "D1", "--summary", "Pick color")) == 0
    sheet_before = (repo / SHEET).read_bytes()
    assert run_decisions(["decisions", "close", "D1", "--answer", "blue", "--repo-root", str(repo)]) == 0
    closed = read_decisions(repo / "roadmap" / "decisions.yaml")["entries"][0]
    assert closed["status"] == "closed" and closed["answer"] == "blue" and closed.get("closed")
    assert "decided_by" not in closed and "channel" not in closed
    assert (repo / SHEET).read_bytes() == sheet_before


@pytest.mark.parametrize("sheet, recorded", [
    ("# M1.1 Thing\n\n## Intent\n\nD1: blue\n\n## Decisions and notes\n\n", False),
    ("# M1.1 Thing\n\n## Intent\n\nDo the thing.\n\n## Decisions and notes\n\n```\nD1: blue\n```\n", False),
    ("# M1.1 Thing\n\n## Decisions and notes\n\n~~~text\nD1: blue\n~~~\n", False),
    ("# M1.1 Thing\n\n## Decisions and notes\n\n````\nD1: blue\n```\nD1: blue\n````\n", False),
    ("# M1.1 Thing\n\n```markdown\n## Decisions and notes\n\nD1: blue\n```\n", False),
    ("# M1.1 Thing\n\n## Intent\n\nD1: blue\n\n## Decisions and notes\n\n- D1: blue\n", True),
])
def test_recorded_on_sheet_reads_only_the_unfenced_decision_block(sheet: str, recorded: bool) -> None:
    """The line ``grind-session --status`` looks for to call an ordinary GUI answer processed."""
    assert recorded_on_sheet(sheet, "D1", "blue") is recorded


@pytest.mark.parametrize(
    "flag,value",
    [("--asked", "not-a-date"), ("--needed-by", "tomorrow-ish"),
     ("--asked", "2026-99-99"), ("--needed-by", "2026-02-30")],
)
def test_add_rejects_malformed_dates(tmp_path: Path, capsys, flag: str, value: str) -> None:
    repo = decisions_repo(tmp_path)
    assert run_decisions(add_args(repo, flag, value)) == 1
    err = capsys.readouterr().err
    assert "ISO date YYYY-MM-DD" in err
    assert not (repo / "roadmap" / "decisions.yaml").is_file()


@pytest.mark.parametrize("asked_yaml", ["not-a-date", '"2026-99-99"', '"2026-02-30"'])
def test_list_rejects_malformed_asked_in_ledger(tmp_path: Path, capsys, asked_yaml: str) -> None:
    repo = decisions_repo(tmp_path)
    (repo / "roadmap" / "decisions.yaml").write_text(
        "version: 1\n"
        "entries:\n"
        "  - id: D1\n"
        "    node: M1.1\n"
        "    kind: decision\n"
        "    summary: x\n"
        "    why_now: y\n"
        "    options:\n"
        "      - label: a\n"
        "        effect: b\n"
        "    recommendation: a\n"
        "    recommendation_reason: r\n"
        "    default_if_unanswered: a\n"
        f"    asked: {asked_yaml}\n"
        "    status: open\n",
        encoding="utf-8",
    )
    assert run_decisions(["decisions", "list", "--repo-root", str(repo)]) == 1
    assert "decisions.schema:" in capsys.readouterr().err


def test_schema_rejects_incomplete_document(tmp_path: Path, capsys) -> None:
    repo = decisions_repo(tmp_path)
    (repo / "roadmap" / "decisions.yaml").write_text(
        "version: 1\nentries:\n  - id: D1\n    node: M1.1\n    status: open\n",
        encoding="utf-8",
    )
    assert run_decisions(["decisions", "list", "--repo-root", str(repo)]) == 1
    assert "decisions.schema:" in capsys.readouterr().err


def test_coordinator_prompt_and_skill_name_kind_and_shape(tmp_path: Path) -> None:
    repo = decisions_repo(tmp_path)
    text, _, err = build_prompt(repo, "M1.1", role="coordinator", model="human")
    assert err is None
    skill = SKILL.read_text(encoding="utf-8")
    for blob in (text, skill):
        assert "specy-road decisions list" in blob
        assert "Decisions waiting on you" in blob
        assert '--kind planning' in blob
        assert "--scope planning" not in blob
        assert "why now" in blob.lower()
        assert "recommendation" in blob.lower()
        assert "default" in blob.lower()
        assert "needed-by" in blob or "deadline" in blob.lower()


@pytest.mark.parametrize("name", ["specyrd-orchestrate.md", "specyrd-grind-session.md"])
def test_skills_post_the_grind_status_on_the_interval(name: str) -> None:
    """M22.68 A8: the coordinator posts `grind-session --status` at the start and every interval, not `--watch`."""
    text = (SKILL.parent / name).read_text(encoding="utf-8")
    para = next(p for p in text.split("\n\n") if p.startswith("**Status reports during a grind.**"))
    for phrase in ("specy-road grind-session --status", "grind.status_interval_minutes", "default 30",
                   "At the start of a grind", "post its text output to the chat unchanged",
                   "scheduler or wake-up", "the first turn after the interval", "Do not use `--watch` here",
                   "a person's terminal"):
        assert phrase in para, phrase
    assert "/loop" not in para and "Claude Code" not in para


CLOSED = {"status": "closed", "answer": "A: ship A", "closed": "2026-11-10T12:00:00+00:00"}


@pytest.mark.parametrize("kind, extra, ok", [
    ("decision", {**CLOSED, "decided_by": "operator", "channel": "pm-gui"}, True),
    ("human-action", {**CLOSED, "channel": "pm-gui"}, True),
    ("decision", {"channel": "pm-gui"}, False),                        # an open entry
    ("preference", {**CLOSED, "channel": "pm-gui"}, False),
    ("decision", {**CLOSED, "channel": "chat"}, False),
])
def test_channel_is_pm_gui_on_closed_questions_only(kind: str, extra: dict, ok: bool) -> None:
    """M17.15: ``channel`` says a decision was made in the PM GUI; nowhere else, and no other value."""
    doc = {"version": 1, "entries": [_question("D1", kind, "M1.1", **extra)]}
    assert (schema_errors(doc) == []) == ok, schema_errors(doc)


def test_the_coordinator_skill_processes_pm_gui_decisions() -> None:
    """M17.15 A6: the bundled skill pulls before each status check, processes every GUI decision, says so."""
    text = SKILL.read_text(encoding="utf-8")
    para = next(p for p in text.split("\n\n") if p.startswith("**Decisions made in the PM GUI.**"))
    for phrase in ("git pull --ff-only", "before each status check", "Decided in the GUI, not yet processed",
                   "decisions.gui_pending", "as an operator decision", "the PM's words",
                   "Processing PM GUI decision <id> on <node>: <words>"):
        assert phrase in para, phrase


def test_documented_search_kind_planning(tmp_path: Path) -> None:
    from specy_road.bundled_scripts.search_cli import main as search_main

    dest = tmp_path / "dogfood"
    shutil.copytree(DOGFOOD, dest)
    with pytest.raises(SystemExit) as exc:
        search_main(["contract", "--kind", "planning", "--repo-root", str(dest)])
    assert int(exc.value.code or 0) == 0


def _question(eid: str, kind: str, node: str | None, **extra: object) -> dict:
    entry: dict = {
        "id": eid, "kind": kind, "summary": eid, "asked": "2020-01-01", "status": "open",
    }
    if node is not None:
        entry["node"] = node
    if kind != "preference":
        entry.update(
            why_now="why",
            options=[{"label": "a", "effect": "b"}],
            recommendation="a",
            recommendation_reason="r",
            default_if_unanswered="a",
        )
    entry.update(extra)
    return entry


def _strict_repo(tmp_path: Path) -> Path:
    base_fixture(tmp_path)
    for doc in ("constitution/purpose.md", "constitution/principles.md", "docs/supply-chain-security.md"):
        (tmp_path / doc).parent.mkdir(exist_ok=True)
        (tmp_path / doc).write_text("# doc\n", encoding="utf-8")
    assert run_cli(tmp_path, "refresh-stubs").returncode == 0
    commit_project(tmp_path, tmp_path)
    return tmp_path


NOTICE = (
    "roadmap: notice — roadmap/decisions.yaml names no live node:\n"
    "  Dopen [decision] node M9.9\n"
    "  Hopen [human-action] node M9.8\n"
    "  Pact [preference] node M9.7"
)


def test_validate_notices_open_entries_naming_no_live_node(tmp_path: Path) -> None:
    """One stdout notice under --strict; closed, expired, no-node and live-node stay silent."""
    repo = _strict_repo(tmp_path)
    write_decisions(repo / "roadmap" / "decisions.yaml", {"version": 1, "entries": [
        _question("Dopen", "decision", "M9.9", asked="2020-01-01"),
        _question("Hopen", "human-action", "M9.8", asked="2020-01-02"),
        _question("Pact", "preference", "M9.7", asked="2020-01-03", expires="2099-12-31"),
        _question("Dclosed", "decision", "M8.8", status="closed", answer="a", closed="2020-01-02"),
        _question("Pexp", "preference", "M8.7", expires="2000-01-01"),
        _question("Pnone", "preference", None, expires="2099-12-31"),
        _question("Dlive", "decision", "M1.1", asked="2020-06-01"),
    ]})

    r = run_cli(repo, "validate", "--strict")

    assert r.returncode == 0, r.stderr
    assert r.stdout.count(NOTICE) == 1
    for silent in ("Dclosed", "Pexp", "Pnone", "Dlive", "M8.8", "M8.7"):
        assert silent not in r.stdout


_SILENT_LEDGER_TEXT = {
    "yaml": "version: [\n",
    "sequence": "- not-a-mapping\n",
    "empty_sequence": "[]\n",
}


@pytest.mark.parametrize(
    "case",
    [*_SILENT_LEDGER_TEXT, "utf8", "unreadable"],
)
def test_validate_stays_silent_on_an_invalid_decision_ledger(tmp_path: Path, case: str) -> None:
    repo = _strict_repo(tmp_path)
    path = repo / "roadmap" / "decisions.yaml"
    if case in _SILENT_LEDGER_TEXT:
        path.write_text(_SILENT_LEDGER_TEXT[case], encoding="utf-8")
    elif case == "utf8":
        path.write_bytes(b"\xff\xfe not utf-8")
    else:
        path.write_text("version: 1\nentries: []\n", encoding="utf-8")
        path.chmod(0)
    try:
        r = run_cli(repo, "validate", "--strict")
    finally:
        if case == "unreadable":
            path.chmod(0o644)

    assert r.returncode == 0, r.stderr
    assert "PermissionError" not in r.stderr
    assert "decisions.yaml" not in r.stdout
    assert "decisions.yaml" not in r.stderr


@pytest.mark.parametrize(("action", "channel", "effect"), [
    ("leaf-outcome", "coordinator-transcription",
     {"candidate": "a" * 40, "disposition": "approve", "blocks": [], "need": 1,
      "have": 0, "limits": []}),
    ("policy-acceptance", "pm-gui",
     {"policy_source": "b" * 40, "old_digest": "a" * 64, "new_digest": "b" * 64}),
    ("defer-findings", "terminal",
     {"rca_digest": "c" * 64, "round": 2, "author": "reviewer", "findings": [
         {"reviewer": "reviewer", "commit": "a" * 40, "category": "correctness",
          "finding": "forms disagree", "criterion": "A1", "input_class": "empty",
          "followup_key": "child-key", "followup_id": "M1.2"}]}),
    ("criterion-answer", "pm-gui", {"criterion": "A1", "answer": "ship"}),
])
def test_typed_approval_binds_effect_channel_and_request(action, channel, effect) -> None:
    from copy import deepcopy

    from specy_road.operator_decision import build_approval

    material = {"node": "M1.1", "title": "The question", **{
        "leaf-outcome": {"contract": [], "policy_digest": "d" * 64, "evidence": [], "approvals": [],
                         "signed": False, "verifier": [], "strong": [], "policy_pin": None,
                         "would_pass": True},
        "policy-acceptance": {"contract": [], "changes": [
            {"key": "required", "old": 1, "new": 2, "commit": "a" * 40}],
            "eligibility": ["eligible"], "consequences": ["another review"]},
        "defer-findings": {"contract": [], "qualified_rounds": [1], "followups": [
            {"parent": "M1", "title": "Handle empty input", "acceptance": ["Returns empty list"]}]},
        "criterion-answer": {"node_key": "leaf-key", "criterion_text": "Choose wording",
                             "question": _question("D1", "human-action", "M1.1", criterion="A1")},
    }[action]}
    approval = build_approval(
        action=action, node_key="leaf-key", claim_branch="feature/leaf", item_key="leaf-key",
        registration_commit="b" * 40, source_ref="dev", observed_oid="a" * 40,
        material=material, effect=effect, recorder="Person", quote="ship",
        locator="conversation turn 2",
    )
    criterion = action == "criterion-answer"
    entry = _question("D1", "human-action" if criterion else "decision", "M1.1", **CLOSED)
    entry.update(channel=channel, approval=approval, decided_by="operator", answer="ship")
    if criterion:
        entry["criterion"] = "A1"
    doc = {"version": 1, "entries": [entry]}
    assert schema_errors(doc) == []
    assert schema_errors({"version": 1, "entries": [entry, deepcopy(entry)]}) == [
        "duplicate decision id in the ledger"
    ]
    changed = deepcopy(doc)
    changed["entries"][0]["id"] = " "
    assert schema_errors(changed)
    changed = deepcopy(doc)
    changed["entries"][0]["approval"]["effect"].clear()
    assert schema_errors(changed)
    changed = deepcopy(doc)
    changed["entries"][0]["approval"]["request"]["items"][0]["material"]["title"] = "Changed"
    assert schema_errors(changed)
    entry["channel"] = "standing-rule"
    assert schema_errors(doc)


def test_ledger_and_copied_schema_are_read_at_one_integration_object(tmp_path: Path) -> None:
    from specy_road.orchestration.records.decisions import committed_decisions
    from tests.support.review import commit_file, git

    repo = decisions_repo(tmp_path)
    entry = _question("D1", "decision", "M1.1", migration_source={
        "node_key": "leaf-key", "source_commit": "a" * 40, "old_id": "D2",
        "entry_digest": "c" * 64,
    })
    doc = {"version": 1, "entries": [entry]}
    write_decisions(repo / "roadmap/decisions.yaml", doc)
    git(repo, "add", "roadmap/decisions.yaml")
    git(repo, "commit", "-qm", "publish question")
    git(repo, "checkout", "-qb", "feature/old-schema")
    commit_file(repo, "schemas/decisions.schema.json", "false\n", "stale schema")
    assert committed_decisions(repo, "dev") == doc
    with pytest.raises(ValueError, match="False schema"):
        committed_decisions(repo, "HEAD")
    commit_file(repo, "schemas/decisions.schema.json", '{"$ref":"#/$defs/missing"}', "broken reference")
    with pytest.raises(ValueError, match="unresolved decisions schema reference"):
        committed_decisions(repo, "HEAD")
    commit_file(repo, "schemas/decisions.schema.json", "{}", "wrong permissive schema")
    with pytest.raises(ValueError, match="strict version-1 decisions ledger schema"):
        committed_decisions(repo, "HEAD")
    commit_file(repo, "schemas/decisions.schema.json", "{\n", "unreadable schema")
    with pytest.raises(ValueError, match="schemas/decisions.schema.json"):
        committed_decisions(repo, "HEAD")
