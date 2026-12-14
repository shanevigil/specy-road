"""M14.1: approvals never carry across unreviewed changes in a sibling repository."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from tests.support import REPO
from tests.support.extracted.delta_review import file as file_delta_review, fix_round
from tests.support.extracted.worker_repos import nested_project
from tests.support.review import NODE, commit_file, make_review_repo, review_text, git
from tests.support.same.run_review_cli_5df07e4aaa50 import run_review_cli
from tests.review_delegate_helpers import handoff_status_node
from tests.support.extracted.review_cli import ONE_AI
from tests.support.extracted.review_override import ROSTER
from tests.support.cli import run_cli

from specy_road.bundled_scripts import validate_roadmap
from specy_road.init_project import run_init_project
from specy_road.review_override import policy_line
from specy_road.review_files import load_ready, load_review, render_front_matter, review_path, reviews_dir
from specy_road.review_gate import evaluate_gate
from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.review_target import reviewed_commit
from specy_road.sibling_repos import sibling_repos
from tests.support.same.gate_9f3572d00caf import gate


def _glob_escaped(rel: str) -> str:
    """``rel`` as a ``.gitignore`` pattern that matches only itself."""
    return "".join(f"\\{c}" if c in "[]*?" else c for c in rel)


def _sibling(repo: Path, rel: str = "app", ignore: bool = True) -> Path:
    """A separate git repository at ``rel`` under ``repo``, with one commit; ignored by ``repo`` by default."""
    sib = repo / rel
    sib.mkdir(parents=True)
    git(sib, "init", "-q", "-b", "main")
    git(sib, "config", "user.email", "t@e.com")
    git(sib, "config", "user.name", "T")
    commit_file(sib, "code.py", "x = 1\n", "sibling code")
    if ignore:
        with (repo / ".gitignore").open("a", encoding="utf-8") as f:
            f.write(f"{_glob_escaped(rel)}/\n")
        commit_file(repo, ".gitignore", (repo / ".gitignore").read_text(), "ignore sibling")
    return sib


def _approve(repo: Path, model: str, **extra) -> str:
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    commit = git(repo, "rev-parse", "HEAD")
    (d / f"REVIEW-{model}.md").write_text(review_text(commit, model=model, **extra))
    return commit


def notes_file(repo: Path, model: str = "opus") -> Path:
    """Reviewer notes for ``model`` at ``HEAD``, outside the repository, for ``review record --file``."""
    p = repo.parent / f"notes-{model}.md"
    p.write_text(review_text(git(repo, "rev-parse", "HEAD"), model=model))
    return p


def _node_zones(repo: Path, *zones: str) -> None:
    """Commit the node zones while retaining the original, separately committed claim."""
    path = "roadmap/phases/M1.json"
    doc = json.loads((repo / path).read_text())
    doc["nodes"][0]["touch_zones"] = list(zones)
    commit_file(repo, path, json.dumps(doc), "set node touch zones")


def test_lists_siblings_with_head_and_dirty_and_skips_tracked_configured_and_deep(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    app = _sibling(repo, "app")
    lib = _sibling(repo, "libs/core", ignore=False)       # untracked, not ignored: still a sibling
    _sibling(repo, "a/b/too-deep")                       # three directories down: not searched
    _sibling(repo, "work/side")                          # runtime state: never searched
    _sibling(repo, "vendor/nested")                      # configured below: not a sibling
    commit_file(repo, "roadmap/git-workflow.yaml", (repo / "roadmap/git-workflow.yaml").read_text()
                + "nested_repos: [vendor/nested]\n", "configure nested")
    (lib / "code.py").write_text("x = 2\n")
    got = sibling_repos(repo)
    assert [(s.path, s.head, s.dirty) for s in got] == [
        ("app", git(app, "rev-parse", "HEAD"), False), ("libs/core", git(lib, "rev-parse", "HEAD"), True)]
    assert sibling_repos(tmp_path) == []                 # not a git checkout


def test_reported_case_sibling_code_and_root_summary_only_does_not_carry(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    sib = _sibling(repo)
    commit_file(repo, NODE["planning_dir"],
                "# M1.1 Thing\n\n## Tier\n\ntrust boundary: the gate\n\n## Intent\n\nDo the thing.\n\n## References\n",
                "tier")
    approved = _approve(repo, "opus")
    assert gate(repo).passed
    commit_file(sib, "code.py", "x = 'unreviewed'\n", "rework in sibling only")
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n\nReworked.\n", "summary only")
    g = gate(repo)
    assert not g.passed and not g.bookkeeping_carry and len(g.stale) == 1
    st = handoff_status_node(repo, capsys)
    assert not st["policy_met"]
    assert run_review_cli("handoff", "status", "M1.1", "--repo-root", str(repo)) == 1
    assert "still count" not in st["policy"]
    assert (f"opus's pass at {approved[:12]} is stale: sibling repositories app are present and "
            "nested_repos does not configure them") in st["policy"]


def test_status_withholds_fix_of_carry_with_an_unrelated_sibling(tmp_path: Path, capsys) -> None:
    repo, reviewed, fix = fix_round(tmp_path)
    assert fix != reviewed
    file_delta_review(repo, "sol", fix)
    args = ("review", "status", "M1.1", "--json", "--repo-root", str(repo))
    capsys.readouterr()
    assert run_review_cli(*args) == 0
    assert json.loads(capsys.readouterr().out)["nodes"][0]["policy_met"]
    _sibling(repo, "personal", ignore=False)
    assert run_review_cli(*args) == 1
    status = json.loads(capsys.readouterr().out)["nodes"][0]
    assert status["commit"] == fix and not status["policy_met"]
    assert [review["model"] for review in status["reviews"]] == ["sol"]
    assert "sibling repositories" in status["policy"]


def _record_sibling_evidence(repo: Path, expected: dict[str, str]) -> None:
    assert _cli_code(repo, "ready", "M1.1", "--model", "executor", "--verify", "true=0") == 0
    ready = load_ready(reviews_dir(repo, "M1.1") / "READY-executor.md", "M1.1")
    assert ready.data["sibling_heads"] == expected
    for model in ("opus", "gpt"):
        assert _cli_code(repo, "review", "record", "M1.1", "--model", model, "--verdict", "approve",
                         "--file", str(notes_file(repo, model))) == 0
        rec = load_review(review_path(repo, "M1.1", model))
        assert rec.ok, rec.errors
        assert rec.data["sibling_heads"] == expected


def test_recorded_sibling_heads_must_still_hold_at_the_same_root_commit(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=THREE_AI)
    sheet = NODE["planning_dir"]
    commit_file(repo, sheet, (repo / sheet).read_text() + "\n## Tier\n\ntrust boundary: the gate\n", "tier")
    _node_zones(repo, "src", "app")
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "clone", "-q", ".", "app")
    sib = repo / "app"
    git(sib, "config", "user.name", "T")
    git(sib, "config", "user.email", "t@e.com")
    git(sib, "worktree", "add", "-q", "--detach", str(repo / "foreign"))
    git(repo, "worktree", "add", "-q", "--detach", "own")
    expected = {"app": head, "foreign": head}
    _record_sibling_evidence(repo, expected)
    assert _status_met(repo)
    (sib / "code.py").write_text("x = 'dirty'\n")
    assert not _status_met(repo)
    commit_file(sib, "code.py", "x = 'moved'\n", "sibling moves")
    assert not _status_met(repo)
    result = gate(repo)
    assert len(result.stale) == 2
    assert "app" in policy_line(result) and "HEAD" in policy_line(result)
    git(sib, "checkout", "-q", "--detach", head)
    assert _status_met(repo)
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    assert not _status_met(repo)


def _change_siblings(repo: Path, change: str) -> None:
    sib = repo / "app"
    if change == "added":
        _sibling(repo, "libs/new", ignore=False)
    elif change == "dirty":
        (sib / "code.py").write_text("dirty\n")
    elif change == "removed":
        shutil.rmtree(sib)
    elif change == "moved":
        commit_file(sib, "code.py", "x = 'moved'\n", "sibling moves")
    elif change == "renamed":
        sib.rename(repo / "app2")


@pytest.mark.parametrize("root", ["same", "summary-only"])
@pytest.mark.parametrize("change", ["unchanged", "added", "dirty", "removed", "moved", "renamed"])
@pytest.mark.parametrize("zone", ["app/src.py", "app2"])
def test_an_approval_counts_only_while_the_recorded_sibling_map_holds(
    tmp_path: Path, capsys, change: str, root: str, zone: str
) -> None:
    """At the reviewed SHA only covered app changes stale the pass. At a later SHA carry is conservative."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _sibling(repo)
    _node_zones(repo, zone)
    assert run_review_cli("review", "record", "M1.1", "--model", "opus", "--verdict", "pass",
                          "--file", str(notes_file(repo)), "--repo-root", str(repo)) == 0
    approved = git(repo, "rev-parse", "HEAD")
    assert gate(repo).passed
    _change_siblings(repo, change)
    candidate = approved
    if root == "summary-only":
        candidate = commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
        assert candidate != approved
    # Renaming app to app2 newly covers a repository for which the pass has no HEAD.
    unchanged = change != "renamed" if zone == "app2" else change in {"unchanged", "added"}
    counts = root == "same" and unchanged
    capsys.readouterr()
    run_review_cli("review", "status", "M1.1", "--json", "--repo-root", str(repo))
    status = json.loads(capsys.readouterr().out)["nodes"][0]
    assert status["policy_met"] is counts and status["commit"] == candidate
    g = gate(repo)
    assert g.passed is counts and len(g.stale) == (0 if counts else 1) and not g.bookkeeping_carry
    if not counts:
        assert f"opus's pass at {approved[:12]} is stale" in policy_line(g)


@pytest.mark.parametrize(("change", "cause"), [
    ("moved", "HEAD"), ("dirty", "uncommitted"), ("removed", "missing"),
    ("unreadable-status", "status"), ("unreadable-head", "HEAD"), ("missing-head", "HEAD"),
    ("historical", "provenance"),
])
def test_covered_evidence_from_both_checkouts_preserves_the_block(tmp_path: Path, capsys, change: str,
                                                                 cause: str) -> None:
    top, project = nested_project(tmp_path, TWO_AI)
    _node_zones(project, "sr/app/src.py")
    sib = _sibling(project)
    reviewed = git(project, "rev-parse", "HEAD")
    git(top, "worktree", "add", "-q", str(tmp_path / "integration"), "dev")
    integration = tmp_path / "integration" / "sr"
    for model, verdict in (("opus", "pass"), ("gpt", "block")):
        notes = notes_file(project, model)
        notes.write_text(review_text(reviewed, model=model, verdict=verdict,
                                     a1="fail" if verdict == "block" else "pass"))
        assert run_review_cli("review", "record", "M1.1", "--model", model, "--verdict", verdict,
                              "--file", str(notes), "--repo-root", str(project)) == 0
    assert [item.model for item in gate(project).approvals] == ["opus"]
    record_path = review_path(project, "M1.1", "opus")
    if change == "unreadable-status":
        (sib / ".git" / "index").write_bytes(b"invalid Git index")
    elif change == "unreadable-head":
        git(sib, "update-ref", "-d", "HEAD")
    elif change in {"historical", "missing-head"}:
        record = load_review(record_path)
        key = "sibling_checkout" if change == "historical" else "sibling_heads"
        del record.data[key]
        if change == "historical":
            record.data["verdict"] = "approve"
        record_path.write_text(render_front_matter(record.data, record.body))
    else:
        _change_siblings(project, change)
    original = record_path.read_bytes()
    for checkout in (integration, project):
        for command in ("list", "status"):
            args = ("review", command, "M1.1", "--repo-root", str(checkout))
            capsys.readouterr()
            run_review_cli(*args, "--json")
            payload = json.loads(capsys.readouterr().out)
            records = payload.get("records", payload)["reviews"]
            positive = next(r for r in records if r["file"] == "REVIEW-opus.md")
            assert positive["stale"], positive
            reason = positive["reason"]
            for term in ("app", cause, "re-review", "touch_zones", "roadmap/git-workflow.yaml", "nested_repos"):
                assert term.lower() in reason.lower(), reason
            if command == "status":
                node = payload["nodes"][0]
                assert not node["policy_met"] and node["commit"] == reviewed
                assert [(r["model"], r["verdict"]) for r in node["reviews"]] == [("gpt", "block")]
            run_review_cli(*args)
            lines = capsys.readouterr().out.splitlines()
            assert any("REVIEW-opus.md" in line and reason in line for line in lines)
    assert record_path.read_bytes() == original


def test_a_record_without_sibling_heads_carries_when_no_sibling_remains(tmp_path: Path) -> None:
    """The legacy rule: no recorded map is not checked, and with no siblings left the summary-only carry applies."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    _sibling(repo)
    commit_file(repo, NODE["planning_dir"],
                "# M1.1 Thing\n\n## Tier\n\ntrust boundary: the gate\n\n## Intent\n\nDo the thing.\n\n## References\n",
                "tier")
    _approve(repo, "opus")
    shutil.rmtree(repo / "app")
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    g = gate(repo)
    assert g.passed and g.bookkeeping_carry


@pytest.mark.parametrize("empty_zones", [False, True])
def test_a_record_without_sibling_heads_counts_only_at_the_same_root_commit(tmp_path: Path, empty_zones: bool) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    sib = _sibling(repo)
    if empty_zones:
        _node_zones(repo)
        rel = "roadmap/registry.yaml"
        claim = yaml.safe_load((repo / rel).read_text())
        claim["entries"][0]["touch_zones"] = []
        commit_file(repo, rel, yaml.safe_dump(claim), "clear claim zones")
    _approve(repo, "opus")
    commit_file(sib, "code.py", "x = 'moved'\n", "sibling moves")
    assert gate(repo).passed                            # no recorded heads: unrelated app is outside the effective zones
    commit_file(repo, NODE["planning_dir"], "# M1.1 Thing\n\n## Intent\n\nNew.\n\n## References\n", "sheet")
    assert not gate(repo).passed


def test_ready_writes_sibling_heads(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    sib = _sibling(repo)
    assert run_review_cli("ready", "M1.1", "--model", "opus", "--verify", "true=0", "--repo-root", str(repo)) == 0
    r = load_ready(reviews_dir(repo, "M1.1") / "READY-opus.md", "M1.1", "feature/rm-thing")
    assert r.ok, r.errors
    assert r.data["sibling_heads"] == {"app": git(sib, "rev-parse", "HEAD")}


def test_ready_without_siblings_writes_no_sibling_heads(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_AI)
    sheet = NODE["planning_dir"]
    commit_file(repo, sheet, (repo / sheet).read_text() + "\n## Tier\n\ntrust boundary: the gate\n", "tier")
    _node_zones(repo, "src", "own")
    git(repo, "worktree", "add", "-q", "--detach", "own")
    assert run_review_cli("ready", "M1.1", "--model", "executor", "--verify", "true=0", "--repo-root", str(repo)) == 0
    assert "sibling_heads" not in load_ready(reviews_dir(repo, "M1.1") / "READY-executor.md", "M1.1").data
    _approve(repo, "opus", sibling_heads={"own": git(repo, "rev-parse", "HEAD")})
    historical = review_path(repo, "M1.1", "opus")
    original = historical.read_bytes()
    assert not _status_met(repo)
    assert _cli_code(repo, "review", "record", "M1.1", "--model", "gpt", "--verdict", "approve",
                     "--file", str(notes_file(repo, "gpt"))) == 0
    assert "sibling_heads" not in load_review(review_path(repo, "M1.1", "gpt")).data
    git(repo / "own", "checkout", "-q", "HEAD^")
    (repo / "own" / "dirty").touch()
    assert _status_met(repo)
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    assert _status_met(repo) and gate(repo).bookkeeping_carry
    assert historical.read_bytes() == original


TWO_AI = """version: 1
policy: {reviewers_required: 1}
roster:
  - {id: human, family: human, roles: [coordinator, reviewer]}
  - {id: opus, family: anthropic, roles: [reviewer]}
  - {id: gpt, family: openai, roles: [reviewer]}
"""


def test_policy_line_lists_each_approval_and_marks_a_carried_one(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=TWO_AI)
    commit_file(repo, NODE["planning_dir"],
                "# M1.1 Thing\n\n## Tier\n\ntrust boundary: the gate\n\n## Intent\n\nDo the thing.\n\n## References\n",
                "tier")
    old = _approve(repo, "opus")
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    new = _approve(repo, "gpt")
    g = gate(repo)
    assert g.passed and g.bookkeeping_carry
    line = (f"2/1 reviews (gpt@{new[:12]}, opus@{old[:12]} carried from an older commit), 0 block(s): met; "
            "passing reviews still count")
    assert policy_line(g).startswith(line)
    assert handoff_status_node(repo, capsys)["policy"].startswith(line)
    assert run_review_cli("handoff", "status", "M1.1", "--repo-root", str(repo)) == 0
    assert f"  policy: {line}" in capsys.readouterr().out


def test_review_record_prints_the_same_policy_line(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    capsys.readouterr()
    assert run_review_cli("review", "record", "M1.1", "--model", "opus", "--verdict", "approve",
                "--file", str(notes_file(repo)), "--repo-root", str(repo)) == 0
    head = git(repo, "rev-parse", "HEAD")
    assert f"policy: 1/1 reviews (opus@{head[:12]}), 0 block(s): met" in capsys.readouterr().out


def test_strict_validation_accepts_a_linked_project_worktree(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "dev")
    assert run_init_project(tmp_path) == 0
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=T", "-c", "user.email=t@e.com", "commit", "-qm", "project")
    git(tmp_path, "worktree", "add", "--detach", "own")
    result = run_cli(["validate", "--strict", "--repo-root", str(tmp_path)], cwd=tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("siblings", [0, 2])
def test_validate_warns_once_naming_the_siblings(tmp_path: Path, capsys, siblings: int) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    for rel in ("app", "libs/core")[:siblings]:
        _sibling(repo, rel)
    capsys.readouterr()
    validate_roadmap.validate_at(repo, auto_heal=False)
    lines = [ln for ln in capsys.readouterr().err.splitlines() if "not configured in nested_repos" in ln]
    if siblings:
        assert len(lines) == 1
        assert "(app, libs/core)" in lines[0] and "docs/git-workflow.md" in lines[0] and "nested_repos" in lines[0]
    else:
        assert lines == []


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("mixed", [False, True])
def test_ignored_container_only_hides_the_validation_warning(tmp_path: Path, nested: bool, mixed: bool) -> None:
    repo = nested_project(tmp_path, THREE_AI)[1] if nested else make_review_repo(tmp_path, orchestration=THREE_AI)
    sheet = NODE["planning_dir"]
    commit_file(repo, sheet, (repo / sheet).read_text() + "\n## Tier\n\ntrust boundary: the gate\n", "tier")
    commit_file(repo, ".gitignore", (repo / ".gitignore").read_text() + "cache/\nvisible/\n!visible/\nreference/\n",
                "ignore containers and reference")
    paths = ["cache/tool", "reference", "visible/api"] if mixed else ["cache/tool"]
    heads = {rel: git(_sibling(repo, rel, ignore=False), "rev-parse", "HEAD") for rel in paths}
    result = run_cli(["validate", "--repo-root", str(repo)], cwd=repo)
    warnings = [line for line in result.stderr.splitlines() if "not configured in nested_repos" in line]
    members = [line.split("(", 1)[1].split(")", 1)[0] for line in warnings]
    assert members == (["reference, visible/api"] if mixed else [])
    _record_sibling_evidence(repo, heads)
    assert _status_met(repo)
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    assert not _status_met(repo)


@pytest.mark.parametrize("name, tracked", [("app[1]", "app1"), ("app*", "appx/kept.txt"), ("app?", "appz"),
                                           ("[ab]", "a")])
def test_a_sibling_named_with_glob_characters_beside_a_tracked_match(tmp_path: Path, capsys, name: str,
                                                                     tracked: str) -> None:
    """A tracked path the sibling's name would match as a glob does not hide the sibling (F1, fix round 3)."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    commit_file(repo, tracked, "tracked\n", "a tracked path the name matches as a glob")
    sib = _sibling(repo, name)
    assert [(s.path, s.head) for s in sibling_repos(repo)] == [(name, git(sib, "rev-parse", "HEAD"))]
    assert run_review_cli("review", "record", "M1.1", "--model", "opus", "--verdict", "approve",
                          "--file", str(notes_file(repo)), "--repo-root", str(repo)) == 0
    assert load_review(review_path(repo, "M1.1", "opus")).data["sibling_heads"] == {name: git(sib, "rev-parse", "HEAD")}
    capsys.readouterr()
    validate_roadmap.validate_at(repo, auto_heal=False)
    lines = [ln for ln in capsys.readouterr().err.splitlines() if "not configured in nested_repos" in ln]
    assert len(lines) == 1 and f"({name})" in lines[0]
    commit_file(sib, "code.py", "x = 'unreviewed'\n", "rework in sibling only")
    commit_file(repo, "work/implementation-summary-M1.1.md", "# Summary\n", "summary only")
    g = gate(repo)
    assert not g.passed and len(g.stale) == 1


def test_a_tracked_and_ignored_directory_repository_is_a_sibling(tmp_path: Path) -> None:
    """A1's 'ignores or does not track': a directory the root tracked, then made its own repository and ignored."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    commit_file(repo, "app/.keep", "", "tracked before it became a repository")
    git(repo / "app", "init", "-q", "-b", "main")
    commit_file(repo, ".gitignore", (repo / ".gitignore").read_text() + "app/\n", "ignore it")
    assert git(repo, "ls-files", "app")                  # the root still tracks a path there
    assert [s.path for s in sibling_repos(repo)] == ["app"]


def test_a_seven_character_legacy_commit_shows_twelve_characters(tmp_path: Path, capsys) -> None:
    """A counted record whose commit is abbreviated is resolved before the policy line shows it (F2, fix round 3)."""
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    full = git(repo, "rev-parse", "HEAD")
    _approve(repo, "opus")
    p = review_path(repo, "M1.1", "opus")
    p.write_text(p.read_text().replace(full, full[:7]))
    g = gate(repo)
    assert g.passed
    assert policy_line(g).startswith(f"1/1 reviews (opus@{full[:12]}), 0 block(s): met")
    assert handoff_status_node(repo, capsys)["policy"].startswith(f"1/1 reviews (opus@{full[:12]})")


def test_a_record_whose_commit_does_not_resolve_says_so(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=ONE_AI)
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True, exist_ok=True)
    (d / "REVIEW-opus.md").write_text(review_text("deadbee", model="opus"))
    g = gate(repo)
    assert not g.passed and len(g.stale) == 1
    assert "opus's pass at deadbee (not a commit in this repository) is stale: re-review" in policy_line(g)


# --- mark-implementation-reviewed's own stamp does not move the commit under review ---

STAMP = "chore(rm-thing): mark implementation reviewed"
REGISTER = "chore(rm-thing): register as in-progress"


def _registry_commit(repo: Path, subject: str) -> str:
    """A commit changing only ``roadmap/registry.yaml``, with ``subject``."""
    reg = repo / "roadmap" / "registry.yaml"
    return commit_file(repo, "roadmap/registry.yaml", reg.read_text() + f"# {subject}\n", subject)


def _merge(repo: Path, subject: str = "merge dev") -> str:
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "other.txt", "dev moves on\n", "dev moves on")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-ff", "-m", subject, "dev")
    return git(repo, "rev-parse", "HEAD")


def _target(repo: Path, base: str | None) -> str | None:
    return reviewed_commit(repo, "feature/rm-thing", base, "thing")


def _on_integration(repo: Path) -> list[tuple]:
    reg = _registry_commit(repo, REGISTER)
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, STAMP)
    return [(_target(repo, reg), reg)]


def _on_branch(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    reg = _registry_commit(repo, REGISTER)
    before = _target(repo, base)
    _registry_commit(repo, STAMP)
    return [(before, reg), (_target(repo, base), reg)]


def _hand_edit(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, REGISTER)
    edit = _registry_commit(repo, "hand edit to the registry")
    _registry_commit(repo, STAMP)
    return [(_target(repo, base), edit)]


def _real_commit(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, REGISTER)
    real = commit_file(repo, "src/a.py", "print('a')\n", "impl")
    _registry_commit(repo, STAMP)
    return [(_target(repo, base), real)]


def _merge_and_empty(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, REGISTER)
    merge = _merge(repo)
    git(repo, "commit", "-q", "--allow-empty", "-m", "empty")
    _registry_commit(repo, STAMP)
    return [(_target(repo, base), merge)]


def _merge_with_stamp_subject(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, REGISTER)
    merge = _merge(repo, STAMP)
    return [(_target(repo, base), merge)]


def _other_leaf_stamp(repo: Path) -> list[tuple]:
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    _registry_commit(repo, REGISTER)
    other = _registry_commit(repo, "chore(rm-other): mark implementation reviewed")
    return [(_target(repo, base), other)]


def _window_without_base(repo: Path) -> list[tuple]:
    git(repo, "checkout", "-q", "-b", "feature/rm-thing")
    commit_file(repo, "src/a.py", "print('a')\n", "impl, below the window")
    for i in range(20):
        below = _registry_commit(repo, f"registry edit {i}")
    _registry_commit(repo, STAMP)
    return [(_target(repo, None), below)]


CASES = [_on_integration, _on_branch, _hand_edit, _real_commit, _merge_and_empty,
         _merge_with_stamp_subject, _other_leaf_stamp, _window_without_base]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.__name__.strip("_"))
def test_the_leaf_s_own_trailing_mark_stamp_is_dropped_first(tmp_path: Path, case) -> None:
    """reviewed_commit names the commit each case expects, with the leaf's codename."""
    repo = tmp_path / "r"
    (repo / "roadmap").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "dev")
    git(repo, "config", "user.email", "t@e.com")
    git(repo, "config", "user.name", "T")
    commit_file(repo, "roadmap/registry.yaml", "version: 1\nentries: []\n", "graph")
    for got, want in case(repo):
        assert got == want


THREE_AI = TWO_AI.replace("reviewers_required: 1", "reviewers_required: 2")


def _registered_leaf(tmp_path: Path, orchestration: str, siblings: bool, *, cover_app: bool = False) -> Path:
    """The claimed leaf with no root commit past its registration.

    ``feature/rm-thing`` restarts from ``dev`` and commits only the registration.
    """
    repo = make_review_repo(tmp_path, orchestration=orchestration)
    git(repo, "checkout", "-q", "dev")
    if siblings:
        _sibling(repo)
    if cover_app:
        _node_zones(repo, "src", "app")
    git(repo, "checkout", "-q", "-B", "feature/rm-thing", "dev")
    _registry_commit(repo, REGISTER)
    return repo


def _cli_code(repo: Path, *argv: str) -> int:
    return run_cli([*argv, "--repo-root", str(repo)], cwd=repo).returncode


def _status_met(repo: Path) -> bool:
    return _cli_code(repo, "review", "status", "M1.1") == 0


def _mark(repo: Path) -> int:
    return _cli_code(repo, "mark-implementation-reviewed", "--yes", "--allow-missing-summary")


def _finish(repo: Path) -> int:
    return _cli_code(repo, "finish-this-task", "--allow-empty-implementation")


@pytest.mark.parametrize("sibling_moves", [False, True])
def test_approvals_at_the_registration_survive_the_mark_stamp(tmp_path: Path, monkeypatch,
                                                              sibling_moves: bool) -> None:
    """Code only in an unconfigured sibling: reviews at the registration outlast the stamp."""
    monkeypatch.setenv("PYTHONPATH", str(REPO))   # finish runs validate/export/digest
    repo = _registered_leaf(tmp_path, THREE_AI, siblings=True, cover_app=True)
    registration = git(repo, "rev-parse", "HEAD")
    for model in ("opus", "gpt"):
        assert run_review_cli("review", "record", "M1.1", "--model", model, "--verdict", "approve",
                              "--file", str(notes_file(repo, model)), "--repo-root", str(repo)) == 0
    assert _status_met(repo)
    if sibling_moves:
        commit_file(repo / "app", "code.py", "x = 'unreviewed'\n", "sibling moves")
        assert not _status_met(repo)
        assert (_mark(repo), _finish(repo)) == (1, 1)
        return
    assert _mark(repo) == 0 and git(repo, "log", "-1", "--format=%s") == STAMP
    assert _status_met(repo)
    commits = {m: load_review(review_path(repo, "M1.1", m)).data["commit"] for m in ("opus", "gpt")}
    assert commits == {"opus": registration, "gpt": registration}
    assert _finish(repo) == 0


@pytest.mark.parametrize("extra", ["claim", "mode", "subject-only", "invalid-date"])
def test_an_unverified_stamp_stales_approvals(tmp_path: Path, extra: str) -> None:
    repo = _registered_leaf(tmp_path, THREE_AI, siblings=True)
    for model in ("opus", "gpt"):
        _approve(repo, model)
    assert _mark(repo) == 0
    registry = repo / "roadmap/registry.yaml"
    if extra == "claim":
        registry.write_text(registry.read_text().replace("  - src", "  - docs"))
    elif extra == "mode":
        registry.chmod(0o755)
    elif extra == "invalid-date":
        text = registry.read_text()
        date = next(line for line in text.splitlines() if "implementation_review_at:" in line)
        invalid = "    implementation_review_at: '2026-15-35T00:00:00+00:00'"
        registry.write_text(text.replace(date, invalid))
    git(repo, "add", "roadmap/registry.yaml")
    message = ("-m", STAMP) if extra == "subject-only" else ("--no-edit",)
    git(repo, "commit", "-q", "--amend", *message)
    assert not _status_met(repo)


@pytest.mark.parametrize("source_commit", [False, True])
def test_an_operator_decision_at_the_registration_survives_the_stamp(tmp_path: Path, monkeypatch,
                                                                     source_commit: bool) -> None:
    """Decision recorded from the integration branch, then mark, then finish: no second decision;
    a later source commit still voids the decision."""
    monkeypatch.delenv(ROLE_ENV, raising=False)   # the manual coordinator
    monkeypatch.setenv("PYTHONPATH", str(REPO))
    repo = _registered_leaf(tmp_path, ROSTER, siblings=False)
    git(repo, "checkout", "-q", "dev")
    before = git(repo, "rev-parse", "dev")
    status = run_cli(["review", "status", "M1.1", "--json", "--repo-root", str(repo)], cwd=repo)
    digest = json.loads(status.stdout)["groups"][0]["request_digest"]
    assert _cli_code(repo, "review", "operator-decision", "M1.1", "--decision", "approve",
                     "--session", "chat-7", "--quote", "approved", "--expect", digest) == 0
    # the decision is published on dev by the command itself
    assert git(repo, "rev-parse", "dev^") == before and "approved" in git(repo, "show", "dev:roadmap/decisions.yaml")
    git(repo, "checkout", "-q", "feature/rm-thing")
    if source_commit:
        commit_file(repo, "src/b.py", "print('b')\n", "unreviewed source")
        assert not _status_met(repo)
        assert (_mark(repo), _finish(repo)) == (1, 1)
        return
    assert _status_met(repo)
    assert (_mark(repo), _finish(repo)) == (0, 0)
