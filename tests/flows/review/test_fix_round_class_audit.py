"""M14.11: the rework section and ``worker message --fix-round`` ask for a class audit and a ``## Probes`` list."""

from __future__ import annotations

import json
from pathlib import Path

from specy_road.review_files import reviews_dir
from tests.support.review import advance_dev, review_text

from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.profiles import make_profile_repo
from tests.support.extracted.rework_rca import (
    executor_prompt,
    file_review,
    stopped_worker,
)
from tests.support.cli import run_worker_cli
from tests.support.harness import make_worker_repo, wait_for_worker

from specy_road.orchestration.role_prompt_rework import CLASS_AUDIT_LINES
import pytest

AUDIT = CLASS_AUDIT_LINES[0]


def test_class_audit_wording() -> None:
    for words in ("name its class (the kind of input, path or state that failed)",
                  "check every other place in the change that class can reach",
                  "prefer a design change that removes the class over patching the one instance",
                  "list what you checked under `## Probes` in the implementation summary, one line each: "
                  "what was checked, and the result"):
        assert words in AUDIT


def test_rework_section_carries_the_class_audit_after_the_findings(tmp_path: Path) -> None:
    repo = make_profile_repo(tmp_path)
    file_review(repo, "sol", git(repo, "rev-parse", "HEAD"), "block", ["Reject a path with `..`"])
    text = executor_prompt(repo)
    rework = text[text.index("## Rework"):text.index("\n---\n", text.index("## Rework"))]
    assert rework.index("- Reject a path with `..`") < rework.index(AUDIT)


def test_no_blocking_review_means_no_class_audit(tmp_path: Path) -> None:
    repo = make_profile_repo(tmp_path)
    stopped_worker(repo, "grok", "terminated", "half done")
    text = executor_prompt(repo)
    assert "## Rework" in text and AUDIT not in text and "## Probes" not in text


def _sent(repo: Path) -> str:
    (prompt,) = sorted((repo / "work").glob("prompt-w-0001-message-*.md"))
    return prompt.read_text(encoding="utf-8")


@pytest.mark.slow
def test_fix_round_sends_findings_audit_and_text(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo))
    wait_for_worker(repo, "w-0001")
    tip = git(repo, "rev-parse", "HEAD")
    file_review(repo, "sol", tip, "block", ["Cover the empty roster"])
    assert run_worker_cli("worker", "message", "w-0001", "--fix-round", "--text", "Also rerun the gate.",
                          "--repo-root", str(repo)) == 0
    wait_for_worker(repo, "w-0001")
    sent = _sent(repo)
    assert sent.startswith("## Fix round\n")
    assert f"### `sol` blocks `{tip}` (the branch tip)" in sent
    assert sent.index("- Cover the empty roster") < sent.index(AUDIT) < sent.index("Also rerun the gate.")
    assert sent.endswith("Also rerun the gate.\n")


@pytest.mark.slow
def test_fix_round_without_text_and_its_refusal(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo))
    wait_for_worker(repo, "w-0001")
    assert run_worker_cli("worker", "message", "w-0001", "--fix-round", "--repo-root", str(repo)) == 1
    assert "no blocking review on M1.1" in capsys.readouterr().err
    file_review(repo, "sol", git(repo, "rev-parse", "HEAD"), "block", ["Cover the empty roster"])
    assert run_worker_cli("worker", "message", "w-0001", "--fix-round", "--repo-root", str(repo)) == 0
    wait_for_worker(repo, "w-0001")
    assert _sent(repo).endswith(AUDIT + "\n")


@pytest.mark.slow
def test_plain_message_is_sent_unchanged(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo))
    wait_for_worker(repo, "w-0001")
    file_review(repo, "sol", git(repo, "rev-parse", "HEAD"), "block", ["Cover the empty roster"])
    for extra in ([], ["--no-queue"], ["--offline"]):   # argparse's own refusal, as before --fix-round existed
        assert run_worker_cli("worker", "message", "w-0001", *extra, "--repo-root", str(repo)) == 2
        err = capsys.readouterr().err
        assert err.startswith("usage: specy-road worker message") and "(--file PATH | --text TEXT)" in err
        assert err.endswith("specy-road worker message: error: one of the arguments --file --text is required\n")
    assert not list((repo / "work").glob("prompt-w-0001-message-*.md"))
    assert run_worker_cli("worker", "message", "w-0001", "--text", "also update docs", "--repo-root", str(repo)) == 0
    wait_for_worker(repo, "w-0001")
    assert _sent(repo) == "also update docs"


@pytest.mark.slow
@pytest.mark.parametrize("ordinary", ["none", "mixed", "separate"])
def test_rework_dispatch_waits_for_the_criterion_owner(tmp_path, capsys, ordinary):
    repo, _ = make_worker_repo(tmp_path)
    roster = "roadmap/orchestration.yaml"
    configured = (repo / roster).read_text().replace(
        "policy:", "  - {id: sonnet, family: anthropic, roles: [reviewer]}\npolicy:"
    )
    advance_dev(repo, roster, configured)
    git(repo, "merge", "-q", "--no-edit", "dev")
    root = ["--repo-root", str(repo)]
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", *root) == 0
    wait_for_worker(repo, "w-0001")
    tip = git(repo, "rev-parse", "HEAD")
    changes = ["owner-decision A2: missing signed input"]
    if ordinary == "mixed":
        changes.append("Fix the import")
    if ordinary == "separate":
        file_review(repo, "sonnet", tip, "block", ["Fix the import"])
    directory = reviews_dir(repo, "M1.1")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "REVIEW-sol.md").write_text(review_text(
        tip, model="sol", verdict="block", acceptance={"A1": "pass", "A2": "fail"}, required_changes=changes))
    for cmd in (["message", "w-0001", "--fix-round"], ["delegate", "M1.1", "--model", "opus", "--rework"]):
        assert run_worker_cli("worker", *cmd, *root) == 1
        assert "owner decision on A2: missing signed input" in capsys.readouterr().err
    assert not list((repo / "work").glob("prompt-w-0001-message-*.md"))
    assert not list((repo / "work").glob("prompt-w-0002*.md"))
    if ordinary == "mixed":
        graph = "roadmap/phases/M1.json"
        corrected = json.loads((repo / graph).read_text())
        corrected["nodes"][0]["acceptance"][1] = "Process an unsigned sample"
        advance_dev(repo, graph, json.dumps(corrected))
        git(repo, "merge", "-q", "--no-edit", "dev")
        tip = git(repo, "rev-parse", "HEAD")
        file_review(repo, "sonnet", tip, "block", ["Handle the supplied input"])
        assert run_worker_cli("worker", "message", "w-0001", "--fix-round", *root) == 0
        wait_for_worker(repo, "w-0001")
        assert "Handle the supplied input" in _sent(repo) and "owner-decision" not in _sent(repo)


@pytest.mark.parametrize("failure", ["missing target", "invalid policy"])
def test_rework_commands_report_gate_evaluation_failures(tmp_path, capsys, failure):
    repo = make_profile_repo(tmp_path)
    rec = stopped_worker(repo, "opus", "terminated", "unfinished")
    if failure == "missing target":
        git(repo, "branch", "-m", "unregistered")
        expected = "feature/rm-thing"
    else:
        advance_dev(repo, "roadmap/orchestration.yaml", "roster: [\n")
        expected = "orchestration"
    for cmd in (["message", rec.worker_id, "--fix-round"], ["delegate", "M1.1", "--model", "opus", "--rework"]):
        assert run_worker_cli("worker", *cmd, "--repo-root", str(repo)) == 1
        assert expected in capsys.readouterr().err
    assert not list((repo / "work").glob("prompt-w-*.md"))


def test_pickup_instructions_explain_the_base_commit_handoff(tmp_path):
    from specy_road.bundled_scripts.do_next_prompt import write_agent_prompt
    from tests.support.review import NODE

    repo = make_profile_repo(tmp_path)
    work = repo / "work"
    interactive = write_agent_prompt(NODE, [NODE], work / "brief.md", repo_root=repo, work_dir=work)
    for prompt in (interactive.read_text(), executor_prompt(repo)):
        assert "touch zones, available inputs and tools" in prompt
        assert "work/reviews/M1.1/READY-<model>.md" in prompt and "work/handoff-ready.template.md" in prompt
        assert "blocked_on: [{acceptance: A2, reason:" in prompt
        assert "set commit equal to base and changed_paths to []" in prompt
