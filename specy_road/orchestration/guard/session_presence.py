"""Presence files: which agent sessions are active in this checkout, and where.

``roadmap/registry.yaml`` makes claimed leaves visible to every clone. Work that
is not a claim — a design note, a merge, a review, a verifier's experiments —
had nothing, and on 2026-10-26 four agents in one checkout found that out
(agent-guidance and shared-checkouts design note, decisions 5 and 6).

A session records itself in ``work/.sessions/<agent-id>.yaml`` (gitignored,
and always in the **main** worktree so linked worktrees share one set): its
branch, worktree, the paths it is editing, and an expiry. ``handoff status``
lists live sessions, ``do-next-available-task`` warns when a live session's
paths overlap the leaf's touch zones, and ``session check`` refuses when
staged paths overlap another live session's. Expiry is what keeps a crashed
session from holding paths forever: nothing is enforced past the warning, and
a record older than its ``expires`` is simply ignored. Records are replaced in
one step, so a reader never sees a half-written one; a record that exists but
does not load is reported by :func:`unreadable_records`, which the guard counts
as a live peer.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from specy_road.clock import utc_now
from specy_road.finish_implementation_check import zone_matches
from specy_road.fs_atomic import atomic_write_text
from specy_road.git_subprocess import current_branch_name, git_root, run
from specy_road.review_files import reviews_root

SESSIONS_DIRNAME = ".sessions"
DEFAULT_TTL_HOURS = 4
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@dataclass
class Session:
    agent: str
    branch: str | None
    worktree: str | None
    paths: list[str]
    started: str
    touched: str
    expires: str
    note: str = ""
    path: Path | None = field(default=None, repr=False)
    user: str = ""

    def is_live(self, now: datetime | None = None) -> bool:
        return _parse(self.expires) > (now or utc_now().replace(microsecond=0))

    def stale_reason(self) -> str | None:
        """``worktree gone`` or ``branch gone`` once the recorded checkout or local branch no longer exists (worktree
        first), else ``None``. Judged only when the record names both as non-empty strings: one absent or malformed
        keeps the expiry rule alone. The branch is looked up in the recorded checkout (it shares its repository's
        refs); a git error there reads as present, so a peer is never dropped on a doubt."""
        if not all(isinstance(v, str) and v for v in (self.worktree, self.branch)):
            return None
        if not Path(self.worktree).is_dir():
            return "worktree gone"
        r = run(["show-ref", "--verify", "--quiet", f"refs/heads/{self.branch}"], Path(self.worktree))
        return "branch gone" if r.code == 1 else None   # 1: no such ref; 128 and the rest are git errors

    def to_dict(self) -> dict[str, Any]:
        d = {"agent": self.agent, "branch": self.branch, "worktree": self.worktree, "paths": self.paths,
             "started": self.started, "touched": self.touched, "expires": self.expires, "user": self.user}
        if self.note:
            d["note"] = self.note
        return d


def _parse(s: str) -> datetime:
    dt = datetime.fromisoformat(str(s))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def sessions_dir(repo_root: Path) -> Path:
    return reviews_root(repo_root).parent / SESSIONS_DIRNAME


def session_path(repo_root: Path, agent: str) -> Path:
    if not _ID.match(agent):
        raise ValueError(f"agent id {agent!r}: use letters, digits, '.', '_' or '-' (max 64)")
    return sessions_dir(repo_root) / f"{agent}.yaml"


def default_agent_id(*, describe: bool = False) -> str:
    """Return the caller ID, optionally labeled with its source for display.

    Independent sandboxes can share a POSIX SID. A coordinator's explicit
    launch environment gives its tool shells and hooks one stable identity.
    """
    agent, source = _resolve_agent_id()
    return f"Caller: {agent} (source: {source})" if describe else agent


def _resolve_agent_id() -> tuple[str, str]:
    """Return the caller ID and the source used to derive it."""
    if identity := _environment_identity():
        return identity
    try:
        sid = os.getsid(0)
    except (AttributeError, OSError):   # Windows has no POSIX sessions
        return f"{current_user()}-s{os.getpid()}", "PID"
    source = "POSIX SID; independent sandboxes can share SID 1" if sid == 1 else "POSIX SID"
    return f"{current_user()}-s{sid}", source


def env_agent_id() -> str | None:
    """The presence ID set at launch, if available."""
    identity = _environment_identity()
    return identity[0] if identity else None


def _environment_identity() -> tuple[str, str] | None:
    """A delegated worker owns its broker ID even under a coordinator environment."""
    for source in ("SPECY_ROAD_WORKER_ID", "SPECY_ROAD_AGENT_ID"):
        value = os.environ.get(source, "").strip()
        if _ID.fullmatch(value):
            return value, source
    return None


def current_user() -> str:
    """``$USER`` as an id fragment; a record keeps it, so ``session end <id>`` can tell whose it is."""
    return re.sub(r"[^A-Za-z0-9._-]", "-", os.environ.get("USER") or "agent")[:20]


def load_session(path: Path) -> Session | None:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(raw, dict) or not raw.get("agent"):
        return None
    try:
        _parse(raw.get("expires"))
    except ValueError:   # a record cut short, or edited by hand: no expiry to trust
        return None
    paths = [str(p) for p in raw.get("paths") or [] if str(p).strip()]
    return Session(str(raw["agent"]), raw.get("branch"), raw.get("worktree"), paths,
                   str(raw.get("started", "")), str(raw.get("touched", "")), str(raw.get("expires", "")),
                   str(raw.get("note") or ""), path, str(raw.get("user") or ""))


def list_sessions(repo_root: Path, *, live_only: bool = True, now: datetime | None = None) -> list[Session]:
    d = sessions_dir(repo_root)
    if not d.is_dir():
        return []
    out = [s for s in (load_session(p) for p in sorted(d.glob("*.yaml"))) if s]
    return [s for s in out if s.is_live(now) and not s.stale_reason()] if live_only else out


def git_worktree_top(cwd: Path) -> Path:
    """Resolved checkout top for ``cwd`` (including when ``cwd`` is already the top)."""
    return git_root(cwd) or cwd.resolve()


def own_live_sessions(repo_root: Path) -> list[Session]:
    """Live records this user started in this checkout: what ``session touch`` falls back on
    when a harness ran ``start`` and ``touch`` in different POSIX sessions."""
    me = current_user()
    return [s for s in list_sessions(repo_root) if s.user == me]


def own_session_here(repo_root: Path, *, worktree: Path | None = None) -> Session | None:
    """Among this user's live sessions, the one for this git top and branch, when unique."""
    here = git_worktree_top(worktree or repo_root)
    branch = current_branch_name(here)
    matches = [
        s for s in own_live_sessions(repo_root)
        if s.worktree and git_worktree_top(Path(s.worktree)) == here and s.branch == branch
    ]
    return matches[0] if len(matches) == 1 else None


def unreadable_records(repo_root: Path) -> list[Path]:
    """Records that exist but do not load. Whose they are and when they expire is unknown."""
    return [p for p in sorted(sessions_dir(repo_root).glob("*.yaml")) if load_session(p) is None]


def start_session(repo_root: Path, agent: str, *, paths: list[str] | None, note: str = "",
                  ttl_hours: float = DEFAULT_TTL_HOURS, worktree: Path | None = None) -> Session:
    """Create or renew the record; ``paths`` replace the old set, ``None`` keeps it (``touch``)."""
    path = session_path(repo_root, agent)
    if paths is None:
        old = load_session(path) if path.is_file() else None
        paths = list(old.paths) if old else []
    now = utc_now().replace(microsecond=0)
    old = load_session(path) if path.is_file() else None
    wt = git_worktree_top(worktree or repo_root)
    s = Session(agent, current_branch_name(wt), str(wt),
                sorted({p.strip().strip("/") for p in paths if p.strip()}),
                old.started if old else now.isoformat(), now.isoformat(),
                (now + timedelta(hours=ttl_hours)).isoformat(), note or (old.note if old else ""), path,
                current_user())
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, yaml.safe_dump(s.to_dict(), sort_keys=False))   # the guard may be reading it now
    return s


def end_session(repo_root: Path, agent: str) -> bool:
    path = session_path(repo_root, agent)
    if path.is_file():
        path.unlink()
        return True
    return False


def overlaps(session: Session, paths: list[str]) -> list[tuple[str, str]]:
    """``(session_path, path)`` pairs where one contains the other."""
    out = []
    for sp in session.paths:
        for p in paths:
            q = p.strip().strip("/")
            if q and (zone_matches(sp, q) or zone_matches(q, sp)):
                out.append((sp, q))
    return out


def conflicts(repo_root: Path, paths: list[str], *, exclude: str | None = None,
              now: datetime | None = None) -> list[tuple[Session, list[tuple[str, str]]]]:
    """Live sessions, other than ``exclude``, whose paths overlap ``paths``."""
    out = []
    for s in list_sessions(repo_root, now=now):
        if s.agent == exclude:
            continue
        hits = overlaps(s, paths)
        if hits:
            out.append((s, hits))
    return out


def warn_lines(found: list[tuple[Session, list[tuple[str, str]]]], *, what: str) -> list[str]:
    lines = []
    for s, hits in found:
        where = f" on {s.branch}" if s.branch else ""
        lines.append(f"sessions: warning — {what} overlap live session {s.agent!r}{where} "
                     f"(until {s.expires}): " + ", ".join(f"'{a}' vs '{b}'" for a, b in hits[:4]))
    return lines
