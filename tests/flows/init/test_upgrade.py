"""`specy-road upgrade`: the four upgrade commands in order, one invocation.

rc1 adopters ran refresh-schemas / refresh-stubs / validate from memory and
each stopped somewhere different: duplicate /specyrd-… commands left behind,
no AGENTS.md block, model-profiles/ never added. The contract tested here is
that one run on a 0.2.x-shaped repo clears every upgrade warning `validate`
knows about, and touches nothing outside the refreshers' own paths.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from specy_road import __version__
from specy_road.agent_guide_block import render_guide_lines
from specy_road.agents_md_block import LOCAL_MD, RULES_MD, TEAM_MD, agents_md_block_state, render_rules
from specy_road.bundled_scripts.digest_cli import cmd_digest
from specy_road.bundled_scripts.export_roadmap_md import export_markdown, main as export_main
from specy_road.roadmap_load import load_roadmap
from specy_road.bundled_scripts.upgrade import run_upgrade
from specy_road.bundled_scripts.upgrade_templates import copy_missing_docs
from specy_road.digest import render_digest
from specy_road.init_project import run_init_project
from specy_road.managed_block import HTML_COMMENT, render_block
from specy_road.specyrd_init import run_init
from tests.support.extracted.digest_quality import land
from tests.support.extracted.history_walk import commit, git
from tests.parity.support import PARITY, repo_copy
from tests.support.upgrade import OLD_STUB, SHIPPED_DOC, old_repo

RC3_CONSUMER = PARITY / "fixtures" / "rc3_consumer"
GIT_WORKFLOW = "roadmap/git-workflow.yaml"

def test_one_run_clears_every_upgrade_warning(tmp_path: Path, capsys) -> None:
    root = old_repo(tmp_path)
    roadmap_before = (root / "roadmap" / "manifest.json").read_text(encoding="utf-8")

    assert run_upgrade(root, prune=True) == 0

    out, err = capsys.readouterr()
    assert "wrote schemas/orchestration.schema.json (new in this version)" in out
    assert "removed .cursor/commands/specyrd-validate.md" in out
    assert f"wrote {SHIPPED_DOC} (named in the .specyrd/AGENTS.md load order)" in out
    assert (root / SHIPPED_DOC).is_file()
    assert "OK: roadmap and registry validate." in out
    for warning in ("agents: warning", "schemas: warning", "specyrd: warning"):
        assert warning not in err
    assert not (root / ".cursor" / "commands").exists()
    assert (root / ".agents" / "skills" / "specyrd-validate" / "SKILL.md").is_file()
    assert any((root / "model-profiles").rglob("*.md"))
    assert "Our own rules." in (root / "AGENTS.md").read_text(encoding="utf-8")
    assert (root / "roadmap" / "manifest.json").read_text(encoding="utf-8") == roadmap_before


def test_no_roster_upgrade_writes_only_the_readme_and_names_profiles_all_on_every_run(tmp_path: Path, capsys) -> None:
    """M13.5 A1: with no roster, upgrade adds only model-profiles/README.md and, on the first run and a
    repeat, names `--profiles all` instead of claiming every shipped profile is present."""
    root = old_repo(tmp_path)
    (root / "roadmap" / "orchestration.yaml").unlink()
    hint = "`specy-road upgrade --only profiles --profiles all` adds every one"
    for _run in range(2):
        assert run_upgrade(root) == 0
        out = capsys.readouterr().out
        assert hint in out and "every profile this version ships" not in out
        assert [p.name for p in (root / "model-profiles").rglob("*.md")] == ["README.md"]


DIGEST, INDEX = "roadmap-context.md", "roadmap.md"
WROTE_DIGEST, WROTE_INDEX = "wrote roadmap-context.md (specy-road digest)", "wrote roadmap.md (specy-road export)"
REFUSED_DIGEST = "refused roadmap-context.md ("   # then the safe-write refusal naming the path
REFUSED_INDEX = "refused roadmap.md ("
NEXT_DIGEST = "Run specy-road digest (and specy-road export if roadmap.md is tracked), then commit them. Not specy-road sync"


def _finished_leaf(root: Path, outside: Path) -> None:
    """M1.1 completed and landed with a tally after the digest was committed: the digest now lacks Quality by area."""
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    chunk = root / "roadmap" / "phases" / "M1.json"
    doc = json.loads(chunk.read_text(encoding="utf-8"))
    doc["nodes"][1]["status"] = "Complete"
    chunk.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    (root / DIGEST).write_text(render_digest(root), encoding="utf-8")
    commit(root, "base")
    land(root, "project-setup", "M1.1 rounds=1 blocks=0 approvals=1 integrity=0 rca=0 findings=none")
    assert "## Quality by area" in render_digest(root)


def _hand_drifted_digest(root: Path, outside: Path) -> None:
    (root / DIGEST).write_text("an old digest\n", encoding="utf-8")


def _tracked_index(root: Path, outside: Path) -> None:
    (root / INDEX).write_text("old index\n", encoding="utf-8")
    git(root, "add", INDEX)


def _untracked_index(root: Path, outside: Path) -> None:
    (root / INDEX).write_text("old index\n", encoding="utf-8")


def _invalid_graph(root: Path, outside: Path) -> None:
    chunk = root / "roadmap" / "phases" / "M1.json"
    doc = json.loads(chunk.read_text(encoding="utf-8"))
    doc["nodes"][1]["dependencies"] = ["M9.9"]
    chunk.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    (root / DIGEST).write_text(render_digest(root), encoding="utf-8")   # current: the next step stays anyway


def _dangling_link_out(root: Path, outside: Path) -> None:
    (root / DIGEST).symlink_to(outside / "digest.md")


def _link_to_outside_file(root: Path, outside: Path) -> None:
    """Not UTF-8, so reading it before the boundary check would raise instead of refusing."""
    (outside / "digest.md").write_bytes(b"\xff\xfe\x00")
    (root / DIGEST).symlink_to(outside / "digest.md")


def _tracked_index_link_to_outside_file(root: Path, outside: Path) -> None:
    (outside / "index.md").write_bytes(b"\xff\xfe\x00")
    (root / INDEX).symlink_to(outside / "index.md")
    git(root, "add", INDEX)


def _digest_link_in(root: Path, outside: Path) -> None:
    """M21.37: an in-repo link is refused too, and a refusal fails the run even when validate passes."""
    (root / "mine.md").write_text("mine\n", encoding="utf-8")
    (root / DIGEST).symlink_to("mine.md")


def _non_utf8_digest(root: Path, outside: Path) -> None:
    (root / DIGEST).write_bytes(b"\xff\xfe\x00")


def _state(path: Path) -> object:
    return ("link", os.readlink(path)) if path.is_symlink() else path.read_bytes() if path.exists() else None


@pytest.mark.slow
@pytest.mark.parametrize(("setup", "dry_run", "rendered", "said", "unsaid", "exit_code"), [
    pytest.param(None, False, {DIGEST, INDEX}, [WROTE_DIGEST, WROTE_INDEX, "Inspect `git diff` and `git status`"],
                 [NEXT_DIGEST], 0, id="missing-digest-and-roadmap-md"),
    pytest.param(_finished_leaf, False, {DIGEST, INDEX}, [WROTE_DIGEST], [NEXT_DIGEST], 0,
                 id="drifted-after-finished-leaf"),
    pytest.param(_tracked_index, False, {DIGEST, INDEX}, [WROTE_DIGEST, WROTE_INDEX], [NEXT_DIGEST], 0,
                 id="tracked-drifted-roadmap-md"),
    pytest.param(_untracked_index, False, {DIGEST}, [WROTE_DIGEST], [WROTE_INDEX, NEXT_DIGEST], 0,
                 id="untracked-roadmap-md"),
    pytest.param(_invalid_graph, False, set(), ["OK: roadmap-context.md matches the roadmap.", NEXT_DIGEST], [WROTE_DIGEST, "== generated files"], 1,
                 id="invalid-graph"),
    pytest.param(_dangling_link_out, False, {INDEX}, [REFUSED_DIGEST, NEXT_DIGEST], [WROTE_DIGEST], 1,
                 id="dangling-link-out"),
    pytest.param(_link_to_outside_file, False, {INDEX}, [REFUSED_DIGEST, NEXT_DIGEST], [WROTE_DIGEST], 1,
                 id="link-to-outside-file"),
    pytest.param(_tracked_index_link_to_outside_file, False, {DIGEST}, [WROTE_DIGEST, REFUSED_INDEX, NEXT_DIGEST],
                 [WROTE_INDEX], 1, id="tracked-roadmap-md-link-to-outside-file"),
    pytest.param(_digest_link_in, True, set(), [REFUSED_DIGEST], [WROTE_DIGEST], 1, id="dry-run-in-repo-link"),
    pytest.param(_non_utf8_digest, False, {DIGEST, INDEX}, [WROTE_DIGEST], [NEXT_DIGEST], 0, id="non-utf8-digest"),
    pytest.param(_hand_drifted_digest, True, set(), ["would write roadmap-context.md (specy-road digest)",
                                                     "would write roadmap.md (specy-road export)"],
                 [WROTE_DIGEST], 0, id="dry-run-drifted-digest"),
])
def test_upgrade_regenerates_the_drifted_generated_files(
    tmp_path: Path, capsys, setup, dry_run: bool, rendered: set[str], said: list[str], unsaid: list[str],
    exit_code: int,
) -> None:
    """M21.16 A3: validate passed → the drifted digest and a tracked or missing roadmap.md are written, never
    through a link (M21.37: any link is refused, and a refusal exits 1)."""
    root, outside = old_repo(tmp_path / "repo"), tmp_path / "outside"
    outside.mkdir()
    if setup:
        setup(root, outside)
    kept = {rel: _state(root / rel) for rel in (DIGEST, INDEX) if rel not in rendered}
    checkout, theirs = _files(root), _files(outside)
    capsys.readouterr()

    assert run_upgrade(root, dry_run=dry_run) == exit_code

    lines = capsys.readouterr().out.splitlines()
    for text in said:
        assert any(line.removeprefix("- ").startswith(text) for line in lines), text
    for text in unsaid:
        assert not any(text in line for line in lines), text
    assert {rel: _state(root / rel) for rel in kept} == kept
    assert _files(outside) == theirs
    if dry_run:
        assert _files(root) == checkout
    if DIGEST in rendered:
        assert (root / DIGEST).read_text(encoding="utf-8") == render_digest(root)
        assert cmd_digest(argparse.Namespace(output=DIGEST, check=True, repo_root=root)) == 0
    if INDEX in rendered:
        assert (root / INDEX).read_text(encoding="utf-8") == export_markdown(load_roadmap(root)["nodes"])


def _files(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts}


def test_dry_run_writes_nothing_and_validates_a_copy(tmp_path: Path, capsys) -> None:
    root = old_repo(tmp_path)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout

    assert run_upgrade(root, dry_run=True, prune=True) == 0

    out = capsys.readouterr().out
    assert "would remove .cursor/commands/specyrd-validate.md" in out
    assert "migration: 1 command stubs (*/commands/) become 1 skills under .agents/skills/" in out
    assert f"would write {SHIPPED_DOC}" in out
    assert "== validate" in out and "OK: roadmap and registry validate." in out
    assert "== other worktrees" not in out
    assert (root / OLD_STUB).is_file()
    assert not (root / SHIPPED_DOC).exists()
    assert not (root / "schemas" / "orchestration.schema.json").exists()
    assert subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True).stdout == status


def test_a_doc_the_project_has_is_kept(tmp_path: Path) -> None:
    run_init_project(tmp_path)
    (tmp_path / SHIPPED_DOC).write_text("our policy\n", encoding="utf-8")

    assert copy_missing_docs(tmp_path) == []
    assert (tmp_path / SHIPPED_DOC).read_text(encoding="utf-8") == "our policy\n"


def test_a_docs_link_out_of_the_repo_is_not_followed(tmp_path: Path, capsys) -> None:
    root, outside = tmp_path / "repo", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    run_init_project(root)
    shutil.rmtree(root / "docs")
    (root / "docs").symlink_to(outside, target_is_directory=True)

    assert copy_missing_docs(root) == []
    assert f"skipped {SHIPPED_DOC}" in capsys.readouterr().out
    assert not any(outside.iterdir())


@pytest.mark.slow
def test_upgrade_moves_the_full_agents_md_section_into_the_rules_file_once(tmp_path: Path, capsys) -> None:
    """2026-11-04: an adopter's full AGENTS.md and CLAUDE.md sections become stubs; their own text stays."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    run_init_project(tmp_path)
    run_init(target=tmp_path, agent="claude-code", dry_run=False, force=False, ai_commands_dir=None,
             write_claude_md=True)
    for rel in (RULES_MD, TEAM_MD):
        (tmp_path / rel).unlink()
    old = render_block(render_rules().splitlines(), style=HTML_COMMENT)   # the size of the section rc2 wrote
    (tmp_path / "AGENTS.md").write_text(f"# Ours\n\nTeam text before.\n\n{old}\nTeam text after.\n", encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text(f"# Claude\n\n{old}\nClaude text after.\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("", encoding="utf-8")
    capsys.readouterr()

    assert run_upgrade(tmp_path) == 0
    out = capsys.readouterr().out
    assert f"migration: the specy-road section of AGENTS.md ({len(old.splitlines())} lines) becomes a" in out
    assert f"points at {RULES_MD}" in out and TEAM_MD in out and LOCAL_MD in out
    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.startswith("# Ours\n\nTeam text before.\n") and agents.endswith("Team text after.\n")
    assert agents_md_block_state(tmp_path) == "current"
    claude = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude.startswith("# Claude\n") and claude.endswith("Claude text after.\n")
    assert "@.specyrd/AGENTS.md" in claude.splitlines() and "\n".join(render_guide_lines()) in claude
    assert (tmp_path / RULES_MD).read_text(encoding="utf-8") == render_rules()
    assert (tmp_path / TEAM_MD).is_file() and not (tmp_path / LOCAL_MD).exists()
    assert LOCAL_MD in (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()

    files = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert run_upgrade(tmp_path) == 0
    out = capsys.readouterr().out
    assert "migration:" not in out and "stubs and managed blocks already current" in out
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and ".git" not in p.parts} == files


@pytest.mark.parametrize("manifest", ["as-shipped", "without-agents", None],
                         ids=["older-version", "older-version-without-agents", "no-manifest"])
def test_upgrade_records_the_running_version_in_an_existing_manifest(
    tmp_path: Path, capsys, manifest: str | None,
) -> None:
    """M16.8.13 A1: the rc3 consumer's manifest records 0.3.1rc3 and no agent pack. The dry run lists it and
    the run writes the running version, every other key kept as written (an absent agents key stays absent);
    a second run changes nothing; with no manifest, none is created."""
    root = repo_copy(RC3_CONSUMER, tmp_path / "app")
    path = root / ".specyrd" / "manifest.json"
    recorded = json.loads(path.read_text(encoding="utf-8"))
    if manifest is None:
        path.unlink()
    elif manifest == "without-agents":
        del recorded["agents"]
        path.write_text(json.dumps(recorded), encoding="utf-8")
    capsys.readouterr()

    assert run_upgrade(root, dry_run=True) == 0
    assert ("would write .specyrd/manifest.json (updated)" in capsys.readouterr().out) is bool(manifest)
    assert run_upgrade(root) == 0
    written = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    assert written == ({**recorded, "specyrd_version": __version__} if manifest else None)
    capsys.readouterr()
    assert run_upgrade(root) == 0
    assert ".specyrd/manifest.json" not in capsys.readouterr().out
    assert (json.loads(path.read_text(encoding="utf-8")) if path.exists() else None) == written


def test_upgrade_writes_a_missing_roadmap_md_so_export_check_passes(tmp_path: Path) -> None:
    """M16.8.13 A2: the rc3 consumer has no roadmap.md; after upgrade, export --check exits 0."""
    root = repo_copy(RC3_CONSUMER, tmp_path / "app")
    assert not (root / INDEX).exists()

    assert run_upgrade(root) == 0

    export_main(["--check", "--repo-root", str(root)])   # SystemExit(1) on a missing or drifted file


_NAMED = re.compile(r"(?:would write|wrote|would remove|removed) (\S+)")


def test_a_nested_project_s_report_names_every_path_from_the_git_root(tmp_path: Path, capsys) -> None:
    """M16.8.13 A4: with the project under sr/, the dry run and the run name the same paths, each from the
    git root, and each exists there after the run."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    project = tmp_path / "sr"
    assert run_init_project(project) == 0
    (project / "schemas" / "orchestration.schema.json").unlink()
    (project / INDEX).unlink()
    gw = project / "roadmap" / "git-workflow.yaml"
    gw.write_text(gw.read_text(encoding="utf-8") + "verify_cmd: pytest\n", encoding="utf-8")
    capsys.readouterr()

    named = []
    for dry_run in (True, False):
        assert run_upgrade(project, dry_run=dry_run) == 0
        named.append({m.group(1) for line in capsys.readouterr().out.splitlines() if (m := _NAMED.match(line))})

    assert named[0] == named[1]
    assert {"sr/schemas/orchestration.schema.json", f"sr/{GIT_WORKFLOW}", f"sr/{INDEX}"} <= named[1]
    assert all((tmp_path / rel).exists() for rel in named[1])


def test_prune_keeps_a_directory_holding_an_ignored_file_and_writes_by_replacing(tmp_path: Path, capsys) -> None:
    """M16.8.13 A6: the user's ignored file keeps its directory, which is named; the rest is applied, exit 0.
    A rewritten file is replaced, not truncated in place: a hard link to the old file keeps the old bytes."""
    root = old_repo(tmp_path / "repo")
    mine = root / ".cursor" / "commands" / "mine.md"
    mine.write_text("mine\n", encoding="utf-8")
    with (root / ".gitignore").open("a", encoding="utf-8") as f:
        f.write("\n.cursor/commands/mine.md\n")
    schema = root / "schemas" / "roadmap.schema.json"
    old = schema.read_bytes()
    os.link(schema, tmp_path / "old-schema.json")
    capsys.readouterr()

    assert run_upgrade(root, prune=True) == 0

    out = capsys.readouterr().out
    assert "notice: kept .cursor/commands/: it still holds files of your own" in out
    assert "kept .cursor/:" not in out
    assert mine.read_text(encoding="utf-8") == "mine\n" and not (root / OLD_STUB).exists()
    assert (root / ".agents" / "skills" / "specyrd-validate" / "SKILL.md").is_file()
    assert schema.read_bytes() != old and (tmp_path / "old-schema.json").read_bytes() == old


@pytest.mark.parametrize("dry_run", [True, False], ids=["dry-run", "run"])
def test_a_nested_project_s_refusals_name_their_paths_from_the_git_root(
    tmp_path: Path, capsys, dry_run: bool,
) -> None:
    """M16.8.13 A4 (review round 1): a refused generated file and a skipped shipped doc are named from the git
    root, and so are the paths in their reasons; an absolute link target in the checkout is too, in the dry
    run's copy as in the run."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    project = tmp_path / "sr"
    assert run_init_project(project) == 0
    (project / "mine.md").write_text("mine\n", encoding="utf-8")
    (project / DIGEST).unlink()
    (project / DIGEST).symlink_to(project / "mine.md")
    (project / SHIPPED_DOC).unlink()
    (project / "docs").rename(project / "mydocs")
    (project / "docs").symlink_to("mydocs", target_is_directory=True)
    capsys.readouterr()

    assert run_upgrade(project, dry_run=dry_run) == 1

    lines = capsys.readouterr().out.splitlines()
    assert f"refused sr/{DIGEST} (sr/{DIGEST} is a symlink (to sr/mine.md), not a regular file)" in lines
    assert f"skipped sr/{SHIPPED_DOC} (sr/docs is a symlink (to mydocs), not a directory)" in lines


def _notice_section(out: str) -> str:
    return out.split("== notices", 1)[1].split("\n== ", 1)[0]


def _work_rules(root: Path) -> list[str]:
    text = (root / ".gitignore").read_text(encoding="utf-8")
    return [ln for ln in text.splitlines() if "work/" in ln and not ln.lstrip().startswith("#")]


@pytest.mark.parametrize("sub", ["", "sr"], ids=["git-root", "nested"])
@pytest.mark.parametrize("mode", ["commit", "local"])
def test_upgrade_notices_tracked_files_under_work_besides_the_scaffold(
    tmp_path: Path, capsys, sub: str, mode: str,
) -> None:
    """M22.90: one notices line, the work path from the git root, for tracked files under work/ other
    than the scaffold. A top-level template the project added is counted; the bundled templates are
    not. Dry run and run leave the ignore rules and the tracked files as they are."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    project = tmp_path / sub if sub else tmp_path
    assert run_init_project(project) == 0
    if mode == "commit":
        config = project / GIT_WORKFLOW
        config.write_text(config.read_text().replace("implementation_summary: local",
                                                      "implementation_summary: commit"))
        assert run_upgrade(project) == 0
        for rel in ("work/implementation-summary-M1.md", "work/done/implementation-summary-M1.md"):
            path = project / rel
            path.parent.mkdir(exist_ok=True)
            path.write_text("evidence")
            git(project, "add", "--", rel)
    commit(tmp_path, "scaffold")
    capsys.readouterr()
    prefix = f"{sub}/" if sub else ""
    bundled = f"{prefix}work/handoff-ready.template.md"

    for dry in (True, False):
        assert run_upgrade(project, dry_run=dry) == 0
        assert "will not show in git status" not in capsys.readouterr().out
    assert git(tmp_path, "ls-files", "--", bundled) == bundled
    rules = _work_rules(tmp_path)

    def track(rel: str, body: str) -> None:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        git(tmp_path, "add", "-f", "--", rel)
        git(tmp_path, "commit", "-qm", rel)

    track(f"{prefix}work/mine.template.md", "t\n")
    capsys.readouterr()
    one = f"{prefix}work/: 1 tracked file; new files there will not show in git status"
    assert run_upgrade(project, dry_run=True) == 0
    dry_out = capsys.readouterr().out
    assert one in _notice_section(dry_out) and dry_out.count(one) == 1

    track(f"{prefix}work/brief-M1.md", "b\n")
    if mode == "commit":
        two = f"{prefix}work/: 2 tracked files; new files there will not show in git status"
        assert run_upgrade(project, dry_run=True) == 0
        assert two in _notice_section(capsys.readouterr().out)
        return
    track(f"{prefix}work/nested/extra.template.md", "n\n")
    capsys.readouterr()
    three = f"{prefix}work/: 3 tracked files; new files there will not show in git status"
    assert run_upgrade(project) == 0
    out = capsys.readouterr().out
    assert three in _notice_section(out) and out.count(three) == 1
    for rel in (f"{prefix}work/mine.template.md", f"{prefix}work/brief-M1.md",
                f"{prefix}work/nested/extra.template.md", bundled):
        assert git(tmp_path, "ls-files", "--", rel) == rel
    assert _work_rules(tmp_path) == rules

    if sub:
        return
    target = tmp_path / "own-ignore"
    target.write_text("*.pyc\n", encoding="utf-8")
    gi = tmp_path / ".gitignore"
    gi.unlink()
    gi.symlink_to(target.name)
    capsys.readouterr()
    run_upgrade(project, dry_run=True)
    assert "will not show in git status" not in capsys.readouterr().out


def test_upgrade_excludes_a_lone_ignored_active_summary_from_tracked_work(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    assert run_init_project(tmp_path) == 0
    config = tmp_path / GIT_WORKFLOW
    config.write_text(config.read_text().replace("implementation_summary: local",
                                                 "implementation_summary: commit"))
    assert run_upgrade(tmp_path) == 0
    active = "work/implementation-summary-M1.md"
    (tmp_path / active).write_text("tracked evidence")
    git(tmp_path, "add", "--", active)
    with (tmp_path / ".gitignore").open("a") as rules:
        rules.write(f"{active}\n")
    commit(tmp_path, "scaffold and summary")
    capsys.readouterr()
    for dry in (True, False):
        assert run_upgrade(tmp_path, dry_run=dry) == 0
        assert "will not show in git status" not in capsys.readouterr().out
