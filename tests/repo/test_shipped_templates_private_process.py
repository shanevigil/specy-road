"""Shipped templates carry no private process material.

``init project`` and ``upgrade`` copy ``specy_road/templates/`` into adopters' repositories, so no file there may
cite a path under the private roadmap folder, an operator or maintainer note with a date, or the orchestration host.
A dated note is the word operator or maintainer and an ISO date (YYYY-MM-DD) on one line, at most 40 characters apart,
in either order; a note that spells the date another way or puts it further away is not caught.
The scan reuses ``scripts/check_public_hygiene.py``'s ``SR_MENTION`` pattern and its ``text_hits`` reporter.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from tests.support import REPO

pytestmark = pytest.mark.repo

_spec = importlib.util.spec_from_file_location("check_public_hygiene", REPO / "scripts" / "check_public_hygiene.py")
hygiene = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hygiene)

TEMPLATES = REPO / "specy_road" / "templates"
_ACTOR, _DATE = "operator|maintainer", r"\d{4}-\d{2}-\d{2}"
PRIVATE_PROCESS = [
    ("private roadmap path", hygiene.SR_MENTION),
    ("private roadmap path", re.compile(r"(?<![\w.-])sr/(?:docs|research)/")),
    # An operator or maintainer and an ISO date within 40 characters of each other on one line, in either order.
    ("dated operator note", re.compile(
        rf"\b(?:{_ACTOR})s?\b[^\n]{{0,40}}?{_DATE}|{_DATE}[^\n]{{0,40}}?\b(?:{_ACTOR})s?\b", re.I)),
    ("orchestration host", re.compile("orchestration" + r"\s+host", re.I)),
]
RULES = hygiene.Rules(allowed=[], bots=[], public=None, text=PRIVATE_PROCESS, handle_urls=None)


def template_hits(root: Path = TEMPLATES, base: Path = REPO) -> list[str]:
    """Every hit under ``root``, each named by its path relative to ``base`` and its line."""
    hits = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue   # binary
        hits += hygiene.text_hits(path.relative_to(base).as_posix(), text, RULES)
    return hits


def test_shipped_templates_carry_no_private_process_material():
    assert template_hits() == []


@pytest.mark.parametrize(("line", "category"), [
    ("- S5: report, " + "sr/" + "docs/research/x/report.md (ROW)", "private roadmap path"),
    ("source: " + "sr/" + "planning/M1_x.md", "private roadmap path"),
    ("switch: none; leave goals on (" + "operator" + " 2026-11-20)", "dated operator note"),
    ("not run (" + "maintainer" + " decision 2026-11-02)", "dated operator note"),
    ("multi_agent stays on (" + "operator" + " decision of 2026-11-20)", "dated operator note"),
    ("the " + "maintainer" + " decided on 2026-11-02 to write this profile", "dated operator note"),
    ("goals stays on (2026-11-20, " + "operator" + ")", "dated operator note"),
    ("trust_level entries in the " + "orchestration" + " host's config.toml", "orchestration host"),
])
def test_each_private_process_pattern_names_file_and_line(tmp_path, line, category):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "t.md").write_text(f"clean\n{line}\n", encoding="utf-8")
    assert template_hits(tmp_path, tmp_path) == [f"profiles/t.md:2: {category}: {line}"]
