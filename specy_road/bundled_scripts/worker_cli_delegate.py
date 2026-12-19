"""The worker delegate command and its report of the executor's first-turn input."""

from __future__ import annotations

import argparse
from pathlib import Path

from specy_road.cli_args import add_json_arg, add_model_arg
from specy_road.fs_atomic import read_text_exact
from specy_road.orchestration import HARNESSES, WorkerError, rework_check
from specy_road.orchestration import worker_ops as ops
from specy_road.runtime_paths import add_repo_root_arg


def add_delegate_parser(ws, handler, offline_arg) -> None:
    """Register the options for launching a leaf's executor."""
    sp = ws.add_parser("delegate", help="Launch a worker for a claimed leaf and return at once")
    sp.add_argument("node_id", help="A claimed leaf, or a chore slug (`specy-road chore start`)")
    add_model_arg(sp, help="Roster id (executor role); a chore's default is its own --model")
    sp.add_argument("--harness", choices=HARNESSES, help="Override the roster entry's harness")
    sp.add_argument("--worktree",
                    help="Run in this checkout (default: this one if it has the claim's branch, "
                         "else a linked worktree)")
    offline_arg(sp)
    sp.add_argument("--rework", action="store_true",
                    help="Take over after blocking reviews or a terminated or failed worker")
    sp.add_argument("--note", dest="note_file", metavar="FILE",
                    help="Include this UTF-8 coordinator note in the executor's first turn")
    add_json_arg(sp)
    sp.add_argument("--op-id", metavar="ID")
    add_repo_root_arg(sp)
    sp.set_defaults(func=handler)


def _read_note(path: str) -> str:
    try:
        note = read_text_exact(Path(path))
    except (OSError, UnicodeDecodeError) as exc:
        raise WorkerError(f"cannot read --note {path}: {exc}") from None
    if not note.strip():
        raise WorkerError(f"--note {path} is empty")
    return note


def _pickup_notice(ns: argparse.Namespace, state: dict, model: str) -> str:
    """Say what the first-turn input leaves out; nothing records whether the pickup prompt changed."""
    notice = (f"Any edits to {state['pickup_path']} after pickup are omitted from "
              f"{state['prompt_path']}; specy-road does not track whether "
              f"{state['pickup_path']} changed.")
    if ns.note is None:
        notice += (f" Use `specy-road worker delegate {ns.node_id} --model {model} --note FILE` "
                   "to include a coordinator note on a new launch.")
    return notice


def _delegate_lines(node_id: str, state: dict) -> list[str]:
    verb = "delegated" if state["created"] else "already active"
    lines = [f"{state['worker_id']}: {verb} — {node_id} on "
             f"{state['harness']}/{state['model']} in {state['worktree']}"]
    if state.get("prompt_path"):
        lines.append(f"First-turn input: {state['prompt_path']} (SHA-256 {state['contract_hash']})")
    lines.extend(state[k] for k in ("pickup_notice", "note_notice") if k in state)
    lines.append("Poll with `specy-road worker sync`.")
    if "warning" in state:
        lines.append(state["warning"])
    return lines


def run_delegate(ns: argparse.Namespace, mutate) -> int:
    """Read the note once so the operation key and the launched prompt bind the same content."""
    ns.note = _read_note(ns.note_file) if ns.note_file is not None else None

    def launch(root):
        if ns.rework:
            rework_check(root, ns.node_id)
        rec, created = ops.delegate(root, ns.node_id, ns.model, harness=ns.harness,
                                    worktree=Path(ns.worktree) if ns.worktree else None,
                                    offline=ns.offline, rework=ns.rework, note=ns.note)
        state = dict(worker_id=rec.worker_id, created=created, state=rec.state,
                     worktree=rec.worktree, harness=rec.harness, model=rec.model, pid=rec.pid,
                     **ops.delegate_input(root, rec))
        if state.get("pickup_path"):
            state["pickup_notice"] = _pickup_notice(ns, state, rec.model)
        if ns.note is not None and not created:
            state["note_notice"] = "The active worker keeps its original first-turn input."
        if created and rec.harness == "codex":
            state["warning"] = (
                "The default Codex profile does not inherit the operator's project trust. "
                "You cannot rely on project-local hooks. After the turn, see post_run_check "
                f"in `specy-road worker events {rec.worker_id} --json`."
            )
        return state

    return mutate(ns, "delegate", launch, lambda state: _delegate_lines(ns.node_id, state))
