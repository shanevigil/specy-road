"""Tests for milestone session file IO."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.line_breaks import BREAKS

from specy_road.milestone_session import (
    read_milestone_session,
    rollup_branch_for_codename,
    write_milestone_session,
)


# BREAKS quotes the whole value; U+0085 alone is the value the default dump wrote raw (read back as a space).
@pytest.mark.parametrize("remote", ["origin", BREAKS, "a\x85b", "a\u2028b", "a\u2029b"])
def test_write_read_roundtrip(tmp_path: Path, remote: str) -> None:
    p = tmp_path / "work" / ".milestone-session.yaml"
    write_milestone_session(
        p,
        parent_node_id="M7",
        parent_codename="my-ms",
        integration_branch="dev",
        remote=remote,
    )
    ms = read_milestone_session(p)
    assert ms is not None
    assert ms.parent_node_id == "M7"
    assert ms.parent_codename == "my-ms"
    assert ms.rollup_branch == "feature/rm-my-ms"
    assert ms.integration_branch == "dev"
    assert ms.remote == remote


def test_read_rejects_rollup_mismatch(tmp_path: Path) -> None:
    p = tmp_path / ".milestone-session.yaml"
    p.write_text(
        "version: 1\n"
        "parent_node_id: M7\n"
        "parent_codename: a\n"
        "rollup_branch: feature/rm-wrong\n"
        "integration_branch: dev\n"
        "remote: origin\n",
        encoding="utf-8",
    )
    assert read_milestone_session(p) is None


def test_rollup_branch_for_codename() -> None:
    assert rollup_branch_for_codename("x-y") == "feature/rm-x-y"
