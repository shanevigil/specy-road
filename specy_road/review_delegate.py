"""``specy-road review delegate``: run one rostered reviewer on its harness, as ``worker delegate`` runs an executor.

The reviewer prompt is :func:`build_prompt`'s (``prompt --role reviewer``), so
the reviewer keeps the packet-only, edit-nothing rules. The roster entry's
harness runs it through the worker adapters: a ``claude-code`` entry without
``channels.cli`` runs bare or explicit (:func:`specy_road.reviewer_auth.claude_reviewer_mode`,
:meth:`ClaudeCode.reviewer_launch`) with a session
id chosen up front, a ``codex`` or ``cursor`` one its adapter's read-only
reviewer command, any other its ``channels.cli``. Unlike a worker, the
command waits for the turn: a reviewer has one job, and its outcome is whether
a valid ``REVIEW-<model>.md`` for the commit under review exists afterwards,
filed by specy-road from the run's final JSON (:func:`file_review`): a run that
wrote anything else is a review failure, one with no valid JSON a rerun request.
A custom command gets its program's structured-output flags (:func:`reviewer_cli`),
and one leaf's reviewer runs take turns (:func:`review_run_lock`).

``work/reviews/<NODE_ID>/RUN-<model>.json`` records the run: the commit it was
for, the native session id (``--resume`` continues that session), each attempt
and the final ``state``, ``complete`` or ``incomplete``. A provider capacity or
rate-limit error is retried with doubling backoff, at most ``--retries`` times.
``handoff status`` and ``review list`` read these files, so a run that left an
older commit's record in place is reported as incomplete for the current
commit, never as that record's verdict. Raw output goes to ``RUN-<model>.log``. Before a run starts, the
previous round's record, log and notes are kept under ``history/`` (:func:`specy_road.review_usage.archive_round`).

After a last attempt that exited 0 with no capacity error, an answer ``review record`` refuses gets one repair turn
(M21.35, :func:`_repair`): the refusal text, whole, and the notes rules
(:func:`~specy_road.review_record_write.repair_prompt`), checked like the first turn. So does an answer that does not
parse (M21.42): the rerun reason, as specy-road's reading of the final message (:func:`_answer_failure`). The record keeps the first reason as ``refusal``, its kind (``parse`` or
``record``; missing is ``record``) as ``refusal_kind``, and marks the repair turn's attempts ``repair: true``;
``--resume`` of an incomplete run that kept one sends that repair prompt instead of the continue prompt.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from specy_road.archive_deep import sha256_file
from specy_road.cli_args import add_json_arg, add_model_arg, add_ref_arg
from specy_road.errors import SpecyError, inherited_init
from specy_road import safe_write
from specy_road.clock import utc_now_iso
from specy_road.orchestration.records.chore_records import chore_prompt, chore_target, load_chore
from specy_road.bundled_scripts.role_prompt import build_prompt
from specy_road.git_subprocess import git_root
from specy_road.orchestration.guard.orchestration_role_env import role_env
from specy_road.orchestration.orchestrate_assign import (
    guidance_bypass_refusal, guidance_bypass_warning,
)
from specy_road.orchestration_config import OPERATOR_ROLE_MESSAGE, human_identity
from specy_road.orchestration_pinned import pinned_config, pinned_profile_for_entry
from specy_road.review_delegate_harness import HarnessSetupError, _Harness
from specy_road.review_delegate_packet import ensure_packet
from specy_road.review_gate import writers
from specy_road.review_files import PACKET_NAME, reviews_dir, reviews_listing
from specy_road.review_answer import stream_lines
from specy_road.review_model_check import check_note, check_run, rostered
from specy_road.review_answer import Rerun
from specy_road.review_record_write import (Outcome, ReviewRunBusy, answer_scratch, attempt_text,
                                            close_review_run, delegate_turn, file_review, final_answer, refusal_summary,
                                            repair_prompt, review_run_lock, snapshot, write_schema)
from specy_road.review_write_check import ancestor_symlink, path_ancestor_link
from specy_road.review_run_status import superseded_by
from specy_road.review_target import ReviewTarget, ReviewTargetError, resolve_target, same_commit
from specy_road.review_usage import add_parser as add_usage_parser, archive_round
from specy_road.reviewer_run_failure import capacity_error, valid_record  # noqa: F401 — re-exported
from specy_road.reviewer_run_failure import gate_policy_summary as _gate_policy_summary
from specy_road.reviewer_run_failure import (OPEN_RUN, _read_json, close_run, run_path as _run_path, save_run,
                                             turn_capacity_error)
from specy_road.runtime_paths import add_repo_root_arg, resolve_repo_root
from specy_road.orchestration.workers.worker_adapters import Unsupported
from specy_road.orchestration.workers.worker_lock import WorkerError
from specy_road.orchestration.workers.worker_sessions import check_session_id

RUN_PREFIX = "RUN-"
DEFAULT_RETRIES = 3
DEFAULT_BACKOFF = 30.0
#: A chore reviewer's resume (chore_cli): it writes its own verdict file, so there is no JSON object to repeat.
CHORE_RESUME_PROMPT = ("Continue the review from where you stopped. If you already filed your verdict, say so and "
                       "stop.\n")
RESUME_PROMPT = ("Continue the review from where you stopped. Your final message must be exactly the one JSON object "
                 "the review prompt's last section describes, repeated in full if you already gave it, with nothing "
                 "before or after it: specy-road files the record from it.\n")


class DelegateError(SpecyError):
    """A refusal, with the sentence the CLI prints."""

    __init__ = inherited_init


def run_path(repo_root: Path, node_id: str, model: str) -> Path:
    return _run_path(repo_root, node_id, model)


def load_run(repo_root: Path, node_id: str, model: str) -> dict[str, Any] | None:
    return _read_json(run_path(repo_root, node_id, model))


def _entry(repo_root: Path, model: str) -> dict[str, Any]:
    config, err = pinned_config(repo_root)
    if err:
        raise DelegateError(f"orchestration config: {err}")
    entry = next((e for e in config.get("roster") or [] if e.get("id") == model), None)
    if entry is None:
        raise DelegateError(f"{model!r} is not in the roster (roadmap/orchestration.yaml)")
    if human_identity(model, entry.get("family")):
        raise DelegateError(OPERATOR_ROLE_MESSAGE)
    return entry


def _guidance_check(repo_root: Path, entry: dict[str, Any]) -> None:
    """:func:`guidance_bypass_refusal` as a :class:`DelegateError`; the opted-in warning, once per launch, on stderr."""
    config, err = pinned_config(repo_root)
    prof = pinned_profile_for_entry(repo_root, entry)
    if why := f"orchestration config: {err}" if err else guidance_bypass_refusal(config, entry, prof, repo_root):
        raise DelegateError(why)
    if note := guidance_bypass_warning(config, entry, prof, repo_root):
        print(note, file=sys.stderr)


def _preflight(entry: dict[str, Any], cwd: Path) -> None:
    cmd = entry.get("preflight")
    if cmd and subprocess.run(str(cmd), shell=True, cwd=cwd, check=False,
                              env=role_env(os.environ, "reviewer")).returncode != 0:
        raise DelegateError(f"preflight failed: {cmd}; nothing was launched")


def _no_model_refusal(model: str, harness: str) -> str:
    return (f"{model}: no model would be passed to {harness}, so it would run its own default model; "
            "set harness_model on the roster entry, or routing: dynamic to accept the harness's choice")


def _span_text(owned: Path, log: Path, attempt: dict[str, Any]) -> str:
    """The attempt's log span. A symlink at any ancestor from the saved root yields ``""``: the log is not opened."""
    if path_ancestor_link(owned, log) is not None:
        return ""
    return attempt_text(log, attempt)


def _model_check(repo_root: Path, model: str, log: Path, attempt: dict[str, Any],
                 owned: Path) -> tuple[str | None, tuple[str | None, str]]:
    text_out = _span_text(owned, log, attempt)
    rev_entry, prof = rostered(repo_root, model)
    reported, state = check_run(text_out, rev_entry, prof)
    if note := check_note(state, reported, model, rev_entry, prof):
        print(note, file=sys.stderr)
    return reported, (reported, state)


def _reviewer_prompt(repo_root: Path, t: ReviewTarget, model: str, ref: str | None) -> str:
    text, _prof, err = build_prompt(repo_root, t.node["id"], role="reviewer", model=model, ref=ref)
    if err:
        raise DelegateError(err)
    return text


def _start(repo_root: Path, t: ReviewTarget, model: str, ref: str | None, h: _Harness,
           prev: dict | None) -> tuple[str, str | None, tuple[str, str] | None]:
    """``(prompt text, session to resume, stored (refusal, kind))``; refuses a resume the record cannot support. A
    resume of an incomplete run that kept a refusal (M21.35, M21.42) is the repair turn's: the stored refusal and its
    ``refusal_kind`` (``record`` when missing) are returned and the prompt text is the full prompt."""
    if prev is None and t.node.get("chore"):
        return chore_prompt(t.node["chore"], "reviewer", model, repo_root, commit=t.commit), None, None
    if prev is None:
        return _reviewer_prompt(repo_root, t, model, ref), None, None
    if not h.can_resume:
        raise Unsupported(f"unsupported by {h.harness}: resume")
    if not prev.get("session_id") or prev.get("harness") != h.harness:
        raise DelegateError(f"no recorded {h.harness} reviewer session for {model!r} on {t.node['id']}; "
                            "delegate without --resume")
    if not same_commit(repo_root, prev.get("commit"), t.commit):
        raise DelegateError(f"the recorded session reviewed {str(prev.get('commit'))[:12]}, not the commit under "
                            f"review {str(t.commit)[:12]}; delegate without --resume for a fresh review")
    session = check_session_id(h.harness, prev["session_id"])
    refusal = prev.get("refusal")
    if prev.get("state") == "incomplete" and isinstance(refusal, str):
        kind = "parse" if prev.get("refusal_kind") == "parse" else "record"
        return _reviewer_prompt(repo_root, t, model, ref), session, (refusal, kind)
    return (RESUME_PROMPT if t.node.get("chore") else _reviewer_prompt(repo_root, t, model, ref)), session, None


def _attempts(h: _Harness, run: dict[str, Any], path: Path, prompts: tuple[Path, Path], session: str | None,
              retries: int, backoff: float, sleep: Callable[[float], None], owned: Path) -> str:
    """Turns until one ends without a capacity error or the retries are spent; returns why it failed, if it did.

    A retry resumes the session the harness reported, with the continue prompt; with none reported
    (the provider refused before the session started) it launches afresh with the full prompt. An attempt launched
    while the run holds a ``refusal`` is a repair turn's (M21.35: :func:`_repair`, or a ``--resume`` that sends the
    stored one) and is marked ``repair: true``, capacity retries included.
    """
    reason = ""
    for n in range(retries + 1):
        # each attempt's answer starts absent: a resumed turn (a Codex resume writes no -o file) never files an earlier one's
        if h.output is not None:
            h.output.unlink(missing_ok=True)
        launch = h.launch(prompts[1] if session else prompts[0], session)
        turn = delegate_turn(h.adapter, h.harness, h.log, h.cwd, launch)
        run["session_id"] = turn["session_id"] or launch.session_id or run["session_id"]
        if turn["session_id"] and h.can_resume:
            session = check_session_id(h.harness, turn["session_id"])
        failed = turn["exit"] != 0 or bool(turn["errors"])
        cap = turn_capacity_error(turn["errors"], turn["tail"]) if failed else None
        said = cap or next(iter(turn["errors"]), "")
        if failed and not said:   # no parsed error: the last non-blank line of this turn's log span (the harness's own)
            lines = [ln.strip() for ln in _span_text(owned, h.log, turn).splitlines() if ln.strip()]
            said = lines[-1][:200] if lines else "no error text"
        run["attempts"].append({"at": utc_now_iso(), "exit": turn["exit"], "capacity": bool(cap), "error": said[:300] or None,
                                "log_start": turn["log_start"], "log_end": turn["log_end"],   # the span run_text reads
                                "log_sha256": turn["log_sha256"], **({"repair": True} if "refusal" in run else {})})
        if path.is_symlink():   # replaced below, never followed; the tripwire still reports it (review_write_check)
            h.replaced.append(path)
        _save(path, run)
        if not cap:
            return f"harness exited {turn['exit']}: {said[:200]}" if failed else ""
        reason = f"capacity error after {n + 1} attempt(s): {cap[:200]}"
        if n < retries:
            sleep(backoff * 2 ** n)
    return reason


def _save(path: Path, run: dict[str, Any]) -> None:
    """Write the run record unless a symlink sits between the project and it: nothing is created through one."""
    if ancestor_symlink(path) is None:
        save_run(path, run)


def _prompt_path(repo_root: Path, node_id: str, model: str, suffix: str = "") -> Path:
    return repo_root / "work" / f"prompt-{node_id}-reviewer-{model}{suffix}.md"


def _prompt_file(repo_root: Path, node_id: str, model: str, text: str, suffix: str = "") -> Path:
    p = _prompt_path(repo_root, node_id, model, suffix)
    safe_write.write(repo_root, p, text)   # refused before the caller launches
    return p


def _prompt_pair(repo_root: Path, node_id: str, model: str, first: tuple[str, str],
                 second: tuple[str, str]) -> tuple[Path, Path]:
    """Both prompt files checked before either is written, so a link at the second name writes nothing."""
    safe_write.check_all(repo_root, (_prompt_path(repo_root, node_id, model, first[0]),
                                     _prompt_path(repo_root, node_id, model, second[0])))
    return (_prompt_file(repo_root, node_id, model, first[1], first[0]),
            _prompt_file(repo_root, node_id, model, second[1], second[0]))


def _repair_prompts(repo_root: Path, node_id: str, model: str, text: str, refusal: str,
                    kind: str) -> tuple[Path, Path]:
    """The repair turn's pair for :func:`_attempts`: the full prompt plus the repair section (a fresh launch), and
    the repair section alone (a resumed one), so every launch of the phase carries the refusal of ``kind``."""
    section = repair_prompt(refusal, kind)
    return _prompt_pair(repo_root, node_id, model, ("-repair-full", text.rstrip("\n") + "\n\n" + section),
                        ("-repair", section))


def _file(repo_root: Path, node_id: str, model: str, reviews: Path, h: _Harness, run: dict[str, Any],
          before: Any, cwd: Path, ref: str | None, sign_key: Path | None, answer: Path) -> Outcome:
    """File the last attempt's answer, its model checked from that attempt's own log span, against ``before``. A
    last attempt that ended with a capacity error has no answer (M22.16, D17): an empty rerun reason, so the run's
    reason is the capacity reason alone; the write check still runs."""
    attempt = run["attempts"][-1] if run["attempts"] else {}
    reported, model_check = _model_check(repo_root, model, h.log, attempt, before.owned)
    run["reported_model"] = reported
    return file_review(repo_root, node_id, model, reviews, answer=Rerun("") if attempt.get("capacity") else
                       final_answer(h.adapter, _span_text(before.owned, h.log, attempt), answer),
        before=before, after=snapshot(cwd, reviews, model, before).with_symlinks(h.replaced), ref=ref,
        launch_mode=h.launch_mode, sign_key=sign_key, model_check=model_check, cwd=cwd)


def _answer_failure(filed: Outcome | None) -> tuple[str, str] | None:
    """``(reason, kind)`` of an answer-level failure the one repair turn carries: ``review record``'s refusal
    (``record``, M21.35) or specy-road's parse reason (``parse``, M21.42); ``None`` for anything else (recorded, a
    review failure, an unreadable run log, a chore run). :func:`_delegate_locked` launches the repair turn only after
    a clean last attempt (exit 0, no capacity error), whatever the kind."""
    if filed is None:
        return None
    return (filed.refusal, "record") if filed.refusal else (filed.parse, "parse") if filed.parse else None


def _repair(repo_root: Path, node_id: str, model: str, reviews: Path, h: _Harness, run: dict[str, Any], path: Path,
            cwd: Path, text: str, first: Outcome, failure: tuple[str, str], retries: int, backoff: float, sleep: Callable[[float], None],
            ref: str | None, sign_key: Path | None, answer: Path) -> tuple[str, Outcome]:
    """The one repair turn after ``review record`` refused ``first`` (M21.35) or its answer did not parse (M21.42):
    the session's resume when the harness can, else a fresh launch with the full prompt ``text``, both carrying the
    reason through every capacity retry; checked for writes against a snapshot taken right before it. Returns
    ``(capacity reason, outcome)``; an outcome other than ``recorded`` (a second failure too) names the first reason
    before its own."""
    run["refusal"], run["refusal_kind"] = failure
    prompts = _repair_prompts(repo_root, node_id, model, text, run["refusal"], run["refusal_kind"])
    session = check_session_id(h.harness, run["session_id"]) if h.can_resume and run["session_id"] else None
    before = snapshot(cwd, reviews, model)
    reason = _attempts(h, run, path, prompts, session, retries, backoff, sleep, before.owned)   # marked repair
    filed = _file(repo_root, node_id, model, reviews, h, run, before, cwd, ref, sign_key, answer)
    # the first refusal stays in the reason, whatever ended the repair turn; after a capacity error none (D17)
    if filed.state != "recorded" and filed.reason:
        filed = replace(filed, reason=f"{first.reason}; after the repair turn, {filed.reason}")
    return reason, filed


def _close(repo_root: Path, t: ReviewTarget, model: str, run: dict[str, Any], path: Path, reason: str,
           filed: Outcome | None, owned: Path) -> None:
    """Close the run from its filing outcome and the last attempt (:func:`close_review_run`). A chore run files
    nothing (``filed`` is ``None``: its reviewer wrote its own verdict file, M8.2), so ``close_run`` judges it by
    that file. ``owned`` is the project root saved before the run; a linked ``work`` is not read for the tail."""
    last = run["attempts"][-1] if run["attempts"] else {}
    tail = stream_lines(_span_text(owned, path.with_suffix(".log"), last))[-20:]   # the last attempt only
    errors = [last["error"]] if last.get("error") else []
    if filed is None:
        close_run(repo_root, t, model, run, exit_code=last.get("exit"), errors=errors, tail=tail, reason_prefix=reason)
        return
    close_review_run(repo_root, t, model, run, replace(filed, exit=last.get("exit")), reason=reason, errors=errors,
                     tail=tail)


def _delegate_locked(repo_root: Path, t: ReviewTarget, node_id: str, model: str, entry: dict[str, Any], h: _Harness,
                     path: Path, reviews: Path, cwd: Path, chore: bool, ref: str | None, resume: bool,
                     retries: int, backoff: float, sleep: Callable[[float], None], sign_key: Path | None,
                     answer: Path) -> dict[str, Any]:
    h.output = None if chore else answer
    prev = (load_run(repo_root, node_id, model) or {}) if resume else None
    packet_state = {}
    if not chore:
        ensure_packet(repo_root, t, ref)
        packet_state["packet_sha256"] = sha256_file(reviews / PACKET_NAME)
    text, session, stored = _start(repo_root, t, model, ref, h, prev)
    _preflight(entry, cwd)   # M8.3: after the lock, before the RUN record is saved
    if h.note:   # bare mode and the subscription login, same sentence prompt prints
        print(h.note, file=sys.stderr)
    if h.api_id is None and entry.get("routing") != "dynamic":
        raise DelegateError(_no_model_refusal(model, h.harness))
    resume_text = CHORE_RESUME_PROMPT if chore else RESUME_PROMPT
    prompts = (_repair_prompts(repo_root, node_id, model, text, *stored) if stored is not None else
               _prompt_pair(repo_root, node_id, model, ("", text), ("-resume", resume_text)))
    if prev and packet_state and prev.get("packet_sha256") != packet_state["packet_sha256"]:
        prompts = (prompts[0], prompts[0])   # this session needs the updated packet
    archive_round(repo_root, node_id, model)   # M14.6: the previous round's RUN json, log and notes, kept in history/
    run = {"node_id": node_id, "model": model, "harness": h.harness, "ref": t.ref, "commit": t.commit,
           "state": "running", "session_id": session, "resumed": resume, "source": "review-delegate",
           "started_at": utc_now_iso(), "ended_at": None, "attempts": [], "events": [], "reason": None,
           "launch_mode": h.launch_mode, "requested_model": h.api_id, "reported_model": None,
           "log": str(path.with_suffix(".log")), **packet_state}
    if stored is not None:   # this resume is the repair turn: it gets no second one
        run["refusal"], run["refusal_kind"] = stored
    _save(path, run)
    h.log = path.with_suffix(".log")
    try:
        # M8.3's read-only check and filing are for roadmap reviews; a chore reviewer files its own verdict file.
        if not chore:
            write_schema(repo_root, reviews, ref)   # before the snapshot: the reviewer must not change it
        before = snapshot(cwd, reviews, model) if not chore else None
        owned = before.owned if before is not None else Path()
        reason = _attempts(h, run, path, prompts, session, retries, backoff, sleep, owned)
        filed = None if before is None else _file(repo_root, node_id, model, reviews, h, run, before, cwd, ref,
                                                  sign_key, answer)
        last = run["attempts"][-1] if run["attempts"] else {}
        failure = _answer_failure(filed)
        if failure and "refusal" in run:   # the resumed repair turn failed again: no further turn
            first = (run["refusal"] if run.get("refusal_kind") == "parse" else
                     refusal_summary(run["refusal"], node_id, model))
            filed = replace(filed, reason=f"{first}; after the repair turn, {filed.reason}")
        elif failure and last.get("exit") == 0 and not last.get("capacity"):   # one repair turn, after a clean attempt
            reason, filed = _repair(repo_root, node_id, model, reviews, h, run, path, cwd, text, filed, failure,
                                    retries, backoff, sleep, ref, sign_key, answer)
        _close(repo_root, t, model, run, path, reason, filed, owned)
    except BaseException as e:   # an interrupt or a launch refusal still closes the record
        close_review_run(repo_root, t, model, run, Outcome("rerun", f"interrupted: {e or type(e).__name__}", exit=None))
        raise
    finally:
        run["ended_at"] = utc_now_iso()
        _save(path, run)
    return run


def delegate(repo_root: Path, node_id: str, model: str, *, ref: str | None = None, resume: bool = False,
             retries: int = DEFAULT_RETRIES, backoff: float = DEFAULT_BACKOFF, worktree: Path | None = None,
             sleep: Callable[[float], None] = time.sleep, sign_key: Path | None = None) -> dict[str, Any]:
    """Run the reviewer until it ends or runs out of capacity retries; returns the run record. ``sign_key``
    signs the filed record (``review record --sign-key``).

    ``node_id`` may be a chore slug started with ``--review`` (chore_cli): the reviewer runs in its worktree."""
    chore = load_chore(repo_root, node_id)
    if chore is not None:
        if chore.get("closed_at") or not chore["review"]:
            raise DelegateError(f"chore {node_id} is closed" if chore.get("closed_at")
                                else f"chore {node_id} was started without --review")
        t, worktree = chore_target(repo_root, chore), worktree or Path(chore["worktree"])
    else:
        try:
            t = resolve_target(repo_root, node_id, ref)
        except ReviewTargetError as e:
            raise DelegateError(str(e)) from None
        if wrote := writers(repo_root, t.node["id"], (t.entry or {}).get("branch")).get(model):   # before any write
            raise DelegateError(f"{model} wrote {wrote[0]} on {node_id}; the executor never reviews its own leaf")
    entry = _entry(repo_root, model)
    _guidance_check(repo_root, entry)   # M21.44: before the harness, the prompt and _start (fresh, resume, chore)
    cwd = (worktree or git_root(repo_root) or repo_root).resolve()
    try:
        h = _Harness(repo_root, entry, node_id, cwd, chore=chore is not None,
                     branch=(t.entry or {}).get("branch"))
    except HarnessSetupError as e:
        raise DelegateError(str(e)) from None
    if h.auth_error:   # forced bare with no key: before the lock, the prompt files and the RUN record
        raise DelegateError(h.auth_error)
    path, reviews = run_path(repo_root, node_id, model), reviews_dir(repo_root, node_id)
    lock = contextlib.ExitStack()
    try:   # one reviewer run per leaf, taken before the run writes any of its files: they would cross-fail
        lock.enter_context(review_run_lock(reviews))
    except ReviewRunBusy as e:
        raise DelegateError(str(e)) from None
    with lock, answer_scratch(model) as answer:
        return _delegate_locked(repo_root, t, node_id, model, entry, h, path, reviews, cwd, chore is not None, ref,
                                resume, retries, backoff, sleep, sign_key, answer)


def run_states(repo_root: Path, node_id: str, commit: str | None) -> list[dict[str, Any]]:
    """Each ``RUN-*.json`` for the node; ``current`` when it is for ``commit`` (the commit under review);
    ``superseded`` names a valid record filed later at the run's commit when the run did not complete."""
    d = reviews_listing(repo_root, node_id)
    out = []
    for p in sorted(d.glob(f"{RUN_PREFIX}*.json")) if d.is_dir() else []:
        r = _read_json(p) or {}
        current = bool(commit and r.get("commit") and same_commit(repo_root, r["commit"], commit))
        out.append({"file": p.name, "model": r.get("model"), "state": r.get("state"), "commit": r.get("commit"),
                    "session_id": r.get("session_id"), "reason": r.get("reason"), "events": r.get("events") or [],
                    "current": current, "superseded": superseded_by(repo_root, node_id, r)})
    return out


def gate_policy_summary(gate: Any, runs: list[dict[str, Any]]) -> str:
    """``handoff status`` policy line (:func:`specy_road.reviewer_run_failure.gate_policy_summary`); a superseded run
    is no reviewer failure."""
    return _gate_policy_summary(gate, [r for r in runs if not r.get("superseded")])


def run_lines(runs: list[dict[str, Any]]) -> list[str]:
    """One line per delegated review run, saying which commit it was for."""
    lines = []
    for r in runs:
        when = "" if r["current"] else " (not the commit under review)"
        why = f": {r['reason']}" if r["state"] in OPEN_RUN and r.get("reason") else ""
        later = f" — superseded: {r['superseded']} was filed later at this commit" if r.get("superseded") else ""
        lines.append(f"{r['file']}: {r['state']} run by {r['model']} at {str(r['commit'] or '?')[:12]}{when}"
                     f", session {r['session_id'] or '-'}{why}{later}")
    return lines


def run_problems(node_id: str, runs: list[dict[str, Any]]) -> list[str]:
    """A current run that closed without a verdict is a problem, unless a record filed later supersedes it.
    ``incomplete`` names the resume command; ``toolkit_fault`` names the refusal and does not."""
    return [f"{r['file']}: {r['model']}'s delegated review of this commit "
            + OPEN_RUN[r["state"]].format(reason=r.get("reason") or "?", node=node_id, model=r["model"])
            for r in runs if r["current"] and r["state"] in OPEN_RUN and not r.get("superseded")]


def person_step(repo_root: Path, node_id: str, run: dict[str, Any]) -> str | None:
    """After a complete run that leaves a roadmap node's gate unmet: the person's approve command.

    This output lands in an agent's log, so it carries no interactive confirm wording. ``None``
    when the command would decide another commit or be refused: no commit under review resolves
    without ``--ref`` (a chore, an unclaimed node), or the run reviewed a different one.
    """
    from specy_road.review_gate import evaluate_gate
    from specy_road.review_override import as_if_decided

    try:
        t = resolve_target(repo_root, node_id)
    except ReviewTargetError:
        return None
    if not same_commit(repo_root, t.commit, run["commit"]):
        return None
    gate = evaluate_gate(repo_root, t.node, t.commit, branch=(t.entry or {}).get("branch"))
    if gate.passed:
        return None
    command = ("a person can decide it in their own terminal: "
               f"specy-road approve-implementation {node_id}")
    decided = as_if_decided(gate)
    if decided.passed:
        return f"The review gate is not met. A{command[1:]}"
    return ("The review gate is not met, and a person's decision cannot meet it until this is "
            f"resolved: {'; '.join(decided.problems())}. "
            f"If it is still unmet after that, {command}")


def cmd_review_delegate(ns: argparse.Namespace) -> int:
    root = resolve_repo_root(ns)
    try:
        run = delegate(root, ns.node_id, ns.model, ref=ns.ref, resume=ns.resume, retries=ns.retries,
                       backoff=ns.backoff, worktree=Path(ns.worktree) if ns.worktree else None, sign_key=ns.sign_key)
    except safe_write.SafeWriteError as e:
        # A symlink on a path the run would write.
        print(f"error: {e}", file=sys.stderr)
        return 1
    except Unsupported as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if ns.json:
        print(json.dumps(run, indent=2))
    else:
        print(f"{ns.node_id}: {ns.model} review at {str(run['commit'])[:12]} {run['state']}, "
              f"session {run['session_id'] or '-'}, {len(run['attempts'])} attempt(s)"
              + (f" — {run['reason']}" if run["reason"] else ""))
    if run["state"] == "complete" and (step := person_step(root, ns.node_id, run)):
        print(step, file=sys.stderr)   # stderr: --json stdout stays parseable
    return 0 if run["state"] == "complete" else 1


def _count(text: str) -> int:
    """``--retries``: a whole number, 0 or more (0 still makes the first attempt)."""
    n = int(text)
    if n < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, not {text}")
    return n


def _seconds(text: str) -> float:
    """``--backoff``: a finite number of seconds, 0 or more."""
    s = float(text)
    if not math.isfinite(s) or s < 0:
        raise argparse.ArgumentTypeError(f"must be a finite number of seconds, 0 or more, not {text}")
    return s


def add_parser(rsub: Any) -> None:
    """``review delegate``, and ``review usage`` over its runs, under ``review_cli``'s ``review`` subcommands."""
    sp = rsub.add_parser("delegate", help="Run a rostered reviewer on its harness and wait for its record")
    sp.add_argument("node_id")
    add_model_arg(sp, help="Roster id (reviewer role, or an active substitute)", required=True)
    add_ref_arg(sp)
    sp.add_argument("--resume", action="store_true", help="Continue the recorded reviewer session for this commit")
    sp.add_argument("--retries", type=_count, default=DEFAULT_RETRIES, metavar="N",
                    help=f"Capacity or rate-limit retries (default {DEFAULT_RETRIES})")
    sp.add_argument("--backoff", type=_seconds, default=DEFAULT_BACKOFF, metavar="SECONDS",
                    help=f"First retry's wait, doubled each time (default {DEFAULT_BACKOFF:g})")
    sp.add_argument("--worktree", help="Run the reviewer in this checkout (default: a chore's worktree for a "
                                       "chore slug, else this checkout's git root)")
    sp.add_argument("--sign-key", type=Path, metavar="PATH",
                    help="Sign the filed record with this OpenSSH private key (needed under policy.signed_reviews)")
    add_json_arg(sp)
    add_repo_root_arg(sp)
    sp.set_defaults(func=cmd_review_delegate)
    add_usage_parser(rsub)   # registered here so review_cli.py stays under its file-limits cap
