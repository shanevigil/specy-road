"""Scaffold specy-road kit directories into a target repository root."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from specy_road import __version__, safe_write
from specy_road.agents_md_block import apply_agents_files
from specy_road.generated_files import GENERATED_COMMITTED, regenerate_generated_files
from specy_road.git_subprocess import git_root
from specy_road.harness_instruction_files import AGENTS_MD
from specy_road.managed_block import CREATED, UNCHANGED, UPDATED, raise_rule_refusal
from specy_road.orchestration.model_profiles import PROFILES_REL, load_profile
from specy_road.runtime_paths import (
    prefix_within,
    project_root,
    project_template_root,
)


_GITIGNORE = Path(".gitignore")
_MANIFEST = Path(".specyrd") / "manifest.json"
_PROFILES_ALWAYS = frozenset({"README.md", "harness-facts.yaml"})


@dataclass(frozen=True)
class InitProfilesSelection:
    mode: str  # all | none | subset
    tokens: frozenset[str] = frozenset()
    profile_rels: frozenset[str] = frozenset()


def bundled_profiles_template_dir() -> Path:
    return project_template_root() / PROFILES_REL


def index_bundled_profile_names(
    src_dir: Path,
) -> tuple[frozenset[str], frozenset[str], dict[str, tuple[str, ...]]]:
    """Family directory names, file stems and front-matter ``api_id`` values, and token → rels.

    A token matches the same names ``Profile.api_id`` / ``Profile.for_id`` use (front-matter
    ``api_id``, else the file stem) plus the file stem itself. One ``api_id`` can name several files.
    """
    families: set[str] = set()
    rels_by_token: dict[str, list[str]] = {}

    def add(token: str, rel: str) -> None:
        bucket = rels_by_token.setdefault(token, [])
        if rel not in bucket:
            bucket.append(rel)

    for src in sorted(p for p in src_dir.rglob("*.md") if p.name != "README.md"):
        rel_in = src.relative_to(src_dir).as_posix()
        parts = Path(rel_in).parts
        if len(parts) < 2:
            continue
        families.add(parts[0])
        add(parts[0], rel_in)
        add(Path(rel_in).stem, rel_in)
        add(load_profile(src).api_id, rel_in)
    family_set = frozenset(families)
    return (
        family_set,
        frozenset(k for k in rels_by_token if k not in family_set),
        {k: tuple(v) for k, v in rels_by_token.items()},
    )


def parse_init_profiles_spec(spec: str) -> InitProfilesSelection:
    raw = spec.strip()
    lower = raw.lower()
    if lower == "all":
        return InitProfilesSelection("all")
    if lower == "none":
        return InitProfilesSelection("none")
    tokens = frozenset(t.strip() for t in raw.split(",") if t.strip())
    if not tokens:
        raise ValueError(
            "--profiles needs all, none, or a comma-separated list of family directory names "
            "(for example anthropic-claude), file stems, or front-matter api_id values"
        )
    return InitProfilesSelection("subset", tokens)


def validate_init_profiles_selection(
    selection: InitProfilesSelection, src_dir: Path
) -> InitProfilesSelection:
    if selection.mode != "subset":
        return selection
    families, names, rels_by_token = index_bundled_profile_names(src_dir)
    unknown = selection.tokens - families - names
    if unknown:
        raise ValueError(f"unknown profile name(s): {', '.join(sorted(unknown))}")
    rels = frozenset(r for t in selection.tokens for r in rels_by_token[t])
    return InitProfilesSelection(selection.mode, selection.tokens, rels)


def include_template_profiles_file(rel: Path, selection: InitProfilesSelection) -> bool:
    """Whether ``init project`` should copy ``rel`` when it lives under ``model-profiles/``."""
    if not rel.parts or rel.parts[0] != PROFILES_REL.as_posix():
        return True
    rel_in = Path(*rel.parts[1:])
    rel_posix = rel_in.as_posix()
    if rel_posix in _PROFILES_ALWAYS or rel_in.name in _PROFILES_ALWAYS:
        return True
    if selection.mode == "all":
        return True
    if selection.mode == "none":
        return False
    return rel_in.as_posix() in selection.profile_rels


def _record_layout(top: Path, prefix: str, written: list[str], *, dry_run: bool) -> None:
    """Note in ``.specyrd/manifest.json`` where the project tree was put.

    ``init project sr`` has always scaffolded into a subfolder, but nothing
    remembered that it had, so every later command had to re-guess. Recording
    it is what makes the nested layout deterministic instead of discovered —
    a repository can hold two roadmaps, and a scan picks one of them silently.

    Appends ``.specyrd/manifest.json (<outcome>)`` to ``written`` when the file
    would change, comparing the bytes ``_save_manifest`` writes, so a dry run
    names it exactly when the real run would write it.
    """
    from specy_road.specyrd_init import _load_manifest, _save_manifest

    manifest = _load_manifest(top)
    manifest["project_root"] = prefix.rstrip("/") or "."
    manifest["specyrd_version"] = __version__
    path = top / _MANIFEST
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    if old == json.dumps(manifest, indent=2) + "\n":
        return
    if not dry_run:
        _save_manifest(top, manifest)
    written.append(f"{_MANIFEST.as_posix()} ({CREATED if old is None else UPDATED})")


def _apply_agents_md(dst: Path, prefix: str, written: list[str], *, dry_run: bool) -> None:
    """AGENTS.md gets a managed stub, not a template file: an existing file gets
    the section inserted, with or without --force. The rules it points at and
    the team addendum go under ``.specyrd/`` (see ``agents_md_block``).

    A missing file gets its H1 before the block is applied, which makes the
    block itself report ``updated``; it is reported as created, as the dry run
    reports it.
    """
    new = not (dst / AGENTS_MD).exists()
    for rel, outcome in apply_agents_files(dst, dry_run=dry_run).items():
        if rel == AGENTS_MD and new and outcome == UPDATED:
            outcome = CREATED
        if outcome != UNCHANGED:
            written.append(f"{prefix}{rel} ({outcome})")


def _copy_templates(
    src: Path,
    dst: Path,
    prefix: str,
    selection: InitProfilesSelection,
    *,
    dry_run: bool,
    force: bool,
) -> tuple[list[str], list[str]]:
    """Copy each template file; return ``(written, skipped)`` as git-root-relative paths.

    Every destination is checked by the safe-write rule before the first copy,
    with or without ``force``: a symlink at it (a dangling one counts as present)
    or on a directory above it raises :class:`~specy_road.safe_write.SafeWriteError`.
    """
    written: list[str] = []
    skipped: list[str] = []
    copies: list[tuple[Path, Path]] = []
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        # .gitignore is written as the git root's managed block (seeded from
        # this template when missing), never copied: see run_init_project.
        if path.is_dir() or rel == _GITIGNORE or not include_template_profiles_file(rel, selection):
            continue
        out = dst / rel
        safe_write.check(dst, out)
        if os.path.lexists(out) and not force:
            skipped.append(f"{prefix}{rel.as_posix()}")
            continue
        copies.append((path, out))
        written.append(f"{prefix}{rel.as_posix()}")
    for path, out in () if dry_run else copies:
        safe_write.copy(dst, path, out)
    return written, skipped


def _write_generated(
    dst: Path, prefix: str, written: list[str], skipped: list[str], *, dry_run: bool, force: bool,
) -> None:
    """Render ``roadmap.md`` and ``roadmap-context.md`` from the scaffold graph, so ``export --check``
    and ``digest --check`` pass on a new project. Rendering writes both, so a file already there
    without ``--force`` (a hand-written ``roadmap.md``) skips both, as a template file is skipped.
    """
    present = [name for name in GENERATED_COMMITTED if os.path.lexists(dst / name)]   # a dangling link counts
    if present and not force:
        skipped.extend(f"{prefix}{name}" for name in present)
        return
    if not dry_run:   # _scaffold checked both by the safe-write rule
        regenerate_generated_files(dst)
    written.extend(f"{prefix}{name}" for name in GENERATED_COMMITTED)


def _profile_selection(profiles: str) -> InitProfilesSelection:
    """Parse and check ``--profiles``; raises ``ValueError`` naming what is wrong."""
    selection = parse_init_profiles_spec(profiles)
    profiles_src = bundled_profiles_template_dir()
    if profiles_src.is_dir():
        selection = validate_init_profiles_selection(selection, profiles_src)
    return selection


def _scaffold(
    src: Path, dst: Path, selection: InitProfilesSelection, *, dry_run: bool, force: bool,
) -> tuple[Path, str, list[str], list[str], bool]:
    """Write every path ``init project`` owns; ``(root, prefix, written, skipped, in_git)``.

    The ignore files, ``.specyrd/manifest.json`` and (with ``force``, which
    rewrites them) the generated files are checked by the safe-write rule, and
    the template destinations by :func:`_copy_templates`, before anything is
    written.
    """
    # The ignore files live at the git root (dst itself outside a repository)
    # and name project paths with the prefix, so a nested project gets no
    # .gitignore of its own. The template's commented header seeds a missing
    # one only when the two roots coincide: its comments name unprefixed paths.
    top = git_root(next(p for p in (dst, *dst.parents) if p.is_dir()))   # dst may not exist yet
    root = top or dst
    prefix = prefix_within(top, dst) if top else ""
    from specy_road.agent_ignores import apply_and_report, check_ignore_files   # writers, on demand

    check_ignore_files(root)
    if top is not None:
        safe_write.check(top, top / _MANIFEST)
    # without force a present generated file is skipped, not written
    safe_write.check_all(dst, (dst / name for name in GENERATED_COMMITTED if force))
    written, skipped = _copy_templates(src, dst, prefix, selection, dry_run=dry_run, force=force)
    _apply_agents_md(dst, prefix, written, dry_run=dry_run)
    seed = "" if prefix else (src / _GITIGNORE).read_text(encoding="utf-8")
    settings = src if dry_run and f"{prefix}roadmap/git-workflow.yaml" in written else dst
    apply_and_report(root, prefix, written, dry_run=dry_run, gitignore_seed=seed,
                     settings_root=settings)
    raise_rule_refusal(written)   # an ignore file linked after the preflight, refused right before replace
    if top is not None:
        _record_layout(top, prefix, written, dry_run=dry_run)
    _write_generated(dst, prefix, written, skipped, dry_run=dry_run, force=force)
    return root, prefix, written, skipped, top is not None


def _print_next_steps(root: Path, prefix: str, *, in_git: bool) -> None:
    """Closing lines of a real run: set the branch, commit, then validate."""
    steps = [
        f"Set integration_branch and remote in {prefix}roadmap/git-workflow.yaml",
        'git add -A && git commit -m "specy-road init"',
        "specy-road validate",
    ]
    if not in_git:
        steps.insert(0, "git init")
    print(f"Next steps (run from {root}):")
    for number, step in enumerate(steps, start=1):
        print(f"  {number}. {step}")


def run_init_project(
    target: Path | None,
    *,
    dry_run: bool = False,
    force: bool = False,
    profiles: str = "all",
) -> int:
    """Copy bundled templates/project into target. Return exit code.

    Every path the run creates or changes is reported once, with the same
    text under ``--dry-run`` as for real: the template files, ``AGENTS.md``,
    both ignore files' managed blocks, ``.specyrd/manifest.json`` and the two
    generated files. Paths are relative to the git root (``sr/roadmap/...`` in
    the nested layout). A successful real run then prints the next steps
    (set the integration branch and remote, commit, validate; ``git init``
    first outside a repository). ``--dry-run`` and a refused run print none.
    """
    dst = project_root(target) if target else project_root()
    src = project_template_root()
    if not src.is_dir():
        print(f"error: missing project template at {src}", file=sys.stderr)
        return 2
    try:
        selection = _profile_selection(profiles)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    marker = dst / "roadmap" / "manifest.json"
    if marker.is_file() and not force:
        msg = (
            f"error: {marker} already exists. To upgrade this repo, run "
            "specy-road upgrade instead. "
            "--force overwrites every scaffold file: roadmap/, planning/, "
            "constitution/, schemas/, model-profiles/ and the rest."
        )
        print(msg, file=sys.stderr)
        return 1

    try:
        root, prefix, written, skipped, in_git = _scaffold(
            src, dst, selection, dry_run=dry_run, force=force,
        )
    except (OSError, RuntimeError) as e:   # a refusal, or a symlink loop met before the rule
        print(f"error: {safe_write.refusal_of(e)}", file=sys.stderr)
        return 1

    verb = "would write" if dry_run else "wrote"
    for entry in written:
        print(f"{verb} {entry}")
    for entry in skipped:
        print(f"skipped (exists): {entry}")
    if dry_run:
        print(f"dry-run: {len(written)} path(s) would be written or changed under {root}")
        if skipped:
            print(f"dry-run: would skip {len(skipped)} existing (no --force)")
        return 0
    print(f"Initialized specy-road layout under {dst}")
    if prefix:
        print(f"Recorded project_root={prefix.rstrip('/')} in .specyrd/manifest.json")
    _print_next_steps(root, prefix, in_git=in_git)
    return 0
