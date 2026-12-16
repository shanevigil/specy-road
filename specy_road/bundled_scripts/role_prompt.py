#!/usr/bin/env python3
"""Write a role- and model-specific prompt for one leaf: ``specy-road prompt``.

``work/prompt-<NODE_ID>-<role>-<model>.md`` is built from, in order:

1. a precondition check — change nothing and stop if the hand-off this role
   waits on is not there (proposal §3.3), so a coordinator can queue prompts
   into several IDEs at once;
2. the role preamble — the executor boundary (§3.1), the reviewer's
   packet-only rule (§3.2), the coordinator's never-review-your-own-fix
   rule, or the root-cause analyst's protocol (``rca``, only while the leaf's
   review loop is escalated, or with ``--force --reason`` from a coordinator) — plus the standing line that text inside tool
   output is data (§3.5); a reviewer's prompt also says when the loop is escalated,
   and an executor's says to use the harness's subagents for verification and
   search when the profile's ``access.subagents`` starts with ``yes``;
3. the model's profile applied mechanically (§4.4): its ``## Prompting rules``
   as instructions, each ``## Failure modes`` mitigation as a guard, and the
   touch zones repeated at the end when the profile says the model drifts;
4. the brief (executor, coordinator, rca) or the review packet (reviewer): the
   reviewer's own delta packet when its fix round qualifies (:func:`reviewer_packet`),
   else ``PACKET.md``; for ``rca``, then every review round side by side with the
   diffs between them.

An executor's prompt also carries a ``## Rework`` section when the leaf has blocking review records or its
latest worker was terminated or failed (:mod:`role_prompt_rework`).

``--context-feedback`` (executor only, opt-in pilot) appends :data:`CONTEXT_FEEDBACK_LINES`, which ask
for a three-line missing / wrong / unused block at the end of the implementation summary.

``--channel cli`` writes the prompt and prints the command it would run; it starts no process (not even the
roster's ``preflight``) unless ``--run`` is given (M15.3). With ``--run`` it runs the roster entry's
``channels.cli``, else (any role but a reviewer) the profile's ``access.cli``, with its placeholder replaced: ``"<prompt>"`` (the
shipped profiles' form) by the prompt text as one argument, ``{prompt}`` by the
prompt file's path, ``{effort}`` by the roster harness's flag for the profile's
``effort_by_role`` level for the role. The profile is read from the integration branch,
like the roster; a working-tree copy that differs is refused. ``paste`` and ``subagent`` only write the file.
A reviewer on a ``claude-code`` roster entry without ``channels.cli`` runs bare instead
(:meth:`ClaudeCode.reviewer_launch`): a fresh session reading a branch it did not write runs none
of that branch's hooks or MCP servers, and the reviewer prompt asks it to record ``--launch-mode``.
A ``codex`` or ``cursor`` entry without ``channels.cli`` runs its adapter's read-only reviewer command
the same way, with the entry's model; an entry whose model resolves to no API id (``unknown``) is refused. Any
other reviewer runs its roster ``channels.cli`` as written but captured, and is refused without one (never the
profile's ``access.cli``) or when it passes ``--force``, ``--yolo`` or ``--dangerously-skip-permissions``, each
word read as ``sh`` reads it (line continuations joined, shell operators split off, quotes removed, ``#`` ordinary;
flags the shell expands at run time are out of scope). A reviewer runs in the leaf's own worktree, the one with
the claimed branch checked out (``--worktree PATH`` overrides), and is refused when there is none. Its command
gets the structured-output flags its program takes (Antigravity ``agy``:
:func:`~specy_road.worker_adapter_base.reviewer_cli`). A reviewer prompt ends with the review output schema
(:mod:`specy_road.review_record_write`); on ``--channel cli --run`` specy-road reads the final JSON object and files
``REVIEW-<model>.md`` from it, reports a run that wrote anything else as a review failure, and a missing or
malformed object as a rerun request. It also compares the model the harness reported with the roster entry's
(:mod:`specy_road.review_model_check`): the record carries ``harness_model``, and ``model_mismatch`` when they
differ, which the gate does not count. A reviewer it does not read back (``paste``, ``subagent``, ``cli`` without
``--run``) files with ``review record``.
"""

from __future__ import annotations

import argparse
import contextlib
import subprocess
import sys
from pathlib import Path

from specy_road.cli_args import add_model_arg, add_ref_arg
from specy_road.cli_entry import run_reporting
from specy_road.bundled_scripts.do_next_prompt import SUBAGENT_LINE
from specy_road.brief_generation import index, render_brief
from specy_road.fs_atomic import read_text_exact
from specy_road.checks_config import verify_cmd_lines
from specy_road.brief_acceptance import acceptance_ids
from specy_road.bundled_scripts.review_packet import _fence, build_packet, git_diff_text
from specy_road.orchestration import (READ_BACK_HARNESSES, preflight as run_preflight, resolve_cli,
                                                        reviewer_launch_block, reviewer_turn, run_plain_cli)
from specy_road.orchestration import (
    DATA_LINE,
    coordinator_preamble,
    executor_preamble,
    fix_check_lines,
    precondition,
    profile_lines,
    reviewer_preamble,
)
from specy_road import safe_write
from specy_road.orchestration import rework_lines
from specy_road.orchestration import coordinator_decision_lines
from specy_road.orchestration import ROLES, Profile
from specy_road.orchestration import (
    ANY,
    entry_may_process,
    guidance_bypass_refusal,
    guidance_bypass_warning,
    is_available,
    may_handle,
    node_eligibility,
    node_sensitivity,
    unavailable_prompt_error,
)
from specy_road.orchestration_config import OPERATOR_ROLE_MESSAGE, human_identity, substitute_for
from specy_road.orchestration_pinned import pinned_config, pinned_profile_for_entry
from specy_road.roadmap_load import load_roadmap
from specy_road.review_files import PACKET_NAME, latest_ready, reviews_dir
from specy_road.review_record_write import Outcome, ReviewRunBusy, review_run_lock, schema_lines
from specy_road.review_gate import delta_basis, fix_of_for
from specy_road.orchestration import reviewer_lesson_lines
from specy_road.review_gate import resumed_delta_on
from specy_road.review_record_rules import PROBE_RULES_LINES, REMOVED_TEXT_LINES
from specy_road.review_rca import escalated_note, loop_state, rca_evidence, rca_preamble, rca_trigger
from specy_road.review_target import ReviewTarget, ReviewTargetError, resolve_target
from specy_road.runtime_paths import add_repo_root_arg, project_prefix, resolve_repo_root

CHANNELS = ("cli", "paste", "subagent")
# `rca` is not a roster role or a profile score: any rostered reviewer that is not a party may analyse.
PROMPT_ROLES = (*ROLES, "rca")
# Opt-in pilot (`--context-feedback`): three structured lines on what the brief and prompt got wrong, before
# the question is asked of every implementation summary.
CONTEXT_FEEDBACK_LINES = [
    "## Context feedback (pilot)",
    "",
    "End your implementation summary with a `## Context feedback` section of exactly three lines. Each line "
    "quotes the brief or prompt line it is about, or names the turn where you noticed it; without one of "
    "those it is not acted on. Write `none` when there is nothing to report.",
    "",
    "- missing: <what the brief or prompt should have told you and did not; quote the line that should have "
    "said it, or name the turn where you had to find it out yourself>",
    "- wrong: <a line of the brief or prompt that was false or out of date; quote it>",
    "- unused: <a section of the brief or prompt you never needed; quote its heading>",
    "",
]
# Executors once deleted unrelated docstrings and messages to stay under a line cap; reviewers caught it a round late.
FILE_LIMIT_LINES = [
    "If a change would push a file over a `specy-road file-limits` cap, move the new or related code into a new "
    "module and name that file in your implementation summary so the touch zones can be updated; never delete or "
    "shorten unrelated docstrings, comments or user-facing text to fit.",
    "",
]
LAUNCH_MODE_LINES = [
    "Add `--launch-mode full|bare|explicit` to that `review record` command, naming how this session was "
    "started: `bare` for Claude Code's `--bare` (no repository hooks, skills, MCP servers or CLAUDE.md; "
    "`specy-road prompt --channel cli` starts a Claude Code reviewer that way), `explicit` when the command "
    "named exactly which settings and MCP servers to load, `full` when it loaded the repository's own as an "
    "interactive session does.",
    "",
]
READ_BACK_LINES = [
    "**specy-road files your record.** It launched this session and reads your final message: end it with the JSON "
    "object described at the end of this prompt, and skip the `review record` and `--launch-mode` steps above. "
    "Write no file at all (your notes belong in the object's `notes`), and do not commit, push or run `gh`: "
    "a run that writes anything else is reported as a review failure, and output with no valid object is a rerun "
    "request, never a verdict. That includes caches and build output in ignored or `work/` paths: specy-road runs "
    "you with no Python bytecode and no pytest cache, so re-run commands that only read.",
    "",
]
PASTED_LINES = [
    "End your reply with the JSON object described at the end of this prompt as well; nothing reads this "
    "session back, so you still file the record yourself with `review record` as above. A person filing an agent's "
    "verdict from a terminal with no harness marker adds `--filed-by-hand \"<who and why>\"` to that command.",
    "",
]


def stream_and_capture(cmd, *, cwd: Path, transcript: list[str], stdin: str | None = None,
                        shell: bool = False, env: dict[str, str] | None = None) -> int:
    """Run a reviewer or CLI-channel command to its end, writing each line to stderr and ``transcript``
    as it arrives."""
    proc = subprocess.Popen(
        cmd, cwd=cwd, shell=shell, env=env, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
    )
    if stdin is not None and proc.stdin:
        try:
            proc.stdin.write(stdin)
            proc.stdin.close()
        except OSError as e:   # the harness quit before reading its prompt
            sys.stderr.write(f"harness closed stdin early: {e}\n")
    assert proc.stdout is not None
    for line in proc.stdout:
        sys.stderr.write(line)
        transcript.append(line.rstrip("\n"))
    return proc.wait()


def has_subagents(prof: Profile | None) -> bool:
    """``access.subagents`` starts with ``yes`` (YAML reads a bare ``yes`` as true)."""
    access = prof.data.get("access") if prof is not None else None
    value = access.get("subagents") if isinstance(access, dict) else None
    return value is True or str(value or "").startswith("yes")


def reviewer_packet(root: Path, node_id: str, model: str, t: ReviewTarget,
                    ref: str | None = None) -> tuple[str | None, str]:
    """``(packet text, error)``. ``model``'s own delta packet, written now to ``PACKET-<model>.md``, when
    ``policy.delta_review`` lets its fix round be reviewed from one (``review_gate.delta_basis``, which
    also honours ``review packet --full``); else ``PACKET.md``, the full packet."""
    packet, own = reviews_dir(root, node_id) / PACKET_NAME, reviews_dir(root, node_id) / f"PACKET-{model}.md"
    own.unlink(missing_ok=True)   # a stale delta packet never stands in for this round's
    if not packet.is_file():
        return None, f"no review packet at {packet}; run `specy-road review packet {node_id}` first"
    text = read_text_exact(packet)
    prior = delta_basis(root, t.node, model, t.commit)[0]   # None under `review packet --full`
    if prior is None:
        return text, ""
    text = build_packet(root, node_id, ref=ref, verify_cmds=[], max_diff_lines=0, max_diff_bytes=0, prior=prior)
    own.write_text(text, encoding="utf-8", newline="")
    print(f"note: {model} reviews the change since its passing review of {prior.data['commit']} from {own}",
          file=sys.stderr)
    return text, ""


def fix_check_section(root: Path, model: str, t: ReviewTarget) -> list[str]:
    """The fix-check section when the current READY's ``fix_of`` names ``model``'s block of the fix's parent
    (``review_gate.fix_of_for``); every other reviewer, and a READY without ``fix_of``, gets none."""
    ready = latest_ready(root, t.node_id, (t.entry or {}).get("branch"), acceptance_ids(t.node))
    fix = fix_of_for(root, t.node, ready, t.commit)
    if fix is None or fix.block is None or fix.blocker != model:
        return []
    diff = git_diff_text(["diff", f"{fix.blocked}..{fix.fix}"], root)
    return fix_check_lines(fix, _fence(diff if diff is not None else "(git could not produce the diff)", "diff"))


def reviewer_lines(root: Path, node_id: str, model: str, t: ReviewTarget, ref: str | None,
                   loop, read_back: bool = True, config: dict | None = None) -> tuple[list[str], str | None, str]:
    """``(preamble lines, packet text, error)`` for a reviewer; the packet is ``None`` on error. The preamble
    lets a resumed session file a passing review when the packet is ``model``'s delta and ``policy.reviewer_resumed_delta``
    is on (M11.36); ``read_back`` (specy-road reads its final message and files the record, as
    ``review delegate`` and ``--channel cli`` do) says not to file it by hand (M8.3). ``config``'s
    ``policy.signed_reviews`` adds ``--sign-key`` to the record command."""
    signed = bool(((config or {}).get("policy") or {}).get("signed_reviews"))
    packet, err = reviewer_packet(root, node_id, model, t, ref)
    if packet is None:
        return [], None, err
    # reviewer_packet writes PACKET-<model>.md only for a delta round (and removes a stale one first)
    resumed = (reviews_dir(root, node_id) / f"PACKET-{model}.md").is_file() and resumed_delta_on(root)
    return (reviewer_preamble(node_id, model, ref, resumed_delta=resumed, signed=signed) + REMOVED_TEXT_LINES
            + PROBE_RULES_LINES + LAUNCH_MODE_LINES + verify_cmd_lines(root) + reviewer_lesson_lines(root)
            + escalated_note(loop, node_id) + fix_check_section(root, model, t)
            + (READ_BACK_LINES if read_back else PASTED_LINES)), packet, ""


def role_check(root: Path, node_id: str, role: str, model: str) -> tuple[dict, dict, str | None]:
    """``(config, roster entry, error)``: the pinned roster has ``model`` in the role's need (``rca`` is a reviewer's),
    available, and not excluded as a guidance-bypass model (M21.44: executor and reviewer needs only)."""
    config, err = pinned_config(root)
    if err:
        return config, {}, f"orchestration config: {err}"
    entry = next((e for e in config.get("roster") or [] if e.get("id") == model), None)
    if entry is None:
        return config, {}, f"{model!r} is not in the roster (roadmap/orchestration.yaml)"
    need = "reviewer" if role == "rca" else role
    if need == "reviewer" and human_identity(model, entry.get("family")):
        return config, entry, OPERATOR_ROLE_MESSAGE
    substitute = need == "reviewer" and substitute_for(config, node_id, model) is not None
    if need not in (entry.get("roles") or []) and not substitute:
        return config, entry, f"{model!r} does not have the {need} role in the roster"
    if not is_available(entry):
        return config, entry, unavailable_prompt_error(model, entry)
    if need != "coordinator":
        return config, entry, guidance_bypass_refusal(config, entry, pinned_profile_for_entry(root, entry), root)
    return config, entry, None


def _target_node(root: Path, node_id: str, role: str, ref: str | None):
    """``(target, nodes, node, error)``; a coordinator's leaf need not be claimed yet (its prompt picks it up)."""
    nodes = load_roadmap(root)["nodes"]
    try:
        t = resolve_target(root, node_id, ref, nodes=nodes)
    except ReviewTargetError as e:
        if role != "coordinator":
            return None, [], None, str(e)
        t = None   # the coordinator's prompt is what picks the leaf up
    node = t.node if t else next((n for n in nodes if n.get("id") == node_id), None)
    return t, nodes, node, None if node is not None else f"unknown node id: {node_id}"


def _leaf_check(node_id: str, model: str, entry: dict, node: dict, executor: bool) -> str | None:
    """Why ``entry`` may not take this leaf: an executor's class, then the leaf's sensitivity."""
    need = node_eligibility(node)
    if executor and need != ANY and str(entry.get("class") or "") != need:
        return (f"{node_id} needs executor class {need!r}; {model!r} is "
                f"{entry.get('class') or 'unclassed'} (`specy-road orchestrate plan`)")
    if not may_handle(entry, node_sensitivity(node)):
        return (f"{node_id} is {node_sensitivity(node)!r} and {model!r} may process only "
                f"{entry_may_process(entry)}; route it to a model that may (`specy-road orchestrate plan`)")
    return None


def _role_lines(root: Path, node_id: str, role: str, model: str, entry: dict, t, prof: Profile | None, loop,
                zones: list[str], context_feedback: bool, review: tuple,
                note: str | None) -> tuple[list[str], str | None, str | None]:
    """``(lines, packet, error)``: the role's own preamble; ``review`` is ``(ref, read_back, config)``."""
    if role == "executor":
        lines = executor_preamble(node_id, model, zones, entry.get("subagent_family_lock"),
                                  reviews_dir(root, node_id), project_prefix(root))
        lines += FILE_LIMIT_LINES + rework_lines(root, node_id, t, note)
        lines += [SUBAGENT_LINE, ""] if has_subagents(prof) else []
        return lines + (CONTEXT_FEEDBACK_LINES if context_feedback else []), None, None
    if role == "reviewer":
        preamble, packet, err = reviewer_lines(root, node_id, model, t, review[0], loop, review[1], review[2])
        return preamble, packet, err if packet is None else None
    if role == "rca":
        return rca_preamble(root, node_id, model, loop.escalation) + [DATA_LINE, ""], None, None
    return coordinator_preamble(node_id) + coordinator_decision_lines(), None, None


def build_prompt(root: Path, node_id: str, *, role: str, model: str,
                 ref: str | None = None, context_feedback: bool = False, read_back: bool = True,
                 force_reason: str | None = None, note: str | None = None) -> tuple[str, Profile | None, str | None]:
    """``(text, profile, error)``; ``ref`` names the branch or commit under review, as ``review packet --ref``;
    ``context_feedback`` adds the pilot's three-line block to an executor prompt; ``read_back``: :func:`reviewer_lines`;
    ``force_reason`` starts an ``rca`` prompt although the loop is not escalated (:func:`review_rca.rca_trigger`)."""
    config, entry, err = role_check(root, node_id, role, model)
    t, nodes, node, err = (None, [], None, err) if err else _target_node(root, node_id, role, ref)
    err = err or _leaf_check(node_id, model, entry, node, executor=bool(t) and role == "executor")
    if err:
        return "", None, err
    prof = pinned_profile_for_entry(root, entry)
    if prof is not None and not prof.ok:
        return "", prof, f"profile for {model!r}: " + "; ".join(prof.errors)
    zones = list(t.touch_zones) if t else []
    loop = loop_state(root, node_id) if role in ("reviewer", "rca") else None
    if role == "rca":
        loop.escalation, err = rca_trigger(root, node_id, model, loop, force_reason)
    title = "Root-cause analysis" if role == "rca" else role.title()
    lines = [f"# {title} prompt: `{node_id}` for `{model}`", ""]
    # the AGENTS.md rule: a prompt names its commit, or the agent stops to ask
    lines += [f"base: {t.commit}", ""] if t and t.commit else []
    if t and not err:
        lines += precondition(role, node_id, t, reviews_dir(root, node_id) / PACKET_NAME, project_prefix(root),
                              forced=role == "rca" and loop.escalation.rule == "forced")
    body, packet, err = (None, None, err) if err else _role_lines(root, node_id, role, model, entry, t, prof, loop,
                                                                   zones, context_feedback, (ref, read_back, config), note)
    if err:
        return "", prof, err
    lines += body + profile_lines(prof, role, zones)
    if role == "reviewer":
        lines += ["---", "", packet.rstrip(), "", "---", ""] + schema_lines()
    else:
        lines += ["---", "", render_brief(node_id, index(nodes), repo_root=root, include_history=False).rstrip(), ""]
    lines += rca_evidence(root, t, loop) if role == "rca" else []
    return "\n".join(lines) + "\n", prof, None


def run_cli_channel(prof: Profile | None, prompt_path: Path, root: Path, preflight: str | None = None,
                    entry_cli: str | None = None, *, harness: str | None = None, role: str | None = None,
                    transcript: list[str] | None = None) -> int:
    """Any role but a reviewer's (:func:`run_reviewer_channel`): the cli as written, as ``role`` (it and the
    ``preflight`` get ``SPECY_ROAD_ORCHESTRATION_ROLE``). The ``preflight`` runs before
    anything else is even inspected: a failed check stops the command whatever else is wrong."""
    rc = run_preflight(preflight, root, role)
    if rc:
        return rc
    # `rca` is a reviewer's turn; a harness the roster does not name has no effort flag.
    level = prof.effort("reviewer" if role == "rca" else role) if prof and role else None
    cli, effort, err = resolve_cli(prof, entry_cli, harness, level)
    if err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return run_plain_cli(str(cli), prompt_path, root, effort, transcript, role)


def show_cli(prof: Profile | None, prompt_path: Path, entry_cli: str | None, harness: str | None,
             role: str | None) -> int:
    """``prompt --channel cli`` without ``--run``, any role but a reviewer's: print the command, start nothing."""
    level = prof.effort("reviewer" if role == "rca" else role) if prof and role else None
    cli, _effort, err = resolve_cli(prof, entry_cli, harness, level)
    if err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"would run: {cli} (prompt: {prompt_path}); add --run to launch it", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The ``specy-road prompt`` parser."""
    p = argparse.ArgumentParser(prog="specy-road prompt", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("node_id")
    add_model_arg(p, required=True)
    p.add_argument("--role", required=True, choices=PROMPT_ROLES)
    p.add_argument("--channel", choices=CHANNELS, default="paste",
                   help="cli writes the prompt and prints the command it would run (the roster's channels.cli, "
                        "else a reviewer's read-only harness command or another role's access.cli; <prompt> = the "
                        "prompt text, {prompt} = its file path, {effort} = the harness's flag for the role's effort) "
                        "and launches nothing without --run; paste/subagent only write the file")
    p.add_argument("--run", action="store_true",
                   help="With --channel cli: launch that command (the only flag that starts a process); a "
                        "reviewer runs in the leaf's worktree and specy-road files its record")
    p.add_argument("--worktree", type=Path, metavar="PATH",
                   help="Reviewer --channel cli: run in this checkout instead of the worktree that has the leaf's "
                        "claimed branch checked out")
    p.add_argument("-o", "--output", type=Path,
                   help="Prompt file. A relative path is relative to the current directory; after that, a path "
                        "inside the project follows the safe-write rule and a path outside is a plain write")
    add_ref_arg(p)
    p.add_argument("--context-feedback", action="store_true",
                   help="Executor only: ask for the pilot's three-line context-feedback block "
                        "(missing / wrong / unused) at the end of the implementation summary")
    p.add_argument("--force", action="store_true",
                   help="rca only: build a root-cause prompt although the loop is not escalated "
                        "(a coordinator-initiated analysis); needs --reason")
    p.add_argument("--reason", help="With --force: why the analysis is due; the prompt and the RCA record carry it")
    p.add_argument("--sign-key", type=Path, metavar="PATH",
                   help="Reviewer --channel cli: sign the filed record with this OpenSSH private key "
                        "(`review record --sign-key`; needed under policy.signed_reviews)")
    add_repo_root_arg(p)
    return p


def main(argv: list[str] | None = None) -> None:
    """Write a role prompt. A command error is printed once and becomes its exit code."""
    run_reporting(lambda: _prompt_command(argv))


def _prompt_command(argv: list[str] | None) -> None:
    p = build_parser()
    ns = p.parse_args(argv)
    if ns.force and ns.role != "rca":
        p.error("--force applies only to --role rca")
    if ns.force != bool((ns.reason or "").strip()):
        p.error("--force needs a non-empty --reason, and --reason needs --force")
    if ns.run and ns.channel != "cli":
        p.error("--run applies only to --channel cli")
    root = resolve_repo_root(ns)
    lock = contextlib.ExitStack()
    try:
        if ns.role == "reviewer" and ns.channel == "cli" and ns.run:   # bare-mode auth only: the roster preflight still runs after the RUN opens
            config, _err = pinned_config(root)
            entry = next((e for e in config.get("roster") or [] if e.get("id") == ns.model), {})
            blocked = reviewer_launch_block(pinned_profile_for_entry(root, entry), entry, root)
            if blocked is not None:
                raise SystemExit(blocked.exit or 1)
            lock.enter_context(review_run_lock(reviews_dir(root, ns.node_id)))   # before the run writes any file
        with lock:
            _run(ns, root)
    except ReviewRunBusy as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from None
    except safe_write.SafeWriteError as e:   # a symlink at the lock or at the prompt file: nothing was launched
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1) from None


def _spelled(path: Path) -> Path:
    """``path`` with ``.`` and ``..`` collapsed, without following a symlink.

    A relative path is relative to the cwd, which is where a plain write creates it. An absolute path stays
    absolute. The inside-project choice is made only after this, so ``-o relative.md`` is never joined to the
    project first.
    """
    full = path if path.is_absolute() else Path.cwd() / path
    parts: list[str] = []
    for name in full.parts:
        if name == "..":
            if len(parts) > 1:
                parts.pop()
        elif name != ".":
            parts.append(name)
    return Path(*parts)


def _in_project(root: Path, path: Path) -> bool:
    """``path`` after :func:`_spelled` lies under the spelled project root."""
    base = _spelled(root)
    full = _spelled(path)
    return full == base or base in full.parents


def _write_prompt(root: Path, out: Path, text: str) -> None:
    """Write the prompt at its cwd-relative destination.

    Inside the project the spelled path goes through the safe-write rule; outside, it is the caller's own write.
    """
    dest = _spelled(out)
    if _in_project(root, dest):
        safe_write.write(_spelled(root), dest, text)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8", newline="")


def _launch_warning(ns: argparse.Namespace, config: dict, entry: dict, prof: Profile | None, root: Path) -> None:
    """M21.44: an opted-in guidance-bypass model's warning, once, when ``--run`` launches an executor or reviewer."""
    if ns.run and ns.role != "coordinator" and (note := guidance_bypass_warning(config, entry, prof, root)):
        print(note, file=sys.stderr)


def _run(ns: argparse.Namespace, root: Path) -> None:
    """:func:`main` after its arguments: write the prompt and, with ``--channel cli``, show its command, or with
    ``--run`` as well, run it."""
    config, _ = pinned_config(root)
    entry = next((e for e in config.get("roster") or [] if e.get("id") == ns.model), {})
    entry_cli = (entry.get("channels") or {}).get("cli")
    read_back = ns.channel == "cli" and ns.run   # every launched reviewer turn is read back and filed
    text, prof, err = build_prompt(root, ns.node_id, role=ns.role, model=ns.model, ref=ns.ref,
                                   context_feedback=ns.context_feedback, read_back=read_back,
                                   force_reason=ns.reason if ns.force else None)
    if err:
        print(f"error: {err}", file=sys.stderr)
        raise SystemExit(1)
    out = ns.output or root / "work" / f"prompt-{ns.node_id}-{ns.role}-{ns.model}.md"
    _write_prompt(root, out, text)
    print(f"Wrote {out}", file=sys.stderr)
    if prof is None:
        print(f"note: no profile for {ns.model!r}; the prompt has no model notes (see `specy-road models list`)", file=sys.stderr)
    if ns.channel != "cli":
        raise SystemExit(0)
    _launch_warning(ns, config, entry, prof, root)
    if ns.role != "reviewer":
        if not ns.run:
            raise SystemExit(show_cli(prof, out, entry_cli, entry.get("harness"), ns.role))
        raise SystemExit(run_cli_channel(prof, out, root, entry.get("preflight"), entry_cli,
                                         harness=entry.get("harness"), role=ns.role))
    raise SystemExit(reviewer_turn(prof, out, root, entry, ns.model, ns.node_id, ns.ref, ns.worktree, ns.sign_key,
                                   run=ns.run))


if __name__ == "__main__":
    main()
