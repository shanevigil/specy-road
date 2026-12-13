"""M17.15: ``POST /api/pm-decisions`` records a PM decision from the status modal behind the startup code.

M22.67's layouts with the review gate on: the GUI's checkout is the coordinator's, on the integration branch,
and the leaf is in its own worktree; with a remote the decision is pushed to the bare origin, with none the local
branch moves. ``create_app(decision_code=CODE)`` fixes the code. "Nothing recorded" (:meth:`Layout.snapshot`):
the integration tips (local and origin), the marker directory, the leaf registry and the server's ledger.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml
from starlette.testclient import TestClient

from specy_road.gui_app import DECISION_CODE_HEADER, NOT_STAMPED, create_app
from specy_road.runtime_paths import project_template_root
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.review_override import block_item, shortfall_text
from tests.support.review import (
    NODE,
    commit_file,
    make_layout_finish_repo,
    make_review_repo,
    review_text,
    git,
)
from tests.support.extracted.gui_app_pm_decisions import (
    CODE,
    FINDINGS,
    LEDGER,
    PREFERENCE,
    Layout,
    answer,
    approve,
    block,
    clean,
    client,
    layout,
    leaf_offer,
    ledger_at,
    question,
    with_questions,
)
from tests.support.extracted.review_override import ROSTER, STRONG


@pytest.fixture(autouse=True)
def manual_coordinator(monkeypatch):
    monkeypatch.delenv(ROLE_ENV, raising=False)


# --- answers -----------------------------------------------------------------


def test_an_answer_closes_the_entry_on_the_integration_branch(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"), question("D3"))
    sheet, server_ledger = (lay.run / NODE["planning_dir"]).read_bytes(), (lay.run / LEDGER).read_bytes()
    c = client()
    for eid, option, words, want in (("D1", "A", "ship A", "A: ship A"), ("D3", None, "neither", "neither")):
        before = lay.tip()
        r = answer(c, eid, option, words)
        assert r.status_code == 200, r.text
        tip = lay.tip()
        assert r.json() == {"id": eid, "integration_commit": tip, "destination": "origin/dev"}
        assert git(lay.bare, "rev-list", "--count", f"{before}..{tip}") == "1"
        assert git(lay.bare, "show", "--name-only", "--format=", tip).splitlines() == [LEDGER]
        e = ledger_at(lay, "origin/dev")[eid]
        assert (e["status"], e["answer"], e["decided_by"], e["channel"]) == ("closed", want, "operator", "pm-gui")
    assert (lay.run / NODE["planning_dir"]).read_bytes() == sheet
    assert clean(lay) == "" and (lay.run / LEDGER).read_bytes() == server_ledger


def test_a_local_answer_closes_in_place(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    local = lay.run / "roadmap" / "decisions.local.yaml"
    local.write_text(yaml.safe_dump({"version": 1, "entries": [question("D2")]}))
    before = lay.snapshot()
    r = answer(client(), "D2", "B", "only here")
    assert r.status_code == 200, r.text
    assert r.json() == {"id": "D2", "integration_commit": None, "destination": "local ledger"}
    (e,) = yaml.safe_load(local.read_text())["entries"]
    assert (e["status"], e["answer"], e["channel"], e["decided_by"]) == ("closed", "B: only here", "pm-gui", "operator")
    assert lay.snapshot() == before and clean(lay) == ""


# --- approval over a block -----------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize(("shape", "remote"), [("root", True), ("sr", True), ("root", False)])
def test_an_approval_over_a_block_is_m22_67s_record_with_the_channel(tmp_path: Path, monkeypatch, shape: str,
                                                                    remote: bool) -> None:
    lay = layout(tmp_path, monkeypatch, shape, remote)
    block(lay)
    c = client()
    offer = leaf_offer(c)
    head = git(lay.leaf, "rev-parse", "HEAD")
    assert (offer["commit"], offer["can_approve_over_block"]) == (head, True)
    assert offer["settles"] == [block_item("opus", head, FINDINGS), shortfall_text(1, 0)]
    before, registry = lay.tip(), (lay.leaf / "roadmap" / "registry.yaml").read_bytes()
    r = approve(c, offer)
    assert r.status_code == 200, r.text
    tip = lay.tip()
    where = "origin/dev" if remote else "local dev"
    assert r.json() == {"id": "D1", "integration_commit": tip, "destination": where, "gate_met": True}
    repo = lay.bare or lay.top
    assert git(repo, "rev-list", "--count", f"{before}..{tip}") == "1"
    assert git(repo, "show", "--name-only", "--format=", tip).splitlines() == [f"{lay.prefix}{LEDGER}"]
    e = ledger_at(lay, tip)["D1"]
    for part in (f"for commit {head},", block_item("opus", head, FINDINGS), '"false alarm"', "T <t@e.com>"):
        assert part in e["answer"]
    assert (e["status"], e["kind"], e["decided_by"], e["channel"]) == ("closed", "decision", "operator", "pm-gui")
    assert e["approval"]["locator"].startswith("pm-gui ")
    gate = c.get("/api/orchestration").json()["leaves"]["M1.1"]["gate"]
    assert gate["approvals"] == 0
    assert gate["settlements"] == [f"D1 on {e['approval']['source_ref']} @ {tip}"]
    assert not list(reviews_dir(lay.run, "M1.1").glob("OPERATOR-*.yaml"))
    assert (lay.leaf / "roadmap" / "registry.yaml").read_bytes() == registry   # the coordinator stamps it
    assert evaluate_gate(lay.leaf, NODE, head, branch="feature/rm-thing").passed
    assert clean(lay) == ""
    if remote:
        assert not (lay.run / LEDGER).exists()   # the server's ledger is unchanged


@pytest.mark.slow
def test_the_gate_still_unmet_after_the_commit_is_reported_recorded(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    block(lay)
    c = client()
    offer = leaf_offer(c)
    late = tmp_path / "REVIEW-sol.md"
    data = yaml.safe_load(review_text(offer["commit"], model="sol", verdict="block", a1="fail").split("---\n")[1])
    late.write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\nnotes\n")
    hook = lay.top / ".git" / "hooks" / "post-commit"   # the temporary worktree shares it
    hook.write_text(f"#!/bin/sh\ncp '{late}' '{reviews_dir(lay.run, 'M1.1')}/REVIEW-sol.md'\n")
    hook.chmod(0o755)
    before = lay.tip()
    r = approve(c, offer)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["id"], body["integration_commit"], body["destination"], body["gate_met"]) == (
        "D1", lay.tip(), "origin/dev", False)
    assert NOT_STAMPED in body["detail"] and lay.tip() != before
    assert ledger_at(lay, lay.tip())["D1"]["approval"]["quote"] == "false alarm"
    assert c.get("/api/health").status_code == 200


@pytest.mark.slow
def test_an_old_copied_schema_refuses_both_kinds_naming_refresh_schemas(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    schema = json.loads((project_template_root() / "schemas" / "decisions.schema.json").read_text())
    del schema["$defs"]["entry"]["properties"]["channel"]
    lay.on_dev("schemas/decisions.schema.json", json.dumps(schema), "a schema copied before channel")
    with_questions(lay, question("D1"))
    git(lay.leaf, "merge", "-q", "--no-edit", "dev")
    block(lay)
    c = client()
    offer = leaf_offer(c)
    before = lay.snapshot()
    for r in (answer(c, "D1", "A", "ship A"), approve(c, offer)):
        assert r.status_code == 400 and "specy-road upgrade --only schemas" in r.json()["detail"], r.text
    assert lay.snapshot() == before and c.get("/api/health").status_code == 200


# --- the code ------------------------------------------------------------------


@pytest.mark.parametrize("code", [None, "wrong", CODE.upper()])
def test_a_missing_or_wrong_code_is_refused(tmp_path: Path, monkeypatch, code: str | None) -> None:
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"))
    block(lay)
    c = client()
    offer = leaf_offer(c)
    before = lay.snapshot()
    assert answer(c, "D1", "A", "ship A", code=code).status_code == 403
    assert approve(c, offer, code=code).status_code == 403
    assert lay.snapshot() == before


def test_read_only_refuses_and_draws_no_code(tmp_path: Path, monkeypatch, capsys) -> None:
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"))
    before = lay.snapshot()
    capsys.readouterr()
    with TestClient(create_app(read_only=True)) as c:
        assert answer(c, "D1", "A", "ship A").status_code == 403
    assert "PM decisions" not in capsys.readouterr().err and lay.snapshot() == before


def test_the_code_is_shown_once_on_stderr_and_nowhere_else(tmp_path: Path, monkeypatch, capsys, caplog) -> None:
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"))
    capsys.readouterr()
    app = create_app()
    seen: list[str] = []
    with TestClient(app, raise_server_exceptions=False) as c:
        err = capsys.readouterr().err
        (line,) = [x for x in err.splitlines() if x.startswith("PM decisions: ")]
        code = line.split("decision: ", 1)[1].split(" ", 1)[0]
        assert len(code) >= 16 and err.count(code) == 1
        for route in app.routes:
            if "GET" in getattr(route, "methods", ()):
                r = c.get(route.path.replace("{", "").replace("}", "").replace(":path", ""))
                seen += [r.text, json.dumps(dict(r.headers))]
        r = answer(c, "D1", "A", "ship A", code=code)
        assert r.status_code == 200, r.text
        seen += [r.text, json.dumps(dict(r.headers))]
    assert not any(code in s for s in seen)
    assert code not in capsys.readouterr().err and code not in caplog.text
    assert code not in "".join(os.environ.values())
    for p in tmp_path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            assert code.encode() not in p.read_bytes(), p


def test_another_origin_is_refused_the_preflight(tmp_path: Path, monkeypatch) -> None:
    layout(tmp_path, monkeypatch)
    r = client().options("/api/pm-decisions", headers={
        "Origin": "https://example.com", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": DECISION_CODE_HEADER})
    assert "access-control-allow-origin" not in r.headers


# --- refusals --------------------------------------------------------------------


def _on_origin(lay: Layout, tmp_path: Path, **change) -> None:
    """Another clone changes D1 on the integration branch after the GUI read it."""
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "dev", str(lay.bare), str(other))
    path = other / LEDGER
    doc = yaml.safe_load(path.read_text())
    doc["entries"][0].update(change)
    path.write_text(yaml.safe_dump(doc))
    git(other, "-c", "user.email=o@e.com", "-c", "user.name=O", "commit", "-qam", "D1 changed elsewhere")
    git(other, "push", "-q", "origin", "dev")


def _close_on_origin(lay: Layout, tmp_path: Path) -> None:
    _on_origin(lay, tmp_path, status="closed", answer="B", closed="2026-11-10")


def _options_changed_on_origin(lay: Layout, tmp_path: Path) -> None:
    _on_origin(lay, tmp_path, options=[{"label": "C", "effect": "c"}], recommendation="C", default_if_unanswered="C")


def test_an_unpublished_closure_cannot_hide_the_shared_question(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"))
    path = lay.run / LEDGER
    doc = yaml.safe_load(path.read_text())
    doc["entries"][0].update(status="closed", answer="B", closed="2026-11-10")
    commit_file(lay.top, LEDGER, yaml.safe_dump(doc), "closed here")
    assert answer(client(), "D1", "A", "ship A").status_code == 200


ANSWER_REFUSALS = {   # (option, words, id, setup after the report) -> status
    "empty_words": (("A", "  ", "D1", None), 400),
    "multiline_words": (("A", "ship A\nnow", "D1", None), 400),   # no one-line sheet record could match it
    "reworded_on_origin": (("A", "ship A", "D1", lambda lay, tmp: _on_origin(lay, tmp, summary="Ship B instead?")), 409),
    "options_changed_on_origin": (("A", "ship A", "D1", _options_changed_on_origin), 400),
    "not_a_label": (("C", "ship C", "D1", None), 400),
    "unknown_id": (("A", "ship A", "D9", None), 400),
    "preference": ((None, "drop it", "P1", None), 400),

    "closed_on_origin": (("A", "ship A", "D1", _close_on_origin), 409),
}


@pytest.mark.parametrize("case", sorted(ANSWER_REFUSALS))
def test_an_answer_refusal_records_nothing(tmp_path: Path, monkeypatch, case: str) -> None:
    (option, words, eid, setup), status = ANSWER_REFUSALS[case]
    lay = layout(tmp_path, monkeypatch)
    with_questions(lay, question("D1"), PREFERENCE)
    if setup:
        setup(lay, tmp_path)
    before = lay.snapshot()
    r = answer(client(), eid, option, words)
    assert r.status_code == status, r.text
    assert r.json()["status"] == "pending"
    assert lay.snapshot() == before


def test_changed_criterion_keeps_the_displayed_question_open(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    chunk = "roadmap/phases/M1.json"
    graph = json.loads((lay.run / chunk).read_text())
    node = graph["nodes"][0]
    node["acceptance"][1] = "human: choose the format"
    lay.on_dev(chunk, json.dumps(graph), "ask about the format")
    with_questions(lay, question("D1", kind="human-action", criterion="A2"))
    c = client()
    report = c.get("/api/grind-status", params={"until": "M1.1"}).json()
    entry, = report["decisions"]["ledger"]
    node["acceptance"][1] = "human: choose the retention period"
    lay.on_dev(chunk, json.dumps(graph), "replace the criterion")
    before = lay.snapshot()
    response = c.post("/api/pm-decisions", headers={DECISION_CODE_HEADER: CODE}, json={
        "kind": "answer", "id": entry["id"], "expect": entry["request_digest"],
        "option": "A", "words": "use the first format",
    })
    assert response.status_code == 409 and response.json()["status"] == "pending"
    assert lay.snapshot() == before


def _moved(lay: Layout, _tmp: Path) -> None:
    commit_file(lay.leaf, "src/later.py", "x\n", "one more commit")


def _second_block(lay: Layout, _tmp: Path) -> None:
    block(lay, "sol")


@pytest.mark.slow
@pytest.mark.parametrize("case", ["empty_words", "multiline_words", "stale_commit", "stale_settles", "missing_digest"])
def test_an_approval_refusal_records_nothing(tmp_path: Path, monkeypatch, case: str) -> None:
    lay = layout(tmp_path, monkeypatch)
    block(lay)
    c = client()
    report = c.get("/api/grind-status", params={"until": "M1.1"}).json()
    offer = next(item for item in report["held"] + report["active"] if item["id"] == "M1.1")
    digest = next(g["member_digests"]["M1.1"] for g in report["groups"] if "member_digests" in g)
    {"stale_commit": _moved, "stale_settles": _second_block}.get(case, lambda *_a: None)(lay, tmp_path)
    before = lay.snapshot()
    words = {"empty_words": "", "multiline_words": "false\r\nalarm"}.get(case, "false alarm")
    r = c.post("/api/pm-decisions", headers={DECISION_CODE_HEADER: CODE}, json={
        "kind": "approve-over-block", "node_id": offer["id"], "commit": offer["commit"],
        "settles": offer["settles"], "words": words, "expect": None if case == "missing_digest" else digest,
    })
    assert r.json()["status"] == "pending"
    assert r.status_code == (400 if case.endswith("_words") else 409), r.text
    assert lay.snapshot() == before


def _no_email(lay: Layout, monkeypatch) -> str:
    empty = lay.top.parent / "empty.gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(lay.top, "config", "--unset", "user.email")
    return "git identity"


def _executor(_lay: Layout, monkeypatch) -> str:
    monkeypatch.setenv(ROLE_ENV, "executor")
    return ROLE_ENV


@pytest.mark.slow
@pytest.mark.parametrize("case", ["strong_review", "role", "identity"])
def test_a_withheld_approval_names_why_and_records_nothing(tmp_path: Path, monkeypatch, case: str) -> None:
    lay = layout(tmp_path, monkeypatch, roster=STRONG if case == "strong_review" else ROSTER)
    block(lay)
    c = client()
    offer = leaf_offer(c)
    named = {"strong_review": lambda *_a: "strong_review[0]", "role": _executor, "identity": _no_email}[case](
        lay, monkeypatch)
    before = lay.snapshot()
    r = approve(c, offer)
    assert r.status_code == 400 and named in r.json()["detail"], r.text
    assert lay.snapshot() == before


@pytest.mark.slow
def test_a_refused_push_records_nothing(tmp_path: Path, monkeypatch) -> None:
    lay = layout(tmp_path, monkeypatch)
    hook = lay.bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho protected >&2\nexit 1\n")
    hook.chmod(0o755)
    block(lay)
    c = client()
    offer = leaf_offer(c)
    before = lay.snapshot()
    r = approve(c, offer)
    assert r.status_code == 400 and "git push origin" in r.json()["detail"], r.text
    assert r.json()["status"] == "pending"
    assert lay.snapshot() == before and c.get("/api/health").status_code == 200
