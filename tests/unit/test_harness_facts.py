"""M8.1: the harness facts fixture, what refresh-profiles renders from it, and the version-bump diff."""

from __future__ import annotations

import copy
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from specy_road.orchestration.harness import harness_facts as hf
from specy_road.bundled_scripts import refresh_profiles as rp
from specy_road.orchestration.model_profiles import load_profile
from specy_road.runtime_paths import project_template_root
from specy_road.orchestration.workers.worker_state import HARNESSES
from tests.support.extracted.harness_facts import run_main
from tests.support.line_breaks import BREAKS
OPUS = Path("model-profiles/anthropic-claude/claude-opus-5-5.md")
SOL = Path("model-profiles/openai-gpt/gpt-6.1-sol.md")




def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "r"
    shutil.copytree(project_template_root() / "model-profiles", repo / "model-profiles")
    return repo


def _facts() -> dict:
    return copy.deepcopy(hf.load_facts())


# --- A1: fixture and schema --------------------------------------------------

def test_the_shipped_fixture_validates_and_covers_every_supported_harness() -> None:
    facts = hf.load_facts()
    ids = [h["id"] for h in facts["harnesses"]]
    assert sorted(ids) == sorted(HARNESSES)   # one record per harness a roster entry may name
    for rec in facts["harnesses"]:
        facts_with_labels = [v for v in rec.values() if isinstance(v, dict) and "value" in v] + rec["git_actions"]
        assert all(f["label"] == "unverified" or f.get("source") for f in facts_with_labels), rec["id"]


@pytest.mark.parametrize("break_it, message", [
    (lambda r: r.pop("quota"), "'quota' is a required property"),
    (lambda r: r["hooks"].pop("source"), "'source' is a required property"),
    (lambda r: r["skill_dirs"].update(label="guessed"), "is not one of"),
    (lambda r: r["relationships"].update({"--worktree": "maybe"}), "is not one of"),
    (lambda r: r["executor_template"].update(value="claude -p"), "does not match"),
    (lambda r: r["git_actions"][0].pop("switch"), "'switch' is a required property"),
])
def test_the_schema_rejects_a_broken_record(tmp_path: Path, break_it, message: str) -> None:
    facts = _facts()
    break_it(facts["harnesses"][0])
    path = tmp_path / hf.FACTS_NAME
    path.write_text(yaml.safe_dump(facts), encoding="utf-8")
    with pytest.raises(hf.HarnessFactsError, match=message):
        hf.load_facts(path)


def test_an_unverified_fact_needs_no_source_and_a_duplicate_id_is_refused(tmp_path: Path) -> None:
    facts = _facts()
    facts["harnesses"][0]["hooks"] = {"value": "x", "label": "unverified"}
    assert hf.schema_errors(facts) == []
    facts["harnesses"].append(copy.deepcopy(facts["harnesses"][0]))
    path = tmp_path / hf.FACTS_NAME
    path.write_text(yaml.safe_dump(facts), encoding="utf-8")
    with pytest.raises(hf.HarnessFactsError, match="duplicate id 'claude-code'"):
        hf.load_facts(path)


# --- A2: rendering and drift -------------------------------------------------

def test_the_shipped_profiles_are_already_rendered_from_the_fixture() -> None:
    plan = hf.plan_render(project_template_root(), hf.load_facts())
    assert plan.findings == [] and plan.updates == {}


def test_dated_report_fills_checked_fields_and_leaves_unchecked_rows_unknown() -> None:
    """Checked 2026-11-19 rows fill prices and output limits; a missing or not-checked row stays unknown."""
    root = project_template_root() / "model-profiles"
    fable = load_profile(root / "anthropic-claude" / "claude-fable-5-2.md")
    sol = load_profile(root / "openai-gpt" / "gpt-6.2-sol.md")
    astra = load_profile(root / "openai-gpt" / "gpt-6.2-astra.md")
    assert fable.errors == [] and sol.errors == [] and astra.errors == []
    assert (fable.data["cost_usd_per_mtok"]["input"], fable.data["cost_usd_per_mtok"]["output"],
            fable.data["cost_usd_per_mtok"]["cached_input"]) == (8, 40, 0.2)
    assert fable.data["cost_usd_per_mtok"]["fast_input"] == "unknown"
    assert fable.data["access"]["output_tokens"] == "unknown" and fable.data["release_date"] == "unknown"
    fable_text = fable.path.read_text(encoding="utf-8")
    assert "CC-BILL" in fable_text and "no row for it" in fable_text
    assert sol.data["access"]["output_tokens"] == 128000 and sol.data["release_date"] == "unknown"
    assert (sol.data["cost_usd_per_mtok"]["input"], sol.data["cost_usd_per_mtok"]["cached_input"],
            sol.data["cost_usd_per_mtok"]["fast_output"]) == (2, 0.1, 20)
    sol_text = sol.path.read_text(encoding="utf-8")
    assert "SOL-PRICE" in sol_text and "SOL-ROLE is not checked" in sol_text
    assert "SOL-CODEX is not checked" in sol_text
    assert astra.data["access"]["output_tokens"] == 128000 and astra.data["release_date"] == "unknown"
    assert (astra.data["cost_usd_per_mtok"]["input"], astra.data["cost_usd_per_mtok"]["cached_input"],
            astra.data["cost_usd_per_mtok"]["fast_input"]) == (8, 0.4, 16)
    astra_text = astra.path.read_text(encoding="utf-8")
    assert "AST-PRICE" in astra_text and "AST-ROLE is not checked" in astra_text
    codex = hf.harness(hf.load_facts(), "codex")
    assert codex["headless_command"]["value"] == (
        "codex exec --json -m <id> -c sandbox_mode=workspace-write -c approval_policy=never "
        "-C <worktree> - (prompt on stdin)"
    )
    assert codex["executor_template"]["value"] == (
        "codex exec --model {api_id} --disable memories -c sandbox_mode=workspace-write "
        "-c approval_policy=never - < {prompt}"
    )
    multi = next(a for a in codex["git_actions"] if str(a["action"]).startswith("multi_agent"))
    assert "CX-FLAG-MULTI" in multi["action"] and "0.168.0" in multi["action"] and "agents.enabled" in multi["action"]
    assert multi["switch"].startswith("none; leave multi_agent on")
    assert "CX-TRUST" in codex["hooks"]["value"] and "0.169.0" in codex["hooks"]["value"]


def test_each_executor_template_renders_its_families_cli() -> None:
    facts = hf.load_facts()
    assert hf.rendered_cli(facts, "Anthropic Claude", "claude-opus-5-5") == (
        'CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 claude -p "<prompt>"'
    )
    assert hf.rendered_cli(facts, "OpenAI GPT", "gpt-6.1-sol").startswith("codex exec --model gpt-6.1-sol ")
    assert hf.rendered_cli(facts, "Cursor Composer", "unknown") == 'agent -p --force "<prompt>"'
    assert hf.rendered_cli(facts, "Google Gemini", "gemini-4-argon") is None


def test_a_hand_edited_cli_is_drift_and_render_puts_it_back(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / SOL
    shipped = prof.read_text(encoding="utf-8")
    prof.write_text(shipped.replace("approval_policy=never", "approval_policy=on-request"), encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert f"drift: {SOL.as_posix()}: access.cli is" in err and "1 rendered region(s) differ" in err
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert f"rendered {SOL.as_posix()} (drift:" in capsys.readouterr().out
    assert prof.read_text(encoding="utf-8") == shipped
    assert run_main("--check", "--repo-root", str(repo)) == 0


def test_an_edit_inside_the_readme_block_is_drift_but_edits_outside_it_are_not(tmp_path: Path, capsys) -> None:
    readme = _repo(tmp_path) / "model-profiles" / hf.README_NAME
    repo = readme.parent.parent
    text = readme.read_text(encoding="utf-8")
    readme.write_text(text.replace("# Model profiles", "# Our model profiles"), encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 0
    readme.write_text(readme.read_text(encoding="utf-8").replace("#### Codex CLI", "#### Codex"), encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 1
    assert "drift: model-profiles/README.md: the harness block differs" in capsys.readouterr().err
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert readme.read_text(encoding="utf-8") == text.replace("# Model profiles", "# Our model profiles")


def test_render_keeps_line_breaks_outside_the_regions_it_rewrites(tmp_path: Path) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 in a profile body and outside the README block survive a render."""
    repo = _repo(tmp_path)
    prof, readme = repo / SOL, repo / "model-profiles" / hf.README_NAME
    shipped, text = prof.read_text(encoding="utf-8"), readme.read_text(encoding="utf-8")
    profile_after = shipped + BREAKS + "\r\n"
    readme_after = text.replace("# Model profiles", "# Model profiles " + BREAKS, 1)
    prof.write_bytes(profile_after.replace("approval_policy=never", "approval_policy=on-request").encode("utf-8"))
    readme.write_bytes(readme_after.replace("#### Codex CLI", "#### Codex").encode("utf-8"))
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert prof.read_bytes() == profile_after.encode("utf-8")
    assert readme.read_bytes() == readme_after.encode("utf-8")


@pytest.mark.parametrize("edit", ["stale", "removed"])
def test_render_rewrites_a_crlf_profile_and_readme_keeping_their_line_endings(tmp_path: Path, edit: str) -> None:
    """A CRLF profile whose ``cli:`` is stale gets that line rewritten with its CRLF kept, and one whose
    ``cli:`` was removed gets it back after ``access:`` with that line's CRLF; every other line stays as it was.
    In a CRLF README only the block line the render changes (renamed) or adds back (removed, which moves every
    line below it) is written, with ``\\n``; every other line, in the block or outside it, keeps its CRLF."""
    repo = _repo(tmp_path)
    prof, readme = repo / SOL, repo / "model-profiles" / hf.README_NAME
    shipped, text = prof.read_text(encoding="utf-8"), readme.read_text(encoding="utf-8")
    crlf = shipped.replace("\n", "\r\n")
    cli = next(ln for ln in crlf.split("\n") if ln.startswith("  cli:"))
    stale = crlf.replace(cli, cli.replace("approval_policy=never", "approval_policy=on-request"))
    removed = crlf.replace(cli + "\n", "")
    prof.write_bytes({"stale": stale, "removed": removed}[edit].encode("utf-8"))
    want = {"stale": crlf, "removed": removed.replace("\naccess:\r\n", f"\naccess:\r\n{cli}\n", 1)}[edit]
    crlf_readme = text.replace("\n", "\r\n")
    heading = next(ln for ln in crlf_readme.split("\n") if ln.startswith("#### Codex CLI"))   # ends in \r
    readme.write_bytes(crlf_readme.replace(heading + "\n", {"stale": "#### Codex\r\n", "removed": ""}[edit])
                       .encode("utf-8"))
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert prof.read_bytes().decode("utf-8") == want
    assert readme.read_bytes().decode("utf-8") == crlf_readme.replace(heading + "\n", heading[:-1] + "\n")


def test_a_readme_without_the_block_is_behind_not_drift(tmp_path: Path, capsys) -> None:
    readme = _repo(tmp_path) / "model-profiles" / hf.README_NAME
    repo = readme.parent.parent
    text = readme.read_text(encoding="utf-8")
    start, end = text.index(hf.BLOCK_START), text.index(hf.BLOCK_END) + len(hf.BLOCK_END) + 2
    readme.write_text(text[:start] + text[end:], encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 0
    assert "behind: model-profiles/README.md: no harness block yet" in capsys.readouterr().out
    assert run_main("--render", "--dry-run", "--repo-root", str(repo)) == 0
    assert hf.BLOCK_START not in readme.read_text(encoding="utf-8")
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert readme.read_text(encoding="utf-8") == text


OLDER_START = ("<!-- >>> harness facts: rendered by `specy-road refresh-profiles --render` from "
               "harness-facts.yaml; do not edit inside <<< -->")


def test_a_block_under_an_older_start_marker_is_one_block_that_render_brings_current(
        tmp_path: Path, capsys) -> None:
    readme = _repo(tmp_path) / "model-profiles" / hf.README_NAME
    repo = readme.parent.parent
    text = readme.read_text(encoding="utf-8")
    readme.write_text(text.replace(hf.BLOCK_START, OLDER_START), encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert "drift: model-profiles/README.md: the harness block differs" in err
    assert "markers are" not in err
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert readme.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("damage", [
    lambda text: text.replace(hf.BLOCK_START + "\n", ""),
    lambda text: text.replace(hf.BLOCK_END + "\n", ""),
    lambda text: text.replace(hf.BLOCK_START, "@@").replace(hf.BLOCK_END, hf.BLOCK_START).replace("@@", hf.BLOCK_END),
], ids=["start-deleted", "end-deleted", "swapped"])
def test_a_damaged_marker_pair_is_drift_and_render_leaves_it_byte_identical(tmp_path: Path, capsys, damage) -> None:
    readme = _repo(tmp_path) / "model-profiles" / hf.README_NAME
    repo = readme.parent.parent
    readme.write_text(damage(readme.read_text(encoding="utf-8")), encoding="utf-8")
    before = readme.read_bytes()
    assert run_main("--check", "--repo-root", str(repo)) == 1
    assert "drift: model-profiles/README.md: the harness block markers are" in capsys.readouterr().err
    assert run_main("--render", "--repo-root", str(repo)) == 1
    out, err = capsys.readouterr()
    assert "cannot render model-profiles/README.md" in err and "rendered model-profiles/README.md" not in out
    assert readme.read_bytes() == before


def test_render_restores_a_removed_cli_and_check_then_passes(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / SOL
    shipped = prof.read_text(encoding="utf-8")
    cli_line = next(line for line in shipped.splitlines() if line.startswith("  cli: "))
    prof.write_text(shipped.replace(cli_line + "\n", ""), encoding="utf-8")
    assert run_main("--check", "--repo-root", str(repo)) == 1
    assert run_main("--render", "--repo-root", str(repo)) == 0
    assert f"rendered {SOL.as_posix()} (drift: access.cli is None" in capsys.readouterr().out
    assert run_main("--check", "--repo-root", str(repo)) == 0
    head = yaml.safe_load(prof.read_text(encoding="utf-8").split("---\n")[1])
    assert head["access"]["cli"] == yaml.safe_load(cli_line.strip())["cli"]
    assert prof.read_text(encoding="utf-8").split("---\n")[2] == shipped.split("---\n")[2]


def _render_refuses(repo: Path, prof: Path, capsys) -> None:
    """``--check`` and ``--render`` both exit 1, render names the profile and leaves its bytes alone."""
    before = prof.read_bytes()
    assert run_main("--check", "--repo-root", str(repo)) == 1
    assert run_main("--render", "--repo-root", str(repo)) == 1
    out, err = capsys.readouterr()
    rel = prof.relative_to(repo).as_posix()
    assert f"cannot render {rel}" in err and f"rendered {rel}" not in out
    assert prof.read_bytes() == before


def test_render_refuses_a_folded_cli_and_leaves_it_byte_identical(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / SOL
    shipped = prof.read_text(encoding="utf-8")
    cli_line = next(line for line in shipped.splitlines() if line.startswith("  cli: "))
    prof.write_text(shipped.replace(cli_line, '  cli: >-\n    codex exec --model custom\n\n    "<prompt>"'),
                    encoding="utf-8")
    _render_refuses(repo, prof, capsys)


def test_render_refuses_a_four_space_access_mapping_and_leaves_it_byte_identical(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / SOL
    head, sep, body = prof.read_text(encoding="utf-8").partition("\n---\n")
    start = head.index("\naccess:\n") + len("\naccess:\n")
    end = head.index("\ncost_usd_per_mtok:")
    children = [("  " + ln) for ln in head[start:end].split("\n")]
    children = [ln.replace("approval_policy=never", "approval_policy=on-request") for ln in children]
    prof.write_text(head[:start] + "\n".join(children) + head[end:] + sep + body, encoding="utf-8")
    assert yaml.safe_load(prof.read_text(encoding="utf-8").split("---\n")[1])["access"]["cli"]   # valid YAML
    _render_refuses(repo, prof, capsys)


def test_a_profile_whose_front_matter_does_not_parse_is_drift(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / OPUS
    prof.write_text(prof.read_text(encoding="utf-8").replace("family: Anthropic Claude", "family: [unclosed"),
                    encoding="utf-8")
    _render_refuses(repo, prof, capsys)
    assert run_main("--check", "--repo-root", str(repo)) == 1
    assert f"drift: {OPUS.as_posix()}: front matter does not parse" in capsys.readouterr().err


def test_render_fails_on_a_region_it_cannot_write(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / SOL
    text = prof.read_text(encoding="utf-8")
    start = text.index("\naccess:\n") + 1
    end = text.index("\ncost_usd_per_mtok:")
    prof.write_text(text[:start] + "access: { cli: none }" + text[end:], encoding="utf-8")
    assert run_main("--render", "--repo-root", str(repo)) == 1
    out, err = capsys.readouterr()
    assert f"cannot render {SOL.as_posix()}" in err and f"rendered {SOL.as_posix()}" not in out
    assert "access: { cli: none }" in prof.read_text(encoding="utf-8")


def test_the_default_refresh_reports_drift_without_failing_or_rewriting(tmp_path: Path, capsys) -> None:
    repo = _repo(tmp_path)
    prof = repo / OPUS
    prof.write_text(prof.read_text(encoding="utf-8").replace('claude -p "<prompt>"', "claude -p {prompt}"),
                    encoding="utf-8")
    assert run_main("--repo-root", str(repo)) == 0
    assert f"drift: {OPUS.as_posix()}" in capsys.readouterr().err
    assert "claude -p {prompt}" in prof.read_text(encoding="utf-8")


def test_render_quotes_a_cli_yaml_would_misread() -> None:
    text = "---\nfamily: f\naccess:\n  cli: old\n  subagents: no\n---\nbody\n"
    out = hf.render_profile(text, "tool --opt: x #not-a-comment <prompt>")
    head = yaml.safe_load(out.split("---\n")[1])
    assert head["access"]["cli"] == "tool --opt: x #not-a-comment <prompt>"
    assert out.endswith("---\nbody\n")


# --- A3: version-bump diff ---------------------------------------------------

HELP = "Usage: tool [options]\n\nOptions:\n  --model <m>   Model\n\nCommands:\n  exec   Run\n  login|auth   Log in\n"


def _capture(version: str, help_text: str = HELP, **extra: str) -> dict[str, str]:
    """Every file any shipped record's capture_commands names (codex: help-exec.txt and its features
    inventory; cursor: its models inventory)."""
    return {hf.VERSION_FILE: version + "\n", "help.txt": help_text, "help-exec.txt": "",
            "inventory-features.txt": "", "inventory-models.txt": "", **extra}


def test_identifiers_are_flags_command_rows_and_inventory_lines() -> None:
    assert hf.identifiers("help.txt", HELP) == {"--model", "exec", "login", "auth"}
    assert hf.identifiers("inventory-slash.txt", "/batch  run many\n\n/loop\n") == {"/batch", "/loop"}


@pytest.mark.parametrize("word", hf.WORKFLOW_WORDS)
def test_a_new_identifier_with_a_workflow_word_fails_until_assigned(word: str) -> None:
    facts = _facts()
    flag = f"--auto-{word}-x"
    new = _capture("1.1", HELP + f"\nOptions:\n  {flag}   New\n")
    diff = hf.classify_capture(facts, "codex", _capture("1.0"), new)
    assert not diff.ok and diff.unassigned == {flag: word}
    facts["harnesses"][1]["relationships"][flag] = "avoid"
    diff = hf.classify_capture(facts, "codex", _capture("1.0"), new)
    assert diff.ok and diff.assigned == {flag: "avoid"} and diff.version == ("1.0", "1.1")


def test_new_subcommands_and_inventory_entries_are_classified_too() -> None:
    new = _capture("2", HELP + "  autopilot   Go\n", **{"inventory-slash.txt": "/schedule\n/help\n"})
    diff = hf.classify_capture(_facts(), "cursor", _capture("1"), new)
    assert diff.unassigned == {"autopilot": "autopilot", "/schedule": "schedule"}
    assert diff.other == ["/help"]


def test_a_neutral_addition_passes_and_a_removal_is_listed() -> None:
    old = _capture("1", HELP + "  --gone   Old\n")
    diff = hf.classify_capture(_facts(), "claude-code", old, _capture("2", HELP + "  --colour   New\n"))
    assert diff.ok and diff.other == ["--colour"] and diff.removed == ["--gone"]


def test_the_accepted_captures_pass_against_an_empty_baseline() -> None:
    """Every workflow identifier the shipped captures contain already has a relationship."""
    facts = hf.load_facts()
    with_binary = [h["id"] for h in facts["harnesses"] if h.get("capture_commands")]
    assert set(with_binary) == set(HARNESSES) - {"generic"}   # generic runs the profile's own access.cli
    for hid in with_binary:
        accepted = hf.read_capture(hf.bundled_captures_dir() / hid)
        assert set(accepted) == set(hf.harness(facts, hid)["capture_commands"]), hid   # inventories included
        assert hf.classify_capture(facts, hid, {}, accepted).ok, hid
        assert hf.harness(facts, hid)["version"]["value"] in accepted[hf.VERSION_FILE], hid


def test_a_capture_reads_back_its_line_breaks(tmp_path: Path) -> None:
    """A captured file holding CRLF, a lone CR, U+0085, U+2028 and U+2029 reads back as written."""
    capture = _capture("codex-cli 0.165.0\r", HELP + BREAKS + "\r\n")
    hf.write_capture(tmp_path, capture)
    assert hf.read_capture(tmp_path) == capture


def test_capture_cli_fails_on_unassigned_and_accept_stores_a_passing_one(tmp_path: Path, monkeypatch, capsys) -> None:
    accepted = tmp_path / "accepted"
    monkeypatch.setattr(hf, "bundled_captures_dir", lambda: accepted)
    hf.write_capture(accepted / "codex", _capture("codex-cli 0.165.0"))
    bad, good = tmp_path / "bad", tmp_path / "good"
    hf.write_capture(bad, _capture("codex-cli 0.167.0", HELP + "  --auto-push   New\n"))
    hf.write_capture(good, _capture("codex-cli 0.167.0", HELP + "  --colour   New\n"))
    assert run_main("--capture", "codex", "--from", str(bad), "--accept") == 1
    assert "UNASSIGNED --auto-push: contains 'push'" in capsys.readouterr().err
    assert "0.165.0" in (accepted / "codex" / hf.VERSION_FILE).read_text()
    assert run_main("--capture", "codex", "--from", str(good)) == 0
    assert "0.165.0" in (accepted / "codex" / hf.VERSION_FILE).read_text()
    snapshot = {p.name: p.read_bytes() for p in (accepted / "codex").iterdir()}
    assert run_main("--capture", "codex", "--from", str(good), "--accept", "--dry-run") == 0
    assert "would accept as" in capsys.readouterr().out
    assert {p.name: p.read_bytes() for p in (accepted / "codex").iterdir()} == snapshot
    assert run_main("--capture", "codex", "--from", str(good), "--accept") == 0
    out = capsys.readouterr().out
    assert "new --colour: no workflow word" in out and "note: update codex's version" in out
    assert hf.read_capture(accepted / "codex") == hf.read_capture(good)


def test_an_incomplete_capture_is_refused_and_the_accepted_one_is_kept(tmp_path: Path, monkeypatch, capsys) -> None:
    accepted = tmp_path / "accepted"
    shutil.copytree(hf.bundled_captures_dir() / "codex", accepted / "codex")
    (accepted / "codex" / "inventory-features.txt").write_text("memories  on\n", encoding="utf-8")
    monkeypatch.setattr(hf, "bundled_captures_dir", lambda: accepted)
    before = hf.read_capture(accepted / "codex")
    version_only, no_inventory = tmp_path / "version-only", tmp_path / "no-inventory"
    hf.write_capture(version_only, {hf.VERSION_FILE: "codex-cli 0.166.0\n"})
    hf.write_capture(no_inventory, {**{k: v for k, v in before.items() if k != "inventory-features.txt"},
                                    hf.VERSION_FILE: "codex-cli 0.166.0\n"})
    assert run_main("--capture", "codex", "--from", str(version_only), "--accept") == 1
    assert "incomplete codex capture: no help-exec.txt, help.txt, inventory-features.txt" in capsys.readouterr().err
    assert run_main("--capture", "codex", "--from", str(no_inventory), "--accept") == 1
    assert "incomplete codex capture: no inventory-features.txt" in capsys.readouterr().err
    assert hf.read_capture(accepted / "codex") == before


def test_a_version_bump_without_its_inventory_is_refused_before_accept(tmp_path: Path, monkeypatch, capsys) -> None:
    accepted = tmp_path / "accepted"
    shutil.copytree(hf.bundled_captures_dir() / "cursor", accepted / "cursor")
    monkeypatch.setattr(hf, "bundled_captures_dir", lambda: accepted)
    before = {p.name: p.read_bytes() for p in (accepted / "cursor").iterdir()}
    assert "inventory-models.txt" in before
    bump = tmp_path / "bump"
    hf.write_capture(bump, {k: v.decode() for k, v in before.items() if k != "inventory-models.txt"})
    (bump / hf.VERSION_FILE).write_text("2026.11.01-abc1234\n", encoding="utf-8")
    assert run_main("--capture", "cursor", "--from", str(bump), "--accept") == 1
    assert "incomplete cursor capture: no inventory-models.txt" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in (accepted / "cursor").iterdir()} == before


def test_capture_runs_the_fixture_commands(monkeypatch) -> None:
    facts = _facts()
    facts["harnesses"][0]["capture_commands"] = {
        hf.VERSION_FILE: [sys.executable, "-c", "print('9.9')"],
        "help.txt": [sys.executable, "-c", f"print({HELP!r})"],
    }
    monkeypatch.setattr(hf, "load_facts", lambda path=None: facts)
    assert rp.capture("claude-code", None) == {hf.VERSION_FILE: "9.9\n", "help.txt": HELP + "\n"}
    facts["harnesses"][0]["capture_commands"]["help.txt"] = [sys.executable, "-c", "raise SystemExit(3)"]
    with pytest.raises(ValueError, match="exited 3"):
        rp.capture("claude-code", None)


def test_capture_needs_a_version_file_and_a_known_harness(tmp_path: Path, capsys) -> None:
    with pytest.raises(hf.HarnessFactsError, match="version.txt"):
        hf.classify_capture(_facts(), "codex", {}, {"help.txt": HELP})
    with pytest.raises(hf.HarnessFactsError, match="no harness 'copilot'"):
        hf.harness(_facts(), "copilot")
    assert run_main("--capture", "codex", "--from", str(tmp_path)) == 1
    assert "no *.txt capture files" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        rp.main(["--accept"])


def test_the_generic_harness_has_no_binary_to_capture(tmp_path: Path, capsys) -> None:
    assert run_main("--capture", "generic") == 1
    assert "generic has no capture_commands" in capsys.readouterr().err
    hf.write_capture(tmp_path, {hf.VERSION_FILE: "my-tool 1.0\n"})
    assert run_main("--capture", "generic", "--from", str(tmp_path)) == 0
