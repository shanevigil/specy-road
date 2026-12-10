"""``specy-road upgrade``'s ``git-workflow.yaml`` migrations, its file-limits notice and its report
of the files its writes pushed over their line cap."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import yaml

from specy_road import safe_write
from specy_road.checks_config import Migration, _dump, _loads_to, _without_keys
from specy_road.file_limits_engine import (
    build_overlay_match_sets, collect_tracked_files, line_count, resolve_limits,
)
from specy_road.fs_atomic import read_text_exact, split_lines
from specy_road.git_workflow_config import GIT_WORKFLOW_REL, GRIND_OLD_PREFIX, old_grind_keys
from specy_road.runtime_paths import project_template_root, source_scan_root
from specy_road.upgrade_report import FILES, NOTICES, Report


def _section(title: str) -> None:
    """Print one section header of the upgrade's output."""
    print(f"\n== {title}", flush=True)   # the steps warn on stderr; keep a piped log in order


def _migrate_git_workflow(project: Path, verb: str, shown: str, out: Report,
                         migrate: Callable[[str], Migration | None], what: str) -> None:
    """Write one rewrite of ``roadmap/git-workflow.yaml`` and report ``what`` it did.

    ``migrate`` is :func:`specy_road.checks_config.migrate_text` (``baseline_cmd``,
    ``land_check_cmd`` and ``verify_cmd`` become ``checks:`` entries) or
    :func:`migrate_grind_text`. Every other key,
    ``require_implementation_review_before_finish`` among them, keeps its value; the report says
    when the file's comments and layout could not be kept.
    """
    path = project / GIT_WORKFLOW_REL
    if not path.is_file() or (done := migrate(read_text_exact(path))) is None:
        return
    safe_write.write(project, GIT_WORKFLOW_REL, done.text)
    layout = "" if done.layout_kept else "; written again in block style, without its comments"
    out.add(FILES, f"{verb} {shown}{GIT_WORKFLOW_REL.as_posix()} ({what}{layout})")


def migrate_grind_text(text: str) -> Migration | None:
    """``upgrade``'s rewrite of ``git-workflow.yaml``: each old top-level ``grind_session_<name>``
    key becomes ``<name>`` under ``grind:``.

    An existing ``grind:`` block is kept and the moved keys are added to it; a key it already sets
    wins and the old one is only removed, since it was ignored. ``None`` when there is nothing to
    rewrite, so a second run changes nothing, or when the text is not YAML or ``grind:`` is not a
    mapping (validate reports both). The layout rule is
    :func:`specy_road.checks_config.migrate_text`'s: the line edit is kept when its text loads to
    exactly the expected mapping, else the mapping is written again in block style.
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    old = old_grind_keys(data) if isinstance(data, dict) else []
    if not old or not isinstance(data.get("grind", {}), dict):
        return None
    grind = data.get("grind") or {}
    moved = {k.removeprefix(GRIND_OLD_PREFIX): data[k] for k in old
             if k.removeprefix(GRIND_OLD_PREFIX) not in grind}
    expected = {k: v for k, v in data.items() if k not in old}
    expected["grind"] = {**grind, **moved}
    out = _with_grind_keys(_without_keys(text, old), moved) if moved else _without_keys(text, old)
    if _loads_to(out, expected):
        return Migration(out, layout_kept=True)
    return Migration(_dump(expected), layout_kept=False)


def _with_grind_keys(text: str, moved: dict) -> str:
    """``text`` with ``moved`` added at the end of its block ``grind:`` mapping, or appended as a
    new ``grind:`` block when it has none on a line of its own. Lines are split on ``\\n`` only, so a lone CR,
    U+0085, U+2028 or U+2029 inside a line is part of that line and never a place to insert."""
    lines = split_lines(text, keepends=True)
    start = next((i for i, line in enumerate(lines)
                  if re.fullmatch(r"grind\s*:\s*(#.*)?", line.rstrip("\r\n"))), None)
    if start is None:
        return text.rstrip("\n") + "\n" + _dump({"grind": moved})
    end = start + 1
    while end < len(lines) and not re.match(r"\S", lines[end]):   # the block's indented lines
        end += 1
    while end > start + 1 and not lines[end - 1].strip():   # blank lines after it stay after it
        end -= 1
    children = [line for line in lines[start + 1:end] if line.strip()
                and not line.lstrip().startswith("#")]
    indent = re.match(r"\s*", children[0]).group() if children else "  "
    head = "".join(lines[:end])
    head += "" if head.endswith("\n") else "\n"
    added = "".join(indent + line for line in split_lines(_dump(moved), keepends=True))
    return head + added + "".join(lines[end:])


FILE_LIMITS = "constraints/file-limits.yaml"


def _file_limits_config(root: Path) -> dict | None:
    """``root``'s ``constraints/file-limits.yaml`` as a mapping; None when absent or unreadable."""
    cfg_path = root / FILE_LIMITS
    try:
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else None
    except (OSError, yaml.YAMLError):
        cfg = None
    return cfg if isinstance(cfg, dict) else None


def _file_cap(cfg: dict) -> tuple[object, object]:
    """``(max_lines_per_file, hard_alerts.max_lines_per_file)``, the values the template sets."""
    alerts = cfg.get("hard_alerts")
    warn = alerts.get("max_lines_per_file") if isinstance(alerts, dict) else None
    return cfg.get("max_lines_per_file"), warn


def _report_file_limits_default(project: Path, shown: str, out: Report) -> None:
    """One notice when the project's file cap differs from the template's; never a rewrite."""
    cfg = _file_limits_config(project)
    default = _file_limits_config(project_template_root())
    if cfg is None or _file_cap(cfg) == _file_cap(default):
        return
    (cap, warn), (new_cap, new_warn) = _file_cap(cfg), _file_cap(default)
    warning = "no warning" if warn is None else f"a warning at {warn}"
    out.add(NOTICES, f"{shown}{FILE_LIMITS} caps files at {cap} lines with {warning}; the template"
            f" default is now {new_cap} lines with a warning at {new_warn}. upgrade leaves this"
            " file as it is; edit it to adopt the default.")


def _capped_lines(project: Path, top: Path) -> dict[str, tuple[int, int]]:
    """``{path from top: (lines, cap)}`` for every file the project's ``constraints/file-limits.yaml``
    caps; ``top`` is the git root, so the report names each path from there.

    Read the way ``specy-road file-limits`` reads it: globs anchored at the
    source scan root, overlays applied, git-ignored files skipped.
    """
    cfg = _file_limits_config(project)
    if cfg is None:
        return {}
    root = source_scan_root(project)
    overlays = build_overlay_match_sets(root, cfg)
    out: dict[str, tuple[int, int]] = {}
    for path in collect_tracked_files(root, cfg):
        rel = path.relative_to(root).as_posix()
        out[path.relative_to(top).as_posix()] = (
            line_count(path), resolve_limits(rel, cfg, overlays).max_lines_per_file)
    return out


def _report_line_caps(
    before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]],
) -> None:
    """Name each file this run changed that is now over its cap; one already over is not blamed."""
    lines: list[str] = []
    for rel, (new, cap) in sorted(after.items()):
        old = before[rel][0] if rel in before else 0
        if new <= cap or (rel in before and old == new):
            continue
        if old > cap:
            lines.append(f"{rel}: already over its cap before this upgrade"
                         f" ({old} -> {new} lines, cap {cap})")
        else:
            lines.append(f"{rel}: this upgrade pushed it over its cap:"
                         f" {old} -> {new} lines (cap {cap})")
    if lines:
        _section("file-limits on the files it wrote")
        for line in lines:
            print(line)
