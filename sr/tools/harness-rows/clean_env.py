#!/usr/bin/env python3
"""A clean host environment for the pre-release harness rows.

Plan mode prints every step, mount and credential source and changes nothing.
Apply builds a fresh container from a wheel, mounts harness binaries without
their state, and bind-mounts each login file read-only. It does not copy a
login into an image, a log or the results, and it never talks to a sandbox guest.
The rows are prepared and not run. Apply is for after the maintainer has
approved a plan; this file does not approve itself.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

IMAGE = "python:3.12-slim"
LOCAL_TAG = "harness-rows-clean:local"
CONTAINER = "harness-rows-clean"
WHEEL_TARGET = "/opt/harness-rows/wheel.whl"
NODE_BIN_TARGET = "/opt/harness/node/bin/node"
NODE_LIB_TARGET = "/opt/harness/node/lib"
CONTAINER_HOME = "/home/harness"
RESULTS_NAME = Path("sr") / "work" / "harness-rows-clean" / "setup.txt"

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
    ("S6.8", "sandbox runbook section 6", "brainstorm panel"),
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


@dataclass(frozen=True)
class Plan:
    """A complete plan. ``refusals`` block apply; plan mode still prints them."""

    wheel: Path
    wheel_sha256: str | None
    results: Path
    uid: int
    gid: int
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


def dockerfile_text(uid: int, gid: int) -> str:
    """An image skeleton. It has no COPY and no login; the host uid owns the empty home."""
    return (
        f"FROM {IMAGE}\n"
        f"RUN getent group {gid} >/dev/null || groupadd --gid {gid} harness \\\n"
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
        commands.append(Prepared(harness, argv0, placed, harness == "codex"))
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
    return Mount("wheel", "", wheel.resolve(), WHEEL_TARGET), digest


def _path_refusals(mounts: Sequence[Mount], refusals: list[str]) -> None:
    for mount in mounts:
        problem = source_problem(mount.source)
        if problem:
            refusals.append(f"{problem}: {mount.kind}")
    targets = [mount.target for mount in mounts]
    if len(targets) != len(set(targets)):
        refusals.append("two mounts share a container path")


def setup_identity(wheel_sha256: str | None, mounts: Sequence[Mount]) -> str:
    """Identity of the construction. A second from-scratch apply with the same wheel repeats it."""
    lines = [IMAGE, wheel_sha256 or ""]
    lines.extend(f"{mount.kind} {mount.target}" for mount in sorted(mounts, key=lambda item: item.target))
    lines.extend(row[0] for row in ROWS)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def build_plan(wheel: Path, home: Path, env: Mapping[str, str], results: Path, uid: int, gid: int) -> Plan:
    """Stat the wheel, binaries and login paths. It does not read a login file."""
    refusals: list[str] = []
    if message := root_user_refusal(uid):
        refusals.append(message)
    wheel_mount, digest = _wheel_mount(wheel, refusals)
    runtime, lib = _runtime_mounts(env, refusals)
    binaries, commands = _command_mounts(env, lib, refusals)
    credentials = _credential_mounts(home, env, refusals)
    mounts = [item for item in (wheel_mount, *runtime, *binaries, *credentials) if item is not None]
    _path_refusals(mounts, refusals)
    ordered = tuple(sorted(mounts, key=lambda item: (item.kind, item.target, os.fspath(item.source))))
    unique = tuple(dict.fromkeys(refusals))
    return Plan(wheel, digest, results, uid, gid, ordered, tuple(commands), unique, setup_identity(digest, ordered))


def render_plan(plan: Plan) -> str:
    """The plan text. Credential lines are paths and a handling sentence, never file contents."""
    lines = [
        "clean-env plan",
        "changes: none",
        "route: fresh container on the host",
        "counts_as: clean environment on the host, not a guest run",
        "guest: none (nothing is installed or logged in on a sandbox guest)",
        f"image: {IMAGE}",
        f"local_tag: {LOCAL_TAG}",
        f"container: {CONTAINER}",
        f"container_home: {CONTAINER_HOME} (empty except the read-only login files)",
        f"container_user: {plan.uid}:{plan.gid}",
        "from_scratch: docker rm -f the container, then a new container and a new virtual environment",
        "image_build: Dockerfile only; no COPY; no login file in the build context; docker commit is not used",
        f"wheel: {plan.wheel}",
        f"wheel_sha256: {plan.wheel_sha256 or ''}",
        f"setup_id: {plan.setup_id}",
        f"results: {plan.results}",
        "results_record: wheel sha256, setup id, harness version lines, row ids",
        "results_omit: credential bytes, host environment, guest addresses",
        "steps:",
        "  1. hash the wheel",
        "  2. resolve harness binaries and login files (stat only)",
        "  3. build the local image from the skeleton Dockerfile",
        "  4. remove any existing harness-rows-clean container",
        "  5. start a new container with the read-only mounts below and a clean environment",
        "  6. create a virtual environment and pip install only the mounted wheel",
        "  7. record harness version lines and the wheel sha256",
        "  8. write the prepared-row list; do not run the rows",
        "mounts:",
    ]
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
        f"setup_id: {plan.setup_id}",
        "harness_versions:",
    ]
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


def apply_plan(plan: Plan) -> int:
    """Build the environment from scratch. Refusals return before any docker call."""
    if plan.refusals:
        for item in plan.refusals:
            print(item, file=sys.stderr)
        return 2
    context = Path(tempfile.mkdtemp(prefix="harness-rows-image-"))
    try:
        try:
            (context / "Dockerfile").write_text(dockerfile_text(plan.uid, plan.gid))
            _run(["docker", "build", "-t", LOCAL_TAG, os.fspath(context)])
        finally:
            shutil.rmtree(context)
        subprocess.run(["docker", "rm", "-f", CONTAINER], check=False)
        _run(docker_run_argv(plan))
        _exec(plan, "python", "-m", "venv", "/opt/venv")
        _exec(plan, "/opt/venv/bin/pip", "install", "--disable-pip-version-check", "--no-cache-dir", WHEEL_TARGET)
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
    plan = build_plan(wheel, home, env, results, uid=1000, gid=1000)
    first = render_plan(plan)
    second = render_plan(build_plan(wheel, home, env, results, uid=1000, gid=1000))
    problems = _check_plan(plan, first, second, results, marker)
    problems.extend(_check_guards(home, env, results, marker))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("self-check: two plans match")
    print("self-check: credential bytes were not read")
    print("self-check: docker was not invoked")
    print("self-check: a credential directory, an unreadable wheel, a bad mount path and root are refused")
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
    wheel = root / "candidate.whl"
    wheel.write_bytes(b"wheel-bytes")
    env = {"PATH": os.fspath(bindir), "HOME": os.fspath(home)}
    return home, env, wheel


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
    rendered = dockerfile_text(1000, 1000)
    if "COPY " in rendered or "\nADD " in rendered:
        problems.append("dockerfile copies files")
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
    if kinds != {"wheel", "runtime", "binary", "credential"}:
        problems.append("mount kinds are incomplete")
    if any(mount.kind == "credential" and mount.source.is_dir() for mount in plan.mounts):
        problems.append("a credential mount is a directory")
    if not any(command.container_path.startswith(NODE_LIB_TARGET + "/") for command in plan.commands):
        problems.append("a harness binary inside the node prefix was mounted separately")
    return problems


def _check_guards(home: Path, env: Mapping[str, str], results: Path, marker: Path) -> list[str]:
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
    refused = build_plan(home.parent / "candidate.whl", bad_home, env, results, uid=1000, gid=1000)
    captured = io.StringIO()
    with contextlib.redirect_stderr(captured):
        refused_code = apply_plan(refused)
    if refused_code != 2 or "directory" not in captured.getvalue() or marker.exists():
        problems.append("a directory credential was not refused before docker")
    blocked = home.parent / "blocked.whl"
    blocked.write_bytes(b"x")
    blocked.chmod(0o000)
    unreadable = build_plan(blocked, home, env, results, uid=1000, gid=1000)
    if "wheel is not readable" not in unreadable.refusals:
        problems.append("an unreadable wheel was not refused")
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
