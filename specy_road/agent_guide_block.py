"""Keep one specy-road section inside a consumer's ``CLAUDE.md``.

``specyrd init`` used to write the whole of ``CLAUDE.md`` from a template, and
``--force`` — documented only as "overwrite existing specyrd-managed command
files and README" — replaced a consumer's hand-authored guide with it. No
warning, no backup, no diff, and the file was never listed in
``.specyrd/manifest.json``, so nothing downstream could even tell whether the
kit owned it.

``CLAUDE.md`` belongs to the consumer for exactly the reason ``.gitignore``
does: they have their own content in it, and we have one section that must stay
current. So it gets the same treatment — a marked block, rewritten in place,
with everything outside the markers never read and never touched. See
:mod:`specy_road.managed_block`.

The markers here are HTML comments rather than ``#``: in Markdown a ``#``
marker would render as a top-level heading in the middle of someone's document.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

from specy_road import __version__
from specy_road.managed_block import (
    HTML_COMMENT,
    UNCHANGED,
    apply_managed_block,
)

AGENT_GUIDE = "CLAUDE.md"
_TEMPLATE_NAME = "claude-md-block.md"
#: ``claude_md_block`` in the git root's ``.specyrd/manifest.json``.
CLAUDE_MD_BLOCK = "claude_md_block"
CLAUDE_MD_MANAGED = "managed"
CLAUDE_MD_NONE = "none"

# Which agent packs contribute a guide section. Cursor is steered by
# `.cursor/rules/` and `.cursorindexingignore` instead, and `generic` has no
# convention to hook into.
GUIDE_AGENTS = frozenset({"claude-code"})

#: The line after each rule in ``agent_rule_provenance.md``: why the rule exists, for maintainers
#: only. The block templates are that file's sections without these lines.
PROVENANCE = re.compile(r"<!-- prevents: [^|]+ \| enforced: [^|]+ \| ref: [^|]+ -->")


def strip_provenance(text: str) -> str:
    """``text`` without its provenance lines, so agents never pay for them in context."""
    lines = text.splitlines(keepends=True)
    return "".join(ln for ln in lines if not PROVENANCE.fullmatch(ln.rstrip("\n")))


def block_template(name: str) -> str:
    """The ``templates/specyrd`` file ``name``: provenance lines stripped, version filled in.

    The one reader for every agent-file template: the ``CLAUDE.md`` block here,
    and the ``AGENTS.md`` stub and rules file in :mod:`specy_road.agents_md_block`.
    """
    path = Path(__file__).resolve().parent / "templates" / "specyrd" / name
    if path.is_file():
        text = path.read_text(encoding="utf-8")
    else:
        text = (
            resources.files("specy_road").joinpath("templates", "specyrd", name)
            .read_text(encoding="utf-8")
        )
    return strip_provenance(text).replace("{{SPECYRD_VERSION}}", __version__)


def claude_md_block_mode(manifest: dict) -> str:
    """``managed`` when ``claude_md_block`` is absent or ``managed``; ``none`` skips the block.

    The argument is the git-root manifest, not the value taken out of it: a present JSON null
    is not an absent key. Only the strings ``managed`` and ``none`` are accepted. Null and any
    other value are refused, and the message names both.
    """
    value = manifest[CLAUDE_MD_BLOCK] if CLAUDE_MD_BLOCK in manifest else CLAUDE_MD_MANAGED
    if value == CLAUDE_MD_MANAGED:
        return CLAUDE_MD_MANAGED
    if value == CLAUDE_MD_NONE:
        return CLAUDE_MD_NONE
    raise ValueError(
        f'{CLAUDE_MD_BLOCK} must be "{CLAUDE_MD_MANAGED}" or "{CLAUDE_MD_NONE}", not {value!r}'
    )


def render_guide_lines(project_prefix: str = "") -> list[str]:
    """The block body, with the project prefix and version substituted.

    ``project_prefix`` is the project root's path within the checkout (``"sr/"``
    or ``""``). ``CLAUDE.md`` lives at the **git** root while every path it
    names is inside the **project** root, and those coincide only in the
    embedded layout — so without this a nested repo got a guide in which every
    pointer was wrong.
    """
    text = block_template(_TEMPLATE_NAME).replace("{{PROJECT_PREFIX}}", project_prefix)
    return text.rstrip("\n").splitlines()


def apply_agent_guide_block(
    git_root: Path, project_prefix: str = "", *, dry_run: bool = False
) -> str:
    """Write the specy-road section into ``CLAUDE.md``. Returns the outcome."""
    return apply_managed_block(
        git_root / AGENT_GUIDE,
        render_guide_lines(project_prefix),
        style=HTML_COMMENT,
        dry_run=dry_run,
    )


def apply_guide_and_report(
    git_root: Path,
    prefix: str,
    written: list[str],
    *,
    agent: str,
    dry_run: bool = False,
) -> None:
    """:func:`apply_agent_guide_block` for packs that have one, reporting it.

    Mirrors ``agent_ignores.apply_and_report`` so a caller reports both managed
    blocks the same way.
    """
    if agent not in GUIDE_AGENTS:
        return
    outcome = apply_agent_guide_block(git_root, prefix, dry_run=dry_run)
    if outcome != UNCHANGED:
        written.append(f"{AGENT_GUIDE} ({outcome})")
