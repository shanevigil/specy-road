"""Held workers whose leaf is over (M11.57): they free their ``max_workers`` slot, show as orphaned in
``worker list`` / ``sync``, end in one ``worker terminate --orphaned``, and ``finish-this-task`` ends the
finished leaf's own.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from tests.support.review import NODE, commit_file, git
from tests.support.same.exit_a673d831c5ea import exit_fn
from tests.support.extracted.branch_cleanup import BR, merge_mode_repo
from tests.worker_lease_helpers import remote_and_clone, remote_leases
from tests.support.cli import run_worker_cli
from tests.support.harness import make_worker_repo, wait_for_worker

from specy_road.orchestration.workers import worker_lease as lease
from specy_road.orchestration.workers import worker_ops as ops
from specy_road.orchestration.workers import worker_state as ws
from specy_road.bundled_scripts import finish_task
from specy_road.orchestration.workers.worker_orphans import (
    end_finished_workers,
    holding_slots,
    orphans,
)

OTHER = "feature/rm-other"


def _worker(repo: Path, node: str, state: str, *, branch: str | None = None, worktree: Path | None = None,
            session: str | None = None) -> ws.WorkerRecord:
    rec = ws.create_record(repo, node, "claude-code", "opus", worktree or repo, branch=branch)
    if session:
        ws.mutate(repo, rec, lambda r: setattr(r, "provider_session_id", session))
    return ws.set_state(repo, rec, state, pid=None)


def _on_dev(repo: Path, rel: str, edit, msg: str) -> None:
    """Commit ``edit(text)`` to ``rel`` on the integration branch; the checkout stays on the leaf's branch."""
    git(repo, "checkout", "-q", "dev")
    text = (repo / rel).read_text(encoding="utf-8")
    if (after := edit(text)) != text:   # an unclaim of a leaf never claimed changes nothing
        commit_file(repo, rel, after, msg)
    git(repo, "checkout", "-q", BR)


def _registry(entries) -> Callable[[str], str]:
    def edit(text: str) -> str:
        reg = yaml.safe_load(text)
        reg["entries"] = entries(reg["entries"])
        return yaml.safe_dump(reg)
    return edit


def _claim(repo: Path, node: str, branch: str) -> None:
    """A registry claim for ``node``, registered on the integration branch as pickup registers it."""
    row = {"codename": "other", "node_id": node, "branch": branch, "touch_zones": ["src"],
           "implementation_review": "pending"}
    _on_dev(repo, "roadmap/registry.yaml", _registry(lambda es: [*es, row]), f"claim {node}")


def _unclaim(repo: Path, node: str) -> None:
    """The claim removed on the integration branch, as ``registry-prune --remove`` or a landed finish does."""
    _on_dev(repo, "roadmap/registry.yaml", _registry(lambda es: [e for e in es if e["node_id"] != node]),
            f"unclaim {node}")


def _status_on_dev(repo: Path, node: str, status: str) -> None:
    """``node``'s status in the integration branch's graph (added to it, keyed per node, when absent)."""
    def edit(text: str) -> str:
        doc = json.loads(text)
        n = next((x for x in doc["nodes"] if x["id"] == node), None)
        if n is None:
            n = copy.deepcopy(NODE)
            digit = node.rsplit(".", 1)[1]
            n.update(id=node, codename=f"other{digit}", node_key=f"{digit * 8}-{digit * 4}-5{digit * 3}-8{digit * 3}-{digit * 12}")
            doc["nodes"].append(n)
        n["status"] = status
        return json.dumps(doc)
    _on_dev(repo, "roadmap/phases/M1.json", edit, f"{node} {status}")


def _complete_on_dev(repo: Path, node: str) -> None:
    _status_on_dev(repo, node, "Complete")


def _land(repo: Path, node: str) -> None:
    """The leaf as a landed finish leaves it on the integration branch: Complete, its claim removed."""
    _complete_on_dev(repo, node)
    _unclaim(repo, node)


def _stale_origin(repo: Path, rev: str = "dev") -> None:
    """``origin/dev`` pinned at ``rev``: a remote-tracking ref last fetched then."""
    git(repo, "update-ref", "refs/remotes/origin/dev", rev)


@pytest.fixture
def bystander(tmp_path, monkeypatch):
    """Two integration lines: only dev claims M1.1, only bystander claims M1.2."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, _ = remote_and_clone(tmp_path, repo)
    git(repo, "remote", "add", "upstream", str(remote))
    git(repo, "fetch", "-q", "upstream")
    git(repo, "remote", "set-head", "upstream", "dev")
    workflow = "roadmap/git-workflow.yaml"
    config = yaml.safe_load((repo / workflow).read_text())
    config["remote"] = "upstream"
    commit_file(repo, workflow, yaml.safe_dump(config), "configure worker remote")
    # Build B on dev, then restore dev to the original live claim.
    original = git(repo, "rev-parse", "dev")
    _land(repo, "M1.1")
    _status_on_dev(repo, "M1.2", "In Progress")
    _claim(repo, "M1.2", OTHER)
    lane = tmp_path / "bystander"
    git(repo, "worktree", "add", "-q", "-b", "bystander", str(lane), "dev")
    git(repo, "branch", "-f", "dev", original)
    _on_dev(repo, workflow, lambda _: yaml.safe_dump(config), "configure owning line remote")
    git(repo, "push", "-q", "upstream", "dev")
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "dev")
    monkeypatch.delenv("SPECY_ROAD_REMOTE", raising=False)
    return repo, lane, remote


def _worker_json(root, capsys, *args):
    """Read the public worker command's JSON, exposing its error on refusal."""
    code = run_worker_cli("worker", *args, "--json", "--repo-root", str(root))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    return json.loads(captured.out)


@pytest.mark.parametrize(("creation", "state"), [
    ("adopt", "idle"), ("delegate", "paused_by_limit"), ("delegate", "completed"),
])
def test_bystander_preserves_owner_session_and_capacity(bystander, monkeypatch, capsys,
                                                        creation, state):
    repo, lane, remote = bystander
    wrappers = []
    popen = subprocess.Popen

    def capture_wrapper(*args, **kwargs):
        process = popen(*args, **kwargs)
        if "specy_road.orchestration.workers.worker_runner" in args[0]:
            wrappers.append(process)
        return process

    monkeypatch.setattr(subprocess, "Popen", capture_wrapper)
    delegate = ("delegate", "M1.1", "--model", "opus")
    args = (("adopt", "--node", "M1.1", "--harness", "codex", "--session",
             "11111111-2222-4333-8444-555555555555") if creation == "adopt" else delegate)
    wid = _worker_json(repo, capsys, *args)["worker_id"]
    if creation == "delegate":
        assert len(wrappers) == 1
        wrappers[0].wait(timeout=30)
    rec = wait_for_worker(repo, wid)
    ws.set_state(repo, rec, state, pid=None)
    holder = rec.lease["holder"]
    if state != "completed":
        ws.mutate(repo, rec, lambda r: setattr(r, "queued_message", "keep the follow-up"))
    else:
        lease.release_lease(repo, wid)
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "bystander")
    if creation == "delegate":
        retry = _worker_json(lane, capsys, *delegate)
        assert retry["worker_id"] == wid and retry["created"] is False
    [row] = _worker_json(lane, capsys, "list")["workers"]
    assert row["orphaned"] is None
    assert _worker_json(lane, capsys, "sync")["orphaned"] == {}
    for command in ("list", "sync"):
        assert run_worker_cli("worker", command, "--repo-root", str(lane)) == 0
        assert "terminate --orphaned" not in capsys.readouterr().out
    assert _worker_json(lane, capsys, "terminate", "--orphaned")["terminated"] == []
    status = _worker_json(lane, capsys, "status", wid)
    for view in (row, status):
        assert (view["integration_branch"], view["integration_remote"], view["branch"]) == (
            "dev", "upstream", BR)
    assert status["state"] == state and status["lease"]["holder"] == holder
    if state == "completed":
        assert holding_slots(lane, ws.list_records(lane)) == []
        monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "dev")
        _worker_json(repo, capsys, "resume", wid)
        assert wait_for_worker(repo, wid).state == "idle"
    else:
        assert status["queued_message"] == "keep the follow-up"
        assert remote_leases(remote) == [f"{lease.checkout_id(repo)}/{wid}"]
        code = run_worker_cli("worker", "delegate", "M1.2", "--model", "opus",
                              "--repo-root", str(lane))
        assert code == 1 and "policy max_workers is 1" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["attribution", "refs", "registry syntax", "registry shape", "roadmap"])
def test_bystander_cannot_supply_missing_evidence(bystander, monkeypatch, capsys, missing):
    repo, lane, _ = bystander
    rec = _worker(repo, "M1.1", "idle", branch=BR)
    if missing == "attribution":
        path = ws.record_path(repo, rec.worker_id)
        saved = yaml.safe_load(path.read_text())
        for key in ("integration_branch", "integration_remote"):
            del saved[key]
        path.write_text(yaml.safe_dump(saved))
    elif missing == "refs":
        git(repo, "branch", "-m", "dev", "old-dev")
        git(repo, "update-ref", "-d", "refs/remotes/upstream/dev")
    else:
        # The other owning ref supports the cause; this unreadable ref prevents agreement.
        if missing.startswith("registry"):
            _unclaim(repo, "M1.1")
            git(repo, "update-ref", "refs/remotes/upstream/dev", "dev")
            broken = "entries: [" if missing == "registry syntax" else "entries: false"
            _on_dev(repo, "roadmap/registry.yaml", lambda _: broken, "break registry")
        else:
            _complete_on_dev(repo, "M1.1")
            git(repo, "update-ref", "refs/remotes/upstream/dev", "dev")
            _on_dev(repo, "roadmap/phases/M1.json", lambda _: "{", "break roadmap")
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "bystander")
    [row] = _worker_json(lane, capsys, "list")["workers"]
    assert row["worker_id"] == rec.worker_id and row["orphaned"] is None
    assert _worker_json(lane, capsys, "sync")["orphaned"] == {}
    assert _worker_json(lane, capsys, "terminate", "--orphaned")["terminated"] == []
    assert [r.worker_id for r in holding_slots(lane, ws.list_records(lane))] == [rec.worker_id]


@pytest.mark.parametrize("cause", ["unclaimed", "Complete"])
def test_bystander_cleans_only_worker_with_agreeing_own_refs(bystander, monkeypatch, capsys, cause):
    repo, lane, _ = bystander
    ended = _worker(repo, "M1.1", "idle", branch=BR).worker_id
    monkeypatch.setenv("SPECY_ROAD_INTEGRATION_BRANCH", "bystander")
    kept = _worker(lane, "M1.2", "idle", branch=OTHER).worker_id
    if cause == "unclaimed":
        _unclaim(repo, "M1.1")
        reason = "no claim on M1.1 on dev and upstream/dev"
    else:
        _complete_on_dev(repo, "M1.1")
        reason = "M1.1 is Complete on dev and upstream/dev"
    rows = _worker_json(lane, capsys, "list")["workers"]
    assert {w["worker_id"]: w["orphaned"] for w in rows} == {kept: None, ended: None}
    assert _worker_json(lane, capsys, "terminate", "--orphaned")["terminated"] == []
    git(repo, "push", "-q", "upstream", "dev")
    rows = _worker_json(lane, capsys, "list")["workers"]
    assert {w["worker_id"]: w["orphaned"] for w in rows} == {kept: None, ended: reason}
    assert _worker_json(lane, capsys, "sync")["orphaned"] == {ended: reason}
    assert _worker_json(lane, capsys, "terminate", "--orphaned")["terminated"] == [
        {"worker_id": ended, "node_id": "M1.1", "why": reason}]
    assert _worker_json(lane, capsys, "status", kept)["state"] == "idle"


# --- A1: what holds a slot: starting, running, idle, paused_by_limit; a finished record never does ----------

def test_a_completed_worker_on_a_landed_leaf_frees_its_slot(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    mine = _worker(repo, "M1.1", "idle", session="sid-1")
    _claim(repo, "M1.2", OTHER)
    done = _worker(repo, "M1.2", "completed", branch=OTHER)
    _land(repo, "M1.2")
    assert orphans(repo) == {done.worker_id: "no claim on M1.2 on dev; M1.2 is Complete on dev"}
    assert [r.worker_id for r in holding_slots(repo, ws.list_records(repo))] == [mine.worker_id]
    ops.resume(repo, mine.worker_id)   # the one slot is free: the finished leaf's worker no longer holds it
    assert wait_for_worker(repo, mine.worker_id).state == "idle"
    assert ws.load_record(repo, done.worker_id).state == "completed"   # freed, not closed


@pytest.mark.parametrize("cause", ["claim gone, not Complete", "Complete, still claimed"])
def test_each_ref_cause_alone_orphans_the_worker(tmp_path: Path, cause: str) -> None:
    """Review round 3: claim gone (``registry-prune --remove``, an abandoned leaf) frees the worker whatever the
    leaf's status, and Complete frees it whatever the registry, each once every integration ref agrees."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    mine = _worker(repo, "M1.1", "idle", session="sid-1")
    if cause.startswith("Complete"):
        _claim(repo, "M1.2", OTHER)
        _complete_on_dev(repo, "M1.2")
        why = "M1.2 is Complete on dev"
    else:
        _status_on_dev(repo, "M1.2", "In Progress")   # delegated under a claim since removed; the leaf is open
        why = "no claim on M1.2 on dev"
    gone = _worker(repo, "M1.2", "idle", branch=OTHER)
    assert orphans(repo) == {gone.worker_id: why}
    assert holding_slots(repo, [gone]) == []
    ops.resume(repo, mine.worker_id)   # the one slot is free
    assert wait_for_worker(repo, mine.worker_id).state == "idle"


def test_a_completed_worker_on_an_unfinished_leaf_does_not_hold_its_slot(tmp_path: Path) -> None:
    """M15.26: a completed record keeps the leaf (it is not orphaned) but never takes a max_workers slot."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    mine = _worker(repo, "M1.1", "idle", session="sid-1")
    _claim(repo, "M1.2", OTHER)
    held = _worker(repo, "M1.2", "completed", branch=OTHER)   # a review block may still send it a fix round
    assert orphans(repo) == {}
    assert holding_slots(repo, ws.list_records(repo)) == [mine]
    ops.resume(repo, mine.worker_id)   # the one slot is free: completed does not hold it
    assert wait_for_worker(repo, mine.worker_id).state == "idle"
    assert ws.load_record(repo, held.worker_id).state == "completed"


def test_a_running_worker_on_a_landed_leaf_still_holds_its_slot(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _land(repo, "M1.2")
    running = _worker(repo, "M1.2", "running", branch=OTHER)   # still at work: not this rule's to free
    assert orphans(repo) == {} and holding_slots(repo, [running]) == [running]


def test_a_gone_worktree_alone_orphans_the_worker(tmp_path: Path) -> None:
    """Review round 3: a worktree that is no longer a directory is local state, not a ref snapshot, so it is a
    cause on its own, even on a claimed, open leaf."""
    repo, _ = make_worker_repo(tmp_path)
    wt = tmp_path / "lane"
    shutil.copytree(repo, wt)
    rec = _worker(repo, "M1.1", "idle", branch=BR, worktree=wt)
    shutil.rmtree(wt)
    assert orphans(repo) == {rec.worker_id: f"worktree {wt.resolve()} is gone"}   # M1.1 is claimed, In Progress
    assert holding_slots(repo, [rec]) == []


@pytest.mark.parametrize("stale", ["Complete and unclaimed", "Complete, still claimed"])
def test_a_reopened_leaf_keeps_its_worker_against_a_stale_complete_integration_ref(
        tmp_path: Path, capsys, stale: str) -> None:
    """origin/dev last fetched while the leaf was Complete; dev has since reopened it, claimed. The refs
    disagree, so the worker is not orphaned and survives terminate --orphaned. A completed record still
    takes no max_workers slot."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    mine = _worker(repo, "M1.1", "idle", session="sid-1")
    _claim(repo, "M1.2", OTHER)
    held = _worker(repo, "M1.2", "completed", branch=OTHER)
    if stale.startswith("Complete and"):
        _land(repo, "M1.2")
        _stale_origin(repo)
        _claim(repo, "M1.2", OTHER)
    else:
        _complete_on_dev(repo, "M1.2")
        _stale_origin(repo)
    _status_on_dev(repo, "M1.2", "In Progress")   # reopened on dev
    assert run_worker_cli("worker", "list", "--json", "--repo-root", str(repo)) == 0
    assert {w["worker_id"]: w["orphaned"] for w in json.loads(capsys.readouterr().out)["workers"]} == {
        mine.worker_id: None, held.worker_id: None}
    assert holding_slots(repo, [held]) == []   # completed never takes a slot, even while the refs disagree
    assert [r.worker_id for r in holding_slots(repo, ws.list_records(repo))] == [mine.worker_id]
    assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(repo)) == 0
    assert "No orphaned workers." in capsys.readouterr().out
    assert ws.load_record(repo, held.worker_id).state == "completed"


def test_a_landing_not_yet_on_the_remote_tracking_ref_keeps_the_worker_until_it_is(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _claim(repo, "M1.2", OTHER)
    _stale_origin(repo)   # origin/dev: still claimed, not in its graph
    rec = _worker(repo, "M1.2", "completed", branch=OTHER)
    _land(repo, "M1.2")
    assert orphans(repo) == {} and holding_slots(repo, [rec]) == []   # completed, so no slot, but not orphaned yet
    _stale_origin(repo)   # pushed and fetched: the refs agree
    assert orphans(repo) == {rec.worker_id: "no claim on M1.2 on dev and origin/dev; M1.2 is Complete on dev and origin/dev"}


def test_an_older_lanes_registry_snapshot_neither_frees_nor_keeps_a_worker(tmp_path: Path, capsys) -> None:
    """Two linked worktrees whose registries differ judge a shared worker the same way: by the integration
    branch. One that predates a live claim must not free or end its worker; one that still holds a claim
    since landed must not keep it."""
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    mine = _worker(repo, "M1.1", "idle", session="sid-1")
    old = tmp_path / "old-lane"
    git(repo, "worktree", "add", "-q", "--detach", str(old), BR)   # its registry has no M1.2 claim
    _claim(repo, "M1.2", OTHER)
    new = tmp_path / "new-lane"
    git(repo, "worktree", "add", "-q", "--detach", str(new), "dev")   # its registry has the claim
    held = _worker(repo, "M1.2", "completed", branch=OTHER)
    for lane in (old, new):
        assert run_worker_cli("worker", "list", "--json", "--repo-root", str(lane)) == 0
        assert {w["worker_id"]: w["orphaned"] for w in json.loads(capsys.readouterr().out)["workers"]} == {
            mine.worker_id: None, held.worker_id: None}
        assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(lane)) == 0
        assert "No orphaned workers." in capsys.readouterr().out
        assert holding_slots(lane, [held]) == []   # completed never holds the slot; the lanes still agree it is not orphaned
    assert ws.load_record(repo, held.worker_id).state == "completed"

    _land(repo, "M1.2")   # the leaf really lands; the new lane's snapshot still shows the claim
    assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(new)) == 0
    assert f"{held.worker_id}: terminated (no claim on M1.2 on dev; M1.2 is Complete on dev)" in capsys.readouterr().out
    assert ws.load_record(repo, mine.worker_id).state == "idle"


def test_an_unreadable_integration_registry_keeps_the_worker(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _status_on_dev(repo, "M1.2", "In Progress")   # open, and no claim visible once the registry cannot be read
    rec = _worker(repo, "M1.2", "completed", branch=OTHER)
    _on_dev(repo, "roadmap/registry.yaml", lambda _text: "entries: [\n", "break the registry")
    assert orphans(repo) == {} and holding_slots(repo, [rec]) == []   # not orphaned, and completed takes no slot


def test_no_integration_branch_keeps_the_worker(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    _land(repo, "M1.2")
    rec = _worker(repo, "M1.2", "completed", branch=OTHER)
    git(repo, "branch", "-q", "-m", "dev", "elsewhere")   # neither dev nor origin/dev: nothing authoritative to read
    assert orphans(repo) == {} and holding_slots(repo, [rec]) == []


# --- A2: the refusal names running and held workers apart ---------------------------------------------------------

def test_the_refusal_lists_running_and_held_workers_separately(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    recs = [_worker(repo, "M1.1", s) for s in ("running", "starting", "idle", "completed", "failed")]
    counted = holding_slots(repo, recs)
    assert [r.state for r in counted] == ["running", "starting", "idle"]
    msg = str(lease.slot_error(counted, [], 3))
    assert msg == ("3 workers active, policy max_workers is 3; 2 running: w-0001, w-0002; 1 idle: w-0003; "
                   "`specy-road worker terminate w-0003` frees it, or wait for a running one to finish or raise the limit")
    assert "completed" not in msg and "failed" not in msg
    assert str(lease.slot_error(counted[:2], ["c/w-0009"], 3)) == (
        "2 workers active (and 1 leased by other checkouts: c/w-0009), policy max_workers is 3; "
        "2 running: w-0001, w-0002; wait for one to finish or raise the limit")


@pytest.mark.slow
def test_finished_records_leave_a_slot_and_two_running_workers_refuse(tmp_path: Path, monkeypatch, capsys) -> None:
    """M15.26: 19 completed or failed records plus one running worker, max_workers 2, leave a slot free;
    two running workers refuse. A pid-less running record would be swept to failed before the cap, so the
    sweep is held off: this test is the cap, not the dead-wrapper rule."""
    monkeypatch.setattr(
        "specy_road.orchestration.workers.worker_ops.wrapper_gone", lambda *_a, **_k: False
    )
    repo, _ = make_worker_repo(tmp_path, max_workers=2)
    for n, state in enumerate(["completed"] * 10 + ["failed"] * 9):
        _worker(repo, f"M9.{n}", state)
    running = _worker(repo, "M8.1", "running")
    second = _worker(repo, "M8.2", "running")
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 1
    err = capsys.readouterr().err
    assert (f"2 workers active, policy max_workers is 2; 2 running: {running.worker_id}, {second.worker_id}; "
            "wait for one to finish or raise the limit") in err
    assert "completed" not in err and "failed" not in err
    assert err.rstrip().endswith("M1.1 stays claimed with no worker: retry `specy-road worker delegate M1.1` "
                                 "or release it with `specy-road abort-task-pickup`")
    ws.set_state(repo, second, "failed", pid=None)   # one running left: the slot is free
    assert [r.worker_id for r in holding_slots(repo, ws.list_records(repo))] == [running.worker_id]
    assert run_worker_cli("worker", "delegate", "M1.1", "--model", "opus", "--repo-root", str(repo)) == 0
    assert "max_workers" not in capsys.readouterr().err


# --- A3: list, sync, terminate --orphaned --------------------------------------------------------------------------

def _three(tmp_path: Path) -> tuple[Path, ws.WorkerRecord, ws.WorkerRecord, ws.WorkerRecord]:
    """Two orphans (a landed leaf; a claimed, open leaf whose worktree is gone) and one that owns its open leaf."""
    repo, _ = make_worker_repo(tmp_path)
    _land(repo, "M1.2")
    landed = _worker(repo, "M1.2", "completed", branch=OTHER)
    wt = tmp_path / "lane"
    wt.mkdir()
    git(repo, "worktree", "add", "-q", "-b", "feature/rm-lane", str(wt), "dev")
    no_tree = _worker(repo, "M1.1", "idle", branch=BR, worktree=wt)
    git(repo, "worktree", "remove", "--force", str(wt))
    keep = _worker(repo, "M1.1", "idle", branch=BR)
    return repo, landed, no_tree, keep


def test_list_and_sync_mark_orphaned_workers(tmp_path: Path, capsys) -> None:
    repo, unclaimed, no_tree, keep = _three(tmp_path)
    assert run_worker_cli("worker", "list", "--repo-root", str(repo)) == 0
    lines = capsys.readouterr().out.splitlines()
    assert any(ln.startswith(unclaimed.worker_id) and "orphaned: no claim on M1.2 on dev; M1.2 is Complete on dev" in ln for ln in lines)
    assert any(ln.startswith(no_tree.worker_id) and "orphaned: worktree" in ln for ln in lines)
    assert any(ln.startswith(keep.worker_id) and "orphaned" not in ln for ln in lines)
    assert "(`specy-road worker terminate --orphaned` ends them)" in lines
    assert run_worker_cli("worker", "list", "--json", "--repo-root", str(repo)) == 0
    rows = {w["worker_id"]: w["orphaned"] for w in json.loads(capsys.readouterr().out)["workers"]}
    assert rows[keep.worker_id] is None and rows[unclaimed.worker_id] and rows[no_tree.worker_id]

    assert run_worker_cli("worker", "sync", "--ack", "--json", "--repo-root", str(repo)) == 0
    assert set(json.loads(capsys.readouterr().out)["orphaned"]) == {unclaimed.worker_id, no_tree.worker_id}
    assert run_worker_cli("worker", "sync", "--repo-root", str(repo)) == 0   # no new events: orphans still shown
    out = capsys.readouterr().out
    assert "No new worker events." in out and f"orphaned: {unclaimed.worker_id} (no claim on M1.2" in out


def test_terminate_orphaned_ends_every_orphan_in_one_step(tmp_path: Path, capsys) -> None:
    repo, unclaimed, no_tree, keep = _three(tmp_path)
    assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(repo)) == 0
    out = capsys.readouterr().out
    assert f"{unclaimed.worker_id}: terminated (no claim on M1.2 on dev; M1.2 is Complete on dev)" in out
    assert f"{no_tree.worker_id}: terminated (worktree" in out
    assert [ws.load_record(repo, r.worker_id).state for r in (unclaimed, no_tree, keep)] == ["terminated", "terminated", "idle"]
    assert ws.events_since(repo, unclaimed.worker_id)[-1].type == "terminated"
    assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(repo)) == 0
    assert "No orphaned workers." in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["w-0001", "--orphaned"], ["--orphaned", "--op-id", "x"]])
def test_terminate_takes_one_worker_or_orphaned(tmp_path: Path, argv: list[str]) -> None:
    repo, _ = make_worker_repo(tmp_path)
    assert run_worker_cli("worker", "terminate", *argv, "--repo-root", str(repo)) == 2   # argparse's usage error


def test_terminate_one_worker_still_works(tmp_path: Path, capsys, monkeypatch) -> None:
    repo, _ = make_worker_repo(tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    missing = ("worker", "terminate", "w-0001", "--op-id", "missing", "--repo-root", str(repo))
    assert run_worker_cli(*missing) == 1
    rec = _worker(repo, "M1.1", "completed", branch=BR)
    assert run_worker_cli(*missing) == 1  # replay the refusal even though the worker exists now
    assert run_worker_cli("worker", "terminate", rec.worker_id, "--repo-root", str(repo)) == 0
    assert f"{rec.worker_id}: terminated" in capsys.readouterr().out
    assert ws.load_record(repo, rec.worker_id).state == "terminated"


@pytest.mark.parametrize("legacy", [False, True], ids=["ended-foreign-scope", "unstamped-rc6"])
def test_person_can_close_only_the_record_of_an_unknown_turn(tmp_path, monkeypatch, capsys, legacy):
    repo, _ = make_worker_repo(tmp_path, max_workers=1)
    remote, _ = remote_and_clone(tmp_path, repo)
    rec = _worker(repo, "M1.1", "running", branch=BR, session="sid-1")
    # The observer has a live process with the same numeric PID as the recorded writer.
    old_scope = {**ws.current_process_scope(), "namespace": "ended-launcher-scope"}
    with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                          stdin=subprocess.PIPE, start_new_session=True) as other:
        try:
            ws.mutate(repo, rec, lambda r: r.__dict__.update(
                pid=other.pid, pgid=other.pid, harness_pid=other.pid, process_scope=old_scope,
                wrapper_token="old-turn", queued_message="follow up", flags=[ws.FLAG_UNDELIVERED],
            ))
            # On Linux stamp the active record inside a short-lived launcher's namespace, then
            # let that namespace exit. Elsewhere the recorded foreign namespace models the same view.
            unshare = ["unshare", "-Urpf", "--mount-proc"]
            if (not legacy and sys.platform == "linux" and shutil.which("unshare")
                    and subprocess.run([*unshare, "true"], capture_output=True).returncode == 0):
                stamp = (
                    "from pathlib import Path; import sys; "
                    "from specy_road.orchestration.workers import worker_state as ws; "
                    "root = Path(sys.argv[1]); rec = ws.load_record(root, sys.argv[2]); "
                    "ws.mutate(root, rec, lambda r: setattr(r, 'process_scope', ws.current_process_scope()))"
                )
                subprocess.run([*unshare, sys.executable, "-c", stamp, str(repo), rec.worker_id],
                               check=True, timeout=15)
                stamped = ws.load_record(repo, rec.worker_id).process_scope
                here = ws.current_process_scope()
                assert stamped["namespace"] != here["namespace"]
                assert (stamped["machine"], stamped["boot"]) == (here["machine"], here["boot"])
            if legacy:
                path = ws.record_path(repo, rec.worker_id)
                saved = yaml.safe_load(path.read_text())
                del saved["process_scope"]
                path.write_text(yaml.safe_dump(saved))
            lease.acquire_lease(repo, rec, new=True)
            cmd = ("worker", "terminate", rec.worker_id, "--repo-root", str(repo))
            ops.sync(repo, ack=True)
            monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
            monkeypatch.setenv("CLAUDECODE", "1")
            if hasattr(os, "openpty"):
                master, terminal = os.openpty()
                try:
                    os.write(master, f"close {rec.worker_id} turn old-turn\n".encode())
                    with os.fdopen(terminal) as tty, monkeypatch.context() as caller:
                        caller.setattr(sys, "stdin", tty)
                        assert tty.isatty() and run_worker_cli(*cmd) == 1
                    assert "type 'close" not in capsys.readouterr().err
                finally:
                    os.close(master)
            else:
                assert run_worker_cli(*cmd) == 1
            assert run_worker_cli("worker", "terminate", "--orphaned", "--repo-root", str(repo)) == 0
            assert holding_slots(repo, ws.list_records(repo))[0].worker_id == rec.worker_id
            assert remote_leases(remote) == [f"{lease.checkout_id(repo)}/{rec.worker_id}"]
            assert other.poll() is None

            monkeypatch.delenv("CLAUDECODE")
            monkeypatch.setattr("builtins.input", lambda: f"close {rec.worker_id} turn old-turn")
            assert run_worker_cli(*cmd, "--op-id", "person-close") == 0
            assert "liveness unknown" in capsys.readouterr().err
            assert run_worker_cli(*cmd, "--op-id", "person-close") == 0
            assert "already applied" in capsys.readouterr().out
            ended = ws.load_record(repo, rec.worker_id)
            assert ended.state == "terminated" and ended.queued_message is None
            assert ws.FLAG_UNDELIVERED not in ended.flags
            assert holding_slots(repo, [ended]) == [] and remote_leases(remote) == []
            assert other.poll() is None
            [closed] = [e for e in ws.events_since(repo, rec.worker_id) if e.type == "terminated"]
            assert "Person confirmed" in closed.summary and "old-turn" in closed.summary
        finally:
            other.stdin.close()


@pytest.mark.parametrize("case", [
    "cancel", "eof", "wrong worker", "wrong turn", "changed turn", "changed queue",
    "changed holder", "changed visibility", "pipe", "role", "worker",
])
def test_record_close_requires_current_personal_confirmation(tmp_path, monkeypatch, case):
    from specy_road.orchestration.workers import worker_process

    repo, _ = make_worker_repo(tmp_path)
    rec = _worker(repo, "M1.1", "running", branch=BR)
    ws.mutate(repo, rec, lambda r: r.__dict__.update(
        pid=123, pgid=123, wrapper_token="turn-a", queued_message="old",
        process_scope={**ws.current_process_scope(), "namespace": "foreign"},
    ))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: case != "pipe")
    if case == "role":
        monkeypatch.setenv("SPECY_ROAD_ORCHESTRATION_ROLE", "executor")
    if case == "worker":
        monkeypatch.setenv("SPECY_ROAD_WORKER_ID", rec.worker_id)

    def reply():
        if case in {"pipe", "role", "worker"}:
            pytest.fail("An unattended caller received a confirmation prompt")
        if case == "eof":
            raise EOFError
        if case == "changed turn":
            ws.mutate(repo, rec, lambda r: setattr(r, "wrapper_token", "turn-b"))
        if case == "changed queue":
            ws.mutate(repo, rec, lambda r: setattr(r, "queued_message", "new"))
        if case == "changed holder":
            ws.set_lease(repo, rec, "human")
        if case == "changed visibility":
            monkeypatch.setattr(worker_process, "current_process_scope",
                                lambda: {**rec.process_scope, "boot": "later-boot"})
        answers = {"cancel": "", "wrong turn": f"close {rec.worker_id} turn turn-b",
                   "wrong worker": "close w-9999 turn turn-a"}
        return answers.get(case, f"close {rec.worker_id} turn turn-a")

    monkeypatch.setattr("builtins.input", reply)
    assert run_worker_cli("worker", "terminate", rec.worker_id, "--repo-root", str(repo)) == 1
    after = ws.load_record(repo, rec.worker_id)
    assert after == rec and after.state == "running" and after.queued_message
    assert all(e.type != "terminated" for e in ws.events_since(repo, rec.worker_id))


# --- A3: finish-this-task ------------------------------------------------------------------------------------------

@pytest.mark.slow
def test_finish_terminates_the_finished_leafs_idle_and_completed_workers(tmp_path: Path, monkeypatch, capsys) -> None:
    repo, _bare = merge_mode_repo(tmp_path, monkeypatch)
    done = _worker(repo, "M1.1", "completed", branch=BR)
    idle = _worker(repo, "M1.1", "idle", branch=BR)
    running = _worker(repo, "M1.1", "running", branch=BR)   # mid-turn: finish leaves it alone
    other = _worker(repo, "M1.2", "idle", branch=OTHER)     # another leaf's
    assert exit_fn(finish_task.main, ["--repo-root", str(repo)]) == 0
    out = capsys.readouterr().out
    assert f"[ok] terminated worker {done.worker_id}: M1.1 finished while {done.worker_id} was completed" in out
    assert f"[ok] terminated worker {idle.worker_id}: M1.1 finished while {idle.worker_id} was idle" in out
    states = {r.worker_id: r.state for r in ws.list_records(repo)}
    assert states == {done.worker_id: "terminated", idle.worker_id: "terminated",
                      running.worker_id: "running", other.worker_id: "idle"}
    assert ws.events_since(repo, done.worker_id)[-1].type == "terminated"


def test_end_finished_workers_with_none_ends_nothing(tmp_path: Path) -> None:
    repo, _ = make_worker_repo(tmp_path)
    assert end_finished_workers(repo, "M1.1") == []
    assert not ws.workers_dir(repo).exists()   # no lock taken: a checkout with no workers gets no work/.workers/
