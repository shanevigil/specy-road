"""M22.51: ``review operator-decision`` and the gate's reading of the decision it records (the sheet's test table).

In-process CLI on a temporary repo (:func:`tests.support.review.make_review_repo`); refusals assert exit 1
and unchanged ledger and marker bytes.
"""

from __future__ import annotations

from tests.support import REPO
import json
import shutil
from pathlib import Path
from typing import Callable

import pytest
import yaml

from tests.support.review import NODE, commit_file, make_review_repo, review_text, git
from tests.support.extracted.review_policy_pin import SUBJECT, fixture_digest, historical_block_approval

from specy_road.bundled_scripts import decisions_cli, mark_implementation_reviewed, review_cli
from specy_road.bundled_scripts.grind_session_args import parse_grind_session_args
from specy_road.orchestration.grind.grind_session import run_session
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.review_override import block_item, shortfall_text
from specy_road import cli
from specy_road.review_policy_pin import pinned_message
from tests.support.same.head_efa27b25c0a5 import head as head_fn
from tests.support.extracted.review_override import ROSTER, STRONG, rebind

LEDGER = Path("roadmap") / "decisions.yaml"
SHEET = NODE["planning_dir"]
PLAIN = "# M1.1 Thing\n\n## Intent\n\nDo the thing.\n\n## Tier\n\nplain: a small change.\n"
FINDINGS = {"correctness": ["A1 regressed"], "boundary": ["CRLF input still warns"]}
LIMITS = ["A1 regressed: accepted for the release", "CRLF input still warns: a follow-up leaf"]


@pytest.fixture(autouse=True)
def manual_coordinator(monkeypatch):
    """Role unset (the manual coordinator) unless a test sets it."""
    monkeypatch.delenv(ROLE_ENV, raising=False)


def _cli(module, *args: str) -> int:
    with pytest.raises(SystemExit) as e:
        module.main(list(args))
    return e.value.code




def _block(repo: Path, model: str = "opus", findings: dict | None = None, extra: tuple[str, ...] = ()) -> None:
    """``model`` files a block of HEAD on A1 with ``findings`` (default: one correctness finding)."""
    text = review_text(head_fn(repo), model=model, verdict="block", a1="fail")
    data = yaml.safe_load(text.split("---\n")[1])
    body = text.rsplit("---\n", 1)[1]
    data["findings"].update(findings or {"correctness": ["A1 regressed"]})
    notes = repo.parent / f"notes-{model}.md"
    notes.write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n" + body)
    assert _cli(review_cli, "review", "record", "M1.1", "--model", model, "--verdict", "block",
                "--file", str(notes), *extra, "--repo-root", str(repo)) == 0
    notes.unlink()   # inside the git checkout for an sr/ project


def _ready(repo: Path) -> None:
    """composer's hand-off at HEAD: composer is a party to the leaf."""
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "READY-composer.md").write_text(
        f"---\nnode_id: M1.1\nagent: composer\nbranch: feature/rm-thing\ncommit: {head_fn(repo)}\n"
        f"base: {git(repo, 'rev-parse', 'dev')}\nchanged_paths: [src/a.py]\n---\n")


def _decide(repo: Path, *extra: str, quote: str | None = "approved", decision: str = "approve") -> int:
    import contextlib
    import io

    expect = ()
    if quote is not None:
        with contextlib.redirect_stdout(io.StringIO()) as output:
            _cli(review_cli, "review", "status", "M1.1", "--decision", decision, "--json",
                 "--repo-root", str(repo))
        groups = json.loads(output.getvalue())["groups"]
        expect = ("--expect", groups[0]["request_digest"] if groups else "0" * 64)
    return _cli(review_cli, "review", "operator-decision", "M1.1", "--decision", decision, "--session", "chat-7",
                *(("--quote", quote) if quote is not None else ()), *expect, *extra, "--repo-root", str(repo))


def _status(repo: Path, capsys) -> tuple[int, dict, str]:
    """``(exit, --json node, text of handoff status and review list)``."""
    capsys.readouterr()
    code = _cli(review_cli, "handoff", "status", "M1.1", "--json", "--repo-root", str(repo))
    st = json.loads(capsys.readouterr().out)["nodes"][0]
    _cli(review_cli, "handoff", "status", "M1.1", "--repo-root", str(repo))
    assert _cli(review_cli, "review", "list", "M1.1", "--repo-root", str(repo)) == 0
    return code, st, capsys.readouterr().out


def _ledger(repo: Path) -> list[dict]:
    return yaml.safe_load(git(repo, "show", f"dev:{LEDGER}"))["entries"]


def _blockers(repo: Path) -> list[str]:
    return [b.model for b in evaluate_gate(repo, NODE, head_fn(repo)).blocks]


def _on_dev(repo: Path, rel: str, text: str) -> None:
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, rel, text, f"edit {rel}")
    git(repo, "checkout", "-q", "feature/rm-thing")


@pytest.mark.slow
@pytest.mark.parametrize(("policy", "block", "role", "disposition"), [
    ("{reviewers_required: 1}", True, None, "approve"),            # block: a counted correctness block, role unset
    ("{reviewers_required: 1}", True, None, "accept-with-limits"),
    ("{reviewers_required: 2}", False, "coordinator", "approve"),  # shortfall: none approved
])
def test_the_operator_form_records_the_decision_and_the_gate_honours_it(tmp_path: Path, capsys, monkeypatch,
                                                                        policy: str, block: bool, role, disposition) -> None:
    rules = ROSTER.replace("{reviewers_required: 1}", policy)
    scheduled = rules.replace("policy: {", "policy: {max_workers: 4, ").replace(
        "id: sonnet,", "id: sonnet, available: false,")
    repo = make_review_repo(tmp_path, orchestration=scheduled)
    if block:
        _block(repo)
    if role:
        monkeypatch.setenv(ROLE_ENV, role)
    head = head_fn(repo)
    assert _decide(repo, quote="accept as-is", decision=disposition) == 0
    (entry,) = _ledger(repo)
    assert (entry["kind"], entry["status"], entry["node"], entry["decided_by"]) == (
        "decision", "closed", "M1.1", "operator")
    need = 1 if block else 2
    for part in (f"for commit {head},", "T <t@e.com>", '"accept as-is"', shortfall_text(need, 0)):
        assert part in entry["answer"]
    assert (block_item("opus", head, {"correctness": ["A1 regressed"]}) in entry["answer"]) is block
    assert entry["approval"]["effect"]["disposition"] == disposition
    assert entry["approval"]["locator"] == "chat-7"
    assert entry["approval"]["effect"]["candidate"] == head
    assert not list(reviews_dir(repo, "M1.1").glob("OPERATOR-*.yaml"))
    code, st, text = _status(repo, capsys)
    assert (code, st["state"]) == (0, "approved")
    (receipt,) = st["operator_decisions"]
    assert receipt["publication"] == git(repo, "rev-parse", "dev")
    assert receipt["offer"]["effect"] == entry["approval"]["effect"]
    assert f"0/{need} reviews" in st["policy"] and text.count(f"accepted by operator decision {entry['id']}") >= 2
    assert run_session(parse_grind_session_args(["--status", "--until", "M1.1", "--repo-root", str(repo)])) == 0
    assert "review gate met" in capsys.readouterr().out

    # Historical writers hashed all committed fields, including this pause and capacity.
    if disposition == "accept-with-limits":
        observed = git(repo, "rev-parse", "dev^")
        entry["approval"] = historical_block_approval(head, observed, fixture_digest(scheduled))
        _on_dev(repo, LEDGER, yaml.safe_dump({"version": 1, "entries": [entry]}))
        published = git(repo, "rev-parse", "dev")
    else:
        published = receipt["publication"]
        assert receipt["offer"]["material"]["policy_digest"] == fixture_digest(rules)
        _on_dev(repo, "roadmap/orchestration.yaml", scheduled.replace("max_workers: 4", "max_workers: 6"))
        tip = git(repo, "rev-parse", "dev")
        assert _cli(review_cli, "review", "operator-decision", "M1.1", "--decision", disposition,
                    "--expect", receipt["request_digest"], "--quote", "accept as-is", "--session", "chat-7",
                    "--repo-root", str(repo)) == 0
        assert git(repo, "rev-parse", "dev") == tip and _ledger(repo) == [entry]
    _on_dev(repo, "roadmap/orchestration.yaml", rules.replace("policy: {", "policy: {max_workers: 6, "))
    clone = tmp_path / "reader"
    git(repo, "clone", "-q", "-b", "dev", str(repo), str(clone))
    git(clone, "remote", "set-head", "origin", "dev")
    if block:
        shutil.copytree(reviews_dir(repo, "M1.1"), reviews_dir(clone, "M1.1"), dirs_exist_ok=True)
    capsys.readouterr()
    _cli(review_cli, "review", "status", "M1.1", "--json", "--repo-root", str(clone))
    carried, = json.loads(capsys.readouterr().out)["nodes"][0]["operator_decisions"]
    assert (carried["id"], carried["publication"], carried["effect"]) == (
        entry["id"], published, entry["approval"]["effect"])
    _on_dev(repo, "roadmap/orchestration.yaml", rules.replace("policy: {", "policy: {max_fix_rounds: 3, "))
    assert not _status(repo, capsys)[1]["operator_decisions"]


def test_publication_reports_the_receipt_even_when_an_earlier_question_quotes_its_digest(
        tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    assert _decide(repo) == 0
    (entry,) = _ledger(repo)
    git(repo, "checkout", "-qb", "publication-history", "dev^")
    question = {k: v for k, v in entry.items() if k not in
                ("approval", "answer", "closed", "channel", "decided_by")}
    question.update(id="Dother", status="open", summary=entry["approval"]["item_digest"])
    doc = {"version": 1, "entries": [question]}
    commit_file(repo, LEDGER.as_posix(), yaml.safe_dump(doc), "publish unrelated question")
    doc["entries"].append(entry)
    published = commit_file(repo, LEDGER.as_posix(), yaml.safe_dump(doc), "publish the receipt")
    doc["entries"][0]["summary"] = "clarified question"
    commit_file(repo, LEDGER.as_posix(), yaml.safe_dump(doc), "edit unrelated question")
    git(repo, "branch", "-f", "dev", "HEAD")
    git(repo, "checkout", "-q", "feature/rm-thing")
    (receipt,) = _status(repo, capsys)[1]["operator_decisions"]
    assert receipt["publication"] == published

    from specy_road.orchestration.records.decisions import decision_publication_commit

    git(repo, "checkout", "-q", "publication-history")
    (repo / "project").mkdir()
    git(repo, "mv", "roadmap", "schemas", "project/")
    moved = commit_file(repo, ".specyrd/manifest.json", '{"project_root":"project"}', "relocate project")
    assert decision_publication_commit(repo / "project", moved, entry) == published


@pytest.mark.slow
@pytest.mark.parametrize("path", ["src/b.py", "roadmap/orchestration.yaml"])
def test_the_decision_holds_across_bookkeeping_only(tmp_path: Path, capsys, path: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    assert _decide(repo) == 0
    commit_file(repo, SHEET, (repo / SHEET).read_text().replace("Do the thing.", "Clarified."), "sheet only")   # bookkeeping: the decision still holds
    assert _status(repo, capsys)[1]["state"] == "approved"
    commit_file(repo, path, (repo / path).read_text() + "# more\n" if (repo / path).exists() else "b = 1\n", "code")
    assert _status(repo, capsys)[1]["state"] != "approved"
    _block(repo)   # the same block at the new commit counts
    assert _blockers(repo) == ["opus"]


def test_tier_change_revokes_operator_decision(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    assert _decide(repo) == 0
    assert _status(repo, capsys)[1]["state"] == "approved"
    commit_file(repo, SHEET, PLAIN, "assign a tier")
    assert _status(repo, capsys)[1]["state"] != "approved"


@pytest.mark.slow
def test_a_later_block_still_counts_until_a_new_decision_names_it(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    quoted = block_item("sonnet", head_fn(repo), {"boundary": ["CRLF input still warns"]})
    assert _decide(repo, quote=f"accept opus only, even if a later review says {quoted}") == 0
    _block(repo, "sonnet", {"boundary": ["CRLF input still warns"]})
    assert _blockers(repo) == ["sonnet"]
    assert _decide(repo, quote="both are fine") == 0   # replaces the marker, so it names opus's block again
    code, st, _text = _status(repo, capsys)
    assert (code, st["state"]) == (0, "approved") and _blockers(repo) == []


@pytest.mark.parametrize("change", ["missing", "invalid", "unattributed", "private", "feature-only", "uncommitted",
                                    "other-project", "other-source", "missing-observation", "unrelated-observation", "later-merge", "wrong-policy"])
def test_only_an_attributed_integration_entry_settles_a_block(tmp_path: Path, change: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    assert _decide(repo) == 0
    candidate = head_fn(repo)
    doc = {"version": 1, "entries": _ledger(repo)}
    if change == "unattributed":
        del doc["entries"][0]["decided_by"]
    elif change in ("private", "feature-only"):
        path = "roadmap/decisions.local.yaml" if change == "private" else LEDGER
        commit_file(repo, path, yaml.safe_dump(doc), "copy decision")
        doc["entries"] = []
    elif change == "uncommitted":
        (repo / LEDGER).write_text(yaml.safe_dump(doc))
        git(repo, "update-ref", "refs/heads/dev", git(repo, "rev-parse", "dev^"))
        assert [b.model for b in evaluate_gate(repo, NODE, candidate).blocks] == ["opus"]
        return
    elif change == "missing":
        doc["entries"] = []
    elif change in ("missing-observation", "unrelated-observation", "later-merge"):
        observations = {"missing-observation": "f" * 40, "unrelated-observation": candidate, "later-merge": candidate}
        doc["entries"][0]["approval"]["observed_oid"] = observations[change]
    elif change in ("other-source", "wrong-policy", "other-project"):
        replacements = {"other-project": {"project": "f" * 40}, "wrong-policy": {"policy_digest": "0" * 64},
                        "other-source": {"source_ref": "refs/heads/other-branch"}}
        doc["entries"][0] = rebind(doc["entries"][0], **replacements[change])
    _on_dev(repo, LEDGER, "{" if change == "invalid" else yaml.safe_dump(doc))
    if change == "later-merge":
        git(repo, "checkout", "-q", "dev")
        git(repo, "merge", "-q", "--no-ff", "-s", "ours", candidate, "-m", "merge candidate after publication")
        git(repo, "checkout", "-q", "feature/rm-thing")
    assert [b.model for b in evaluate_gate(repo, NODE, candidate).blocks] == ["opus"]


def _git_identity_unset(key: str) -> Callable:
    def setup(repo: Path, monkeypatch) -> None:
        empty = repo.parent / "empty.gitconfig"
        empty.write_text("")
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        git(repo, "config", "--unset", f"user.{key}")
    return setup


def _with_child(repo: Path, _mp) -> None:
    child = {"id": "M1.1.1", "node_key": "22222222-2222-5222-8222-222222222222", "codename": "kid",
             "title": "Kid", "type": "task", "parent_id": "M1.1", "sibling_order": 1, "status": "Not Started",
             "dependencies": []}
    (repo / "roadmap" / "phases" / "M1.json").write_text(json.dumps({"nodes": [NODE, child]}))


def _branch_gone(repo: Path, _mp) -> None:
    reg = repo / "roadmap" / "registry.yaml"
    reg.write_text(reg.read_text().replace("feature/rm-thing", "feature/rm-gone"))


def _changed_contract(repo: Path, _mp) -> None:
    node = {**NODE, "acceptance": list(reversed(NODE["acceptance"]))}
    _on_dev(repo, "roadmap/phases/M1.json", json.dumps({"nodes": [node]}))


def _old_schema(repo: Path, _mp) -> None:
    schema = REPO / "tests/parity/fixtures/rc3_consumer/schemas/decisions.schema.json"
    _on_dev(repo, "schemas/decisions.schema.json", schema.read_text())


def _role(value: str) -> Callable:
    return lambda _repo, mp: mp.setenv(ROLE_ENV, value)


NONE = lambda _repo, _mp: None  # noqa: E731
REFUSED = {   # setup, operator-decision arguments
    "worker": (lambda _repo, mp: mp.setenv("SPECY_ROAD_WORKER_ID", "w-01"), {}),
    "role_executor": (_role("executor"), {}),
    "role_reviewer": (_role("reviewer"), {}),
    "role_rca": (_role("rca"), {}),
    "role_unknown": (_role("planner"), {}),
    "role_empty": (_role(""), {}),
    "role_whitespace": (_role("  "), {}),
    "role_uppercase": (_role("COORDINATOR"), {}),
    "role_padded": (_role(" coordinator "), {}),
    "user_name_unset": (_git_identity_unset("name"), {}),
    "user_email_unset": (_git_identity_unset("email"), {}),
    "empty_quote": (NONE, {"quote": "  "}),
    "no_quote_or_rule": (NONE, {"quote": None}),
    "empty_session": (NONE, {"extra": ("--session", " ")}),
    "evidence_without_rule": (NONE, {"extra": ("--limit", "x")}),
    "rule_and_quote": (NONE, {"extra": ("--rule", "R1")}),
    "rule_with_approve": (NONE, {"quote": None, "extra": ("--rule", "R1")}),
    "node_with_children": (_with_child, {}),
    "contract_problem": (_changed_contract, {}),
    "commit_does_not_resolve": (_branch_gone, {}),
    "schema_copied_before_decided_by": (_old_schema, {}),
}


@pytest.mark.slow
@pytest.mark.parametrize("case", sorted(REFUSED))
def test_refusals_write_nothing(tmp_path: Path, monkeypatch, capsys, case: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    setup, kw = REFUSED[case]
    setup(repo, monkeypatch)
    before = sorted(p.name for p in reviews_dir(repo, "M1.1").iterdir())
    assert _decide(repo, *kw.get("extra", ()), quote=kw.get("quote", "approved")) == 1
    if case == "contract_problem":
        assert case in capsys.readouterr().err
        assert not git(repo, "ls-tree", "dev", "--", str(LEDGER))
    assert not (repo / LEDGER).exists()
    assert sorted(p.name for p in reviews_dir(repo, "M1.1").iterdir()) == before


# --- The coordinator form (--rule) ---

def _evidence(repo: Path, kind: str, model: str) -> str:
    p = repo / "evidence" / f"{kind}-{model}.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text(f"{kind} by {model}\n")
    return f"{model}={p}"


def _add_rule(repo: Path, *extra: str) -> None:
    assert _cli(decisions_cli, "decisions", "add", "--kind", "standing-rule", "--summary", "accept with limits "
                "when two RCAs and two alignment reviews agree", "--why", '"accept those as limits" (2026-11-09)',
                *extra, "--repo-root", str(repo)) == 0


def _coordinator_repo(tmp_path: Path) -> Path:
    """opus blocks with two findings, composer handed off, R1 is a standing rule and both sheets say plain."""
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _on_dev(repo, SHEET, PLAIN)
    commit_file(repo, SHEET, PLAIN, "the branch copy says plain too")
    _ready(repo)
    _block(repo, findings=FINDINGS)
    _add_rule(repo)
    return repo


def _coordinate(repo: Path, rule: str = "R1", rcas=("sol", "gem"), aligns=("sonnet", "grok"),
                limits=tuple(LIMITS), canonical=False) -> int:
    args = ["--rule", rule]
    args += [x for m in rcas for x in ("--rca", _evidence(repo, "rca", m))]
    args += [x for m in aligns for x in ("--alignment", _evidence(repo, "alignment", m))]
    args += [x for lim in limits for x in ("--limit", lim)]
    if canonical:
        return cli.run(["decisions", "apply-rule", "M1.1", *args, "--session", "chat-7", "--repo-root", str(repo)])
    return _decide(repo, *args, quote=None, decision="accept-with-limits")


@pytest.mark.slow
@pytest.mark.parametrize("canonical", [False, True])
def test_the_coordinator_form_accepts_with_limits_under_a_standing_rule(tmp_path: Path, capsys, canonical) -> None:
    repo = _coordinator_repo(tmp_path)
    head = head_fn(repo)
    assert _coordinate(repo, canonical=canonical) == 0
    entry = next(e for e in _ledger(repo) if e["kind"] == "decision")
    assert entry["decided_by"] == "coordinator"
    for part in ("under rule R1 by coordinator", f"for commit {head},", block_item("opus", head, FINDINGS),
                 *LIMITS, "sol evidence/rca-sol.md sha256:", "grok evidence/alignment-grok.md sha256:"):
        assert part in entry["answer"]
    code, st, text = _status(repo, capsys)
    assert (code, st["state"]) == (0, "approved")
    assert f"accepted with limits under rule R1 by coordinator, decision {entry['id']}" in text
    assert _blockers(repo) == []
    # A rule settlement bound to a trust-boundary sheet settles nothing, even with matching digests.
    plain_ledger = yaml.safe_dump({"version": 1, "entries": _ledger(repo)})
    trust = PLAIN.replace("plain: a small change.", "trust boundary: the gate.")
    ledger = [rebind(e, tier="trust boundary") if e["kind"] == "decision" else e for e in _ledger(repo)]
    _on_dev(repo, SHEET, trust)
    _on_dev(repo, str(LEDGER), yaml.safe_dump({"version": 1, "entries": ledger}))
    assert _blockers(repo) == ["opus"]
    # Historical standing-rule evidence attributed to the operator contributes no agent family.
    _on_dev(repo, SHEET, PLAIN)
    evidence = entry["approval"]["request"]["items"][0]["material"]["evidence"]
    historical = rebind(entry, evidence=[{**evidence[0], "model": "human"}, *evidence[1:]])
    _on_dev(repo, str(LEDGER), yaml.safe_dump({"version": 1, "entries": [
        historical if e["kind"] == "decision" else e for e in _ledger(repo)]}))
    assert _blockers(repo) == ["opus"]
    # With valid agent evidence restored, withdrawing R1 reinstates the block.
    _on_dev(repo, str(LEDGER), plain_ledger)
    assert _blockers(repo) == []
    assert _cli(decisions_cli, "decisions", "close", "R1", "--answer", "withdrawn", "--repo-root", str(repo)) == 0
    assert _blockers(repo) == ["opus"]



def test_a_standing_rule_is_no_question_nor_preference_and_closes_with_an_answer(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _add_rule(repo, "M1.1")
    for bad in (("--role", "executor"), ("--option", "a|b")):
        assert _cli(decisions_cli, "decisions", "add", "--kind", "standing-rule", "--summary", "s", "--why", "w",
                    *bad, "--repo-root", str(repo)) == 1
    assert _cli(decisions_cli, "decisions", "add", "--kind", "standing-rule", "--summary", "s",
                "--repo-root", str(repo)) == 1   # no --why: it must quote the operator
    capsys.readouterr()
    assert _cli(decisions_cli, "decisions", "list", "--json", "--repo-root", str(repo)) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert _cli(decisions_cli, "decisions", "close", "R1", "--answer", "withdrawn", "--repo-root", str(repo)) == 0
    assert [(e["id"], e["kind"], e["status"]) for e in _ledger(repo)] == [("R1", "standing-rule", "closed")]


def _tier_on_dev(text: str) -> Callable:
    return lambda repo: _on_dev(repo, SHEET, text)


COORDINATOR_REFUSED = {   # setup, _coordinate keyword arguments
    "tier_trust_boundary": (_tier_on_dev(PLAIN.replace("plain: a small change.", "trust boundary: the gate.")), {}),
    "tier_trust_short": (_tier_on_dev(PLAIN.replace("plain:", "trust.")), {}),
    "tier_unclosed_emphasis": (_tier_on_dev(PLAIN.replace("plain:", "**plain:")), {}),
    "tier_unknown": (_tier_on_dev(PLAIN.replace("plain:", "plain-ish:")), {}),
    "no_tier_value": (_tier_on_dev(PLAIN.split("## Tier")[0]), {}),
    "rule_missing": (None, {"rule": "R9"}),
    "rule_expired": (lambda repo: _add_rule(repo, "--expires", "2020-01-01"), {"rule": "R2"}),
    "rule_is_a_preference": (lambda repo: _cli(decisions_cli, "decisions", "add", "--kind", "preference",
                                               "--summary", "use sol", "--repo-root", str(repo)), {"rule": "P1"}),
    "alignment_by_operator": (None, {"aligns": ("human", "grok")}),
    "one_rca": (None, {"rcas": ("sol",)}),
    "two_rcas_of_one_family": (None, {"rcas": ("sol", "astra")}),
    "rca_by_a_party": (None, {"rcas": ("composer", "gem")}),
    "rca_by_the_blocking_reviewer": (None, {"rcas": ("opus", "gem")}),
    "rca_not_on_the_roster": (None, {"rcas": ("nobody", "gem")}),
    "alignment_by_an_analyst": (None, {"aligns": ("sol", "grok")}),
    "alignment_by_the_blocking_reviewer": (None, {"aligns": ("opus", "grok")}),
    "two_alignments_of_one_family": (None, {"aligns": ("sonnet", "haiku")}),
    "finding_without_a_limit": (None, {"limits": (LIMITS[0],)}),
    "finding_in_two_limits": (None, {"limits": (*LIMITS, "A1 regressed, again")}),
    "no_counted_block": (lambda repo: (reviews_dir(repo, "M1.1") / "REVIEW-opus.md").unlink(), {}),
}


@pytest.mark.slow
@pytest.mark.parametrize("case", sorted(COORDINATOR_REFUSED))
def test_the_coordinator_form_refuses(tmp_path: Path, case: str) -> None:
    repo = _coordinator_repo(tmp_path)
    setup, kw = COORDINATOR_REFUSED[case]
    if setup:
        setup(repo)
    ledger, before = _ledger(repo), sorted(p.name for p in reviews_dir(repo, "M1.1").iterdir())
    assert _coordinate(repo, **kw) == 1
    assert _ledger(repo) == ledger
    assert sorted(p.name for p in reviews_dir(repo, "M1.1").iterdir()) == before


@pytest.mark.slow
@pytest.mark.parametrize("raw", ["sol", "sol=missing.md", "OUTSIDE"])
def test_cited_evidence_must_be_a_project_file(tmp_path: Path, raw: str) -> None:
    repo = _coordinator_repo(tmp_path)
    outside = tmp_path / "outside.md"
    outside.write_text("x\n")
    args = ["--rule", "R1", "--rca", raw.replace("OUTSIDE", f"sol={outside}"), "--rca", _evidence(repo, "rca", "gem")]
    args += [x for m in ("sonnet", "grok") for x in ("--alignment", _evidence(repo, "alignment", m))]
    args += [x for lim in LIMITS for x in ("--limit", lim)]
    assert _decide(repo, *args, quote=None, decision="accept-with-limits") == 1
    assert not any(e["kind"] == "decision" for e in _ledger(repo))


# --- What the decision does not settle ---

def _pin_then_change_policy(repo: Path) -> None:
    git(repo, "checkout", "-q", "dev")
    git(repo, "commit", "-q", "--allow-empty", "-m", pinned_message(repo, SUBJECT))
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "rebase", "-q", "dev")


OTHER_FAILURES = {   # roster, before the block, after the decision, the problem still named, whether opus blocks
    "policy_pin": (ROSTER, _pin_then_change_policy,
                   lambda repo: _on_dev(repo, "roadmap/orchestration.yaml", ROSTER.replace(
                       "policy:", "  - {id: llama, family: meta, roles: [reviewer]}\npolicy:")),
                   "review policy changed on", True),
    "strong_review": (ROSTER.replace("policy: {reviewers_required: 1}", "policy:\n  reviewers_required: 1\n"
                                     "  strong_review:\n    - {zones: [src], require_one_of: [sonnet]}"),
                      None, None, "strong_review[0]", True),
    "signed_reviews_shortfall": (ROSTER.replace("{reviewers_required: 1}",
                                                "{reviewers_required: 1, signed_reviews: true}"),
                                 None, None, "need 1 reviews at this commit, have 0", False),
}


@pytest.mark.slow
@pytest.mark.parametrize("case", sorted(OTHER_FAILURES))
def test_other_gate_failures_still_fail(tmp_path: Path, monkeypatch, capsys, case: str) -> None:
    roster, before, after, named, block = OTHER_FAILURES[case]
    repo = make_review_repo(tmp_path, orchestration=roster)
    if before:
        before(repo)
    if block:
        _block(repo)
    assert _decide(repo) == 0
    if after:
        after(repo)
    code, st, _text = _status(repo, capsys)
    assert code == 1 and st["state"] != "approved"
    assert _blockers(repo) == (["opus"] if case == "policy_pin" else [])
    assert any(named in p for p in st["problems"]), st["problems"]
    if case == "policy_pin":
        monkeypatch.setattr("sys.stdin.isatty", lambda: True)
        monkeypatch.setattr("builtins.input", lambda prompt: "accept")
        assert _cli(review_cli, "review", "accept-policy", "M1.1", "--repo-root", str(repo)) == 0
        capsys.readouterr()
        _cli(review_cli, "review", "status", "M1.1", "--json", "--repo-root", str(repo))
        status = json.loads(capsys.readouterr().out)["nodes"][0]
        assert not status["operator_decisions"] and _blockers(repo) == ["opus"]
        assert not any(named in problem for problem in status["problems"])


@pytest.mark.slow
def test_mark_implementation_reviewed_stamps_the_registry(tmp_path: Path) -> None:
    """The coordinator records on the integration branch; the leaf branch's gate reads the committed entry."""
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    _block(repo)
    git(repo, "checkout", "-q", "dev")
    assert _decide(repo) == 0
    git(repo, "checkout", "-q", "feature/rm-thing")
    assert not (repo / LEDGER).exists()
    mark_implementation_reviewed.main(["--yes", "--allow-missing-summary", "--repo-root", str(repo)])
    entry = yaml.safe_load((repo / "roadmap" / "registry.yaml").read_text())["entries"][0]
    assert entry["implementation_review"] == "approved"


# --- M22.67: a person at a terminal approves over the block in one mark-implementation-reviewed run ---

class Layout:
    """``top``: the coordinator's checkout; ``run``: the project root the command runs in; ``prefix``: the project's
    place under the git root; ``bare``: the origin, or ``None``."""

    def __init__(self, top: Path, run: Path, prefix: str, bare: Path | None) -> None:
        self.top, self.run, self.prefix, self.bare = top, run, prefix, bare

    def tip(self) -> str:
        return git(self.top, "rev-parse", "dev")

    def snapshot(self) -> tuple:
        """What "nothing recorded" keeps unchanged: the integration tips, the marker directory, the leaf registry."""
        d = reviews_dir(self.run, "M1.1")
        return (self.tip(), self.bare and git(self.bare, "rev-parse", "dev"),
                sorted(p.name for p in d.glob("OPERATOR-*")), (self.run / "roadmap" / "registry.yaml").read_bytes(),
                (self.run / LEDGER).read_bytes() if (self.run / LEDGER).exists() else None)


def _layout(tmp_path: Path, monkeypatch, shape: str, remote: bool, roster: str = ROSTER) -> Layout:
    """The review gate stays on in every layout (``delegate_layout`` turns it off)."""
    if shape == "root":
        top = make_review_repo(tmp_path, orchestration=roster)
        prefix = ""
    else:
        from tests.support.review import make_layout_finish_repo
        top, _project = make_layout_finish_repo(tmp_path, "nested")
        prefix = "sr/"
        _on_dev(top, f"{prefix}roadmap/orchestration.yaml", roster)
        git(top, "merge", "-q", "--no-edit", "dev")
    if not remote:
        return Layout(top, top / prefix, prefix, None)
    from tests.helpers import REPO
    monkeypatch.setenv("PYTHONPATH", str(REPO))   # finish runs validate/export/digest as subprocesses
    git(top, "checkout", "-q", "dev")
    commit_file(top, f"{prefix}roadmap/git-workflow.yaml", "version: 1\nintegration_branch: dev\nremote: origin\n"
                "on_complete: merge\nrequire_implementation_review_before_finish: true\n", "merge mode")
    commit_file(top, f"{prefix}.gitignore", "work/reviews/\n.specyrd/cache/\n", "as init project scaffolds")
    git(top, "checkout", "-q", "feature/rm-thing")
    git(top, "merge", "-q", "--no-edit", "dev")
    git(top, "checkout", "-q", "dev")
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(top), str(bare))
    git(top, "remote", "add", "origin", str(bare))
    git(top, "fetch", "-q", "origin")
    git(top, "remote", "set-head", "origin", "dev")
    leaf = tmp_path / "leaf"
    git(top, "worktree", "add", "-q", str(leaf), "feature/rm-thing")
    return Layout(top, leaf / prefix, prefix, bare)


def _terminal(monkeypatch, capsys, *answers: str) -> list[str]:
    """A TTY answering ``answers`` in turn; returns the stdout printed before each prompt was read."""
    seen: list[str] = []
    it = iter(answers)

    def answer(_prompt: str = "") -> str:
        seen.append(capsys.readouterr().out)
        capsys.readouterr()
        return next(it)

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    return seen


def _mark(run: Path, *args: str) -> int:
    with pytest.raises(SystemExit) as e:
        mark_implementation_reviewed.main([*args, "--allow-missing-summary", "--repo-root", str(run)])
        raise SystemExit(0)
    return e.value.code or 0


def _blocked(lay: Layout, *extra: str) -> None:
    _block(lay.run, extra=extra)
    assert _blockers(lay.run) == ["opus"]   # the named block counts


def _assert_decision_landed(lay: Layout, before: str, out: str) -> dict:
    """``dev`` has one new commit changing only the project's ledger, naming the decision; the marker names it."""
    tip = lay.tip()
    assert git(lay.top, "rev-list", "--count", f"{before}..{tip}") == "1"
    assert git(lay.top, "show", "--name-only", "--format=", tip).splitlines() == [f"{lay.prefix}roadmap/decisions.yaml"]
    assert tip in out
    (entry,) = yaml.safe_load(git(lay.top, "show", f"{tip}:{lay.prefix}roadmap/decisions.yaml"))["entries"]
    head = git(lay.run, "rev-parse", "feature/rm-thing^")   # the registry commit follows the commit under review
    for part in (f"for commit {head},", block_item("opus", head, {"correctness": ["A1 regressed"]}),
                 '"false alarm, ship it"', "T <t@e.com>"):
        assert part in entry["answer"]
    assert (entry["status"], entry["decided_by"]) == ("closed", "operator")
    assert entry["approval"]["effect"]["candidate"] == head
    assert not list(reviews_dir(lay.run, "M1.1").glob("OPERATOR-*.yaml"))
    reg = yaml.safe_load((lay.run / "roadmap" / "registry.yaml").read_text())["entries"][0]
    assert reg["implementation_review"] == "approved"
    assert git(lay.run, "log", "--format=%H", f"{before}..feature/rm-thing", "--",
               f":(top){lay.prefix}roadmap/decisions.yaml") == ""   # no ledger commit on the leaf branch
    return entry


@pytest.mark.slow
@pytest.mark.parametrize("shape", ["root", "sr"])
def test_a_person_approves_over_the_block_with_no_remote(tmp_path: Path, monkeypatch, capsys, shape) -> None:
    lay = _layout(tmp_path, monkeypatch, shape, remote=False)
    _blocked(lay)
    before = lay.tip()
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 0
    assert "A1 regressed" in seen[0] and "--expect" in seen[0]
    entry = _assert_decision_landed(lay, before, "".join(seen) + capsys.readouterr().out)
    assert not (lay.top / LEDGER).exists() or not lay.prefix   # no stray ledger at the git root of an sr/ project
    code, st, text = _status(lay.run, capsys)
    assert (code, st["state"]) == (0, "approved") and f"accepted by operator decision {entry['id']}" in text


@pytest.mark.parametrize("agent", [
    {ROLE_ENV: "coordinator"}, {ROLE_ENV: "reviewer"}, {"SPECY_ROAD_WORKER_ID": "w-9999"},
    {"CLAUDECODE": "1"}, {"CLAUDECODE": "1", "CURSOR_AGENT": "1"},
], ids=["coordinator", "reviewer", "unreadable_worker", "one_marker", "two_markers"])
def test_an_agent_at_a_terminal_is_offered_no_approval_over_the_block(tmp_path: Path, monkeypatch, capsys,
                                                                       agent) -> None:
    """A3: a terminal is not a person's when a role, a worker id or any harness marker is set."""
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    _blocked(lay)
    before = lay.tip()
    for var, value in agent.items():
        monkeypatch.setenv(var, value)
    seen = _terminal(monkeypatch, capsys)   # no answers: nothing may be asked
    assert _mark(lay.run) == 1
    assert seen == [] and "is a person's own" in capsys.readouterr().err
    assert lay.tip() == before and not list(reviews_dir(lay.run, "M1.1").glob("OPERATOR-*.yaml"))
    reg = yaml.safe_load((lay.run / "roadmap" / "registry.yaml").read_text())["entries"][0]
    assert reg.get("implementation_review") != "approved"


@pytest.mark.slow
@pytest.mark.parametrize("shape", ["root", "sr"])
def test_a_person_approves_over_the_block_and_the_decision_is_pushed(tmp_path: Path, monkeypatch, capsys,
                                                                    shape) -> None:
    from specy_road.bundled_scripts import finish_task

    lay = _layout(tmp_path, monkeypatch, shape, remote=True)
    _blocked(lay)
    before, coordinator = lay.tip(), (git(lay.top, "rev-parse", "HEAD"), git(lay.top, "status", "--porcelain"))
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 0
    out = "".join(seen) + capsys.readouterr().out
    pushed = git(lay.bare, "rev-parse", "dev")
    assert git(lay.top, "rev-parse", "refs/remotes/origin/dev") == pushed and pushed in out
    assert git(lay.bare, "show", "--name-only", "--format=", pushed).splitlines() == [
        f"{lay.prefix}roadmap/decisions.yaml"]
    assert (git(lay.top, "rev-parse", "HEAD"), git(lay.top, "status", "--porcelain")) == coordinator
    assert git(lay.top, "rev-parse", "dev") == before   # the coordinator's dev is behind and pulls it later
    code, st, text = _status(lay.run, capsys)
    assert (code, st["state"]) == (0, "approved") and "accepted by operator decision" in st["policy"]
    reg = yaml.safe_load((lay.run / "roadmap" / "registry.yaml").read_text())["entries"][0]
    assert reg["implementation_review"] == "approved"
    with pytest.raises(SystemExit) as e:
        finish_task.main(["--repo-root", str(lay.run)])
        raise SystemExit(0)
    captured = capsys.readouterr()
    assert (e.value.code or 0) == 0, captured.err
    assert "[ok] this checkout is still on feature/rm-thing (landed into dev)" in captured.out


@pytest.mark.slow
def test_a_clean_holder_of_the_integration_branch_follows_the_decision(tmp_path: Path, monkeypatch, capsys) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    holder = tmp_path / "holder"
    git(lay.top, "worktree", "add", "-q", str(holder), "dev")
    _blocked(lay)
    before = lay.tip()
    _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 0
    assert git(lay.top, "rev-list", "--count", f"{before}..dev") == "1"
    assert "decided_by: operator" in (holder / LEDGER).read_text()
    assert git(holder, "status", "--porcelain") == ""


def _dirty_holder(lay: Layout, tmp_path: Path, _mp) -> str:
    holder = tmp_path / "holder"
    git(lay.top, "worktree", "add", "-q", str(holder), "dev")
    (holder / "roadmap" / "git-workflow.yaml").write_text("dirty\n")
    return "holder"


def _unclean_leaf(lay: Layout, _tmp: Path, _mp) -> str:
    (lay.run / "src" / "a.py").write_text("changed\n")
    return "working tree is not clean"


def _no_email(lay: Layout, _tmp: Path, mp) -> str:
    _git_identity_unset("email")(lay.run, mp)
    return "git identity"


def _pin(lay: Layout, _tmp: Path, _mp) -> str:
    OTHER_FAILURES["policy_pin"][2](lay.run)
    return "review policy changed on"


WITHHELD = {   # setup before the block (returns the text the refusal names), roster, layout before the block
    "holder_dirty": (_dirty_holder, ROSTER, None),
    "unclean_tree": (_unclean_leaf, ROSTER, None),
    "identity": (_no_email, ROSTER, None),
    "policy_pin": (_pin, ROSTER, lambda lay: _pin_then_change_policy(lay.run)),
    "strong_review": (lambda *_a: "strong_review[0]", STRONG, None),
}


@pytest.mark.slow
@pytest.mark.parametrize("case", sorted(WITHHELD))
def test_the_approval_over_the_block_is_withheld_and_nothing_recorded(tmp_path: Path, monkeypatch, capsys,
                                                                      case: str) -> None:
    setup, roster, early = WITHHELD[case]
    lay = _layout(tmp_path, monkeypatch, "root", remote=False, roster=roster)
    if early:
        early(lay)
    _blocked(lay)
    named = setup(lay, tmp_path, monkeypatch)
    before = lay.snapshot()
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    captured = capsys.readouterr()
    assert seen == [] and "--expect" not in captured.out
    assert named in captured.err and lay.snapshot() == before


@pytest.mark.slow
def test_a_signed_review_shortfall_withholds_the_approval(tmp_path: Path, monkeypatch, capsys) -> None:
    if shutil.which("ssh-keygen") is None:
        pytest.skip("needs OpenSSH ssh-keygen")
    import subprocess
    key = tmp_path / "opus_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "opus", "-f", str(key)], check=True)
    pub = (tmp_path / "opus_key.pub").read_text().strip()
    roster = ROSTER.replace("{id: opus, family: anthropic, roles: [reviewer]}",
                            f'{{id: opus, family: anthropic, roles: [reviewer], public_key: "{pub}"}}').replace(
        "{reviewers_required: 1}", "{reviewers_required: 1, signed_reviews: true}")
    lay = _layout(tmp_path, monkeypatch, "root", remote=False, roster=roster)
    _blocked(lay, "--sign-key", str(key))
    before = lay.snapshot()
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    assert seen == [] and "need 1 reviews at this commit, have 0" in capsys.readouterr().err
    assert lay.snapshot() == before


@pytest.mark.slow
@pytest.mark.parametrize("value", ["executor", "reviewer", "rca", "", " coordinator", "Coordinator"])
def test_an_agent_role_never_approves_over_the_block(tmp_path: Path, monkeypatch, capsys, value: str) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    _blocked(lay)
    monkeypatch.setenv(ROLE_ENV, value)
    before = lay.snapshot()
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    assert seen == [] and f"{ROLE_ENV} is {value!r}" in capsys.readouterr().err and lay.snapshot() == before


@pytest.mark.slow
@pytest.mark.parametrize("answers", [("",), ("q",)], ids=["empty_reason", "quit"])
def test_no_reason_records_nothing(tmp_path: Path, monkeypatch, capsys, answers) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    _blocked(lay)
    before = lay.snapshot()
    _terminal(monkeypatch, capsys, *answers)
    assert _mark(lay.run) == 0 and lay.snapshot() == before


@pytest.mark.slow
@pytest.mark.parametrize("yes", [True, False], ids=["yes", "not_a_tty"])
def test_not_interactive_never_approves_over_the_block(tmp_path: Path, monkeypatch, capsys, yes: bool) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    _blocked(lay)
    before = lay.snapshot()
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert _mark(lay.run, *(["--yes"] if yes else [])) == 1
    err = capsys.readouterr().err
    assert "the review gate is not met" in err and "approve-implementation in the feature/rm-thing checkout" in err
    assert "specy-road review status M1.1" in err
    assert '--expect "$DIGEST" --quote "$QUOTE" --session "$LOCATOR"' in err
    assert lay.snapshot() == before


@pytest.mark.slow
def test_a_policy_change_pushed_meanwhile_withholds_the_approval(tmp_path: Path, monkeypatch, capsys) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=True)
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", "-b", "dev", str(lay.bare), str(other))
    git(other, "config", "user.email", "o@e.com")
    git(other, "config", "user.name", "O")
    commit_file(other, "roadmap/orchestration.yaml", STRONG, "strong review")
    git(other, "push", "-q", "origin", "dev")
    _blocked(lay)   # the caller has not fetched: its gate still reads the old policy
    before = lay.snapshot()
    pushed = git(lay.bare, "rev-parse", "dev")
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    assert seen == [] and "strong_review[0]" in capsys.readouterr().err
    assert git(lay.bare, "rev-parse", "dev") == pushed and lay.snapshot()[2:] == before[2:]


@pytest.mark.slow
@pytest.mark.parametrize("changed", ["candidate", "contract", "new-finding", "pause", "unrelated"])
def test_terminal_decision_rechecks_the_offer_after_input(tmp_path: Path, monkeypatch, changed) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    _blocked(lay)
    integration_tree = tmp_path / "integration"
    git(lay.top, "worktree", "add", "-q", str(integration_tree), "dev")

    def answer(prompt: str) -> str:
        if changed == "candidate":
            commit_file(lay.run, "src/b.py", "changed = True\n", "advance the claimed branch")
        elif changed == "new-finding":
            from specy_road.review_lock import review_run_lock
            with review_run_lock(reviews_dir(lay.run, "M1.1")):
                path = reviews_dir(lay.run, "M1.1") / "REVIEW-opus.md"
                path.write_text(path.read_text().replace("A1 regressed", "a new finding"))
        elif changed == "pause":
            orch = "roadmap/orchestration.yaml"
            text = (integration_tree / orch).read_text().replace("id: sonnet,", "id: sonnet, available: false,")
            commit_file(integration_tree, orch, text, "pause a prospective reviewer")
        elif changed == "contract":
            chunk = "roadmap/phases/M1.json"
            graph = json.loads((integration_tree / chunk).read_text())
            graph["nodes"][0]["acceptance"][0] = "A different acceptance criterion"
            commit_file(integration_tree, chunk, json.dumps(graph), "revise the contract")
        else:
            commit_file(integration_tree, "news.txt", "unrelated\n", "advance integration")
        return "accept the offered change"

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", answer)
    if changed == "unrelated":
        assert _mark(lay.run) == 0
        assert yaml.safe_load((integration_tree / LEDGER).read_text())["entries"][0]["approval"]
    else:
        assert _mark(lay.run) == 1
        assert not (integration_tree / LEDGER).exists()
        reg = yaml.safe_load((lay.run / "roadmap/registry.yaml").read_text())
        assert reg["entries"][0]["implementation_review"] != "approved"


@pytest.mark.slow
def test_a_refused_push_records_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=True)
    hook = lay.bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho protected >&2\nexit 1\n")
    hook.chmod(0o755)
    _blocked(lay)
    before = lay.snapshot()
    _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    err = capsys.readouterr().err
    assert "git push origin" in err and "review status M1.1" in err and lay.snapshot() == before


@pytest.mark.slow
def test_a_refused_registry_commit_keeps_the_decision_and_says_how_to_finish(tmp_path: Path, monkeypatch,
                                                                            capsys) -> None:
    lay = _layout(tmp_path, monkeypatch, "root", remote=False)
    hook = Path(git(lay.top, "rev-parse", "--git-common-dir"))
    hook = (hook if hook.is_absolute() else lay.top / hook) / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\ngit diff --cached --name-only | grep -q registry.yaml && exit 1\nexit 0\n")
    hook.chmod(0o755)
    _blocked(lay)
    before, head = lay.tip(), git(lay.run, "rev-parse", "HEAD")
    _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(lay.run) == 1
    err = capsys.readouterr().err
    assert git(lay.top, "rev-list", "--count", f"{before}..dev") == "1"
    assert _ledger(lay.run)[0]["approval"]["effect"]["candidate"] == head
    assert git(lay.run, "rev-parse", "HEAD") == head
    reg = yaml.safe_load((lay.run / "roadmap" / "registry.yaml").read_text())["entries"][0]
    assert reg["implementation_review"] == "approved"
    assert "operator decision is recorded" in err and "registry commit failed" in err
    assert "restore roadmap/registry.yaml" in err and "finish-this-task --delegated-mark-for-closure" in err


def test_a_milestone_full_review_block_is_unchanged(tmp_path: Path, monkeypatch, capsys) -> None:
    from tests.support.milestone import make_milestone_repo

    root = make_milestone_repo(tmp_path, orchestration=ROSTER)
    d = reviews_dir(root, "M2")
    d.mkdir(parents=True, exist_ok=True)
    data = yaml.safe_load(review_text(git(root, "rev-parse", "dev"), model="opus", verdict="block").split("---\n")[1])
    data.update(node_id="M2", acceptance={}, findings={**data["findings"], "correctness": ["A1 regressed"]})
    body = "---\n" + yaml.safe_dump(data, sort_keys=False) + "---\n# opus notes\n"
    (d / "REVIEW-opus.md").write_text(body)
    seen = _terminal(monkeypatch, capsys, "accept false alarm, ship it")
    assert _mark(root, "M2") == 1
    captured = capsys.readouterr()
    assert seen == [] and "opus blocks this commit" in captured.out
    assert "review operator-decision" not in captured.err and "--expect" not in captured.out


@pytest.mark.parametrize("ids", [("M1.1",), ("M1.1", "M1.2")])
@pytest.mark.parametrize("quoted", [False, True])
def test_personal_limits_preserve_the_displayed_selection(tmp_path, capsys, monkeypatch, ids, quoted):
    from tests.support.extracted.grind_status import branch_with, claim, commit, make_repo, node

    repo = make_repo(tmp_path, [node(i, status="In Progress") for i in ids], entries=tuple(map(claim, ids)))
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.com")
    shutil.copytree(REPO / "specy_road/templates/project/schemas", repo / "schemas")
    commit_file(repo, "roadmap/orchestration.yaml", ROSTER, "policy")
    commit(repo, "schemas")
    for leaf in ids:
        branch_with(repo, claim(leaf)["codename"], path=f"src/{leaf}.py")
    root = ["--repo-root", str(repo)]
    before = head_fn(repo)
    cli.run(["review", "status", *ids, "--decision", "accept-with-limits", "--json", *root])
    card, = json.loads(capsys.readouterr().out)["groups"]
    assert not card.get("argv") and card["request_digest"] in " ".join(card["lines"])
    binding = ["--expect", card["request_digest"], *root]
    words = "Accept this limit"
    quote = ["--quote", words, "--session", "turn 7"] if quoted else []
    monkeypatch.setattr("sys.stdin.isatty", lambda: not quoted)
    monkeypatch.setattr("builtins.input", lambda _: "accept " + words)
    legacy = ["review", "operator-decision", *ids, "--decision", "accept-with-limits", *binding, *quote]
    result = cli.run(["approve-implementation", *ids, "--with-limits", *binding, *quote])
    if not quoted or len(ids) > 1:
        assert result == 2 and "review status" in capsys.readouterr().err and head_fn(repo) == before
    else:
        assert result == 0
    assert cli.run(legacy) == 0 and git(repo, "rev-parse", "dev^") == before
    assert {entry["node"] for entry in _ledger(repo)} == set(ids)
    assert all(entry["approval"]["quote"] == words for entry in _ledger(repo))
    assert cli.run(legacy) == 0 and git(repo, "rev-parse", "dev^") == before
