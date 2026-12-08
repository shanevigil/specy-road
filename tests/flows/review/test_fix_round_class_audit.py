"""M14.11: the rework section and ``worker message --fix-round`` ask for a class audit and a ``## Probes`` list."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.profiles import make_profile_repo
from tests.support.extracted.rework_rca import (
    executor_prompt,
    file_review,
    stopped_worker,
)
from tests.support.cli import run_worker_cli
from tests.support.harness import make_worker_repo, wait_for_worker
from tests.support.review import commit_file, review_text

from specy_road.orchestration.workers.worker_state import list_records
from specy_road.review_files import reviews_dir

from specy_road.bundled_scripts.do_next_prompt import finish_instruction_lines
from specy_road.orchestration.role_prompt_rca import coordinator_preamble, reviewer_preamble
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


# --- M16.8.36: an owner question stops both rework commands before dispatch ------------

REASON = "needs a GPU the leaf does not have"
OWNER = f"owner-decision A2: {REASON}"
QUESTION = f"criterion dispute: M1.1 A2, filed by sol: {REASON}; next actor: owner"


def _block(repo: Path, model: str, changes: list[str], a2: str = "fail") -> None:
    """A counted block at the branch tip; ``a2`` is the record's result for A2."""
    text = review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict="block",
                       acceptance={"A1": "pass", "A2": a2}, required_changes=changes)
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / f"REVIEW-{model}.md").write_text(text, encoding="utf-8")


def _worker(repo: Path, *argv: str) -> int:
    return run_worker_cli("worker", *argv, "--repo-root", str(repo))


def _both_refuse(repo: Path, capsys, words: str) -> None:
    """``worker message --fix-round`` and ``worker delegate --rework`` exit 1 naming ``words``,
    and send nothing."""
    capsys.readouterr()
    assert _worker(repo, "message", "w-0001", "--fix-round") == 1
    assert words in capsys.readouterr().err
    assert _worker(repo, "terminate", "w-0001") == 0   # --rework needs an ended worker
    capsys.readouterr()
    assert _worker(repo, "delegate", "M1.1", "--model", "opus", "--rework") == 1
    assert words in capsys.readouterr().err
    assert not list((repo / "work").glob("prompt-w-0001-message-*.md"))
    assert [r.worker_id for r in list_records(repo)] == ["w-0001"]   # no executor launched


def _delegated(tmp_path: Path) -> Path:
    repo, _ = make_worker_repo(tmp_path)
    _worker(repo, "delegate", "M1.1", "--model", "opus")
    wait_for_worker(repo, "w-0001")
    return repo


@pytest.mark.slow
@pytest.mark.parametrize("records", [
    {"sol": [OWNER]},                                          # the dispute alone
    {"sol": [OWNER, "Cover the empty roster"]},                # a mixed record
    {"sol": [OWNER], "human": ["Cover the empty roster"]},     # separate reviewers
])
def test_a_live_owner_question_stops_the_fix_round_and_the_rework(
        tmp_path: Path, capsys, records) -> None:
    repo = _delegated(tmp_path)
    for model, changes in records.items():
        _block(repo, model, changes, a2="fail" if changes[0] == OWNER else "pass")
    _both_refuse(repo, capsys, QUESTION)
    kept = "".join(p.read_text() for p in reviews_dir(repo, "M1.1").glob("REVIEW-*.md"))
    assert all(c in kept for changes in records.values() for c in changes)   # findings kept


@pytest.mark.slow
def test_after_a_corrected_criterion_the_stale_owner_line_holds_and_instructs_nothing(
        tmp_path: Path) -> None:
    repo = _delegated(tmp_path)
    _block(repo, "sol", [OWNER])
    commit_file(repo, "src/b.py", "b = 1\n", "the corrected criterion, integrated")
    _block(repo, "human", ["Cover the empty roster"], a2="pass")   # a fresh review of it
    assert _worker(repo, "message", "w-0001", "--fix-round") == 0
    wait_for_worker(repo, "w-0001")
    sent = _sent(repo)
    assert "- Cover the empty roster" in sent and "owner-decision" not in sent
    assert ("(only an owner question here, not a change for you to make; nothing to "
            "implement from it)") in sent


@pytest.mark.slow
@pytest.mark.parametrize("break_it, words", [
    ("claim", "cannot resolve M1.1's commit under review to check for an owner question"),
    ("config", "cannot evaluate M1.1's review gate to check for an owner question "
               "(orchestration config:"),
])
def test_a_fix_round_that_cannot_check_for_an_owner_question_sends_nothing(
        tmp_path: Path, capsys, break_it, words) -> None:
    repo = _delegated(tmp_path)
    _block(repo, "sol", ["Cover the empty roster"], a2="pass")
    if break_it == "claim":
        (repo / "roadmap" / "registry.yaml").write_text("version: 1\nentries: []\n")
    else:   # the gate reads the policy from the integration branch
        git(repo, "checkout", "-q", "dev")
        commit_file(repo, "roadmap/orchestration.yaml", "version: 1\nroster: nope\n", "break it")
        git(repo, "checkout", "-q", "feature/rm-thing")
    capsys.readouterr()
    assert _worker(repo, "message", "w-0001", "--fix-round") == 1
    assert words in capsys.readouterr().err
    assert not list((repo / "work").glob("prompt-w-0001-message-*.md"))


def test_prompts_and_templates_carry_the_pickup_check_and_the_owner_question(
        tmp_path: Path) -> None:
    repo = make_profile_repo(tmp_path)
    delegated = executor_prompt(repo)
    interactive = "\n".join(finish_instruction_lines("M1.1", repo, on_complete="pr"))
    for text in (delegated, interactive):
        assert ("check each acceptance item `A#` against your touch zones, the inputs available "
                "to you and your tools") in text
        assert "`blocked_on: [{acceptance: A2, reason: \"<what is missing>\"}]`" in text
        assert ("(the base commit itself, with `changed_paths: []`, when you have committed "
                "nothing)") in text
    template = "from the installed template `work/handoff-ready.template.md`"
    assert f"work/reviews/M1.1/READY-opus.md` {template}" in delegated
    assert f"`work/reviews/M1.1/READY-<your roster id>.md` {template}" in interactive
    reviewer = "\n".join(reviewer_preamble("M1.1", "sol"))
    assert "`required_changes` entry `owner-decision A<n>: <reason>`" in reviewer
    assert "closes that item's `kind: human-action` entry in `roadmap/decisions.yaml`" in reviewer
    coordinator = "\n".join(coordinator_preamble("M1.1"))
    assert "`specy-road decisions add <NODE_ID> --kind decision`" in coordinator
    work = files("specy_road") / "templates" / "project" / "work"   # the installed templates
    record = (work / "review-record.template.md").read_text()
    assert '"owner-decision A2: <what is missing>"' in record
    assert "even with\n# nothing committed" in (work / "handoff-ready.template.md").read_text()
