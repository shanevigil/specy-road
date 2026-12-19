"""Running specy-road older than the project's recorded minimum."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from specy_road import __version__
from specy_road.managed_block import HTML_COMMENT, render_block
from specy_road.agents_md_block import AGENTS_MD, render_agents_lines
from tests.support.cli import run_cli


def _write_manifest(root: Path, version: str) -> None:
    path = root / ".specyrd" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"specyrd_version": version, "project_root": "."}), encoding="utf-8")


def _write_agents_block(root: Path, *, written_by: str | None = None, minimum: str | None = None) -> None:
    lines = render_agents_lines()
    block = render_block(lines, style=HTML_COMMENT)
    if written_by is not None:
        block = block.replace(f"Written by specy-road {__version__}", f"Written by specy-road {written_by}", 1)
    if minimum is not None:
        block = block.replace(f"(minimum {__version__})", f"(minimum {minimum})")
    (root / AGENTS_MD).write_text(f"# Agents\n\n{block}\n", encoding="utf-8")


def _cli(*args: str) -> subprocess.CompletedProcess[str]:
    return run_cli([*args])


def _recorded_newer_than_running() -> str:
    """A recorded version the skew check treats as newer than ``__version__``.

    A pre-release keeps the same release line with a higher rc (``0.3.1rc67`` ->
    ``0.3.1rc68``). A final uses the next patch's rc1 (``0.3.1`` -> ``0.3.2rc1``),
    which the check's sort key ranks above the final; ``.post1`` does not match
    that key.
    """
    running = __version__.split("+", 1)[0]
    lower = running.lower()
    for marker in ("rc", "b", "a"):
        stem, found, number = lower.partition(marker)
        if found and number.isdigit() and stem.replace(".", "").isdigit():
            return f"{running[:len(stem)]}{running[len(stem):len(stem) + len(marker)]}{int(number) + 1}"
    parts = running.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts) + "rc1"


@pytest.mark.parametrize(
    ("recorded", "equals"),
    [("99.0.0", False), (_recorded_newer_than_running(), True)],
    ids=["final-space", "prerelease-equals"],
)
def test_warns_when_the_running_version_is_older_than_the_manifest(
    tmp_path: Path, recorded: str, equals: bool
) -> None:
    _write_manifest(tmp_path, recorded)
    root = [f"--repo-root={tmp_path}"] if equals else ["--repo-root", str(tmp_path)]

    proc = _cli("validate", *root, "--help")

    assert proc.returncode == 0
    assert proc.stderr.count("older install earlier on PATH") == 1
    assert f"specy-road {__version__} is running but this project was upgraded to {recorded}" in proc.stderr


def test_warns_when_the_minimum_is_newer_than_written_by_and_the_manifest(tmp_path: Path) -> None:
    _write_manifest(tmp_path, "0.0.1")
    _write_agents_block(tmp_path, written_by=__version__, minimum="99.0.0")

    proc = _cli("validate", "--repo-root", str(tmp_path), "--help")

    assert proc.returncode == 0
    assert f"upgraded to 99.0.0 ({AGENTS_MD})" in proc.stderr
    assert proc.stderr.count("older install earlier on PATH") == 1


@pytest.mark.parametrize(
    "manifest_bytes",
    [None, b"", b"{", b"\xff"],
    ids=["missing", "empty", "invalid-json", "non-utf8"],
)
def test_unreadable_manifest_still_warns_from_agents_md(
    tmp_path: Path, manifest_bytes: bytes | None
) -> None:
    if manifest_bytes is not None:
        path = tmp_path / ".specyrd" / "manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(manifest_bytes)
    _write_agents_block(tmp_path, written_by=__version__, minimum="99.0.0")

    proc = _cli("validate", "--repo-root", str(tmp_path), "--help")

    assert proc.returncode == 0
    assert f"upgraded to 99.0.0 ({AGENTS_MD})" in proc.stderr
    assert proc.stderr.count("older install earlier on PATH") == 1


def test_unreadable_agents_md_still_warns_from_the_manifest(tmp_path: Path) -> None:
    _write_manifest(tmp_path, "99.0.0")
    (tmp_path / AGENTS_MD).write_bytes(b"\xff")

    proc = _cli("validate", "--repo-root", str(tmp_path), "--help")

    assert proc.returncode == 0
    assert "upgraded to 99.0.0 (.specyrd/manifest.json)" in proc.stderr
    assert proc.stderr.count("older install earlier on PATH") == 1


@pytest.mark.parametrize("recorded", [__version__, "0.0.1"])
def test_silent_when_running_matches_the_recorded_version(
    tmp_path: Path, recorded: str
) -> None:
    """A recorded version equal to or older than the running one stays silent."""
    _write_manifest(tmp_path, recorded)

    proc = _cli("validate", "--repo-root", str(tmp_path), "--help")

    assert proc.returncode == 0
    assert "older install earlier on PATH" not in proc.stderr


def test_doctor_emits_the_skew_warning(tmp_path: Path) -> None:
    _write_manifest(tmp_path, "99.0.0")

    proc = _cli("doctor", "--repo-root", str(tmp_path))

    assert proc.returncode != 0
    assert proc.stderr.count("older install earlier on PATH") == 1


def test_upgrade_does_not_warn_to_run_itself_when_the_agents_block_is_older(tmp_path: Path) -> None:
    _write_agents_block(tmp_path, written_by="0.0.1")
    warning = (
        f"AGENTS.md block written by specy-road 0.0.1, "
        f"running {__version__}; run `specy-road upgrade`."
    )

    upgrade = _cli("upgrade", "--repo-root", str(tmp_path), "--help")
    validate = _cli("validate", "--repo-root", str(tmp_path), "--help")

    assert upgrade.returncode == 0
    assert warning not in upgrade.stderr
    assert validate.returncode == 0
    assert warning in validate.stderr
