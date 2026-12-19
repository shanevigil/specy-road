"""The ``codex`` harness adapter: ``codex exec --json`` (slice 7b).

Split from :mod:`specy_road.orchestration.workers.worker_adapters` for the file limit; callers reach it through that module.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from specy_road.git_subprocess import git_path, run_bytes
from specy_road.orchestration.workers.worker_adapter_base import (CODEX_POLICY, CODEX_REVIEW_POLICY, Adapter, Capabilities, Launch,
                                         Parsed, Unsupported, _model_flag)
from specy_road.orchestration.workers.worker_adapter_parsers import (
    _json,
    _snip,
    _text,
    limit_detail,
    usage_fields,
)
from specy_road.orchestration.workers.worker_usage_delta import SESSION_TOKENS

#: Memories off on launch and resume, as config (``exec resume`` takes ``-c``): the feature and both of its
#: switches (harness-facts: ``--disable memories`` is ``features.memories=false``; v2's key names are undocumented).
CODEX_MEMORY_OFF = ("-c", "features.memories=false", "-c", "memories.use_memories=false",
                    "-c", "memories.generate_memories=false")

def codex_homes() -> Path:
    """Where the per-profile ``CODEX_HOME`` directories live, one per model id the harness is told."""
    return Path.home() / ".specy-road" / "codex-home"


def profile_home(model: str | None) -> Path:
    """The profile's own ``CODEX_HOME``: none of the user's config, memories or global AGENTS.md reaches the
    worker, and its sessions stay apart. The user's ``auth.json`` is linked in, so the login carries over."""
    home = codex_homes() / re.sub(r"[^A-Za-z0-9._-]", "_", model or "default")
    home.mkdir(parents=True, exist_ok=True)
    auth = user_home() / "auth.json"
    if auth.is_file() and not (home / "auth.json").exists() and not (home / "auth.json").is_symlink():
        (home / "auth.json").symlink_to(auth)
    return home


def user_home() -> Path:
    """The user's own ``CODEX_HOME``: where a ``channels.cli`` that sets none leaves its sessions."""
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _rollouts(session_id: str, roots: list[tuple[Path, str]]) -> list[Path]:
    """The thread's rollout files under the first ``(home root, glob prefix)`` of ``roots`` that has any."""
    for root, prefix in roots:
        hits = sorted(root.glob(f"{prefix}sessions/**/*{session_id}*.jsonl")) if root.is_dir() else []
        if hits:
            return hits
    return []


def session_home(session_id: str) -> Path | None:
    """The per-profile home whose ``sessions/`` holds the thread's rollout, so a resume finds it."""
    hits = _rollouts(session_id, [(codex_homes(), "*/")])
    return codex_homes() / hits[0].relative_to(codex_homes()).parts[0] if hits else None


def thread_model(line: str, homes: Iterable[Path] = ()) -> str | None:
    """The model Codex recorded for the thread a ``thread.started`` line names (``codex exec --json`` names none
    itself): the last ``turn_context.model`` of its rollout. The rollout is looked up in one ordered list of homes:
    the per-profile homes (as :func:`session_home` finds it, a default launch), each of ``homes`` (the
    ``CODEX_HOME`` a ``channels.cli`` sets: :func:`~specy_road.review_model_check.cli_codex_homes`), then
    :func:`user_home` (a ``channels.cli`` that sets none). An id that is not a plain thread id (glob characters from
    untrusted output) or a thread with no rollout in those homes gives ``None``."""
    d = _json(line)
    tid = d.get("thread_id") if d and d.get("type") == "thread.started" else None
    if not isinstance(tid, str) or not re.fullmatch(r"[0-9A-Za-z-]+", tid):
        return None
    hits = _rollouts(tid, [(codex_homes(), "*/"), *((h, "") for h in (*homes, user_home()))])
    model = None
    for row in hits[0].read_text(errors="replace").splitlines() if hits else []:
        e = _json(row)
        ctx = e.get("payload") if e and e.get("type") == "turn_context" else None
        if isinstance(ctx, dict) and isinstance(ctx.get("model"), str) and ctx["model"].strip():
            model = ctx["model"].strip()
    return model


#: The one extra writable-root override. Fresh ``exec`` and ``exec resume`` both take ``-c``.
_WRITABLE_ROOTS = "sandbox_workspace_write.writable_roots"


def _linked_admin(worktree: Path) -> Path | None:
    """The linked-worktree admin directory named by the worktree's ``.git`` file.

    Read from the file, not from a successful ``rev-parse``: a gitdir git cannot
    resolve is still a linked worktree, and construction then refuses.
    """
    dot = worktree / ".git"
    if not dot.is_file():
        return None
    line = dot.read_text(encoding="utf-8").strip()
    if not line.startswith("gitdir:"):
        return None
    admin = Path(line.removeprefix("gitdir:").strip())
    return admin if admin.parent.name == "worktrees" else None


def _resolved_git_path(worktree: Path, args: list[str], admin: Path) -> Path:
    """The absolute path git prints, or a refusal carrying git's own error."""
    found = git_path(args, worktree)
    if found is not None:
        return found
    detail = run_bytes(args, worktree).message
    message = detail or f"git {' '.join(args)} failed"
    raise Unsupported(f"{admin}: {message}")


def _prepare_coordination(path: Path, root: Path | None = None) -> None:
    """Create a missing directory under ``root``. A symlink on the way is refused.

    ``root`` defaults to the project that owns a sessions or review directory.
    """
    from specy_road.review_files import project_of  # noqa: PLC0415 — keep the adapter graph small
    from specy_road.safe_write import SafeWriteError, mkdirs  # noqa: PLC0415

    try:
        mkdirs(root or project_of(path), path)
    except SafeWriteError as err:
        raise Unsupported(str(err)) from err


def _linked_roots(worktree: Path, repo_root: Path | None, node_id: str | None,
                  branch: str | None) -> list[str]:
    """The one ``-c`` writable-root override for a linked-worktree leaf, or nothing.

    Launch and resume both call this, so the review directory is not a separate
    ``--add-dir``. A plain checkout, or a turn with no leaf id or project root,
    keeps the executor's existing roots. The six paths are this worktree's git
    directory, the common ``objects``, the directory that holds ``branch``'s ref
    under ``refs/heads`` and the matching one under ``logs/refs/heads``, the
    shared sessions directory and that leaf's review directory.

    The two ref directories are the narrowest grant a commit works with: git
    creates ``<ref>.lock`` beside the ref, and Codex takes no file as a root.
    Sibling branches in that directory stay writable; for a branch with no slash
    the directory is ``refs/heads`` itself. ``branch`` is the claim's or the
    worker record's, never read from ``HEAD``; without one construction refuses.
    Both directories are created here, since packing refs removes an empty one.
    """
    if not repo_root or not node_id or (admin := _linked_admin(worktree)) is None:
        return []
    if not branch:
        raise Unsupported(f"{worktree}: a Codex executor in a linked worktree needs the branch its "
                          "claim or worker record names, to scope its ref grant; none was given")
    gitdir = _resolved_git_path(worktree, ["rev-parse", "--absolute-git-dir"], admin)
    common_args = ["rev-parse", "--path-format=absolute", "--git-common-dir"]
    common = _resolved_git_path(worktree, common_args, admin)
    from specy_road.orchestration.guard.session_presence import sessions_dir  # noqa: PLC0415
    from specy_road.review_files import reviews_dir  # noqa: PLC0415

    sessions, reviews = sessions_dir(repo_root), reviews_dir(repo_root, node_id)
    _prepare_coordination(sessions)
    _prepare_coordination(reviews)
    heads = Path("refs", "heads", branch).parent
    ref_dirs = [common / heads, common / "logs" / heads]
    for path in ref_dirs:
        _prepare_coordination(path, common)
    roots = [gitdir, common / "objects", *ref_dirs, sessions, reviews]
    encoded = json.dumps([str(path) for path in roots], ensure_ascii=False)
    return ["-c", f"{_WRITABLE_ROOTS}={encoded}"]


class Codex(Adapter):
    harness = "codex"
    caps = Capabilities(resume=True, interrupt=False, steer=False, handoff=True, events=True,
                        notes="codex exec --json (prompt on stdin); thread id from thread.started; "
                              "resume = `codex exec resume <id> -` (prompt on stdin); hand off with `codex resume`")

    def launch(self, prompt_path: Path, worktree: Path, model: str | None, cli: str | None,
               *, node_id: str | None = None, repo_root: Path | None = None, launch_mode: str = "full",
               effort: str | None = None, harness_bin: str | None = None,
               branch: str | None = None) -> Launch:
        custom = self._custom(cli, prompt_path, effort=effort, node_id=node_id, repo_root=repo_root)
        if custom:
            return custom
        argv = [self._program(harness_bin), "exec", "--json", *_model_flag("-m", model),
                *self.effort_flag(effort), *CODEX_POLICY, *CODEX_MEMORY_OFF, "-C", str(worktree),
                *_linked_roots(worktree, repo_root, node_id, branch), "-"]
        return Launch(argv, stdin=_text(prompt_path), env={"CODEX_HOME": str(profile_home(model))})

    def resume(self, session_id: str, prompt_path: Path, worktree: Path, model: str, cli: str | None,
               *, node_id: str | None = None, repo_root: Path | None = None, launch_mode: str = "full",
               effort: str | None = None, harness_bin: str | None = None,
               branch: str | None = None) -> Launch:
        custom = self._custom(cli, prompt_path, session_id, effort, node_id=node_id, repo_root=repo_root)
        if custom:
            return custom
        # Same policy as the launch, on stdin (128 KiB argv cap). `exec resume` takes no --sandbox,
        # -C or --add-dir, so the policy and the narrow roots are the same -c values.
        home = session_home(session_id) or profile_home(model)   # where the launch left the thread
        argv = [self._program(harness_bin), "exec", "resume", "--json", *_model_flag("-m", model),
                *self.effort_flag(effort), *CODEX_POLICY, *CODEX_MEMORY_OFF,
                *_linked_roots(worktree, repo_root, node_id, branch), session_id, "-"]
        return Launch(argv, stdin=_text(prompt_path), session_id=session_id,
                      env={"CODEX_HOME": str(home)})

    def reviewer_launch(self, prompt_path: Path, model: str | None, reviews: Path, effort: str | None = None,
                        session: tuple[str, bool] | None = None, *, schema: Path | None = None,
                        output: Path | None = None, harness_bin: str | None = None) -> Launch:
        """A reviewer's turn in the read-only sandbox: it writes nothing, so it needs no writable root, and the
        verdict comes back as the final message, shaped by ``--output-schema`` and written to ``-o``. Both flags
        are documented for ``codex exec`` only, so a resume (``session`` is ``(id, True)``) leaves them out and
        its last ``agent_message`` is parsed instead; a fresh turn cannot choose its thread id. A resume passes
        ``-m`` again, as the fresh turn does, so a format-repair retry runs on the requested model. Both turns pass
        ``CODEX_MEMORY_OFF`` and an isolated ``CODEX_HOME``: the profile's on a fresh turn, the session's home
        (else the profile's) on resume, as a worker launch and resume do."""
        if session and session[1]:
            home = session_home(session[0]) or profile_home(model)   # where the fresh turn left the thread
            return Launch([self._program(harness_bin), "exec", "resume", "--json", *_model_flag("-m", model),
                           *self.effort_flag(effort), *CODEX_REVIEW_POLICY, *CODEX_MEMORY_OFF,
                           session[0], "-"], stdin=_text(prompt_path), session_id=session[0],
                          env={"CODEX_HOME": str(home)})
        return Launch([self._program(harness_bin), "exec", "--json", *_model_flag("-m", model), *self.effort_flag(effort),
                       *CODEX_REVIEW_POLICY, *CODEX_MEMORY_OFF, *(["--output-schema", str(schema)] if schema else []),
                       *(["-o", str(output)] if output else []), "-"], stdin=_text(prompt_path),
                      env={"CODEX_HOME": str(profile_home(model))})

    def parse(self, line: str) -> Parsed | None:
        d = _json(line)
        if not d:
            return None
        t = d.get("type")
        if t == "thread.started":
            return Parsed("started", f"codex thread {d.get('thread_id')}", d.get("thread_id"))
        if t == "item.completed":
            item = d.get("item") or {}
            if item.get("type") == "agent_message":
                text = str(item.get("text") or "")
                return Parsed("output", _snip(text) or "(empty message)",
                              detail={"message": text} if text else None)
            return Parsed("output", f"{item.get('type', 'item')} done")
        if t == "turn.completed":
            usage = usage_fields(d.get("usage"))
            # The thread's running total on `exec resume`, not the turn's: the wrapper subtracts the last turn's
            # (worker_usage_delta), as it does Claude's session cost.
            usage["session_usage"] = {k: usage[k] for k in SESSION_TOKENS}
            return Parsed("turn_completed", "turn completed", detail={"usage": d.get("usage")}, usage=usage)
        if t in ("turn.failed", "error"):
            raw = json.dumps(d.get("error") or d.get("message") or d)
            return Parsed("error", _snip(raw), detail={"message": raw})
        return None

    def parse_events(self, line: str, launch: Launch) -> list[Parsed]:
        # A price estimate from the running token total is the session's cost too: recorded the same way.
        out = [replace(p, usage={**p.usage, "session_cost_usd": p.usage.get("cost_usd")}) if p.usage else p
               for p in super().parse_events(line, launch)]
        d = _json(line)
        # A limit arrives as a failure whose text names the reset ("try again in/at"): read it, never the exit code.
        limit = limit_detail(out[0].detail["message"], failed=True) if out and out[0].type == "error" and d else None
        if limit:
            out.append(Parsed("usage_limited", f"usage limit; resets {limit['reset_at'] or 'at an unstated time'}",
                              detail={**limit, "source": f"codex {d.get('type')}"}))
        return out

    def human_resume(self, session_id: str, worktree: Path) -> list[str]:
        home = session_home(session_id)   # the worker's thread is in its profile's CODEX_HOME, not ~/.codex
        return ["env", f"CODEX_HOME={home}", "codex", "resume", session_id] if home else ["codex", "resume", session_id]
