"""Public export builds one release commit from a development commit, or refuses."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "sr" / "tools" / "public_export.py"
TAG = "v0.2.0-rc1"
BRANCH = "chore/release-v0-2-0-rc1"
EMAIL = "release@example.com"
NAME = "Public Release"
ABSENT = "zq-absent-phrase-7c2e"
TOKEN = "zq-local-token-9f3a"
PAIR = "example/private-dev"
ORIGIN = "https://git.example.invalid/pub/widget.git"


@pytest.fixture(autouse=True)
def _no_operator_local_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fresh repos only. The operator's list is never visible, except the row that sets it."""
    monkeypatch.delenv("PUBLIC_HYGIENE_LOCAL", raising=False)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f"git {args!r} failed: {result.stderr}")
    return result.stdout.strip()


def git_init(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "dev@example.com"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "Dev"], check=True)


def write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def refs(repo: Path) -> str:
    result = subprocess.run(
        ["git", "for-each-ref", "--format=%(refname) %(objectname)"],
        cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout


def build_source(tmp: Path, *, public: str = EMAIL, version: str = "0.2.0rc1",
                 roadmap: str = "# Roadmap\n\nShipped notes.\n",
                 changelog: str = "# Changelog\n\nNotes.\n",
                 skip: frozenset[str] = frozenset(),
                 origin: str = ORIGIN, extra: dict[str, str] | None = None,
                 links: dict[str, str] | None = None,
                 local: str | None = f"phrase: {ABSENT}\n", dirty: bool = False) -> Path:
    source = tmp / "source"
    git_init(source)
    scripts = source / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "check_public_hygiene.py", scripts / "check_public_hygiene.py")
    shutil.copy(ROOT / "scripts" / "check_release_version.py", scripts / "check_release_version.py")
    allow = (ROOT / "scripts" / "public_hygiene_allow.txt").read_text(encoding="utf-8")
    allow = allow.replace("public: PUBLIC_IDENTITY_UNSET", f"public: {public}", 1)
    (scripts / "public_hygiene_allow.txt").write_text(allow, encoding="utf-8")
    write(source, "pyproject.toml", f'[project]\nname = "fixture"\nversion = "{version}"\n')
    if "ROADMAP.md" not in skip:
        write(source, "ROADMAP.md", roadmap)
    if "CHANGELOG.md" not in skip:
        write(source, "CHANGELOG.md", changelog)
    write(source, "README.md", "readme-committed\n")
    write(source, "sr/x", "not-shipped\n")
    write(source, ".github/dependabot.yml", "version: 2\n")
    write(source, "bin/tool", "#!/bin/sh\necho ok\n")
    for rel, text in (extra or {}).items():
        write(source, rel, text)
    for rel, target in (links or {}).items():
        link = source / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    git(source, "add", "-A")
    git(source, "update-index", "--chmod=+x", "--", "bin/tool")
    git(source, "commit", "-q", "-m", "release candidate")
    git(source, "remote", "add", "origin", origin)
    if local is not None:
        common = Path(git(source, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        info = common / "info"
        info.mkdir(exist_ok=True)
        (info / "public-hygiene-local.txt").write_text(local, encoding="utf-8")
    if dirty:
        write(source, "README.md", "readme-dirty\n")
    return source


def published_clone(tmp: Path, name: str = "public") -> tuple[Path, Path]:
    bare = tmp / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(bare)], check=True)
    public = tmp / name
    git_init(public)
    write(public, "README.md", "public baseline\n")
    git(public, "add", "-A")
    git(public, "commit", "-q", "-m", "public")
    git(public, "remote", "add", "origin", str(bare))
    git(public, "push", "-q", "-u", "origin", "main")
    return public, bare


def run_export(source: Path, public: Path, *, name: str = NAME) -> subprocess.CompletedProcess[str]:
    sha = git(source, "rev-parse", "HEAD")
    return subprocess.run(
        [sys.executable, str(TOOL), "--source", sha, "--public", str(public),
         "--tag", TAG, "--public-name", name],
        cwd=source, env=os.environ.copy(), capture_output=True, text=True)


def listing(repo: Path, rev: str) -> dict[str, tuple[str, str]]:
    found = {}
    for line in git(repo, "ls-tree", "-r", rev).splitlines():
        meta, path = line.split("\t", 1)
        mode, _kind, sha = meta.split()
        found[path] = (mode, sha)
    return found


REFUSALS = [
    "origin-pair",
    "symlink-origin",
    "symlink-token",
    "hostless-origin",
    "local-token",
    "roadmap-node",
    "missing-roadmap",
    "missing-changelog",
    "public-unset",
    "public-star",
    "public-trailing-space",
    "empty-name",
    "empty-local",
    "version-mismatch",
    "hygiene-hit",
    "dirty-public",
    "head-not-main",
    "branch-exists",
]


def _prepare(tmp: Path, case: str) -> tuple[Path, Path, str, str]:
    """Return source, public clone, stderr needle, and the release-branch tip if it already exists."""
    kwargs: dict = {}
    name = NAME
    if case == "origin-pair":
        kwargs["origin"] = "https://git.example.invalid/example/private-dev.git"
        kwargs["extra"] = {"docs/place.md": f"See {PAIR} for the private remote.\n"}
    elif case == "symlink-origin":
        kwargs["origin"] = "https://git.example.invalid/example/private-dev.git"
        kwargs["links"] = {"docs/alias": PAIR}
    elif case == "symlink-token":
        kwargs["local"] = f"phrase: {TOKEN}\n"
        kwargs["links"] = {"docs/alias": TOKEN}
    elif case == "hostless-origin":
        kwargs["origin"] = "https:///team/private.git"
    elif case == "local-token":
        kwargs["local"] = None
        kwargs["extra"] = {"docs/shipped.md": f"notes mention {TOKEN}\n"}
    elif case == "roadmap-node":
        kwargs["roadmap"] = "# Roadmap\n\nSee M1.2 before shipping.\n"
    elif case == "missing-roadmap":
        kwargs["skip"] = frozenset({"ROADMAP.md"})
    elif case == "missing-changelog":
        kwargs["skip"] = frozenset({"CHANGELOG.md"})
    elif case == "public-unset":
        kwargs["public"] = "PUBLIC_IDENTITY_UNSET"
    elif case == "public-star":
        kwargs["public"] = "*@example.com"
    elif case == "public-trailing-space":
        kwargs["public"] = f"{EMAIL} "
    elif case == "empty-name":
        name = ""
    elif case == "empty-local":
        kwargs["local"] = None
    elif case == "version-mismatch":
        kwargs["version"] = "9.9.9"
    elif case == "hygiene-hit":
        kwargs["extra"] = {"docs/hit.md": "Claude-" + "Session: marker\n"}
    source = build_source(tmp, **kwargs)
    public, _bare = published_clone(tmp)
    if case == "dirty-public":
        write(public, "README.md", "dirty public\n")
    elif case == "head-not-main":
        write(public, "README.md", "ahead of origin\n")
        git(public, "add", "-A")
        git(public, "commit", "-q", "-m", "ahead")
    elif case == "branch-exists":
        git(public, "branch", BRANCH)
    needles = {
        "origin-pair": "docs/place.md",
        "symlink-origin": "docs/alias",
        "symlink-token": "docs/alias",
        "local-token": "docs/shipped.md",
        "roadmap-node": "M1.2",
        "missing-roadmap": "ROADMAP.md is absent",
        "missing-changelog": "CHANGELOG.md is absent",
        "public-unset": "PUBLIC_IDENTITY_UNSET",
        "public-star": "contains '*'",
        "public-trailing-space": "contains whitespace",
        "hostless-origin": "unparseable origin",
        "empty-name": "--public-name is empty",
        "empty-local": "local list has no values",
        "version-mismatch": "does NOT match",
        "hygiene-hit": "docs/hit.md",
        "dirty-public": "public clone is dirty",
        "head-not-main": "HEAD is not origin/main",
        "branch-exists": f"{BRANCH} already exists",
    }
    return source, public, needles[case], name


@pytest.mark.parametrize("case", REFUSALS)
def test_public_export_refuses(tmp_path: Path, case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    source, public, needle, name = _prepare(tmp_path, case)
    if case == "local-token":
        monkeypatch.setenv("PUBLIC_HYGIENE_LOCAL", f"phrase: {TOKEN}\n")
    before = refs(public)
    branch_tip = git(public, "rev-parse", BRANCH) if case == "branch-exists" else None
    proc = run_export(source, public, name=name)
    assert proc.returncode == 1
    assert needle in proc.stderr
    assert "git push" not in proc.stdout
    assert "gh pr create" not in proc.stdout
    assert refs(public) == before
    if branch_tip is not None:
        assert git(public, "rev-parse", BRANCH) == branch_tip
    else:
        listed = subprocess.run(["git", "branch", "--list", BRANCH], cwd=public, capture_output=True, text=True)
        assert listed.stdout.strip() == ""


def test_public_export_commits_the_cleaned_tree(tmp_path: Path) -> None:
    source = build_source(tmp_path, dirty=True)
    public, bare = published_clone(tmp_path)
    remote_before = refs(bare)
    source_sha = git(source, "rev-parse", "HEAD")
    proc = run_export(source, public)
    assert proc.returncode == 0, proc.stderr
    assert refs(bare) == remote_before
    assert git(public, "rev-parse", f"{BRANCH}^@").split() == [git(public, "rev-parse", "origin/main")]
    assert git(public, "log", "-1", "--format=%an%n%ae%n%cn%n%ce", BRANCH).splitlines() == [
        NAME, EMAIL, NAME, EMAIL]
    raw = subprocess.run(["git", "cat-file", "commit", BRANCH], cwd=public, capture_output=True, check=True)
    assert raw.stdout.split(b"\n\n", 1)[1] == f"release: {TAG}\n".encode()
    source_tree = listing(source, "HEAD")
    public_tree = listing(public, BRANCH)
    assert set(source_tree) - set(public_tree) == {"sr/x", ".github/dependabot.yml"}
    for path, mode_sha in public_tree.items():
        assert source_tree[path] == mode_sha
    assert public_tree["bin/tool"][0] == "100755"
    readme = subprocess.run(
        ["git", "cat-file", "blob", f"{BRANCH}:README.md"], cwd=public, capture_output=True, check=True)
    assert readme.stdout == b"readme-committed\n"
    assert (source / "README.md").read_text(encoding="utf-8") == "readme-dirty\n"
    tree = git(public, "rev-parse", f"{BRANCH}^{{tree}}")
    assert proc.stdout.splitlines() == [
        f"git push -u origin {BRANCH}",
        f'gh pr create --base main --head {BRANCH} --title "release: {TAG}"',
        f'git tag -a tree/{TAG} {source_sha} -m "{tree}"',
    ]


def test_public_export_no_main_prints_commit_tree(tmp_path: Path) -> None:
    source = build_source(tmp_path)
    public = tmp_path / "public"
    git_init(public)
    write(public, "README.md", "local only\n")
    git(public, "add", "-A")
    git(public, "commit", "-q", "-m", "local")
    before = refs(public)
    head = git(public, "rev-parse", "HEAD")
    proc = run_export(source, public)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == "no-main"
    assert re.fullmatch(r"[0-9a-f]{40}", lines[1])
    assert lines[2:] == [f"git commit-tree {lines[1]}"]
    assert "git push" not in proc.stdout
    assert refs(public) == before
    assert git(public, "rev-parse", "HEAD") == head
    listed = subprocess.run(["git", "branch", "--list", BRANCH], cwd=public, capture_output=True, text=True)
    assert listed.stdout.strip() == ""
    kind = subprocess.run(["git", "cat-file", "-t", lines[1]], cwd=public, capture_output=True, text=True)
    assert kind.returncode == 0 and kind.stdout.strip() == "tree"
    made = subprocess.run(["git", "commit-tree", lines[1]], cwd=public, input=b"release\n", capture_output=True)
    assert made.returncode == 0, made.stderr
    assert refs(public) == before


def test_public_export_same_tree_for_two_clones(tmp_path: Path) -> None:
    source = build_source(tmp_path / "src")
    public_a, bare = published_clone(tmp_path / "a")
    public_b = tmp_path / "b" / "public"
    public_b.parent.mkdir(parents=True)
    subprocess.run(["git", "clone", "-q", str(bare), str(public_b)], check=True)
    assert git(public_a, "rev-parse", "HEAD") == git(public_b, "rev-parse", "HEAD")
    first = run_export(source, public_a)
    second = run_export(source, public_b)
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    trees = []
    for proc, public in ((first, public_a), (second, public_b)):
        match = re.search(r'-m "([0-9a-f]{40})"', proc.stdout)
        assert match
        trees.append(match.group(1))
        assert git(public, "rev-parse", f"{BRANCH}^{{tree}}") == match.group(1)
    assert trees[0] == trees[1]
