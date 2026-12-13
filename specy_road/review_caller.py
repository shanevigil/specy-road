"""Who runs ``specy-road review record`` from the command line, and whether it may file under ``--model`` (M21.31).

A review record files only under the caller's own model. The caller is identified by the environment, never by
anything it types (:func:`caller`):

* ``SPECY_ROAD_WORKER_ID`` set: the worker record it names (:func:`~specy_road.worker_state.load_record`) gives the
  model, ahead of any harness marker the worker inherited. An id whose record cannot be read, decoded, parsed or
  validated, for whatever reason, is an error (:class:`CallerError`), never a traceback;
* else exactly one marker of :data:`HARNESS_MARKERS`: that harness;
* else (no marker, or two or more): unidentified.

:func:`refusal` is what the ``review record`` argparse handler checks before any write, lock or ``REJECTED`` file. A
worker files only as its own model, a harness only for a roster entry on that harness (an entry with no harness, or
``generic``, matches none), and an unidentified caller (a human in a plain terminal) only with ``--filed-by-hand '<who
and why>'``, stored as ``filed_by_hand``; the gate counts such a record only when it is signed or
``policy.count_unsigned_hand_filed_evidence`` is on. ``review delegate`` and ``prompt --channel cli --run`` file through
``file_review`` and are not checked here. Cooperative, like READY: ``policy.signed_reviews`` is the strong check.

:func:`direct_person_refusal` is the stricter check of a command only a person at a terminal may run (``review
defer``, direct confirmation with ``review accept-policy``, a ``human:`` criterion's ``decisions close``, and ``mark-implementation-reviewed``'s
interactive human approval and operator decision). It refuses any set ``SPECY_ROAD_ORCHESTRATION_ROLE``, any
``SPECY_ROAD_WORKER_ID`` (readable or not) and any harness marker, two or more included, whether or not stdin is a
terminal; each command keeps its own terminal check. A process that clears every marker still passes as a person.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from specy_road.orchestration.guard.orchestration_role_env import ROLE_ENV
from specy_road.orchestration_config import effective_config, roster_entry
from specy_road.review_policy_pin import policy_source
from specy_road.orchestration.workers.worker_state import load_record

#: ``(harness, environment variable, value)``: the marker each harness exports to the commands it runs, confirmed
#: against the §9 replay versions (2026-11-05): Claude Code 2.1.318, codex-cli 0.166.0, Cursor agent
#: 2026.11.05-86047df. ``None``: any non-empty value.
HARNESS_MARKERS: tuple[tuple[str, str, str | None], ...] = (
    ("claude-code", "CLAUDECODE", "1"),
    ("codex", "CODEX_THREAD_ID", None),
    ("cursor", "CURSOR_AGENT", "1"),
)


class CallerError(Exception):
    """``SPECY_ROAD_WORKER_ID`` is set but names no readable worker record."""


def caller(repo_root: Path, env: Mapping[str, str] | None = None) -> tuple[str, str] | None:
    """``("worker", model)``, ``("harness", name)`` or ``None`` (unidentified); module docstring."""
    env = os.environ if env is None else env
    wid = env.get("SPECY_ROAD_WORKER_ID")
    if wid is not None:
        try:
            return "worker", load_record(repo_root, wid).model
        except Exception as e:   # any record that cannot be read, decoded, parsed or validated: fail closed
            raise CallerError(f"SPECY_ROAD_WORKER_ID is {wid!r}, which names no readable worker record ({e})") from None
    found = harness_markers(env)
    return ("harness", found[0]) if len(found) == 1 else None


def harness_markers(env: Mapping[str, str]) -> list[str]:
    """Each harness of :data:`HARNESS_MARKERS` whose marker ``env`` carries."""
    return [h for h, var, want in HARNESS_MARKERS if (env.get(var) == want if want else env.get(var))]


def observed_session() -> dict[str, str]:
    """Report only harness and thread identifiers observed in this process."""
    observed = harness_markers(os.environ)
    result = {"observed_harness": ", ".join(observed)} if observed else {}
    if "codex" in observed:
        result["observed_thread"] = os.environ["CODEX_THREAD_ID"]
    return result


def direct_person_refusal(repo_root: Path, env: Mapping[str, str] | None = None) -> str | None:
    """Why this command is not a person's own, else ``None`` (module docstring): an orchestration role, a worker
    (an unreadable ``SPECY_ROAD_WORKER_ID`` included) or a harness marker. Unlike :func:`caller`, two or more
    markers refuse too: only zero markers is a plain terminal."""
    env = os.environ if env is None else env
    if (role := env.get(ROLE_ENV)) is not None:
        return f"{ROLE_ENV} is {role!r}, so this command runs as an agent"
    try:
        who = caller(repo_root, env)
    except CallerError as e:
        return str(e)
    found = harness_markers(env)
    if who is None and not found:
        return None
    return f"this command runs under {who[0]} {who[1]}" if who else f"this command runs under {', '.join(found)}"


def add_filed_by_hand_args(parser: argparse.ArgumentParser) -> None:
    """Accept either spelling and keep the old spelling out of help."""
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--filed-by-hand", metavar="WHO_AND_WHY",
                         help="When filing an agent's verdict from an unidentified terminal, say who files "
                              "it and why in one non-blank line. Unsigned evidence counts only under "
                              "policy.count_unsigned_hand_filed_evidence.")
    options.add_argument("--human-filed", help=argparse.SUPPRESS)


def filed_by_hand(ns: Any) -> str | None:
    """The attestation from either CLI spelling, or None for a delegated run."""
    value = getattr(ns, "filed_by_hand", None)
    return value if value is not None else getattr(ns, "human_filed", None)


def _attestation_problem(text: str | None) -> str | None:
    """One rule for ``--filed-by-hand`` (A2): not blank, and one line by :meth:`str.splitlines` (no ``\\n``, ``\\r``,
    U+2028 or other break). Anything else on the line, a tab or a control character included, is kept."""
    if text is None:
        return ("this command runs under no identified harness (no SPECY_ROAD_WORKER_ID, and not exactly one of "
                + ", ".join(var for _, var, _ in HARNESS_MARKERS)
                + "); a person filing an agent verdict by hand passes --filed-by-hand '<who and why>'")
    if not text.strip() or text.splitlines() != [text]:
        return "--filed-by-hand takes one non-blank line saying who files this record and why"
    return None


def refusal(repo_root: Path, ns: Any) -> str | None:
    """Why ``ns`` (``review record``'s arguments) may not file under ``ns.model``, else ``None``. For a matching
    identified caller a ``--filed-by-hand`` is dropped from ``ns`` with a note, so it is not stored."""
    if getattr(ns, "human_filed", None) is not None:
        ns.warn_deprecated("review record --human-filed", "review record --filed-by-hand")
    try:
        who = caller(repo_root)
    except CallerError as e:
        return f"{e}; nothing was written"
    if who is None:
        why = _attestation_problem(filed_by_hand(ns))
        return f"{why}; nothing was written" if why else None
    kind, name = who
    if kind == "worker":
        if name != ns.model:
            return (f"{ns.model} is not this worker's model, and this command runs under a worker of {name}; file a "
                    "review only under your own model id (AGENTS.md, Review roles); nothing was written")
    else:
        ref, err = policy_source(repo_root)
        config, err = (None, err) if err else effective_config(repo_root, ref)
        entry = None if err else roster_entry(config, ns.model)
        if entry is not None and entry.get("harness") != name:   # an unrostered model is refused later
            return (f"{ns.model} is a {entry.get('harness') or 'harness-less'} roster entry and this command runs "
                    f"under {name}; file a review only under your own model id (AGENTS.md, Review roles); "
                    "nothing was written")
    if filed_by_hand(ns) is not None:
        print(f"note: --filed-by-hand ignored: this command runs under {kind} {name}, which matches {ns.model}",
              file=sys.stderr)
        ns.filed_by_hand = ns.human_filed = None
    return None
