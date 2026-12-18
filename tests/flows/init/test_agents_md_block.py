"""The `AGENTS.md` managed stub and the files under `.specyrd/` it points at.

specy-road owns a section of `AGENTS.md` and the whole of `.specyrd/AGENTS.md`; the
project owns the rest of `AGENTS.md` and `.specyrd/AGENTS.team.md`.
Mirrors tests/unit/test_specyrd_init_guide_block.py for `CLAUDE.md`.
"""

from __future__ import annotations

from tests.support import REPO
from tests.support.cli import run_cli
import fnmatch
import subprocess
import tomllib
from pathlib import Path

import pytest

from specy_road import __version__
from specy_road.agent_guide_block import AGENT_GUIDE, PROVENANCE, strip_provenance
from specy_road.agents_md_block import (
    AGENTS_MD,
    CLAUDE_MD_TARGET_LINES,
    CODEX_PROJECT_DOC_MAX_BYTES,
    LOCAL_MD,
    RULES_MD,
    TEAM_MD,
    agents_md_block_state,
    apply_agents_files,
    apply_agents_md_block,
    print_injected_context,
    render_agents_lines,
    render_rules,
    warn_if_agents_md_block_stale,
    warn_if_context_over_limits,
    warn_missing_load_order_paths,
)
from specy_road.bundled_scripts.refresh_stubs import refresh_stubs
from specy_road.doc_links import DOCS_URL, docs_ref
from specy_road.init_project import run_init_project
from specy_road.managed_block import CREATED, HTML_COMMENT, REFUSED, UNCHANGED, UPDATED
from specy_road.specyrd_init import run_init

PACKAGE = REPO / "specy_road"
TEMPLATES = PACKAGE / "templates" / "specyrd"
#: The block templates with each rule's provenance comment, for maintainers; no wheel ships it.
PROVENANCE_FILE = PACKAGE / "agent_rule_provenance.md"

HAND_AUTHORED = """# Our agents guide

## House rules

- Ask before touching `infra/`.
- Tests live next to the code.
"""

#: Who may run the delegated closure, as the installed block and the rules file both state it.
ALLOW = ("A coordinator that neither implemented nor reviewed a leaf may run "
         "`finish-this-task --delegated-mark-for-closure` once its review gate is met; some agent harnesses "
         "refuse that command until the person asks for it in the conversation.")


def test_fresh_init_project_writes_agents_md_with_the_block(tmp_path: Path) -> None:
    assert run_init_project(tmp_path) == 0
    text = (tmp_path / AGENTS_MD).read_text(encoding="utf-8")
    assert text.startswith("# Agents — load order\n")
    assert "specy-road managed block" in text
    assert f"Written by specy-road {__version__}" in text
    assert f"(minimum {__version__})" in text
    assert "**Read `.specyrd/AGENTS.md` before responding to a person or doing roadmap, registry or git work:**" in text
    assert "**Precedence.**" not in text   # the full rules live in the file specy-road owns
    rules = (tmp_path / RULES_MD).read_text(encoding="utf-8")
    glossary = DOCS_URL.format(ref=docs_ref(__version__), name="terminology.md")
    assert ('Agents review; only people approve or decline. Ask people to "take a look" or to '
            '"approve or decline", never to "review this". If a term is ambiguous, ask first. '
            f'See {glossary}.') in next(line for line in text.splitlines() if line.startswith("- **Review:**"))
    assert ('Agents review. Only people approve or decline. Ask a person to "take a look" for informal input '
            'or "approve or decline" for a recorded decision. Never ask a person to "review this". '
            'Quote ambiguous terms, ask what the person means and wait. An explicit verdict value is clear. '
            "Record a person's chat decision by command, quoting them verbatim. "
            f"See {glossary}.") in next(line for line in rules.splitlines() if line.startswith("- **Review roles:**"))
    assert ("- **Review:** never review your own leaf or run `finish-this-task --delegated-mark-for-closure` on it. "
            + ALLOW) in text
    assert ALLOW in next(line for line in rules.splitlines() if line.startswith("- **Review roles:**"))
    assert "Workers and reviewers never run `finish-this-task`, including either delegated switch." in rules
    assert rules == render_rules()
    assert "**Precedence.**" in rules and "stop and ask a human" in rules
    assert "3. `constraints/README.md`\n\nBy task:\n\n4. `roadmap/manifest.json`" in rules
    assert "**Shared checkouts and other agents.**" in rules
    assert (tmp_path / TEAM_MD).read_text(encoding="utf-8").startswith("# specy-road: this repository's additions")
    assert not (tmp_path / LOCAL_MD).exists()
    assert LOCAL_MD in (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert agents_md_block_state(tmp_path) == "current"


def test_existing_agents_md_gets_the_block_appended_not_replaced(tmp_path: Path) -> None:
    (tmp_path / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    assert run_init_project(tmp_path) == 0
    text = (tmp_path / AGENTS_MD).read_text(encoding="utf-8")
    assert text.startswith(HAND_AUTHORED)
    assert "## House rules" in text and "specy-road managed block" in text
    assert text.count("# Agents — load order") == 0  # no scaffold H1 forced onto their file


def test_force_rewrites_only_the_block(tmp_path: Path) -> None:
    (tmp_path / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    run_init_project(tmp_path)
    p = tmp_path / AGENTS_MD
    stale = p.read_text(encoding="utf-8").replace(f"Written by specy-road {__version__}", "Written by specy-road 0.0.1")
    p.write_text(stale, encoding="utf-8")
    assert agents_md_block_state(tmp_path) == "stale"
    assert run_init_project(tmp_path, force=True) == 0
    text = p.read_text(encoding="utf-8")
    assert text.startswith(HAND_AUTHORED) and f"Written by specy-road {__version__}" in text
    assert agents_md_block_state(tmp_path) == "current"


def test_block_is_idempotent(tmp_path: Path) -> None:
    # A missing file gets the H1 first, so the block itself reports `updated`.
    assert apply_agents_md_block(tmp_path) in (CREATED, UPDATED)
    assert apply_agents_md_block(tmp_path) == UNCHANGED
    (tmp_path / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    assert apply_agents_md_block(tmp_path) == UPDATED
    assert apply_agents_md_block(tmp_path) == UNCHANGED


def test_rules_file_is_rewritten_and_the_team_addendum_never_is(tmp_path: Path) -> None:
    assert apply_agents_files(tmp_path) == {AGENTS_MD: UPDATED, RULES_MD: CREATED, TEAM_MD: CREATED}
    assert set(apply_agents_files(tmp_path).values()) == {UNCHANGED}
    (tmp_path / RULES_MD).write_text("edited by hand\n", encoding="utf-8")
    (tmp_path / TEAM_MD).write_text("# Ours\n- Deploys need a PM sign-off.\n", encoding="utf-8")
    assert apply_agents_files(tmp_path) == {AGENTS_MD: UNCHANGED, RULES_MD: UPDATED, TEAM_MD: UNCHANGED}
    assert (tmp_path / RULES_MD).read_text(encoding="utf-8") == render_rules()
    assert (tmp_path / TEAM_MD).read_text(encoding="utf-8") == "# Ours\n- Deploys need a PM sign-off.\n"


def test_rules_files_are_never_written_through_a_link_out_of_the_project(tmp_path: Path) -> None:
    project, outside = tmp_path / "project", tmp_path / "elsewhere"
    project.mkdir()
    outside.mkdir()
    (project / ".specyrd").symlink_to(outside, target_is_directory=True)
    outcomes = apply_agents_files(project)
    assert outcomes[RULES_MD] == REFUSED and outcomes[TEAM_MD] == REFUSED
    assert not any(outside.iterdir())


def test_dry_run_reports_without_writing(tmp_path: Path, capsys) -> None:
    assert run_init_project(tmp_path, dry_run=True) == 0
    assert "would write AGENTS.md (created)" in capsys.readouterr().out
    assert not (tmp_path / AGENTS_MD).exists()


def test_validate_warning_states(tmp_path: Path, capsys) -> None:
    warn_if_agents_md_block_stale(tmp_path)
    assert "has no specy-road section" in capsys.readouterr().err
    apply_agents_files(tmp_path)
    warn_if_agents_md_block_stale(tmp_path)
    assert capsys.readouterr().err == ""
    rules = tmp_path / RULES_MD
    rules.write_text(render_rules().replace("floor", "ceiling"), encoding="utf-8")
    warn_if_agents_md_block_stale(tmp_path)
    assert f"{RULES_MD} differs from what specy-road {__version__} writes" in capsys.readouterr().err
    rules.unlink()
    warn_if_agents_md_block_stale(tmp_path)
    assert f"{RULES_MD} is missing" in capsys.readouterr().err
    p = tmp_path / AGENTS_MD
    p.write_text(p.read_text(encoding="utf-8").replace("floor", "ceiling"), encoding="utf-8")
    warn_if_agents_md_block_stale(tmp_path)
    assert f"{AGENTS_MD} has a specy-road section that differs from what specy-road {__version__} writes" \
        in capsys.readouterr().err


def test_validate_names_load_order_files_the_project_lacks(tmp_path: Path, capsys) -> None:
    """rc1: the load order sent agents to docs/supply-chain-security.md in repos that never had it."""
    run_init_project(tmp_path)
    warn_missing_load_order_paths(tmp_path)
    assert capsys.readouterr().err == ""

    (tmp_path / "docs" / "supply-chain-security.md").unlink()
    (tmp_path / "shared" / "README.md").unlink()
    warn_missing_load_order_paths(tmp_path)
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert f"the {RULES_MD} load order names docs/supply-chain-security.md, shared/README.md, which do not exist" in err


def test_refresh_stubs_reapplies_the_block(tmp_path: Path) -> None:
    run_init_project(tmp_path)
    run_init(target=tmp_path, agent="claude-code", dry_run=False, force=False,
             ai_commands_dir=None, write_claude_md=True)
    p = tmp_path / AGENTS_MD
    p.write_text(p.read_text(encoding="utf-8").replace("floor", "ceiling"), encoding="utf-8")
    assert agents_md_block_state(tmp_path) == "stale"
    written, _orphans = refresh_stubs(tmp_path)
    assert any(w.startswith("AGENTS.md") for w in written)
    rules = tmp_path / RULES_MD
    rules.write_text(render_rules().replace("\n\nBy task:\n\n", "\nBy task:\n"))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for _ in range(2):
        result = run_cli(["upgrade", "--only", "stubs", "--repo-root", str(tmp_path)])
        assert result.returncode == 0, result.stderr
        assert rules.read_text() == render_rules()
    assert agents_md_block_state(tmp_path) == "current"


def test_context_meter_reports_what_each_harness_reads(tmp_path: Path, capsys, monkeypatch) -> None:
    """Codex reads every AGENTS.md from the git root down; Claude Code reads CLAUDE.md, else those."""
    monkeypatch.setenv("HOME", str(tmp_path / "no-user-claude"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    block = f"{HTML_COMMENT.start}\n- one rule\n{HTML_COMMENT.end}"
    (tmp_path / "sr").mkdir()
    (tmp_path / "sr" / AGENTS_MD).write_text(f"# Ours\n{block}\n", encoding="utf-8")
    size = len(block.encode("utf-8"))
    agents = (f"AGENTS.md 6 lines, {len(HAND_AUTHORED)} bytes; "
              f"sr/AGENTS.md 4 lines, {size + 8} bytes (specy-road section 3 lines, {size} bytes)")

    total = f"total 10 lines, {len(HAND_AUTHORED) + size + 8:,} bytes"
    print_injected_context(tmp_path / "sr")
    assert capsys.readouterr().out == (
        f"context: Codex reads {agents} — {len(HAND_AUTHORED) + size + 8:,} of its 32,768-byte "
        f"project_doc_max_bytes budget; {total}\n"
        f"context: Claude Code reads {agents} — target under 200 lines per file; {total}\n"
        f"context: Cursor reads {agents} — no documented limit; {total} per session\n"
        f"context: Copilot reads {agents} — no documented limit; {total} per session\n"
    )

    (tmp_path / AGENT_GUIDE).write_text("# Claude\n\n", encoding="utf-8")
    print_injected_context(tmp_path / "sr")
    assert capsys.readouterr().out.splitlines()[1] == (
        "context: Claude Code reads CLAUDE.md 2 lines, 10 bytes — target under 200 lines per file; "
        "total 2 lines, 10 bytes"
    )


def test_context_warnings_fire_only_past_a_documented_limit(tmp_path: Path, capsys) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    agents, claude = tmp_path / AGENTS_MD, tmp_path / AGENT_GUIDE
    agents.write_text("x" * (CODEX_PROJECT_DOC_MAX_BYTES - 1) + "\n", encoding="utf-8")
    claude.write_text("- rule\n" * (CLAUDE_MD_TARGET_LINES - 1), encoding="utf-8")
    warn_if_context_over_limits(tmp_path)
    assert capsys.readouterr().err == ""

    agents.write_text("x" * CODEX_PROJECT_DOC_MAX_BYTES + "\n", encoding="utf-8")
    claude.write_text("- rule\n" * CLAUDE_MD_TARGET_LINES, encoding="utf-8")
    warn_if_context_over_limits(tmp_path)
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 2
    assert err[0].startswith("context: warning — AGENTS.md total 32,769 bytes, and Codex truncates")
    assert err[1].startswith("context: warning — CLAUDE.md is 200 lines; Claude Code's documented target")


def test_dot_claude_claude_md_suppresses_the_agents_fallback(tmp_path: Path, capsys) -> None:
    """`.claude/CLAUDE.md` is a project instruction, so Claude Code reads it and not AGENTS.md."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    block = f"{HTML_COMMENT.start}\n- one rule\n{HTML_COMMENT.end}"
    text = f"# Claude\n{block}\n"
    path = tmp_path / ".claude" / AGENT_GUIDE
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")

    print_injected_context(tmp_path)
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"context: Codex reads AGENTS.md 6 lines, {len(HAND_AUTHORED)} bytes —")
    assert "AGENTS.md" not in out[1]
    assert out[1] == (
        f"context: Claude Code reads .claude/CLAUDE.md {text.count(chr(10))} lines, "
        f"{len(text.encode())} bytes (specy-road section 3 lines, {len(block.encode())} bytes) "
        f"— target under 200 lines per file; total 4 lines, {len(text.encode())} bytes"
    )


def test_claude_walks_ancestors_and_falls_back_to_dot_claude_agents(tmp_path: Path, capsys) -> None:
    """Above the git root, CLAUDE.local.md, and .claude/AGENTS.md are launch-time files."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    above = tmp_path / "CLAUDE.md"
    above.write_text("# above\n", encoding="utf-8")
    (repo / "CLAUDE.local.md").write_text("# local\n", encoding="utf-8")
    (repo / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")
    (repo / ".claude").mkdir()
    (repo / ".claude" / AGENTS_MD).write_text("# nested\n", encoding="utf-8")

    print_injected_context(repo)
    out = capsys.readouterr().out
    reads = [ln for ln in out.splitlines() if ln.startswith("context: Claude Code reads ")][0]
    assert above.resolve().as_posix() not in reads
    assert "CLAUDE.local.md 1 lines" in reads
    assert "AGENTS.md" not in reads
    assert f"{above.resolve().as_posix()} 1 lines" in out and "user-level / machine-local" in out

    above.unlink()
    (repo / "CLAUDE.local.md").unlink()
    print_injected_context(repo)
    claude = capsys.readouterr().out.splitlines()[1]
    assert claude.startswith("context: Claude Code reads AGENTS.md ")
    assert ".claude/AGENTS.md 1 lines" in claude


def test_user_claude_md_under_home_is_listed_once(tmp_path: Path, monkeypatch, capsys) -> None:
    """A repo under HOME finds the user file on the ancestor walk; the report names it once."""
    monkeypatch.setenv("HOME", str(tmp_path))
    user = tmp_path / ".claude" / AGENT_GUIDE
    user.parent.mkdir()
    user.write_text("# user\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / AGENTS_MD).write_text(HAND_AUTHORED, encoding="utf-8")

    print_injected_context(repo)
    out = capsys.readouterr().out
    shown = user.resolve().as_posix()
    assert out.count(shown) == 1
    assert f"{shown} 1 lines" in out and "user-level / machine-local" in out
    reads = [ln for ln in out.splitlines() if ln.startswith("context: Claude Code reads ")][0]
    assert shown not in reads and "AGENTS.md " in reads


def test_codex_user_layer_is_a_note(tmp_path: Path, monkeypatch, capsys) -> None:
    """``~/.codex`` is reported and not metered, even when the file is past the budget."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    codex = tmp_path / "home" / ".codex"
    codex.mkdir(parents=True)
    (codex / AGENTS_MD).write_text("x" * (CODEX_PROJECT_DOC_MAX_BYTES + 1), encoding="utf-8")
    override = codex / "AGENTS.override.md"
    override.write_text("# home override\n", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / AGENTS_MD).write_text("# repo\n", encoding="utf-8")

    print_injected_context(repo)
    warn_if_context_over_limits(repo)
    out, err = capsys.readouterr()
    shown = override.resolve().as_posix()
    assert out.splitlines()[0].startswith("context: Codex reads AGENTS.md ")
    assert (codex / AGENTS_MD).resolve().as_posix() not in out
    assert f"{shown} 1 lines" in out and "user-level / machine-local" in out
    assert "a global AGENTS.override.md: every Codex session on this machine reads it" in out
    assert err == ""


def test_codex_home_env_moves_the_user_layer(tmp_path: Path, monkeypatch, capsys) -> None:
    """With ``CODEX_HOME`` set, its AGENTS.md is the note and ``~/.codex`` is not read."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    default = tmp_path / "home" / ".codex" / AGENTS_MD
    default.parent.mkdir(parents=True)
    default.write_text("# default home\n", encoding="utf-8")
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    (codex_home / AGENTS_MD).write_text("# profile\n# rules\n", encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / AGENTS_MD).write_text("# repo\n", encoding="utf-8")

    print_injected_context(repo)
    out = capsys.readouterr().out
    shown = (codex_home / AGENTS_MD).resolve().as_posix()
    assert f"context: note — {shown} 2 lines" in out and "user-level / machine-local" in out
    assert "a global AGENTS.override.md" not in out
    assert default.resolve().as_posix() not in out


def test_codex_meters_a_nonempty_override_instead_of_agents_md(tmp_path: Path, capsys) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    agents, override = tmp_path / AGENTS_MD, tmp_path / "AGENTS.override.md"
    agents.write_text("x" * CODEX_PROJECT_DOC_MAX_BYTES + "\n", encoding="utf-8")
    override.write_text("", encoding="utf-8")
    print_injected_context(tmp_path)
    warn_if_context_over_limits(tmp_path)
    out, err = capsys.readouterr()
    assert out.splitlines()[0].startswith("context: Codex reads AGENTS.md ")
    assert err.startswith("context: warning — AGENTS.md total")

    override.write_text("y" * CODEX_PROJECT_DOC_MAX_BYTES + "\n", encoding="utf-8")
    print_injected_context(tmp_path)
    warn_if_context_over_limits(tmp_path)
    out, err = capsys.readouterr()
    assert out.splitlines()[0].startswith("context: Codex reads AGENTS.override.md ")
    assert "AGENTS.md " not in out.splitlines()[0]
    assert err.startswith("context: warning — AGENTS.override.md total")
    assert "AGENTS.md" not in err


@pytest.mark.repo
def test_rules_file_is_the_full_rule_set_and_the_stub_points_at_it() -> None:
    text = render_rules()
    for needle in ("### Load order", "## Roadmap model", "## Finding things", "**Task pickup:**",
                   "**Review roles:**", "**Running many leaves:**", "**When nothing is pickable:**",
                   "`.specyrd/AGENTS.team.md`", "`.specyrd/AGENTS.local.md`", "never relax"):
        assert needle in text, needle
    stub = "\n".join(render_agents_lines())
    for needle in ("`.specyrd/AGENTS.md`", "`.specyrd/AGENTS.team.md`", "`.specyrd/AGENTS.local.md`", "never relax"):
        assert needle in stub, needle
    assert "<!--" not in text and "<!--" not in stub   # provenance lives in PROVENANCE_FILE
    pyproject = tomllib.loads((PACKAGE.parent / "pyproject.toml").read_text(encoding="utf-8"))
    shipped = pyproject["tool"]["setuptools"]["package-data"]["specy_road"]
    rel = PROVENANCE_FILE.relative_to(PACKAGE).as_posix()
    assert not [glob for glob in shipped if fnmatch.fnmatchcase(rel, glob)]   # so no wheel ships it


def provenance_section(name: str) -> str:
    """Template ``name`` as :data:`PROVENANCE_FILE` holds it, provenance lines included."""
    text = PROVENANCE_FILE.read_text(encoding="utf-8")
    return text.split(f"<!-- template: {name} -->\n")[1].split("<!-- template: ")[0]


@pytest.mark.parametrize("name", ["agents-md-block.md", "agents-rules.md", "claude-md-block.md"])
@pytest.mark.repo
def test_each_template_is_its_provenance_section_and_every_rule_there_has_one(name: str) -> None:
    template = (TEMPLATES / name).read_text(encoding="utf-8")
    assert not [ln for ln in template.splitlines() if PROVENANCE.fullmatch(ln)]
    assert strip_provenance(provenance_section(name)) == template
    lines = provenance_section(name).splitlines()
    missing = []
    for i, line in enumerate(lines):
        if not line.startswith(("- ", "**")):
            continue
        end = next((j for j in range(i + 1, len(lines))
                    if not lines[j].strip() or lines[j].startswith(("- ", "<!--"))), len(lines))
        if end == len(lines) or not PROVENANCE.fullmatch(lines[end]):
            missing.append(line[:60])
    assert not missing, missing
