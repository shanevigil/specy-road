"""No user-facing text in ``specy_road/`` tells the user to run a deprecated command.

The deprecated commands are the ``old`` invocations of the ``tests/parity/command_map.yaml`` rows
that make a hidden deprecated alias. One rule decides, paragraph by paragraph (text between blank
lines; a wrapped line still reads as one):

* **Instruction: always a hint.** A run word (``run``, ``use``, ``prefer``, ``try``, ``then``,
  ``with``, ``via``, ``fix:``, ``next:``) followed by a deprecated invocation, or by a list of them
  that continues from it (``use refresh-schemas, refresh-profiles and refresh-stubs``). The
  invocation may follow ``specy-road`` or open a code span. Written bare, :data:`RUN_WORDS` says
  which invocations count: after ``run`` (or ``run:``) any of them (``run update``); after the other
  words only one with a hyphen or a space (``refresh-stubs``, ``branches prune``), since "then
  update the summary" is English. A paragraph that says ``deprecated`` does not excuse an
  instruction (``This option is deprecated; run specy-road refresh-stubs``).
* **Quoted mention: a hint unless its paragraph says ``deprecated``.** ``specy-road <old>`` or a
  code span opening with ``<old>``, with no run word before it; such a paragraph describes the alias
  (``refresh-profiles --only API_ID`` beside "which are deprecated aliases").
* **Bare mention with no run word: not a hint.** It is a label (``scaffold-planning's
  placeholder``, "computed by review-packet").
* An invocation must end where it is written: ``refresh-stubs-x`` and ``--allow-scaffold-planning``
  are not one.
* **Text scanned.** Every string literal except a docstring and a ``prog=`` value; and a module's
  docstring when it is shown as help: the module reads its own ``__doc__`` (``description=__doc__``)
  or another module imports it (``from m import __doc__``), unless the module's ``prog=`` is a
  deprecated alias (that alias's own help, like the alias map in ``specy_road/cli.py``). And every
  other file the wheel ships (``[tool.setuptools.package-data]`` in ``pyproject.toml``: templates,
  the built PM GUI, schemas), split by :data:`SHIPPED_TEXTS`: each string literal of a ``.js``
  bundle, each string literal of a ``.json`` file, any other file whole.

A finding names its file and line: a Python literal's first line, or the line in a shipped file
where the deprecated invocation stands.

Limits: an unquoted hint with no run word before it (``refresh-stubs fixes this``, ``to refresh
them, refresh-stubs``), text built at run time, and a bundle string the literal pattern cannot
delimit (one inside a regular-expression literal) are not seen.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.support.user_facing_text import (
    SHIPPED_TEXTS, deprecated_invocations, paragraphs, user_facing_literals,
)
from tests.support.same.declared_package_data_d6ce072f444e import declared_package_data

REPO = Path(__file__).resolve().parents[2]
PACKAGE = REPO / "specy_road"


OLDS = [*deprecated_invocations(), "review operator-decision"]
_END = r"(?![\w-])"


def _alternation(olds: list[str]) -> str:
    """The invocations as one pattern whose spaces match any whitespace (a wrapped line)."""
    return "|".join(r"\s+".join(map(re.escape, old.split())) for old in olds)


_ANY = _alternation(OLDS)
_BARE = _alternation([old for old in OLDS if "-" in old or " " in old])
_SEP = r"(?:\s*,\s*(?:then\s+)?|\s+(?:and|or|then)\s+)"

#: Each run word, and the invocations it introduces when they are written bare (prefixed or
#: quoted, every invocation counts after every word).
RUN_WORDS = {r"run:?": _ANY, r"use|prefer|try|then|with|via|fix:|next:": _BARE}


def _instruction(words: str, bare: str) -> re.Pattern[str]:
    item = rf"(?:`?specy-road\s+(?:{_ANY})|`(?:{_ANY})|(?:{bare})){_END}"
    return re.compile(rf"(?<![\w-])(?:{words})\s+({item}(?:{_SEP}{item})*)", re.IGNORECASE)


INSTRUCTIONS = [_instruction(words, bare) for words, bare in RUN_WORDS.items()]
QUOTED = re.compile(rf"(?:specy-road\s+|`)({_ANY}){_END}")
NAMED = re.compile(rf"(?<![\w-])({_ANY}){_END}", re.IGNORECASE)


def hint_spans(text: str) -> list[tuple[int, str]]:
    """``(offset, invocation)`` for each hint in ``text``, in order (the rule above).

    A name two clauses match (``run specy-road refresh-stubs``) counts once.
    """
    found: dict[int, str] = {}
    for base, paragraph in paragraphs(text):
        if "deprecated" not in paragraph.lower():
            found |= {base + m.start(1): m.group(1) for m in QUOTED.finditer(paragraph)}
        found |= {base + m.start(1) + n.start(1): n.group(1)
                  for pattern in INSTRUCTIONS for m in pattern.finditer(paragraph)
                  for n in NAMED.finditer(m.group(1))}
    return [(at, " ".join(found[at].split())) for at in sorted(found)]


def hints_in_text(text: str) -> list[str]:
    """The deprecated invocations ``text`` names to run, in order."""
    return [name for _at, name in hint_spans(text)]


def package_hints(sources: dict[str, str]) -> list[tuple[str, int, str]]:
    """Each deprecated hint with its module name and literal's first source line."""
    return [(name, line, hint) for name, line, text in user_facing_literals(sources, OLDS)
            for hint in hints_in_text(text)]


def shipped_file_hints(suffix: str, raw: str) -> list[tuple[int, str]]:
    """``(line, invocation)`` for each hint in one shipped non-Python file's text."""
    split = SHIPPED_TEXTS.get(suffix, lambda text: [(0, text)])
    return [(raw.count("\n", 0, start + at) + 1, hint)
            for start, text in split(raw) for at, hint in hint_spans(text)]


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
    ("Delete the branch with branches prune --delete.", ["branches prune"]),
    ("Use branches\n  prune --delete once it merged.", ["branches prune"]),   # wrapped
    ("branches prune --delete removes it", []),   # no run word: a documented limit
    ("fix: scaffold-planning M1", ["scaffold-planning"]),
    ("still has scaffold-planning's placeholder", []),
    ("pass --allow-scaffold-planning", []),
    ("run `refresh-stubs-x`", []),
    ("To install the latest version, run update.", ["update"]),
    ("Run: update", ["update"]),
    ("then update the summary", []),   # a one-word invocation bare counts only after run
    ("`specy-road refresh-stubs` is deprecated; use `specy-road upgrade --only stubs`.", []),
    ("A paragraph naming `refresh-stubs`, deprecated.\n\nRun specy-road refresh-schemas.",
     ["refresh-schemas"]),
    # an instruction in a paragraph that also says deprecated is still a hint
    ("This option is deprecated; run specy-road refresh-stubs.", ["refresh-stubs"]),
    ("which are deprecated aliases (`--profile ID` is `refresh-profiles --only ID`)", []),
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


@pytest.mark.parametrize(("suffix", "raw", "hints"), [
    # the shipped EditModal bundle before this change: the command is its own template literal
    (".js", "children:[`No feature sheet yet for this node. Run`,` `,(0,x.jsx)(`code`,"
            "{children:`specy-road scaffold-planning <NODE_ID>`}),` to create`]",
     [(1, "scaffold-planning")]),
    (".js", 'warn("x is deprecated");\nmsg="run specy-road refresh-stubs"', [(2, "refresh-stubs")]),
    (".js", "a=1;\nb=`one\ntwo: run specy-road refresh-stubs`", [(3, "refresh-stubs")]),
    (".js", 'k="scaffold-planning";t=`--allow-scaffold-planning`', []),
    (".json", '{\n "deprecated": true,\n "description": "run `specy-road refresh-stubs`"\n}',
     [(3, "refresh-stubs")]),
    (".md", "# Title\n\nUse refresh-schemas.\n\nThe `review-packet` alias is deprecated.\n",
     [(3, "refresh-schemas")]),
])
def test_a_shipped_file_is_read_string_by_string(suffix: str, raw: str, hints: list[str]) -> None:
    """A bundle's or a JSON file's strings are each a text, so a "deprecated" elsewhere in the file
    hides nothing; a Markdown file is read by paragraph."""
    assert shipped_file_hints(suffix, raw) == hints


@pytest.mark.repo
def test_no_shipped_file_names_a_deprecated_command_to_run() -> None:
    shipped = sorted({path for pattern in declared_package_data() for path in PACKAGE.glob(pattern)
                      if path.is_file() and path.suffix != ".py"})
    assert any(path.parent.name == "assets" for path in shipped)   # the built PM GUI is read
    found = [f"{path.relative_to(REPO)}:{line}: {hint}" for path in shipped
             for line, hint in shipped_file_hints(path.suffix, path.read_text(encoding="utf-8"))]
    assert not found, "a shipped file names a deprecated command:\n" + "\n".join(found)


@pytest.mark.repo
def test_no_package_text_names_a_deprecated_command_to_run() -> None:
    paths = {".".join(path.relative_to(REPO).with_suffix("").parts): path.relative_to(REPO)
             for path in sorted(PACKAGE.rglob("*.py"))}
    sources = {module: (REPO / path).read_text(encoding="utf-8") for module, path in paths.items()}
    found = [f"{paths[module]}:{line}: {hint}" for module, line, hint in package_hints(sources)]
    assert not found, "user-facing text names a deprecated command:\n" + "\n".join(found)
