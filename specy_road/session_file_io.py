"""Read and write the versioned YAML session files under ``work/``.

The milestone rollup session (``work/.milestone-session.yaml``) and the
per-task ``on_complete`` sessions (``work/.on-complete-<NODE_ID>.yaml``) share
one shape: a YAML mapping whose ``version`` key names its format. Each module
keeps its own fields and checks; this one writes the file and reads it back.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from specy_road.fs_atomic import read_text_exact


class _SessionDumper(yaml.Dumper):
    """``yaml.Dumper`` that writes U+0085 escaped, so a value holding it loads back unchanged."""


def _represent_str(dumper: yaml.Dumper, value: str) -> yaml.ScalarNode:
    # allow_unicode writes U+0085 raw, and the loader reads a raw one as a line break;
    # a double-quoted scalar escapes it as \N. Other text keeps the default style.
    style = '"' if "\x85" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_SessionDumper.add_representer(str, _represent_str)


def dump_session_yaml(doc: dict[str, Any]) -> str:
    """``doc`` as block YAML, keys in order, non-ASCII text unescaped except U+0085."""
    return yaml.dump(doc, Dumper=_SessionDumper, default_flow_style=False, allow_unicode=True, sort_keys=False)


def write_session_file(path: Path, version: int, fields: dict[str, Any]) -> None:
    """Write ``{"version": version, **fields}`` to ``path`` as block YAML, keys in order.

    The parent directory is created when missing.
    """
    doc = {"version": version, **fields}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_session_yaml(doc), encoding="utf-8", newline="")


def read_session_file(path: Path, version: int) -> dict[str, Any] | None:
    """The mapping in ``path`` when it parses and its ``version`` is ``version``; else ``None``.

    A missing, unreadable or malformed file, or one written in another format
    version, reads as no session.
    """
    if not path.is_file():
        return None
    try:
        raw = yaml.safe_load(read_text_exact(path))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(raw, dict) or raw.get("version") != version:
        return None
    return raw
