"""``policy.max_workers`` across checkouts, and for resumed turns (M11.4).

Linked worktrees share the main checkout's ``work/.workers/``; every other
checkout is counted through its lease refs on the integration remote
(``refs/specy-road/leases/<checkout-id>/<worker-id>``), whatever branches exist
locally and whoever owns the claims.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.support.same.git_84c8ad8f55f9 import git
from tests.support.bounded_wait import wait_until
from tests.support.cli import run_worker_cli
from tests.support.harness import make_worker_repo, wait_for_worker
from tests.worker_lease_helpers import checkout_id_file, idle_worker, remote_and_clone, remote_leases

from specy_road.orchestration.workers import worker_lease as lease
from specy_road.orchestration.workers import worker_ops as ops
from specy_road.orchestration.workers import worker_process as wp
from specy_road.orchestration.workers import worker_state as ws


def _foreign_worker(clone: Path, node: str = "M1.2") -> ws.WorkerRecord:
    """An idle worker in the other clone, holding its lease as a launch there would."""
    rec = idle_worker(clone, node)
    lease.acquire_lease(clone, rec, new=True)
    return rec


def test_a_linked_worktree_shares_the_checkout_id_and_a_clone_does_not(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _, clone = remote_and_clone(tmp_path, repo)
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", "-b", "feature/rm-wt", str(wt), "dev")
    cid = lease.checkout_id(repo)
    assert cid and lease.checkout_id(repo) == cid and lease.checkout_id(wt) == cid
    assert lease.checkout_id(clone) not in (None, cid)


def test_two_checkouts_share_one_limit(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, clone = remote_and_clone(tmp_path, repo)
    theirs = _foreign_worker(clone)
    assert remote_leases(remote) == [f"{lease.checkout_id(clone)}/{theirs.worker_id}"]
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert "0 workers active (and 1 leased by other checkouts" in capsys.readouterr().err
    assert ws.list_records(repo) == []


def test_a_foreign_lease_counts_when_its_branch_also_exists_here(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    _, clone = remote_and_clone(tmp_path, repo)
    git(clone, "branch", "feature/rm-other")
    _foreign_worker(clone)
    git(repo, "branch", "feature/rm-other")   # the same branch name here says nothing about where the worker runs
    rec = idle_worker(repo, "M1.1")
    with pytest.raises(ws.WorkerError, match=r"0 workers active \(and 1 leased by other checkouts"):
        ops.resume(repo, rec.worker_id)
    assert ws.load_record(repo, rec.worker_id).state == "idle"


def test_leases_from_another_owner_count(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    _, clone = remote_and_clone(tmp_path, repo)
    git(clone, "config", "user.name", "Someone Else")
    _foreign_worker(clone)
    rec = idle_worker(repo, "M1.1")
    with pytest.raises(ws.WorkerError, match=r"leased by other checkouts.*policy max_workers is 1"):
        ops.message(repo, rec.worker_id, "x")
    assert [e.type for e in ws.events_since(repo, rec.worker_id)].count("message") == 0


def test_a_lease_pushed_second_is_refused_and_withdrawn(tmp_path: Path) -> None:
    """Both launches got past their first count; the one that recounts after pushing sees the other and yields."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, clone = remote_and_clone(tmp_path, repo)
    theirs = _foreign_worker(clone)
    mine = ws.create_record(repo, "M1.1", "claude-code", "opus", repo)
    with pytest.raises(ws.WorkerError, match="leased by other checkouts"):
        lease.acquire_lease(repo, mine, new=True)
    assert remote_leases(remote) == [f"{lease.checkout_id(clone)}/{theirs.worker_id}"]


def test_the_lease_follows_the_record(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    cid = lease.checkout_id(repo)
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 0
    rec = wait_for_worker(repo, "w-0001")
    assert rec.state == "idle" and remote_leases(remote) == [f"{cid}/w-0001"]   # idle keeps its slot, and its lease
    ops.terminate(repo, "w-0001")
    assert remote_leases(remote) == []


def test_sync_releases_a_dead_or_stale_workers_lease(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    dead = idle_worker(repo, "M1.1")
    stale = idle_worker(repo, "M1.2", "sid-2")
    for rec in (dead, stale):
        lease.acquire_lease(repo, rec, new=True)
    ws.set_state(repo, dead, "running", pid=None)   # its wrapper is gone: sync marks it failed
    ws.set_state(repo, stale, "failed", pid=None)   # closed without its lease released
    assert len(remote_leases(remote)) == 2
    ops.sync(repo)
    assert ws.load_record(repo, dead.worker_id).state == "failed" and remote_leases(remote) == []


@pytest.mark.parametrize(("previous", "failed"), [
    ({"machine": "here", "boot": "previous"}, True),
    ({"machine": "elsewhere", "boot": "previous"}, False),
    ({"boot": "previous"}, False),
    ({"machine": "here"}, False),
])
def test_sync_requires_proof_of_a_reboot_to_retire_a_reused_pid(
    tmp_path: Path, monkeypatch, previous, failed: bool,
) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _ = remote_and_clone(tmp_path, repo)
    rec = idle_worker(repo, "M1.1")
    lease.acquire_lease(repo, rec, new=True)
    before = remote_leases(remote)
    ws.mutate(repo, rec, lambda r: r.__dict__.update(
        state="running", pid=os.getpid(), pgid=os.getpid(),
        process_scope={**previous, "namespace": "scope-A"},
    ))
    monkeypatch.setattr(wp, "current_process_scope", lambda: {
        "machine": "here", "boot": "now", "namespace": "scope-A",
    })

    def unexpected_signal(*args):
        pytest.fail(f"signalling a PID or group across boots or machines: {args}")

    monkeypatch.setattr(os, "kill", unexpected_signal)
    monkeypatch.setattr(os, "killpg", unexpected_signal, raising=False)
    ops.sync(repo)
    ops.sync(repo)
    assert ws.load_record(repo, rec.worker_id).state == ("failed" if failed else "running")
    assert remote_leases(remote) == ([] if failed else before)
    assert len([e for e in ws.events_since(repo, rec.worker_id) if e.type == "error"]) == int(failed)


def _unreachable(tmp_path: Path, repo: Path) -> None:
    git(repo, "remote", "add", "origin", str(tmp_path / "missing.git"))
    git(repo, "update-ref", "refs/remotes/origin/dev", "dev")   # as last fetched, before the remote went away
    git(repo, "remote", "set-head", "origin", "dev")


def _rejecting(remote: Path) -> None:
    """The remote stays readable but refuses every lease ref push."""
    hook = remote / "hooks" / "update"
    hook.write_text('#!/bin/sh\ncase "$1" in refs/specy-road/*) echo "no leases here" >&2; exit 1;; esac\nexit 0\n')
    hook.chmod(0o755)


@pytest.mark.slow
def test_an_unreachable_remote_refuses_unless_offline(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _unreachable(tmp_path, repo)
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert "cannot reach origin to count other checkouts' workers" in err and "--offline" in err
    assert ws.list_records(repo) == []
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--offline", "--repo-root", str(repo)) == 0
    assert capsys.readouterr().err.count("--offline: the global max_workers limit was not verified") == 1
    rec = wait_for_worker(repo, "w-0001")
    assert rec.state == "idle"
    with pytest.raises(ws.WorkerError, match="cannot reach origin to push the lease for w-0001.*--offline"):
        ops.resume(repo, rec.worker_id)
    assert run_worker_cli("worker", "resume", rec.worker_id, "--offline", "--repo-root", str(repo)) == 0
    assert wait_for_worker(repo, rec.worker_id).state == "idle"
    assert run_worker_cli("worker", "message", rec.worker_id, "--text", "x", "--offline", "--repo-root", str(repo)) == 0
    assert wait_for_worker(repo, rec.worker_id).state == "idle"


def test_offline_is_bound_into_the_op_id(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _unreachable(tmp_path, repo)
    args = ("worker", "delegate", "M1.1", "--model", "opus", "--op-id", "op-1", "--repo-root", str(repo))
    assert run_worker_cli(*args, "--offline") == 0
    wait_for_worker(repo, "w-0001")
    capsys.readouterr()
    assert run_worker_cli(*args) != 0
    assert "ran with different arguments" in capsys.readouterr().err


def test_a_rejected_lease_push_refuses_message_and_resume(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    _rejecting(remote)
    rec = idle_worker(repo, "M1.1")
    assert run_worker_cli("worker", "message", rec.worker_id, "--text", "x", "--repo-root", str(repo)) == 1
    assert f"origin rejected the lease for {rec.worker_id}" in capsys.readouterr().err
    with pytest.raises(ws.WorkerError, match=f"origin rejected the lease for {rec.worker_id}"):
        ops.resume(repo, rec.worker_id)
    assert ws.load_record(repo, rec.worker_id).state == "idle"
    assert [e.type for e in ws.events_since(repo, rec.worker_id)].count("message") == 0


def test_a_rejected_lease_push_refuses_a_launch(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    _rejecting(remote)
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert "origin rejected the lease for w-0001" in capsys.readouterr().err
    assert ws.load_record(repo, "w-0001").state == "failed" and remote_leases(remote) == []


def test_sync_keeps_a_lease_created_after_its_first_read(tmp_path: Path, monkeypatch) -> None:
    """The sweep reads the remote, then a launch lands before it deletes: the new worker's lease survives."""
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    cid = lease.checkout_id(repo)
    stale = idle_worker(repo, "M1.1")
    lease.acquire_lease(repo, stale, new=True)
    ws.set_state(repo, stale, "failed", pid=None)   # closed without its lease released
    real, late = lease.run, []

    def run(args, cwd, **kw):
        if args[0] == "fetch" and args[-1].startswith(f"+{lease.LEASES}") and not late:   # the sweep's read
            late.append(idle_worker(repo, "M1.2", "sid-2"))   # a launch between the sweep's start and its delete
            lease.acquire_lease(repo, late[0], new=True)
        return real(args, cwd, **kw)

    monkeypatch.setattr(lease, "run", run)
    ops.sync(repo)
    assert remote_leases(remote) == [f"{cid}/{late[0].worker_id}"]


@pytest.mark.parametrize("content", ["", "\n", "half-writ", None])
def test_an_empty_or_unusable_checkout_id_is_rewritten_and_the_limit_holds(
    tmp_path: Path, content: str | None,
) -> None:
    """An id file with no uuid in it, or no file at all, is uninitialized.

    It is never "no id, so no leases": a new id is written and counted.
    ``content`` None means the checkout-id file is absent. The limit is the
    other checkout's lease and an empty local record list, not the refusal text.
    """
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    _, clone = remote_and_clone(tmp_path, repo)
    theirs = _foreign_worker(clone)
    path = checkout_id_file(repo)
    if content is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(content, encoding="utf-8")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert lease.foreign_leases(repo) == [f"{lease.checkout_id(clone)}/{theirs.worker_id}"]
    assert re.fullmatch(r"[0-9a-f]{32}", checkout_id_file(repo).read_text(encoding="utf-8").strip())
    assert ws.list_records(repo) == []


def test_a_launch_after_an_empty_checkout_id_leases_under_the_new_one(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    checkout_id_file(repo).write_text("", encoding="utf-8")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 0
    wait_for_worker(repo, "w-0001")
    assert remote_leases(remote) == [f"{checkout_id_file(repo).read_text(encoding='utf-8').strip()}/w-0001"]


def test_a_checkout_id_that_cannot_be_written_refuses_the_launch(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote_and_clone(tmp_path, repo)
    (checkout_id_file(repo) / "x").mkdir(parents=True)   # not a file, and not one that can be set aside and removed
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert "cannot write the checkout id" in capsys.readouterr().err
    assert ws.list_records(repo) == []


def test_offline_still_counts_the_lease_refs_last_fetched(tmp_path: Path, capsys) -> None:
    """--offline skips the push and the fetch; a foreign worker known from the last fetch still counts."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    _, clone = remote_and_clone(tmp_path, repo)
    _foreign_worker(clone)
    ops.sync(repo)   # an online worker command: fetches the lease refs into this checkout
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--offline", "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert "0 workers active (and 1 leased by other checkouts" in err and "limit was not verified" in err
    assert ws.list_records(repo) == []
    rec = idle_worker(repo, "M1.1")   # an idle worker here: resuming it offline is refused at the limit too
    assert run_worker_cli("worker", "resume", rec.worker_id, "--offline", "--repo-root", str(repo)) == 1
    assert "leased by other checkouts" in capsys.readouterr().err
    assert run_worker_cli("worker", "message", rec.worker_id, "--text", "x", "--offline", "--repo-root", str(repo)) == 1
    assert "leased by other checkouts" in capsys.readouterr().err
    assert ws.load_record(repo, rec.worker_id).state == "idle"


def test_offline_warns_and_launches_on_a_stale_mirror(tmp_path: Path, capsys) -> None:
    """The local-only escape: a foreign worker started after the last fetch is not seen, and the warning says so."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, clone = remote_and_clone(tmp_path, repo)
    ops.sync(repo)   # the last fetch: no foreign worker yet
    theirs = _foreign_worker(clone)   # started since, so this checkout's mirror is stale
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--offline", "--repo-root", str(repo)) == 0
    assert capsys.readouterr().err.count("warning: --offline: the global max_workers limit was not verified") == 1
    assert wait_for_worker(repo, "w-0001").state == "idle"
    assert remote_leases(remote) == [f"{lease.checkout_id(clone)}/{theirs.worker_id}"]   # and it pushed no lease


def test_concurrent_first_calls_agree_on_one_checkout_id(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        ids = list(pool.map(lambda _i: lease.checkout_id(repo), range(32)))
    assert len(set(ids)) == 1 and ids[0] == checkout_id_file(repo).read_text(encoding="utf-8").strip()
    assert list(checkout_id_file(repo).parent.glob(".specy-road-checkout-id.*")) == []   # no temporary file left behind


def test_an_adopted_worker_in_another_clone_counts(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, clone = remote_and_clone(tmp_path, repo)
    adopted = ops.adopt(clone, "M1.1", "claude-code", str(uuid.uuid4()))
    assert remote_leases(remote) == [f"{lease.checkout_id(clone)}/{adopted.worker_id}"]
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert "0 workers active (and 1 leased by other checkouts" in capsys.readouterr().err
    assert ws.list_records(repo) == []


def test_an_adopt_whose_lease_cannot_be_pushed_is_refused(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, clone = remote_and_clone(tmp_path, repo)
    _rejecting(remote)
    with pytest.raises(ws.WorkerError, match="origin rejected the lease for w-0001"):
        ops.adopt(clone, "M1.1", "claude-code", str(uuid.uuid4()))
    assert [r.state for r in ws.list_records(clone)] == ["terminated"]   # closed: nothing here holds the slot unseen


def test_sync_pushes_a_lease_for_an_active_worker_without_one(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    remote, _clone = remote_and_clone(tmp_path, repo)
    rec = idle_worker(repo, "M1.1")   # registered before leases existed, or launched --offline
    assert remote_leases(remote) == []
    ops.sync(repo)
    assert remote_leases(remote) == [f"{lease.checkout_id(repo)}/{rec.worker_id}"]


def test_a_retry_returns_the_existing_worker_while_the_remote_is_down(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _unreachable(tmp_path, repo)
    rec = idle_worker(repo, "M1.1")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--json", "--repo-root", str(repo)) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["worker_id"] == rec.worker_id and out["created"] is False
    ws.set_state(repo, rec, "terminated", pid=None)   # an actual launch still needs the global count
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    assert "cannot reach origin to count other checkouts' workers" in capsys.readouterr().err
    assert [r.worker_id for r in ws.list_records(repo)] == [rec.worker_id]


def test_a_linked_worktree_counts_the_main_checkouts_workers(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    idle_worker(repo, "M1.2")
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", "-b", "feature/rm-wt", str(wt), "dev")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(wt)) == 1
    assert "1 workers active, policy max_workers is 1" in capsys.readouterr().err
    assert len(ws.list_records(wt)) == 1   # the one record, seen from the worktree as from the main checkout


def test_an_idle_worker_resumes_in_its_own_slot(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    rec = idle_worker(repo, "M1.1")
    ops.resume(repo, rec.worker_id)
    assert wait_for_worker(repo, rec.worker_id).state == "idle"


# Writes a fresh READY after an optional hold, so the turn ends ``completed``.
_COMPLETE = '''
import json, subprocess, sys, time
from pathlib import Path

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

hold, release = Path("work/hold-turn"), Path("work/release-turn")
if hold.is_file():
    deadline = time.time() + 30
    while not release.is_file():
        if time.time() > deadline:
            sys.exit(1)
        time.sleep(0.05)
head, branch = git("rev-parse", "HEAD"), git("rev-parse", "--abbrev-ref", "HEAD")
mark = Path("work/ready-mark")
nonce = mark.read_text() if mark.is_file() else "1"
ready = Path("work/reviews/M1.1")
ready.mkdir(parents=True, exist_ok=True)
(ready / "READY-opus.md").write_text(
    f"---\\nnode_id: M1.1\\nagent: opus\\nbranch: {branch}\\ncommit: {head}\\n"
    f"base: {head}\\nchanged_paths: []\\nverify: []\\n---\\n{nonce}\\n")
for d in ({"type": "system", "subtype": "init", "session_id": "sid-live", "model": "fake"},
          {"type": "result", "subtype": "success", "result": "done", "session_id": "sid-live"}):
    print(json.dumps(d), flush=True)
'''


def _completed_worker(tmp_path: Path, *, max_workers: int = 2) -> tuple[Path, Path, Path, str]:
    """A worker whose turn ended ``completed`` and whose lease ref is already gone."""
    repo, script = make_worker_repo(tmp_path, max_workers=max_workers)
    script.write_text(_COMPLETE)
    remote, clone = remote_and_clone(tmp_path, repo)
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 0
    rec = wait_for_worker(repo, "w-0001")
    assert rec.state == "completed" and remote_leases(remote) == []
    return repo, remote, clone, rec.worker_id


def test_a_completed_turn_releases_its_lease(tmp_path: Path, capsys, monkeypatch) -> None:
    """A live writer retains its lease across observer scopes until it exits READY."""
    repo, script = make_worker_repo(tmp_path, max_workers=1)
    script.write_text(_COMPLETE)
    remote, _clone = remote_and_clone(tmp_path, repo)
    (repo / "work").mkdir(exist_ok=True)
    (repo / "work" / "hold-turn").write_text("1")
    delegate = ("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo))
    sync = ("worker", "sync", "--repo-root", str(repo))
    assert run_worker_cli(*delegate) == 0
    wid = "w-0001"
    held = [f"{lease.checkout_id(repo)}/{wid}"]
    try:
        wait_until(lambda: any(e.type == "launched" for e in ws.events_since(repo, wid)),
                   timeout=10, message="the held fake harness never launched")
        rec = ws.load_record(repo, wid)
        assert rec.state == "running" and rec.process_scope
        assert remote_leases(remote) == held
        # Exercise the kernel boundary as well wherever a nested PID namespace is permitted.
        unshare = ["unshare", "-Urpf", "--mount-proc"]
        if (sys.platform == "linux" and shutil.which("unshare")
                and subprocess.run([*unshare, "true"], capture_output=True).returncode == 0):
            result = subprocess.run([*unshare, sys.executable, "-m", "specy_road.bundled_scripts.worker_cli",
                                     *sync, "--json"], check=True, capture_output=True, text=True)
            assert json.loads(result.stdout)["observations"][0]["liveness"] == "unknown"

        # The deterministic case also runs on hosts that disallow namespace creation.
        foreign_scope = {**rec.process_scope, "namespace": "other"}
        monkeypatch.setattr(wp, "current_process_scope", lambda: foreign_scope)
        capsys.readouterr()
        for options in ((), ("--json",), ("--ack",), ("--ack", "--json")):
            assert run_worker_cli(*sync, *options) == 0
            output = capsys.readouterr().out
            if "--json" in options:
                data = json.loads(output)
                [observation] = data["observations"]
                assert observation["worker_id"] == wid and observation["liveness"] == "unknown"
                assert observation["reason"] and observation["last_wrapper_event"]
                if "--ack" in options:
                    assert data["workers"] == []  # already acknowledged by the text invocation
            else:
                assert wid in output and "liveness unknown" in output
        assert run_worker_cli(*sync, "--wait", "--until", "error", "--timeout", "0", "--json") == 2
        assert json.loads(capsys.readouterr().out)["workers"] == []
        assert run_worker_cli(*delegate, "--json") == 0
        again = json.loads(capsys.readouterr().out)
        assert again["worker_id"] == wid and again["created"] is False
        # The local process table really does contain the writer's PID and command line.
        # A foreign observer may neither signal that number nor launch another turn.
        for operation in (ops.resume, ops.handoff, ops.terminate):
            with pytest.raises(ws.WorkerError):
                operation(repo, wid)
        with pytest.raises(ws.WorkerError):
            ops.recover(repo, wid, now=datetime.now(timezone.utc) + timedelta(days=1))
        assert not any(e.type == "resumed" for e in ws.events_since(repo, wid))
        assert [r.state for r in ws.list_records(repo)] == ["running"]
        assert remote_leases(remote) == held
    finally:
        (repo / "work" / "release-turn").write_text("go")
        ended = wait_for_worker(repo, wid)
    assert ended.state == "completed" and remote_leases(remote) == []


@pytest.mark.slow
def test_another_clone_is_not_held_by_a_completed_worker(tmp_path: Path) -> None:
    """Clone B at ``max_workers`` 1 can delegate when clone A's only worker has completed."""
    _repo, _remote, clone, _wid = _completed_worker(tmp_path, max_workers=1)
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(clone)) == 0
    assert [r.node_id for r in ws.list_records(clone)] == ["M1.1"]


@pytest.mark.slow
def test_a_resumed_completed_worker_leases_only_while_its_turn_runs(tmp_path: Path) -> None:
    """``worker message`` pushes a new lease for the held turn and drops it when that turn completes."""
    repo, remote, _clone, wid = _completed_worker(tmp_path)
    cid = lease.checkout_id(repo)
    (repo / "work" / "hold-turn").write_text("1")
    assert run_worker_cli("worker", "message", wid, "--text", "again", "--repo-root", str(repo)) == 0
    assert ws.load_record(repo, wid).state == "running"
    assert remote_leases(remote) == [f"{cid}/{wid}"]
    (repo / "work" / "ready-mark").write_text("2")
    (repo / "work" / "release-turn").write_text("go")
    assert wait_for_worker(repo, wid).state == "completed" and remote_leases(remote) == []


@pytest.mark.slow
def test_a_refused_resume_of_a_completed_worker_leaves_no_lease(tmp_path: Path, capsys) -> None:
    """Another clone holds the sole slot: resume is refused, the worker stays completed, and it has no lease ref."""
    repo, remote, clone, wid = _completed_worker(tmp_path, max_workers=1)
    theirs = _foreign_worker(clone)
    assert run_worker_cli("worker", "resume", wid, "--repo-root", str(repo)) == 1
    assert "leased by other checkouts" in capsys.readouterr().err
    assert ws.load_record(repo, wid).state == "completed"
    assert remote_leases(remote) == [f"{lease.checkout_id(clone)}/{theirs.worker_id}"]


def test_a_resume_is_refused_when_other_workers_fill_the_limit(tmp_path: Path, capsys) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    rec = idle_worker(repo, "M1.1")
    idle_worker(repo, "M1.2", "sid-2")   # launched under a higher limit, since lowered
    assert run_worker_cli("worker", "message", rec.worker_id, "--text", "x", "--repo-root", str(repo)) == 1
    assert "1 workers active, policy max_workers is 1" in capsys.readouterr().err
    assert ws.load_record(repo, rec.worker_id).state == "idle"
    assert [e.type for e in ws.events_since(repo, rec.worker_id)].count("message") == 0
