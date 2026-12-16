"""F-011: scaffold ships a .gitignore that ignores session-scoped work files."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specy_road.bundled_scripts.upgrade import run_upgrade
from specy_road.init_project import run_init_project
from specy_road.workflow_prefs import summary_ignore_rules, summary_rule_notice


@pytest.mark.parametrize("sub", ["", "sr"])
def test_init_project_ships_a_gitignore(tmp_path: Path, sub: str) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    rc = run_init_project(tmp_path / sub)
    assert rc == 0
    gi = tmp_path / ".gitignore"
    assert gi.is_file(), "init project should write a .gitignore"
    rules = [ln for ln in gi.read_text(encoding="utf-8").splitlines() if ln and not ln.startswith("#")]
    p = f"{sub}/" if sub else ""
    # All of work/ belongs to the tool; the scaffold is re-included, prefix after the `!`.
    expected = [f"{p}work/*", f"!{p}work/README.md", f"!{p}work/.gitkeep", f"!{p}work/*.template.md"]
    assert [r for r in rules if "work/" in r] == expected


def test_a_fresh_clone_holds_the_work_scaffold(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    assert run_init_project(repo) == 0
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "commit", "-qm", "init"], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    for rel in ("README.md", ".gitkeep", "review-record.template.md", "handoff-ready.template.md",
                "implementation-summary.template.md"):
        assert (clone / "work" / rel).is_file(), rel


def test_force_keeps_the_consumers_gitignore(tmp_path: Path) -> None:
    """--force replaced the whole file, dropping the team's own lines (rc1 feedback)."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert run_init_project(tmp_path) == 0
    gi = tmp_path / ".gitignore"
    gi.write_text(gi.read_text(encoding="utf-8") + "\nnode_modules/\n", encoding="utf-8")

    assert run_init_project(tmp_path, force=True) == 0

    text = gi.read_text(encoding="utf-8")
    assert "node_modules/" in text
    assert ".specyrd/cache/" in text


def test_refusal_points_at_upgrade(tmp_path: Path, capsys) -> None:
    assert run_init_project(tmp_path) == 0

    assert run_init_project(tmp_path) == 1

    assert "To upgrade this repo, run specy-road upgrade instead." in capsys.readouterr().err


@pytest.mark.parametrize("prefix", ["", "sr/"])
@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("preference", ["fresh", "omit", "commit", "local"])
def test_a_new_project_keeps_summaries_local_without_a_notice(tmp_path, capsys, prefix, force, preference):
    from tests.support.extracted.agent_ignores import git, write

    git(tmp_path, "init", "-q")
    root = tmp_path / prefix
    if preference != "fresh":
        key = "" if preference == "omit" else f"implementation_summary: {preference}\n"
        write(root, "roadmap/git-workflow.yaml", "version: 1\nintegration_branch: main\nremote: origin\n" + key)
    active = "work/implementation-summary-M1.md"
    archive = "work/done/implementation-summary-M1.md"
    for path in (active, archive):
        write(root, path)
    local = force or preference in ("fresh", "local")
    assert run_init_project(root, force=force, dry_run=True, profiles="none") == 0
    preview = capsys.readouterr().out
    for path in (active, archive):
        assert (f"{prefix}{path} ({prefix}work/*): untracked;" in preview) == local
    assert not (tmp_path / ".gitignore").exists()
    assert run_init_project(root, force=force, profiles="none") == 0
    if local:
        assert summary_ignore_rules(root, ["M1"])
        assert git(root, "check-ignore", "--", active, archive).splitlines() == [active, archive]
    else:
        git(root, "add", "--", active, archive)
        assert set(git(root, "ls-files", "--", active, archive).splitlines()) == {active, archive}
    assert summary_rule_notice(root, ["M1"]) is None


def test_upgrade_prints_the_untrack_command_for_a_file_already_tracked_under_work(tmp_path: Path, capsys) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert run_init_project(tmp_path) == 0
    (tmp_path / ".gitignore").write_text(".specyrd/cache/\n", encoding="utf-8")   # a block that predates work/*
    (tmp_path / "work" / "brief-M1.md").write_text("# brief\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "commit", "-qm", "older project"], check=True)
    capsys.readouterr()

    assert run_upgrade(tmp_path) == 0

    out = capsys.readouterr().out
    assert "work/brief-M1.md (work/*): still tracked" in out
    assert "git rm --cached -- work/brief-M1.md" in out
    tracked = subprocess.run(["git", "-C", str(tmp_path), "ls-files", "work/brief-M1.md"],
                             capture_output=True, text=True, check=True).stdout
    assert tracked.strip() == "work/brief-M1.md"   # printed, never run


@pytest.mark.parametrize(("writer", "mode", "logs"), [
    ("upgrade", "commit", "events"), ("upgrade", "local", "full"),
    ("stubs", "local", "events"), ("pack", "commit", "full"), ("project", "local", "full"),
])
def test_untrack_command_retains_evidence_across_writers(tmp_path, capsys, writer, mode, logs):
    from specy_road.bundled_scripts.upgrade import main as upgrade_main
    from specy_road.managed_block import MARKER_END, MARKER_START
    from specy_road.specyrd_init import run_init
    from tests.support.extracted.agent_ignores import git, write

    git(tmp_path, "init", "-q")
    project = tmp_path / "sr"
    assert run_init_project(project, profiles="none") == 0
    if writer == "project":
        (project / "roadmap/manifest.json").unlink()
    config = project / "roadmap/git-workflow.yaml"
    config.write_text(config.read_text().replace("implementation_summary: local",
                                                 f"implementation_summary: {mode}")
                      + f"\ntrack_worker_logs: {logs}\n")
    write(tmp_path, ".gitignore", f"{MARKER_START}\n{MARKER_END}\nsr/work/implementation-summary-*.md\n"
          "sr/work/done/implementation-summary-*.md\n")
    protected = ["sr/work/implementation-summary-M1.1.md", "sr/work/done/implementation-summary-M1.1.md",
                 "sr/work/worker-logs/M1.1/worker.events.jsonl"]
    brief = "sr/work/brief-M1.1.md"
    for name in [brief, *protected]:
        write(tmp_path, name)
    git(tmp_path, "add", "-f", "--", brief, *protected)
    git(tmp_path, "commit", "-qm", "tracked artifacts")
    capsys.readouterr()
    if writer == "upgrade":
        assert run_upgrade(project) == 0
    elif writer == "stubs":
        upgrade_main(["--only", "stubs", "--dry-run", "--repo-root", str(project)])
    elif writer == "pack":
        run_init(target=tmp_path, agent="cursor", dry_run=True, force=False, ai_commands_dir=None)
    else:
        assert run_init_project(project, dry_run=True, profiles="none") == 0
    out = capsys.readouterr().out.splitlines()
    assert [line.strip() for line in out if "git rm --cached" in line] == [f"git rm --cached -- {brief}"]
    for path in protected:
        assert any(path in line and "retained" in line for line in out), (path, out)
    assert set(git(tmp_path, "ls-files", "--", brief, *protected).splitlines()) == {brief, *protected}
