"""Tests for markdown export."""

from __future__ import annotations

import shutil
from pathlib import Path

from tests.helpers import DOGFOOD, REPO, script_subprocess_env
from tests.support.cli import run_script
from tests.support.extracted.history_walk import edit_node
from tests.support.line_breaks import BREAKS


def test_export_check_matches_repo() -> None:
    argv = ["--check", "--repo-root", str(DOGFOOD)]
    result = run_script("export_roadmap_md.py", argv, cwd=REPO, env=script_subprocess_env())
    result.check_returncode()


def test_export_check_names_how_to_fix_drift(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    shutil.copytree(DOGFOOD, root)
    roadmap = root / "roadmap.md"
    roadmap.write_text(roadmap.read_text(encoding="utf-8") + "\nstale\n", encoding="utf-8")

    proc = run_script(
        "export_roadmap_md.py",
        ["--check", "--repo-root", str(root)],
        cwd=REPO,
        env=script_subprocess_env(),
    )

    assert proc.returncode == 1
    assert proc.stderr.splitlines()[0] == (
        f"drift: {roadmap.resolve()} no longer matches the roadmap. Run: specy-road export"
    )


def test_export_writes_and_checks_a_title_with_each_line_break_exactly(tmp_path: Path) -> None:
    """CRLF, a lone CR, U+0085, U+2028 and U+2029 in a title reach roadmap.md byte for byte,
    and `export --check` reads that file back as current."""
    root = tmp_path / "repo"
    shutil.copytree(DOGFOOD, root)
    edit_node(root, "M0.2", title=BREAKS)
    env = script_subprocess_env()

    run_script("export_roadmap_md.py", ["--repo-root", str(root)], cwd=REPO, env=env).check_returncode()
    check = run_script("export_roadmap_md.py", ["--check", "--repo-root", str(root)], cwd=REPO, env=env)

    assert BREAKS.encode("utf-8") in (root / "roadmap.md").read_bytes()
    assert check.returncode == 0, check.stderr
