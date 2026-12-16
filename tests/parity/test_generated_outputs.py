"""Generated outputs match their goldens: dogfood validate, export and digest; rc3 upgrade preview.

Each fixture is copied into its own git repo first, so the output depends on the fixture alone and
not on the toolkit checkout around it. Paths and the running version are normalised; digest sections
derived from git history are left out, so the goldens do not depend on the branch.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.helpers import DOGFOOD, REPO
from tests.parity.support import (
    GOLDEN, PARITY, check_golden, cli_env, repo_copy, run_cli, transcript,
)

pytestmark = pytest.mark.parity

RC3_CONSUMER = PARITY / "fixtures" / "rc3_consumer"

#: Digest sections built from git history (``specy_road.digest``); they change with the branch.
HISTORY_SECTIONS = ("Dependencies that were removed", "Quality by area")


def without_history_sections(digest: str) -> str:
    """The digest with each ``## <history section>`` removed up to the next ``## `` heading."""
    names = "|".join(re.escape(n) for n in HISTORY_SECTIONS)
    return re.sub(rf"^## (?:{names})\n.*?(?=^## |\Z)", "", digest, flags=re.M | re.S)


DOGFOOD_COMMANDS = {
    "validate": ["validate"],
    "export-check": ["export", "--check"],
    "digest-check": ["digest", "--check"],
}


@pytest.mark.parametrize("name", sorted(DOGFOOD_COMMANDS))
def test_dogfood_command_matches_golden(tmp_path: Path, name: str) -> None:
    root = repo_copy(DOGFOOD, tmp_path / "dogfood")
    argv = [*DOGFOOD_COMMANDS[name], "--repo-root", str(root)]
    result = run_cli("specy_road.cli", argv, cwd=root)
    check_golden(
        GOLDEN / "dogfood" / f"{name}.txt",
        transcript(["specy-road", *argv], result, {root: "<ROOT>"}),
    )


def test_dogfood_digest_matches_golden(tmp_path: Path) -> None:
    root = repo_copy(DOGFOOD, tmp_path / "dogfood")
    result = run_cli("specy_road.cli", ["digest", "-o", "-", "--repo-root", str(root)], cwd=root)
    assert result.returncode == 0, result.stderr
    check_golden(GOLDEN / "dogfood" / "digest.md", without_history_sections(result.stdout))


def test_rc3_consumer_upgrade_dry_run_matches_golden(tmp_path: Path) -> None:
    """``upgrade --dry-run`` on a repo as ``init project --profiles none`` of 0.3.1rc3 left it.

    PATH holds only git's directory, so the install report lists no ``specy-road`` on PATH on any
    machine; the install prefix is normalised.
    """
    root = repo_copy(RC3_CONSUMER, tmp_path / "app")
    env = cli_env(PATH=os.path.dirname(shutil.which("git") or "/usr/bin/git"))
    argv = ["upgrade", "--dry-run", "--repo-root", str(root)]
    result = run_cli("specy_road.cli", argv, cwd=root, env=env)
    check_golden(
        GOLDEN / "upgrade" / "rc3-dry-run.txt",
        transcript(["specy-road", *argv], result, {root: "<ROOT>"}),
    )
    assert not subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True
    ).stdout


def _reported_lines(golden: Path) -> list[str]:
    """The golden's lines, without blank lines and ``== `` section headings, sorted."""
    lines = golden.read_text(encoding="utf-8").splitlines()
    return sorted(line for line in lines if line.strip() and not line.startswith("== "))


#: Lines the after report may add to the before's (A2 as amended): each a ``would write`` caused by
#: a file a later change edits, mapped to that file: a bundled schema whose text changed, the
#: manifest's recorded version (the stub refresh) and a missing roadmap.md (the generated-files
#: step). Nothing else may differ.
ALLOWED_ADDED = {
    "would write schemas/registry.schema.json": "specy_road/templates/project/schemas/registry.schema.json",
    "would write schemas/harness-facts.schema.json":
        "specy_road/templates/project/schemas/harness-facts.schema.json",
    "would write .specyrd/manifest.json (updated)": "specy_road/bundled_scripts/refresh_stubs.py",
    "would write roadmap.md (specy-road export)": "specy_road/bundled_scripts/upgrade_generated.py",
}

#: Lines of the before's whose hint M16.8.16 rewrote to name the current command: before -> after.
REWORDED = {
    "no roster entry in roadmap/orchestration.yaml names a profile this specy-road ships; "
    "`specy-road refresh-profiles --profiles all` adds every one":
        "no roster entry in roadmap/orchestration.yaml names a profile this specy-road ships; "
        "`specy-road upgrade --only profiles --profiles all` adds every one",
}


ALLOWED_REMOVED = {
    "notice: roadmap/git-workflow.yaml implementation_summary is commit (set or default), "
    "but .gitignore ignores 1 leaf summary: work/implementation-summary-M1.1.md "
    "(.gitignore:57:work/*); the ignore rule wins for those leaves: their executor prompts "
    "say to leave the summary uncommitted for the review packet, never to force-add it. Set "
    "implementation_summary: local to say so, or drop the ignore rule to commit summaries.": "specy_road/agent_ignores.py",
}


def test_the_one_upgrade_report_keeps_the_lines_it_reported_before() -> None:
    """The four-section report (M16.4.2) groups the same lines under new headings, nothing else.

    ``rc3-dry-run-before.txt`` is frozen at the commit before the report changed. The after report
    holds exactly its lines plus :data:`ALLOWED_ADDED`, each caused by the file it names, apart from :data:`ALLOWED_REMOVED`, with the
    :data:`REWORDED` hints in their new words; any other added or dropped line fails.
    """
    frozen = _reported_lines(GOLDEN / "upgrade" / "rc3-dry-run-before.txt")
    assert set(REWORDED) <= set(frozen)
    before = [REWORDED.get(line, line) for line in frozen]
    for line, cause in ALLOWED_REMOVED.items():
        assert (REPO / cause).is_file()
        before.remove(line)
    after = _reported_lines(GOLDEN / "upgrade" / "rc3-dry-run.txt")
    assert after == sorted([*before, *ALLOWED_ADDED])
    assert all((REPO / cause).is_file() for cause in ALLOWED_ADDED.values())


def test_history_sections_are_left_out_of_the_digest_golden() -> None:
    kept = "# Roadmap context\n\n## Live roadmap\n\n- M1\n\n"
    footer = "## Reaching the detail behind this\n\nsearch\n"
    history = (
        "## Quality by area\n\n- src: 3 rounds\n\n"
        "## Dependencies that were removed\n\n- M2 -> M1\n\n"
    )
    assert without_history_sections(kept + history + footer) == kept + footer
