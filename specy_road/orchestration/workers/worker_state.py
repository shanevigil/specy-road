"""Worker records and event log under ``work/.workers/``.

A worker is one leaf being implemented by one session on one vendor harness,
launched (or adopted) by the coordinator. ``prompt --channel cli`` ran such a
session and forgot it; this module is what remembers: a record per worker
(``<id>.yaml``, current state), an append-only event log (``<id>.events.jsonl``,
what happened, in order), and an outbox of operations (``ops/<op-id>.yaml``)
so a retried command is answered from its first result.

Files, not a daemon, and always in the **main** worktree like presence files
and review records: the coordinator's process may exit and come back, and a
worker in a linked worktree still writes into the one directory. Two rules
hold everything together. There is **one writer** per worker, named by the
lease (``broker`` while specy-road sends turns, ``human`` after a handoff,
``native`` for an adopted session we only watch); and the log is
**authoritative**: a vendor transcript is evidence, this log is what the
coordinator is entitled to assume (v0.3.1 worker-orchestration design note,
decisions D3 and D5).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from specy_road.clock import utc_now_iso
from specy_road.fs_atomic import atomic_write_text
from specy_road.git_subprocess import head_sha, run
from specy_road.review_files import reviews_root  # noqa: F401 — re-exported for callers
from specy_road.runtime_paths import specy_road_package_dir
from specy_road.git_workflow_config import resolve_integration_defaults
from specy_road.schema_revision import accepted_at_revision
from specy_road.toolkit_version import running_toolkit_version
from specy_road.orchestration.workers.worker_lock import (
    WORKERS_DIRNAME,  # noqa: F401 — re-exported
    WorkerError,  # noqa: F401 — re-exported
    workers_dir,  # noqa: F401 — re-exported
    workers_lock,  # noqa: F401 — re-exported
)

HARNESSES = ("claude-code", "codex", "cursor", "generic")
#: A worker in one of these is over for good. ``completed`` is not: it still
#: owns its leaf and its slot (a review ``block`` goes back to it) until
#: ``terminate`` closes it.
TERMINAL_STATES = frozenset({"failed", "terminated"})
LEASE_HOLDERS = ("broker", "human", "native", "none")
FLAG_EXTERNAL = "possibly_modified_externally"
FLAG_RECONCILE = "needs_reconcile"
# the wrapper died; its harness or process group did not
FLAG_ORPHAN = "wrapper_gone_harness_alive"
# running, and no stdout for policy.stall_after_seconds; the next output line clears it
FLAG_STALLED = "stalled"
# a queued follow-up could not be delivered; the next message or resume sends it
FLAG_UNDELIVERED = "message_undelivered"
# stalled past its recovery limit; cleared once it is no longer stalled
FLAG_NEEDS_PERSON = "needs_person"
# work/.workers/FLAG: replaced by every append_event; `sync --wait` stats only this file
MAILBOX_FLAG = "FLAG"
_ID = re.compile(r"^w-[0-9]{4,}$")


# Schema checks for worker records and events.
#
# A leaf that adds a worker-record field writes, from its own code, records the
# installed schema rejects. A worker record names the branch its leaf is built
# on, so a record is valid when the installed schema or the one committed on
# that ``branch`` in a specy-road checkout accepts it
# (:func:`schema_revision.accepted_at_revision`). Without a branch, or outside a
# checkout, only the installed schema counts.


@cache
def _validator(name: str) -> Draft202012Validator:
    path = specy_road_package_dir() / "schemas" / name
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def schema_errors(data: dict[str, Any], schema_name: str, where: Path | None = None,
                  branch: str | None = None) -> list[str]:
    """The installed schema's errors, or none when ``schema_name`` as committed on ``branch``
    accepts ``data``."""
    out = []
    for e in sorted(_validator(schema_name).iter_errors(data), key=lambda e: list(e.path)):
        loc = "/".join(str(x) for x in e.path) if e.path else "(root)"
        out.append(f"{loc}: {e.message}")
    if (
        out
        and where is not None
        and branch
        and accepted_at_revision(data, f"schemas/{schema_name}", where, branch)
    ):
        return []
    return out


class LeaseError(WorkerError):
    """The worker's single writer is someone else (``WORKER_LEASED_BY_HUMAN`` and kin)."""


def _identity(value: str) -> str | None:
    """Only a complete, nonzero UUID can establish machine or boot identity."""
    digits = value.strip().replace("-", "").lower()
    if re.fullmatch(r"[0-9a-f]{32}", digits) and digits.strip("0"):
        return hashlib.sha256(digits.encode()).hexdigest()
    return None


def current_process_scope() -> dict[str, str]:
    """Identify the machine, boot and PID view independently; omit unavailable evidence."""
    if sys.platform == "darwin":
        try:
            platform = subprocess.check_output(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], text=True, timeout=5
            )
            boot = subprocess.check_output(["sysctl", "-n", "kern.bootsessionuuid"],
                                           text=True, timeout=5)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            return {}
        machine = re.search(r'"IOPlatformUUID" = "([^"]+)"', platform)
        values = {"machine": machine[1] if machine else "", "boot": boot}
        scope = {"namespace": "darwin"}
    else:
        values = {}
        scope = {}
        for key, path in (("machine", "/etc/machine-id"), ("boot", "/proc/sys/kernel/random/boot_id")):
            try:
                values[key] = Path(path).read_text()
            except (OSError, UnicodeError):
                continue
        try:
            scope["namespace"] = os.readlink("/proc/self/ns/pid")
        except OSError:
            pass
    scope.update((key, identity) for key, value in values.items() if (identity := _identity(value)))
    return scope


@dataclass
class WorkerRecord:
    worker_id: str
    node_id: str
    harness: str
    model: str
    worktree: str
    state: str
    lease: dict[str, str]
    instruction_epoch: int
    attempt: int
    last_event_seq: int
    created: str
    updated: str
    provider_session_id: str | None = None
    branch: str | None = None
    pid: int | None = None
    flags: list[str] = field(default_factory=list)
    contract_hash: str | None = None
    checkpoint: dict[str, Any] | None = None
    billing_route: str | None = None
    # the worktree's HEAD when the worker was created; reconcile judges from here
    started_head: str | None = None
    # random token in the wrapper's argv: a reused pid does not verify
    wrapper_token: str | None = None
    # the wrapper's process group (it is a session leader); terminate kills it
    pgid: int | None = None
    harness_pid: int | None = None    # the harness child, while it runs
    # the harness's start time (ps lstart): with the pid, its identity
    harness_start: str | None = None
    # the harness's last stdout line (the turn's launch until one); stalled reads it
    last_output_at: str | None = None
    # terminate could not list escaped descendants; terminate repeats
    descendants_unchecked: bool | None = None
    # a follow-up from ``worker message`` while the wrapper was still running
    queued_message: str | None = None
    # while paused_by_limit: when the usage limit lifts (worker_turn_check)
    limit_reset_at: str | None = None
    # `worker recover` runs on this worker so far; bounded by policy
    recoveries: int | None = None
    toolkit_version: str | None = None
    process_scope: dict[str, str] | None = field(default_factory=current_process_scope)
    presence_id: str | None = None
    integration_branch: str | None = None
    integration_remote: str | None = None
    # a newer schema's, kept on save
    unknown_fields: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def active(self) -> bool:
        return self.state not in TERMINAL_STATES

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if self.presence_id is None:
            del d["presence_id"]  # Only managed launches record a presence identity.
        unknown = d.pop("unknown_fields")
        return {**d, **unknown}


@dataclass
class WorkerEvent:
    seq: int
    worker_id: str
    at: str
    type: str
    source: str
    authority: str
    summary: str
    epoch: int
    detail: dict[str, Any] | None = None
    op_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


def _refresh(repo_root: Path, rec: WorkerRecord) -> None:
    """Replace ``rec``'s fields with what is on disk, when a record exists there."""
    path = record_path(repo_root, rec.worker_id)
    if path.is_file():
        fresh = load_record(repo_root, rec.worker_id)
        rec.__dict__.update(fresh.__dict__)


def mutate(repo_root: Path, rec: WorkerRecord, fn: Callable[[WorkerRecord], None]) -> WorkerRecord:
    """Lock, reload from disk, apply ``fn``, save: the only safe way to change a record."""
    with workers_lock(repo_root):
        _refresh(repo_root, rec)
        fn(rec)
        save_record(repo_root, rec)
    return rec


# --- paths -----------------------------------------------------------------

def record_path(repo_root: Path, worker_id: str) -> Path:
    if not _ID.match(worker_id):
        raise WorkerError(f"worker id {worker_id!r}: expected w-NNNN")
    return workers_dir(repo_root) / f"{worker_id}.yaml"


def events_path(repo_root: Path, worker_id: str) -> Path:
    return record_path(repo_root, worker_id).with_suffix(".events.jsonl")


# --- records ---------------------------------------------------------------

def new_worker_id(repo_root: Path) -> str:
    d = workers_dir(repo_root)
    taken = [int(p.stem[2:]) for p in d.glob("w-*.yaml")] if d.is_dir() else []
    return f"w-{(max(taken) + 1 if taken else 1):04d}"


def save_record(repo_root: Path, rec: WorkerRecord) -> Path:
    rec.updated = utc_now_iso()
    data = rec.to_dict()
    errs = schema_errors(data, "worker-record.schema.json", repo_root, rec.branch)
    if errs:
        raise WorkerError(f"{rec.worker_id}: " + "; ".join(errs))
    path = record_path(repo_root, rec.worker_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, yaml.safe_dump(data, sort_keys=False))
    return path


def _read_regular(path: Path) -> str:
    """``path``'s UTF-8 text, opened without blocking: a FIFO or other non-regular file raises
    ``OSError`` at once."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(f"{path} is not a regular file")
        return f.read().decode("utf-8")


def load_record(repo_root: Path, worker_id: str) -> WorkerRecord:
    path = record_path(repo_root, worker_id)
    try:
        raw = yaml.safe_load(_read_regular(path))
    except OSError as e:
        raise WorkerError(f"{worker_id}: no record ({e})") from None
    except UnicodeDecodeError as e:   # unreadable like bad YAML: listing skips it, not a traceback
        raise WorkerError(f"{worker_id}: record is not UTF-8: {e}") from None
    except yaml.YAMLError as e:
        raise WorkerError(f"{worker_id}: record is not valid YAML: {e}") from None
    if not isinstance(raw, dict):
        raise WorkerError(f"{worker_id}: record is not a mapping")
    errs = schema_errors(raw, "worker-record.schema.json", repo_root, raw.get("branch"))
    if errs:
        raise WorkerError(f"{worker_id}: " + "; ".join(errs))
    # a field the branch's schema added
    known = {f.name for f in fields(WorkerRecord)} - {"unknown_fields"}
    # An old record carries no evidence about the namespace that assigned its PID.
    raw.setdefault("process_scope", None)
    return WorkerRecord(**{k: v for k, v in raw.items() if k in known},
                        unknown_fields={k: v for k, v in raw.items() if k not in known})


def list_records(repo_root: Path, *, active_only: bool = False) -> list[WorkerRecord]:
    d = workers_dir(repo_root)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("w-*.yaml")):
        try:
            out.append(load_record(repo_root, p.stem))
        except WorkerError:
            continue
    return [r for r in out if r.active] if active_only else out


def active_for_node(repo_root: Path, node_id: str) -> WorkerRecord | None:
    """The live worker on ``node_id``, if any: delegating again must return it, not launch twice."""
    for r in list_records(repo_root, active_only=True):
        if r.node_id == node_id:
            return r
    return None


def create_record(repo_root: Path, node_id: str, harness: str, model: str, worktree: Path, *,
                  branch: str | None = None, contract_hash: str | None = None,
                  billing_route: str | None = None, lease: str = "broker") -> WorkerRecord:
    if harness not in HARNESSES:
        raise WorkerError(f"harness {harness!r}: expected one of {', '.join(HARNESSES)}")
    base, remote, _ = resolve_integration_defaults(
        repo_root, explicit_base=None, explicit_remote=None,
    )
    with workers_lock(repo_root):
        attempts = [r.attempt for r in list_records(repo_root) if r.node_id == node_id]
        now = utc_now_iso()
        rec = WorkerRecord(
            new_worker_id(repo_root),
            node_id,
            harness,
            model,
            str(Path(worktree).resolve()),
            "starting",
            {"holder": lease, "since": now},
            0,
            max(attempts, default=0) + 1,
            0,
            now,
            now,
            branch=branch,
            integration_branch=base,
            integration_remote=remote,
            contract_hash=contract_hash,
            billing_route=billing_route,
            started_head=head_sha(Path(worktree)),
            toolkit_version=running_toolkit_version(),
        )
        save_record(repo_root, rec)
        append_event(repo_root, rec, "started", source="broker",
                     summary=f"delegated {node_id} to {harness}/{model} (attempt {rec.attempt})")
    return rec


def set_state(repo_root: Path, rec: WorkerRecord, state: str, *,
              pid: int | None = ...) -> WorkerRecord:
    def fn(r: WorkerRecord) -> None:
        r.state = state
        if pid is not ...:
            r.pid = pid
    return mutate(repo_root, rec, fn)


def add_flag(repo_root: Path, rec: WorkerRecord, flag: str) -> None:
    mutate(repo_root, rec, lambda r: r.flags.append(flag) if flag not in r.flags else None)


def clear_flag(repo_root: Path, rec: WorkerRecord, flag: str) -> None:
    mutate(repo_root, rec, lambda r: r.flags.remove(flag) if flag in r.flags else None)


# --- events ----------------------------------------------------------------

def append_event(repo_root: Path, rec: WorkerRecord, type_: str, *, source: str, summary: str,
                 authority: str = "system", detail: dict[str, Any] | None = None,
                 op_id: str | None = None) -> WorkerEvent:
    """Append one event and bump the record's ``last_event_seq`` in the same step.

    Under the workers lock, against the record as it is on disk: the caller's
    copy may be stale (the wrapper holds one for the whole run).
    """
    with workers_lock(repo_root):
        _refresh(repo_root, rec)
        # A crash between the append and the record save leaves the record a
        # step behind the log; the log is the truth for the next sequence.
        rec.last_event_seq = max(rec.last_event_seq, _last_logged_seq(repo_root, rec.worker_id))
        ev = WorkerEvent(rec.last_event_seq + 1, rec.worker_id, utc_now_iso(), type_, source,
                         authority,
                         (summary or "(empty)")[:500], rec.instruction_epoch, detail, op_id)
        data = ev.to_dict()
        errs = schema_errors(data, "worker-event.schema.json")
        if errs:
            raise WorkerError(f"{rec.worker_id} event: " + "; ".join(errs))
        path = events_path(repo_root, rec.worker_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, sort_keys=True) + "\n")
        rec.last_event_seq = ev.seq
        save_record(repo_root, rec)
        atomic_write_text(workers_dir(repo_root) / MAILBOX_FLAG,
                          f"{rec.worker_id} #{ev.seq} {ev.at}\n")
    return ev


def flag_stamp(repo_root: Path) -> tuple[int, int] | None:
    """The flag's ``(inode, mtime_ns)``, ``None`` before any event; replaced, so the inode moves
    where mtime is coarse."""
    path = workers_dir(repo_root) / MAILBOX_FLAG
    st = path.stat() if path.exists() else None
    return (st.st_ino, st.st_mtime_ns) if st else None


def _last_logged_seq(repo_root: Path, worker_id: str) -> int:
    path = events_path(repo_root, worker_id)
    if not path.is_file():
        return 0
    last = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            last = max(last, int(json.loads(line).get("seq", 0)))
        except (ValueError, AttributeError):
            continue
    return last


def events_since(repo_root: Path, worker_id: str, seq: int = 0) -> list[WorkerEvent]:
    """Events with ``seq`` greater than the given one, in order; malformed lines are skipped."""
    path = events_path(repo_root, worker_id)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and not schema_errors(d,
                                                     "worker-event.schema.json") and d["seq"] > seq:
            out.append(WorkerEvent(**d))
    return out


# --- lease, checkpoint ---------------------------------------

def require_writer(rec: WorkerRecord, holder: str = "broker") -> None:
    """Raise unless ``holder`` may send the worker a turn now."""
    have = rec.lease.get("holder")
    if have == holder:
        return
    code = {"human": "WORKER_LEASED_BY_HUMAN", "native": "WORKER_NATIVE_OWNED"}.get(
        have, "WORKER_NO_WRITER"
    )
    raise LeaseError(
        f"{code}: {rec.worker_id} is leased to {have}; "
        + ("run `specy-road worker reclaim` first" if have == "human" else "it cannot be written")
    )


def set_lease(repo_root: Path, rec: WorkerRecord, holder: str) -> None:
    if holder not in LEASE_HOLDERS:
        raise WorkerError(f"lease holder {holder!r}: expected one of {', '.join(LEASE_HOLDERS)}")
    mutate(repo_root, rec, lambda r: setattr(r, "lease", {"holder": holder,
                                                          "since": utc_now_iso()}))


def status_entries(worktree: Path) -> list[tuple[str, str]] | None:
    """``(XY, path)`` per tracked-modified or untracked (``??``) path: what ``delegate`` refuses to
    launch over.

    ``None`` when git cannot read the tree (re-review N9): a safety check must not read that as
    clean.
    """
    # ``-z`` on the raw output: ``git_text`` strips the leading space of a `` M path`` line.
    r = run(["status", "--porcelain", "--untracked-files=all", "-z"], worktree)
    if not r.ok:
        return None
    out: list[tuple[str, str]] = []
    fields = iter(r.out.split("\0"))
    for entry in fields:
        if len(entry) > 3:
            out.append((entry[:2], entry[3:]))
            if entry[0] in "RC":
                next(fields, None)   # a rename carries the old path as the next field
    return out


def dirty_paths(worktree: Path) -> list[str]:
    """Tracked-modified and untracked paths right now: what a reclaim must not blame on the human
    (a label on the reclaim's diff, so none when git cannot read the tree)."""
    return sorted({p for _xy, p in status_entries(worktree) or ()})


def take_checkpoint(
    repo_root: Path, rec: WorkerRecord, native_turn: str | None = None
) -> dict[str, Any]:
    """Remember where the worktree and session stood; a reclaim diffs from here."""
    cp = {"git_head": head_sha(Path(rec.worktree)), "native_turn": native_turn, "at": utc_now_iso(),
          "dirty_paths": dirty_paths(Path(rec.worktree))}
    mutate(repo_root, rec, lambda r: setattr(r, "checkpoint", cp))
    return cp


# The operations outbox lives in worker_outbox; re-exported here for callers.
__all__ = [n for n in dir() if not n.startswith("_")]
from specy_road.orchestration.workers.worker_outbox import (  # noqa: E402
    begin_op,  # noqa: F401 — re-exported for callers
    complete_op,  # noqa: F401 — re-exported for callers
)
