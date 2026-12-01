"""Shipped templates carry no private process material.

``init project`` and ``upgrade`` copy ``specy_road/templates/`` into adopters' repositories, so no file there may
cite a path under the private roadmap folder, an operator or maintainer note with a date, or the orchestration host.
The scan reuses ``scripts/check_public_hygiene.py``'s ``SR_MENTION`` pattern and its ``text_hits`` reporter.
"""

from __future__ import annotations

import importlib.util
import re

import pytest

from tests.support import REPO

pytestmark = pytest.mark.repo

_spec = importlib.util.spec_from_file_location("check_public_hygiene", REPO / "scripts" / "check_public_hygiene.py")
hygiene = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hygiene)

TEMPLATES = REPO / "specy_road" / "templates"
PRIVATE_PROCESS = [
    ("private roadmap path", hygiene.SR_MENTION),
    ("private roadmap path", re.compile(r"(?<![\w.-])sr/(?:docs|research)/")),
    ("dated operator note", re.compile(r"\b(?:operator|maintainer)s?\W+(?:decision\W+)?\d{4}-\d{2}-\d{2}", re.I)),
    ("orchestration host", re.compile("orchestration" + r"\s+host", re.I)),
]
RULES = hygiene.Rules(allowed=[], bots=[], public=None, text=PRIVATE_PROCESS, handle_urls=None)


def template_hits() -> list[str]:
    hits = []
    for path in sorted(p for p in TEMPLATES.rglob("*") if p.is_file()):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue   # binary
        hits += hygiene.text_hits(path.relative_to(REPO).as_posix(), text, RULES)
    return hits


def test_shipped_templates_carry_no_private_process_material():
    assert template_hits() == []


@pytest.mark.parametrize(("line", "category"), [
    ("- S5: report, " + "sr/" + "docs/research/x/report.md (ROW)", "private roadmap path"),
    ("source: " + "sr/" + "planning/M1_x.md", "private roadmap path"),
    ("switch: none; leave goals on (" + "operator" + " 2026-11-20)", "dated operator note"),
    ("not run (" + "maintainer" + " decision 2026-11-02)", "dated operator note"),
    ("trust_level entries in the " + "orchestration" + " host's config.toml", "orchestration host"),
])
def test_each_private_process_pattern_names_file_and_line(line, category):
    assert hygiene.text_hits("t.md", f"clean\n{line}\n", RULES) == [f"t.md:2: {category}: {line}"]
