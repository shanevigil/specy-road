"""``review delegate`` builds the review packet it needs (M15.17).

``prompt --role reviewer`` reads ``work/reviews/<NODE_ID>/PACKET.md`` and refuses when it is missing. Before
starting a reviewer, :func:`ensure_packet` builds that packet (``review-packet <NODE_ID>``, :func:`build_packet`) when
the cached packet lacks the current committed acceptance section or names another commit.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from specy_road import safe_write
from specy_road.bundled_scripts.review_packet import build_packet, packet_acceptance
from specy_road.review_gate import FULL_MARK
from specy_road.review_files import PACKET_NAME, project_of, reviews_dir
from specy_road.review_target import ReviewTarget, same_commit

_COMMIT = re.compile(r"\*\*Commit under review:\*\*\s*`([0-9a-fA-F]{7,64})`")


def packet_commit(text: str) -> str | None:
    """The commit a packet's header names as under review, or ``None``."""
    m = _COMMIT.search(text)
    return m.group(1) if m else None


def ensure_packet(repo_root: Path, t: ReviewTarget, ref: str | None) -> Path | None:
    """Rebuild a missing or stale packet and return its path; return None for a current packet."""
    path = reviews_dir(repo_root, t.node_id) / PACKET_NAME
    safe_write.check(project_of(path), path)   # a symlink at the node directory, reviews or work refuses first
    full = False
    if path.is_file():
        cached = path.read_text(encoding="utf-8", errors="replace")
        named = packet_commit(cached)
        if same_commit(repo_root, named, t.commit):
            heading, *body = packet_acceptance(repo_root, t)
            section = cached.partition("\n" + heading + "\n")[2]
            if section.startswith("\n".join([*body, "## 2. Ancestor context chain", ""])):
                return None
            full = FULL_MARK in cached
            why = "has stale acceptance criteria"
        else:
            why = f"was built for {str(named)[:12]}, not {str(t.commit)[:12]}"
    else:
        why = "is missing"
    text = build_packet(repo_root, t.node_id, ref=ref, verify_cmds=[], full=full)
    safe_write.write(project_of(path), path, text)
    print(f"review packet {why}: built {path} ({path.stat().st_size} bytes) for {str(t.commit)[:12]}",
          file=sys.stderr)
    return path
