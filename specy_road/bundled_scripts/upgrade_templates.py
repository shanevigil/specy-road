"""``specy-road upgrade``'s shipped docs and work templates.

What it copies into a project that lacks them, never overwriting, and the step labels its help and
``.specyrd/README.md`` list.
"""

from __future__ import annotations

import re
from pathlib import Path

from specy_road import safe_write
from specy_road.agents_md_block import load_order_paths, render_rules
from specy_road.bundled_scripts.upgrade_generated import git_root_relative
from specy_road.managed_block import refused_link, resolves_outside
from specy_road.runtime_paths import project_template_root, specy_road_package_dir


def copy_missing_docs(
    project: Path, *, dry_run: bool = False, declined: list[str] | None = None, shown: str = "",
) -> list[str]:
    """Copy the ``docs/`` files this version's load order names and the project lacks.

    The load order sends every agent to them, and only ``init project`` copied
    them, so a repo scaffolded before a doc shipped has a load order pointing at
    nothing. An existing file (or link) is the project's and stays as it is.
    A doc the safe-write rule refuses (a link on its path) is appended to ``declined`` and its
    ``skipped`` line names it, and the paths in its reason, from the git root (``shown`` is the
    project's path within it).
    """
    src_root = project_template_root()
    copied: list[str] = []
    for rel in load_order_paths(render_rules().splitlines()):
        src, dst = src_root / rel, project / rel
        if not rel.startswith("docs/") or not src.is_file() or dst.exists() or dst.is_symlink():
            continue
        if why := refused_link(project, dst):
            print(f"skipped {shown}{rel} ({git_root_relative(why, project, shown)})")
            if declined is not None:
                declined.append(rel)
            continue
        if not dry_run:
            safe_write.copy(project, src, dst)
        copied.append(rel)
    return copied


# --- Missing work/*.template.md files that prompts and command stubs reference --


_WORK = Path("work")
_TEMPLATE_SUFFIX = ".template.md"
_REF_IN_SOURCE = re.compile(r"work/([A-Za-z0-9][A-Za-z0-9.-]*\.template\.md)")
_README_SECTION = re.compile(
    r"## Updating after `pip install -U specy-road`\s*\n\n(.*?)(?:\n## |\Z)",
    re.DOTALL,
)

# Kept in sync with upgrade.py's docstring and ``.specyrd/README.md``.
UPGRADE_STEP_LABELS: tuple[str, ...] = (
    "--only schemas",
    "--only profiles",
    "shipped docs and templates",
    "--only stubs",
    "validate",
    "digest --check",
)


def bundled_work_template_names() -> frozenset[str]:
    """Basenames of every ``*.template.md`` under ``templates/project/work/``."""
    root = project_template_root() / _WORK
    if not root.is_dir():
        return frozenset()
    return frozenset(p.name for p in root.glob(f"*{_TEMPLATE_SUFFIX}"))


def _prompt_builder_sources() -> list[Path]:
    bundled = specy_road_package_dir() / "bundled_scripts"
    paths = [bundled / "do_next_prompt.py"]
    paths.extend(sorted(bundled.glob("role_prompt*.py")))
    paths.extend(
        sorted((specy_road_package_dir() / "templates" / "specyrd" / "commands").glob("*.md"))
    )
    return paths


def referenced_work_template_names() -> frozenset[str]:
    """Names of ``work/*.template.md`` cited in prompt builders and specyrd command stubs."""
    found: set[str] = set()
    for path in _prompt_builder_sources():
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for match in _REF_IN_SOURCE.finditer(text):
            found.add(match.group(1))
    return frozenset(found)


def upgrade_help_step_labels(doc: str | None) -> tuple[str, ...]:
    """Step labels in order, as ``upgrade --help`` lists them."""
    if not doc:
        return ()
    labels: list[str] = []
    for line in doc.splitlines():
        stripped = line.strip()
        if not stripped or stripped[0] not in "123456789":
            continue
        if ". ``" in stripped:
            head, _, rest = stripped.partition(". ``")
            if not head.isdigit():
                continue
            name, _, tail = rest.partition("``")
            labels.append(name.strip())
            if ", then ``" in tail:
                _, _, second = tail.partition(", then ``")
                second_name, _, _ = second.partition("``")
                labels.append(second_name.strip())
        elif stripped[0].isdigit() and ". " in stripped:
            head, _, rest = stripped.partition(". ")
            if not head.isdigit():
                continue
            title, _, _ = rest.partition(" —")
            labels.append(title.strip().rstrip(","))
    return tuple(labels)


def readme_upgrade_step_labels(readme_text: str) -> tuple[str, ...]:
    """Parse the upgrade step labels from the ``Updating after pip install`` paragraph."""
    section = _README_SECTION.search(readme_text)
    if not section:
        return ()
    body = section.group(1)
    positions = [body.find(label) for label in UPGRADE_STEP_LABELS]
    if any(p < 0 for p in positions) or positions != sorted(positions):
        return ()
    return UPGRADE_STEP_LABELS


def work_template_ship_plan(project_root: Path) -> tuple[list[str], list[str]]:
    """Project-relative template paths to copy vs refused (symlink outside the repo).

    Refusal is decided before any write or ``would write`` / ``wrote`` claim.
    """
    ship = bundled_work_template_names() & referenced_work_template_names()
    to_copy: list[str] = []
    refused: list[str] = []
    for name in sorted(ship):
        rel = f"{_WORK.as_posix()}/{name}"
        path = project_root / rel
        if path.exists() or path.is_symlink():
            continue
        src = project_template_root() / _WORK / name
        if not src.is_file():
            continue
        if resolves_outside(project_root, path):
            refused.append(rel)
        else:
            to_copy.append(rel)
    return to_copy, refused


def work_template_skip_message(rel: str) -> str:
    """Same wording ``copy_missing_docs`` uses for an out-of-repo symlink."""
    return f"skipped {rel} (a symlink leads outside the repository)"


def copy_missing_work_templates(
    project: Path,
    *,
    dry_run: bool = False,
    existence_root: Path | None = None,
) -> list[str]:
    """Copy bundled work templates the prompts reference when the project lacks them.

    Never overwrites an existing file or symlink. Returns project-relative paths
    such as ``work/review-record.template.md``.

    ``existence_root`` is where to test for an existing file; copies land under
    ``project`` (defaults to the same root).
    """
    exists_at = existence_root or project
    to_copy, _refused = work_template_ship_plan(exists_at)
    copied: list[str] = []
    for rel in to_copy:
        src = project_template_root() / rel
        dst = project / rel
        if resolves_outside(project, dst):
            continue
        if not dry_run:
            safe_write.copy(project, src, dst)
        copied.append(rel)
    return copied
