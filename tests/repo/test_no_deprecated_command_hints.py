"""No message in ``specy_road/`` tells the user to run a deprecated command.

The deprecated commands are the ``old`` invocations of the ``tests/parity/command_map.yaml`` rows
that make a hidden deprecated alias. A string literal names one as something to run when it writes
``specy-road <old>`` or a code span opening with it (`` `<old>`` ``), followed by a space,
punctuation or the end of the string. A docstring is code documentation and is not scanned.
Neither are the aliases' own parsers: their ``prog=`` value is the alias's name, and the alias map
in ``specy_road/cli.py`` holds bare names, which this does not match.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests.parity.command_map import command_map_rows

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "specy_road"


def deprecated_invocations() -> list[str]:
    """Each deprecated form without its ``specy-road`` prefix, longest first."""
    olds = {
        row["old"].removeprefix("specy-road").strip()
        for row in command_map_rows()
        if row["old"] and "deprecated alias" in row["allowed"]
    }
    return sorted(olds, key=len, reverse=True)


def hint_pattern(olds: list[str]) -> re.Pattern[str]:
    names = "|".join(re.escape(old) for old in olds)
    return re.compile(r"(?:specy-road\s+|`)(" + names + r")(?![\w-])")


def scanned_literals(tree: ast.AST) -> list[ast.Constant]:
    """String literals that are not a docstring or a ``prog=`` value."""
    skipped = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)):
            skipped.add(id(body[0].value))
        if isinstance(node, ast.keyword) and node.arg == "prog":
            skipped.add(id(node.value))
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped
    ]


def hints_in(source: str, pattern: re.Pattern[str]) -> list[tuple[int, str]]:
    return [
        (node.lineno, match.group(0))
        for node in scanned_literals(ast.parse(source))
        for match in pattern.finditer(node.value)
    ]


def test_the_deprecated_list_comes_from_the_command_map() -> None:
    olds = deprecated_invocations()
    assert "refresh-stubs" in olds and "doctor --fix" in olds
    assert "registry-prune" not in olds   # a current command, not an alias


def test_a_hint_is_found_with_its_line_and_a_docstring_or_prog_is_not() -> None:
    source = (
        '"""Run specy-road refresh-stubs (a docstring)."""\n'
        'import argparse\n'
        'argparse.ArgumentParser(prog="specy-road refresh-stubs")\n'
        'MSG = "stubs are stale. Run: specy-road refresh-stubs"\n'
        'OK = "run `specy-road upgrade --only stubs`, not `refresh-stubs-x`"\n'
        'SPAN = "`refresh-schemas` and try again"\n'
    )
    assert hints_in(source, hint_pattern(deprecated_invocations())) == [
        (4, "specy-road refresh-stubs"), (6, "`refresh-schemas"),
    ]


@pytest.mark.repo
def test_no_package_string_names_a_deprecated_command_to_run() -> None:
    pattern = hint_pattern(deprecated_invocations())
    found = [
        f"{path.relative_to(REPO)}:{line}: {hint}"
        for path in sorted(PACKAGE.rglob("*.py"))
        for line, hint in hints_in(path.read_text(encoding="utf-8"), pattern)
    ]
    assert not found, "user-facing text names a deprecated command:\n" + "\n".join(found)
