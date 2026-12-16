#!/usr/bin/env python3
"""Refresh the specyrd-managed IDE stubs in a consumer repo from this version.

``specyrd init`` copies the command stubs once and then skips anything that
already exists, so after ``pip install -U specy-road`` a repo keeps stubs pinned
to whatever version scaffolded them, and never sees the ones that shipped since.
There was no command for this. ``specy-road update`` fast-forwards a git *clone*
of the toolkit and says so; ``refresh-schemas`` covers ``schemas/`` and nothing
else. That left ``init --force`` as the only apparent route, which is how a
consumer's hand-authored ``CLAUDE.md`` came to be destroyed.

This is the missing middle, and it is the same shape as ``refresh-schemas``: it
rewrites exactly the paths ``.specyrd/manifest.json`` records as managed, adds
stubs this version ships that the manifest predates, re-applies the managed
blocks in the consumer-owned files, and touches nothing else. Idempotent, so it
is safe to run on every upgrade.

Orphans are **reported, not deleted**, unless ``--prune`` asks for it. Re-running
``init`` with a narrower ``--role`` replaces the manifest's path list wholesale,
leaving stubs on disk that dropped out of it; those are the consumer's to remove,
and quietly deleting a file we no longer claim to manage is the mistake this
command exists to undo. ``--prune`` deletes exactly the orphans listed, which are
paths the manifest recorded as the kit's: in practice, the pre-0.3.0
``*/commands/`` stubs that every upgrading repo otherwise removes by hand.

Every write follows the safe-write rule from the repository root, with one
exception: an agent skills directory may be a symlink to the other, with the
exact text ``../.agents/skills`` (at ``.claude/skills``) or ``../.claude/skills``
(at ``.agents/skills``) (``specyrd_skills.skill_path``). A stub, skill file, skill link or ignore file
refused for a link prints ``error: <why>`` and the command exits 1; the rest
is still written. ``AGENTS.md`` or ``CLAUDE.md`` linked out of the repository
stays a ``refused`` report line.
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import sys
import tempfile
from pathlib import Path

from specy_road import __version__, safe_write
from specy_road.agent_guide_block import (
    AGENT_GUIDE, CLAUDE_MD_NONE, apply_agent_guide_block, claude_md_block_mode,
)
from specy_road.agents_md_block import (
    AGENTS_FILES, agents_block_mode, apply_agents_and_report, apply_agents_files, print_migration,
)
from specy_road.agent_ignores import (
    CURSOR_INDEXING_IGNORE, GITIGNORE, apply_agent_ignores, apply_and_report,
)
from specy_road.git_subprocess import git_root
from specy_road.runtime_paths import (
    add_repo_root_arg,
    prefix_within,
    project_root,
    recorded_project_root,
)
from specy_road.written_entry import Written
from specy_road.managed_block import CREATED, UNCHANGED, UPDATED, rule_refusal
from specy_road.specyrd_skills import (
    SKIPPED, ensure_link, is_link_path, mirrored_copies, render_skill, skill_path, skill_rel,
)
from specy_road.specyrd_init import (
    AGENT_REL_DEST,
    COMMAND_FILES,
    ROLE_COMMAND_FILES,
    _load_manifest,
    _read_dot_specyrd_readme,
    _read_template,
    _save_manifest,
    managed_paths,
    record_running_version,
)

from specy_road.refresh_stubs_staleness import MANIFEST_REL, stubs_are_stale, warn_if_stubs_stale

README_REL = ".specyrd/README.md"
NEXT_STEP = "Next: specy-road validate (specy-road upgrade runs the whole sequence)."


def _stub_set(role: str | None) -> tuple[str, ...]:
    """The stubs this version installs for ``role`` (``both``/unknown = all)."""
    if role in ROLE_COMMAND_FILES:
        return ROLE_COMMAND_FILES[role]
    return COMMAND_FILES


def _dest_dir(agent: str, recorded: list[str]) -> Path | None:
    """Where this pack's stubs live, from the manifest for a ``generic`` pack."""
    known = AGENT_REL_DEST.get(agent)
    if known is not None:
        return known
    for rel in recorded:
        if rel != README_REL and rel.endswith(".md"):
            return Path(rel).parent
    return None


def _content_for(rel: str) -> str | None:
    if rel == README_REL:
        return _read_dot_specyrd_readme()
    path = Path(rel)
    if path.name == "SKILL.md" and f"{path.parent.name}.md" in COMMAND_FILES:
        return render_skill(f"{path.parent.name}.md")
    if path.name in COMMAND_FILES:
        return _read_template(path.name)
    return None


def _write_if_changed(
    repo_root: Path, rel: str, *, dry_run: bool, written: list[str], agent: str = "generic",
    owned: bool = True,
) -> bool:
    """Rewrite one managed path. Returns whether the path is the pack's after this call.

    A path the manifest never owned that already exists on disk is the
    consumer's: it is left alone and reported, not adopted. Every path follows
    the skills-link rule (:func:`~specy_road.specyrd_skills.skill_path`); a
    refused one is reported ``refused: <why>`` and is not the pack's.
    """
    if is_link_path(rel):
        outcome = ensure_link(repo_root, agent, f"{Path(rel).name}.md", dry_run=dry_run,
                              repair=owned, owned=owned)
        if outcome == SKIPPED or rule_refusal(outcome):
            written.append(Written(rel, outcome))
            return False
        if outcome != UNCHANGED:
            written.append(Written(rel, outcome))
        return True
    content = _content_for(rel)
    if content is None:
        return True
    try:
        dest = skill_path(repo_root, rel)
    except safe_write.SafeWriteError as e:
        written.append(Written(rel, f"refused: {e}"))
        return False
    if not owned and dest.exists():
        written.append(Written(rel, "skipped (not ours)"))
        return False
    if dest.is_file() and dest.read_text(encoding="utf-8") == content:
        return True
    if not dry_run:
        safe_write.write(repo_root, dest, content)
    written.append(Written(rel))
    return True


def _refresh_pack(
    repo_root: Path, agent: str, current: list[str], all_recorded: set[str], *, dry_run: bool,
    written: list[str],
) -> list[str]:
    """Rewrite one pack's managed paths; return the ones that are the kit's afterwards.

    A link is only ever made to a canonical skill the kit owns: when the
    canonical ``SKILL.md`` is skipped as someone else's, its link is skipped
    too, rather than exposing (and recording) content the kit declined to own.
    """
    ours: list[str] = []
    declined: set[str] = set()
    for rel in current:
        if is_link_path(rel) and str(skill_rel(f"{Path(rel).name}.md")) in declined:
            written.append(Written(rel, SKIPPED))
            continue
        owned = rel in all_recorded or rel.startswith(".specyrd/")
        if _write_if_changed(repo_root, rel, dry_run=dry_run, written=written, agent=agent,
                             owned=owned):
            ours.append(rel)
        else:
            declined.add(rel)
    return ours


def _orphans(recorded: list[str], current: list[str], repo_root: Path) -> list[str]:
    """Stubs still on disk that this version no longer installs for the pack."""
    wanted = set(current)
    return sorted(
        rel
        for rel in recorded
        if rel not in wanted and _on_disk(repo_root / rel)
    )


def _on_disk(path: Path) -> bool:
    """A file, a directory, or a symlink — dangling included: a skill link whose target went is
    still an orphan."""
    return path.is_file() or path.is_dir() or path.is_symlink()


def _prune(repo_root: Path, orphans: list[str]) -> None:
    """Delete the orphans, then any directory they leave empty (never ``repo_root``).

    By the safe-write rule: an orphan under a symlinked directory is refused
    (``SafeWriteError``) before anything is deleted, an orphan that is itself a
    symlink is removed as an entry, and the empty-parent cleanup stops at a
    linked directory without listing it.
    """
    for rel in orphans:
        safe_write.check(repo_root, repo_root / rel, None)
    for rel in orphans:
        path = safe_write.check(repo_root, repo_root / rel, None)
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            safe_write.remove(repo_root, path)
        safe_write.prune_empty(repo_root, path.parent)


def _prefix(repo_root: Path, project: Path | None) -> str:
    """The project root's path within the checkout (``"sr/"`` or ``""``)."""
    return prefix_within(repo_root, recorded_project_root(repo_root) or project or repo_root)


def _claude_md_block(repo_root: Path, manifest: dict) -> str:
    """``claude_md_block`` from the git root's manifest, using the dict already loaded for that root.

    ``agents_block`` is read from that same file. When ``repo_root`` is not the git root, the
    loader already used here reads the git root's manifest instead of a second parser. The dict
    is passed whole, so a JSON null stays distinct from a missing key.
    """
    root = git_root(repo_root)
    data = manifest if root is None or root == repo_root.resolve() else _load_manifest(root)
    return claude_md_block_mode(data)


def _apply_guide(
    repo_root: Path, prefix: str, written: list[str], *, mode: str, dry_run: bool,
) -> None:
    """Insert or rewrite an existing ``CLAUDE.md`` block. ``none`` leaves the file untouched.

    The file is never created here; only ``specyrd init --ai claude-code`` creates it.
    ``none`` also leaves a block that is already there.
    """
    if mode == CLAUDE_MD_NONE or not (repo_root / AGENT_GUIDE).is_file():
        return
    outcome = apply_agent_guide_block(repo_root, prefix, dry_run=dry_run)
    if outcome != UNCHANGED:
        written.append(Written(AGENT_GUIDE, outcome))


def refresh_stubs(
    repo_root: Path, *, dry_run: bool = False, project: Path | None = None, prune: bool = False
) -> tuple[list[str], list[str]]:
    """Rewrite the managed stubs and blocks. Returns ``(written, orphans)``.

    The stub pack is optional; the managed blocks are not. A repo that never ran
    ``specyrd init`` still gets its ``AGENTS.md`` and ignore-file blocks, and no
    manifest is created for it. ``project`` is the project root to use when the
    manifest records none. ``prune`` deletes the orphans it returns.
    """
    manifest = _load_manifest(repo_root)
    guide = _claude_md_block(repo_root, manifest)
    agents: dict[str, list[str]] = manifest.get("agents") or {}

    prefix = _prefix(repo_root, project)

    written: list[str] = []
    orphans: list[str] = []
    role = manifest.get("role")

    # Ownership is the kit's, not one pack's: a skill file another recorded
    # pack wrote is ours to refresh and to link.
    all_recorded = {p for paths in agents.values() for p in paths if isinstance(p, str)}
    for agent in sorted(agents):
        recorded = [p for p in agents[agent] if isinstance(p, str)]
        rel_dest = _dest_dir(agent, recorded)
        if rel_dest is None:
            continue
        current = _refresh_pack(repo_root, agent,
                                managed_paths(rel_dest, _stub_set(role), agent=agent),
                                all_recorded, dry_run=dry_run, written=written)
        # what this pack just wrote is the kit's for the packs after it
        all_recorded.update(current)
        orphans.extend(_orphans(recorded, current, repo_root))
        if not dry_run:
            agents[agent] = current

    _apply_guide(repo_root, prefix, written, mode=guide, dry_run=dry_run)
    apply_and_report(repo_root, prefix, written, dry_run=dry_run)
    apply_agents_and_report(repo_root / prefix if prefix else repo_root, written, dry_run=dry_run,
                            prefix=prefix)

    _report_running_version(repo_root, written, dry_run=dry_run)
    if agents and not dry_run:
        manifest["agents"] = agents
        _save_manifest(repo_root, manifest)
    # .cursor/.codex copies of an installed skill load it twice; only verbatim ones are ours to
    # prune.
    orphans = sorted(set(orphans) | set(mirrored_copies(repo_root, COMMAND_FILES, all_recorded)[0]))
    if prune and not dry_run:
        _prune(repo_root, orphans)
    # a dry run writes nothing: each pack sharing a skill reports it
    return list(dict.fromkeys(written)), orphans


def _report_running_version(repo_root: Path, written: list[str], *, dry_run: bool) -> None:
    """Record the running version in an existing manifest (none is created) and report it when it
    recorded another; every other key stays as written (:func:`record_running_version`)."""
    if record_running_version(repo_root, dry_run=dry_run):
        written.append(Written(MANIFEST_REL.as_posix(), UPDATED))


def _resolve_root(explicit: Path | None) -> Path:
    """The **git** root: `.claude/`, `.cursor/` and `.specyrd/` are checkout-level.

    ``--repo-root`` means the *project* root everywhere else in the CLI, and in
    the nested layout that is a subdirectory of the checkout — so accept either
    and resolve upward, rather than reporting an uninitialized repo to someone
    who passed the same path that works for every other command.
    """
    start = (explicit or Path.cwd()).resolve()
    if (start / MANIFEST_REL).is_file():
        return start
    return (git_root(start) or start).resolve()


def _block_previews(repo_root: Path, prefix: str, tmp: Path) -> dict[str, tuple[str, str]]:
    """``{report line: (path, text)}`` for each managed-block file as a refresh would leave it;
    built under ``tmp``."""
    rels = [AGENT_GUIDE, CURSOR_INDEXING_IGNORE, GITIGNORE, *(f"{prefix}{r}" for r in AGENTS_FILES)]
    for rel in (r for r in rels if (repo_root / r).is_file()):
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo_root / rel, tmp / rel)
    (tmp / prefix).mkdir(parents=True, exist_ok=True)
    if _claude_md_block(repo_root, _load_manifest(repo_root)) != CLAUDE_MD_NONE:
        apply_agent_guide_block(tmp, prefix)
    apply_agent_ignores(tmp, prefix, settings_root=repo_root / prefix)
    # the setting is not copied to tmp
    apply_agents_files(tmp / prefix, mode=agents_block_mode(repo_root / prefix))
    return {f"{rel} ({o})": (rel, (tmp / rel).read_text(encoding="utf-8"))
            for rel in rels if (tmp / rel).is_file() for o in (CREATED, UPDATED)}


def _print_diffs(repo_root: Path, written: list[str], prefix: str) -> list[str]:
    """Print a unified diff per file a refresh would write; return the entries with no text to
    diff (links, skips)."""
    rest: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        blocks = _block_previews(repo_root, prefix, Path(tmp))
        for entry in written:
            # matched whole: a path is never parsed out of a line
            rel, new = blocks.get(entry, (None, None))
            if rel is None and isinstance(entry, Written) and not entry.outcome:
                rel, new = entry.path, _content_for(entry.path)
            if rel is None or new is None:
                rest.append(entry)
                continue
            old = ((repo_root / rel).read_text(encoding="utf-8") if (repo_root / rel).is_file()
                   else None)
            sys.stdout.writelines(difflib.unified_diff(
                (old or "").splitlines(keepends=True), new.splitlines(keepends=True),
                fromfile="/dev/null" if old is None else f"a/{rel}", tofile=f"b/{rel}"))
    return rest


# --- What refresh-stubs (and upgrade) print after a refresh ------------------
#
# A stub directory that is a symlink (say ``.agents/skills`` → ``.claude/skills``)
# makes one file reachable under two names; the report names its real path once
# and notes the link, rather than listing the same skills twice.


def old_command_stub(rel: str) -> bool:
    """A pre-0.3.0 harness command stub (not a `generic` pack's own commands dir)."""
    return rel.startswith((".cursor/commands/", ".claude/commands/"))


def _linked_dir(repo_root: Path, rel: Path) -> Path | None:
    """The shallowest directory above ``rel`` that is a symlink, if any."""
    for i in range(1, len(rel.parts)):
        if (repo_root / Path(*rel.parts[:i])).is_symlink():
            return Path(*rel.parts[:i])
    return None


def _refused(repo_root: Path, rel: str) -> bool:
    """Whether the skills-link rule refuses ``rel`` (any final kind)."""
    try:
        skill_path(repo_root, rel, None)
    except safe_write.SafeWriteError:
        return True
    return False


def resolve_linked(written: list[str], repo_root: Path | None) -> list[str]:
    """``written`` with each entry under a symlinked directory named by its real path, once.

    Only a :class:`~specy_road.written_entry.Written` entry is resolved: its path
    and outcome are fields, never parsed back out of the display line, so a path
    containing `` (`` survives whole. Any other string is printed as it is. Two
    entries whose parent directories resolve to the same place are one file: it
    is listed under its real path with ``(<link> → <target>)`` appended. A
    skill-folder entry that *is* the real directory of a listed file is that same
    skill and is dropped, in either direction (``.agents/skills`` →
    ``.claude/skills`` or the reverse): a real run reports it unchanged, so the
    dry run reports the same lines. An entry whose path the skills-link rule
    (:func:`~specy_road.specyrd_skills.skill_path`) refuses is printed as it is,
    never resolved: it wrote nothing, and its path may run through a symlink loop.
    """
    if repo_root is None:
        return list(written)
    root = repo_root.resolve()
    entries = []
    for entry in written:
        if not isinstance(entry, Written) or _refused(repo_root, entry.path):
            entries.append((entry, None, None))
            continue
        link = _linked_dir(repo_root, Path(entry.path))
        entries.append(
            (entry, (repo_root / entry.path).parent.resolve() / Path(entry.path).name, link))
    parents = {real.parent for _, real, _ in entries if real is not None}
    linked_parents = {real.parent for _, real, link in entries if link is not None}
    # A directory entry that is the real folder of a listed file is that file's
    # skill, whichever way the symlink points. A real run never lists it.
    folded = {real for _, real, link in entries
              if real in parents and (link is not None or real in linked_parents)}
    lines: dict[object, list[str]] = {}
    for entry, real, link in entries:
        if real is None:
            lines.setdefault(entry, [entry, ""])
        elif real in folded:
            continue
        elif link is None or not real.is_relative_to(root):
            lines.setdefault(real, [entry, ""])
        else:
            shown = Written(real.relative_to(root).as_posix(), entry.outcome)
            lines.setdefault(real, [shown, ""])[1] = _link_note(repo_root, link)
    return [base + note for base, note in lines.values()]


def _link_note(repo_root: Path, link: Path) -> str:
    """`` (<link> → <target>)``; the target is absolute when it lies outside the repository."""
    root, target = repo_root.resolve(), (repo_root / link).resolve()
    shown = (target.relative_to(root).as_posix() if target.is_relative_to(root)
             else target.as_posix())
    return f" ({link.as_posix()} → {shown})"


def report_orphans(orphans: list[str], *, dry_run: bool, pruned: bool) -> None:
    if pruned:
        verb = "would remove" if dry_run else "removed"
        print("")
        for rel in orphans:
            print(f"{verb} {rel} (no longer installed)")
        return
    print("\nNo longer installed for this role (or a .cursor/.codex copy of a skill), "
          "left on disk for you to remove:")
    for rel in orphans:
        print(f"  {rel}")
    if any(old_command_stub(rel) for rel in orphans):
        print(
            "\nThe */commands/ files are the pre-0.3.0 command stubs. The same commands are now\n"
            "skills under .agents/skills/ (one file read by Grok Build, Codex, and Claude Code), "
            "so\n"
            "delete the old stubs to avoid two /specyrd-… entries:\n  rm "
            + " ".join(rel for rel in orphans if old_command_stub(rel))
        )
    print("Rerun with --prune to delete every path listed above.")


def report(written: list[str], orphans: list[str], *, dry_run: bool, pruned: bool = False,
           footer: bool = True, repo_root: Path | None = None) -> None:
    """Print a refresh's outcome; ``repo_root`` resolves symlinked stub directories (see
    :func:`resolve_linked`)."""
    verb = "would write" if dry_run else "wrote"
    old_stubs = [rel for rel in orphans if old_command_stub(rel)]
    if dry_run and old_stubs:
        skills = len({Path(rel).stem for rel in old_stubs})
        print(f"migration: {len(old_stubs)} command stubs (*/commands/) become {skills} skills "
              "under .agents/skills/")
    for rel in resolve_linked(written, repo_root):
        print(f"{verb} {rel}")
    if orphans:
        report_orphans(orphans, dry_run=dry_run, pruned=pruned)
    if not footer:
        return
    if dry_run:
        print("\n(dry-run; no files written)")
        return
    print(
        "\nStubs and managed blocks only. Your roadmap, planning sheets and "
        "anything outside a managed block were not touched."
        f"\n{NEXT_STEP}"
    )


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road refresh-stubs`` parser."""
    p = argparse.ArgumentParser(prog="specy-road refresh-stubs", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    add_repo_root_arg(p)
    p.add_argument("--dry-run", action="store_true",
                   help="Print what would be written; do not modify files.")
    p.add_argument("--prune", action="store_true",
                   help="Delete stubs the manifest recorded that this version no longer installs "
                   "(e.g. the pre-0.3.0 .cursor/commands/specyrd-*.md) and verbatim .cursor/.codex "
                   "copies of the skills; with --dry-run, list them.")
    p.add_argument("--diff", action="store_true", help="Print a unified diff of every stub, skill "
                   "and managed block that would change; implies --dry-run.")
    return p


def main(argv: list[str] | None = None) -> None:
    run(build_parser().parse_args(argv if argv is not None else sys.argv[1:]))


def run(args: argparse.Namespace) -> None:
    """The stub refresh for parsed ``args`` (``repo_root``, ``dry_run``, ``prune``, ``diff``); also
    ``specy-road upgrade --only stubs``."""
    root = _resolve_root(args.repo_root)
    dry_run = args.dry_run or args.diff
    prefix = _prefix(root, project_root(args.repo_root))
    try:
        with safe_write.exit_on_refusal():
            print_migration(root / prefix, prefix)
            written, orphans = refresh_stubs(root, dry_run=dry_run,
                                             project=project_root(args.repo_root),
                                             prune=args.prune)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from e
    if not _load_manifest(root).get("agents"):
        # The stub pack is optional; the documented upgrade runs this anyway.
        print(
            f"no specyrd stub pack installed ({root}); managed blocks only. "
            "Optional — add one with: specyrd init --ai cursor|claude-code|codex|generic"
        )
    if not written and not orphans:
        print(f"stubs and managed blocks already match specy-road {__version__} ({root})")
        return
    if args.diff:
        written = _print_diffs(root, written, prefix)
    report(written, orphans, dry_run=dry_run, pruned=args.prune, repo_root=root)
    _exit_on_rule_refusals(written)


def _exit_on_rule_refusals(written: list[str]) -> None:
    """``error: <why>`` on stderr for each path the safe-write rule refused, then exit 1 if there
    was one.

    ``REFUSED`` (``AGENTS.md`` or ``CLAUDE.md`` linked out) stays a report line.
    """
    refused = [why for w in written if (why := rule_refusal(getattr(w, "outcome", "")))]
    for why in refused:
        print(f"error: {why}", file=sys.stderr)
    if refused:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
