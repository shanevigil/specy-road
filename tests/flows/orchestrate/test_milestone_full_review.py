"""A milestone gets one full review of its combined change before it is marked complete (M11.13).

``policy.milestone_full_review`` (default on) holds the ancestor rollup when the
last leaf under a milestone finishes; ``review-packet <MILESTONE_ID>`` diffs from
the first leaf's branch point to the integration tip; approval through
``mark-implementation-reviewed <MILESTONE_ID>`` sets the milestone Complete.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from tests.support.milestone import (
    LEAVES, branch_leaf, chunk_path, land_leaf, make_milestone_repo, merge_leaf, set_status,
)
from tests.support.review import commit_file, git

from specy_road import cli
from specy_road.bundled_scripts import mark_implementation_reviewed as mir
from specy_road.bundled_scripts import review_cli
from specy_road.bundled_scripts import review_packet as rp
from specy_road.bundled_scripts import role_prompt
from specy_road.roadmap_chunk_utils import load_json_chunk
from specy_road.roadmap_load import load_roadmap
from specy_road.milestone_review_hold import held_milestones
from specy_road.finish_ancestor_rollup import complete_rolled_up_ancestors
from specy_road.bundled_scripts.validate_roadmap import validate_at
from specy_road.orchestration_pinned import pinned_profile_for_entry
from tests.scenarios.milestone.repos import milestone_repo
from specy_road.review_files import PACKET_NAME, reviews_dir
from specy_road.review_target import resolve_target
from tests.support.extracted.milestone_full_review import POLICY_OFF
from tests.support.extracted.review_cli import ONE_AI


def _statuses(root: Path) -> dict[str, str]:
    return {n["id"]: n["status"] for n in load_json_chunk(chunk_path(root))}


def _effective_rollup(root: Path, nid: str) -> str:
    return next(n["rollup_status"] for n in load_roadmap(root)["nodes"] if n["id"] == nid)


def _review(root: Path, model: str = "opus", commit: str | None = None, node: str = "M2",
            verdict: str = "approve") -> None:
    d = reviews_dir(root, node)
    d.mkdir(parents=True, exist_ok=True)
    data = {"node_id": node, "model": model, "date": "2026-11-02", "verdict": verdict,
            "commit": commit or git(root, "rev-parse", "dev"), "acceptance": {},
            "findings": {"correctness": [], "regression": [], "boundary": [], "test_integrity": []},
            "commands_rerun": [], "required_changes": [], "fresh_session": True, "authored_fix": False,
            "is_coordinator": False}
    (d / f"REVIEW-{model}.md").write_text("---\n" + yaml.safe_dump(data, sort_keys=False) + "---\nnotes\n")


def _cli(argv: list[str]) -> int:
    with pytest.raises(SystemExit) as e:
        review_cli.main(argv)
    return e.value.code or 0


def _mir(root: Path, *args: str) -> int:
    with pytest.raises(SystemExit) as e:
        mir.main([*args, "--repo-root", str(root)])
        raise SystemExit(0)
    return e.value.code or 0


def test_milestone_target_is_the_integration_tip_from_the_first_leaf_branch_point(tmp_path: Path) -> None:
    root = make_milestone_repo(tmp_path)
    graph = git(root, "rev-list", "--max-parents=0", "dev")   # alpha branched here
    t = resolve_target(root, "M2")
    assert t.milestone and t.ref == "refs/heads/dev"
    assert t.commit == git(root, "rev-parse", "dev")
    assert t.base == graph   # alpha branched from the graph commit; beta's later branch point does not move it
    assert git(root, "diff", "--name-only", f"{t.base}...{t.commit}").split() == [
        "roadmap/phases/M2.json", "roadmap/registry.yaml", "src/alpha.py", "src/beta.py"]


@pytest.mark.slow
def test_milestone_packet_covers_both_leaves_and_base_overrides(tmp_path: Path) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    tip = git(root, "rev-parse", "dev")
    text = rp.build_packet(root, "M2", ref=None, verify_cmds=[])
    assert f"- **Commit under review:** `{tip}` (`refs/heads/dev`)" in text
    assert "(first parent of the oldest leaf registration)" in text
    assert "**Milestone full review:** the combined change of its leaves (`M2.1`, `M2.2`)" in text
    assert "finish-this-task --delegated-close M2" in text
    assert rp.MILESTONE_SUMMARY in text
    assert "+print('alpha')" in text and "+print('beta')" in text
    assert "- **Status (rollup):** In Progress" in text
    later = rp.build_packet(root, "M2", ref=None, verify_cmds=[], base="dev~1")   # only beta's merge
    assert "+print('beta')" in later and "+print('alpha')" not in later
    packet = reviews_dir(root, "M2") / PACKET_NAME
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_text(text, encoding="utf-8")
    prompt, _prof, err = role_prompt.build_prompt(root, "M2", role="reviewer", model="opus")
    assert err is None
    assert "- **Status (rollup):** In Progress" in prompt
    _review(root)
    released = rp.build_packet(root, "M2", ref=None, verify_cmds=[])
    assert "- **Status (rollup):** Complete" in released


def test_milestone_packet_without_a_registration_commit_needs_base(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, land=False)
    for nid in LEAVES:   # finished straight on dev, with no pickup commit to anchor the range
        set_status(root, nid, "Complete")
    git(root, "add", "roadmap/phases/M2.json")
    git(root, "commit", "-qm", "landed without pickup")
    with pytest.raises(SystemExit):
        rp.build_packet(root, "M2", ref=None, verify_cmds=[])
    assert "pass --base" in capsys.readouterr().err


def test_rollup_is_held_until_the_milestone_full_review_passes(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    assert complete_rolled_up_ancestors(root, "M2.2") == []
    assert _statuses(root)["M2"] == "Not Started"
    out = capsys.readouterr().out
    assert "[hold] M2 rolled up to Complete but its full review gate is unmet at refs/heads/dev" in out
    assert "specy-road review packet M2" in out and "specy-road finish-this-task --delegated-close M2" in out
    assert reviews_dir(root, "M2").is_dir()   # so review status lists the milestone
    _review(root)
    assert complete_rolled_up_ancestors(root, "M2.2") == ["roadmap/phases/M2.json"]
    assert _statuses(root)["M2"] == "Complete"


def test_policy_off_restores_the_plain_rollup(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=POLICY_OFF)
    assert complete_rolled_up_ancestors(root, "M2.2") == ["roadmap/phases/M2.json"]
    assert _statuses(root)["M2"] == "Complete"
    assert "[hold]" not in capsys.readouterr().out


def test_effective_rollup_is_held_until_approval_and_complete_when_policy_is_off(tmp_path: Path, capsys) -> None:
    """Sol R1: consumers of load_roadmap must not see Complete while the full review is pending."""
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    complete_rolled_up_ancestors(root, "M2.2")
    assert _statuses(root)["M2"] == "Not Started"
    assert _effective_rollup(root, "M2") == "In Progress"
    reason = held_milestones(root, load_roadmap(root)["nodes"])["M2"]
    assert reason == ("its full review gate is unmet at refs/heads/dev "
                      "(0/1 reviews, 0 block(s): not met)")
    capsys.readouterr()
    validate_at(root)
    notice = capsys.readouterr().out
    assert notice.count("milestone review: notice — M2 is held at In Progress") == 1
    assert f"every leaf is Complete but {reason}" in notice
    _review(root)
    complete_rolled_up_ancestors(root, "M2.2")
    assert _statuses(root)["M2"] == "Complete"
    assert _effective_rollup(root, "M2") == "Complete"
    off = make_milestone_repo(tmp_path / "off", orchestration=POLICY_OFF)
    complete_rolled_up_ancestors(off, "M2.2")
    assert _effective_rollup(off, "M2") == "Complete"


def test_load_roadmap_holds_rollup_when_repo_root_is_not_resolved() -> None:
    """Grok R1: demote_pending_milestone_rollups must not crash when repo_root and chunk paths disagree on /var vs /private/var."""
    from tempfile import TemporaryDirectory

    from specy_road.roadmap_load import load_roadmap

    with TemporaryDirectory() as d:
        root = make_milestone_repo(Path(d))
        complete_rolled_up_ancestors(root, "M2.2")
        node = next(n for n in load_roadmap(root)["nodes"] if n["id"] == "M2")
        assert node["rollup_status"] == "In Progress"
        assert node["status"] == "Not Started"


def test_handoff_status_and_review_list_show_a_milestone_awaiting_its_full_review(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    reviews_dir(root, "M2").mkdir(parents=True)
    assert _cli(["handoff", "status", "M2", "--repo-root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "M2: awaiting_full_review — refs/heads/dev @" in out
    assert "milestone full review pending (policy.milestone_full_review): specy-road review packet M2" in out
    assert _cli(["review", "list", "M2", "--repo-root", str(root)]) == 0
    assert "specy-road review packet M2" in capsys.readouterr().out
    _review(root)
    assert _cli(["handoff", "status", "--repo-root", str(root)]) == 0   # the sweep lists it too
    out = capsys.readouterr().out
    assert "M2: approved" in out and "finish-this-task --delegated-close M2 immediately closes the earned milestone" in out


@pytest.mark.slow
@pytest.mark.parametrize("command", [
    ["mark-implementation-reviewed", "M2", "--yes", "--allow-missing-summary"], ["finish-this-task", "--delegated-close", "M2"],
])
def test_approval_through_mark_implementation_reviewed_releases_the_rollup(tmp_path: Path, capsys, command) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    tip = git(root, "rev-parse", "dev")
    argv = [*command, "--repo-root", str(root)]
    assert cli.run(argv) == 1   # an unmet gate creates no record
    refusal = capsys.readouterr().err
    if command[0] == "finish-this-task":
        assert "--delegated-close closes a milestone only after its full review gate is met" in refusal
        assert "--delegated-mark-for-closure" not in refusal
    else:
        assert "--yes only stamps" in refusal
    assert _statuses(root)["M2"] == "Not Started"
    _review(root)
    if command[0] == "finish-this-task":   # the leaf mark and the milestone close never run together
        both = ["finish-this-task", "--delegated-mark-for-closure", "--delegated-close", "M2", "--repo-root", str(root)]
        assert cli.run(both) == 2
        assert "NOT LANDED YET" not in capsys.readouterr().out
        assert _statuses(root)["M2"] == "Not Started"
    assert cli.run(argv) == 0
    out = capsys.readouterr().out
    assert ("gate met by agent reviews under the review policy (no person approved)" in out.splitlines()) == (command[0] == "finish-this-task")
    assert "NOT LANDED YET" not in out   # a milestone close commits Complete: nothing is left to land
    assert _statuses(root)["M2"] == "Complete"
    assert git(root, "status", "--porcelain") == ""
    body = git(root, "log", "-1", "--format=%B")
    assert "M2 full review gate met; status -> Complete" in body
    assert f"Reviewed-by: opus (anthropic) pass {tip}" in body
    assert "roadmap.md" in git(root, "show", "--name-only", "--format=", "HEAD")
    assert _cli(["handoff", "status", "M2", "--repo-root", str(root)]) == 0
    assert "M2: complete_no_claim" in capsys.readouterr().out
    assert _effective_rollup(root, "M2") == "Complete"  # the closure commit must not reopen the hold
    closed = git(root, "rev-parse", "HEAD")
    _review(root)  # an already-complete target with a passing current gate
    assert cli.run(argv) == 0
    assert "already Complete; nothing to commit" in capsys.readouterr().out
    assert git(root, "rev-parse", "HEAD") == closed
    commit_file(root, "src/later.py", "print('later')\n", "later work on integration")
    assert _effective_rollup(root, "M2") == "Complete"
    assert _statuses(root)["M2"] == "Complete"


def test_mark_implementation_reviewed_refuses_a_leaf_id_and_an_open_milestone(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, land=False)
    assert _mir(root, "M2.1", "--yes") == 1
    assert "not a milestone" in capsys.readouterr().err
    assert _mir(root, "M2", "--yes") == 1
    assert "unfinished leaves" in capsys.readouterr().err


def test_milestone_menu_and_wrong_delegated_targets(tmp_path: Path, monkeypatch, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    _review(root)
    tip = git(root, "rev-parse", "HEAD")
    args = ["--repo-root", str(root)]
    for command in (["finish-this-task", "M2"], ["finish-this-task", "--delegated-mark-for-closure", "M2"]):
        assert cli.run([*command, *args]) == 1
        assert "finish-this-task --delegated-close M2" in capsys.readouterr().err
    for selection in (["M2"], ["M2.1", "M2"]):
        assert cli.run(["approve-implementation", *selection, *args]) == 1
        assert "approve-implementation" in capsys.readouterr().err
    assert cli.run(["finish-this-task", "--delegated-close", "M2.1", *args]) == 1
    assert "finish-this-task --delegated-mark-for-closure" in capsys.readouterr().err
    assert cli.run(["finish-this-task", "--delegated-close", "M2", "--allow-missing-summary", *args]) == 2
    legacy = ["mark-implementation-reviewed", "M2", "--allow-missing-summary", *args]
    assert cli.run(legacy) == 1
    assert "not a TTY" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    def eof(_):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert cli.run(legacy) == 0
    replies = iter(["w", "q", "a"])
    monkeypatch.setattr("builtins.input", lambda _: next(replies))
    assert cli.run(legacy) == 0
    assert "No ## Walkthrough section" in capsys.readouterr().out
    assert git(root, "rev-parse", "HEAD") == tip and _statuses(root)["M2"] == "Not Started"
    assert cli.run(legacy) == 0
    assert _statuses(root)["M2"] == "Complete"


def test_an_approval_before_the_last_leaf_lands_never_releases_the_hold(tmp_path: Path, capsys) -> None:
    """Sol's regression: the tip approved after alpha covers less than the milestone; beta is still on its branch."""
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI, land=False)
    land_leaf(root, "M2.1")
    _review(root)   # approves dev as it stands: alpha only
    branch_leaf(root, "M2.2")   # finish-this-task runs here, before the merge
    assert complete_rolled_up_ancestors(root, "M2.2") == []
    assert _statuses(root)["M2"] == "Not Started"
    assert "[hold] M2 rolled up to Complete but its leaves M2.2 have not landed on refs/heads/dev" in capsys.readouterr().out
    merge_leaf(root, "M2.2")   # landed: the old approval is for an earlier commit
    assert complete_rolled_up_ancestors(root, "M2.2") == []
    assert "its full review gate is unmet at refs/heads/dev" in capsys.readouterr().out
    _review(root)   # a fresh review of the landed tip
    assert complete_rolled_up_ancestors(root, "M2.2") == ["roadmap/phases/M2.json"]
    assert _statuses(root)["M2"] == "Complete"


def test_an_unfinished_milestone_is_not_awaiting_its_full_review(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI, land=False)
    land_leaf(root, "M2.1")
    branch_leaf(root, "M2.2")
    reviews_dir(root, "M2").mkdir(parents=True)
    assert _cli(["handoff", "status", "M2", "--repo-root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "M2: leaves_open" in out and "leaves M2.2 are not Complete at refs/heads/dev" in out
    assert "awaiting_full_review" not in out
    with pytest.raises(SystemExit):
        rp.build_packet(root, "M2", ref=None, verify_cmds=[])
    assert "leaves M2.2 are not Complete" in capsys.readouterr().err
    notes = tmp_path / "notes.md"
    _review(root, model="opus")
    notes.write_text(reviews_dir(root, "M2").joinpath("REVIEW-opus.md").read_text().replace("opus", "sol"))
    assert _cli(["review", "record", "M2", "--model", "sol", "--verdict", "approve", "--file", str(notes),
                 "--repo-root", str(root)]) == 1
    assert "leaves M2.2 are not Complete" in capsys.readouterr().err


def test_close_refuses_on_the_wrong_branch(tmp_path: Path, capsys) -> None:
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    _review(root)
    git(root, "checkout", "-q", "-b", "other", "dev")
    assert _mir(root, "M2", "--yes") == 1
    assert "the checked-out branch is 'other', not the integration branch 'dev'" in capsys.readouterr().err
    assert _statuses(root)["M2"] == "Not Started"
    assert git(root, "rev-parse", "other") == git(root, "rev-parse", "dev")


def test_close_stops_before_committing_when_its_validate_fails(tmp_path: Path, capsys) -> None:
    """validate, export and digest run in this process; a failure among them commits nothing."""
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    row = "{codename: ghost, node_id: M9.9, branch: feature/rm-ghost, touch_zones: [x]}"
    commit_file(root, "roadmap/registry.yaml", f"version: 1\nentries:\n  - {row}\n", "a bad row")
    _review(root)
    head = git(root, "rev-parse", "HEAD")
    assert _mir(root, "M2", "--yes") == 1
    err = capsys.readouterr().err
    assert "registry: entry ghost references unknown node_id M9.9" in err
    assert "error: specy-road validate exited 1; nothing was committed." in err
    assert git(root, "rev-parse", "HEAD") == head


def test_close_refuses_a_divergent_integration_tip(tmp_path: Path, capsys) -> None:
    """The gate is read at the remote-tracking tip; a local dev ahead of it must not close the milestone."""
    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(bare))
    git(root, "remote", "add", "origin", str(bare))
    git(root, "fetch", "-q", "origin")
    reviewed = git(root, "rev-parse", "origin/dev")
    _review(root, commit=reviewed)
    commit_file(root, "src/local.py", "print('local')\n", "local work past the reviewed tip")
    assert resolve_target(root, "M2").commit == reviewed
    assert _mir(root, "M2", "--yes") == 1
    assert f"HEAD ({git(root, 'rev-parse', 'HEAD')[:12]}) is not the reviewed commit {reviewed[:12]}" in \
        capsys.readouterr().err
    assert _statuses(root)["M2"] == "Not Started"
    assert "local work past" in git(root, "log", "-1", "--format=%s")


# Measured on this leaf. A cold load_roadmap makes 120 subprocess calls for three
# held milestones and 228 for six; the growth is 108 (36 per added milestone).
# The caps add about a third so a later git can add a few plumbing calls. Reading
# four profiles for four roster entries again on each of three more milestones is
# at least 4×4×2×3 git calls on top of that growth, which is past this margin.
_THREE_LOAD_MAX = 158
_EXTRA_MAX = 141
_HELD = ("M2", "M3", "M4")


def _subprocess_runs(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count ``subprocess.run`` through the git helper's public module attribute."""
    import specy_road.git_subprocess as git_subprocess

    seen: list[int] = []
    real = git_subprocess.subprocess.run

    def wrapped(*args, **kwargs):
        seen.append(0)
        return real(*args, **kwargs)

    monkeypatch.setattr(git_subprocess.subprocess, "run", wrapped)
    return seen


def _held_view(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    nodes = load_roadmap(root)["nodes"]
    roll = {n["id"]: n["rollup_status"] for n in nodes if n["id"] in _HELD}
    why = held_milestones(root, nodes)
    return roll, {mid: why[mid] for mid in _HELD}


def test_load_roadmap_profile_reads_grow_by_a_constant_per_held_milestone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """A1, A2: one load stays bounded, and three more milestones add a constant, not roster×profiles."""
    three = milestone_repo(tmp_path / "three", land=True, held=3, profiles=4, publish=False)
    six = milestone_repo(tmp_path / "six", land=True, held=6, profiles=4, publish=False)
    runs = _subprocess_runs(monkeypatch)
    load_roadmap(three)
    first = len(runs)
    load_roadmap(six)
    extra = len(runs) - first
    assert first <= _THREE_LOAD_MAX
    assert extra - first <= _EXTRA_MAX
    view = _held_view(three)
    assert view == _held_view(three)
    assert set(view[0].values()) == {"In Progress"}
    capsys.readouterr()
    validate_at(three)
    notice = capsys.readouterr().out
    validate_at(three)
    assert capsys.readouterr().out == notice
    for mid, reason in view[1].items():
        assert f"milestone review: notice — {mid} is held at In Progress" in notice
        assert reason in notice


def test_one_process_sees_reviews_profile_commits_and_working_tree_drift(tmp_path: Path) -> None:
    """A3: records and a new commit are seen in-process; a drifted working tree is still refused."""
    root = milestone_repo(tmp_path, land=True, held=3, profiles=4, publish=False)
    _review(root, model="r0", node="M4")
    assert _effective_rollup(root, "M4") == "Complete"
    assert "M4" not in held_milestones(root, load_roadmap(root)["nodes"])
    _review(root, model="r1", node="M3", verdict="block")
    reasons = held_milestones(root, load_roadmap(root)["nodes"])
    assert _effective_rollup(root, "M3") == "In Progress"
    assert "1 block(s)" in reasons["M3"]
    rel = "model-profiles/f/p3.md"
    original = (root / rel).read_text(encoding="utf-8")
    (root / rel).write_text(original + "\nedited\n", encoding="utf-8")
    refused = pinned_profile_for_entry(root, {"id": "r0", "family": "fam-r0", "harness_model": "p3"})
    assert refused is not None and "differs from the copy on the integration branch" in refused.errors[0]
    tip = commit_file(root, rel, "not a profile\n", "profile no longer parses")
    _review(root, model="r0", node="M4", commit=tip)
    assert _effective_rollup(root, "M4") == "In Progress"
    assert "not met" in held_milestones(root, load_roadmap(root)["nodes"])["M4"]


@pytest.mark.parametrize(("tier", "config", "evidence", "kind", "words"), [
    ("plain", None, None, "settlement", False),
    ("behavioural", None, None, "settlement", False),
    ("plain", ONE_AI, None, "settlement", True),
    ("plain", ONE_AI, "block", "settlement", True),
    ("trust", ONE_AI, "block", "settlement", True),
    ("trust boundary", None, None, "settlement", True),
    ("unknown", ONE_AI, "block", "settlement", True),
    (None, None, None, "settlement", True),
    ("trust boundary", ONE_AI, "pass", "signoff", False),
    (None, ONE_AI, "pass", "signoff", False),
    ("plain", ONE_AI, "pass", "signoff", False),
    ("plain", POLICY_OFF, None, "disabled", False),
    pytest.param("plain", None, None, "disabled", False, id="global-review-off-no-orchestration"),
])
def test_confirm_milestone_group_from_feature(tmp_path, monkeypatch, capsys, tier, config, evidence, kind, words):
    from specy_road.orchestration.records.decisions import committed_decisions

    root = make_milestone_repo(tmp_path, orchestration=ONE_AI if config == POLICY_OFF else config)
    if config == POLICY_OFF:
        assert "M2" in held_milestones(root, load_roadmap(root)["nodes"])
        commit_file(root, "roadmap/orchestration.yaml", POLICY_OFF, "Disable milestone review")
    global_review_off = config is None and kind == "disabled"
    if global_review_off:
        workflow = "roadmap/git-workflow.yaml"
        policy = yaml.safe_load((root / workflow).read_text())
        policy["require_implementation_review_before_finish"] = False
        commit_file(root, workflow, yaml.safe_dump(policy), "Disable implementation review")
        assert not (root / "roadmap/orchestration.yaml").exists()
        assert not list(reviews_dir(root, "M2").glob("REVIEW-*"))
    nodes = load_json_chunk(chunk_path(root))
    for n in nodes:
        path = root / n["planning_dir"]
        if n["id"] != "M2.2" or tier is not None:
            label = "trust" if n["id"] == "M2" else (tier if n["id"] == "M2.2" else "plain")
            path.write_text(path.read_text() + f"\n## Tier\n\n{label}\n")
    git(root, "add", "--", "planning")
    git(root, "commit", "-qm", "set reviewed tiers")
    tip = git(root, "rev-parse", "dev")
    if evidence:
        _review(root, verdict=evidence)
    feature = tmp_path / "other checkout"
    git(root, "worktree", "add", "-qb", "other", str(feature))
    # The uncommitted sheet is not the tier represented by the offer.
    (feature / nodes[1]["planning_dir"]).write_text("## Tier\ntrust boundary\n")
    args = ["M2", "--repo-root", str(feature)]
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    if words:
        monkeypatch.setattr("builtins.input", lambda _: "accept")
        assert cli.run(["approve-implementation", *args]) == 1
        assert git(root, "rev-parse", "dev") == tip and _statuses(root)["M2"] != "Complete"
        assert not committed_decisions(root, tip)["entries"]
        assert "words" in capsys.readouterr().err
    response = "accept I accept this shortfall" if words else "accept" if kind == "settlement" else "y"
    monkeypatch.setattr("builtins.input", lambda _: response)
    assert cli.run(["approve-implementation", *args]) == 0
    entry, = committed_decisions(root, "dev")["entries"]
    assert entry["approval"]["action"] == "milestone-outcome"
    item, = entry["approval"]["request"]["items"]
    assert item["effect"]["disposition"] == kind
    assert item["effect"]["candidate"] == tip and item["effect"]["closures"] == ["M2"]
    tiers = [r["tier"] for r in item["material"]["descendants"]]
    assert tiers == ["plain", "trust boundary" if tier in ("trust", "trust boundary") else
                    "unreadable" if tier in (None, "unknown") else tier]
    assert item["material"]["words_required"] is words
    assert _statuses(root)["M2"] == "Complete" and git(root, "rev-parse", "dev^") == tip
    assert git(feature, "rev-parse", "HEAD") == tip
    if kind == "disabled":
        assert item["material"]["milestone_full_review"] is global_review_off
        assert item["material"]["review_required"] is (not global_review_off)
        assert entry["approval"]["quote"] == "y"
        assert "full review disabled" in capsys.readouterr().out
        assert item["material"]["evidence"] == item["material"]["approvals"] == []
    if kind != "settlement":
        assert item["effect"]["blocks"] == [] and item["effect"]["shortfall"] == 0
    assert "roadmap/decisions.yaml" in git(root, "diff", "--name-only", tip, "dev")
    published = git(root, "rev-parse", "dev")
    assert cli.run(["approve-implementation", *args]) == 0
    assert git(root, "rev-parse", "dev") == published


@pytest.mark.parametrize("alter", ["parent advanced", "writer skipped target", "extra node", "extra path", "dirty chunk"])
def test_changed_milestone_proposal_refuses_without_publication(tmp_path, monkeypatch, capsys, alter):
    from specy_road import finish_ancestor_rollup
    from specy_road.orchestration.records.decisions import committed_decisions

    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    _review(root)
    feature = tmp_path / "other checkout"
    git(root, "worktree", "add", "-qb", "another", str(feature))
    original = finish_ancestor_rollup.complete_reviewed_milestone
    tip = git(root, "rev-parse", "dev")

    def bad_writer(project, nid, **options):
        if alter == "writer skipped target":
            return []
        changed = original(project, nid, **options)
        if alter == "extra node":
            set_status(project, "M2.1", "In Progress")
        else:
            (project / "unexpected").write_text("outside the proposal")
        return changed

    def confirm(_):
        nonlocal tip
        if alter == "parent advanced":
            tip = commit_file(root, "other.txt", "unrelated", "Advance integration")
        elif alter == "dirty chunk":
            with chunk_path(root).open("a") as chunk:
                chunk.write("\n")
        else:
            monkeypatch.setattr(finish_ancestor_rollup, "complete_reviewed_milestone", bad_writer)
        return "y"

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", confirm)
    assert cli.run(["approve-implementation", "M2", "--repo-root", str(feature)]) == 1
    if alter == "dirty chunk":
        report = capsys.readouterr()
        assert str(root) in report.err + report.out and "roadmap/phases/M2.json" in report.err + report.out
        assert chunk_path(root).read_text().endswith("\n\n")
    assert git(root, "rev-parse", "dev") == tip and not committed_decisions(root, tip)["entries"]
    assert _statuses(root)["M2"] == "Not Started" and _statuses(root)["M2.1"] == "Complete"


@pytest.mark.parametrize("state", ["unfinished leaf", "nested hold", "missing sheet", "signed shortfall"])
def test_excluded_or_unreadable_descendant_in_milestone_offer(tmp_path, capsys, state):
    from specy_road.roadmap_chunk_utils import write_json_chunk

    root = make_milestone_repo(tmp_path, orchestration=ONE_AI)
    nodes = load_json_chunk(chunk_path(root))
    inner = nodes[1]
    if state == "signed shortfall":
        (root / "roadmap/orchestration.yaml").write_text(ONE_AI + "policy: {signed_reviews: true}\n")
    elif state == "missing sheet":
        git(root, "rm", inner["planning_dir"])
    elif state == "unfinished leaf":
        set_status(root, inner["id"], "In Progress")
    else:
        child = dict(inner, id="M2.1.1", parent_id="M2.1", node_key="50000000-0000-4000-8000-000000000004")
        inner.update(type="milestone", status="In Progress")
        nodes.append(child)
        write_json_chunk(chunk_path(root), nodes)
    git(root, "add", "--", "roadmap")
    git(root, "commit", "-qm", "Set committed descendant state")
    tip = git(root, "rev-parse", "dev")
    cli.run(["review", "status", "M2", "--json", "--repo-root", str(root)])
    captured = capsys.readouterr()
    report = captured.out + captured.err
    if state == "missing sheet":
        assert '"tier": "unreadable"' in report and '"words_required": true' in report
    else:
        cause = {"unfinished leaf": "unfinished leaves", "nested hold": "nested milestone M2.1 is held",
                 "signed shortfall": "need 1 reviews at this commit, have 0"}[state]
        assert cause in report
    assert git(root, "rev-parse", "dev") == tip and _statuses(root)["M2"] == "Not Started"


@pytest.mark.parametrize(("selection", "parent_first"), [
    (("M2.1",), True), (("M2.1", "M2"), True), (("M2.1", "M2"), False),
])
def test_selected_milestone_authors_displayed_ancestor_in_same_commit(tmp_path, monkeypatch, selection, parent_first):
    from specy_road.orchestration.records.decisions import committed_decisions
    from specy_road.roadmap_chunk_utils import write_json_chunk

    root = make_milestone_repo(tmp_path, orchestration=POLICY_OFF)
    nodes = load_json_chunk(chunk_path(root))
    phase, first, last = nodes
    if not parent_first:
        original_sheet = root / phase["planning_dir"]
        later_key = "50000000-0000-4000-8000-000000000005"
        phase["planning_dir"] = phase["planning_dir"].replace(phase["node_key"], later_key)
        phase["node_key"] = later_key
        original_sheet.rename(root / phase["planning_dir"])
    mid = dict(first, type="milestone", status="In Progress", title="Reviewed milestone")
    a = dict(first, id="M2.1.1", node_key="50000000-0000-4000-8000-000000000004", parent_id=mid["id"])
    b = dict(last, id="M2.1.2", parent_id=mid["id"])
    for child in (a, b):
        sheet = f"planning/{child['id']}_{child['codename']}_{child['node_key']}.md"
        (root / sheet).write_text((root / child["planning_dir"]).read_text())
        child["planning_dir"] = sheet
    mid.pop("codename")
    old_sheet = root / mid["planning_dir"]
    mid["planning_dir"] = mid["planning_dir"].replace("_alpha_", "_unnamed_")
    old_sheet.rename(root / mid["planning_dir"])
    (root / last["planning_dir"]).unlink()
    write_json_chunk(chunk_path(root), [phase, mid, a, b])
    git(root, "add", "--", "roadmap", "planning")
    git(root, "commit", "-qm", "Group landed leaves beneath a reviewed milestone")
    tip = git(root, "rev-parse", "dev")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert cli.run(["approve-implementation", *selection, "--repo-root", str(root)]) == 0
    entries = committed_decisions(root, "dev")["entries"]
    assert {entry["node"] for entry in entries} == set(selection)
    assert len({entry["approval"]["request_digest"] for entry in entries}) == 1
    for entry in entries:
        expected = ["M2.1", "M2"] if entry["node"] == "M2.1" else ["M2"]
        assert entry["approval"]["effect"]["closures"] == expected
    assert git(root, "rev-parse", "dev^") == tip and set(_statuses(root).values()) == {"Complete"}


def test_earlier_group_publication_stales_later_milestone_in_same_invocation(tmp_path, monkeypatch, capsys):
    from specy_road.orchestration.records.decisions import committed_decisions

    root = milestone_repo(tmp_path, land=True, held=2, publish=False)
    commit_file(root, "roadmap/orchestration.yaml", ONE_AI, "chore(rm-m3-1): register as in-progress")
    tip = git(root, "rev-parse", "dev")
    _review(root, node="M2")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    answers = iter(["y", "accept I accept the missing review"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert cli.run(["approve-implementation", "M3", "M2", "--repo-root", str(root)]) == 1
    entries = committed_decisions(root, "dev")["entries"]
    assert [e["node"] for e in entries] == ["M2"] and git(root, "rev-parse", "dev^") == tip
    assert _statuses(root)["M2"] == "Complete" and _statuses(root)["M3"] == "Not Started"
    out = capsys.readouterr()
    assert "M3" in out.err and ("changed" in out.err or "advanced" in out.err)
