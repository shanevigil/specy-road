"""``Review-tally`` trailers on gate commits, and ``policy.quality_routing`` in ``orchestrate plan``."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from tests.support.extracted.review_cli import ONE_AI
from tests.support.review import NODE, make_review_repo, review_text, git
from tests.support.plan import only_assignment, plan_repo, ROSTER

from specy_road.orchestration import orchestrate_plan as op
from specy_road.bundled_scripts import mark_implementation_reviewed as mir
from specy_road.review_files import reviews_dir, round_span
from specy_road.review_gate import evaluate_gate
from specy_road.review_tally import UNREADABLE, leaf_areas, parse_tally, tally_trailers


TALLY = "Review-tally: M1.1 rounds=2 blocks=1 approvals=1 integrity=0 rca=0 findings=boundary:1,correctness:2"


def _gate_repo(tmp_path: Path) -> Path:
    """A review repo on its feature branch with the summary mark-implementation-reviewed reads."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    (repo / "work").mkdir(exist_ok=True)
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Summary\nDid it.\n", encoding="utf-8")
    return repo


def _mark_reviewed(repo: Path) -> list[str]:
    """Run the public gate command unattended; the trailer lines of the commit it makes."""
    mir.main(["--yes", "--repo-root", str(repo)])
    return git(repo, "log", "-1", "--format=%B").strip().splitlines()[-2:]


def _two_rounds(repo: Path) -> str:
    """A blocking round on the previous commit, then an approval of HEAD; returns HEAD."""
    head, earlier = git(repo, "rev-parse", "HEAD"), git(repo, "rev-parse", "HEAD~1")
    d = reviews_dir(repo, "M1.1")
    (d / "history").mkdir(parents=True)
    findings = {"correctness": ["x", "y"], "regression": [], "boundary": ["z"], "test_integrity": []}
    (d / "history" / "001.md").write_text(
        review_text(earlier, model="opus", verdict="block", a1="fail", findings=findings),
        encoding="utf-8",
    )
    (d / "history" / "002.md").write_text(review_text(head, model="opus"), encoding="utf-8")
    (d / "REVIEW-opus.md").write_text(review_text(head, model="opus"), encoding="utf-8")
    return head


def test_tally_trailer_counts_the_leafs_review_records(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    gate = evaluate_gate(repo, NODE, _two_rounds(repo))
    assert gate.passed, gate.problems()
    assert tally_trailers(repo, gate) == [TALLY]
    assert parse_tally(TALLY) == ("M1.1", {"rounds": 2, "blocks": 1, "approvals": 1, "integrity": 0, "rca": 0})


def test_mark_implementation_reviewed_writes_the_tally_after_the_reviewed_by_lines(tmp_path: Path) -> None:
    repo = _gate_repo(tmp_path)
    head = _two_rounds(repo)
    assert _mark_reviewed(repo) == [f"Reviewed-by: opus (anthropic) approve {head}", TALLY]


@pytest.mark.parametrize("model", ["human", "opus"])
def test_old_human_records_contribute_no_rounds_or_approvals(tmp_path: Path, model: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI + "policy: {escalate_review_rounds: 1}\n")
    head = git(repo, "rev-parse", "HEAD")
    directory = reviews_dir(repo, "M1.1")
    (directory / "history").mkdir(parents=True)
    record = review_text(head, model=model, family="human")
    (directory / f"REVIEW-{model}.md").write_text(record)
    (directory / "history" / "001.md").write_text(record)
    gate = evaluate_gate(repo, NODE, head)
    assert not gate.passed
    assert round_span(repo, "M1.1", gate.config)["rounds"] == 0
    assert tally_trailers(repo, gate) == [
        "Review-tally: M1.1 rounds=0 blocks=0 approvals=0 integrity=0 rca=0 findings=none",
    ]


def test_parse_tally_rejects_a_malformed_line() -> None:
    assert parse_tally("Review-tally: M1.1 rounds=x blocks=0 integrity=0 rca=0") is None
    assert parse_tally("Reviewed-by: human (human) approve abc") is None


@pytest.mark.parametrize(
    ("message", "shown"),
    [
        ("records missing", "records missing"),
        ("first line\nsecond line", "first line second line"),
        ("tab\tstays\r\n\u2028second line", "tab\tstays  second line"),
    ],
    ids=["no-break", "line-feed", "other-breaks-keep-tab"],
)
def test_a_failed_tally_is_visible_and_the_gate_still_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], message: str, shown: str
) -> None:
    """leaf_tally raising prints one stderr line and an unreadable trailer; mark-implementation-reviewed still commits.

    A line break in the exception text becomes a space. A tab stays a tab. The type name is not rewritten.
    """
    repo = _gate_repo(tmp_path)
    head = _two_rounds(repo)

    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise RuntimeError(message)

    monkeypatch.setattr("specy_road.review_tally.leaf_tally", boom)
    trailer = f"Review-tally: M1.1 {UNREADABLE}"
    assert _mark_reviewed(repo) == [f"Reviewed-by: opus (anthropic) approve {head}", trailer]
    assert capsys.readouterr().err.splitlines() == [
        f"review tally: RuntimeError: {shown}; the leaf's quality numbers will be missing"
    ]
    assert parse_tally(trailer) == ("M1.1", UNREADABLE)


def test_leaf_areas_take_the_first_components_relative_to_the_project() -> None:
    zones = ["sr/specy_road/a.py", "sr/specy_road/b/", "sr/docs/x.md", " ", "tests/**"]
    assert leaf_areas(zones, 1, "sr/") == ["docs", "specy_road", "tests"]
    assert leaf_areas(zones, 2, "sr/") == ["docs/x.md", "specy_road/a.py", "specy_road/b", "tests/**"]


def _routing_repo(tmp_path: Path, routing: bool) -> Path:
    policy = ("policy:\n  reviewers_required: 2\n  reviewers_distinct_families: true\n"
              f"  quality_routing: {'true' if routing else 'false'}\n"
              "  strong_review:\n    - {zones: [lib/], require_one_of: [opus]}\n")
    repo = plan_repo(tmp_path, roster=ROSTER.replace(
        "policy: {reviewers_required: 2, reviewers_distinct_families: true}\n", policy))
    # M1.1 (zone src) landed once before with a blocking round: the src area is flagged.
    git(repo, "checkout", "-q", "-B", "feature/rm-thing")
    with (repo / "roadmap" / "registry.yaml").open("a", encoding="utf-8") as fh:
        fh.write("# gate\n")
    git(repo, "commit", "-qam", "chore(rm-thing): mark implementation reviewed\n\n"
        "Review-tally: M1.1 rounds=2 blocks=1 approvals=1 integrity=0 rca=0 findings=none")
    with (repo / "roadmap" / "registry.yaml").open("a", encoding="utf-8") as fh:
        fh.write("# done\n")
    git(repo, "commit", "-qam", "chore(rm-thing): complete, deregister")
    git(repo, "checkout", "-q", "dev")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge branch 'feature/rm-thing' into dev", "feature/rm-thing")
    return repo


def test_quality_routing_off_leaves_the_plan_unchanged(tmp_path: Path) -> None:
    a = only_assignment(op.build_orchestration_plan(_routing_repo(tmp_path, False), today=date(2026, 11, 1))[0])
    assert a.ok and a.strong_review == [] and set(a.reviewers) == {"sol", "opus"}
    assert not any("quality_routing" in n for n in a.notes)


def test_quality_routing_on_routes_a_strong_reviewer_to_a_flagged_area(tmp_path: Path) -> None:
    a = only_assignment(op.build_orchestration_plan(_routing_repo(tmp_path, True), today=date(2026, 11, 1))[0])
    assert a.ok, a.problems
    assert a.strong_review == [{"item": "quality_routing (area: src)", "require_one_of": ["opus"],
                                "can_satisfy": ["opus"]}]
    assert a.reviewers[0] == "opus"
    assert any(n.endswith("[strong review: quality_routing (area: src)]") for n in a.notes)
