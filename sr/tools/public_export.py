#!/usr/bin/env python3
"""Build one public release commit from a development commit and print the publish commands.

Checks the source commit out in a detached worktree under the source repo's git common
directory, drops the promotion denylist and ``.github/dependabot.yml``, and refuses when
anything that must stay private is still in that tree. Prints ``git push``, ``gh pr create``
and ``git tag``; never runs them, and never runs ``git config``.

Usage:
    python sr/tools/public_export.py --source <commit> --public <clone> \\
        --tag vX.Y.Z[-rcN] --public-name <name>
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
from pathlib import Path

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}\Z")
_KINDS = ("name", "handle", "home", "machine", "phrase")
_NODE_ID = re.compile(r"\bM\d+(?:\.\d+)+\b")
# Same path rules as scripts/check_public_hygiene.py (promotion denylist).
_PROCESS_PATH = re.compile(
    r"(?:^|/)(?:sr/|docs/design-notes/|scripts/census/|research/|scripts/review_effort_study\.py$)"
    r"|(?:^|/)(?:[^/]*-prompt\.md|handoff-[^/]*)$"
    r"|^\.specyrd/manifest\.json$"
)
_SHIPPED_PATH = re.compile(r"(?:^|/)(?:specy_road/templates|tests/parity)/")
_DEPENDABOT = ".github/dependabot.yml"
_UNSET = "PUBLIC_IDENTITY_UNSET"


class ExportError(Exception):
    """A refusal the operator must see on stderr. The message names the path or the reason."""


def _git(repo: Path, *args: str, env: dict[str, str] | None = None, data: bytes | None = None) -> bytes:
    result = subprocess.run(["git", *args], cwd=repo, env=env, input=data, capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise ExportError(detail or f"git {' '.join(args)} failed")
    return result.stdout


def _git_text(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return _git(repo, *args, env=env).decode("utf-8", "replace").strip()


def _common_dir(repo: Path) -> Path:
    return Path(_git_text(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))


def _run_py(work: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *args], cwd=work, capture_output=True, text=True)


def _add_worktree(repo: Path, sha: str) -> Path:
    """Detached checkout of ``sha`` under the git common dir, never the system temp directory."""
    path = _common_dir(repo) / "public-export" / sha
    if path.exists():
        _remove_worktree(repo, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "--detach", str(path), sha)
    _relative_gitdir(path)
    return path


def _relative_gitdir(work: Path) -> None:
    """An absolute gitdir is a home path, and the promotion scan would refuse the worktree for it."""
    gitfile = work / ".git"
    text = gitfile.read_text(encoding="utf-8")
    marker = "gitdir:"
    if not text.startswith(marker):
        return
    absolute = text[len(marker):].strip()
    if absolute.startswith("/"):
        gitfile.write_text(f"gitdir: {os.path.relpath(absolute, work)}\n", encoding="utf-8")


def _remove_worktree(repo: Path, path: Path) -> None:
    subprocess.run(["git", "worktree", "remove", "--force", str(path)], cwd=repo, capture_output=True)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True)


def _require_version(work: Path, tag: str) -> None:
    result = _run_py(work, "scripts/check_release_version.py", tag)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise ExportError(detail or f"scripts/check_release_version.py exited {result.returncode}")


def _public_email(work: Path) -> str:
    """The ``public:`` value, including any trailing whitespace on its line.

    Blank lines and comments are skipped. The value is the remainder of that line
    after ``public: ``; the line is not stripped first, so a trailing space is
    whitespace and refuses. Leading indent is not part of the value.
    """
    allow = work / "scripts" / "public_hygiene_allow.txt"
    if not allow.is_file():
        raise ExportError("scripts/public_hygiene_allow.txt is absent")
    value = None
    for line in allow.read_text(encoding="utf-8").splitlines():
        if not line.lstrip() or line.lstrip().startswith("#"):
            continue
        kind, sep, rest = line.lstrip().partition(": ")
        if sep and kind == "public":
            value = rest
    if value == _UNSET:
        raise ExportError("public: value is PUBLIC_IDENTITY_UNSET")
    if value is not None and "*" in value:
        raise ExportError("public: value contains '*'")
    if value is not None and any(ch.isspace() for ch in value):
        raise ExportError("public: value contains whitespace")
    if value is None or _EMAIL.fullmatch(value) is None:
        raise ExportError("public: value is not one email address")
    return value


def _require_local_list(repo: Path) -> None:
    """The source repo's local list: the common-dir file and PUBLIC_HYGIENE_LOCAL, same as the gate."""
    path = _common_dir(repo) / "info" / "public-hygiene-local.txt"
    sources = (
        (str(path), path.read_text(encoding="utf-8") if path.is_file() else ""),
        ("PUBLIC_HYGIENE_LOCAL", os.environ.get("PUBLIC_HYGIENE_LOCAL", "")),
    )
    values: list[str] = []
    for source, text in sources:
        for n, line in enumerate(text.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            kind, _, value = (part.strip() for part in line.partition(":"))
            if kind not in _KINDS or not value:
                raise ExportError(
                    f"{source}: line {n}: want `<kind>: <value>` with kind one of {', '.join(_KINDS)}"
                )
            values.append(value)
    if not values:
        raise ExportError("local list has no values")


def _public_parent(public: Path) -> str | None:
    """``origin/main`` when the clone has it and HEAD is that commit; None when the ref is absent."""
    status = subprocess.run(["git", "status", "--porcelain"], cwd=public, capture_output=True, text=True)
    if status.returncode != 0:
        raise ExportError(status.stderr.strip() or "public clone git status failed")
    if status.stdout.strip():
        raise ExportError("public clone is dirty:\n" + status.stdout.rstrip())
    probe = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=public, capture_output=True, text=True)
    if probe.returncode != 0:
        return None
    origin_main = probe.stdout.strip()
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "HEAD"], cwd=public, capture_output=True, text=True)
    if head.returncode != 0 or head.stdout.strip() != origin_main:
        got = head.stdout.strip() or "missing"
        raise ExportError(f"public clone HEAD is not origin/main ({got} != {origin_main})")
    return origin_main


def _drop_denied(work: Path) -> None:
    result = _run_py(work, "scripts/check_public_hygiene.py", "--drop-denied")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise ExportError(detail or "scripts/check_public_hygiene.py --drop-denied failed")
    dependabot = work / _DEPENDABOT
    if not dependabot.exists():
        return
    removed = subprocess.run(
        ["git", "rm", "-f", "-q", "--ignore-unmatch", "--", _DEPENDABOT],
        cwd=work, capture_output=True, text=True)
    if removed.returncode != 0:
        raise ExportError(removed.stderr.strip() or f"could not delete {_DEPENDABOT}")
    if dependabot.is_file():
        dependabot.unlink()


def _require_promotion(work: Path) -> None:
    result = _run_py(work, "scripts/check_public_hygiene.py", "--promotion", "--tree", str(work))
    if result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()
        raise ExportError(detail or "scripts/check_public_hygiene.py --promotion --tree failed")


def _tracked_files(root: Path) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        found.append(path)
    return found


def _denied_still_present(work: Path) -> list[str]:
    left = []
    for path in _tracked_files(work):
        rel = path.relative_to(work).as_posix()
        denied = rel == _DEPENDABOT or (_PROCESS_PATH.search(rel) and not _SHIPPED_PATH.search(rel))
        if denied:
            left.append(rel)
    return left


def _owner_name(url: str) -> str | None:
    """Last two path segments of an HTTPS or SSH origin, with a trailing ``.git`` removed.

    A ``scheme://`` origin is parseable only when it has a host. A hostless URL
    (``https:///owner/name.git``) is unparseable, so the run refuses before the
    text scan and before any commit. An SCP URL ``git@host:owner/name`` is a
    separate form and still needs a host token before the colon.
    """
    raw = url.strip()
    if "://" in raw:
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in {"https", "http", "ssh"} or not parsed.hostname or not parsed.path:
            return None
        path = parsed.path
    else:
        matched = re.fullmatch(r"(?:[^@/]+@)?[^:/]+:(.+)", raw)
        if not matched:
            return None
        path = matched.group(1)
    path = path.strip("/")
    if path.endswith(".git"):
        path = path[: -len(".git")]
    parts = [part for part in path.split("/") if part]
    if len(parts) < 2:
        return None
    return f"{parts[-2]}/{parts[-1]}"


def _require_origin_pair(work: Path) -> str:
    result = subprocess.run(["git", "remote", "get-url", "origin"], cwd=work, capture_output=True, text=True)
    pair = _owner_name(result.stdout) if result.returncode == 0 else None
    if pair is None:
        raise ExportError("unparseable origin")
    return pair


def _paths_containing(work: Path, needle: str) -> list[str]:
    pattern = re.compile(re.escape(needle), re.IGNORECASE)
    hits = []
    for path in _tracked_files(work):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if pattern.search(text):
            hits.append(path.relative_to(work).as_posix())
    return hits


def _symlink_blob_hits(work: Path, pair: str) -> list[str]:
    """Refuse when a tracked symlink blob carries the origin pair or a hygiene hit.

    The blob is the stored target text, not the file the link points at. A
    non-UTF-8 blob is skipped, as a binary file is. Encoded variants of the
    pair are outside this check. The scan runs before the public tree is imported.
    """
    pattern = re.compile(re.escape(pair), re.IGNORECASE)
    texts: list[tuple[str, str]] = []
    for mode, sha, name in _index_entries(work):
        if mode != "120000":
            continue
        try:
            text = _git(work, "cat-file", "blob", sha).decode("utf-8")
        except UnicodeDecodeError:
            continue
        texts.append((name, text))
    if not texts:
        return []
    hits = [f"{name}: contains {pair}" for name, text in texts if pattern.search(text)]
    scan = _common_dir(work) / "public-export-symlink-scan"
    shutil.rmtree(scan, ignore_errors=True)
    try:
        for name, text in texts:
            dest = scan / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        result = _run_py(work, "scripts/check_public_hygiene.py", "--promotion", "--tree", str(scan))
    finally:
        shutil.rmtree(scan, ignore_errors=True)
    if result.returncode != 0:
        detail = (result.stdout + result.stderr).strip()
        hits.append(detail or "symlink blob failed the promotion scan")
    return hits


def _require_release_docs(work: Path) -> None:
    missing = [name for name in ("ROADMAP.md", "CHANGELOG.md") if not (work / name).is_file()]
    if missing:
        raise ExportError("\n".join(f"{name} is absent" for name in missing))
    match = _NODE_ID.search((work / "ROADMAP.md").read_text(encoding="utf-8"))
    if match:
        raise ExportError(f"ROADMAP.md matches {match.group()}")


def _index_entries(work: Path) -> list[tuple[str, str, str]]:
    entries = []
    for rec in _git(work, "ls-files", "-s", "-z").decode("utf-8").split("\0"):
        if not rec:
            continue
        meta, name = rec.split("\t", 1)
        mode, sha, stage = meta.split(" ")
        if stage != "0":
            raise ExportError(f"{name}: unmerged index")
        entries.append((mode, sha, name))
    return entries


def _import_tree(work: Path, public: Path, expected: str) -> None:
    """Copy the worktree index into ``public`` so ``expected`` resolves there unchanged."""
    entries = _index_entries(work)
    for _mode, sha, _name in entries:
        blob = _git(work, "cat-file", "blob", sha)
        copied = _git(public, "hash-object", "-w", "--stdin", data=blob).decode().strip()
        if copied != sha:
            raise ExportError(f"blob {sha} changed while copying the tree")
    if _mktree(public, entries) != expected:
        raise ExportError("scanned tree changed while copying into the public clone")


def _mktree(public: Path, entries: list[tuple[str, str, str]]) -> str:
    def build(items: list[tuple[str, str, str]]) -> str:
        files: list[tuple[str, str, str, str]] = []
        dirs: dict[str, list[tuple[str, str, str]]] = {}
        for mode, sha, path in items:
            if "/" in path:
                head, rest = path.split("/", 1)
                dirs.setdefault(head, []).append((mode, sha, rest))
            else:
                files.append((mode, "blob", sha, path))
        nodes = list(files)
        for name, sub in dirs.items():
            nodes.append(("040000", "tree", build(sub), name))
        nodes.sort(key=lambda node: node[3] + ("/" if node[1] == "tree" else ""))
        payload = "".join(f"{mode} {kind} {sha}\t{name}\n" for mode, kind, sha, name in nodes).encode()
        return _git(public, "mktree", data=payload).decode().strip()

    return build(entries)


def _publish(public: Path, work: Path, parent: str | None, tag: str, source_sha: str,
             name: str, email: str) -> None:
    """Commit on ``origin/main``, or print ``git commit-tree`` when that ref is absent.

    The tree object is copied into the public clone first, so the printed
    ``git commit-tree <tree>`` resolves there. That path still creates no commit
    or branch.
    """
    tree = _git_text(work, "write-tree")
    _import_tree(work, public, tree)
    if parent is None:
        print("no-main")
        print(tree)
        print(f"git commit-tree {tree}")
        return
    branch = f"chore/release-{tag.replace('.', '-')}"
    exists = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=public, capture_output=True)
    if exists.returncode == 0:
        raise ExportError(f"{branch} already exists")
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = name
    env["GIT_AUTHOR_EMAIL"] = email
    env["GIT_COMMITTER_NAME"] = name
    env["GIT_COMMITTER_EMAIL"] = email
    commit = _git_text(public, "commit-tree", tree, "-p", parent, "-m", f"release: {tag}", env=env)
    _git(public, "branch", branch, commit)
    _git(public, "checkout", "-q", branch)
    print(f"git push -u origin {branch}")
    print(f'gh pr create --base main --head {branch} --title "release: {tag}"')
    print(f'git tag -a tree/{tag} {source_sha} -m "{tree}"')


def _export(repo: Path, work: Path, args: argparse.Namespace, source_sha: str) -> None:
    _require_version(work, args.tag)
    email = _public_email(work)
    if args.public_name == "":
        raise ExportError("--public-name is empty")
    _require_local_list(repo)
    parent = _public_parent(args.public.resolve())
    _drop_denied(work)
    _require_promotion(work)
    left = _denied_still_present(work)
    if left:
        raise ExportError("\n".join(left))
    pair = _require_origin_pair(work)
    hits = [f"{path}: contains {pair}" for path in _paths_containing(work, pair)]
    hits += _symlink_blob_hits(work, pair)
    if hits:
        raise ExportError("\n".join(hits))
    _require_release_docs(work)
    _publish(args.public.resolve(), work, parent, args.tag, source_sha, args.public_name, email)


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, help="development commit to export")
    parser.add_argument("--public", required=True, type=Path, help="public clone")
    parser.add_argument("--tag", required=True, help="release tag, vX.Y.Z or vX.Y.Z-rcN")
    parser.add_argument("--public-name", required=True, help="author and committer name on the public commit")
    args = parser.parse_args(argv)
    repo = Path.cwd()
    source_sha = _git_text(repo, "rev-parse", "--verify", f"{args.source}^{{commit}}")
    work = _add_worktree(repo, source_sha)
    try:
        _export(repo, work, args, source_sha)
    finally:
        _remove_worktree(repo, work)
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return run(argv)
    except ExportError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
