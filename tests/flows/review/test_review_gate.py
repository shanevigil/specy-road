"""Tests for the review gate: which review records count, and when policy is met."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tests.support.extracted.review_cli import ONE_AI
from tests.support.review import NODE, advance_dev, commit_file, make_review_repo, review_text, git

from specy_road.review_files import reviews_dir
from specy_road.review_gate import evaluate_gate, trial_merge
from tests.support.extracted.review_gate import TWO_FAMILIES
import subprocess
from specy_road.bundled_scripts.role_prompt import build_prompt
from specy_road.review_gate import policy_source, review_required
from tests.support.extracted.folded_review_policy import PROFILE_REL, ROSTER



def _review(repo: Path, model: str, **kw) -> None:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    commit = kw.pop("commit", None) or git(repo, "rev-parse", "HEAD")
    (d / f"REVIEW-{model}.md").write_text(review_text(commit, model=model, **kw))


def _gate(repo: Path, today: date | None = None):
    return evaluate_gate(repo, NODE, git(repo, "rev-parse", "HEAD"), today=today)


def test_no_reviews_fails_default_policy(tmp_path: Path) -> None:
    g = _gate(make_review_repo(tmp_path))
    assert not g.passed
    assert g.required == 1 and not g.distinct_families
    assert "need 1 reviews at this commit, have 0" in g.problems()


def test_old_human_record_contributes_zero_under_default_policy(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    _review(repo, "human")
    gate = _gate(repo)
    assert not gate.passed and gate.approval_count == 0


def test_unrostered_model_does_not_count_under_default_roster(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    _review(repo, "opus")
    g = _gate(repo)
    assert not g.passed
    assert "not a rostered reviewer" in g.ineligible[0][1]


def test_a_new_commit_makes_reviews_stale(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _review(repo, "opus")
    commit_file(repo, "src/b.py", "x\n", "fix")
    g = _gate(repo)
    assert not g.passed
    assert len(g.stale) == 1
    assert "re-review" in " ".join(g.problems())


def test_block_at_head_fails_even_with_enough_approvals(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_FAMILIES)
    _review(repo, "opus")
    _review(repo, "sol")
    _review(repo, "sonnet", verdict="block", a1="fail")
    g = _gate(repo)
    assert g.approval_count == 2
    assert not g.passed
    assert "sonnet blocks this commit" in " ".join(g.problems())


def test_distinct_families_counts_a_family_once(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_FAMILIES)
    _review(repo, "opus")
    _review(repo, "sonnet")
    g = _gate(repo)
    assert len(g.approvals) == 2 and g.approval_count == 1
    assert not g.passed
    _review(repo, "sol")
    assert _gate(repo).passed


def test_executor_only_roster_entry_cannot_review(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_FAMILIES)
    _review(repo, "composer")
    assert _gate(repo).ineligible


def test_substitute_counts_until_it_expires(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_FAMILIES)
    _review(repo, "opus")
    d = reviews_dir(repo, "M1.1")
    (d / "REVIEW-astra.md").write_text(review_text(git(repo, "rev-parse", "HEAD"), model="astra"))
    assert _gate(repo, today=date(2026, 6, 1)).passed
    expired = _gate(repo, today=date(2027, 1, 1))
    assert not expired.passed
    assert "no active substitution" in expired.ineligible[0][1]


def test_fresh_session_required_by_default(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _review(repo, "opus", fresh=False)
    g = _gate(repo)
    assert not g.passed and "fresh" in g.ineligible[0][1]


def test_invalid_record_is_reported(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True)
    text = review_text(git(repo, "rev-parse", "HEAD"), model="opus").replace("  A2: pass\n", "")
    (d / "REVIEW-opus.md").write_text(text)
    g = _gate(repo)
    assert not g.passed
    assert "no result for A2" in g.problems()[0]


def test_broken_orchestration_config_fails_closed(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration="version: 1\npolicy: {reviewers_required: 0}\n")
    _review(repo, "human")
    g = _gate(repo)
    assert not g.passed
    assert g.config_error
    assert g.approval_count == 0


@pytest.mark.parametrize(("rel", "blocks"), [
    ("roadmap.md", False), ("roadmap/notes.yaml", False),
    ("roadmap.md.backup", True), ("workshop/a.py", True), ("work", True),
])
def test_trial_merge_bookkeeping_is_exact_files_and_whole_directories(tmp_path: Path, rel: str, blocks: bool) -> None:
    repo = make_review_repo(tmp_path)
    commit_file(repo, rel, "feature side\n", "feature")
    advance_dev(repo, rel, "dev side\n")
    tm = trial_merge(repo, "feature/rm-thing", "dev")
    assert tm.conflicts == [rel]
    assert tm.code_conflicts == ([rel] if blocks else [])



# --- B4 ----------------------------------------------------------------------------

# Trusted integration ref; pinned profiles; `may_process: []`; refresh-profiles containment;
# validate uses the gate's policy source; profile diagnostics.

def test_a_feature_commit_cannot_retarget_the_integration_branch(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    git(repo, "branch", "rogue")
    commit_file(repo, "roadmap/git-workflow.yaml",
                "version: 1\nintegration_branch: rogue\nremote: origin\n", "retarget")
    ref, err = policy_source(repo)
    assert ref is None and "'rogue'" in err and "'dev'" in err and "names itself" in err
    assert review_required(repo)   # fails closed
    assert "orchestration config" in build_prompt(repo, "M1.1", role="executor", model="opus")[2]



def test_with_a_remote_only_the_remote_tracking_integration_ref_is_read(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ROSTER)
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "origin", "dev:main")
    git(repo, "remote", "set-head", "origin", "main")   # as `git clone` records the default branch
    ref, err = policy_source(repo)
    assert ref is None and "not fetched as origin/dev" in err   # local dev alone no longer counts
    git(repo, "push", "-q", "origin", "dev")
    assert policy_source(repo) == ("refs/remotes/origin/dev", None)
    # moving the local branch to a widened roster changes nothing
    (repo / "roadmap" / "orchestration.yaml").write_text(
        ROSTER.replace("roles: [coordinator, executor, reviewer]",
                       "roles: [coordinator, executor, reviewer]\n    may_process: [public, restricted]"))
    git(repo, "commit", "-qm", "wide", "--", "roadmap/orchestration.yaml")
    git(repo, "update-ref", "refs/heads/dev", "HEAD")
    assert policy_source(repo) == ("refs/remotes/origin/dev", None)


@pytest.mark.parametrize(("policy", "failure"), [
    ("directory", "expected a regular file"),
    ("invalid", "while parsing"),
    ("false", "expected a mapping"),
    ("zero", "expected a mapping"),
    ("list", "expected a mapping"),
    ("layout", "invalid project_root"),
    ("absent", None),
    ("empty", None),
    ("null", None),
    ("disabled", None),
    ("enabled", "A1 differs"),
])
def test_contract_problem_holds_when_committed_policy_is_unreadable(
    tmp_path: Path, policy: str, failure: str | None
) -> None:
    repo = make_review_repo(tmp_path)
    workflow = "roadmap/git-workflow.yaml"
    commit_file(repo, workflow, "integration_branch: main\n", "checkout review off")
    git(repo, "branch", "main", "dev")
    git(repo, "checkout", "-q", "main")
    graph = repo / "roadmap/phases/M1.json"
    graph.write_text(graph.read_text().replace("a.py exists", "changed criterion"))
    git(repo, "add", "roadmap/phases/M1.json")
    if policy == "directory":
        (repo / workflow).unlink()
        (repo / workflow).mkdir()
        (repo / workflow / "entry").write_text("x")
    elif policy == "absent":
        (repo / workflow).unlink()
    elif policy == "layout":
        manifest = repo / ".specyrd/manifest.json"
        manifest.parent.mkdir()
        manifest.write_text('{"project_root": "../invalid"}')
    else:
        (repo / workflow).write_text({
            "invalid": "value: [\n", "false": "false\n", "zero": "0\n", "list": "[]\n",
            "empty": "", "null": "null\n", "disabled": "require_implementation_review_before_finish: false\n",
            "enabled": "require_implementation_review_before_finish: true\n",
        }[policy])
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "integration policy")
    git(repo, "checkout", "-q", "feature/rm-thing")
    problem = _gate(repo).contract_problem
    if failure is None:
        assert problem is None
    else:
        assert problem and "contract_problem" in problem and failure in problem
        if policy != "enabled":
            assert "roadmap/git-workflow.yaml" in problem
        assert ("missing or ambiguous node identity" if policy == "layout" else "A1 differs") in problem
