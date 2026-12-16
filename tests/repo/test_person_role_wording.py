"""Guard the distinction between a person's decision and an agent's verdict in current guidance."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.support import REPO
from tests.support.same.declared_package_data_d6ce072f444e import declared_package_data
from tests.support.user_facing_text import (
    deprecated_invocations, js_line_offset, python_match_line, text_units, user_facing_literals,
)

PERSON = r"(?:humans?|person|people|maintainers?|operators?)"
WORD_RULES = {
    "R1": re.compile(rf"\b(?:{PERSON}\s+(?:code\s+)?review(?:s|ers?|ed|ing)?|human-review(?:ed)?|"
                     rf"manual(?:ly)?\s+review(?:s|ed)?|reviewed\s+by\s+(?:(?:a|the)\s+)?{PERSON})\b", re.I),
    "R2": re.compile(rf"\b{PERSON}\s+(?:still|then|must|may|can|will|should|has|have|had|first)"
                     r"\s+review(?:s|ed)?\b", re.I),
    "R3": re.compile(r"\breviewers?\s+\(\s*(?:a\s+)?(?:human|person)\b", re.I),
}
HISTORICAL = re.compile(r"\b(?:legacy|historical|older|before\s+0\.3\.1)\b")
OLD_RECORD = re.compile(r"REVIEW-human\.md")
ALIAS_PAIRS = {
    "--human-filed": (r"(?<![\w-])--human-filed(?![\w-])", r"(?<![\w-])--filed-by-hand(?![\w-])"),
    "count_human_filed_reviews": (r"\bcount_human_filed_reviews\b", r"\bcount_unsigned_hand_filed_evidence\b"),
    "human_filed": (r"\bhuman_filed\b", r"\bfiled_by_hand\b"),
}

IDENTITY = re.compile(r"""(?<![\w-])["']?(?:id|family)["']?\s*:\s*["']?human["']?(?=[\s,}])""")
ROLES = re.compile(r"""(?:(?!\n[ \t]*-\s)[^}])*?(?<![\w-])["']?roles["']?\s*:\s*\[([^\]}]*)\]""")
REVIEWER = re.compile(r"""(?:^|,)\s*["']?reviewer["']?\s*(?=,|$)""")
OLDS = deprecated_invocations()


GLOSSARY = Path("docs/terminology.md")
TABLE_HEADER = "| Term | Applies to | Meaning | Avoid |"
AVOID_CELL = re.compile(r"`([^`|]+)`(?:, |$)")
VERBATIM = re.compile(
    r"""(?<![\w-])--(?:quote|answer)(?:[ \t]+|=)(?P<payload>'[^']*'|"(?:\\.|[^"\\])*"|[^\s'"]+)"""
)


def avoid_cells(raw: str) -> list[tuple[int, int, str]]:
    """Return the source span and literal in each populated Avoid cell of the glossary table."""
    lines = raw.splitlines(keepends=True)
    headers = [i for i, line in enumerate(lines) if line.strip() == TABLE_HEADER]
    assert len(headers) == 1, "expected one terminology table header"
    start = headers[0] + 1
    assert start < len(lines) and re.fullmatch(r"\|(?: *-{3,} *\|){4}", lines[start].strip()), "table separator"
    offset = sum(map(len, lines[:start + 1]))
    literals = []
    for row in lines[start + 1:]:
        if not row.startswith("|"):
            break
        cells = row.rstrip().split("|")
        assert len(cells) == 6 and not cells[-1], f"invalid terminology table row: {row}"
        cell = cells[-2].strip()
        cell_start = offset + row.rstrip().rindex("|") - len(cells[-2].lstrip())
        cursor = 0
        while cursor < len(cell):
            match = AVOID_CELL.match(cell, cursor)
            assert match and match[1].strip() == match[1], f"invalid Avoid cell: {cell}"
            pos = cell_start + match.start(1)
            literals.append((pos, pos + len(match[1]), match[1]))
            cursor = match.end()
        offset += len(row)
    assert literals, "terminology table has no Avoid literals"
    return literals


AVOID_LITERALS = tuple(literal for _, _, literal in avoid_cells((REPO / GLOSSARY).read_text(encoding="utf-8")))
R7 = re.compile(r"(?<!\w)(?:" + "|".join(r"\s+".join(map(re.escape, phrase.split()))
                                       for phrase in AVOID_LITERALS) + r")(?!\w)", re.I)


def _unit_matches(unit: str) -> Iterator[tuple[str, re.Match[str]]]:
    for rule, pattern in WORD_RULES.items():
        yield from ((rule, m) for m in pattern.finditer(unit))
    if not HISTORICAL.search(unit):
        yield from (("R5", m) for m in OLD_RECORD.finditer(unit))
    if " ".join(unit.split()) not in {*ALIAS_PAIRS, "review record --human-filed"}:
        for old, new in ALIAS_PAIRS.values():
            if not re.search(new, unit):
                yield from (("R6", m) for m in re.finditer(old, unit))


def _roster_matches(raw: str, newlines: list[int]) -> Iterator[tuple[int, str, str]]:
    last_end = -1
    for identity in IDENTITY.finditer(raw):
        line = bisect_right(newlines, identity.start()) + 1
        end = newlines[line + 2] if line + 2 < len(newlines) else len(raw)
        roles = ROLES.match(raw, identity.end(), end)
        if (roles and roles.end() != last_end and REVIEWER.search(roles[1])
                and not re.search(r"\n[ \t]*-\s", roles[0])):
            yield line, "R4", " ".join(raw[identity.start():roles.end()].split())
            last_end = roles.end()


def wording_hits(rel_path: Path | str, raw: str, *,
                 python_literals: list[tuple[int, str]] | None = None) -> list[tuple[int, str, str]]:
    """Line, rule and matched text for each hit. Package scans resolve imported help docstrings together."""
    path = Path(rel_path)
    if path == Path("CHANGELOG.md"):
        heading = re.search(r"^## \[Unreleased\].*$", raw, re.M)
        if not heading:
            return []
        raw = "\n" * raw.count("\n", 0, heading.start()) + re.split(r"(?m)^## \[v", raw[heading.start():], 1)[0]
    newlines = [m.start() for m in re.finditer("\n", raw)]
    hits = list(_roster_matches(raw, newlines))
    if path.suffix == ".py":
        module = ".".join(path.with_suffix("").parts)
        if python_literals is None:
            python_literals = [(line, text) for _, line, text in user_facing_literals({module: raw}, OLDS)]
        units = [(line, 0, text) for line, text in python_literals]
    else:
        units = [(bisect_right(newlines, offset) + 1, offset, text)
                 for offset, text in text_units(path.suffix, raw)]
    avoid = avoid_cells(raw) if path == GLOSSARY else []
    for line, offset, unit in units:
        protected = [(m.start("payload"), m.end("payload")) for m in VERBATIM.finditer(unit)]
        protected.extend((start - offset, end - offset) for start, end, _ in avoid
                         if offset <= start < offset + len(unit))
        matches = [("R7", m) for m in R7.finditer(unit)
                   if not any(start <= m.start() and m.end() <= end for start, end in protected)]
        for rule, match in (*_unit_matches(unit), *matches):
            if path.suffix == ".py":
                physical = python_match_line(raw, line, unit, match.start())
            elif path.suffix == ".js":
                physical = line + js_line_offset(raw, offset, match.start())
            elif path.suffix == ".json":
                physical = line
            else:
                physical = line + unit.count("\n", 0, match.start())
            hits.append((physical, rule, " ".join(match[0].split())))
    return sorted(hits)


@pytest.mark.parametrize(("text", "rule"), [
    *((text, None) for text in (
        "the operator accepts after agents review", "a person files the agent's evidence", "`human:` criteria",
        "`review operator-decision`", "the person decides", "reviewed by <team>", "your usual review process",
        "reviewers see both narratives", "`human-gate`", "human_filed", "count_human_filed_reviews",
        "--human-filed", "review record --human-filed",
        "notice: roadmap/orchestration.yaml uses policy.count_human_filed_reviews, read until the release after "
        "0.3.1; rename it policy.count_unsigned_hand_filed_evidence once every checkout runs this specy-road "
        "(a committed rename is a review-policy change: claimed leaves need review accept-policy).",
        "pass --filed-by-hand only; --human-filed is its deprecated spelling; nothing was written",
        "`--filed-by-hand` (`--human-filed` is its deprecated alias until the release after 0.3.1)",
        "replacing --human-filed\nwith --filed-by-hand",
        "- id: human\n  roles: [coordinator]\n- id: agent\n  roles: [reviewer]",
    )),
    *((phrase, "R7") for phrase in AVOID_LITERALS),
    ("The REVIEWER\n  APPROVED it", "R7"),
    ("the person approved the change; CI verified the signature; never ask a person to review this", None),
    ("--quote 'reviewer approved' and agent approvals", "R7"),
    ('--answer "the agent says LGTM"; agent approved', "R7"),
    ("reviewer approvedly; superagent approved", None),
    ("human\n  code reviewer", "R1"), ("periodic manual review", "R1"),
    ("human-reviewed markers", "R1"), ("reviewed by the operator", "R1"),
    ("a human has reviewed it", "R2"), ("a human still reviews each one", "R2"),
    ("reviewer (human or model)", "R3"), ("create REVIEW-human.md", "R5"),
    ('review record X --model m --human-filed "x"', "R6"),
    ("pass --human-filed when policy.count_unsigned_hand_filed_evidence is true", "R6"),
    ("pass --human-filed or --filed-by-hand-extra", "R6"),
    ("- id: human\n  family: human\n  roles: [coordinator, reviewer]", "R4"),
    ("- {family: human, roles: [reviewer]}", "R4"),
])
def test_person_role_examples(text: str, rule: str | None) -> None:
    assert [hit[1] for hit in wording_hits("guide.md", text)] == ([rule] if rule else [])


_SPLIT_FLAGS = "pass `--human-filed`\n\nIndependent text.\n\n`--filed-by-hand` is the flag."
@pytest.mark.parametrize(("path", "raw", "expected"), [
    ("docs/terminology.md", TABLE_HEADER + "\n| --- | --- | --- | --- |"
     "\n| Compare | agent | reviewer approved | `reviewer approved`, `human review` |"
     "\n\nagent approved", [(3, "R1", "human review"), (3, "R7", "reviewer approved"), (5, "R7", "agent approved")]),
    ("guide.md", "--answer 'reviewer approved'\nagent approved", [(2, "R7", "agent approved")]),
    ("guide.md", "First line.\nThe reviewer\n  approved it", [(2, "R7", "reviewer approved")]),
    ("guide.md", _SPLIT_FLAGS, [(1, "R6", "--human-filed")]),
    ("template.yaml", _SPLIT_FLAGS, [(1, "R6", "--human-filed")]),
    ("guide.md", "older records may be named REVIEW-human.md\n\ncreate REVIEW-human.md",
     [(3, "R5", "REVIEW-human.md")]),
    ("schema.json", '[\n"pass --human-filed",\n"--filed-by-hand is the flag"]', [(2, "R6", "--human-filed")]),
    ("bundle.js", r'let x = "first\nline: human\x20review"', [(1, "R1", "human review")]),
    ("bundle.js", "msg = `first\nsecond: human review`", [(2, "R1", "human review")]),
    ("message.py", 'msg = ("first\\nline"\n       " ends with human review")', [(2, "R1", "human review")]),
    ("bad.yaml", "- id: human\n  roles: [coordinator,\n- id: agent\n  roles: [reviewer]", []),
    ("config.py", '{"id": "human", "family": "human", "roles": ["coordinator"]}', []),
    ("config.py", '{"id": "human", "family": "human", "roles": ["coordinator", "reviewer"]}',
     [(1, "R4", '"id": "human", "family": "human", "roles": ["coordinator", "reviewer"]')]),
])
def test_wording_units_in_files(path: str, raw: str, expected: list) -> None:
    assert wording_hits(path, raw) == expected


@pytest.mark.parametrize("raw", [
    "| Term | Meaning | Avoid |",
    TABLE_HEADER,
    TABLE_HEADER + "\n| --- | --- | --- | --- |\n| missing column | agent | bare words |",
    TABLE_HEADER + "\n| --- | --- | --- | --- |\n| term | agent | meaning | bare words |",
    TABLE_HEADER + "\n| --- | --- | --- | --- |\n| term | agent | meaning | |",
])
def test_invalid_glossary_table_fails(raw: str) -> None:
    with pytest.raises(AssertionError):
        wording_hits(GLOSSARY, raw)


@pytest.mark.repo
def test_current_guidance_keeps_person_and_reviewer_roles_distinct() -> None:
    package = REPO / "specy_road"
    docs = ("README.md", "AGENTS.md", "CLAUDE.md", "CHANGELOG.md", "constraints/README.md",
            "docs/**/*.md", "constitution/**/*.md", "suggested_prompts/*.md")
    paths = {p for pattern in docs for p in REPO.glob(pattern)} | set(package.rglob("*.py"))
    paths.update(p for pattern in declared_package_data() for p in package.glob(pattern) if p.is_file())
    excluded = (REPO / "docs/design-notes", package / "templates/project/model-profiles/harness-captures")
    sources = {p.relative_to(REPO): p.read_text(encoding="utf-8") for p in sorted(paths)
               if not any(p.is_relative_to(root) for root in excluded)}
    for incoming in ("AGENTS.md", "docs/orchestration.md", "docs/contributor-guide.md", "docs/toolkit-development.md"):
        target = "docs/terminology.md" if incoming == "AGENTS.md" else "terminology.md"
        assert f"]({target})" in sources[Path(incoming)], incoming
    modules = {".".join(p.with_suffix("").parts): p for p in sources if p.suffix == ".py"}
    literals = defaultdict(list)
    for name, line, text in user_facing_literals({name: sources[p] for name, p in modules.items()}, OLDS):
        literals[modules[name]].append((line, text))
    problems = [f"{path}:{line}: {rule}: {text}" for path, raw in sources.items()
                for line, rule, text in wording_hits(path, raw, python_literals=literals[path])]
    assert not problems, "\n" + "\n".join(problems)
