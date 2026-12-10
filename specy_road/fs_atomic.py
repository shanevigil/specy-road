"""Replace a file's text in one step, so a reader sees the old or the new file, never half of one.

Writers that must refuse symlinks on the path use :mod:`specy_road.safe_write` or
:func:`specy_road.review_write_check.replace_file` instead; this helper takes no
repository root and checks nothing.
"""

from __future__ import annotations

import os
from difflib import SequenceMatcher
from pathlib import Path


def atomic_write_text(path: Path, text: str, *, tmp: Path | None = None) -> None:
    """Write ``text`` to a temporary file beside ``path``, then rename it over ``path``.

    The text is UTF-8 and written as given: no newline is translated, so a ``\r\n``
    kept by :func:`read_text_exact` is not doubled where ``os.linesep`` is ``\r\n``. The
    temporary file is ``tmp``, or ``.<name>.<pid>.tmp`` in ``path``'s directory; it is
    created with the process umask, so a new or replaced file gets that mode. A failed
    write leaves the temporary file where it is: a caller that rolls back passes its
    own ``tmp`` so it can remove it.
    """
    tmp = tmp or path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def read_text_exact(path: Path) -> str:
    """``path``'s UTF-8 text with its line endings kept exactly: no ``\\r\\n`` or ``\\r`` translation.

    For a reader whose text is written back or compared with what was written:
    :meth:`Path.read_text` would turn a user's CRLF into LF.
    """
    with path.open(encoding="utf-8", newline="") as f:
        return f.read()


def split_lines(text: str, *, keepends: bool = False) -> list[str]:
    """``text`` split on ``\\n`` only, as :meth:`str.splitlines` splits a ``\\n``-only text.

    :meth:`str.splitlines` also breaks on ``\\r``, U+0085, U+2028, U+2029 and others,
    which a value written by specy-road may hold. As with it, a final ``\\n`` ends the
    last line rather than starting an empty one, and any ``\\r`` stays in its line.
    With ``keepends`` each line keeps its ``\\n``, so ``"".join`` gives ``text`` back.
    """
    lines = text.split("\n")
    if keepends:
        lines = [line + "\n" for line in lines[:-1]] + [lines[-1]]
    return lines[:-1] if lines[-1] == "" else lines


def insert_at_section_end(lines: list[str], start: int, end: int, block: str) -> str:
    """The text of ``lines`` with ``block`` at the end of the section ``lines[start + 1:end]`` (heading at ``start``).

    ``lines`` is a text split by :func:`split_lines` with ``keepends``, every line ending in ``\\n``. Each line
    is kept byte for byte, CRLF included, and so are the blank lines that close the section: ``block`` goes
    after the section's last non-blank line, or, in a section with only blank lines, after those. The lines
    this adds end in ``\\n``: ``block`` with a ``\\n``, a blank line before it when the heading has no line under
    it, and a blank line after it when a following line would otherwise touch it. An empty ``block`` adds only
    that last blank line.
    """
    last = next((i + 1 for i in range(end - 1, start, -1) if lines[i].strip()), end)
    gap = "\n" * (last == start + 1)
    closing = "".join(lines[last:end]) or "\n" * (end < len(lines))
    return "".join(lines[:last]) + gap + block + "\n" * bool(block) + closing + "".join(lines[end:])


def keep_unchanged_lines(old: str, new: str) -> str:
    """``new`` written over ``old``, with each line whose text is unchanged kept exactly as ``old`` had it.

    Lines are split on ``\\n`` only and compared with their ``\\r\\n`` read as ``\\n``. The lines the two texts share,
    in order (the longest matching runs, as :mod:`difflib` finds them), are written as ``old`` has them, so a CRLF
    line keeps its CRLF wherever lines added, removed or changed above it move it to. Every other line is written as
    ``new`` has it. A last line with no ``\\n`` matches only a last line with none.
    """
    olds, news = split_lines(old, keepends=True), split_lines(new, keepends=True)
    out = list(news)
    keys = [[line.removesuffix("\r\n") + "\n" * line.endswith("\r\n") for line in side] for side in (olds, news)]
    for a, b, size in SequenceMatcher(None, *keys, autojunk=False).get_matching_blocks():
        out[b:b + size] = olds[a:a + size]
    return "".join(out)
