"""F-012: --on-complete merge actually merges, errors clearly when it can't."""

from __future__ import annotations

import json
import os
import re
import subprocess
import shutil
import shlex

import yaml
from pathlib import Path

from specy_road.orchestration.records.decisions import (
    DECISIONS_REL, bundled_schema_path, read_decisions, write_decisions,
)
from specy_road.review_override import only_planning_or_review_bookkeeping_since
from specy_road.finish_land_integration import (
    integration_branch_present,
    land_merge_feature_into_integration,
    print_merge_push_notice,
)
from tests.helpers import REPO
from tests.support.review import NODE, commit_file, make_review_repo, git
from tests.support.same.commit_553cf5f7a1bf import commit
from tests.support.same.git_df16ee62bf81 import git as git_cmd
from tests.support.extracted.finish_merge_mode import bootstrap, merge_mode_finish_repo
import pytest
from tests.support.cli import run_cli

BR = "feature/rm-x"








def test_land_merge_succeeds_when_integration_branch_is_master(tmp_path: Path) -> None:
    repo, _bare = bootstrap(tmp_path)
    ok, err = land_merge_feature_into_integration(
        repo,
        remote="origin",
        integration_branch="master",
        feature_branch="feature/rm-x",
    )
    assert ok, err


def test_land_merge_returns_clear_error_when_integration_branch_missing(
    tmp_path: Path,
) -> None:
    """F-012: misconfigured integration_branch should fail loudly, not silently fall through."""
    repo, _bare = bootstrap(tmp_path)
    # Real branch is master; misconfigure as 'main' which doesn't exist.
    ok, err = land_merge_feature_into_integration(
        repo,
        remote="origin",
        integration_branch="main",
        feature_branch="feature/rm-x",
    )
    assert ok is False
    assert "integration branch 'main' does not exist" in err
    assert "roadmap/git-workflow.yaml" in err


def test_integration_branch_present_finds_local_branch(tmp_path: Path) -> None:
    repo, _bare = bootstrap(tmp_path)
    ok, where = integration_branch_present(repo, "origin", "master")
    assert ok
    assert where == "refs/heads/master"
    ok2, _ = integration_branch_present(repo, "origin", "main")
    assert ok2 is False




def _finish_cli(repo: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO)
    return run_cli(["finish-this-task", "--repo-root", str(repo), *extra], cwd=repo, env=env)


def _push_disclosure(out: str, feature_branch: str) -> tuple[int, int]:
    quoted = re.escape(repr(feature_branch))
    m = re.search(
        rf"The push will carry (\d+) commits? \((\d+) not from {quoted}\)",
        out,
    )
    assert m is not None, out
    return int(m.group(1)), int(m.group(2))


def test_merge_push_disclosure_counts_when_local_integration_branch_is_absent(
    tmp_path: Path, capsys,
) -> None:
    """A1: still disclose when ``refs/heads/<integration>`` is missing (tracking ref after fetch)."""
    repo, _bare = bootstrap(tmp_path)
    git_cmd(repo, "checkout", "-q", "master")
    git_cmd(repo, "update-ref", "-d", "refs/heads/master")
    git_cmd(repo, "update-ref", "-d", "refs/remotes/origin/master")
    print_merge_push_notice(
        repo, remote="origin", integration_branch="master", feature_branch=BR,
    )
    total, not_from = _push_disclosure(capsys.readouterr().out, BR)
    assert (total, not_from) == (2, 0)


def test_merge_push_disclosure_counts_when_tracking_ref_is_absent(
    tmp_path: Path, capsys,
) -> None:
    """A1: still disclose when ``refs/remotes/<remote>/<integration>`` is absent."""
    repo, _bare = bootstrap(tmp_path)
    git_cmd(repo, "checkout", "-q", "master")
    git_cmd(repo, "commit", "--allow-empty", "-qm", "only local integration")
    git_cmd(repo, "remote", "remove", "origin")
    git_cmd(repo, "update-ref", "-d", "refs/remotes/origin/master")
    print_merge_push_notice(
        repo, remote="origin", integration_branch="master", feature_branch=BR,
    )
    total, not_from = _push_disclosure(capsys.readouterr().out, BR)
    assert (total, not_from) == (4, 1)


@pytest.mark.slow
def test_finish_merge_prints_push_disclosure_for_unrelated_dev_commit(
    tmp_path: Path, monkeypatch,
) -> None:
    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "dev")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "--allow-empty", "-qm", "unrelated on dev")
    git(repo, "update-ref", "refs/remotes/origin/dev", base)
    git(repo, "checkout", "-q", "feature/rm-thing")
    before = git(bare, "rev-parse", "dev")
    result = _finish_cli(repo)
    assert result.returncode == 0, result.stderr
    total, not_from = _push_disclosure(result.stdout, "feature/rm-thing")
    added = int(git(bare, "rev-list", "--count", f"{before}..dev"))
    assert total == added
    assert not_from == 1
    assert "[ok] merged feature/rm-thing into dev and pushed to origin" in result.stdout
    assert result.stdout.rstrip().endswith(
        "[ok] this checkout is still on feature/rm-thing (landed into dev); next: git switch dev"
    )


@pytest.mark.slow
def test_finish_merge_omits_the_branch_line_when_the_branch_is_deleted(
    tmp_path: Path, monkeypatch,
) -> None:
    """``--delete-branch`` leaves the checkout on the integration branch, so the line is absent."""
    repo, _bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    result = _finish_cli(repo, "--delete-branch")
    assert result.returncode == 0, result.stderr + result.stdout
    assert "this checkout is still on" not in result.stdout



# Worker hand-off, reconcile reporting, sync/list messages, and the merge finish notice.

def test_finish_help_and_merge_notice(tmp_path: Path, capsys) -> None:
    result = run_cli(["finish-this-task", "--help"])
    result.check_returncode()
    help_text = result.stdout
    assert "merge lands on the integration branch and pushes it" in help_text
    assert "--push only pushes the feature branch" in help_text
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "commit", "--allow-empty", "-qm", "extra on dev")
    git(repo, "update-ref", "refs/remotes/origin/dev", base)
    git(repo, "checkout", "-q", "feature/rm-thing")
    print_merge_push_notice(
        repo, remote="origin", integration_branch="dev", feature_branch="feature/rm-thing",
    )
    out = capsys.readouterr().out
    assert "will merge 'feature/rm-thing' into 'dev' and push origin/dev" in out
    assert "The push will carry 4 commits (1 not from 'feature/rm-thing')." in out


_REF_NAMES = ("dev", "lane", "feature/rm-thing")
_REGISTER = "chore(rm-thing): register as in-progress"


def _rev(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", ref)


def _snapshot(repo: Path, bare: Path) -> dict[str, str]:
    shot = {name: _rev(repo, name) for name in _REF_NAMES}
    shot.update({f"origin/{name}": _rev(repo, f"origin/{name}") for name in _REF_NAMES})
    shot.update({f"bare/{name}": _rev(bare, name) for name in _REF_NAMES})
    return shot


def _register_on(repo: Path, branch: str) -> None:
    git(repo, "checkout", "-q", branch)
    git(repo, "commit", "--allow-empty", "-qm", _REGISTER)
    git(repo, "push", "-q", "origin", branch)


def _claim_reachable_from_feature(repo: Path, *, on: str) -> None:
    """Put the registration commit on ``on`` and make the feature tip reach it."""
    if on == "lane":
        git(repo, "checkout", "-q", "-b", "lane", "dev")
        _register_on(repo, "lane")
    else:
        _register_on(repo, "dev")
        git(repo, "branch", "lane", "dev")
        git(repo, "push", "-q", "origin", "lane")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-edit", on)


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["refuse", "land_on_claim", "land_on_configured"])
def test_finish_merge_refuses_a_claim_registered_off_the_integration_branch(
    tmp_path: Path, monkeypatch, mode: str,
) -> None:
    """Merge mode lands a claim only when its registration commit is on the resolved branch."""
    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    on = "dev" if mode == "land_on_configured" else "lane"
    _claim_reachable_from_feature(repo, on=on)
    before = _snapshot(repo, bare)
    if mode == "land_on_claim":
        monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "lane")
    result = _finish_cli(repo)
    after = _snapshot(repo, bare)
    if mode == "refuse":
        assert result.returncode == 1, result.stdout + result.stderr
        assert "dev" in result.stderr
        assert (
            "Re-run with SPECY_ROAD_INTEGRATION_BRANCH set to the branch the "
            "leaf was claimed on, or use --on-complete pr."
        ) in result.stderr
        assert "[ok] bookkeeping committed" not in result.stdout
        assert after == before
        return
    assert result.returncode == 0, result.stderr + result.stdout
    landed = "lane" if mode == "land_on_claim" else "dev"
    stayed = "dev" if mode == "land_on_claim" else "lane"
    assert after[landed] != before[landed]
    assert after[f"origin/{landed}"] != before[f"origin/{landed}"]
    assert after[f"bare/{landed}"] != before[f"bare/{landed}"]
    assert after[stayed] == before[stayed]
    assert after[f"origin/{stayed}"] == before[f"origin/{stayed}"]
    assert after[f"bare/{stayed}"] == before[f"bare/{stayed}"]
    assert f"merged feature/rm-thing into {landed} and pushed to origin" in result.stdout


@pytest.mark.slow
@pytest.mark.parametrize("history", ["copied-subject", "foreign-row", "replaced-registration", "registry-mode", "active-brief"])
def test_merge_retry_requires_the_original_claim_transition(tmp_path, monkeypatch, history):
    """Current reviews cannot make an unrelated deregistration the finish for this claim."""
    from specy_road.registry_yaml import read_registry, registry_path, write_registry
    from specy_road.roadmap_chunk_utils import load_json_chunk, write_json_chunk
    from tests.support.extracted.review_override import ROSTER
    from tests.support.review import review_text

    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    branch = "feature/rm-thing"
    git(repo, "switch", "dev")
    policy = yaml.safe_load(ROSTER)
    policy["policy"].update(reviewers_required=2, reviewers_distinct_families=True)
    (repo / "roadmap/orchestration.yaml").write_text(yaml.safe_dump(policy))
    workflow = repo / "roadmap/git-workflow.yaml"
    workflow.write_text(workflow.read_text() + "require_implementation_review_before_finish: true\n")
    path = registry_path(repo)
    doc = read_registry(path)
    own = doc["entries"][0]
    other = {**own, "node_id": "M1.2", "codename": "other", "branch": "feature/rm-other"}
    doc["entries"].append(other)
    write_registry(path, doc)
    chunk = repo / "roadmap/phases/M1.json"
    nodes = load_json_chunk(chunk)
    nodes.append({**NODE, "id": "M1.2", "codename": "other", "sibling_order": 2,
                  "node_key": "22222222-2222-5222-8222-222222222222"})
    write_json_chunk(chunk, nodes)
    commit(repo, "configure reviews and claim a sibling")
    _claim_reachable_from_feature(repo, on="dev")
    title = "chore(rm-thing): complete, deregister"

    if history == "copied-subject":
        git(repo, "commit", "--allow-empty", "-qm", title)
    if history == "foreign-row":
        write_registry(path, {**doc, "entries": [own]})
        nodes[1]["status"] = "Complete"
        write_json_chunk(chunk, nodes)
        commit(repo, title)
    nodes[0]["status"] = "Complete"
    write_json_chunk(chunk, nodes)
    write_registry(path, {**doc, "entries": [] if history == "foreign-row" else [other]})
    if history == "registry-mode":
        path.chmod(0o755)
    if history == "active-brief":
        brief = repo / "work/brief-M1.1.md"
        brief.parent.mkdir(exist_ok=True)
        brief.write_text("added during alleged completion\n")
    commit(repo, "later bookkeeping" if history in ("copied-subject", "foreign-row") else title)
    candidate = commit_file(repo, "src/test_thing.py", "assert True\n", "test fix")
    if history == "replaced-registration":
        git(repo, "switch", "dev")
        write_registry(path, {**doc, "entries": [other]})
        commit(repo, "release first claim")
        write_registry(path, doc)
        commit(repo, _REGISTER)
        git(repo, "push", "-q", "origin", "dev")
        git(repo, "switch", branch)
    for model in ("opus", "sol"):
        notes = tmp_path / f"{model}.md"
        notes.write_text(review_text(candidate, model=model))
        result = run_cli(["review", "record", "M1.1", "--ref", branch, "--model", model,
                          "--verdict", "approve", "--file", str(notes), "--repo-root", str(repo)], cwd=repo)
        assert result.returncode == 0, result.stdout + result.stderr
    status = run_cli(["review", "status", "M1.1", "--ref", branch, "--json",
                      "--repo-root", str(repo)], cwd=repo)
    assert status.returncode == 0, status.stderr
    evidence = json.loads(status.stdout)
    assert evidence["nodes"][0]["policy_met"]
    assert evidence["records"]["commit"] == candidate
    before = _snapshot(repo, bare)
    result = _finish_cli(repo)
    assert result.returncode != 0, result.stdout
    assert candidate in result.stderr and "dev" in result.stderr
    assert _snapshot(repo, bare) == before
    assert git(repo, "status", "--porcelain") == ""


def _legacy_question(name: str, summary: str) -> dict:
    return {
        "id": name, "node": "M1.1", "kind": "decision", "summary": summary,
        "why_now": "Needed for implementation", "asked": "2026-11-03", "status": "open",
        "options": [{"label": "Use the public API", "effect": "Reuse its checks"}],
        "recommendation": "Use the public API", "recommendation_reason": "Shared semantics",
        "default_if_unanswered": "Wait",
    }


@pytest.mark.parametrize("interruption", [
    "refused-commit", "changed-destination", "mixed-cleanup", "mapping-removed",
])
def test_recover_question_after_publication_then_finish(
    tmp_path: Path, monkeypatch, interruption: str,
) -> None:
    """An interrupted cleanup reuses the remote receipt; finish merges the corrected branch."""
    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    q = _legacy_question("D1", "Which endpoint should the leaf use?")
    write_decisions(repo / DECISIONS_REL, {"version": 1, "entries": [q]})
    implementation = repo / "src" / "endpoint.txt"
    implementation.write_text("Use the new endpoint once selected\n")
    commit(repo, "implement the endpoint and ask a question")
    tip = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "dev")
    shutil.copy(bundled_schema_path(), repo / "schemas" / "decisions.schema.json")
    occupied = [_legacy_question("D1", "First concurrent question"),
                _legacy_question("D2", "Second concurrent question")]
    write_decisions(repo / DECISIONS_REL, {"version": 1, "entries": occupied})
    commit(repo, "integration questions")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    hook = repo / ".git" / "hooks" / "pre-commit"
    pre_publish = git(bare, "rev-parse", "dev")
    if interruption == "changed-destination":
        destination = shlex.quote(str(bare))
        action = (
            f"git --git-dir={destination} update-ref refs/migration-saved refs/heads/dev\n"
            f"git --git-dir={destination} update-ref refs/heads/dev {pre_publish}\n"
        )
    elif interruption == "mixed-cleanup":
        action = "echo unrelated > extra.txt\ngit add extra.txt\n"
    else:
        action = "exit 1\n"
    hook.write_text("#!/bin/sh\ntest -n \"$(git diff --cached --diff-filter=D --name-only)\" "
                    "|| exit 0\n" + action)
    hook.chmod(0o755)
    initial = _finish_cli(repo, "--migrate-open-questions")
    assert initial.returncode and "cleanup pending" in initial.stderr
    assert git(repo, "rev-parse", "HEAD") == tip
    assert read_decisions(repo / DECISIONS_REL)["entries"] == [q]
    if interruption == "changed-destination":
        assert git(bare, "rev-parse", "dev") == pre_publish
        git(bare, "update-ref", "refs/heads/dev", "refs/migration-saved")
    receipt = git(bare, "rev-parse", "dev")
    hook.unlink()
    if interruption == "mapping-removed":
        other = tmp_path / "publisher"
        git(tmp_path, "clone", "-q", "-b", "dev", str(bare), str(other))
        git(other, "config", "user.name", "Publisher")
        git(other, "config", "user.email", git(repo, "config", "user.email"))
        write_decisions(other / DECISIONS_REL, {"version": 1, "entries": occupied})
        commit(other, "remove published mapping")
        git(other, "push", "-q", "origin", "dev")
        removed = git(bare, "rev-parse", "dev")
        refused = _finish_cli(repo, "--migrate-open-questions")
        assert refused.returncode == 1 and "previously published mapping" in refused.stderr
        assert git(bare, "rev-parse", "dev") == removed
        assert git(repo, "rev-parse", "HEAD") == tip
        git(other, "revert", "--no-edit", removed)
        git(other, "push", "-q", "origin", "dev")
        receipt = git(bare, "rev-parse", "dev")
    recovered = _finish_cli(repo, "--migrate-open-questions")
    assert recovered.returncode == 0, recovered.stderr
    assert "D1 -> D3" in recovered.stdout
    assert git(bare, "rev-parse", "dev") == receipt
    assert git(repo, "rev-parse", "HEAD^") == tip
    assert git(repo, "diff", "--name-only", tip, "HEAD") == DECISIONS_REL.as_posix()
    assert not (repo / DECISIONS_REL).exists()
    assert implementation.read_text() == "Use the new endpoint once selected\n"
    repaired = git(repo, "rev-parse", "HEAD")
    carries = only_planning_or_review_bookkeeping_since(repo, NODE, tip, repaired, records=True)
    assert carries is False
    landed = _finish_cli(repo)
    assert landed.returncode == 0, landed.stderr
    entries = yaml.safe_load(git(bare, "show", f"dev:{DECISIONS_REL}"))["entries"]
    assert entries[:2] == occupied
    assert [e["id"] for e in entries] == ["D1", "D2", "D3"]
    assert entries[2]["migration_source"]["source_commit"] == tip
    assert entries[2]["summary"] == q["summary"]


@pytest.mark.parametrize(("unsafe", "reason"), [
    ("closed", "mixed ledger edit"),
    ("changed", "mixed ledger edit"),
    ("reference", "ambiguous reference"),
    ("dirty", "expected clean"),
    ("unclaimed", "no unique active claim"),
])
def test_question_migration_refuses_unsafe_delta(
    tmp_path: Path, monkeypatch, unsafe: str, reason: str,
) -> None:

    repo, bare = merge_mode_finish_repo(tmp_path, monkeypatch)
    git(repo, "checkout", "-q", "dev")
    shutil.copy(bundled_schema_path(), repo / "schemas" / "decisions.schema.json")
    if unsafe == "unclaimed":
        (repo / "roadmap/registry.yaml").write_text("version: 1\nentries: []\n")
    occupied = _legacy_question("D1", "Other")
    write_decisions(repo / DECISIONS_REL, {"version": 1, "entries": [occupied]})
    commit(repo, "another leaf asks first")
    git(repo, "push", "-q", "origin", "dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    question = _legacy_question("D1", "Which endpoint?")
    doc = {"version": 1, "entries": [question]}
    path = repo / DECISIONS_REL
    write_decisions(path, doc)
    commit(repo, "legacy open question")
    if unsafe == "reference":
        commit_file(repo, "src/ref.txt", "See D1.", "refer to the legacy id")
    elif unsafe == "dirty":
        (repo / "notes").write_text("uncommitted work")
    elif unsafe in ("changed", "closed"):
        if unsafe == "closed":
            question.update(status="closed", closed="2026-11-05", answer="Use the default")
        else:
            question.update(summary="Changed question")
        write_decisions(path, doc)
        commit(repo, "edit the old question")
    status = git(repo, "status", "--porcelain")
    before = git(bare, "rev-parse", "dev"), git(repo, "rev-parse", "HEAD")
    result = _finish_cli(repo, "--migrate-open-questions")
    assert result.returncode == 1, result.stdout + result.stderr
    assert reason in result.stderr
    assert (git(bare, "rev-parse", "dev"), git(repo, "rev-parse", "HEAD")) == before
    assert git(repo, "status", "--porcelain") == status
