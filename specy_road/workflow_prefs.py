"""Project preferences in ``roadmap/git-workflow.yaml`` that the workflow respects (M15.22).

- ``pr_body_footer``: text finish-this-task appends to the PR body it writes.
- ``implementation_summary``: ``commit`` (default) or ``local``; whether
  executor prompts say to commit ``work/implementation-summary-<ID>.md`` or to
  leave it uncommitted for the review packet to read from the worktree. A
  ``.gitignore`` rule that ignores the summary wins over ``commit``: prompts never
  tell a worker to force-add an ignored path, and ``validate`` says so.
- ``land``: ``push`` (default) or ``local``; how merge mode lands the root
  repository (:mod:`specy_road.finish_land_local`).

Per-leaf settings (the summary rule, the PR body footer) are read from the
leaf's own checkout, found by :func:`leaf_root`, whichever checkout asks:
a linked leaf worktree can carry a committed setting its main checkout lacks.
``land`` is read by finish in the checkout that has the leaf's branch, which is
that same checkout.

See ``docs/git-workflow-preferences.md``. An unreadable config yields each
default, as :func:`specy_road.git_workflow_config._flag` does for booleans.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from specy_road.git_subprocess import git_root, git_text, run_bytes
from specy_road.managed_block import MARKER_START, MARKER_END
from specy_road.git_workflow_config import GIT_WORKFLOW_REL, load_git_workflow_config
from specy_road.runtime_paths import project_prefix
from specy_road.milestone_subtree import structural_leaf_ids

SUMMARY_COMMIT, SUMMARY_LOCAL = "commit", "local"
LAND_PUSH, LAND_LOCAL = "push", "local"

def prefixed(lines: list[str], prefix: str) -> list[str]:
    """Re-base project-relative entries onto the git root.

    Both ignore files live at the **git** root, but every entry above names a
    path inside the **project** root. Those coincide only in the embedded
    layout. Under a nested one — the project at ``sr/`` — an unprefixed
    ``roadmap/archive/`` matches nothing, and archived material silently stays
    in the IDE index: the bug this function exists to close. A re-include
    keeps its leading ``!`` in front of the prefix (``!sr/work/README.md``).
    """
    if not prefix:
        return list(lines)
    return ["!" + prefix + line[1:] if line.startswith("!") else prefix + line for line in lines]


def configured_summary(repo_root: Path) -> str:
    """The summary preference before Git decides whether a leaf can follow it."""
    return _value(repo_root, "implementation_summary") or SUMMARY_COMMIT


def summary_rel(node_id: str) -> str:
    """The leaf's implementation summary, relative to the project root."""
    return f"work/implementation-summary-{node_id}.md"


def archived_implementation_summary_rel(node_id: str) -> str:
    """Where finish keeps a committed implementation summary in history."""
    return f"work/done/implementation-summary-{node_id}.md"


def leaf_root(repo_root: Path, node_id: str) -> Path:
    """The project root of the checkout holding ``node_id``'s branch, else ``repo_root``.

    The one resolver for "this leaf's preferences": from the main checkout or
    any linked worktree, it names the worktree that has ``feature/rm-<codename>``
    checked out, where the leaf's commands run and its committed settings live.
    A leaf whose branch is checked out nowhere (or that has no codename) reads
    ``repo_root``.
    """
    from specy_road.roadmap_load import discover_manifest_path, load_roadmap   # noqa: PLC0415

    try:
        discover_manifest_path(repo_root)
    except FileNotFoundError:   # no roadmap here: nothing names the leaf's branch
        return repo_root
    node = next((n for n in load_roadmap(repo_root)["nodes"] if n.get("id") == node_id), None)
    if not node or not node.get("codename"):
        return repo_root
    want, holder = f"branch refs/heads/feature/rm-{node['codename']}", None
    for line in (git_text(["worktree", "list", "--porcelain"], repo_root) or "").splitlines():
        if line.startswith("worktree "):
            holder = Path(line[len("worktree "):])
        elif line == want and holder is not None:
            return holder / project_prefix(repo_root)
    return repo_root


def _value(repo_root: Path, key: str) -> Any:
    data, err = load_git_workflow_config(repo_root)
    return None if err or not data else data.get(key)


def pr_body_footer(repo_root: Path, node_id: str) -> str | None:
    """``node_id``'s ``pr_body_footer`` stripped, or ``None`` when unset; the schema refuses an empty or
    whitespace-only one."""
    text = _value(leaf_root(repo_root, node_id), "pr_body_footer")
    return text.strip() if text else None


def root_land(repo_root: Path) -> str:
    """``land`` for the root repository: ``push`` (default) or ``local``."""
    return _value(repo_root, "land") or LAND_PUSH


def summary_ignore_rules(repo_root: Path, node_ids: list[str]) -> dict[str, str]:
    """``{node_id: rule}`` for each leaf whose own summary path git ignores in ``repo_root``.

    One ``git check-ignore`` on the exact paths, so a rule naming some ids and
    not others is seen as written. ``rule`` is ``source:line:pattern``; a
    path whose deciding rule is a negation (``!pattern``) is not ignored.
    """
    paths = {summary_rel(i): i for i in node_ids}
    return {paths[p]: rule for p, rule in ignored_paths(repo_root, list(paths)).items()}


def ignored_paths(repo_root: Path, paths: list[str], *, use_index: bool = False) -> dict[str, str]:
    """Exact paths excluded by Git. Finish honors a destination already in the index."""
    if not paths:
        return {}
    names = b"".join(os.fsencode(p) + b"\0" for p in paths)
    args = [] if use_index else ["--no-index"]
    result = run_bytes(["check-ignore", *args, "-v", "-z", "--stdin"], repo_root, stdin=names)
    fields = iter(os.fsdecode(result.out).split("\0"))
    return {path: f"{source}:{line}:{pattern}" for source, line, pattern, path
            in zip(fields, fields, fields, fields) if not pattern.startswith("!")}


def implementation_summary_rule(repo_root: Path, node_id: str) -> str:
    """What ``node_id``'s executor prompts say to do with its summary: ``commit`` or ``local``.

    Read in the leaf's checkout (:func:`leaf_root`). ``commit`` (configured or
    the default) becomes ``local`` when git ignores that leaf's summary path,
    so no prompt asks for a force-add.
    """
    root = leaf_root(repo_root, node_id)
    rule = configured_summary(root)
    if rule == SUMMARY_COMMIT and summary_ignore_rules(root, [node_id]):
        return SUMMARY_LOCAL
    return rule


WORK_SCAFFOLD = ["work/*", "!work/README.md", "!work/.gitkeep", "!work/*.template.md"]
ACTIVE_EXCEPTION = "!work/implementation-summary-*.md"
ARCHIVE_EXCEPTION = "!work/done/"


def managed_work_rule(root: Path, prefix: str, *, stale_only: bool = False) -> str | None:
    """The source:line:pattern for the managed work exclusion in an intact block."""
    ignore = root / ".gitignore"
    if ignore.is_symlink() or not ignore.is_file():
        return None
    lines = ignore.read_text(encoding="utf-8").splitlines()
    if MARKER_START not in lines or MARKER_END not in lines:
        return None
    start = lines.index(MARKER_START) + 1
    block = lines[start:lines.index(MARKER_END)]
    pattern = f"{prefix}work/*"
    exceptions = prefixed([ACTIVE_EXCEPTION, ARCHIVE_EXCEPTION], prefix)
    if pattern not in block or stale_only and any(line in block for line in exceptions):
        return None
    return f".gitignore:{start + block.index(pattern) + 1}:{pattern}"


def _root_repair(project: Path, path: str, rule: str, local: bool) -> list[str]:
    """Project-relative rules for a conflict in the Git-root ignore file."""
    prefix = project_prefix(project)
    pattern = rule.split(":", 2)[2].lstrip("/")
    if ignored_paths(project, ["work"]) or pattern == f"{prefix}work/":
        lines = ["!work/", *WORK_SCAFFOLD]
        if not local:
            lines.append(ACTIVE_EXCEPTION)
        return [*lines, ARCHIVE_EXCEPTION]
    if not path.startswith("work/done/"):
        return [ACTIVE_EXCEPTION]
    return _archive_repair(project, rule, "work/")


def _archive_repair(project: Path, rule: str, relative: str) -> list[str]:
    """Reopen done/ and, when its contents are excluded, the summary files."""
    result = [f"!{relative}done/"]
    pattern = rule.split(":", 2)[2]
    work = f"{project_prefix(project)}work"
    directory_rules = {"done", "done/", f"{work}/done", f"{work}/done/", f"{work}/*"}
    if pattern.lstrip("/") not in directory_rules:
        result.append(f"!{relative}done/implementation-summary-*.md")
    return result


def summary_advice(project: Path, path: str, rule: str, *, local: bool) -> str:
    """Give repair lines relative to the ignore file which Git actually used."""
    source = rule.split(":", 1)[0]
    prefix = project_prefix(project)
    if source == ".gitignore":
        managed = rule == managed_work_rule(git_root(project) or project, prefix)
        if not local and managed:
            return "Run specy-road upgrade --only stubs in this checkout."
        lines = prefixed(_root_repair(project, path, rule, local), prefix)
        location = ("below the managed block in the Git-root .gitignore" if managed else
                    "after the deciding rule and below any managed block in the Git-root .gitignore")
    elif source in (f"{prefix}work/.gitignore", f"{prefix}work/done/.gitignore"):
        lines = ["!/implementation-summary-*.md"]
        if source == f"{prefix}work/.gitignore" and path.startswith("work/done/"):
            lines = _archive_repair(project, rule, "")
        location = f"after the deciding rule in {source}"
    else:
        return f"Review the deciding rule {rule} for {prefix}{path}."
    instruction = "add the following line" if len(lines) == 1 else "add the following lines"
    return f"{instruction} {location}:\n" + "\n".join(lines)


def summary_rule_notice(repo_root: Path, node_ids: list[str]) -> str | None:
    """Describe the effect and repair of each kind of summary conflict in this checkout."""
    if configured_summary(repo_root) != SUMMARY_COMMIT:
        return None
    paths = [make_path(i) for i in sorted(node_ids) for make_path in (summary_rel, archived_implementation_summary_rel)]
    conflicts = ignored_paths(repo_root, paths)
    if not conflicts:
        return None
    lines = ["implementation_summary is commit. Set implementation_summary: local to keep summaries local."]
    if any(not path.startswith("work/done/") for path in conflicts):
        lines.append("For ignored active summaries the ignore rule wins: executor prompts request a local summary.")
    if any(path.startswith("work/done/") for path in conflicts):
        lines.append("An archive-only conflict keeps the commit prompt. Normal finish cleanup can remove "
                     "the tracked active summary without archiving it.")
    advice = {}
    for path, rule in list(conflicts.items())[:3]:
        lines.append(f"{path} ({rule})")
        advice[summary_advice(repo_root, path, rule, local=False)] = None
    lines.extend(advice)
    if len(conflicts) > 3:
        lines.append(f"and {len(conflicts) - 3} more")
    return "\n".join(lines)


def warn_summary_rule(repo_root: Path, nodes: list[dict]) -> None:
    """Print :func:`summary_rule_notice` for the leaves of ``nodes`` as a stdout notice (``validate --strict``
    does not count it)."""
    if notice := summary_rule_notice(repo_root, sorted(structural_leaf_ids(nodes))):
        print(f"notice: {notice}")


def summary_handling(rule: str) -> str:
    """The executor-prompt clause after "write the summary", per :func:`implementation_summary_rule`."""
    if rule == SUMMARY_LOCAL:
        return ("and leave it uncommitted (`implementation_summary: local`, or `.gitignore` ignores it): the review "
                "packet reads it from this worktree, so never force-add it. Reviewers judge it, and finish "
                "removes it from `work/`.")
    return ("and commit it on the feature branch by explicit path: reviewers judge it, and finish removes it "
            "from `work/`.")
