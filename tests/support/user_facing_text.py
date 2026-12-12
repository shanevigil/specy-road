"""Source text units shared by repository wording checks."""

from __future__ import annotations

import ast
import codecs
import io
import json
import re
import tokenize
from collections.abc import Callable, Collection, Iterator

from tests.parity.command_map import command_map_rows


def deprecated_invocations() -> list[str]:
    """Each deprecated form without its ``specy-road`` prefix, longest first."""
    olds = {
        row["old"].removeprefix("specy-road").strip()
        for row in command_map_rows()
        if row["old"] and "deprecated alias" in row["allowed"]
    }
    return sorted(olds, key=len, reverse=True)


def paragraphs(text: str) -> Iterator[tuple[int, str]]:
    start = 0
    for gap in re.finditer(r"\n\s*\n", text):
        yield start, text[start:gap.start()]
        start = gap.end()
    yield start, text[start:]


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


def _scanned(tree: ast.Module, docstring_is_help: bool, alias_progs: Collection[str]) -> list[ast.Constant]:
    """The module's string literals the rule reads: not a ``prog=`` value, and not a docstring
    unless it is the module's own and shown as help outside a deprecated alias's parser."""
    progs = {id(k.value): k.value for k in ast.walk(tree)
             if isinstance(k, ast.keyword) and k.arg == "prog"}
    alias_help = any(
        isinstance(v, ast.Constant) and str(v.value).removeprefix("specy-road ") in alias_progs
        for v in progs.values()
    )
    skipped = progs.keys() | _docstrings(tree)
    if docstring_is_help and not alias_help and ast.get_docstring(tree) is not None:
        skipped -= {id(tree.body[0].value)}
    return [n for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skipped]


def user_facing_literals(sources: dict[str, str], alias_progs: Collection[str]) -> list[tuple[str, int, str]]:
    """Each displayed literal with its module name and first source line."""
    trees = {name: ast.parse(source) for name, source in sources.items()}
    shown = _help_docstring_modules(trees)
    return [
        (name, node.lineno, node.value)
        for name, tree in trees.items()
        for node in _scanned(tree, name in shown, alias_progs)
    ]


_JS_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`')
_JSON_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')

#: How a shipped file splits into ``(offset, text)`` pieces the rule reads, by suffix; any other
#: suffix is read whole. A JSON string is decoded; it holds no raw newline, so its line is kept.
SHIPPED_TEXTS: dict[str, Callable[[str], list[tuple[int, str]]]] = {
    ".js": lambda raw: [(m.start() + 1, m.group(0)[1:-1]) for m in _JS_STRING.finditer(raw)],
    ".json": lambda raw: [(m.start() + 1, json.loads(m.group(0)))
                          for m in _JSON_STRING.finditer(raw)],
}


# Decode the string forms found in JS bundles, including line continuations and code-point escapes.
_JS_ESCAPE = re.compile(r"\\(?:u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])")
_JS_ESCAPED = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0",
               "\r": "", "\n": "", "\r\n": "", "\u2028": "", "\u2029": ""}


def _decoded_js(text: str) -> str:
    def unescape(match: re.Match[str]) -> str:
        escape = match[0][1:]
        if len(escape) > 1 and escape[0] in "ux":
            return chr(int(escape[1:].strip("{}"), 16))
        return _JS_ESCAPED.get(escape, escape)

    return _JS_ESCAPE.sub(unescape, text)


def text_units(suffix: str, raw: str) -> list[tuple[int, str]]:
    """Source offsets and decoded strings or blank-line-separated paragraphs."""
    if suffix == ".js":
        return [(at, _decoded_js(value)) for at, value in SHIPPED_TEXTS[suffix](raw)]
    if suffix in SHIPPED_TEXTS:
        return SHIPPED_TEXTS[suffix](raw)
    return list(paragraphs(raw))


def js_line_offset(raw: str, start: int, at: int) -> int:
    """Physical newlines before a match at decoded offset `at` in a JS string."""
    token = _JS_STRING.match(raw, start - 1)
    count = 0
    for line in token[0][1:-1].splitlines(keepends=True)[:-1]:
        size = len(_decoded_js(line))
        if at < size:
            break
        at -= size
        count += line.count("\n")
    return count


_PY_QUOTE = re.compile(r"""(?i)([rufb]*)('{3}|"{3}|'|")""")


def python_match_line(raw: str, line: int, value: str, at: int) -> int:
    """Locate a match across adjacent tokens and escapes that the AST already joined and decoded."""
    node = next(n for n in ast.walk(ast.parse(raw)) if isinstance(n, ast.Constant)
                and n.lineno == line and n.value == value)
    source = ast.get_source_segment(raw, node)
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    decoded = []
    locations = []
    for token in tokens:
        if token.type != tokenize.STRING:
            continue
        prefix, quote = _PY_QUOTE.match(token.string).groups()
        content = token.string[len(prefix + quote):-len(quote)]
        for offset, part in enumerate(content.splitlines(keepends=True)):
            if "r" not in prefix.lower():
                # latin-1/backslashreplace preserves unicode through the Python escape decoder.
                part = codecs.decode(part.encode("latin-1", "backslashreplace"), "unicode_escape")
            if "f" in prefix.lower():
                part = part.replace("{{", "{").replace("}}", "}")
            decoded.append(part)
            locations.extend([line + token.start[0] - 1 + offset] * len(part))
    # For an f-string the AST value is the literal segment between interpolation expressions.
    start = "".join(decoded).find(value)
    return locations[start + at] if start >= 0 else line
