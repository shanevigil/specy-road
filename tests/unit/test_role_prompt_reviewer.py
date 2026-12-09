"""M22.18: every reviewer channel asks for every required change in one pass."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.review_delegate_helpers import delegate_repo, set_steps, verdict_step
from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.extracted.delta_review import FINDING, fix_round
from tests.support.cli import run_main
from tests.support.line_breaks import BREAKS
from tests.support.review import NODE, commit_file

from specy_road.bundled_scripts import review_packet, role_prompt
from specy_road.review_delegate import delegate
from specy_road.review_record_write import schema_lines

INSTRUCTION = (
    "List every required change you can find in this one review, not just the first. "
    "Before you answer, re-scan the diff for further instances of each defect class "
    "(other inputs, other call sites, other files) and for any acceptance line not fully met. "
    "A later round should find nothing you could have reported now."
)


@pytest.mark.parametrize("channel", ["delegate", "cli", "paste"])
def test_every_reviewer_channel_lists_every_required_change_once(tmp_path: Path, channel: str) -> None:
    repo, spec = delegate_repo(tmp_path)
    if channel == "delegate":
        set_steps(repo, spec, verdict_step(repo))
        assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["outcome"] == "recorded"
    else:
        assert run_main(role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "--channel", channel,
                        "--repo-root", str(repo)) == 0
    text = (repo / "work" / "prompt-M1.1-reviewer-opus.md").read_text(encoding="utf-8")
    assert text.count(INSTRUCTION) == 1
    assert INSTRUCTION in "\n".join(schema_lines())


@pytest.mark.parametrize("model", ["sol", "opus"])
def test_only_the_blocker_named_by_fix_of_gets_the_fix_check(tmp_path: Path, model: str) -> None:
    repo, blocked, fix = fix_round(tmp_path)
    review_packet.main(["M1.1", "--repo-root", str(repo)])
    assert run_main(role_prompt, "M1.1", "--model", model, "--role", "reviewer", "--channel", "paste",
                    "--repo-root", str(repo)) == 0
    text = (repo / "work" / f"prompt-M1.1-reviewer-{model}.md").read_text(encoding="utf-8")
    section = text.partition("## Fix check: your block")[2].partition("\n---\n")[0]
    if model == "opus":   # the approver whose approval carries reviews nothing new
        assert not section
        return
    assert f"- correctness: {FINDING}" in section and "Add a finding only where this fix broke something" in section
    assert git(repo, "diff", f"{blocked}..{fix}") in section


def test_the_fix_check_diff_keeps_each_line_break(tmp_path: Path) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 in the fix's changed line reach the blocker's prompt."""
    repo, _blocked, _fix = fix_round(tmp_path, fix=lambda r: commit_file(r, "src/b.py", BREAKS + "\n", "fix"))
    review_packet.main(["M1.1", "--repo-root", str(repo)])
    assert run_main(role_prompt, "M1.1", "--model", "sol", "--role", "reviewer", "--channel", "paste",
                    "--repo-root", str(repo)) == 0
    text = (repo / "work" / "prompt-M1.1-reviewer-sol.md").read_bytes().decode("utf-8")
    section = text.partition("## Fix check: your block")[2].partition("\n---\n")[0]
    assert "\n+" + BREAKS.replace("\n", "\n+") + "\n" in section


def test_a_prompt_written_outside_the_project_keeps_each_line_break(tmp_path: Path) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 in the title reach a prompt written outside the project."""
    repo, _blocked, _fix = fix_round(tmp_path)
    commit_file(repo, "roadmap/phases/M1.json", json.dumps({"nodes": [{**NODE, "title": BREAKS}]}), "title")
    review_packet.main(["M1.1", "--repo-root", str(repo)])
    out = tmp_path / "elsewhere" / "prompt.md"
    assert run_main(role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "-o", str(out),
                    "--repo-root", str(repo)) == 0
    assert f"— {BREAKS}" in out.read_bytes().decode("utf-8")
