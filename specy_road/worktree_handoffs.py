"""Recover leaf-local review files outside the coordinating checkout's gate-read paths."""

from __future__ import annotations

from itertools import count
from pathlib import Path

from specy_road import safe_write
from specy_road.review_files import REVIEWS_REL, check_handoff_read, reviews_root
from specy_road.review_lock import ReviewRunBusy, review_run_lock
from specy_road.roadmap_load import load_roadmap
from specy_road.runtime_paths import project_prefix


def _local_files(directory: Path):
    """Enumerate even ignored files. Never descend through a link or skip a read error."""
    for entry in sorted(directory.iterdir()):
        if not entry.is_symlink() and entry.is_dir():
            yield from _local_files(entry)
        else:
            yield entry


def discover_handoffs(root: Path, tree: Path) -> dict[str, Path]:
    """Map each worktree-relative source to its preferred recovery path."""
    reviews = tree / project_prefix(root) / REVIEWS_REL
    if not reviews.is_dir():
        return {}
    safe_write.check(tree, reviews, safe_write.DIRECTORY)
    dest = reviews_root(root)
    ids = {node["id"] for node in load_roadmap(dest.parent.parent)["nodes"]}
    result = {}
    for directory in sorted(reviews.iterdir()):
        if directory.name in ids and directory.is_dir():
            safe_write.check(tree, directory, safe_write.DIRECTORY)
            recovery = dest / directory.name / "recovered" / tree.name
            for source in _local_files(directory):
                result[source.relative_to(tree).as_posix()] = recovery / source.relative_to(directory)
    return result


def _save_copy(root: Path, source: Path, preferred: Path) -> None:
    """Reuse an identical copy or save at the first available numbered sibling."""
    check_handoff_read(source)
    safe_write.mkdirs(root, preferred.parent)
    for number in count():
        target = preferred if not number else preferred.with_name(f"{preferred.name}.{number}")
        safe_write.check(root, target)
        if not target.exists():
            safe_write.copy(root, source, target)
            return
        if target.read_bytes() == source.read_bytes():
            return


def preserve_handoffs(root: Path, tree: Path, files: dict[str, Path]) -> str | None:
    """Save before removal, serializing collision checks with other writers for the same node."""
    reviews = reviews_root(root)
    for name, target in files.items():
        node = reviews / target.relative_to(reviews).parts[0]
        try:
            with review_run_lock(node):
                safe_write.check(tree, tree / name)
                _save_copy(reviews.parent.parent, tree / name, target)
        except (OSError, ReviewRunBusy) as exc:
            return f"cannot preserve {tree / name} for {node.name} at {target}: {exc}"
    return None
