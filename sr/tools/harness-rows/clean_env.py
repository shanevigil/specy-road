#!/usr/bin/env python3
"""A clean host environment for the pre-release harness rows.

Plan mode prints every step, mount and credential source and changes nothing.
Apply builds a fresh container from a wheel, mounts harness binaries without
their state, and bind-mounts each login file read-only. It does not copy a
login into an image, a log or the results, and it never talks to a sandbox guest.
The rows are prepared and not run. Apply is for after the maintainer has
approved a plan; this file does not approve itself.

Bounded rules:

* The wheel is mounted under its own basename. ``pip install --dry-run
  --no-deps --no-index`` must accept that file. A basename pip rejects is
  refused. The check does not rename the file.
* The setup id is the sha256 of the base image id, the wheel sha256, the
  pip-reported dependency pins, the sha256 of the node binary and each harness
  entrypoint, and the toolkit commit. A second apply with those same inputs
  rebuilds from scratch. A library file that changes while those entrypoints
  stay byte-for-byte the same does not change the id.
* Disposable apps are the three names in ``APP_NAMES``. Each becomes a git
  repository with a bare remote and ``origin/HEAD``. The toolkit tree is a
  ``git archive`` of the named commit. Filling a moderate roadmap is a row
  this script does not run.
* ``toolkit.tar`` beside the results file is this script's scratch archive
  only when ``toolkit.tar.marker`` is ``harness-rows-scratch`` plus the sha256
  of that tar. Plan and apply refuse any other tar, and the plan prints the
  refusal. A marker left behind after the tar was removed does not authorize
  a different file. A matching archive is replaced on the next apply. The tar
  is read only to compute that sha256. A tar this script wrote is unrelated
  if the marker write did not finish.
* Debian ``git`` is the only added OS package. It is downloaded from one
  snapshot.debian.org timestamp at one version, and the deb sha256 must match.
  The live Debian mirror is not used. Dependency debs are that snapshot's
  and are not hashed one by one.
* Plan does not start a container or pull an image. A wheel's own markers are
  evaluated for CPython 3.12 on Linux (``python_full_version`` 3.12.0, and the
  ``gui`` extra when the wheel declares it). Host ``pip --dry-run`` then
  resolves those requirement strings. Transitive markers follow the host
  interpreter. A wheel with no ``Requires-Dist`` is checked with
  ``--no-index --no-deps``.
* Distribution names are compared with PEP 503 normalization, so the supplied
  wheel is not also fetched from the index.
* The gui extra is requested when the wheel declares it, and the container
  publishes ``127.0.0.1:8765`` for the section 6.8 panel. The panel is not started.
* The image build context is a new ``image-context-<unique>`` directory.
  An existing directory is not reused or removed.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

IMAGE = "python:3.12-slim"
LOCAL_TAG = "harness-rows-clean:local"
CONTAINER = "harness-rows-clean"
WHEEL_DIR = "/opt/harness-rows"
NODE_BIN_TARGET = "/opt/harness/node/bin/node"
NODE_LIB_TARGET = "/opt/harness/node/lib"
CONTAINER_HOME = "/home/harness"
TOOLKIT_DIR = "/opt/harness-rows/toolkit"
ARCHIVE_TARGET = "/opt/harness-rows/toolkit.tar"
ARCHIVE_NAME = "toolkit.tar"
MARKER_NAME = "toolkit.tar.marker"
MARKER_LABEL = "harness-rows-scratch"
PREPARED_ROWS = "/opt/harness-rows/prepared-rows.txt"
VENV_DIR = "/opt/venv"
APP_NAMES = ("todo", "calculator", "notes")
RESULTS_NAME = Path("sr") / "work" / "harness-rows-clean" / "setup.txt"
GIT_SNAPSHOT = "20261105T000000Z"
GIT_SUITE = "trixie"
GIT_ARCH = "amd64"
GIT_VERSION = "1:2.47.3-0+deb13u1"
GIT_SHA256 = "3e35662fd5c46add561703e54031a1d8ad9df45811927689f0a51122b13be722"
GIT_DEB = "git_1%3a2.47.3-0+deb13u1_amd64.deb"
SNAPSHOT_URL = f"https://snapshot.debian.org/archive/debian/{GIT_SNAPSHOT}"
GUI_PORT = "8765"
GUI_PUBLISH = f"127.0.0.1:{GUI_PORT}:{GUI_PORT}"
GUI_BIND = "0.0.0.0"

#: id, where it is defined, what the container is prepared to run later
ROWS: tuple[tuple[str, str, str], ...] = (
    ("E5", "pre-release pass", "worker delegate, review delegate and worker list"),
    ("S5.1", "sandbox runbook section 5", "delegate returns first"),
    ("S5.2", "sandbox runbook section 5", "permission stop"),
    ("S5.3", "sandbox runbook section 5", "cap and idempotency"),
    ("S5.4", "sandbox runbook section 5", "message and resume"),
    ("S5.5", "sandbox runbook section 5", "interrupt is honest"),
    ("S5.6", "sandbox runbook section 5", "double-open"),
    ("S5.7", "sandbox runbook section 5", "hook witness"),
    ("S5.8", "sandbox runbook section 5", "reconcile"),
    ("S5.9", "sandbox runbook section 5", "terminate and recovery"),
    ("S5.9b", "sandbox runbook section 5", "fault in the process tree"),
    ("S5.10", "sandbox runbook section 5", "finish from the linked worktree"),
    ("S6.1", "sandbox runbook section 6", "brainstorm round 1"),
    ("S6.2", "sandbox runbook section 6", "brainstorm round 2"),
    ("S6.3", "sandbox runbook section 6", "regeneration experiment"),
    ("S6.4", "sandbox runbook section 6", "panel"),
    ("S6.5", "sandbox runbook section 6", "converge"),
    ("S6.6", "sandbox runbook section 6", "evidence and verify"),
    ("S6.7", "sandbox runbook section 6", "triage and promote"),
    ("S6.8", "sandbox runbook section 6", "brainstorm panel on the published gui port"),
    ("S1.3", "sandbox runbook section 1", "invoke the three skills in each harness"),
    ("S2.3", "sandbox runbook section 2", "review record in a fresh harness session"),
    ("S2.8", "sandbox runbook section 2", "lean prompts on each harness executor"),
    ("S2.9", "sandbox runbook section 2", "reviewer restraint in each other family"),
    ("S3.2", "sandbox runbook section 3", "session guard hook in each harness"),
    ("S3.3", "sandbox runbook section 3", "non-denial check in Claude Code and Cursor"),
    ("S4.2", "sandbox runbook section 4", "prompt on the real harness"),
    ("S7.2", "sandbox runbook section 7.2", "one grind-session hook cycle"),
    ("S9", "sandbox runbook section 9", "context regressions on each harness"),
)

HARNESS_COMMANDS = (
    ("claude-code", "claude"),
    ("codex", "codex"),
    ("cursor", "agent"),
)
EXTRA_TARGET = {
    "claude-code": "/opt/harness/claude-code",
    "codex": "/opt/harness/codex",
    "cursor": "/opt/harness/cursor-agent",
}


@dataclass(frozen=True)
class Mount:
    """One read-only bind. ``source`` is a host path; ``target`` is inside the container."""

    kind: str
    harness: str
    source: Path
    target: str


@dataclass(frozen=True)
class Prepared:
    """One harness command as it will be invoked inside the container."""

    harness: str
    argv0: str
    container_path: str
    via_node: bool
    source: Path


@dataclass(frozen=True)
class Plan:
    """A complete plan. ``refusals`` block apply; plan mode still prints them."""

    wheel: Path
    wheel_sha256: str | None
    results: Path
    uid: int
    gid: int
    image_id: str | None
    pins: tuple[str, ...]
    binary_hashes: tuple[tuple[str, str], ...]
    toolkit_commit: str
    mounts: tuple[Mount, ...]
    commands: tuple[Prepared, ...]
    refusals: tuple[str, ...]
    setup_id: str


def file_sha256(path: Path) -> tuple[str | None, str | None]:
    """Hash a regular file in chunks. The second value is a refusal, not file contents."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None, "wheel is not readable"
    return digest.hexdigest(), None


def source_problem(path: Path) -> str | None:
    """Docker's mount syntax splits on commas, so a path it cannot pass through is refused."""
    text = os.fspath(path)
    if any(ch in text for ch in (",", " ", "\n", "\r")):
        return "a mount path contains a comma, a space, or a newline"
    return None


def root_user_refusal(uid: int) -> str | None:
    """The container user is the host user, so a mode-600 login stays readable. Root is refused."""
    if uid == 0:
        return "refusing to run the container as root"
    return None


def credential_path(home: Path, env: Mapping[str, str], harness: str) -> Path:
    """The login file for ``harness``. Environment overrides select the host account; they are not copied."""
    if harness == "claude-code":
        root = Path(env["CLAUDE_CONFIG_DIR"]) if env.get("CLAUDE_CONFIG_DIR") else home / ".claude"
        return root / ".credentials.json"
    if harness == "codex":
        root = Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else home / ".codex"
        return root / "auth.json"
    if harness == "cursor":
        return home / ".config" / "cursor" / "auth.json"
    raise KeyError(harness)


def install_dir(real: Path) -> Path:
    """The install tree that holds ``real``: a node package, a version directory, or its parent."""
    parts = real.parts
    nodes = [i for i, part in enumerate(parts) if part == "node_modules"]
    if nodes:
        index = nodes[-1]
        rest = parts[index + 1:]
        if rest and rest[0].startswith("@") and len(rest) >= 2:
            return Path(*parts[:index + 3])
        if rest:
            return Path(*parts[:index + 2])
    versions = [i for i, part in enumerate(parts) if part == "versions"]
    if versions and versions[-1] + 1 < len(parts):
        return Path(*parts[:versions[-1] + 2])
    return real.parent


def within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def dockerfile_text(uid: int, gid: int, image_id: str) -> str:
    """An image skeleton. It has no COPY and no login; the host uid owns the empty home.

    ``git`` comes from one snapshot timestamp. The deb sha256 is checked before
    install. The live Debian mirror is not configured.
    """
    return (
        f"FROM {IMAGE}\n"
        f"# image-id: {image_id}\n"
        f"# git-snapshot: {GIT_SNAPSHOT} {GIT_SUITE} {GIT_ARCH} {GIT_VERSION} {GIT_SHA256}\n"
        "RUN rm -f /etc/apt/sources.list && rm -rf /etc/apt/sources.list.d \\\n"
        "    && printf '%s\\n' 'deb [check-valid-until=no signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] "
        f"{SNAPSHOT_URL} {GIT_SUITE} main' > /etc/apt/sources.list \\\n"
        "    && apt-get update \\\n"
        f"    && apt-get download 'git={GIT_VERSION}' \\\n"
        f"    && echo '{GIT_SHA256}  {GIT_DEB}' | sha256sum -c - \\\n"
        f"    && apt-get install -y --no-install-recommends './{GIT_DEB}' \\\n"
        f"    && rm -f './{GIT_DEB}' && rm -rf /var/lib/apt/lists/* \\\n"
        f"    && {{ getent group {gid} >/dev/null || groupadd --gid {gid} harness; }} \\\n"
        f"    && useradd --uid {uid} --gid {gid} --create-home --home-dir {CONTAINER_HOME} \\\n"
        f"        --shell /bin/bash --no-log-init harness \\\n"
        f"    && mkdir -p {CONTAINER_HOME}/.claude {CONTAINER_HOME}/.codex \\\n"
        f"        {CONTAINER_HOME}/.config/cursor {CONTAINER_HOME}/.local/bin \\\n"
        f"        /opt/harness/node/bin /opt/harness/cursor-agent /opt/harness/claude-code \\\n"
        f"        /opt/harness/codex /opt/harness-rows /opt/venv \\\n"
        f"    && chown -R {uid}:{gid} {CONTAINER_HOME} /opt/harness-rows /opt/venv\n"
        f"ENV HOME={CONTAINER_HOME} \\\n"
        f"    PATH={CONTAINER_HOME}/.local/bin:/opt/venv/bin:/usr/local/bin:/usr/bin:/bin \\\n"
        "    PYTHONNOUSERSITE=1\n"
        f"USER {uid}:{gid}\n"
        "WORKDIR /opt/harness-rows\n"
    )


def _resolved_command(env: Mapping[str, str], name: str) -> Path | None:
    found = shutil.which(name, path=env.get("PATH"))
    if not found:
        return None
    return Path(found).resolve()


def _runtime_mounts(env: Mapping[str, str], refusals: list[str]) -> tuple[list[Mount], Path | None]:
    node = _resolved_command(env, "node")
    if node is None:
        refusals.append("missing binary: node")
        return [], None
    lib = node.parent.parent / "lib"
    if not lib.is_dir():
        refusals.append("node has no lib directory beside its prefix")
        return [], None
    mounts = [
        Mount("runtime", "node", node, NODE_BIN_TARGET),
        Mount("runtime", "node", lib, NODE_LIB_TARGET),
    ]
    return mounts, lib


def _command_mounts(env: Mapping[str, str], lib: Path | None, refusals: list[str]) -> tuple[list[Mount], list[Prepared]]:
    mounts: list[Mount] = []
    commands: list[Prepared] = []
    for harness, argv0 in HARNESS_COMMANDS:
        found = _resolved_command(env, argv0)
        if found is None:
            refusals.append(f"missing binary: {argv0}")
            continue
        root = install_dir(found)
        if lib is not None and within(root, lib):
            placed = f"{NODE_LIB_TARGET}/{found.resolve().relative_to(lib.resolve()).as_posix()}"
        else:
            target = EXTRA_TARGET[harness]
            mounts.append(Mount("binary", harness, root, target))
            placed = f"{target}/{found.resolve().relative_to(root.resolve()).as_posix()}"
        commands.append(Prepared(harness, argv0, placed, harness == "codex", found))
    return mounts, commands


def _credential_mounts(home: Path, env: Mapping[str, str], refusals: list[str]) -> list[Mount]:
    mounts: list[Mount] = []
    home_resolved = home.resolve()
    for harness, _argv0 in HARNESS_COMMANDS:
        path = credential_path(home, env, harness)
        if path.is_dir():
            refusals.append(f"credential path is a directory: {harness}")
            continue
        if not path.is_file():
            refusals.append(f"missing credential file: {harness}")
            continue
        resolved = path.resolve()
        if resolved == home_resolved or resolved.is_dir():
            refusals.append(f"refusing to mount a home or a directory for {harness}")
            continue
        mounts.append(Mount("credential", harness, resolved, _credential_target(harness)))
    return mounts


def _credential_target(harness: str) -> str:
    if harness == "claude-code":
        return f"{CONTAINER_HOME}/.claude/.credentials.json"
    if harness == "codex":
        return f"{CONTAINER_HOME}/.codex/auth.json"
    return f"{CONTAINER_HOME}/.config/cursor/auth.json"


def metadata_text(path: Path) -> str:
    """Wheel METADATA, or empty when the file is not a one-metadata wheel."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
            if len(names) != 1:
                return ""
            return archive.read(names[0]).decode("utf-8", "replace")
    except (OSError, zipfile.BadZipFile):
        return ""


def metadata_requires(path: Path) -> bool:
    """True when the wheel's METADATA declares ``Requires-Dist``. A non-zip is false."""
    return any(line.startswith("Requires-Dist:") for line in metadata_text(path).splitlines())


def gui_extra(path: Path) -> str:
    """``[gui]`` when the wheel declares that extra, else empty."""
    lines = metadata_text(path).splitlines()
    if any(line.strip() == "Provides-Extra: gui" for line in lines):
        return "[gui]"
    return ""


def _report_pins(text: str) -> tuple[str, ...] | str:
    start = text.find("{")
    if start < 0:
        return "dependency pins are unknown"
    try:
        data, _end = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError:
        return "dependency pins are unknown"
    pins: list[str] = []
    for item in data.get("install") or []:
        meta = item.get("metadata") or {}
        name, version = meta.get("name"), meta.get("version")
        if not name or not version:
            return "dependency pins are unknown"
        pins.append(f"{name}=={version}")
    if not pins:
        return "dependency pins are unknown"
    return tuple(sorted(set(pins)))


#: Marker environment for the container image. Patch-level markers see 3.12.0.
TARGET_MARKER = {
    "implementation_name": "cpython",
    "implementation_version": "3.12.0",
    "os_name": "posix",
    "platform_machine": "x86_64",
    "platform_python_implementation": "CPython",
    "platform_release": "",
    "platform_system": "Linux",
    "platform_version": "",
    "python_full_version": "3.12.0",
    "platform_python_version": "3.12.0",
    "python_version": "3.12",
    "sys_platform": "linux",
}


def pin_argv(path: Path, requirements: Sequence[str] = ()) -> list[str]:
    """Host ``pip --dry-run``. It does not start a container or pull an image."""
    argv = [sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed",
            "--report", "-", "--no-cache-dir"]
    if requirements:
        return [*argv, "--python-version", "3.12", "--only-binary", ":all:", *requirements]
    return [*argv, "--no-index", "--no-deps", f"{path}{gui_extra(path)}"]


def _marker_matches(marker: object, extras: Sequence[str]) -> bool:
    from packaging.markers import UndefinedComparison, UndefinedEnvironmentName
    evaluate = getattr(marker, "evaluate")
    try:
        return any(evaluate({**TARGET_MARKER, "extra": extra}) for extra in extras)
    except (UndefinedComparison, UndefinedEnvironmentName) as exc:
        raise ValueError(str(exc)) from exc


def _select_requirement(line: str, extras: Sequence[str]) -> str:
    """One ``Requires-Dist`` line, or empty when its marker misses the target."""
    try:
        from packaging.requirements import Requirement
        req = Requirement(line.split(":", 1)[1].strip())
        if req.marker is not None and not _marker_matches(req.marker, extras):
            return ""
        req.marker = None
        return str(req)
    except (ImportError, ValueError):
        return "dependency pins are unknown"


def selected_requirements(path: Path) -> tuple[str, ...] | str:
    """Requirements for CPython 3.12 on Linux, including ``gui`` when declared."""
    extras = ("", "gui") if gui_extra(path) else ("",)
    chosen: list[str] = []
    for line in metadata_text(path).splitlines():
        if not line.startswith("Requires-Dist:"):
            continue
        item = _select_requirement(line, extras)
        if item == "dependency pins are unknown":
            return item
        if item:
            chosen.append(item)
    return tuple(dict.fromkeys(chosen))


def _pip_report(argv: Sequence[str]) -> tuple[str, ...] | str:
    proc = subprocess.run(list(argv), capture_output=True, text=True, check=False)
    combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    if "Invalid wheel filename" in combined:
        return "wheel filename is not a wheel name"
    if proc.returncode != 0:
        return "wheel is not installable"
    return _report_pins(proc.stdout or "")


def _dependency_pins(path: Path, own: tuple[str, ...]) -> tuple[str, ...] | str:
    reqs = selected_requirements(path)
    if isinstance(reqs, str):
        return reqs
    if not reqs:
        return own
    deps = _pip_report(pin_argv(path, reqs))
    if isinstance(deps, str):
        return deps
    return tuple(sorted(set(own) | set(deps)))


def wheel_pins(path: Path) -> tuple[str, ...] | str:
    """Pins from ``pip --report``. A basename pip rejects is its own refusal."""
    own = _pip_report(pin_argv(path))
    if isinstance(own, str):
        return own
    return _dependency_pins(path, own)


def _wheel_mount(wheel: Path, refusals: list[str]) -> tuple[Mount | None, str | None]:
    problem = source_problem(wheel)
    if problem:
        refusals.append(problem)
        return None, None
    if not wheel.is_file():
        refusals.append("wheel path is not a file")
        return None, None
    digest, refuse = file_sha256(wheel)
    if refuse:
        refusals.append(refuse)
        return None, None
    return Mount("wheel", "", wheel.resolve(), f"{WHEEL_DIR}/{wheel.name}"), digest


def _recorded_pins(wheel: Path, mount: Mount | None, refusals: list[str]) -> tuple[str, ...]:
    """Pins for a readable wheel. A filename pip rejects is recorded and the mount stays visible."""
    if mount is None:
        return ()
    pins = wheel_pins(wheel)
    if isinstance(pins, str):
        refusals.append(pins)
        return ()
    return pins


def _path_refusals(mounts: Sequence[Mount], refusals: list[str]) -> None:
    for mount in mounts:
        problem = source_problem(mount.source)
        if problem:
            refusals.append(f"{problem}: {mount.kind}")
    targets = [mount.target for mount in mounts]
    if len(targets) != len(set(targets)):
        refusals.append("two mounts share a container path")


def binary_hashes(mounts: Sequence[Mount], commands: Sequence[Prepared]) -> tuple[tuple[str, str], ...] | str:
    """Sha256 of the node binary and each harness entrypoint. Directories are not hashed."""
    rows: list[tuple[str, str]] = []
    for mount in mounts:
        if mount.kind != "runtime" or not mount.source.is_file():
            continue
        digest, problem = file_sha256(mount.source)
        if problem or digest is None:
            return f"harness binary is not readable: {mount.target}"
        rows.append((mount.target, digest))
    for command in commands:
        digest, problem = file_sha256(command.source)
        if problem or digest is None:
            return f"harness binary is not readable: {command.argv0}"
        rows.append((command.harness, digest))
    return tuple(rows)


def toolkit_commit() -> str | None:
    """HEAD of this checkout. The archive apply writes is this commit."""
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        text=True, capture_output=True, check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def local_image_id() -> str | None:
    """The local base image id. A read of the daemon; it does not start a container."""
    proc = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE],
        text=True, capture_output=True, check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def setup_identity(
    image_id: str | None,
    wheel_sha256: str | None,
    pins: Sequence[str],
    hashes: Sequence[tuple[str, str]],
    commit: str,
    mounts: Sequence[Mount],
) -> str:
    """Identity of the inputs. The same inputs rebuild the same setup from scratch."""
    lines = [
        image_id or "", wheel_sha256 or "", commit,
        f"git {GIT_SNAPSHOT} {GIT_SUITE} {GIT_ARCH} {GIT_VERSION} {GIT_SHA256}",
        "python cpython 3.12",
        f"gui {GUI_PUBLISH}",
    ]
    lines.extend(pins)
    lines.extend(f"{name} {digest}" for name, digest in hashes)
    lines.extend(f"{mount.kind} {mount.target}" for mount in sorted(mounts, key=lambda item: item.target))
    lines.extend(row[0] for row in ROWS)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def build_plan(
    wheel: Path, home: Path, env: Mapping[str, str], results: Path, uid: int, gid: int,
    image_id: str | None = None, commit: str | None = None,
) -> Plan:
    """Stat the wheel, binaries and login paths. It does not read a login file."""
    refusals: list[str] = []
    if message := root_user_refusal(uid):
        refusals.append(message)
    return _assemble(wheel, home, env, results, uid, gid, image_id, commit, refusals)


def _assemble(
    wheel: Path, home: Path, env: Mapping[str, str], results: Path, uid: int, gid: int,
    image_id: str | None, commit: str | None, refusals: list[str],
) -> Plan:
    """The plan fields after the root-user check. Missing image or commit is a refusal."""
    resolved_image = image_id if image_id is not None else local_image_id()
    resolved_commit = commit if commit is not None else toolkit_commit()
    refusals.extend(_missing_inputs(resolved_image, resolved_commit))
    wheel_mount, digest = _wheel_mount(wheel, refusals)
    pins = _recorded_pins(wheel, wheel_mount, refusals)
    runtime, lib = _runtime_mounts(env, refusals)
    binaries, commands = _command_mounts(env, lib, refusals)
    credentials = _credential_mounts(home, env, refusals)
    archive_mount = _archive_mount(results, refusals)
    _note_archive(results, refusals)
    mounts = [item for item in (wheel_mount, archive_mount, *runtime, *binaries, *credentials) if item is not None]
    _path_refusals(mounts, refusals)
    ordered = tuple(sorted(mounts, key=lambda item: (item.kind, item.target, os.fspath(item.source))))
    hashed = binary_hashes(ordered, commands)
    if isinstance(hashed, str):
        refusals.append(hashed)
        hashed = ()
    unique = tuple(dict.fromkeys(refusals))
    identity = setup_identity(resolved_image, digest, pins, hashed, resolved_commit or "", ordered)
    return Plan(
        wheel, digest, results, uid, gid, resolved_image, pins, hashed, resolved_commit or "",
        ordered, tuple(commands), unique, identity,
    )


def _missing_inputs(image_id: str | None, commit: str | None) -> tuple[str, ...]:
    rows = []
    if not image_id:
        rows.append("base image id is unknown")
    if not commit:
        rows.append("toolkit commit is unknown")
    return tuple(rows)


def scratch_archive(results: Path) -> Path:
    return results.parent / ARCHIVE_NAME


def archive_marker(results: Path) -> Path:
    return results.parent / MARKER_NAME


def marker_text(digest: str) -> str:
    """The scratch record: the label, then the sha256 of the tar it names."""
    return f"{MARKER_LABEL}\n{digest}\n"


def scratch_digest(results: Path) -> str:
    """Sha256 of the scratch tar. Raises OSError when that tar cannot be read."""
    digest, problem = file_sha256(scratch_archive(results))
    if problem is not None:
        raise OSError(problem)
    return digest or ""


def scratch_marker_matches(results: Path) -> bool:
    """True only when the marker names the sha256 of the tar that is there now."""
    try:
        recorded = archive_marker(results).read_text()
        digest = scratch_digest(results)
    except OSError:
        return False
    return recorded == marker_text(digest)


def archive_refusal(results: Path) -> str | None:
    """Refuse a tar the marker does not name. A missing tar is not a file to protect."""
    if not scratch_archive(results).exists():
        return None
    if scratch_marker_matches(results):
        return None
    return "unrelated toolkit archive"


def _note_archive(results: Path, refusals: list[str]) -> None:
    message = archive_refusal(results)
    if message:
        refusals.append(message)


def _archive_mount(results: Path, refusals: list[str]) -> Mount | None:
    archive = scratch_archive(results)
    if problem := source_problem(archive):
        refusals.append(problem)
        return None
    return Mount("archive", "toolkit", archive, ARCHIVE_TARGET)


def wheel_target(plan: Plan) -> str:
    """Container path of the wheel. It keeps the supplied basename."""
    for mount in plan.mounts:
        if mount.kind == "wheel":
            return mount.target
    return f"{WHEEL_DIR}/{plan.wheel.name}"


def distribution_name(value: str) -> str:
    """PEP 503 name. Case and ``-_.`` separators do not make a second distribution."""
    return re.sub(r"[-_.]+", "-", value).lower()


def local_pin(plan: Plan) -> str | None:
    """The pin whose name is the wheel's own distribution, so apply does not fetch that name."""
    stem = plan.wheel.name[:-4] if plan.wheel.name.endswith(".whl") else plan.wheel.name
    dist = distribution_name(stem.split("-", 1)[0])
    for pin in plan.pins:
        if distribution_name(pin.split("==", 1)[0]) == dist:
            return pin
    return None


def pip_install_argv(plan: Plan) -> tuple[str, ...]:
    """Install the mounted wheel and the other pins. ``--no-deps`` keeps the pins exact."""
    own = local_pin(plan)
    others = tuple(pin for pin in plan.pins if pin != own)
    target = f"{wheel_target(plan)}{gui_extra(plan.wheel)}"
    return ("/opt/venv/bin/pip", "install", "--disable-pip-version-check",
            "--no-cache-dir", "--no-deps", target, *others)


def fresh_build_context(parent: Path) -> Path:
    """A new build directory. An existing ``image-context`` directory is left in place."""
    parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="image-context-", dir=parent))


def created_paths(plan: Plan) -> tuple[tuple[str, str], ...]:
    """Every path apply writes, on the host or in the container."""
    parent = plan.results.parent
    rows = [
        ("build-context", f"{parent}/image-context-<unique> (created at apply; an existing directory is not removed)"),
        ("dockerfile", f"{parent}/image-context-<unique>/Dockerfile"),
        ("toolkit-archive", os.fspath(scratch_archive(plan.results))),
        ("toolkit-marker", os.fspath(archive_marker(plan.results))),
        ("prepared-rows", PREPARED_ROWS),
        ("venv", VENV_DIR),
        ("wheel", wheel_target(plan)),
        ("toolkit", TOOLKIT_DIR),
    ]
    rows.extend((f"wrapper-{command.argv0}", f"{CONTAINER_HOME}/.local/bin/{command.argv0}")
                for command in plan.commands)
    rows.extend((name, f"/opt/harness-rows/apps/{name}") for name in APP_NAMES)
    rows.extend((f"{name}-remote", f"/opt/harness-rows/apps/{name}.git") for name in APP_NAMES)
    return tuple(rows)


def apply_steps(plan: Plan) -> tuple[str, ...]:
    """The apply actions, in order, each naming the path it writes or mounts."""
    parent = plan.results.parent
    archive = scratch_archive(plan.results)
    install = " ".join(pip_install_argv(plan))
    return (
        f"dry-run pip on the host for {plan.wheel.name}; do not start a container or pull an image",
        f"record base image id {plan.image_id or ''} and git {GIT_SNAPSHOT} {GIT_VERSION} {GIT_SHA256}",
        f"create {parent}/image-context-<unique>, write its Dockerfile, build {LOCAL_TAG}, then remove that directory",
        f"refuse {archive} unless its marker names that file's sha256; otherwise git archive {plan.toolkit_commit} to {archive} and write the marker",
        f"docker rm -f {CONTAINER} and start a new container with the mounts below",
        f"extract {ARCHIVE_TARGET} to {TOOLKIT_DIR}",
        "create todo, calculator and notes, each with a bare remote and origin/HEAD",
        f"python -m venv {VENV_DIR} and {install}",
        f"write wrappers under {CONTAINER_HOME}/.local/bin",
        f"write {PREPARED_ROWS}; do not run the rows",
        f"record versions, pins and hashes at {plan.results}",
    )


def prepare_tree_script(root: str) -> str:
    """Extract the toolkit archive when it is present, then create the three app repos."""
    names = " ".join(shlex.quote(name) for name in APP_NAMES)
    return (
        "set -eu\n"
        f"root={shlex.quote(root)}\n"
        'if [ -f "$root/toolkit.tar" ]; then\n'
        '  mkdir -p "$root/toolkit"\n'
        '  tar -xf "$root/toolkit.tar" -C "$root/toolkit"\n'
        "fi\n"
        f"for name in {names}; do\n"
        '  app="$root/apps/$name"\n'
        '  remote="$root/apps/$name.git"\n'
        '  git init --bare "$remote"\n'
        '  git init -b main "$app"\n'
        "  git -C \"$app\" -c user.email=harness-rows@example.com -c user.name=harness-rows \\\n"
        "    commit --allow-empty -m initial\n"
        '  git -C "$app" remote add origin "$remote"\n'
        '  git -C "$app" push -u origin main\n'
        '  git -C "$app" remote set-head origin main\n'
        "done\n"
    )


def render_plan(plan: Plan) -> str:
    """The plan text. Credential lines are paths and a handling sentence, never file contents."""
    lines = [
        "clean-env plan",
        "changes: none",
        "route: fresh container on the host",
        "counts_as: clean environment on the host, not a guest run",
        "guest: none (nothing is installed or logged in on a sandbox guest)",
        f"image: {IMAGE}",
        f"image_id: {plan.image_id or ''}",
        f"local_tag: {LOCAL_TAG}",
        f"container: {CONTAINER}",
        f"container_home: {CONTAINER_HOME} (empty except the read-only login files)",
        f"container_user: {plan.uid}:{plan.gid}",
        f"toolkit_commit: {plan.toolkit_commit}",
        f"git_snapshot: {GIT_SNAPSHOT} {GIT_SUITE} {GIT_ARCH} {GIT_VERSION} {GIT_SHA256}",
        "git_source: snapshot.debian.org only; the live Debian mirror is not configured",
        "python_target: markers for cpython 3.12 on linux; host pip dry-run; no container and no pull",
        f"gui: publish {GUI_PUBLISH}; row command is specy-road gui --host {GUI_BIND} --port {GUI_PORT}; the panel is not started",
        "from_scratch: docker rm -f the container, then a new container and a new virtual environment",
        "image_build: Dockerfile only; no COPY; no login file in the build context; docker commit is not used",
        f"wheel: {plan.wheel}",
        f"wheel_in_container: {wheel_target(plan)}",
        f"wheel_sha256: {plan.wheel_sha256 or ''}",
        f"setup_id: {plan.setup_id}",
        f"results: {plan.results}",
        "results_record: wheel sha256, image id, git snapshot, pins, binary hashes, harness version lines, row ids",
        "results_omit: credential bytes, host environment, guest addresses",
        "dependency_pins:",
    ]
    lines.extend(f"  {pin}" for pin in plan.pins)
    lines.append("binary_sha256:")
    lines.extend(f"  {name}\t{digest}" for name, digest in plan.binary_hashes)
    lines.append("steps:")
    lines.extend(f"  {index}. {step}" for index, step in enumerate(apply_steps(plan), start=1))
    lines.append("created_paths:")
    lines.extend(f"  {kind}\t{path}" for kind, path in created_paths(plan))
    lines.append("mounts:")
    for mount in plan.mounts:
        lines.append(
            f"  {mount.kind}\tro\t{mount.target}\t{mount.source}"
        )
    lines.append("credential_sources:")
    for mount in plan.mounts:
        if mount.kind != "credential":
            continue
        lines.append(
            f"  {mount.harness}\t{mount.source}\t{mount.target}\tro\t"
            "read-only bind; not copied into the image, a log, or the results"
        )
    lines.append("commands:")
    for command in plan.commands:
        node = "node " if command.via_node else ""
        lines.append(f"  {command.harness}\t{command.argv0}\t{node}{command.container_path}")
    lines.append("version_commands:")
    for command in plan.commands:
        lines.append(f"  {command.argv0} --version")
    lines.append("where: this container on the host, never a sandbox guest")
    lines.append("rows:")
    for row_id, cite, action in ROWS:
        lines.append(f"  {row_id}\t{cite}\t{action}\tprepared\tnot-run")
    lines.append("network: not probed by plan mode; see README.md for the feasibility evidence")
    lines.append("firewall: plan mode changes no firewall, network or sandbox setting")
    if plan.refusals:
        lines.append("apply: refused")
        lines.extend(f"  {item}" for item in plan.refusals)
    else:
        lines.append("apply: would build this setup from scratch")
    lines.append("")
    return "\n".join(lines)


def results_text(plan: Plan, versions: Mapping[str, str]) -> str:
    """The host record. Version lines and the wheel hash only; login bytes are not a field."""
    lines = [
        "counts_as: clean environment on the host, not a guest run",
        "guest: none",
        f"wheel_sha256: {plan.wheel_sha256 or ''}",
        f"image_id: {plan.image_id or ''}",
        f"git_snapshot: {GIT_SNAPSHOT} {GIT_VERSION} {GIT_SHA256}",
        f"gui: {GUI_PUBLISH}",
        f"toolkit_commit: {plan.toolkit_commit}",
        f"setup_id: {plan.setup_id}",
        "dependency_pins:",
    ]
    lines.extend(f"  {pin}" for pin in plan.pins)
    lines.append("binary_sha256:")
    lines.extend(f"  {name}: {digest}" for name, digest in plan.binary_hashes)
    lines.append("harness_versions:")
    for harness, _argv0 in HARNESS_COMMANDS:
        lines.append(f"  {harness}: {versions.get(harness, 'not recorded')}")
    lines.append("credential_handling: read-only mounts, contents not recorded")
    lines.append("rows:")
    lines.extend(f"  {row_id}: prepared not-run" for row_id, _cite, _action in ROWS)
    lines.append("")
    return "\n".join(lines)


def docker_run_argv(plan: Plan) -> list[str]:
    """The ``docker run`` that starts the environment. Every mount is read-only."""
    argv = [
        "docker", "run", "-d", "--name", CONTAINER, "--network", "bridge",
        "--user", f"{plan.uid}:{plan.gid}",
        "-p", GUI_PUBLISH,
        "-e", f"HOME={CONTAINER_HOME}",
        "-e", "PYTHONNOUSERSITE=1",
        "-w", "/opt/harness-rows",
    ]
    for mount in plan.mounts:
        argv.extend([
            "--mount",
            f"type=bind,source={mount.source},target={mount.target},readonly",
        ])
    argv.extend([LOCAL_TAG, "sleep", "infinity"])
    return argv


def wrapper_script(command: Prepared) -> str:
    """A container-local launcher. It points at a mount under /opt/harness, not at a login file."""
    if command.via_node:
        return (
            "#!/bin/sh\n"
            "export PATH=\"/opt/harness/node/bin:$PATH\"\n"
            f"exec node {shlex.quote(command.container_path)} \"$@\"\n"
        )
    return f"#!/bin/sh\nexec {shlex.quote(command.container_path)} \"$@\"\n"


def _run(argv: Sequence[str], *, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(argv),
        input=input_text,
        text=True,
        check=True,
    )


def _exec(plan: Plan, *args: str, input_text: str | None = None) -> subprocess.CompletedProcess[str]:
    argv = ["docker", "exec"]
    if input_text is not None:
        argv.append("-i")
    argv.extend([
        "--user", f"{plan.uid}:{plan.gid}",
        "-e", f"HOME={CONTAINER_HOME}", "-e", "PYTHONNOUSERSITE=1", CONTAINER, *args,
    ])
    return _run(argv, input_text=input_text)


def _write_wrappers(plan: Plan) -> None:
    parts = []
    for command in plan.commands:
        path = f"{CONTAINER_HOME}/.local/bin/{command.argv0}"
        body = wrapper_script(command)
        parts.append(f"cat > {shlex.quote(path)} <<'END_WRAPPER'\n{body}END_WRAPPER\nchmod +x {shlex.quote(path)}")
    _exec(plan, "sh", "-c", "\n".join(parts))


def _version_line(plan: Plan, command: Prepared) -> str:
    proc = subprocess.run(
        ["docker", "exec", "--user", f"{plan.uid}:{plan.gid}",
         "-e", f"HOME={CONTAINER_HOME}", CONTAINER, command.argv0, "--version"],
        text=True,
        capture_output=True,
        check=False,
    )
    first = (proc.stdout or "").splitlines()
    line = (first[0] if first else "").strip()[:200]
    if proc.returncode != 0:
        return f"exit {proc.returncode}"
    return line or "exit 0"


def mark_scratch_archive(results: Path) -> None:
    """Record the sha256 of the scratch tar this script just wrote."""
    archive_marker(results).write_text(marker_text(scratch_digest(results)))


def _apply_preflight(plan: Plan) -> str | None:
    if local_image_id() != plan.image_id:
        return "base image id changed"
    return None


def _apply_refusal(plan: Plan) -> str | None:
    """Why apply must stop. An image id that moved is the same kind of stop as a plan refusal."""
    if plan.refusals:
        return "\n".join(plan.refusals)
    return _apply_preflight(plan)


def _build_local_image(plan: Plan) -> None:
    """Build from a new directory and remove that directory. A pre-existing one is not removed."""
    context = fresh_build_context(plan.results.parent)
    try:
        (context / "Dockerfile").write_text(dockerfile_text(plan.uid, plan.gid, plan.image_id or ""))
        _run(["docker", "build", "-t", LOCAL_TAG, os.fspath(context)])
    finally:
        shutil.rmtree(context)


def apply_plan(plan: Plan) -> int:
    """Build the environment from scratch. Refusals return before any docker call."""
    refusal = _apply_refusal(plan)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    archive = scratch_archive(plan.results)
    try:
        _build_local_image(plan)
        _run(["git", "archive", "--format=tar", "-o", os.fspath(archive), plan.toolkit_commit])
        mark_scratch_archive(plan.results)
        subprocess.run(["docker", "rm", "-f", CONTAINER], check=False)
        _run(docker_run_argv(plan))
        _exec(plan, "sh", "-c", prepare_tree_script(WHEEL_DIR))
        _exec(plan, "python", "-m", "venv", VENV_DIR)
        _exec(plan, *pip_install_argv(plan))
        _write_wrappers(plan)
        versions = {command.harness: _version_line(plan, command) for command in plan.commands}
        row_list = "".join(f"{row_id}\tprepared\tnot-run\n" for row_id, _cite, _action in ROWS)
        _exec(plan, "sh", "-c", "cat > /opt/harness-rows/prepared-rows.txt", input_text=row_list)
        plan.results.parent.mkdir(parents=True, exist_ok=True)
        plan.results.write_text(results_text(plan, versions))
    except (OSError, subprocess.CalledProcessError) as exc:
        subprocess.run(["docker", "rm", "-f", CONTAINER], check=False)
        print(f"apply failed: {exc.__class__.__name__}", file=sys.stderr)
        return 1
    return 0


def default_results() -> Path:
    proc = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit("not in a git checkout; pass --results")
    return Path(proc.stdout.strip()) / RESULTS_NAME


def self_check() -> int:
    """Plan twice against a fake home and binaries. A login canary must not appear, and docker must not run."""
    root = Path(tempfile.mkdtemp(prefix="harness-rows-check-"))
    try:
        return _self_check_tree(root)
    finally:
        shutil.rmtree(root)


def _self_check_tree(root: Path) -> int:
    home, env, wheel = _fixture(root)
    marker = root / "docker-was-run"
    results = root / "setup.txt"
    env["PATH"] = os.fspath(root / "bin") + os.pathsep + env.get("PATH", "")
    _plant_docker_trap(root / "bin" / "docker", marker)
    plan = build_plan(wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    first = render_plan(plan)
    second = render_plan(build_plan(
        wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture"))
    problems = _check_plan(plan, first, second, results, marker)
    problems.extend(_check_guards(home, env, results, marker, wheel))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("self-check: two plans match")
    print("self-check: credential bytes were not read")
    print("self-check: docker was not invoked")
    print("self-check: a credential directory, an unreadable wheel, a bad mount path and root are refused")
    print("self-check: the wheel basename is preserved and a renamed wheel is refused")
    print("self-check: the setup id changes with the image id and the harness bytes")
    print("self-check: plan lists the build context, wrappers, prepared rows and workspaces")
    print("self-check: cased names, the gui extra, host resolution and a unique build context")
    print("self-check: an earlier image-build failure stops")
    print("self-check: an unmarked archive is refused in the plan, and a hash-matched archive is not")
    print("self-check: a leftover marker does not authorize a different archive")
    return 0


def _plant_docker_trap(path: Path, marker: Path) -> None:
    path.write_text(f"#!/bin/sh\ntouch {shlex.quote(os.fspath(marker))}\nexit 99\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _fixture(root: Path) -> tuple[Path, dict[str, str], Path]:
    home = root / "home"
    prefix = root / "prefix"
    claude = prefix / "lib" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude"
    codex = prefix / "lib" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    node = prefix / "bin" / "node"
    agent = root / "cursor" / "versions" / "testver" / "cursor-agent"
    for path in (claude, codex, node, agent):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    (prefix / "lib" / "libnode.so").write_text("lib")
    canary = "CANARY-SECRET-DO-NOT-LEAK"
    for relative in (".claude/.credentials.json", ".codex/auth.json", ".config/cursor/auth.json"):
        target = home / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(canary)
        target.chmod(0o000)
    bindir = root / "bin"
    bindir.mkdir()
    for name, source in (("claude", claude), ("codex", codex), ("agent", agent), ("node", node)):
        (bindir / name).symlink_to(source)
    wheel = root / "example_harness_rows-0.0.0-py3-none-any.whl"
    wheel.write_bytes(_minimal_wheel())
    env = {"PATH": os.fspath(bindir), "HOME": os.fspath(home)}
    return home, env, wheel


def _minimal_wheel(
    name: str = "example-harness-rows", version: str = "0.0.0", extra: str = "",
) -> bytes:
    """A wheel whose basename pip accepts. ``extra`` is appended to METADATA."""
    dist = f"{distribution_name(name).replace('-', '_')}-{version}.dist-info"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            f"{dist}/WHEEL",
            "Wheel-Version: 1.0\nGenerator: clean-env\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        archive.writestr(
            f"{dist}/METADATA",
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n{extra}",
        )
        archive.writestr(f"{dist}/RECORD", "")
    return buffer.getvalue()


def _check_plan(plan: Plan, first: str, second: str, results: Path, marker: Path) -> list[str]:
    problems = []
    if first != second:
        problems.append("plans differ")
    if "CANARY-SECRET-DO-NOT-LEAK" in first or "CANARY-SECRET-DO-NOT-LEAK" in results_text(plan, {}):
        problems.append("credential bytes appeared in the plan or the results text")
    if plan.refusals:
        problems.append("fixture plan was refused")
    if results.exists() or marker.exists():
        problems.append("plan wrote results or invoked docker")
    rendered = dockerfile_text(1000, 1000, plan.image_id or "")
    if (
        "COPY " in rendered or "\nADD " in rendered or GIT_SHA256 not in rendered
        or "deb.debian.org" in rendered or "&& { getent group" not in rendered
    ):
        problems.append("dockerfile copies files or does not pin the git deb")
    argv = " ".join(docker_run_argv(plan))
    if argv.count("readonly") != len(plan.mounts) or "commit" in argv:
        problems.append("a mount is not read-only")
    if "CANARY-SECRET-DO-NOT-LEAK" in argv:
        problems.append("credential bytes appeared on the docker command")
    for row_id, _cite, _action in ROWS:
        if row_id not in first:
            problems.append(f"missing row {row_id}")
    if "docker rm -f" not in first or "guest: none" not in first:
        problems.append("plan does not say from-scratch or no guest")
    kinds = {mount.kind for mount in plan.mounts}
    if kinds != {"wheel", "runtime", "binary", "credential", "archive"}:
        problems.append("mount kinds are incomplete")
    problems.extend(_plan_gaps(plan, first))
    if any(mount.kind == "credential" and mount.source.is_dir() for mount in plan.mounts):
        problems.append("a credential mount is a directory")
    if not any(command.container_path.startswith(NODE_LIB_TARGET + "/") for command in plan.commands):
        problems.append("a harness binary inside the node prefix was mounted separately")
    return problems


def _check_guards(
    home: Path, env: Mapping[str, str], results: Path, marker: Path, wheel: Path,
) -> list[str]:
    problems = []
    spaced = source_problem(Path("a b"))
    if source_problem(Path("a,b")) is None or spaced is None or root_user_refusal(0) is None or root_user_refusal(1000):
        problems.append("path or root guard did not fire")
    bad_home = home.parent / "bad-home"
    for relative in (".claude/.credentials.json", ".config/cursor/auth.json"):
        target = bad_home / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("not-a-login")
    directory = bad_home / ".codex" / "auth.json"
    directory.parent.mkdir(parents=True, exist_ok=True)
    directory.mkdir()
    refused = build_plan(
        wheel, bad_home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    captured = io.StringIO()
    with contextlib.redirect_stderr(captured):
        refused_code = apply_plan(refused)
    if refused_code != 2 or "directory" not in captured.getvalue() or marker.exists():
        problems.append("a directory credential was not refused before docker")
    blocked = home.parent / "blocked_wheel-0.0.0-py3-none-any.whl"
    blocked.write_bytes(_minimal_wheel())
    blocked.chmod(0o000)
    unreadable = build_plan(
        blocked, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    if "wheel is not readable" not in unreadable.refusals:
        problems.append("an unreadable wheel was not refused")
    problems.extend(_check_identity_cases(home, env, results, wheel))
    problems.extend(_check_repos(home.parent))
    problems.extend(_check_names_and_context(home, env, results, wheel))
    problems.extend(_check_fail_closed(home, results))
    problems.extend(_check_archive_rule(home, env, results, wheel))
    problems.extend(_check_stale_marker(home, env, results, wheel))
    return problems


def _plan_gaps(plan: Plan, first: str) -> list[str]:
    """Basename, pin and created-path lines the plan must show."""
    problems = []
    target = wheel_target(plan)
    if not target.endswith(plan.wheel.name) or target.endswith("wheel.whl"):
        problems.append("wheel basename was not preserved")
    if "example-harness-rows==0.0.0" not in plan.pins:
        problems.append("dependency pin is missing")
    labels = ("image-context", "prepared-rows.txt", ".local/bin/claude", "toolkit.tar",
              "/opt/harness-rows/apps/notes", "/opt/harness-rows/toolkit", GUI_PUBLISH, GIT_SHA256)
    missing = [label for label in labels if label not in first]
    if missing:
        problems.append("plan omits " + ", ".join(missing))
    return problems


def _check_identity_cases(
    home: Path, env: Mapping[str, str], results: Path, wheel: Path,
) -> list[str]:
    """A renamed wheel is refused, and the setup id follows the image id and the harness bytes."""
    problems = []
    renamed = home.parent / "wheel.whl"
    renamed.write_bytes(_minimal_wheel())
    invalid = build_plan(
        renamed, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    if "wheel filename is not a wheel name" not in invalid.refusals:
        problems.append("a renamed wheel was accepted")
    if wheel_target(invalid).endswith("wheel.whl") is False:
        problems.append("refused wheel hid its basename")
    before = build_plan(
        wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    moved = build_plan(
        wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:other")
    if before.setup_id == moved.setup_id:
        problems.append("setup id ignored the image id")
    node = home.parent / "prefix" / "bin" / "node"
    node.write_text("#!/bin/sh\nexit 1\n")
    changed = build_plan(
        wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    if changed.setup_id == before.setup_id:
        problems.append("setup id ignored a harness binary change")
    return problems


def _check_repos(root: Path) -> list[str]:
    """The workspace script creates three git repos with origin/HEAD, without docker."""
    work = root / "workspaces"
    script = prepare_tree_script(os.fspath(work))
    proc = subprocess.run(["sh", "-c", script], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return ["workspace script failed"]
    problems = []
    for name in APP_NAMES:
        head = subprocess.run(
            ["git", "-C", os.fspath(work / "apps" / name), "rev-parse", "--abbrev-ref", "origin/HEAD"],
            capture_output=True, text=True, check=False,
        )
        if head.stdout.strip() != "origin/main":
            problems.append(f"{name} has no origin/HEAD")
    return problems


def _check_names_and_context(
    home: Path, env: Mapping[str, str], results: Path, wheel: Path,
) -> list[str]:
    """Cased names, the gui extra, host resolution, and a unique build context."""
    problems = []
    cased = home.parent / "Specy_Road-1.0.0-py3-none-any.whl"
    cased.write_bytes(_minimal_wheel("specy-road", "1.0.0"))
    plan = build_plan(cased, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    install = pip_install_argv(plan)
    if local_pin(plan) != "specy-road==1.0.0" or "specy-road==1.0.0" in install:
        problems.append("a cased wheel name was also fetched from the index")
    gui = home.parent / "example_harness_rows-0.0.1-py3-none-any.whl"
    gui.write_bytes(_minimal_wheel("example-harness-rows", "0.0.1", "Provides-Extra: gui\n"))
    if not pin_argv(gui)[-1].endswith("[gui]") or not pip_install_argv(build_plan(
        gui, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture",
    ))[-1].endswith("[gui]"):
        problems.append("the gui extra was not requested")
    needed = home.parent / "example_harness_rows-0.0.2-py3-none-any.whl"
    needed.write_bytes(_minimal_wheel(
        "example-harness-rows", "0.0.2",
        'Requires-Dist: packaging>=24; python_version >= "3.12"\n'
        'Requires-Dist: importlib-metadata>=4; python_version < "3.12"\n'
        'Requires-Dist: fastapi>=0.115; extra == "gui"\n',
    ))
    chosen = selected_requirements(needed)
    command = pin_argv(needed, chosen if isinstance(chosen, tuple) else ())
    joined = " ".join(command)
    if (
        chosen != ("packaging>=24",)
        or command[0] != sys.executable
        or "docker" in joined
        or "pull" in joined
    ):
        problems.append("dependency pins started a container or used the host marker")
    if pin_argv(wheel)[0] != sys.executable:
        problems.append("a wheel with no dependencies started a container")
    parent = home.parent / "context-parent"
    existing = parent / "image-context"
    existing.mkdir(parents=True)
    (existing / "keep").write_text("keep")
    created = fresh_build_context(parent)
    if created == existing or not (existing / "keep").exists():
        problems.append("build context reused an existing directory")
    shutil.rmtree(created)
    if not (existing / "keep").exists():
        problems.append("removing the new context removed the existing directory")
    return problems


def _check_fail_closed(home: Path, results: Path) -> list[str]:
    """An earlier shell failure is not saved by the group fallback, and an archive is kept."""
    problems = []
    masked = subprocess.run(
        ["sh", "-c", "false && true || true && printf continues"],
        capture_output=True, text=True, check=False,
    )
    stopped = subprocess.run(
        ["sh", "-c", "false && { true || true; } && printf continues"],
        capture_output=True, text=True, check=False,
    )
    group_fails = subprocess.run(
        ["sh", "-c", "true && { false || false; } && printf continues"],
        capture_output=True, text=True, check=False,
    )
    if masked.returncode != 0 or stopped.returncode == 0 or "continues" in (stopped.stdout or ""):
        problems.append("an earlier failure was masked by the group fallback")
    if group_fails.returncode == 0 or "continues" in (group_fails.stdout or ""):
        problems.append("a failed group fallback did not stop the build")
    return problems


def _check_archive_rule(
    home: Path, env: Mapping[str, str], results: Path, wheel: Path,
) -> list[str]:
    """An unmarked tar is refused in the plan. A marked tar is the next scratch apply."""
    problems = []
    archive = scratch_archive(results)
    archive.write_text("keep")
    refused = build_plan(wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    text = render_plan(refused)
    if (
        archive_refusal(results) != "unrelated toolkit archive"
        or archive.read_text() != "keep"
        or "unrelated toolkit archive" not in text
        or "apply: refused" not in text
    ):
        problems.append("an unmarked toolkit archive was not shown in the plan")
    archive_marker(results).write_text(marker_text(scratch_digest(results)))
    allowed = build_plan(wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    if archive_refusal(results) is not None or "unrelated toolkit archive" in render_plan(allowed):
        problems.append("a marked toolkit archive blocked a second apply")
    archive.unlink()
    archive_marker(results).unlink()
    missing = home.parent / "no-archive" / "setup.txt"
    if archive_refusal(missing) is not None:
        problems.append("a missing toolkit archive was refused")
    return problems


def _check_stale_marker(
    home: Path, env: Mapping[str, str], results: Path, wheel: Path,
) -> list[str]:
    """A marker for a removed tar does not authorize a different file at that path."""
    problems = []
    archive = scratch_archive(results)
    archive.write_text("keep")
    archive_marker(results).write_text(marker_text(scratch_digest(results)))
    archive.unlink()
    if archive_refusal(results) is not None:
        problems.append("a leftover marker with no tar was a refusal")
    archive.write_text("other")
    refused = build_plan(wheel, home, env, results, uid=1000, gid=1000, image_id="sha256:fixture")
    text = render_plan(refused)
    if (
        archive_refusal(results) != "unrelated toolkit archive"
        or archive.read_text() != "other"
        or "unrelated toolkit archive" not in text
        or "apply: refused" not in text
    ):
        problems.append("a stale scratch marker authorized a different archive")
    archive.unlink()
    archive_marker(results).unlink()
    return problems


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, help="path to the wheel to install")
    parser.add_argument("--plan", action="store_true", help="print the plan and change nothing (the default)")
    parser.add_argument("--apply", action="store_true", help="build the container from scratch")
    parser.add_argument("--self-check", action="store_true", help="run the plan-mode checks against a fake home")
    parser.add_argument("--results", type=Path, help="where apply writes the setup record")
    parser.add_argument("--home", type=Path, help="home whose login files are lent; default is $HOME")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_check:
        return self_check()
    if args.plan and args.apply:
        print("pass only one of --plan and --apply", file=sys.stderr)
        return 2
    if args.wheel is None:
        print("pass --wheel PATH", file=sys.stderr)
        return 2
    home = args.home if args.home is not None else Path.home()
    results = args.results if args.results is not None else default_results()
    plan = build_plan(args.wheel, home, os.environ, results, os.geteuid(), os.getegid())
    if args.apply:
        return apply_plan(plan)
    sys.stdout.write(render_plan(plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
