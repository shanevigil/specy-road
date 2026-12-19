#!/usr/bin/env python3
"""Bring a consumer repo up to the installed specy-road: ``specy-road upgrade``.

After ``pip install -U specy-road``, ``pipx upgrade specy-road`` or
``uv tool upgrade specy-road`` the repo still carries what older versions
copied into it. Adopters of 0.3.1rc1 ran the separate refresh commands from
memory, in different orders, and stopped at different points: one kept
duplicate ``/specyrd-…`` commands because the ``rm`` was buried in output,
another never got the ``AGENTS.md`` block. This runs every refresh, in order,
and nothing else:

1. ``--only schemas``  — ``schemas/``
2. ``--only profiles`` — missing ``model-profiles/`` files, never overwriting
3. shipped docs and templates — missing ``docs/`` files the ``.specyrd/AGENTS.md`` load order names
   and missing ``work/*.template.md`` files prompts reference (never overwriting)
4. ``--only stubs``    — IDE skills and the managed blocks (``--prune`` deletes
   the stubs this version no longer installs, and ``.cursor``/``.codex`` copies
   of the skills that are links or verbatim stubs)
5. ``validate``, then ``digest --check``; in between, when validate passes, it
   writes ``roadmap-context.md`` (``specy-road digest``) when missing or drifted
   and ``roadmap.md`` (``specy-road export``) when tracked and drifted

The refreshes print one report in four fixed sections: files added or changed,
schema refreshes, profile refreshes, and notices.

``--only stubs|schemas|profiles`` runs that one refresh on its own, in the
checkout, with no mirror, validate or report: the step ``refresh-stubs``,
``refresh-schemas`` and ``refresh-profiles`` ran, which are deprecated aliases
of it. ``--diff`` belongs to ``--only stubs``; ``--force``, ``--profile``,
``--profiles``, ``--check``, ``--render``, ``--capture``, ``--from`` and
``--accept`` to ``--only profiles`` (``--profile API_ID`` is
``refresh-profiles --only API_ID``).

It first prints the running version, its ``sys.prefix`` and every
``specy-road``/``specyrd`` on PATH. After writing it names each file its own
writes pushed over the project's file-limits cap (a file already over is not
blamed on it), and lists the other git worktrees whose directories exist: a
claimed leaf's worktree takes the upgrade through its merge, and the others
still carry the old managed files while sharing this install. The
``.gitignore`` restore notice names the changed patterns and a count of the
implementation summaries they make visible; ``--verbose`` lists their paths.

Each step keeps its own narrow contract; the roadmap, planning sheets and
anything outside a managed block are never touched. The refreshes run once, on
a temporary mirror of the checkout that keeps its links and leaves gitignored
files out: tracked files, untracked files git does not ignore, and files the
refreshes read. A symlink to an ignored file or directory does not copy that
target. A directory that cannot be searched is left out, on a real run and a
dry run. It prints a line before that copy. What they wrote there
is the plan, which is then written into the checkout. ``--dry-run`` lists the
same plan, reuses that mirror for a temporary copy and runs ``validate`` there;
the checkout is never written, and the generated files it would write are
listed as ``would write``, the digest rendered from the checkout's history,
read-only. Choosing the files reads the caller's excludes file on a real run
and a dry run, so a global ``core.excludesFile`` hides the same paths in both.
Every git call runs with every ``GIT_`` variable of
the caller's removed and a timeout; git commands inside the plan's mirror and
the dry run's copy read no global or system config and run no hook. The exit
code is 2 when a git
call it depends on fails or times out, 1 when ``validate`` fails or a write
is refused, and 0 otherwise. A generated file with a symlink on its path is
refused, and ``digest`` stays a next step, as it does when ``validate`` fails
(nothing is regenerated from an invalid graph). A refused stub, skill file,
skill link or ignore file is printed ``error:``; that path is left as it is,
the rest of the plan is applied. A refused ``AGENTS.md``, ``CLAUDE.md``,
shipped doc, work template or profile stays a report line. Read validate's
notices for what the new version reports (held milestones among them).
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shlex
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from specy_road import __version__, git_subprocess
from specy_road.agent_guide_block import AGENT_GUIDE
from specy_road.agent_ignores import CURSOR_INDEXING_IGNORE
from specy_road.agents_md_block import AGENTS_FILES, load_order_paths, print_migration, render_rules
from specy_road.bundled_scripts.digest_cli import cmd_digest
from specy_road.checks_config import migrate_text
from specy_road.git_workflow_config import GIT_WORKFLOW_REL, track_worker_logs
from specy_road.workflow_prefs import (
    ACTIVE_EXCEPTION, ARCHIVE_EXCEPTION, archived_implementation_summary_rel, configured_summary,
    ignored_paths, managed_work_rule, prefixed, summary_rel,
)
from specy_road.roadmap_graph import load_roadmap
from specy_road.milestone_subtree import structural_leaf_ids
from specy_road.bundled_scripts import refresh_profiles as refresh_profiles_cli
from specy_road.bundled_scripts import refresh_schemas as refresh_schemas_cli
from specy_road.bundled_scripts import refresh_stubs as refresh_stubs_cli
from specy_road.bundled_scripts.refresh_profiles import (
    add_profile_options, bundled_profiles_dir, refresh_profiles, selection_notice,
)
from specy_road.bundled_scripts.refresh_schemas import (
    SCHEMAS_DIRNAME, bundled_schemas_dir, missing_schema_names, refresh_schemas,
)
from specy_road.bundled_scripts.refresh_stubs import _prefix, _resolve_root, refresh_stubs, report
from specy_road.bundled_scripts.upgrade_generated import (
    GitFailed, checked, regenerate, scratch_environ, use_live_history,
)
from specy_road.bundled_scripts.upgrade_plan import (
    Entry, Mirror, Plan, apply_plan, check_changes, conflicts, make_plan, snapshot_outside,
)
from specy_road.bundled_scripts.upgrade_reports import (
    _capped_lines, _migrate_git_workflow, _report_file_limits_default, _report_line_caps, _section,
    migrate_grind_text,
)
from specy_road.bundled_scripts.upgrade_templates import (
    bundled_work_template_names, copy_missing_docs, copy_missing_work_templates,
    work_template_ship_plan, work_template_skip_message,
)
from specy_road.validate_roadmap_runner import validate_at
from specy_road.digest import DEFAULT_OUTPUT
from specy_road.generated_files import GENERATED_COMMITTED
from specy_road.git_subprocess import git_bytes, git_root, git_text
from specy_road.ignore_report import (
    GITIGNORE, attempt, observe, observed, print_matches, scratch_git_env,
)
from specy_road import safe_write
from specy_road.managed_block import (
    refused_link, rule_refusal,
)
from specy_road.safe_write import SafeWriteError
from specy_road.orchestration import PROFILES_REL, read_claims
from specy_road.runtime_paths import (
    add_repo_root_arg,
    prefix_within,
    project_root,
)
from specy_road.specyrd_init import COMMAND_FILES
from specy_road.specyrd_skills import LINK_DEST, MIRROR_DIRS, link_rel, skill_rel, stem
from specy_road.upgrade_report import FILES, NOTICES, PROFILES, SCHEMAS, Report
from specy_road.version_skew import print_install_report

CHECKLIST = (
    "Inspect `git diff` and `git status` (new schema and skill files are untracked), then commit.",
    "Text you wrote outside the managed blocks (CLAUDE.md, docs) may still name the old version"
    " or .cursor/commands/; search for it.",
)


# Outcome words with which the refreshes report a path they leave as it is (managed_block,
# specyrd_skills). A ``refused: <why>`` of the safe-write rule (a stub, skill file, skill link or
# ignore file) is an ``error`` instead (rule_refusal): it is printed as ``error:`` and the upgrade
# exits 1.
_DECLINED = {"refused": "refuse", "skipped": "skip", "failed": "fail"}


def _report_schemas(project: Path, verb: str, shown: str, out: Report) -> None:
    new = {f"{SCHEMAS_DIRNAME}/{name}" for name in missing_schema_names(project)}
    schemas = refresh_schemas(project)
    for rel in schemas:
        out.add(SCHEMAS, f"{verb} {shown}{rel}" + (" (new in this version)" if rel in new else ""))
    if not schemas:
        out.add(SCHEMAS, f"{shown}schemas/ already current")


def _report_profiles(project: Path, verb: str, shown: str, out: Report) -> None:
    profiles, kept = refresh_profiles(project)
    for rel in profiles:
        out.add(PROFILES, f"{verb} {shown}{rel}")
    notice = selection_notice(profiles, kept, roster=True)
    if notice:
        out.add(PROFILES, notice)


def _report_shipped_docs(
    project: Path, verb: str, existence_root: Path, shown: str, out: Report,
) -> list[str]:
    declined_docs: list[str] = []
    with out.capture(NOTICES):   # a doc the rule refuses prints its ``skipped`` line
        docs = copy_missing_docs(project, declined=declined_docs, shown=shown)
    to_copy, refused = work_template_ship_plan(existence_root)
    for rel in docs:
        out.add(FILES, f"{verb} {shown}{rel} (named in the .specyrd/AGENTS.md load order)")
    for rel in to_copy:
        out.add(FILES, f"{verb} {shown}{rel} (work template referenced by prompts)")
    for rel in refused:
        out.add(NOTICES, work_template_skip_message(f"{shown}{rel}"))
    if not docs:
        out.add(FILES, "every shipped doc the load order names is present")
    if not to_copy and not refused:
        out.add(FILES, "every work template prompts reference is present")
    return declined_docs


def _repair_candidates(project: Path, checkout: Path) -> list[str]:
    """Leaf paths whose exact deciding rule belongs to the old managed work block."""
    prefix = prefix_within(checkout, project)
    managed = managed_work_rule(checkout, prefix, stale_only=True)
    if managed is None or configured_summary(project) != "commit":
        return []
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            leaf_ids = sorted(structural_leaf_ids(load_roadmap(project)["nodes"]))
    except (SystemExit, OSError, ValueError, KeyError):
        # Validate reports malformed manifests and chunks after the refresh writes its plan.
        return []
    paths = [make_path(i) for i in leaf_ids for make_path in (summary_rel, archived_implementation_summary_rel)]
    return [p for p, rule in ignored_paths(project, paths).items()
            if rule == managed]


def _repair_notice(
    project: Path, checkout: Path, candidates: list[str], verb: str, *, existence_root: Path,
    verbose: bool,
) -> str:
    """Name the changed patterns and count the existing summaries they make visible.

    Only paths visible after the managed block was written count, and only those that are files
    under ``existence_root``; ``verbose`` appends those same paths.
    """
    blocked = ignored_paths(project, candidates)
    restored = [p for p in candidates if p not in blocked]
    if not restored:
        return ""
    prefix = prefix_within(checkout, project)
    patterns = " and ".join(f"`{p}`" for p in prefixed([ACTIVE_EXCEPTION, ARCHIVE_EXCEPTION], prefix))
    existing = [p for p in restored if (existence_root / p).is_file()]
    noun = "summary" if len(existing) == 1 else "summaries"
    listed = f" Paths: {', '.join(prefix + p for p in existing)}." if verbose else ""
    return (f"{verb} `.gitignore` ({patterns}) to restore visibility of {len(existing)} existing"
            f" implementation {noun} (active and archived) for current leaf ids."
            f" Already-tracked summaries need no re-add.{listed}")


def _report_stubs_declined(
    project: Path, checkout: Path, *, preview: bool, prune: bool, declined_docs: list[str],
    out: Report,
) -> dict[str, str]:
    with out.capture(NOTICES):   # the AGENTS.md migration, the ignore note
        print_migration(project, _prefix(checkout, project))
        written, orphans = refresh_stubs(checkout, project=project, prune=prune)
    with out.capture(FILES):
        if written or orphans:
            report(written, orphans, dry_run=preview, pruned=prune, footer=False)
        else:
            print("stubs and managed blocks already current")
    prefix = _prefix(checkout, project)
    declined = {f"{prefix}{rel}": "refuse" for rel in declined_docs}
    for entry in written:
        if action := _declined(getattr(entry, "outcome", "")):
            declined[entry.path] = action
    return declined


def _declined(outcome: str) -> str | None:
    """The plan action for an outcome that left its path as it was; a rule refusal is printed as
    ``error:``."""
    if why := rule_refusal(outcome):
        print(f"error: {why}", file=sys.stderr)
        return "error"
    return next((a for word, a in _DECLINED.items() if outcome.startswith(word)), None)


def _refresh(
    project: Path,
    checkout: Path,
    *,
    preview: bool,
    prune: bool,
    verbose: bool,
    existence_project: Path | None = None,
) -> dict[str, str]:
    """Run the refreshes for real on ``checkout`` (the plan's mirror) and print their one report;
    ``preview`` changes only the wording.

    Returns ``{checkout-relative path: refuse | error | skip | fail}`` for each path they left as it
    was.
    """
    verb = "would write" if preview else "wrote"
    shown = prefix_within(checkout, project)   # every path is printed from the git root
    out = Report()
    _report_schemas(project, verb, shown, out)
    _report_profiles(project, verb, shown, out)
    declined_docs = _report_shipped_docs(project, verb, existence_project or project, shown, out)
    candidates = _repair_candidates(project, checkout) if preview else []
    declined = _report_stubs_declined(project, checkout, preview=preview, prune=prune,
                                      declined_docs=declined_docs, out=out)
    if msg := _repair_notice(project, checkout, candidates, "Would update",
                             existence_root=existence_project or project, verbose=verbose):
        out.add(NOTICES, msg)
    _migrate_git_workflow(project, verb, shown, out, migrate_text,
                          "baseline_cmd, land_check_cmd and verify_cmd become checks: entries")
    _migrate_git_workflow(project, verb, shown, out, migrate_grind_text,
                          "grind_session_* keys move under grind:")
    _report_file_limits_default(existence_project or project, shown, out)
    notice = _tracked_work_notice(checkout, project, existence_project or project)
    if notice:
        out.add(NOTICES, notice)
    out.print()
    return declined


_VALIDATE_FAILED = "Fix the validate errors above; the refreshes are written either way."
_REFUSED_STEP = ("Replace each path refused above (error:, refused) with a regular file: any"
                 " symlink on its path is"
                 " refused, except .claude/skills -> ../.agents/skills or .agents/skills ->"
                 " ../.claude/skills."
                 " Then run specy-road upgrade again.")


def _check(
    project: Path, tracked_in: Path, verb: str, refused: bool, caller_env: dict[str, str],
    before_digest: Callable[[], None] = lambda: None, *, shown: str,
) -> tuple[str | None, bool]:
    """``(what failed, as the first next step, or None; generated files done)``; each step prints
    its own detail.

    A failed ``validate``, a refused generated file, or ``refused`` (the plan
    has an ``error`` entry: a stub, skill file, skill link or ignore file the
    rule refused) fails the run (exit 1).
    The generated files are done only when validate passed (so they were
    regenerated), nothing was refused, and ``digest --check`` passes; otherwise
    ``specy-road digest`` stays a next step. ``before_digest`` runs once
    validate has passed, before the digest is regenerated. ``shown`` is the project's path within
    the git root, which each generated file's line starts with.
    """
    _section("validate")
    try:
        validate_at(project)
        valid = True
    except SystemExit as e:
        valid = not e.code
    generated_refused = False
    if valid:
        before_digest()
        _section("generated files")
        generated_refused = regenerate(project, tracked_in, verb, caller_env, shown)
    _section("digest --check")
    ns = argparse.Namespace(output=DEFAULT_OUTPUT, check=True, repo_root=project)
    # A digest the rule refuses is never read (regenerate printed its refusal): not current.
    current = not refused_link(project, project / DEFAULT_OUTPUT) and cmd_digest(ns) == 0
    failed = (_VALIDATE_FAILED if not valid
              else _REFUSED_STEP if refused or generated_refused else None)
    return failed, valid and current and not generated_refused


_DIGEST_STEP = ("Run specy-road digest (and specy-road export if roadmap.md is tracked), then"
                " commit"
                " them. Not specy-road sync: it also fast-forwards the integration branch.")


def _tracked_work_notice(checkout: Path, project: Path, real: Path) -> str | None:
    """One notice for tracked files under ``work/`` besides the scaffold (top-level README.md, .gitkeep and the bundled template names)."""
    prefix = _prefix(checkout, project)
    work = f"{prefix}work"
    if managed_work_rule(checkout, prefix) is None:
        return None
    root = git_root(real)
    raw = b"" if root is None else git_bytes(
        ["-c", "core.quotepath=false", "ls-files", "-z", "--", work], root)
    scaffold = bundled_work_template_names() | {"README.md", ".gitkeep"}
    names = [os.fsdecode(p).removeprefix(f"{work}/") for p in raw.split(b"\0") if p]
    counted = [name for name in names if name not in scaffold]
    n = len(counted)
    if configured_summary(project) == "commit":
        active = sum("/" not in name and Path(name).match("implementation-summary-*.md")
                     for name in counted)
        archives = [f"work/{name}" for name in counted if name.startswith("done/")]
        n -= active + len(archives) - len(ignored_paths(project, archives))
    if not n:
        return None
    noun = "file" if n == 1 else "files"
    return f"{work}/: {n} tracked {noun}; new files there will not show in git status"


def _present(checkout: Path, rels: set[str]) -> set[str]:
    return {rel for rel in rels if (checkout / rel).exists() or (checkout / rel).is_symlink()}


def _recorded_paths(checkout: Path) -> set[str]:
    """Paths the manifest says a pack owns, which a refresh rewrites even when git ignores them."""
    try:
        data = json.loads((checkout / ".specyrd" / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return set()
    agents = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(agents, dict):
        return set()
    return {p for paths in agents.values() if isinstance(paths, list)
            for p in paths if isinstance(p, str)}


def _skill_paths() -> set[str]:
    """Stub, skill and skill-link paths a refresh stats, whether or not this checkout has them."""
    paths = {skill_rel(name).as_posix() for name in COMMAND_FILES}
    for agent in LINK_DEST:
        paths.update(link.as_posix() for name in COMMAND_FILES if (link := link_rel(agent, name)))
    for mirror_dir in MIRROR_DIRS:
        for name in COMMAND_FILES:
            rel = mirror_dir / name if mirror_dir.name == "commands" else mirror_dir / stem(name)
            paths.add(rel.as_posix())
            if mirror_dir.name != "commands":
                paths.add((rel / "SKILL.md").as_posix())
    return paths


def _mirror_extras(project: Path, checkout: Path) -> set[str]:
    """Paths copied even when git ignores them: what the refreshes read, and a generated file the
    preview compares."""
    prefix = prefix_within(checkout, project)

    def under(rel: str) -> str:
        return f"{prefix}{rel}"

    rels = {
        AGENT_GUIDE, GITIGNORE, CURSOR_INDEXING_IGNORE,
        ".specyrd/manifest.json", ".specyrd/README.md",
        under("roadmap/orchestration.yaml"), under(GIT_WORKFLOW_REL.as_posix()),
        under("constraints/file-limits.yaml"),
        *(under(name) for name in AGENTS_FILES),
        *(under(name) for name in GENERATED_COMMITTED),
    }
    rels.update(under(rel) for rel in load_order_paths(render_rules().splitlines())
                if rel.startswith("docs/"))
    if bundled_schemas_dir().is_dir():
        rels.update(under(f"{SCHEMAS_DIRNAME}/{src.name}")
                    for src in bundled_schemas_dir().glob("*.json"))
    if bundled_profiles_dir().is_dir():
        rels.update(under(f"{PROFILES_REL.as_posix()}/"
                          f"{src.relative_to(bundled_profiles_dir()).as_posix()}")
                    for src in bundled_profiles_dir().rglob("*") if src.is_file())
    return _present(checkout, rels | _recorded_paths(checkout) | _skill_paths())


def _plan(project: Path, checkout: Path, *, preview: bool, prune: bool, verbose: bool,
          defer_ignore: bool = False,
          mirror: Mirror | None = None, git_env: dict[str, str] | None = None):
    real = project.resolve()

    def refresh(sandbox_project: Path, sandbox_checkout: Path) -> dict[str, str]:
        return _refresh(
            sandbox_project,
            sandbox_checkout,
            preview=preview,
            prune=prune,
            verbose=verbose,
            existence_project=real,
        )

    return make_plan(checkout, project, refresh, defer_ignore=defer_ignore, mirror=mirror,
                     git_env=git_env,
                     extra=None if mirror is not None else _mirror_extras(project, checkout))


def _gitignore_write(entry: Entry) -> bool:
    """Whether ``entry`` replaces the checkout's top-level ``.gitignore``."""
    return entry.action == "write" and entry.path == GITIGNORE


def _writes_gitignore(plan: Plan) -> bool:
    """Whether the plan replaces the checkout's top-level ``.gitignore``."""
    return any(_gitignore_write(e) for e in plan.entries)


def _aside(plan: Plan, *, gitignore: bool) -> Plan:
    """The plan's top-level ``.gitignore`` write, or every other entry.

    The ignore note brackets only that write. A removal, including one ``--prune`` makes,
    is one of the other entries and is applied outside the note.
    """
    chosen = [e for e in plan.entries if _gitignore_write(e) is gitignore]
    return Plan(plan.checkout, plan.skip, chosen, plan.states)


@contextlib.contextmanager
def _checkout_ignore_note(checkout: Path, project: Path, plan: Plan):
    """Print the ignore note from the checkout when ``plan`` writes the top-level ``.gitignore``.

    Observed immediately before that write and read immediately after. ``plan`` holds only that
    write: another change inside this window is a file that disappeared for some other reason,
    and the note would call it hidden by the new rule.
    """
    before = attempt(lambda: observe(checkout)) if _writes_gitignore(plan) else None
    try:
        yield
    finally:
        if before is not None:
            prefix = prefix_within(checkout, project)
            found = (before if isinstance(before, str)
                     else attempt(lambda: observed(checkout, before, prefix)))
            print_matches(found, estimated=False, prefix=prefix,
                          keep_logs=track_worker_logs(project) != "off")


def _report_kept(kept: list[str]) -> None:
    """Name each directory the plan removes that :func:`apply_plan` left because it holds a file."""
    for rel in kept:
        print(f"notice: kept {rel}/: it still holds files of your own (ignored by git, so the"
              " upgrade did not see them); move them and run specy-road upgrade --prune again to"
              " remove it")


def _apply(project: Path, checkout: Path, *, prune: bool, verbose: bool) -> bool:
    """Make the plan, write it into the checkout, then check its writes against the line caps.

    Returns whether the plan has an ``error`` entry (applied as nothing, the rest applied).
    The plan's mirror has an empty index, so the ignore note is taken here. Every change but
    the top-level ``.gitignore`` write is applied first; the note brackets only that write.
    A directory the plan removes that still holds a file the mirror left out (an ignored one)
    is left and named.
    """
    before = _capped_lines(project, checkout)
    plan = _plan(project, checkout, preview=False, prune=prune, verbose=verbose,
                 defer_ignore=True)
    stale = conflicts(plan)
    if stale:
        raise ValueError(f"{', '.join(stale)} changed while the upgrade ran; nothing was written,"
                         " run it again")
    check_changes(plan)
    other, ignore = _aside(plan, gitignore=False), _aside(plan, gitignore=True)
    _report_kept(apply_plan(other))
    candidates = _repair_candidates(project, checkout) if _writes_gitignore(ignore) else []
    with _checkout_ignore_note(checkout, project, ignore):
        apply_plan(ignore)
    if msg := _repair_notice(project, checkout, candidates, "Updated",
                             existence_root=project, verbose=verbose):
        print(msg)
    copy_missing_work_templates(project)
    _report_line_caps(before, _capped_lines(project, checkout))
    return any(e.action == "error" for e in plan.entries)


def _commit_copy(copy: Mirror) -> None:
    """One commit of the copy, for validate reads git (tracked files for touch zones, ignore rules).

    A file the mirror could not read stays out of it, or ``git add`` would exit
    non-zero on a checkout the real run handles. ``--allow-empty``: a copy git
    ignores whole has nothing to commit, and that is no failure.
    """
    if not (copy.repo / ".git").is_dir():
        raise GitFailed("git init failed in the temporary copy (no .git was created)")
    hooks = ["-c", f"core.hooksPath={copy.hooks}"]
    skipped = [f":(exclude,literal){p.relative_to(copy.repo).as_posix()}"
               for p in copy.unreadable if p.is_relative_to(copy.repo)]
    checked(git_subprocess.run([*hooks, "add", "-A", "--ignore-errors", "--", ".", *skipped],
                               copy.repo), "add")
    checked(git_subprocess.run(
        [*hooks, "-c", "user.name=specy-road", "-c", "user.email=upgrade@specy-road.invalid",
         "-c", "commit.gpgsign=false", "commit", "-q", "--no-verify", "--allow-empty",
         "-m", "upgrade preview"],
        copy.repo), "commit")


def _dry_run(project: Path, checkout: Path, *, prune: bool, verbose: bool) -> int:
    """Make the same plan, write it into a temporary copy of the checkout, and validate the copy.

    The checkout is copied once. The copy that is validated is that mirror reused, not a second
    walk.
    """
    with (tempfile.TemporaryDirectory(prefix="specy-road-upgrade-") as tmp,
          scratch_environ(Path(tmp)) as caller_env):
        root = Path(tmp)
        mirror = Mirror(checkout, root / "plan", project / "work").build(
            git_env=caller_env, extra=_mirror_extras(project, checkout))
        if not (mirror.repo / ".git").is_dir():
            raise GitFailed("git init failed in the temporary copy (no .git was created)")
        staging = root / "staging"
        snapshot_outside(mirror.outside, staging)
        plan = _plan(project, checkout, preview=True, prune=prune, verbose=verbose,
                     mirror=mirror)
        _section("applying the refreshes to a temporary copy, then validating it")
        copy = Mirror(checkout, root / "copy", project / "work").reuse(staging, mirror)
        _commit_copy(copy)
        copy_project = copy.to_sandbox(project.resolve())
        before = _capped_lines(copy_project, copy.repo)
        apply_plan(plan, copy.to_sandbox)
        copy_missing_work_templates(copy_project, existence_root=project)
        _report_line_caps(before, _capped_lines(copy_project, copy.repo))
        failed, _digest_ok = _check(copy_project, project, "would write",
                                    any(e.action == "error" for e in plan.entries), caller_env,
                                    lambda: use_live_history(copy.repo, project, caller_env),
                                    shown=prefix_within(checkout, project))
    changed = plan.changed_since()
    if changed:
        print(f"error: dry run modified {', '.join(changed)} in {checkout}; this is a bug in"
              " specy-road upgrade,"
              " please report it", file=sys.stderr)
        return 2
    print("\n(dry-run; no files written in the checkout. The exit code is 1 when validate fails on"
          " the copy"
          " or a write is refused.)")
    return 0 if failed is None else 1


def _other_worktrees(checkout: Path) -> list[tuple[str, str]]:
    """``(path, branch)`` of every git worktree but this one whose directory exists (as ``doctor``
    parses the porcelain list); a prunable entry or a missing directory is not a checkout."""
    here = (git_root(checkout) or checkout).resolve()
    found: list[tuple[str, str]] = []
    for chunk in (git_text(["worktree", "list", "--porcelain"], checkout) or "").split("\n\n"):
        wt = dict(line.partition(" ")[::2] for line in chunk.splitlines())
        if "worktree" not in wt or "bare" in wt or Path(wt["worktree"]).resolve() == here:
            continue
        if "prunable" in wt or not Path(wt["worktree"]).is_dir():
            continue
        branch = (wt.get("branch", "").removeprefix("refs/heads/")
                  or f"detached at {wt.get('HEAD', '')[:12]}")
        found.append((wt["worktree"], branch))
    return found


def _print_other_worktrees(checkout: Path, project: Path) -> None:
    """Name each other worktree; one on a claimed leaf's branch gets the upgrade when it merges."""
    others = _other_worktrees(checkout)
    if not others:
        return
    claimed = {row.get("branch") for row in (read_claims(project) or {}).values()}
    _section("other worktrees")
    for path, branch in others:
        if branch in claimed:
            print(f"{path} ({branch}): claimed leaf worktree; it takes the upgrade through its"
                  " merge; do not run upgrade there")
            continue
        print(f"{path} ({branch}): not upgraded; it still has the old managed files while sharing"
              " this install."
              f" Run there: cd {shlex.quote(path)} && specy-road upgrade")


def run_upgrade(
    repo_root: Path | None, *, dry_run: bool = False, prune: bool = False, verbose: bool = False,
) -> int:
    """The upgrade's exit code; a git call it depends on failing prints why and is 2."""
    try:
        with scratch_environ(None):
            return _upgrade(repo_root, dry_run=dry_run, prune=prune, verbose=verbose)
    except GitFailed as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


def _upgrade(repo_root: Path | None, *, dry_run: bool, prune: bool, verbose: bool) -> int:
    project = project_root(repo_root)
    checkout = _resolve_root(repo_root)
    if dry_run:
        print(f"previewing what specy-road {__version__} would write: {project}")
    else:
        print(f"specy-road {__version__} upgrade: {project}")
    print_install_report()
    try:
        if dry_run:
            return _dry_run(project, checkout, prune=prune, verbose=verbose)
        refused = _apply(project, checkout, prune=prune, verbose=verbose)
    except SafeWriteError as e:   # refused before the first write: nothing was applied
        print(f"error: {e}", file=sys.stderr)
        return 1
    failed, digest_ok = _check(project, project, "wrote", refused, scratch_git_env(),
                               shown=prefix_within(checkout, project))
    _section("next")
    steps = [failed, CHECKLIST[0], None if digest_ok else _DIGEST_STEP, *CHECKLIST[1:]]
    for step in filter(None, steps):
        print(f"- {step}")
    _print_other_worktrees(checkout, project)
    return 0 if failed is None else 1


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road upgrade`` parser."""
    p = argparse.ArgumentParser(
        prog="specy-road upgrade",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_repo_root_arg(p)
    p.add_argument("--dry-run", action="store_true",
                   help="Show what the refreshes would write and validate a temporary copy "
                   "with them applied; change nothing in the checkout.")
    p.add_argument(
        "--prune",
        action="store_true",
        help="Also delete stubs this version no longer installs "
        "(e.g. pre-0.3.0 .cursor/commands/specyrd-*.md) "
        "and .cursor/.codex copies of the skills in .agents/skills.",
    )
    p.add_argument("--verbose", action="store_true",
                   help="Also list every implementation-summary path the `.gitignore` restore "
                   "notice counts.")
    p.add_argument("--only", dest="component", choices=tuple(c for c in COMPONENT_OPTIONS if c),
                   help="Run this one refresh on its own, in the checkout (no validate, no "
                   "report).")
    p.add_argument("--diff", action="store_true",
                   help="With --only stubs: print a unified diff of every stub, skill and managed "
                   "block that would change; implies --dry-run.")
    add_profile_options(p, only_flag="--profile")
    return p


#: The options each ``--only`` component reads, by destination; ``None`` is the whole upgrade.
COMPONENT_OPTIONS: dict[str | None, frozenset[str]] = {
    None: frozenset({"prune", "verbose"}),
    "stubs": frozenset({"prune", "diff"}),
    "schemas": frozenset(),
    "profiles": frozenset({"force", "only", "profiles", "check", "render", "capture",
                           "from_dir", "accept"}),
}
_FLAGS = {"prune": "--prune", "verbose": "--verbose", "diff": "--diff", "force": "--force", "only": "--profile",
          "profiles": "--profiles", "check": "--check", "render": "--render",
          "capture": "--capture", "from_dir": "--from", "accept": "--accept"}


def _refuse_other_components_options(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """``p.error`` (exit 2) for an option given that the chosen component does not read."""
    where = f"--only {args.component}" if args.component else "the whole upgrade"
    for dest, flag in _FLAGS.items():
        if dest in COMPONENT_OPTIONS[args.component] or getattr(args, dest) == p.get_default(dest):
            continue
        owners = " or ".join(f"--only {c}" for c, opts in COMPONENT_OPTIONS.items()
                             if c and dest in opts)
        p.error(f"{flag} does not apply to {where}; it needs "
                f"{owners or 'the whole upgrade (no --only)'}")


def _run_component(p: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """``upgrade --only <component>``: the refresh step the old ``refresh-<component>`` ran."""
    if args.component == "stubs":
        refresh_stubs_cli.run(args)
    elif args.component == "schemas":
        refresh_schemas_cli.run(args)
    else:
        refresh_profiles_cli.check_args(p, args, only_flag="--profile")
        refresh_profiles_cli.run(args)


def main(argv: list[str] | None = None) -> None:
    p = build_parser()
    args = p.parse_args(argv if argv is not None else sys.argv[1:])
    _refuse_other_components_options(p, args)
    if args.component:
        _run_component(p, args)
        return
    try:
        with safe_write.exit_on_refusal():   # a refusal, or a symlink loop met before the rule
            code = run_upgrade(args.repo_root, dry_run=args.dry_run, prune=args.prune,
                               verbose=args.verbose)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    raise SystemExit(code)


if __name__ == "__main__":
    main()
