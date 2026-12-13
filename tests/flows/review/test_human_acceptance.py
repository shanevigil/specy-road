"""``human:`` acceptance items: reviewers skip them, ``finish-this-task`` waits for a person's decision (M11.9).

An item a person must satisfy (approve wording, supply a link) made both
reviewers spend full runs and then block. Marked ``human:`` it is ``n/a`` for a
review, and the leaf finishes only once a person has closed its
``decisions.yaml`` entry, published on the integration branch;
a planning-sheet ``A#:`` line no longer counts, since any agent can write it.
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
import yaml

from specy_road.bundled_scripts import decisions_cli, finish_task, review_cli
from specy_road.orchestration.role_prompt_rca import reviewer_preamble
from specy_road.bundled_scripts.finish_task import human_acceptance_ids, undecided_human_items
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from tests.support.review import NODE, commit_file, make_review_repo, git
from tests.support.extracted.review_override import rebind
from tests.support.extracted.gui_app_pm_decisions import (
    answer,
    client,
    layout,
    ledger_at,
    question,
    with_questions,
)

HUMAN_NODE = {**NODE, "acceptance": ["a.py exists", "human: the maintainer approves the wording"]}
SHEET = NODE["planning_dir"]
LEDGER = "roadmap/decisions.yaml"
CHUNK = "roadmap/phases/M1.json"


def _human_repo(tmp_path: Path) -> Path:
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, CHUNK, json.dumps({"nodes": [HUMAN_NODE]}), "mark A2 human")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-edit", "dev")
    return repo


def _entry(**extra) -> dict:
    return {**question("H1", kind="human-action", criterion="A2"), **extra}


def _closed(**extra) -> dict:
    return _entry(status="closed", answer="A: approved", closed="2026-11-11T12:00:00+00:00",
                  decided_by="operator", channel="terminal", **extra)


def _ledger(*entries: dict) -> str:
    return yaml.safe_dump({"version": 1, "entries": list(entries)})


def _finish_err(repo: Path, capsys) -> str:
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(repo)])
    assert e.value.code == 1
    return capsys.readouterr().err


def _status(repo: Path, capsys) -> tuple[int, list[str], str]:
    out = []
    for extra in (["--json"], []):
        capsys.readouterr()
        with pytest.raises(SystemExit) as e:
            review_cli.main(["handoff", "status", "M1.1", *extra, "--repo-root", str(repo)])
        out.append((e.value.code, capsys.readouterr().out))
    assert out[0][0] == out[1][0]
    return out[0][0], json.loads(out[0][1])["nodes"][0]["human_criteria_undecided"], out[1][1]


def test_marker_ids() -> None:
    assert human_acceptance_ids(HUMAN_NODE) == ["A2"]
    assert human_acceptance_ids(NODE) == []


def test_reviewer_is_told_to_skip_a_human_item() -> None:
    text = "\n".join(reviewer_preamble("M1.1", "r1"))
    assert "`human:`" in text and "mark it `n/a`" in text and "write `human` as its reason" in text


def test_finish_refuses_until_a_person_closes_the_ledger_entry(tmp_path: Path, capsys, monkeypatch) -> None:
    repo = _human_repo(tmp_path)
    before = git(repo, "rev-parse", "HEAD")
    code, undecided, text = _status(repo, capsys)
    assert undecided == ["A2"] and "human criteria undecided: A2" in text

    err = _finish_err(repo, capsys)
    assert "error: M1.1 has human acceptance item(s) with no person's decision: A2." in err
    assert "A planning-sheet `A#:` line no longer counts." in err
    assert "decisions add M1.1 --kind human-action --criterion A2" in err
    assert "decisions close <ID>" in err and "PM GUI's Status window" in err
    assert "implementation review is required" not in err
    assert git(repo, "rev-parse", "HEAD") == before

    commit_file(repo, LEDGER, _ledger(_closed()), "feature-only answer")
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == ["A2"]
    assert _add(repo, "--id", "H1") == 0
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p="": "y")
    assert _close(repo) == 0
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == []
    err = _finish_err(repo, capsys)
    assert "no person's decision" not in err
    assert "implementation review is required" in err   # the next gate, as before
    code_after, undecided, text = _status(repo, capsys)
    assert (code_after, undecided) == (code, []) and "human criteria undecided" not in text


def _sheet_line(repo: Path) -> None:
    commit_file(repo, SHEET, (repo / SHEET).read_text() + "\n## Decisions and notes\n\n- [x] A2: approved\n", "sheet")


@pytest.mark.parametrize("setup", [
    lambda r: None,                                                                             # F1 no entry
    _sheet_line,                                                                                # F2 sheet line only
    lambda r: commit_file(r, LEDGER, _ledger(_entry()), "open"),                               # F3 open
    lambda r: commit_file(r, LEDGER, _ledger({k: v for k, v in _closed().items() if k != "channel"}), "x"),  # F4
    lambda r: commit_file(r, LEDGER, _ledger(_closed(node="M1.2")), "other node"),             # F5
    lambda r: commit_file(r, LEDGER, _ledger(_closed(criterion="A1")), "other criterion"),     # F5
    lambda r: (r / "roadmap" / "decisions.local.yaml").write_text(_ledger(_closed())),          # F6 local only
    lambda r: (r / LEDGER).write_text(_ledger(_closed())),                                      # F7 uncommitted
], ids=["no-entry", "sheet-line", "open", "no-channel", "other-node", "other-criterion", "local", "uncommitted"])
def test_only_a_committed_person_closed_entry_decides(tmp_path: Path, capsys, setup) -> None:
    repo = _human_repo(tmp_path)
    setup(repo)
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == ["A2"]
    assert "no person's decision: A2." in _finish_err(repo, capsys)


def test_an_untyped_closure_on_the_integration_branch_cannot_decide_a_criterion(tmp_path: Path) -> None:
    repo = _human_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, LEDGER, _ledger(_closed()), "decided on dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    assert undecided_human_items(repo, HUMAN_NODE, None) == ["A2"]   # no integration ref: the leaf HEAD alone
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == ["A2"]


def test_legacy_answer_requires_the_historical_open_question_and_same_criterion(tmp_path: Path) -> None:
    repo = _human_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, LEDGER, _ledger(_entry()), "ask the person")
    commit_file(repo, LEDGER, _ledger(_closed()), "record the answer")
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == []
    replacement = {**HUMAN_NODE, "acceptance": ["a.py exists", "human: choose the archive format"]}
    commit_file(repo, CHUNK, json.dumps({"nodes": [replacement]}), "reuse A2")
    assert undecided_human_items(repo, replacement, "refs/heads/dev") == ["A2"]


def test_the_pm_gui_answer_decides_the_criterion(tmp_path: Path, monkeypatch, capsys) -> None:
    """F9: the GUI's own close path, committed and pushed on the integration branch only."""
    monkeypatch.delenv(ROLE_ENV, raising=False)   # the manual coordinator
    lay = layout(tmp_path, monkeypatch)
    lay.on_dev(CHUNK, json.dumps({"nodes": [HUMAN_NODE]}), "mark A2 human")
    git(lay.leaf, "merge", "-q", "--no-edit", "dev")
    with_questions(lay, _entry())
    assert answer(client(), "H1", "A", "wording approved").status_code == 200
    entry = ledger_at(lay, "origin/dev")["H1"]
    assert (entry["decided_by"], entry["channel"]) == ("operator", "pm-gui")
    assert not (lay.leaf / LEDGER).exists()
    err = _finish_err(lay.leaf, capsys)
    assert "no person's decision" not in err and "implementation review is required" in err


# --- decisions add --criterion and the person-only close ----------------------


def _cli(*argv: str) -> int:
    with pytest.raises(SystemExit) as e:
        decisions_cli.main(list(argv))
    return int(e.value.code or 0)


def _add(repo: Path, *extra: str, kind: str = "human-action", criterion: str = "A2") -> int:
    return _cli("decisions", "add", "M1.1", "--kind", kind, "--criterion", criterion, "--summary", "Wording ok?",
                "--why", "A2 needs a person", "--option", "yes|ships", "--recommendation", "yes",
                "--recommendation-reason", "reviewed", "--default", "no", *extra, "--repo-root", str(repo))


def _criterion_repo(tmp_path: Path) -> Path:
    repo = _human_repo(tmp_path)
    assert _add(repo, "--id", "H1") == 0
    assert yaml.safe_load(git(repo, "show", f"dev:{LEDGER}"))["entries"][0]["criterion"] == "A2"
    return repo


@pytest.mark.parametrize("kind, criterion, local", [
    ("decision", "A2", None), ("human-action", "A1", None),
    ("human-action", "A2", None),                                   # the second open A2
    ("human-action", "A2", "version: 1\nentries:\n- {id: P1, kind: preference, summary: s, status: open}\n"),
])
def test_add_criterion_refusals_write_nothing(tmp_path: Path, capsys, kind: str, criterion: str,
                                              local: str | None) -> None:
    """The last row: a schema-invalid local ledger (``asked`` missing) hides nothing; the add still refuses."""
    repo = _criterion_repo(tmp_path)   # an open A2 entry already
    if local:
        (repo / "roadmap" / "decisions.local.yaml").write_text(local)
    before = git(repo, "rev-parse", "dev")
    assert _add(repo, kind=kind, criterion=criterion) == 1
    assert git(repo, "rev-parse", "dev") == before


def _close(repo: Path) -> int:
    return _cli("decisions", "close", "H1", "--answer", "approved", "--repo-root", str(repo))


def _unset_identity(repo: Path, monkeypatch) -> None:
    empty = repo.parent / "empty.gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(repo, "config", "--unset", "user.email")


@pytest.mark.parametrize("tty, role, reply, identity", [
    (False, None, "y", True),                     # C1 not a terminal
    *[(True, role, "y", True) for role in ("executor", "reviewer", "rca", "", " coordinator", "Coordinator", "coordinator")],  # C2
    (True, None, "y", False),                     # C3 identity unset
    (True, None, "n", True),                      # C4
    (True, "coordinator", "", True),              # C4
])
def test_a_criterion_close_refused_writes_nothing(tmp_path: Path, monkeypatch, capsys, tty, role, reply,
                                                  identity) -> None:
    repo = _criterion_repo(tmp_path)
    before = git(repo, "rev-parse", "dev")
    if role == "reviewer":
        git(repo, "remote", "add", "origin", str(repo))
        git(repo, "fetch", "origin")
        git(repo, "remote", "set-head", "origin", "dev")
        git(repo, "branch", "fetch-probe", "dev")
    monkeypatch.setattr("sys.stdin.isatty", lambda: tty)
    monkeypatch.setattr("builtins.input", lambda _p="": reply)
    if role is None:
        monkeypatch.delenv(ROLE_ENV, raising=False)
    else:
        monkeypatch.setenv(ROLE_ENV, role)
    if not identity:
        _unset_identity(repo, monkeypatch)
    assert _close(repo) == 1
    assert git(repo, "rev-parse", "dev") == before
    if role == "reviewer":
        assert "person's decision" in capsys.readouterr().err
        assert not git(repo, "for-each-ref", "refs/remotes/origin/fetch-probe")


@pytest.mark.parametrize("integration_prefix", ["", "moved/"])
def test_a_person_at_a_terminal_closes_the_criterion(
    tmp_path: Path, monkeypatch, capsys, integration_prefix: str,
) -> None:
    repo = _criterion_repo(tmp_path)
    if integration_prefix:
        git(repo, "checkout", "-q", "dev")
        moved = integration_prefix.rstrip("/")
        (repo / moved).mkdir()
        git(repo, "mv", "roadmap", "planning", "schemas", moved)
        commit_file(repo, ".specyrd/manifest.json", json.dumps({"project_root": moved}),
                    "move the authoritative project")
        git(repo, "checkout", "-q", "feature/rm-thing")
        assert not (repo / moved).exists()
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p="": "y")
    capsys.readouterr()
    assert _close(repo) == 0
    shown = capsys.readouterr().out
    assert "M1.1" in shown and "A2: human: the maintainer approves the wording" in shown and "approved" in shown
    e = yaml.safe_load(git(repo, "show", f"dev:{integration_prefix}{LEDGER}"))["entries"][0]
    assert (e["status"], e["decided_by"], e["channel"]) == ("closed", "operator", "terminal")
    assert e["answer"] == "approved (recorded by T <t@e.com>)"
    assert e["approval"]["action"] == "criterion-answer"
    assert e["approval"]["request"]["items"][0]["material"]["proposed_answer"] == "approved"
    assert not (repo / LEDGER).exists()
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == []


def test_interactive_answer_uses_the_digest_of_the_unanswered_question(tmp_path: Path, monkeypatch, capsys) -> None:
    repo = _criterion_repo(tmp_path)
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    args = ["decisions", "close", "H1", "--repo-root", str(repo), "--expect"]
    assert _cli(*args, "0" * 64) == 1
    shown = capsys.readouterr().out
    digest = re.search(r"Request: ([a-f0-9]{64})", shown).group(1)
    assert all(label in shown for label in ("Context:", "What changed:", "Reason:", "Effect:", "Alternative:"))
    command, = [line for line in shown.splitlines() if line.startswith("specy-road ")]
    assert shlex.split(command) == ["specy-road", *args, digest]
    with pytest.raises(SystemExit):
        review_cli.main(["review", "status", "M1.1", "--json", "--repo-root", str(repo)])
    offered, = [g for g in json.loads(capsys.readouterr().out)["groups"]
                if g["request"]["items"][0]["action"] == "criterion-answer"]
    assert offered["argv"] == shlex.split(command)
    monkeypatch.setattr("builtins.input", lambda prompt: "accept use the second wording")
    assert _cli(*args, digest) == 0
    entry = yaml.safe_load(git(repo, "show", f"dev:{LEDGER}"))["entries"][0]
    assert entry["approval"]["request_digest"] == digest
    assert entry["approval"]["quote"] == "use the second wording"
    assert "proposed_answer" not in entry["approval"]["request"]["items"][0]["material"]


@pytest.mark.parametrize("scope", [{"project": "f" * 40}, {"source_ref": "refs/heads/other-branch"}],
                         ids=["other-project", "other-source"])
def test_an_answer_bound_elsewhere_decides_nothing(tmp_path: Path, monkeypatch, scope: dict) -> None:
    repo = _criterion_repo(tmp_path)
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _p="": "y")
    assert _close(repo) == 0 and undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == []
    entry = yaml.safe_load(git(repo, "show", f"dev:{LEDGER}"))["entries"][0]
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, LEDGER, _ledger(rebind(entry, **scope)), "rebind the answer")
    git(repo, "checkout", "-q", "feature/rm-thing")
    assert undecided_human_items(repo, HUMAN_NODE, "refs/heads/dev") == ["A2"]


@pytest.mark.parametrize("change", ["text", "options", "destination"])
def test_criterion_changed_during_confirmation_stays_open(tmp_path: Path, monkeypatch, change: str) -> None:
    repo = _criterion_repo(tmp_path)
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    def confirm(_prompt):
        git(repo, "checkout", "-q", "dev")
        if change == "text":
            node = {**HUMAN_NODE, "acceptance": ["a.py exists", "human: approve a different release"]}
            commit_file(repo, CHUNK, json.dumps({"nodes": [node]}), "Change the criterion")
        elif change == "options":
            doc = yaml.safe_load((repo / LEDGER).read_text())
            doc["entries"][0]["options"][0]["effect"] = "different consequences"
            commit_file(repo, LEDGER, yaml.safe_dump(doc), "Change the answer options")
        else:
            (repo / "roadmap/decisions.local.yaml").write_text(_ledger(_entry()))
        git(repo, "checkout", "-q", "feature/rm-thing")
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    assert _close(repo) == 1
    entry = yaml.safe_load(git(repo, "show", f"dev:{LEDGER}"))["entries"][0]
    assert entry["status"] == "open" and "approval" not in entry


def test_an_old_integration_schema_refuses_a_criterion_before_confirmation(tmp_path: Path, monkeypatch, capsys) -> None:
    from specy_road.runtime_paths import project_template_root

    repo = _criterion_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    schema = json.loads((project_template_root() / "schemas/decisions.schema.json").read_text())
    del schema["$defs"]["entry"]["properties"]["approval"]
    commit_file(repo, "schemas/decisions.schema.json", json.dumps(schema), "Older strict schema")
    git(repo, "checkout", "-q", "feature/rm-thing")
    head = git(repo, "rev-parse", "dev")
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    assert _close(repo) == 1
    captured = capsys.readouterr()
    assert "specy-road upgrade --only schemas" in captured.err and "publish" in captured.err
    assert "Record your words" not in captured.out and git(repo, "rev-parse", "dev") == head


def test_busy_repository_refuses_before_criterion_confirmation(tmp_path: Path, monkeypatch) -> None:
    from specy_road.repo_lock import pickup_finish_lock

    repo = _criterion_repo(tmp_path)
    before = git(repo, "rev-parse", "dev")
    monkeypatch.delenv(ROLE_ENV, raising=False)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    with pickup_finish_lock(repo, operation="other writer"):
        assert _close(repo) == 1
    assert git(repo, "rev-parse", "dev") == before
