"""Whether a launched reviewer's harness ran the rostered model (M15.3).

A reviewer's record counts toward the gate under its roster id, so the models the harness says it ran (the first
``system/init`` event's ``model``, read as worker usage reads it: :func:`~specy_road.worker_adapter_parsers.init_model`,
each ``result`` event's: :func:`result_model`, and for Codex, whose ``--json`` stream names none, the model its rollout
recorded for the first ``thread.started`` thread that has one: :func:`~specy_road.worker_adapter_codex.thread_model`)
are compared with the roster entry's model by
:func:`~specy_road.model_names.same_model`, which normalises case, separators and display names. :func:`check_run` gives ``match``, ``mismatch`` or ``unreported``;
:func:`~specy_road.review_record_write.file_review` writes ``harness_model`` into the record and, on a mismatch,
``model_mismatch: true``, which :func:`model_mismatch_problem` keeps from counting in the gate. A harness that
reports no model is a warning only.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from specy_road.orchestration.model_names import (
    normalise,  # noqa: F401 — normalise re-exported
    same_model,
)
from specy_road.orchestration_config import harness_model, harness_model_source
from specy_road.review_answer import stream_lines
from specy_road.orchestration.workers.worker_adapter_codex import thread_model
from specy_road.orchestration.workers.worker_adapter_parsers import init_model
from specy_road.orchestration.workers.worker_adapters import _shell_words

MISMATCH_REASON = "harness ran a different model"

Check = Literal["match", "mismatch", "unreported"]


def result_model(line: str) -> str | None:
    """The model a ``result`` event names: its ``model`` string, else the one key of its ``modelUsage`` (Claude Code's
    per-model usage). Several ``modelUsage`` keys (a helper model beside the main one) name no single model."""
    try:
        d = json.loads(line)
    except (ValueError, RecursionError):   # untrusted output: deep nesting is not an exception out of here
        return None
    if not isinstance(d, dict) or d.get("type") != "result":
        return None
    if isinstance(d.get("model"), str) and d["model"].strip():
        return d["model"].strip()
    usage = d.get("modelUsage")
    return next(iter(usage)) if isinstance(usage, dict) and len(usage) == 1 and str(next(iter(usage))).strip() else None


def cli_codex_homes(entry: dict[str, Any]) -> list[Path]:
    """The ``CODEX_HOME`` values a roster entry's ``channels.cli`` and ``channels.cli_resume`` set in their own words,
    so :func:`~specy_road.worker_adapter_codex.thread_model` finds the rollout a wrapper's Codex wrote there.

    One bounded rule: each command is split by the one reading of a custom command
    (:func:`~specy_road.worker_adapters._shell_words`), and every word ``CODEX_HOME=VALUE`` counts, whatever precedes
    it (``CODEX_HOME=… codex``, ``env CODEX_HOME=…``, ``export CODEX_HOME=…;``). ``~`` and ``$VAR`` in the value are
    expanded from specy-road's own environment; a value that is then still relative or still holds a ``$`` is
    skipped. A home set where the command's text does not show it (inside a script it runs, or built at run time) is
    not found, and that run reports no model."""
    channels = entry.get("channels") if isinstance(entry.get("channels"), dict) else {}
    values = [w.split("=", 1)[1] for key in ("cli", "cli_resume") if isinstance(channels.get(key), str)
              for w in _shell_words(channels[key]) if w.startswith("CODEX_HOME=")]
    homes = [Path(os.path.expanduser(os.path.expandvars(v))) for v in values]
    return [h for h in homes if h.is_absolute() and "$" not in str(h)]


def reported_models(lines: list[str] | str, codex_homes: Iterable[Path] = ()) -> list[str]:
    """Every model the run reported, in order and without repeats: the first ``system/init`` event's (as worker usage
    reads it), each ``result`` event's (:func:`result_model`) and the rollout model of the first Codex
    ``thread.started`` thread that has one (:func:`~specy_road.worker_adapter_codex.thread_model`, also searching
    ``codex_homes``). Plain-text harnesses report none."""
    out: list[str] = []
    init_seen = thread_seen = False
    for line in stream_lines(lines) if isinstance(lines, str) else lines:   # \n only, as JSON Lines
        model = None if init_seen else init_model(line)
        init_seen = init_seen or model is not None
        if not model and not thread_seen:
            model = thread_model(line, codex_homes)
            thread_seen = model is not None
        model = model or result_model(line)
        if model and model not in out:
            out.append(model)
    return out


def check_run(lines: list[str] | str, entry: dict[str, Any], profile: Any = None) -> tuple[str | None, Check]:
    """``(harness_model, state)`` for a run's output: ``mismatch`` with the first reported model that is not the
    roster entry's when any is (so a line the model printed can add a mismatch but never hide one), else ``match``
    with the first, else ``(None, "unreported")``."""
    models = reported_models(lines, cli_codex_homes(entry))
    bad = next((m for m in models if check(m, entry, profile) == "mismatch"), None)
    if bad:
        return bad, "mismatch"
    return (models[0], "match") if models else (None, "unreported")


def rostered(root: Path, model: str) -> tuple[dict[str, Any], Any]:
    """``(entry, profile)`` for the roster entry whose ``id`` is exactly ``model`` (from the integration branch, like
    the roster ``prompt`` launched from), and its pinned profile; ``({"id": model}, None)`` when there is none. An
    exact id, never another entry whose ``harness_model`` or profile alias happens to equal it."""
    from specy_road.orchestration_pinned import pinned_config, pinned_profile_for_entry  # noqa: PLC0415

    config, err = pinned_config(root)
    entry = None if err else next((e for e in config.get("roster") or [] if e.get("id") == model), None)
    if entry is None:
        return {"id": model}, None
    prof = pinned_profile_for_entry(root, entry)
    return entry, prof if prof is not None and prof.ok else None


def resolve_effective_model(entry: dict[str, Any], profile: Any = None) -> str | None:
    """The one model a roster ``entry`` stands for, or ``None`` when it has none. It applies
    :func:`~specy_road.orchestration_config.harness_model`: the entry's ``harness_model``, else the
    profile's ``api_id``, else the roster ``id`` (for ``cursor`` with no ``channels.cli``, the
    roster ``id`` before a concrete ``api_id``). The result is rejected when empty or the
    ``unknown`` sentinel, whichever step produced it (an explicit ``harness_model: unknown``, a
    profile ``api_id`` of ``unknown``, or an ``id`` of ``unknown`` with no profile). ``prompt``
    shows and launches with this model, and :func:`check` compares against it."""
    model = harness_model(entry, profile.api_id if profile is not None else None)
    return None if (model or "").strip().lower() in ("", "unknown") else str(model)


def check(reported: str | None, entry: dict[str, Any], profile: Any = None) -> Check:
    """``reported`` against the entry's effective model (:func:`resolve_effective_model`) and nothing else, after
    :func:`~specy_road.model_names.normalise` (case, separators, Cursor's ``cursor-`` prefix). The profile's other
    names (``display_name``, ``aliases``, file name) count only when the effective model is that profile's model, so a
    ``harness_model`` that selects another model is never matched by the profile's identities. An entry with no
    effective model has nothing a harness could match: ``mismatch``."""
    if not reported:
        return "unreported"
    effective = resolve_effective_model(entry, profile)
    if effective is None:
        return "mismatch"
    own = profile if profile is not None and same_model(effective, None, None, profile) else None
    return "match" if same_model(reported, effective, None, own) else "mismatch"


def check_note(state: Check, reported: str | None, model: str,
               entry: dict[str, Any] | None = None, profile: Any = None) -> str:
    """The stderr line for ``state``; ``""`` on a match. Given the roster ``entry`` (and its pinned
    ``profile``) of a default-command launch, a mismatch also names the model passed to the
    harness and the field it came from
    (:func:`~specy_road.orchestration_config.harness_model_source`); a ``channels.cli`` launch
    keeps the short line."""
    if state == "mismatch":
        sent = ""
        if entry is not None and not (entry.get("channels") or {}).get("cli"):
            api_id = profile.api_id if profile is not None else None
            passed, field = harness_model_source(entry, api_id)
            sent = f" (passed to the harness: {passed!r}, from the {field})"
        return (f"warning: {MISMATCH_REASON}: the roster names {model!r}{sent}, the harness "
                f"reported {reported!r}; the record is filed with model_mismatch and does not "
                "count toward the gate")
    if state == "unreported":
        return f"warning: the harness reported no model; specy-road cannot confirm it ran {model!r}"
    return ""


def model_mismatch_problem(data: dict[str, Any]) -> str | None:
    """Why the gate does not count a record filed with ``model_mismatch``, else ``None``."""
    if data.get("model_mismatch") is True:
        return f"{MISMATCH_REASON} ({data.get('harness_model') or 'unknown'}, not {data.get('model')!r})"
    return None
