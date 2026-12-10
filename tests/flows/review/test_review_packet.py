"""Tests for specy-road review-packet."""

from __future__ import annotations

from tests.support import REPO
import json
from datetime import date
from pathlib import Path

import pytest

from tests.support.review import (
    NODE,
    commit_file,
    diverge,
    git_root_relative,
    make_layout_finish_repo,
    make_review_repo,
    git,
)
from tests.support.line_breaks import BREAKS
from tests.support.extracted.nested_repo_worktrees import COVERED, add_nested_repo

from specy_road.bundled_scripts import review_packet as rp
from specy_road.bundled_scripts.review_packet import UNCOMMITTED_REF_NOTE
from specy_road.review_files import PACKET_NAME, reviews_dir
from specy_road.review_target import resolve_target
#: Goldens recorded before the packet fragments folded. Git dates and the
#: packet's generated date are fixed; the fixture path is written ``<ROOT>``.
PACKET_GOLDEN = REPO / "tests" / "parity" / "golden" / "packet"
_PACKET_DAY = date(2020, 1, 15)
_GIT_DAY = "2020-01-15T00:00:00+00:00"


def test_packet_names_commit_base_and_acceptance(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    chunk = "roadmap/phases/M1.json"
    commit_file(repo, chunk, json.dumps({"nodes": [{**NODE, "acceptance": ["reviewed text"]}]}),
                "change the reviewed criterion")
    (repo / chunk).write_text(json.dumps({"nodes": [{**NODE, "acceptance": ["dirty criterion"]}]}))
    head = git(repo, "rev-parse", "HEAD")
    base = git(repo, "rev-parse", "dev")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert f"**Commit under review:** `{head}` (`feature/rm-thing`)" in text
    assert f"**Base:** `{base}`" in text
    assert f"Reviewed at `{head}`; integration at `{base}`" in text
    assert "- **A1:** reviewed text" in text and "dirty criterion" not in text
    assert "- **A1:** a.py exists\n- **A2:** nothing else breaks" in text
    assert "+print('a')" in text


def test_packet_flags_paths_outside_touch_zones(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    reg = repo / "roadmap" / "registry.yaml"   # mark-implementation-reviewed's approval, then more work
    commit_file(repo, "roadmap/registry.yaml", reg.read_text().replace("pending", "approved"), "approve")
    commit_file(repo, "src/a.py", "print('b')\n", "more")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "- `src/a.py`\n" in text
    assert "- `docs/x.md`  **← outside touch zones**" in text
    assert "1 path(s) outside the touch zones" in text
    assert f"- `roadmap/registry.yaml`{rp.BOOKKEEPING_MARK}\n" in text
    assert rp.BOOKKEEPING_NOTE in text and "+  implementation_review: approved" in text   # shown, labelled


def test_zones_added_to_the_node_on_the_branch_count_from_a_checkout_on_dev(tmp_path: Path) -> None:
    """A1: the node's touch_zones are read at the reviewed commit and joined to the claim row's."""
    repo = make_review_repo(tmp_path)
    chunk = repo / "roadmap" / "phases" / "M1.json"
    commit_file(repo, "roadmap/phases/M1.json", json.dumps({"nodes": [{**NODE, "touch_zones": ["src", "docs"]}]}),
                "zones")
    git(repo, "checkout", "-q", "dev")
    assert json.loads(chunk.read_text())["nodes"][0]["touch_zones"] == ["src"]   # dev has not seen the edit
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "- `docs/x.md`\n" in text and "outside touch zones" not in text
    assert "- **Touch zones:** `src`, `docs`" in text


def test_zones_fall_back_to_the_claim_when_the_node_is_unreadable_at_the_commit(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    commit_file(repo, "roadmap/phases/M1.json", "not json", "break the chunk")
    git(repo, "checkout", "-q", "dev")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "- `docs/x.md`  **← outside touch zones**" in text and "- **Touch zones:** `src`\n" in text


def test_packet_reviews_branch_tip_without_switching(tmp_path: Path) -> None:
    """A coordinator on dev still gets the feature branch's diff."""
    repo = make_review_repo(tmp_path)
    tip = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "dev")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert f"`{tip}` (`feature/rm-thing`)" in text
    assert git(repo, "branch", "--show-current") == "dev"


def test_packet_includes_summary_ready_verify_and_run_commands(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    (repo / "work").mkdir()
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Summary\nDid it.\n")
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True)
    (d / "READY-exec.md").write_text(
        "---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\n"
        f"commit: {head}\nbase: {git(repo, 'rev-parse', 'dev')}\n"
        "changed_paths: [src/a.py]\nverify:\n  - {cmd: pytest, exit: 0, tail: '9 passed'}\n---\n"
    )
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=["echo checked"])
    assert "Did it." in text
    assert "### `pytest` → exit 0" in text and "9 passed" in text
    assert "### `echo checked` → exit 0 (run by review-packet)" in text
    assert "not the commit under review" not in text


def test_packet_header_names_policy_source_and_generation(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert f"- **Policy source:** `refs/heads/dev` @ `{git(repo, 'rev-parse', 'dev')}`" in text
    assert f"by review-packet at HEAD `{head}`" in text and "- **Generated:** " in text


def test_packet_policy_source_error_is_printed(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    git(repo, "branch", "-m", "dev", "gone")
    text = rp.build_packet(repo, "M1.1", ref="feature/rm-thing", verify_cmds=[])
    assert "- **Policy source:** _integration branch 'dev'" in text and "fails closed" in text


def test_each_section_states_its_provenance(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    (repo / "work").mkdir()
    (repo / "work" / "implementation-summary-M1.1.md").write_text("Did it.\n")
    d = reviews_dir(repo, "M1.1")
    d.mkdir(parents=True)
    (d / "READY-exec.md").write_text(
        f"---\nnode_id: M1.1\nagent: exec\nbranch: feature/rm-thing\ncommit: {head}\n"
        f"base: {git(repo, 'rev-parse', 'dev')}\nchanged_paths: [src/a.py]\nverify: [{{cmd: pytest, exit: 0}}]\n---\n"
    )
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=["echo hi"])
    assert text.count(rp.RENDERED) == 1
    assert text.count(rp.ASSERTED) == 1           # READY tails; the summary is not committed here
    assert text.count(rp.ASSERTED_WORKING_TREE) == 1
    assert text.count("_Computed by review-packet from git (`") == 5   # uncommitted refs, changed paths, integrity, tests at risk, diff
    assert text.count(f"_Run now by review-packet at HEAD `{head}`._") == 1
    assert f"## Implementation summary\n\n{rp.ASSERTED_WORKING_TREE}\n\nDid it." in text


def test_packet_test_integrity_section_is_stable_and_lists_findings(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    commit_file(repo, "tests/test_leaf.py", "def test_ok():\n    assert 1\n", "baseline test")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "dev", "--no-edit")
    text_a = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    text_b = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    start = "## Test integrity\n"
    sec_a = text_a.split(start, 1)[1].split("\n## Diff\n", 1)[0]
    sec_b = text_b.split(start, 1)[1].split("\n## Diff\n", 1)[0]
    assert sec_a == sec_b
    assert "_none_" in sec_a
    commit_file(repo, "tests/test_leaf.py", "def test_ok():\n    pass\n", "weaken")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    block = text.split(start, 1)[1].split("\n## Diff\n", 1)[0]
    assert "assert-loss: tests/test_leaf.py::test_ok 1->0" in block
    capped = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=1)   # a capped diff keeps it
    assert capped.split(start, 1)[1].split("\n## Diff\n", 1)[0] == block and "**Diff capped at 1 lines**" in capped


def test_main_writes_packet_file(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    rp.main(["M1.1", "--repo-root", str(repo)])
    out = reviews_dir(repo, "M1.1") / PACKET_NAME
    assert out.is_file()
    assert str(out) in capsys.readouterr().out
    # -o adds a copy; the canonical path `prompt --role reviewer` reads is still written
    out.unlink()
    extra = tmp_path / "elsewhere.md"
    rp.main(["M1.1", "-o", str(extra), "--repo-root", str(repo)])
    assert out.read_text() == extra.read_text() and "+print('a')" in extra.read_text()
    printed = capsys.readouterr().out
    assert f"Wrote {out}" in printed and f"Wrote {extra}" in printed


@pytest.mark.parametrize(("case", "line"), [
    ("clean", "- **Trial merge:** `refs/heads/dev` is 1 commit(s) ahead; merges cleanly\n"),
    ("bookkeeping", "conflicts on bookkeeping only (`planning/M1.1_thing_"),
    ("code", "- **Trial merge:** `refs/heads/dev` is 1 commit(s) ahead; **conflicts on `src/a.py`**\n"),
])
def test_packet_reports_trial_merge_with_integration_branch(tmp_path: Path, case: str, line: str) -> None:
    repo = make_review_repo(tmp_path)
    assert "- **Trial merge:** up to date with `refs/heads/dev`" in rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    diverge(repo, case)
    tip = git(repo, "rev-parse", "feature/rm-thing")
    for base in (None, tip):   # --base moves the diff range only; the trial merge stays on the integration branch
        text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], base=base)
        assert line in text
        assert ("**Stop: refs/heads/dev is 1 commit(s) ahead and a trial merge conflicts on src/a.py: "
                "merge it into this branch and resolve before review.**" in text) == (case == "code")


def test_an_empty_merge_base_diff_is_explained_and_base_sets_the_range(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    before = git(repo, "rev-parse", "dev")
    git(repo, "update-ref", "refs/heads/dev", "feature/rm-thing")   # the leaf is already merged
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "_(the diff is empty: `" in text and "`review packet --base <ref>` sets the diff range" in text
    assert "warning: the diff is empty" in capsys.readouterr().err
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], base=before)
    assert f"**Base:** `{before}` (merge base with `{before}`)" in text and "+print('a')" in text
    assert "warning:" not in capsys.readouterr().err
    with pytest.raises(SystemExit) as e:
        rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], base="no-such-ref")
    assert e.value.code == 1 and "--base 'no-such-ref' does not resolve" in capsys.readouterr().err


def test_diff_past_the_cap_keeps_first_files_whole_lists_the_rest_and_writes_the_patch(tmp_path: Path) -> None:
    """A1: whole files up to --max-diff-lines, +/- counts for the rest, DIFF.patch named."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, "src/big.py", "".join(f"x{i} = {i}\n" for i in range(300)), "big")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=40)
    patch = reviews_dir(repo, "M1.1") / rp.DIFF_NAME
    assert "**Diff capped at 40 lines**" in text and f"the full diff is at `{patch}`" in text
    assert "- `src/big.py` (+300 -0) — not inlined" in text
    assert "+print('a')" in text and "x299 = 299" not in text   # git orders docs/x.md, src/a.py, src/big.py
    assert "x299 = 299" in patch.read_text() and "+print('a')" in patch.read_text()


def test_max_diff_lines_zero_means_no_cap_and_no_patch(tmp_path: Path) -> None:
    """A1: 0 inlines everything and removes a DIFF.patch left by an earlier capped run."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, "src/big.py", "".join(f"x{i} = {i}\n" for i in range(2000)), "big")
    patch = reviews_dir(repo, "M1.1") / rp.DIFF_NAME
    rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=1)
    assert patch.is_file()
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=0)
    assert all(s in text for s in ("+print('a')", "x0 = 0", "x1999 = 1999")) and "Diff capped" not in text
    assert rp.DIFF_NAME not in text and not patch.exists()


def test_a_packet_under_the_cap_is_byte_identical_to_an_uncapped_one(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    assert rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[]) == \
        rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=0)
    assert not (reviews_dir(repo, "M1.1") / rp.DIFF_NAME).exists()


def test_main_passes_max_diff_lines_through(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    rp.main(["M1.1", "--max-diff-lines", "1", "--repo-root", str(repo)])
    text = (reviews_dir(repo, "M1.1") / PACKET_NAME).read_text()
    assert "**Diff capped at 1 lines**" in text and "the first 0 of 2 changed file(s)" in text
    assert "- `docs/x.md` (+1 -0) — not inlined" in text and "- `src/a.py` (+1 -0) — not inlined" in text
    assert (reviews_dir(repo, "M1.1") / rp.DIFF_NAME).is_file()


def test_the_packet_and_its_patch_keep_line_breaks(tmp_path: Path) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 in the title and in a changed file's line reach the
    packet, its inlined diff and DIFF.patch unchanged."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, "roadmap/phases/M1.json", json.dumps({"nodes": [{**NODE, "title": BREAKS}]}), "title")
    commit_file(repo, "src/b.txt", BREAKS + "\n", "breaks")
    rp.main(["M1.1", "--repo-root", str(repo)])
    packet = (reviews_dir(repo, "M1.1") / PACKET_NAME).read_bytes().decode("utf-8")
    assert f"**Title:** {BREAKS}" in packet   # the brief's lines are split on \n only
    assert f"# Review packet: `M1.1` — {BREAKS}" in packet and "\n+" + BREAKS.replace("\n", "\n+") + "\n" in packet
    rp.main(["M1.1", "--max-diff-lines", "1", "--repo-root", str(repo)])
    assert "\n+" + BREAKS.replace("\n", "\n+") + "\n" in (reviews_dir(repo, "M1.1") / rp.DIFF_NAME).read_bytes().decode("utf-8")


def test_a_few_long_minified_lines_past_the_byte_budget_are_listed_with_their_size(tmp_path: Path) -> None:
    """A1: three 100 KB lines are well under --max-diff-lines but past the default byte budget."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, "src/zz.min.js", "".join(f"var a{i}={'x' * 100_000};\n" for i in range(3)), "minified")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    patch = reviews_dir(repo, "M1.1") / rp.DIFF_NAME
    assert f"**Diff capped at {rp.MAX_DIFF_LINES} lines** and **{rp.MAX_DIFF_BYTES} bytes**" in text
    assert "the first 2 of 3 changed file(s)" in text and "+print('a')" in text
    size = len(next(c for c in patch.read_text().split("diff --git ") if "zz.min.js" in c).encode()) + 11
    assert f"- `src/zz.min.js` (+3 -0) — not inlined ({size} bytes of diff)" in text
    assert "x" * 1000 not in text and len(text.encode()) < rp.MAX_DIFF_BYTES and "x" * 100_000 in patch.read_text()


def test_max_diff_bytes_zero_lifts_the_byte_cap(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    commit_file(repo, "src/zz.min.js", f"var a={'x' * 300_000};\n", "minified")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_bytes=0)
    assert "x" * 300_000 in text and "Diff capped" not in text
    assert not (reviews_dir(repo, "M1.1") / rp.DIFF_NAME).exists()


def test_a_generated_bundle_is_listed_as_generated_and_never_inlined(tmp_path: Path) -> None:
    """A2: a file under GENERATED_PATHS is listed even with both budgets off; DIFF.patch holds it."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, f"{rp.GENERATED_PATHS[0]}assets/index.js", "bundle()\n", "rebuild the GUI")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=0, max_diff_bytes=0)
    assert "**Diff not inlined in full**" in text and rp.GENERATED_NOTE in text
    assert f"- `{rp.GENERATED_PATHS[0]}assets/index.js` (+1 -0) — not inlined, generated (" in text
    assert "+bundle()" not in text and "+print('a')" in text
    assert "+bundle()" in (reviews_dir(repo, "M1.1") / rp.DIFF_NAME).read_text()


def test_a_linguist_generated_path_at_the_reviewed_commit_is_never_inlined(tmp_path: Path) -> None:
    """A2: .gitattributes is read at the commit under review, not from the working tree."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, ".gitattributes", "src/gen.py linguist-generated\n", "attrs")
    commit_file(repo, "src/gen.py", "made = 1\n", "generated module")
    (repo / ".gitattributes").unlink()
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "- `src/gen.py` (+1 -0) — not inlined, generated (" in text and "+made = 1" not in text
    assert "+src/gen.py linguist-generated" in text and "the first 3 of 4 changed file(s)" in text


def test_a_large_lockfile_sorting_first_is_listed_and_later_files_are_inlined(tmp_path: Path) -> None:
    """A2: a lockfile with no .gitattributes entry is generated and does not use up the budgets."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, "package-lock.json", "".join(f'"dep{i}": "1.0.{i}",\n' for i in range(3000)), "lock")
    commit_file(repo, "gui/yarn.lock", "dep@1:\n", "nested lock")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "- `package-lock.json` (+3000 -0) — not inlined, generated (" in text and '"dep0"' not in text
    assert "- `gui/yarn.lock` (+1 -0) — not inlined, generated (" in text and rp.GENERATED_NOTE in text
    assert "+print('a')" in text and "+# x" in text and "the first 2 of 4 changed file(s)" in text


def test_linguist_generated_false_inlines_a_lockfile(tmp_path: Path) -> None:
    """A2: a .gitattributes entry at the reviewed commit decides for a lockfile."""
    repo = make_review_repo(tmp_path)
    commit_file(repo, ".gitattributes", "uv.lock linguist-generated=false\n", "attrs")
    commit_file(repo, "uv.lock", "version = 1\n", "lock")
    commit_file(repo, "Cargo.lock", "version = 3\n", "cargo lock")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "+version = 1" in text and "- `uv.lock` (" not in text
    assert "- `Cargo.lock` (+1 -0) — not inlined, generated (" in text and "+version = 3" not in text


def test_main_passes_max_diff_bytes_through(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    rp.main(["M1.1", "--max-diff-bytes", "1", "--repo-root", str(repo)])
    text = (reviews_dir(repo, "M1.1") / PACKET_NAME).read_text()
    assert f"**Diff capped at {rp.MAX_DIFF_LINES} lines** and **1 bytes**" in text
    assert "the first 0 of 2 changed file(s)" in text and "- `src/a.py` (+1 -0) — not inlined (" in text


def _uncommitted_block(text: str) -> str:
    start = "## Uncommitted references\n"
    return text.split(start, 1)[1].split("\n## Changed paths\n", 1)[0]


def test_packet_warns_when_a_planning_sheet_names_an_uncommitted_file(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    sheet = repo / NODE["planning_dir"]
    commit_file(repo, NODE["planning_dir"], sheet.read_text() + "\nTrack `shared/missing.md`.\n", "cite missing")
    (repo / "shared").mkdir(exist_ok=True)
    (repo / "shared" / "missing.md").write_text("untracked\n", encoding="utf-8")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    block = _uncommitted_block(text)
    assert UNCOMMITTED_REF_NOTE in block and "- `shared/missing.md`" in block
    assert "warning: `shared/missing.md` is named in the packet but not at commit" in capsys.readouterr().err


def test_packet_is_silent_when_a_named_file_is_at_the_reviewed_commit(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    commit_file(repo, "shared/ok.md", "# ok\n", "shared contract")
    sheet = repo / NODE["planning_dir"]
    commit_file(repo, NODE["planning_dir"], sheet.read_text() + "\nSee `shared/ok.md`.\n", "cite shared")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "_none_" in _uncommitted_block(text)
    assert "shared/ok.md" not in capsys.readouterr().err


def test_packet_ignores_path_like_tokens_that_are_not_repository_paths(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    sheet = repo / NODE["planning_dir"]
    commit_file(
        repo,
        NODE["planning_dir"],
        sheet.read_text() + "\nUse branch `feature/rm-thing` and `path/to/nowhere`; "
        "not `src/a.py::test_ok`, `docs/x.md:12` or `docs/x.md#anchor`.\n",
        "path-like noise",
    )
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    assert "_none_" in _uncommitted_block(text)
    err = capsys.readouterr().err
    assert "path/to/nowhere" not in err and "feature/rm-thing" not in err
    assert "src/a.py" not in err and "docs/x.md" not in err
    assert "docs/x.md#anchor" not in err


def test_packet_warns_when_an_untracked_file_lives_outside_the_top_allowlist(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    (repo / "app").mkdir()
    (repo / "app" / "x.py").write_text("x\n", encoding="utf-8")
    sheet = repo / NODE["planning_dir"]
    commit_file(repo, NODE["planning_dir"], sheet.read_text() + "\nTrack `app/x.py`.\n", "cite app")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    block = _uncommitted_block(text)
    assert UNCOMMITTED_REF_NOTE in block and "- `app/x.py`" in block
    assert "warning: `app/x.py` is named in the packet but not at commit" in capsys.readouterr().err


def test_packet_accepts_a_git_root_path_named_in_a_nested_layout_brief(tmp_path: Path, capsys) -> None:
    git_top, project = make_layout_finish_repo(tmp_path, "nested")
    commit_file(git_top, "tests/at-git-root.py", "ok\n", "at git root")
    sheet = project / NODE["planning_dir"]
    commit_file(
        git_top,
        git_root_relative(git_top, project, NODE["planning_dir"]),
        sheet.read_text() + "\nSee `src/a.py` and `tests/at-git-root.py`.\n",
        "cite committed",
    )
    text = rp.build_packet(project, "M1.1", ref=None, verify_cmds=[])
    assert "_none_" in _uncommitted_block(text)
    err = capsys.readouterr().err
    assert "src/a.py" not in err and "tests/at-git-root.py" not in err


_SUMMARY_REL = "work/implementation-summary-M1.1.md"


def _summary_section(text: str) -> str:
    return text.split("## Implementation summary\n", 1)[1].split("\n## ", 1)[0]


@pytest.mark.parametrize("where", ["leaf", "both", "committed", "neither"])
def test_review_packet_cli_reads_the_leaf_worktree_summary(tmp_path: Path, where: str) -> None:
    """The public CLI prefers the committed copy, then the leaf worktree, then this checkout."""
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    leaf = tmp_path / "leaf"
    git(repo, "worktree", "add", "-q", str(leaf), "feature/rm-thing")
    leaf_file, checkout_file = leaf / _SUMMARY_REL, repo / _SUMMARY_REL
    if where == "committed":
        commit_file(leaf, _SUMMARY_REL, "COMMITTED_SUMMARY\n", "summary")
        leaf_file.write_text("LEAF_SUMMARY\n", encoding="utf-8")
        checkout_file.parent.mkdir(parents=True, exist_ok=True)
        checkout_file.write_text("CHECKOUT_SUMMARY\n", encoding="utf-8")
    elif where == "leaf":
        leaf_file.parent.mkdir(parents=True, exist_ok=True)
        leaf_file.write_text("LEAF_SUMMARY\n", encoding="utf-8")
    elif where == "both":
        leaf_file.parent.mkdir(parents=True, exist_ok=True)
        leaf_file.write_text("LEAF_SUMMARY\n", encoding="utf-8")
        checkout_file.parent.mkdir(parents=True, exist_ok=True)
        checkout_file.write_text("CHECKOUT_SUMMARY\n", encoding="utf-8")
    rp.main(["M1.1", "--repo-root", str(repo)])
    section = _summary_section((reviews_dir(repo, "M1.1") / PACKET_NAME).read_text(encoding="utf-8"))
    leaf_path, checkout_path = str(leaf_file.resolve()), str(checkout_file.resolve())
    if where in ("leaf", "both"):
        assert "LEAF_SUMMARY" in section and leaf_path in section
        assert "CHECKOUT_SUMMARY" not in section
        assert rp.ASSERTED not in section and rp.ASSERTED_WORKING_TREE not in section
    elif where == "committed":
        assert "COMMITTED_SUMMARY" in section and rp.ASSERTED in section
        assert "LEAF_SUMMARY" not in section and "CHECKOUT_SUMMARY" not in section
        assert leaf_path not in section
    else:
        commit = git(leaf, "rev-parse", "HEAD")
        assert rp.SUMMARY_MISSING in section
        assert f"`{_SUMMARY_REL}` at `{commit}`" in section
        assert f"`{leaf_path}`" in section and f"`{checkout_path}`" in section
        assert section.index(leaf_path) < section.index(checkout_path)
        assert rp.ASSERTED not in section and rp.ASSERTED_WORKING_TREE not in section


def _packet_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fixed git dates and a fixed ``date.today`` so a packet's bytes can be stored."""
    monkeypatch.setenv("GIT_AUTHOR_DATE", _GIT_DAY)
    monkeypatch.setenv("GIT_COMMITTER_DATE", _GIT_DAY)

    class _Day:
        @staticmethod
        def today() -> date:
            return _PACKET_DAY

    monkeypatch.setattr(rp, "date", _Day)


def _nested_leaf(tmp_path: Path) -> Path:
    """A claimed leaf whose nested repository has one committed change on the leaf branch."""
    repo = make_review_repo(tmp_path)
    git(repo, "checkout", "-q", "dev")
    nested = add_nested_repo(repo, COVERED, "dev")
    git(repo, "checkout", "-q", "feature/rm-thing")
    git(repo, "merge", "-q", "--no-edit", "dev")
    bare = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "fetch", "-q", "origin")
    git(repo, "remote", "set-head", "origin", "dev")
    git(nested, "checkout", "-q", "-b", "feature/rm-thing")
    commit_file(nested, "core.py", "x = 2\n", "leaf work in the nested repo")
    git(nested, "checkout", "-q", "dev")
    return repo


def _packet_text(repo: Path, max_diff_lines: int) -> str:
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[], max_diff_lines=max_diff_lines)
    root = str(repo.resolve())
    return text.replace(root, "<ROOT>").replace(str(repo), "<ROOT>")


def test_nested_and_over_budget_packets_match_the_goldens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A nested-repo section, and the same packet when that diff is over the line budget."""
    _packet_clock(monkeypatch)
    repo = _nested_leaf(tmp_path)
    nested = _packet_text(repo, rp.MAX_DIFF_LINES)
    over = _packet_text(repo, 2)
    assert "## Nested repositories" in nested and "+x = 2" in nested
    assert "Diff capped at 2 lines" in over and "DIFF-nested-src+engine.patch" in over
    assert nested == (PACKET_GOLDEN / "nested-PACKET.md").read_text(encoding="utf-8")
    assert over == (PACKET_GOLDEN / "over-budget-PACKET.md").read_text(encoding="utf-8")



# A2 — ignored paths and globs that match nothing are not warned about


def _cite(repo: Path, text: str) -> None:
    sheet = repo / NODE["planning_dir"]
    commit_file(repo, NODE["planning_dir"], sheet.read_text() + f"\n{text}\n", "cite")



# Delegate builds a missing packet, the packet skips ignored evidence and numbers suppressions at
# the commit, refusals quote the line, and superseded failed runs say so.

def test_packet_does_not_warn_about_an_ignored_build_path(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    commit_file(repo, ".gitignore", (repo / ".gitignore").read_text() + "build/\n", "ignore build")
    (repo / "build").mkdir()
    (repo / "build" / "out.js").write_text("x\n")
    # every glob form counts: *, ?, [...], a glob extension, and a top-level glob with no directory
    # patterns are packet text: "**x" (which Path.glob refuses) and a lone "[" are matched, never raised on
    globs = ["planning/M9_*.md", "planning/M9_?.md", "planning/M9_[ab].md", "planning/M9.m?", "NOTES?.md",
             "planning/**draft.md", "planning/M9_[.md"]
    _cite(repo, "The bundle lands in `build/out.js` and the sheets match "
                + ", ".join(f"`{g}`" for g in globs) + "; also `shared/missing.md`.")
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    err = capsys.readouterr().err
    assert "build/out.js" not in err and not any(g in err for g in globs)
    block = text.split("## Uncommitted references\n", 1)[1].split("\n## Changed paths\n", 1)[0]
    assert "- `shared/missing.md`" in block and "build/out.js" not in block and "planning/M9" not in block
    assert "NOTES" not in block
    assert "warning: `shared/missing.md` is named in the packet but not at commit" in err   # no wildcard: warned
    assert err.count(f"note: {1 + len(globs)} path(s) named in the packet but not at commit") == 1



def test_a_glob_that_matches_a_committed_file_is_not_missing(tmp_path: Path, capsys) -> None:
    repo = make_review_repo(tmp_path)
    _cite(repo, "Sheets: `planning/M1*.md`.")
    rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    err = capsys.readouterr().err
    assert "planning/M1*.md" not in err and "note:" not in err



# The review packet never treats `.git` as an uncommitted reference.

def test_packet_skips_dot_git_paths_named_in_the_brief(tmp_path: Path, capsys) -> None:
    """A1: `.git` and paths under it are never uncommitted references."""
    repo = make_review_repo(tmp_path)
    git(repo, "rm", "docs/x.md")
    git(repo, "commit", "-qm", "drop docs x")
    sheet = repo / NODE["planning_dir"]
    commit_file(
        repo,
        NODE["planning_dir"],
        sheet.read_text()
        + "\nIgnore `.git` and `.git/hooks/pre-commit`; still track `docs/x.md`.\n",
        "cite git and missing doc",
    )
    text = rp.build_packet(repo, "M1.1", ref=None, verify_cmds=[])
    block = text.split("## Uncommitted references\n", 1)[1].split("\n## Changed paths\n", 1)[0]
    assert UNCOMMITTED_REF_NOTE in block and "- `docs/x.md`" in block
    assert ".git" not in block
    err = capsys.readouterr().err
    assert err.count("warning:") == 1
    assert "warning: `docs/x.md` is named in the packet but not at commit" in err
    assert ".git" not in err



# Evidence the gate, the packet and reconcile rely on.
# A rename or copy into a touch zone is also a change outside it, in `worker reconcile`, the
# review packet and the finish-time check.
# A READY under `work/reviews/<node>/` naming another node or branch never feeds `handoff status`,
# the packet or completion.
# The Markdown notes are bound to the signed front matter (`notes_sha256`); `verify` rejects a
# mismatched identity on its own; the packet labels committed, working-tree and missing summaries
# distinctly.
# A wrong `--sign-key` on the interactive human approval writes nothing and the reason is printed.

def test_packet_labels_committed_working_tree_and_missing_summaries(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path)
    rel = "work/implementation-summary-M1.1.md"
    t = resolve_target(repo, "M1.1")
    text = "\n".join(rp.summary(repo, t))
    assert rp.SUMMARY_MISSING in text and rp.ASSERTED not in text and rp.ASSERTED_WORKING_TREE not in text
    (repo / "work").mkdir()
    (repo / rel).write_text("From the tree.\n")
    text = "\n".join(rp.summary(repo, t))
    assert rp.ASSERTED_WORKING_TREE in text and "From the tree." in text and rp.ASSERTED not in text
    commit_file(repo, rel, "Committed.\n", "summary")
    text = "\n".join(rp.summary(repo, resolve_target(repo, "M1.1")))
    assert rp.ASSERTED in text and "Committed." in text and rp.ASSERTED_WORKING_TREE not in text
