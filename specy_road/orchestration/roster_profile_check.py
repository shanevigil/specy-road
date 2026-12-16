"""Check working-tree profile paths and match declared launch models against pinned guidance records.

A ``profile:`` is a repo-relative path, ``model-profiles/<family-dir>/<file>.md``. A value in
another form (``anthropic/claude-opus-5-5``, a bare id, a missing file) used to pass ``validate``
and surface later in ``orchestrate plan`` as "not committed on the integration branch" plus a
``may_process`` hint, neither of which named the problem. :func:`profile_value_problem` names it
with the accepted form, and the concrete path when the value's last part names a known profile.

Validation, planning and launches share the command parser and model matching here so checking a
roster does not require importing the planner or worker runtime.
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, NamedTuple

from specy_road.orchestration.model_profiles import (
    PROFILES_REL,
    Profile,
    bundled_profiles_root,
    list_profiles,
    load_profile,
    near_miss_profile,
    roster_profile_gaps,
)
from specy_road.orchestration_config import harness_model, load_orchestration_config
from specy_road.orchestration.roster_local import GUIDANCE_OPT_IN

if TYPE_CHECKING:
    from specy_road.orchestration_pinned import GuidanceSource

OPT_IN_REMEDY = (f"Commit {GUIDANCE_OPT_IN}: true on this entry in the integration branch's "
                 "roadmap/orchestration.yaml and push when routing reads the remote ref.")

GENERIC_FORM = f"{PROFILES_REL.as_posix()}/<family-dir>/<profile-id>.md"


def accepted_form(repo_root: Path, value: str) -> str:
    """``model-profiles/<dir>/<id>.md`` for the profile the value's last part names, else the generic form."""
    stem = PurePosixPath(str(value).replace("\\", "/")).name.removesuffix(".md")
    for root in (repo_root, bundled_profiles_root()):
        near = near_miss_profile(stem, list_profiles(root)) if stem else None
        if near is not None:
            return near.path.relative_to(root).as_posix()
    return GENERIC_FORM


def profile_value_form_problem(repo_root: Path, value: Any) -> str | None:
    """``invalid profile: <value>, accepted form <form>`` unless ``value`` is a repo-relative
    ``model-profiles/…/*.md`` path using forward slashes (the file need not exist in the working tree)."""
    raw = str(value)
    if "\\" in raw:
        return f"invalid profile: {value}, accepted form {accepted_form(repo_root, raw)}"
    rel = PurePosixPath(raw)
    if (not rel.is_absolute() and ".." not in rel.parts and rel.parts[:1] == (PROFILES_REL.as_posix(),)
            and rel.suffix == ".md"):
        return None
    return f"invalid profile: {value}, accepted form {accepted_form(repo_root, raw)}"


def profile_value_problem(repo_root: Path, value: Any) -> str | None:
    """``invalid profile: <value>, accepted form <form>`` unless ``value`` is a ``.md`` file under
    ``model-profiles/`` in the working tree."""
    why = profile_value_form_problem(repo_root, value)
    if why:
        return why
    rel = PurePosixPath(str(value))
    if not (repo_root / rel).is_file():
        return f"invalid profile: {value}, accepted form {accepted_form(repo_root, str(value))}"
    return None


def roster_profile_problems(repo_root: Path) -> list[str]:
    """One message per working-tree roster entry whose ``profile:`` does not resolve, or resolves to
    a profile that does not load."""
    config, err = load_orchestration_config(repo_root)
    if err or not config:
        return []
    out = []
    for entry in config.get("roster") or []:
        value = entry.get("profile")
        if not value:
            continue
        where = f"roster entry {entry.get('id')!r} in roadmap/orchestration.yaml"
        why = profile_value_problem(repo_root, value)
        if why:
            out.append(f"{where}: {why}")
            continue
        prof = load_profile(repo_root / str(value))
        if not prof.ok:
            out.append(f"{where}: profile {value} does not load: {'; '.join(prof.errors)}")
    return out


def report_roster_profiles(repo_root: Path) -> None:
    """``validate``'s roster-profile output: unmatched ids (a stdout notice when nothing can launch the
    entry, which ``--strict`` does not count), unresolved ``profile:`` values (warnings), and
    each executor or reviewer entry whose model records guidance bypass (M21.44)."""
    for launchable, msg in roster_profile_gaps(repo_root):
        print(f"{'warning' if launchable else 'notice'}: {msg}", file=sys.stderr if launchable else sys.stdout)
    for line in [f"warning: {msg}" for msg in roster_profile_problems(repo_root)] + guidance_bypass_lines(repo_root):
        print(line, file=sys.stderr)


_WORD = re.compile(r'''(?:[^\s"']+|"[^"]*"|'[^']*')+''')   # a shell word: bare runs and whole quoted spans
#: Spans ``sh`` reads literally: single-quoted, double-quoted without a substitution inside, a backslash escape.
_LITERAL = re.compile(r"""'[^']*'|"(?:[^"\\`$]|\\.|\$(?!\())*"|\\.""", re.S)
_REDIRECT_AMP = re.compile(r"[<>]&|&>")   # 2>&1, <&3, &>file: redirections, not a list or a background job
#: Outside those spans: a list, pipeline, background job, subshell, newline or command substitution.
_CONTROL = re.compile(r"[;&|()`\n]|\$\(")
#: A shell word the shell passes on unchanged: model-id characters, bare, single-quoted or in plain double quotes.
_LITERAL_WORD = re.compile(r"""(?:[\w.:/@+=,-]+|'[^']*'|"[\w.:/@+=,-]*")+""")


def command_model(command: str) -> str | None:
    """The ``--model`` / ``-m`` a shell command passes when it is one simple command (redirections allowed) and the
    value's shell word is literal, else ``None``: in ``printf --model x; agent -p {prompt}`` the flag never reaches
    the harness, and ``--model "$MODEL"`` passes whatever the shell expands, so the model is unknown."""
    if _CONTROL.search(_REDIRECT_AMP.sub(" ", _LITERAL.sub(" ", command))) or _WORD.sub("", command).strip():
        return None   # a list or pipeline, or an unbalanced quote
    raw = _WORD.findall(command)   # shell words, quotes kept
    try:
        words = [shlex.split(w)[0] for w in raw]
    except ValueError:   # a trailing backslash: the last word cannot be read
        return None
    for i, word in enumerate(words):
        if word.startswith("--model="):
            model, literal = word.split("=", 1)[1], raw[i]
        elif word in ("--model", "-m") and i + 1 < len(words):
            model, literal = words[i + 1], raw[i + 1]
        else:
            continue
        return model if model and _LITERAL_WORD.fullmatch(literal) else None
    return None


#: Roster keys that make an entry launch a model; a ``family: human`` entry without any of them (and with no profile
#: found for it) is a person and keeps its exemption. ``channels.paste`` / ``subagent`` and ``preflight`` launch none.
LAUNCH_KEYS = ("harness", "harness_model", "harness_bin", "profile")
LAUNCH_CHANNELS = ("cli", "cli_resume")


def _channels(entry: dict[str, Any]) -> dict[str, Any]:
    return entry.get("channels") if isinstance(entry.get("channels"), dict) else {}


def _copies(entry: dict[str, Any], profiles: tuple[Profile | None, ...]) -> list[Profile]:
    return [p.for_id(entry.get("id")) or p for p in profiles if p is not None]


def _launch_models(entry: dict[str, Any], *profiles: Profile | None) -> list[str]:
    """Every model the entry can launch, for each copy of its profile given: the profile's ``api_id`` (or the alias the
    entry's id matches), the id a default command passes (:func:`harness_model`: ``harness_model``, else that
    ``api_id``, else the roster id), and the literal ``--model`` / ``-m`` of ``channels.cli`` / ``cli_resume`` and of
    each copy's ``access.cli`` (read, never run; ``worker delegate`` and ``prompt --channel cli`` run it)."""
    channels = _channels(entry)
    names = [command_model(str(channels[k])) or "" for k in LAUNCH_CHANNELS if channels.get(k)]
    copies = _copies(entry, profiles)
    for prof in copies:
        names += [prof.api_id, str(prof.data.get("api_id") or ""), command_model(prof.cli() or "") or ""]
    names += [harness_model(entry, prof.api_id) or "" for prof in copies] or [harness_model(entry) or ""]
    return [n for n in dict.fromkeys(names) if n]


def _model_unreadable(command: str) -> bool:
    """True when ``command`` passes a model flag :func:`command_model` cannot read: split as
    ``role_prompt_cli.bypass_problem`` splits (backslash-newlines removed, POSIX ``shlex`` with ``punctuation_chars``
    and no comment character; a command that cannot be split is unreadable), it has a ``--model``, ``--model=…``,
    ``-m`` or ``-m<value>`` word and no literal model is read, or it has more than one such word."""
    lexer = shlex.shlex(command.replace("\\\n", ""), posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        words = list(lexer)
    except ValueError:
        return True
    flags = [w for w in words if w in ("--model", "-m") or w.startswith("--model=")
             or w.startswith("-m") and not w.startswith("--")]
    return bool(flags) and (len(flags) > 1 or command_model(command) is None)


def _unreadable_field(entry: dict[str, Any], *profiles: Profile | None) -> str | None:
    """The first of ``channels.cli``, ``channels.cli_resume`` and each profile copy's ``access.cli`` whose model flag
    cannot be read (:func:`_model_unreadable`), else ``None``."""
    channels = _channels(entry)
    fields = [(f"channels.{k}", str(channels[k])) for k in LAUNCH_CHANNELS if channels.get(k)]
    fields += [("access.cli", p.cli()) for p in _copies(entry, profiles) if p.cli()]
    return next((name for name, cmd in fields if _model_unreadable(cmd)), None)


def _is_person(entry: dict[str, Any], profile: Profile | None) -> bool:
    """A ``family: human`` entry that launches nothing: no :data:`LAUNCH_KEYS`, no launch channel, no profile."""
    return (entry.get("family") == "human" and profile is None and not any(entry.get(k) for k in LAUNCH_KEYS)
            and not any(_channels(entry).get(k) for k in LAUNCH_CHANNELS))


def _by_id(entry: dict[str, Any], src: GuidanceSource) -> Profile | None:
    """The committed profile in ``src`` that answers to the entry's id: whether a human entry has a profile is read
    from the same listing as the flags, never from a routing lookup that returns no profile when git fails."""
    return next((p for p in src.profiles.values() if p.for_id(entry.get("id"))), None)


def _source(config: dict[str, Any], profile: Profile | None, repo_root: Path | None) -> GuidanceSource:
    """:func:`guidance_source` of ``repo_root``; without one (no integration branch to read), the bundled flags and
    ``profile``'s own, with ``config`` taken as the committed roster."""
    from specy_road.orchestration_pinned import GuidanceSource, bundled_flags, flags_of, guidance_source

    if repo_root is not None:
        return guidance_source(repo_root)
    roster = config.get("roster") or []
    return GuidanceSource(Path("."), {**flags_of([profile] if profile is not None else []), **bundled_flags()}, {},
                          frozenset(str(e.get("id")) for e in roster if e.get(GUIDANCE_OPT_IN) is True))


class GuidanceHit(NamedTuple):
    """``label``: ``model <name>`` or ``model unreadable in <field>``; ``record``: the flag's, when flagged."""
    label: str
    record: dict[str, Any] | None
    error: str | None
    opted_in: bool
    field: str | None = None


def _flagged(names: list[str], flags: dict[str, dict[str, Any]]) -> tuple[str, dict[str, Any]] | None:
    """The first name with a flag, exactly or after
    :func:`~specy_road.orchestration.model_names.same_model` (case, separators, Cursor's
    ``cursor-`` prefix), and the matched key's record."""
    from specy_road.orchestration.model_names import same_model

    for n in names:
        key = n if n in flags else next((k for k in flags if same_model(n, k)), None)
        if key is not None:
            return n, flags[key]
    return None


def guidance_hit(config: dict[str, Any], entry: dict[str, Any], profile: Profile | None,
                  repo_root: Path | None) -> GuidanceHit | None:
    """Match recorded observations for every policy. Signing also requires readable model arguments
    and a successful source read, including for a possible human entry. A routed or committed
    profile makes a human-family entry a model entry. On an unsigned read error, the source
    retains bundled observations and no entry has a verified opt-in."""
    src = _source(config, profile, repo_root)
    signed = (config.get("policy") or {}).get("signed_reviews") or src.signed
    found = _by_id(entry, src)   # src.profiles is empty when the read failed
    copies = (profile, src.committed(profile), found)
    names = _launch_models(entry, *copies)
    if src.error and signed:
        return GuidanceHit(f"model {names[0]}", None, src.error, False) if names else None
    if not src.error and _is_person(entry, profile or found):
        return None
    opted = str(entry.get("id")) in src.opt_ins
    if hit := _flagged(names, src.flags):
        return GuidanceHit(f"model {hit[0]}", hit[1], src.error, opted)
    if signed and (bad := _unreadable_field(entry, *copies)):
        return GuidanceHit(f"model unreadable in {bad}", None, None, opted, bad)
    return None


def guidance_bypass_lines(repo_root: Path) -> list[str]:
    """``validate`` / ``doctor``: one warning per executor or reviewer entry of the pinned roster that a model it
    launches is flagged for (or whose model flag cannot be read while signed reviews are on). An unreadable roster is
    left to the other checks."""
    from specy_road.orchestration_pinned import pinned_config, pinned_profile_for_entry

    config, err = pinned_config(repo_root)
    if err:
        return []
    out = []
    for entry in config.get("roster") or []:
        if not {"executor", "reviewer"} & set(entry.get("roles") or []):
            continue
        hit = guidance_hit(config, entry, pinned_profile_for_entry(repo_root, entry), repo_root)
        if hit is None or hit.error:
            continue
        head = f"warning: {entry.get('id')} ({hit.label})"
        out.append(f"{head} opted in at its own risk" if hit.opted_in else
                   f"{head} is excluded: {OPT_IN_REMEDY}")
    return out
