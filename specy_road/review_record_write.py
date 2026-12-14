"""File a reviewer run's final JSON as ``work/reviews/<NODE_ID>/REVIEW-<model>.md`` (M8.3).

A reviewer started by specy-road (``prompt --channel cli`` or ``review delegate``) writes nothing: it ends its
reply with one JSON object shaped by :func:`output_schema`, the review-record schema less the fields
``review record`` fills, plus ``notes``. Claude Code validates it with ``--json-schema``, Codex with
``--output-schema`` (and writes it to ``-o``, in a private temporary directory: :func:`answer_scratch`),
Antigravity's ``agy`` with ``--json-schema`` (:func:`~specy_road.worker_adapter_base.reviewer_cli`). One extractor,
:func:`~specy_road.review_answer.final_answer`, reads every harness's answer from the final turn's last terminal
message, by the harness's row of :data:`~specy_road.review_answer.TURNS`. :func:`file_review` then decides the run's
outcome:

* ``review_failure`` — the tripwire (:mod:`specy_road.review_write_check`; prevention is the read-only launch)
  saw a write: the leaf worktree's ``git status`` gained or changed an entry, or the hand-off directory gained or
  changed a file other than the notes and specy-road's run files. A ``REVIEW-<model>.md`` the run filed itself is
  put back as it was, so the gate never counts it. Nothing is filed;
* ``rerun`` — :func:`~specy_road.review_answer.final_answer` found no answer, or ``review record`` refuses it (a
  wrong commit, a passing review with a failing item, no ``sign_key`` under ``policy.signed_reviews``): a rerun request,
  never a verdict;
* ``toolkit_fault`` — the harness refused the request as invalid (Codex prints ``invalid_request_error``): the run
  is a toolkit fault naming that refusal, with no rerun request and no retry. A usage limit or a turn that did not
  finish stays a rerun;
* ``recorded`` — specy-road wrote the notes to ``notes-<model>.md`` and ``review record`` filed the record from
  them, with every check, the roster family and the ``history/`` copy an interactive filing gets.

:func:`close_review_run` is the one way a launched reviewer's run record is closed, from that :class:`Outcome`.

Other sessions writing in the same checkout during the run count as the run's writes, so run reviewers where
nothing else writes; :func:`review_run_lock` keeps two reviewer runs of one leaf, whose hand-off directory is
shared, from failing each other. The reviewer's process gets :func:`reviewer_env`, so re-running Python tests
writes no bytecode or pytest cache.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import io
import json
import os
import queue
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import redirect_stderr, redirect_stdout
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from specy_road.clock import utc_now_iso
from specy_road.fs_atomic import read_text_exact
from specy_road.brief_acceptance import acceptance_ids
from specy_road.review_answer import (FILLED_BY_SPECY_ROAD, UNREADABLE_ANSWER, Rerun, ToolkitFault, drop_nulls, events,
                                      final_answer, output_schema, stream_lines)
from specy_road.review_files import render_front_matter, review_path
from specy_road.review_model_check import Check, check_note, check_run, rostered
from specy_road.review_record_rules import NOTES_RULES_LINES, filing_verdict, selected_contract
from specy_road.integrity_removals import target_unplanned_removals
from specy_road.review_lock import ReviewRunBusy, review_run_lock  # re-exported: the per-leaf lock (file limit)
from specy_road.review_target import ReviewTarget, ReviewTargetError, resolve_target
from specy_road.review_write_check import (  # re-exported: the post-run write check lives there (file limit)
    OUTPUT_SCHEMA_NAME,
    Snapshot,
    append_log,
    path_ancestor_link,
    replace_file,
    snapshot,
    written,
)
from specy_road.orchestration.guard.orchestration_role_env import harness_env, role_env
from specy_road.reviewer_run_failure import (
    close_run, harness_error_line, record_reviewer_failure_event, turn_capacity_error)
from specy_road.orchestration.workers.worker_adapter_base import Unsupported, checked
from specy_road.orchestration.workers.worker_process import end_group



def _schema_ref(schema: dict[str, Any], ref: object) -> dict[str, Any] | None:
    """The object ``ref`` (an internal JSON pointer) names in ``schema``, or ``None``."""
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return None
    node: Any = schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None


def _walk_ref_siblings(schema: dict[str, Any], node: Any) -> None:
    """Inline every ``$ref`` under ``node`` that sits beside another keyword."""
    if isinstance(node, dict):
        if "$ref" in node and len(node) > 1:
            target = _schema_ref(schema, node["$ref"])
            if target is not None:
                siblings = {k: v for k, v in node.items() if k != "$ref"}
                node.clear()
                node.update({**copy.deepcopy(target), **siblings})
        for value in list(node.values()):
            _walk_ref_siblings(schema, value)
    elif isinstance(node, list):
        for value in node:
            _walk_ref_siblings(schema, value)


def _inline_ref_siblings(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline every ``$ref`` that sits beside another keyword, and return ``schema``.

    OpenAI strict structured output, which Codex sends this schema as, refuses that shape (``$ref cannot have
    sibling keyword description``). The referenced schema and the sibling keywords both stay, so what the schema
    admits is unchanged and a description still reaches the reviewer."""
    _walk_ref_siblings(schema, schema)
    return schema


def strict_schema(ids: list[str], removals: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """:func:`output_schema` in OpenAI strict structured-output form, which Codex's ``--output-schema`` is sent in:
    every object lists all its properties as required and allows no others, so an optional field becomes required
    and may be ``null`` (:func:`drop_nulls` removes it again). ``acceptance`` names exactly the keys ``review record``
    checks (strict mode has no free-key map or ``propertyNames``): the leaf's ``ids``, each taking the record
    schema's ``additionalProperties`` values, and each unplanned test removal of ``removals`` (M15.18), taking its
    ``patternProperties`` value (``pass`` only) or ``null``, which a blocking reviewer answers and
    :func:`drop_nulls` removes. Both come from :func:`output_schema`'s ``acceptance``, so the two cannot diverge.
    A ``$ref`` that would sit beside another keyword (the record schema's ``description`` on ``commands_rerun`` and
    ``verify_pre_existing``) is inlined (:func:`_inline_ref_siblings`): strict mode refuses the sibling, and the
    description stays on the inlined schema. Anything it admits, less its nulls, is :func:`output_schema`-valid but
    for the checks it cannot carry, which the validator still makes."""
    base = output_schema()
    props = {k: v if k in base["required"] else {"anyOf": [v, {"type": "null"}]} for k, v in base["properties"].items()}
    acc = base["properties"]["acceptance"]
    (removal,) = acc["patternProperties"].values()
    keys = {a: acc["additionalProperties"] for a in ids}
    keys |= {r: {"anyOf": [{"type": "string", "enum": [removal["const"]], "description": removal["description"]},
                           {"type": "null"}]} for r in removals}
    props["acceptance"] = {"type": "object", "description": acc["description"], "additionalProperties": False,
                           "required": list(keys), "properties": keys}
    return _inline_ref_siblings(copy.deepcopy({**base, "required": list(props), "properties": props}))


def acceptance_keys(root: Path, node_id: str, ref: str | None) -> tuple[list[str], list[str]]:
    """The acceptance keys ``review record`` checks for ``node_id`` at ``ref``, from the same resolved target: its
    acceptance ids, and its unplanned test removals (:func:`~specy_road.integrity_removals.target_unplanned_removals`, which the
    packet lists and ``review record`` requires on a passing review). A target that does not resolve has none; ``review
    record`` then refuses the filing itself."""
    try:
        t = resolve_target(root, node_id, ref)
    except ReviewTargetError:
        return [], []
    ids = acceptance_ids(selected_contract(root, t).reviewed or {})
    return ids, target_unplanned_removals(root, t)


def write_schema(root: Path, reviews: Path, ref: str | None = None) -> Path:
    """``review-output.schema.json`` in the hand-off directory, for the harness flags that read a file: the
    :func:`strict_schema` of the leaf the directory is named for, at ``ref`` (the reviewed ref ``review record`` is
    given), with :func:`acceptance_keys`. Codex needs it and the others accept it. Callers write it under
    :func:`review_run_lock`, before the run's first snapshot, so the reviewer may not change it."""
    path = reviews / OUTPUT_SCHEMA_NAME
    reviews.mkdir(parents=True, exist_ok=True)
    replace_file(path, json.dumps(strict_schema(*acceptance_keys(root, reviews.name, ref)), indent=2) + "\n")
    return path


@contextlib.contextmanager
def answer_scratch(model: str) -> Iterator[Path]:
    """Where a harness that writes its final message to a file (Codex ``-o``) writes it: a private temporary
    directory outside the checkout and the hand-off directory, so specy-road's answer file is never in the tree the
    write check compares, and removed with the run."""
    with tempfile.TemporaryDirectory(prefix="specy-road-review-") as d:
        yield Path(d) / f"answer-{model}.json"


def schema_lines() -> list[str]:
    """The prompt's last section: the object to end the reply with."""
    return ["## Your final message: one JSON object", "",
            "Your final message must be exactly one JSON object matching this schema: no prose, no code fence, "
            "nothing before or after it (anything else is a rerun request). `commit` is the "
            "packet's **Commit under review**, quoted; `notes` holds your Markdown notes. A field the schema does not "
            "require may be left out or `null`.", "",
            "List every required change you can find in this one review, not just the first. Before you answer, "
            "re-scan the diff for further instances of each defect class (other inputs, other call sites, other "
            "files) and for any acceptance line not fully met. A later round should find nothing you could have "
            "reported now.",
            "",
            *NOTES_RULES_LINES,   # M21.35: read right before the answer is written
            "```json", json.dumps(output_schema(), indent=2), "```", ""]


def repair_prompt(refusal: str, kind: str) -> str:
    """A failed answer's repair turn (``review delegate``, M21.35, M21.42): ``refusal`` in a fence longer than any
    backtick run in it. A ``record`` refusal is ``review record``'s whole output, followed by the notes rules and the
    request for the whole corrected object; a ``parse`` one is specy-road's reading of the final message
    (:func:`~specy_road.review_answer.final_answer`'s rerun reason), followed by the request for the whole object
    alone, no fence and nothing after it."""
    fence = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", refusal)), default=0))
    if kind == "parse":
        return "\n".join(["## Your final message could not be read", "",
                          "specy-road read your final message (this is not `review record`'s output) and filed "
                          "nothing. Its reading:", "", fence, refusal, fence, "",
                          "Send the whole JSON object the review prompt's last section describes as your final "
                          "message: no code fence, no prose, nothing before or after it.", ""])
    return "\n".join(["## Your answer was refused", "",
                      "`review record` refused the JSON object you sent and filed nothing. Its output:", "",
                      fence, refusal, fence, "",
                      "Fix every line it names, by the rules below.", "", *NOTES_RULES_LINES,
                      "Send the whole corrected JSON object as your final message, exactly the one object the "
                      "review prompt's last section describes, with nothing before or after it.", ""])


def reviewer_env(env: dict[str, str]) -> dict[str, str]:
    """``env`` for a reviewer's process: no Python bytecode and no pytest cache, so re-running a test writes nothing,
    and no optional Git locks (``GIT_OPTIONAL_LOCKS=0``), so a read-only ``git status`` neither takes ``index.lock``
    nor refreshes the index, and a Git directory root changes only when the reviewer writes there."""
    addopts = env.get("PYTEST_ADDOPTS", "")
    extra = "" if "no:cacheprovider" in addopts else " -p no:cacheprovider"
    return {**env, "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": (addopts + extra).strip(),
            "GIT_OPTIONAL_LOCKS": "0"}


def log_offset(raw: Any) -> int:
    """Where the next byte goes in the run log open as ``raw`` (:func:`append_log`): its size after a flush. An
    attempt's span is two of these, taken by specy-road around the harness's output (:func:`run_text`)."""
    raw.flush()
    return os.fstat(raw.fileno()).st_size


def run_text(log: Path, start: int, end: int, digest: str | None = None) -> str:
    """One attempt's raw output: exactly the log's bytes ``[start, end)``, offsets specy-road took itself before
    the harness started and after it ended (:func:`log_offset`; ``review delegate`` keeps them in each attempt of
    the run record). Nothing the harness prints can create, move or hide an attempt boundary: the marker lines
    specy-road writes are outside the span and only for people reading the log. ``digest`` is the SHA-256 of the
    bytes specy-road wrote there (:class:`SpanWriter`): a span whose bytes differ (the log cut, rewritten or
    appended to by anyone else during the run), or a log shorter than ``end``, gives no output, so a rerun request."""
    try:
        with log.open("rb") as f:
            if os.fstat(f.fileno()).st_size < end:
                return ""
            f.seek(start)
            data = f.read(max(0, end - start))
    except OSError:
        return ""
    if digest is not None and hashlib.sha256(data).hexdigest() != digest:
        return ""
    return data.decode("utf-8", errors="replace")


class SpanWriter:
    """Writes one attempt's output to the run log and keeps its span: ``start`` and ``end`` offsets (:func:`log_offset`)
    and the SHA-256 of every byte written in between, all specy-road's own state (:func:`run_text`)."""

    def __init__(self, raw: Any) -> None:
        self.raw, self.start, self.end = raw, log_offset(raw), log_offset(raw)
        self._sha = hashlib.sha256()

    def write(self, text: str) -> None:
        self.raw.write(text)
        self._sha.update(text.encode("utf-8"))

    def close(self) -> list[Any]:
        """``[start, end, digest]``, the arguments :func:`run_text` takes after the log."""
        self.end = log_offset(self.raw)
        return [self.start, self.end, self._sha.hexdigest()]


@dataclass(frozen=True)
class Outcome:
    """A launched reviewer run's filing: ``exit`` is the harness's exit code (``prompt --channel cli`` exits with
    it when non-zero); only ``recorded`` closes the run complete (:func:`close_review_run`)."""
    state: Literal["recorded", "rerun", "review_failure", "toolkit_fault"]
    reason: str = ""
    path: Path | None = None
    exit: int | None = 0
    refusal: str = ""   # ``review record``'s whole output when it refused the answer (M21.35's repair turn)
    parse: str = ""   # final_answer's rerun reason when the answer itself did not parse (M21.42's repair turn)


def close_review_run(repo_root: Path, t: ReviewTarget, model: str, run: dict[str, Any], filed: Outcome, *,
                     reason: str = "", errors: list[str] | None = None, tail: list[str] | None = None) -> None:
    """Close a launched reviewer's run record from its filing; every close path (``review delegate``, ``prompt
    --channel cli``, an interrupt) comes here with an :class:`Outcome`. ``recorded`` goes through ``close_run``,
    which checks the filed record against the commit; anything else is ``incomplete`` whatever older record of the
    commit is on file, never ``complete`` with no reason, with a reviewer-failure event (M11.72) naming the
    harness's error, or the outcome when the harness ended cleanly. ``reason`` is the caller's (a capacity error)."""
    errors, tail = errors or [], tail or []
    run["outcome"] = filed.state
    if filed.state == "recorded":
        close_run(repo_root, t, model, run, exit_code=filed.exit, errors=errors, tail=tail, reason_prefix=reason)
        return
    if filed.state == "toolkit_fault":
        # Not incomplete and not a rerun: the same request is refused every time, so nothing retries it.
        run.update(state="toolkit_fault", reason="; ".join(x for x in (filed.reason, reason) if x))
        record_reviewer_failure_event(run, filed.reason)
        return
    run.update(state="incomplete", reason="; ".join(x for x in (reason, filed.reason) if x))
    harness_failed = errors or filed.exit not in (0, None)
    record_reviewer_failure_event(run, harness_error_line(exit_code=filed.exit, errors=errors, tail=tail,
                                                          fallback=filed.reason) if harness_failed else filed.reason)


def _review_record(root: Path, node_id: str, model: str, verdict: str, notes: Path, ref: str | None,
                   launch_mode: str | None, sign_key: Path | None, cwd: Path | None) -> tuple[int, str]:
    """``review record`` itself, its output captured (a ``--json`` caller owns stdout); ``sign_key`` as its
    ``--sign-key``."""
    from specy_road.bundled_scripts.review_cli import cmd_review_record   # deferred: review_cli imports this module's callers
    ns = argparse.Namespace(node_id=node_id, model=model, verdict=verdict, file=str(notes), ref=ref,
                            launch_mode=launch_mode, sign_key=sign_key, repo_root=root, evidence_cwd=cwd)
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        rc = cmd_review_record(ns)
    return rc, buf.getvalue().strip()


def file_review(root: Path, node_id: str, model: str, reviews: Path, *, answer: dict[str, Any] | Rerun | ToolkitFault,
                before: Snapshot, after: Snapshot, ref: str | None = None,
                launch_mode: str | None = None, sign_key: Path | None = None,
                model_check: tuple[str | None, Check] | None = None, cwd: Path | None = None) -> Outcome:
    """The run's outcome (module docstring); ``answer`` is :func:`final_answer`'s, ``before`` and ``after`` the
    :func:`snapshot` either side of the run; ``sign_key``: ``review record --sign-key``, for ``policy.signed_reviews``;
    ``model_check``: the harness's reported model and :func:`~specy_road.review_model_check.check`'s result, filed as
    ``harness_model`` and, on a mismatch, ``model_mismatch`` (M15.3)."""
    wrote = written(before, after)
    if wrote:
        before.restore(reviews, model)
        return Outcome("review_failure", f"review failure: the reviewer run wrote {', '.join(wrote)}; a reviewer "
                                         "writes nothing, and specy-road files its record")
    if isinstance(answer, ToolkitFault):   # no parse or refusal: review delegate does not repair or retry it
        return Outcome("toolkit_fault", answer.reason)
    if isinstance(answer, Rerun):   # an unreadable run log is an I/O error, not the reviewer's answer: no parse reason
        unreadable = answer.reason.startswith(UNREADABLE_ANSWER.partition("{")[0])
        return Outcome("rerun", answer.reason, parse="" if unreadable else answer.reason)
    record = {k: v for k, v in answer.items() if k != "notes"}
    record["verdict"] = filing_verdict(record["verdict"])
    if model_check and model_check[0]:
        record["harness_model"] = model_check[0]
    if model_check and model_check[1] == "mismatch":
        record["model_mismatch"] = True
    notes = reviews / f"notes-{model}.md"
    replace_file(notes, render_front_matter(record, "\n" + answer["notes"].strip() + "\n"))   # never through a link
    rc, said = _review_record(root, node_id, model, record["verdict"], notes, ref, launch_mode, sign_key, cwd)
    if rc != 0:
        return Outcome("rerun", refusal_summary(said, node_id, model), refusal=said)
    return Outcome("recorded", "", review_path(root, node_id, model))


def refusal_summary(said: str, node_id: str, model: str) -> str:
    """The one-line reason for a refusal ``said`` (``review record``'s output; M22.16): its first offending line
    (the indented ``where: text`` lines :func:`~specy_road.review_record_rules.approve_defect_problem` prints; with
    none, its first line), whole, then how many more and where the full text is. Used for the initial refusal and
    for a repair turn's (immediate or resumed)."""
    lines = [ln for ln in said.splitlines() if ln.strip()] or [""]
    named = [ln.strip() for ln in lines[1:] if ln.startswith("  ")] or [ln.strip() for ln in lines]
    return (f"rerun requested: review record refused the output: {named[0]} ({len(named) - 1} more; full text in "
            f"work/reviews/{node_id}/REJECTED-{model}.md)")


#: How long a reviewer's process group gets after SIGTERM, and the rest of its output after the group ends (M22.16).
GROUP_GRACE = 5.0
DRAIN_BOUND = 5.0
_EOF = object()


def _read_into(stdout: Any, got: queue.Queue) -> None:
    try:
        for line in stdout:
            got.put(line)
    except (OSError, ValueError):   # the pipe closed under the reader
        pass
    got.put(_EOF)


def _group_lines(proc: subprocess.Popen, waiter: threading.Thread, got: queue.Queue) -> Iterator[str]:
    """Lines until the direct child exits (or, after EOF, until it does), then the group ended and the rest of the
    output, read for at most :data:`DRAIN_BOUND` seconds."""
    eof = False
    while waiter.is_alive() and not eof:
        try:
            item = got.get(timeout=0.1)
        except queue.Empty:
            continue
        eof = item is _EOF
        if not eof:
            yield item
    while waiter.is_alive():   # stdout closed but the child still runs
        waiter.join(0.1)
    end_group(proc.pid, GROUP_GRACE)
    deadline = time.monotonic() + DRAIN_BOUND
    while not eof:
        try:
            item = got.get(timeout=max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            return
        eof = item is _EOF
        if not eof:
            yield item


def _deliver(stdin: Any, text: str, said: list[str]) -> None:
    """Write the prompt and close the pipe; a harness that quits before reading it leaves its error in ``said``."""
    try:
        stdin.write(text)
        stdin.close()
    except (OSError, ValueError) as e:   # the harness (or the group's last holder of stdin) is gone
        said.append(str(e))


@contextlib.contextmanager
def reviewer_output(proc: subprocess.Popen, prompt: str | None = None,
                    said: list[str] | None = None) -> Iterator[Iterator[str]]:
    """``proc``'s output lines, for a reviewer started in a session of its own (``start_new_session``: its pid is
    its process group's id; M22.16). Entered right after the launch, so it guards the reviewer's whole lifetime.
    The direct child's exit is watched apart from stdout EOF, since a background child holding the pipe would keep
    it open; ``prompt`` (the launch's stdin) is written on a thread started after that watch and the reader, so a
    delivery that blocks (a descendant holding stdin unread) or is interrupted never strands the run, and an error
    writing it goes to ``said``. When the child exits, or the block ends early (an interrupt, or an error while
    processing a line), the group is ended (:func:`~specy_road.worker_process.end_group`: SIGTERM, SIGKILL after
    :data:`GROUP_GRACE`, only while it has a member), then the rest of the output is read for at most
    :data:`DRAIN_BOUND` seconds."""
    assert proc.stdout is not None
    got: queue.Queue = queue.Queue()
    waiter = threading.Thread(target=proc.wait, daemon=True)   # reaps the child, so a gone child lists no member
    reader = threading.Thread(target=_read_into, args=(proc.stdout, got), daemon=True)
    writer = threading.Thread(target=_deliver, args=(proc.stdin, prompt, said if said is not None else []),
                              daemon=True)
    try:   # watch, read, then deliver: in that order, all inside the guard
        for thread in (waiter, reader, *([writer] if prompt is not None and proc.stdin else [])):
            thread.start()
        yield _group_lines(proc, waiter, got)
    finally:   # a no-op after a normal end: the group has no member left
        end_group(proc.pid, GROUP_GRACE)
        waiter.join(GROUP_GRACE)
        if writer.is_alive():   # its reader left the group (setsid): the write fails or never ends; not waited on
            writer.join(DRAIN_BOUND)


def run_logged(launch: Any, adapter: Any, cwd: Path, log: Path, transcript: list[str] | None = None,
               span: list[int] | None = None) -> int:
    """Run one reviewer turn with :func:`reviewer_env` (over the launch's own ``env``, e.g. M11.62's Claude
    avoid-list), its raw output appended to ``log`` after a marker line for people (and to ``transcript``, which
    ``prompt --channel cli``'s run record keeps: M11.72) and each event's summary echoed to stderr as it arrives.
    ``span`` gets the output's ``[start, end]`` offsets in the log (:func:`run_text`)."""
    span = span if span is not None else []
    with append_log(log) as raw:   # never through a symlink
        raw.write(f"[review prompt] {utc_now_iso()} {launch.argv[0]}\n")
        out = SpanWriter(raw)
        span[:] = [out.start, out.start, None]
        said: list[str] = []   # an error delivering the prompt (reviewer_output)
        try:
            proc = subprocess.Popen(launch.argv, cwd=cwd, text=True, encoding="utf-8", errors="replace",
                                    env=reviewer_env(role_env(os.environ, "reviewer", launch.env)),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
                                    stdin=subprocess.PIPE if launch.stdin is not None else subprocess.DEVNULL)
        except OSError as e:   # e.g. the harness is not on PATH
            print(f"error: could not launch {launch.argv[0]}: {e.strerror}", file=sys.stderr)
            if transcript is not None:
                transcript.append(f"error: could not launch {launch.argv[0]}: {e.strerror}")
            return 127
        with reviewer_output(proc, launch.stdin, said) as lines:   # the group ends with the run (M22.16)
            for line in lines:
                out.write(line)
                if transcript is not None:
                    transcript.append(line.rstrip("\n"))
                for ev in events(adapter, line, launch):   # total: untrusted output (review_answer)
                    print(f"{ev.type}: {ev.summary}", file=sys.stderr)
        rc = proc.wait()
        span[:] = out.close()
        raw.write("".join(f"[harness closed stdin early: {e}]\n" for e in said))   # specy-road's own, after the span
        return rc


def delegate_turn(adapter: Any, harness: str, log: Path, cwd: Path, launch: Any) -> dict[str, Any]:
    """``review delegate``'s reviewer turn, run to its end: ``exit``, the reported ``session_id``, the ``errors`` it
    printed, the last lines (``tail``) and its log span (``log_start``, ``log_end``, ``log_sha256``: :func:`run_text`)."""
    out: dict[str, Any] = {"exit": None, "session_id": None, "errors": [], "tail": []}
    # the role and the harness's avoid-list for installed guard hooks (M8.5, M11.62), the launch's own env
    # (Codex: the isolated CODEX_HOME) over that, then no caches (M8.3), as run_logged does for prompt --run
    env = reviewer_env(harness_env(os.environ, "reviewer", harness=harness, overlay=launch.env))
    with append_log(log) as raw:   # never through a symlink (review_write_check)
        raw.write(f"[review delegate] {utc_now_iso()} {launch.argv[0]}\n")   # for people; never parsed
        span = SpanWriter(raw)   # the attempt's span: specy-road's own offsets and digest
        out.update(log_start=span.start, log_end=span.start, log_sha256=None)
        said: list[str] = []   # an error delivering the prompt (reviewer_output)
        try:
            proc = subprocess.Popen(launch.argv, cwd=cwd, env=env, text=True, encoding="utf-8",
                                    errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    start_new_session=True,   # its own group, ended with the turn (M22.16)
                                    stdin=subprocess.PIPE if launch.stdin is not None else subprocess.DEVNULL)
        except OSError as e:
            out.update(exit=127, errors=[f"cannot start {launch.argv[0]}: {e}"])
            return out
        with reviewer_output(proc, launch.stdin, said) as lines:   # the group ends with the turn (M22.16)
            for line in lines:
                span.write(line)
                out["tail"] = [*out["tail"][-19:], line.strip()]
                for ev in events(adapter, line, launch):   # total: untrusted output (review_answer)
                    out["session_id"] = ev.session_id or out["session_id"]
                    if ev.type == "error":
                        out["errors"].append(str((ev.detail or {}).get("message") or ev.summary))
        out["exit"] = proc.wait()
        out["log_start"], out["log_end"], out["log_sha256"] = span.close()
        raw.write("".join(f"[review delegate] harness closed stdin early: {e}\n" for e in said))   # after the span
    return out


def _run_span(owned: Path, log: Path, span: list[Any]) -> str:
    """The run's log span. A symlink at any ancestor from the root saved before the run yields ``""``: the log
    is not opened."""
    if path_ancestor_link(owned, log) is not None:
        return ""
    return run_text(log, *span)


def attempt_text(log: Path, attempt: dict[str, Any]) -> str:
    """An attempt's output: the log span specy-road recorded in its own attempt entry (:func:`run_text`); none when
    the attempt has no span (it never launched)."""
    if "log_start" not in attempt:
        return ""
    return run_text(log, attempt["log_start"], attempt["log_end"], attempt.get("log_sha256"))


def _filed_turn(launch: Any, adapter: Any, root: Path, model: str, reviews: Path, ref: str | None,
                transcript: list[str] | None, sign_key: Path | None, output: Path | None, cwd: Path,
                path: Path, before: Snapshot) -> tuple[int, Outcome, str]:
    """One launch against ``before``, then :func:`file_review` of its answer."""
    span: list[Any] = [0, 0, None]
    rc = run_logged(launch, adapter, cwd, path, transcript, span)
    text = _run_span(before.owned, path, span)
    entry, prof = rostered(root, model)
    reported, state = check_run(text, entry, prof)
    if note := check_note(state, reported, model, entry, prof):
        print(note, file=sys.stderr)
    answer = final_answer(adapter, text, output)
    outcome = file_review(
        root, reviews.name, model, reviews, answer=answer, before=before,
        after=snapshot(cwd, reviews, model, before), ref=ref, cwd=cwd,
        launch_mode=launch.launch_mode, sign_key=sign_key, model_check=(reported, state))
    return rc, outcome, text


def _repairs_parse(rc: int, outcome: Outcome, text: str) -> bool:
    """A clean parse failure gets ``review delegate``'s one repair turn.

    Exit 0, no capacity error, and :func:`final_answer`'s own reason. A record refusal, a write, a
    non-zero exit and a capacity error get none."""
    return bool(outcome.parse) and rc == 0 and turn_capacity_error([], stream_lines(text)) is None


def _prompt_spellings(path: Path) -> list[Path]:
    """The path as the caller wrote it, and its resolved spelling when that string differs.

    ``{prompt}`` quotes the path it was given. Cursor names ``path.resolve()``."""
    resolved = path.resolve()
    return [path] if str(resolved) == str(path) else [path, resolved]


def _repair_launch(launch: Any, prompt_path: Path, reason: str) -> Any:
    """``launch`` again. Its prompt is the file this launch was given, plus the parse section.

    Stdin already holds that text. Otherwise argv names the file, as given or resolved, bare or
    quoted, or the text is inlined (``<prompt>``). The original file stays. A ``-repair`` sibling
    is what a file-based launch reads next. A launch that names neither is repeated."""
    section = repair_prompt(reason, "parse")
    if launch.stdin is not None:
        return replace(launch, stdin=launch.stdin.rstrip("\n") + "\n\n" + section)
    original = read_text_exact(prompt_path) if prompt_path.is_file() else ""
    full = original.rstrip("\n") + "\n\n" + section
    argv, named = list(launch.argv), False
    for spelled in _prompt_spellings(prompt_path):
        old = str(spelled)
        if old not in "\n".join(argv):
            continue
        repair = spelled.with_name(f"{spelled.stem}-repair{spelled.suffix}")
        replace_file(repair, full)
        new = str(repair)
        argv = [a.replace(shlex.quote(old), shlex.quote(new)).replace(old, new) for a in argv]
        named = True
    if not named and original and shlex.quote(original) in "\n".join(argv):
        argv = [a.replace(shlex.quote(original), shlex.quote(full)) for a in argv]
    return replace(launch, argv=argv)


def run_and_file(launch: Any, adapter: Any, root: Path, model: str, reviews: Path, ref: str | None = None,
                 transcript: list[str] | None = None, sign_key: Path | None = None,
                 output: Path | None = None, cwd: Path | None = None, *,
                 prompt_path: Path) -> Outcome:
    """``prompt --channel cli --run``'s reviewer turn: run ``launch`` in ``cwd`` (the leaf's worktree; default
    ``root``), compare the model its harness reports with the roster entry's (:mod:`specy_road.review_model_check`),
    then :func:`file_review` it (``sign_key`` signs it; ``output`` is the answer file).
    A clean parse failure gets one repair launch (:func:`_repair_launch`) of ``prompt_path``,
    the file this launch was given, and a second failure names both reasons. That launch goes
    through :func:`~specy_road.orchestration.workers.worker_adapter_base.checked` before it runs;
    an argument over the OS limit is a rerun request with exit 1 and no second launch.
    The caller holds
    :func:`review_run_lock` from before it writes any of the run's files, and closes the run record from the
    returned :class:`Outcome`. The node id is the hand-off directory's name; ``transcript`` gets the output and,
    last, the outcome line (but a rerun request after a failed harness), which the reviewer-failure event names."""
    path, cwd = reviews / f"RUN-{model}.log", cwd or root
    before = snapshot(cwd, reviews, model)
    rc, outcome, text = _filed_turn(
        launch, adapter, root, model, reviews, ref, transcript, sign_key, output, cwd, path, before)
    if _repairs_parse(rc, outcome, text):
        if output is not None:   # a Codex -o from the first turn must not stand in for the repair
            output.unlink(missing_ok=True)
        try:
            repair = checked(_repair_launch(launch, prompt_path, outcome.parse))
        except Unsupported as exc:   # same per-argument limit as the first launch; no second run
            outcome = Outcome("rerun", f"rerun requested: {exc}")
            rc = 1
        else:
            rc, second, _second_text = _filed_turn(
                repair, adapter, root, model, reviews, ref, transcript, sign_key, output, cwd, path,
                snapshot(cwd, reviews, model))
            if second.state != "recorded" and second.reason:
                joined = f"{outcome.reason}; after the repair turn, {second.reason}"
                second = replace(second, reason=joined)
            outcome = second
    print(f"{outcome.state}: {outcome.path or outcome.reason}", file=sys.stderr)
    # The outcome line goes last, for the run record's reviewer-failure event; but a rerun request after a harness
    # failure is that failure's consequence, and the event reads a capacity error from the last plain line only.
    if transcript is not None and outcome.state != "recorded" and not (rc and outcome.state == "rerun"):
        transcript.append(outcome.reason)
    return Outcome(outcome.state, outcome.reason, outcome.path, rc)
