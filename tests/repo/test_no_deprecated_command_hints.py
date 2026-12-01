"""No user-facing text in ``specy_road/`` tells the user to run a deprecated command.

The deprecated commands are the ``old`` invocations of the ``tests/parity/command_map.yaml`` rows
that make a hidden deprecated alias. One rule decides, paragraph by paragraph (text between blank
lines, its whitespace collapsed so a wrapped line reads as one):

* **Hint.** A deprecated invocation is named to run when it follows ``specy-road`` (``specy-road
  refresh-stubs``), opens a code span (`` `refresh-stubs`` ``), or, for an invocation with a hyphen
  or a space, stands bare right after a run word (``run``, ``use``, ``prefer``, ``try``,
  ``then``, ``fix:``, ``next:``) or in a list that continues from one (``use refresh-schemas,
  refresh-profiles and refresh-stubs``). It must end there: ``refresh-stubs-x`` and
  ``--allow-scaffold-planning`` are not it.
* **Not a hint.** A paragraph that says ``deprecated`` describes the alias, not a step to run. A
  bare name with no run word before it (``scaffold-planning's placeholder``) is a label. A one-word
  invocation (``update``) is too common a word to match bare.
* **Text scanned.** Every string literal except a docstring and a ``prog=`` value; and a module's
  docstring when it is shown as help: the module reads its own ``__doc__`` (``description=__doc__``)
  or another module imports it (``from m import __doc__``), unless the module's ``prog=`` is a
  deprecated alias (that alias's own help, like the alias map in ``specy_road/cli.py``).

Limits: a hint phrased without a run word (``refresh-stubs fixes this``) and text built at run time
are not seen.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests.parity.command_map import command_map_rows

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "specy_road"
RUN_WORDS = r"run|use|prefer|try|then|fix:|next:"


def deprecated_invocations() -> list[str]:
    """Each deprecated form without its ``specy-road`` prefix, longest first."""
    olds = {
        row["old"].removeprefix("specy-road").strip()
        for row in command_map_rows()
        if row["old"] and "deprecated alias" in row["allowed"]
    }
    return sorted(olds, key=len, reverse=True)


OLDS = deprecated_invocations()
_END = r"(?![\w-])"
_ANY = "|".join(re.escape(old) for old in OLDS)
_BARE = "|".join(re.escape(old) for old in OLDS if "-" in old or " " in old)
_ITEM = rf"(?:specy-road\s+)?(?:{_BARE}){_END}"
_SEP = r"(?:\s*,\s*(?:then\s+)?|\s+(?:and|or|then)\s+)"
QUOTED = re.compile(rf"(?:specy-road\s+|`)({_ANY}){_END}")
LISTED = re.compile(
    rf"(?<![\w-])(?:{RUN_WORDS})\s+({_ITEM}(?:{_SEP}{_ITEM})*)",
    re.IGNORECASE,
)
BARE = re.compile(rf"(?<![\w-])({_BARE}){_END}")


def hints_in_text(text: str) -> list[str]:
    """The deprecated invocations ``text`` names to run, in order (the rule above).

    A name two clauses match (``run specy-road refresh-stubs``) counts once.
    """
    found = []
    for paragraph in re.split(r"\n\s*\n", text):
        if "deprecated" in paragraph.lower():
            continue
        flat = " ".join(paragraph.split())
        at = {m.start(1): m.group(1) for m in QUOTED.finditer(flat)}
        at |= {m.start(1) + b.start(1): b.group(1)
               for m in LISTED.finditer(flat) for b in BARE.finditer(m.group(1))}
        found += [at[start] for start in sorted(at)]
    return found


def _docstrings(tree: ast.Module) -> set[int]:
    kinds = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value) for node in ast.walk(tree)
        if isinstance(node, kinds) and node.body and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }


def _help_docstring_modules(trees: dict[str, ast.Module]) -> set[str]:
    """Modules whose own docstring is shown as help: read as ``__doc__`` or imported as it."""
    shown = set()
    for name, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "__doc__":
                shown.add(name)
            if isinstance(node, ast.ImportFrom) and any(a.name == "__doc__" for a in node.names):
                shown.add(node.module or "")
    return shown


def _scanned(tree: ast.Module, docstring_is_help: bool) -> list[ast.Constant]:
    """The module's string literals the rule reads: not a ``prog=`` value, and not a docstring
    unless it is the module's own and shown as help outside a deprecated alias's parser."""
    progs = {id(k.value): k.value for k in ast.walk(tree)
             if isinstance(k, ast.keyword) and k.arg == "prog"}
    alias_help = any(
        isinstance(v, ast.Constant) and str(v.value).removeprefix("specy-road ") in OLDS
        for v in progs.values()
    )
    skipped = progs.keys() | _docstrings(tree)
    if docstring_is_help and not alias_help and ast.get_docstring(tree) is not None:
        skipped -= {id(tree.body[0].value)}
    return [n for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skipped]


def package_hints(sources: dict[str, str]) -> list[tuple[str, int, str]]:
    """``(module, line, invocation)`` for each hint in ``sources`` (module name -> source)."""
    trees = {name: ast.parse(source) for name, source in sources.items()}
    shown = _help_docstring_modules(trees)
    return [
        (name, node.lineno, hint)
        for name, tree in trees.items()
        for node in _scanned(tree, name in shown)
        for hint in hints_in_text(node.value)
    ]


def test_the_deprecated_list_comes_from_the_command_map() -> None:
    assert "refresh-stubs" in OLDS and "doctor --fix" in OLDS
    assert "registry-prune" not in OLDS   # a current command, not an alias


@pytest.mark.parametrize(("text", "hints"), [
    ("stubs are stale. Run: specy-road refresh-stubs", ["refresh-stubs"]),
    ("`refresh-schemas` and try again", ["refresh-schemas"]),
    ("run `specy-road update` first", ["update"]),
    # the init project --force help before this change: bare names after a run word, in a list
    ("Overwrite every existing scaffold file ... Not an upgrade path: use refresh-schemas,\n"
     "refresh-profiles and refresh-stubs.",
     ["refresh-schemas", "refresh-profiles", "refresh-stubs"]),
    ("Next: specy-road upgrade --only profiles, then refresh-stubs", ["refresh-stubs"]),
    ("delete it with branches prune --delete", []),   # no run word right before it
    ("fix: scaffold-planning M1", ["scaffold-planning"]),
    ("still has scaffold-planning's placeholder", []),
    ("pass --allow-scaffold-planning", []),
    ("run `refresh-stubs-x`", []),
    ("run update", []),
    ("`specy-road refresh-stubs` is deprecated; use `specy-road upgrade --only stubs`.", []),
    ("A paragraph naming `refresh-stubs`, deprecated.\n\nRun specy-road refresh-schemas.",
     ["refresh-schemas"]),
])
def test_each_clause_of_the_rule(text: str, hints: list[str]) -> None:
    assert hints_in_text(text) == hints


def test_a_docstring_counts_only_where_it_is_shown_as_help() -> None:
    """A CLI help description from ``__doc__``, read in place or imported, is scanned; a plain
    docstring and a deprecated alias's own help are not."""
    hint = '"""Refresh the stubs.\n\nRun specy-road refresh-stubs after an upgrade."""\n'
    sources = {
        "pkg.cli_help": hint + ("import argparse\n"
                                "P = argparse.ArgumentParser(description=__doc__)\n"),
        "pkg.lib": hint,
        "pkg.user": "from pkg.lib import __doc__ as LIB_DOC\n",
        "pkg.quiet": hint + "def f():\n    'Use refresh-schemas.'\n",
        "pkg.alias": hint + ("import argparse\n"
                             "P = argparse.ArgumentParser(prog='specy-road refresh-stubs', "
                             "description=__doc__)\n"),
        "pkg.message": "MSG = 'stale; use refresh-schemas'\n",
    }
    assert package_hints(sources) == [
        ("pkg.cli_help", 1, "refresh-stubs"),
        ("pkg.lib", 1, "refresh-stubs"),
        ("pkg.message", 1, "refresh-schemas"),
    ]


@pytest.mark.repo
def test_no_package_text_names_a_deprecated_command_to_run() -> None:
    sources = {
        ".".join(path.relative_to(REPO).with_suffix("").parts): path.read_text(encoding="utf-8")
        for path in sorted(PACKAGE.rglob("*.py"))
    }
    found = [f"{module}:{line}: {hint}" for module, line, hint in package_hints(sources)]
    assert not found, "user-facing text names a deprecated command:\n" + "\n".join(found)
