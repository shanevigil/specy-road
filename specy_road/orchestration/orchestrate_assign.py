"""Pick the coordinator, executor and reviewers for one leaf (:func:`assign_leaf`).

Moved out of :mod:`specy_road.orchestration.orchestrate_plan`, which re-exports these names
and documents the rules in the order they apply. ``spread_index`` (``orchestrate plan --spread``)
picks the executor round-robin among the capable, available entries by the leaf's position in the
plan instead of the cheapest; with no rostered coordinator the session that runs the plan
coordinates.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple

from specy_road.orchestration.model_profiles import Profile
from specy_road.orchestration_config import active_substitutions, harness_model, is_rostered_reviewer
from specy_road.orchestration_pinned import (
    GuidanceSource, bundled_flags, flags_of, guidance_source, pinned_config, pinned_profile_for_entry,
)
from specy_road.orchestration.roster_local import GUIDANCE_OPT_IN

DEFAULT_SENSITIVITY = "public"
ANY = "any"
MIN_EXECUTOR_SCORE = 3
#: Executor order by roster ``class`` and ``billing_route``; anything unlisted ranks in the middle.
CLASS_RANK = {"cheap": 0, "senior": 2}
FLAT_RATE_ROUTES = ("subscription", "oauth")


def node_sensitivity(node: dict[str, Any]) -> str:
    return str(node.get("sensitivity") or DEFAULT_SENSITIVITY)


def node_eligibility(node: dict[str, Any]) -> str:
    return str(node.get("executor_eligibility") or ANY)


def entry_may_process(entry: dict[str, Any]) -> list[str]:
    """``may_process`` as written; ``[public]`` only when the key is absent — an explicit ``[]`` denies all."""
    raw = entry.get("may_process")
    return [DEFAULT_SENSITIVITY] if raw is None else [str(x) for x in raw]


def may_handle(entry: dict[str, Any], sensitivity: str) -> bool:
    return sensitivity in entry_may_process(entry)


def _pause_boundary(entry: dict[str, Any]) -> str | None:
    return entry.get("paused_until") or entry.get("unavailable_until")


def _as_utc(now: datetime | date | None) -> datetime:
    if now is None:
        from specy_road.clock import utc_now

        return utc_now()
    if isinstance(now, date) and not isinstance(now, datetime):
        return datetime.combine(now, datetime.min.time(), tzinfo=timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _pause_active(entry: dict[str, Any], now: datetime | date | None = None) -> bool:
    """True while a date (inclusive through that day) or datetime pause has not passed."""
    raw = _pause_boundary(entry)
    if not raw:
        return False
    s = str(raw)
    current = _as_utc(now)
    if len(s) == 10:
        return s >= current.date().isoformat()
    try:
        until = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return current < until.astimezone(timezone.utc)


def is_available(entry: dict[str, Any], now: datetime | date | None = None) -> bool:
    """False when ``available: false`` or a pause is still in force."""
    if entry.get("available") is False:
        return False
    return not _pause_active(entry, now)


def unavailability_reason(entry: dict[str, Any], now: datetime | date | None = None) -> str | None:
    """Why :func:`is_available` is false, for delegate and prompt refusals."""
    if entry.get("available") is False:
        return "available: false"
    if _pause_active(entry, now):
        if entry.get("paused_until"):
            return f"paused until {entry['paused_until']}"
        if entry.get("unavailable_until"):
            return f"unavailable until {entry['unavailable_until']}"
    return None


def unavailable_prompt_error(model: str, entry: dict[str, Any]) -> str:
    return f"{model!r} is unavailable ({unavailability_reason(entry) or 'availability'})"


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
    # The worker stack, only with a roster to read.
    from specy_road.orchestration.workers.worker_models import command_model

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
    from specy_road.orchestration.workers.worker_models import command_model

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
    if repo_root is not None:
        return guidance_source(repo_root)
    roster = config.get("roster") or []
    return GuidanceSource(Path("."), {**flags_of([profile] if profile is not None else []), **bundled_flags()}, {},
                          frozenset(str(e.get("id")) for e in roster if e.get(GUIDANCE_OPT_IN) is True))


class _Hit(NamedTuple):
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


def _guidance_hit(config: dict[str, Any], entry: dict[str, Any], profile: Profile | None,
                  repo_root: Path | None) -> _Hit | None:
    """A :class:`_Hit` when signed reviews are on (in ``config`` or on the integration branch, whichever turns them
    on) and a model the entry launches, by its routed profile or that profile's committed copy, is flagged, or a
    model flag it passes cannot be read (``field``); or when the integration branch cannot be read while ``config``
    has them on (``error``). The opt-in is the committed roster's, never ``config``'s. ``None`` otherwise, and for a
    human entry that launches nothing (:func:`_is_person`).

    One bounded rule for the human exemption: it is decided only from a successful read of the integration branch.
    A read that fails refuses every entry, a person included, since whether a committed profile answers to its id
    is then unknown. A routed profile, or a committed one answering to the id (:func:`_by_id`), makes it a model
    entry, and that profile's models are its launch names."""
    src = _source(config, profile, repo_root)
    if not ((config.get("policy") or {}).get("signed_reviews") or src.signed):
        return None
    found = _by_id(entry, src)   # src.profiles is empty when the read failed
    copies = (profile, src.committed(profile), found)
    names = _launch_models(entry, *copies)
    if src.error:
        return _Hit(f"model {names[0]}", None, src.error, False) if names else None
    if _is_person(entry, profile or found):
        return None
    opted = str(entry.get("id")) in src.opt_ins
    if hit := _flagged(names, src.flags):
        return _Hit(f"model {hit[0]}", hit[1], None, opted)
    if bad := _unreadable_field(entry, *copies):
        return _Hit(f"model unreadable in {bad}", None, None, opted, bad)
    return None


def guidance_bypass_refusal(config: dict[str, Any], entry: dict[str, Any], profile: Profile | None,
                            repo_root: Path | None = None) -> str | None:
    """Why ``entry`` may not take the executor or reviewer role (``rca`` is a reviewer's; never the coordinator's):
    signed reviews are on, a model it launches has a profile recording guidance bypass or passes a model flag that
    cannot be read, and its committed roster entry does not set :data:`GUIDANCE_OPT_IN`. ``None`` otherwise, and for
    a human entry that launches nothing. ``repo_root``: read the flags, opt-ins and policy from its integration
    branch (every toolkit caller passes it); without it, the bundled flags and ``profile``'s own decide, with
    ``config`` as the committed roster (M21.44)."""
    hit = _guidance_hit(config, entry, profile, repo_root)
    if hit is None or hit.opted_in:
        return None
    head = f"{entry.get('id')} ({hit.label})"
    if hit.error:
        return (f"{head} cannot be checked for recorded guidance bypass while policy.signed_reviews is on: "
                f"{hit.error}; nothing is launched or counted until the integration branch's model profiles can be "
                "read")
    if hit.field:
        return (f"{head} is excluded from executor and reviewer roles while policy.signed_reviews is on: its "
                f"{hit.field} passes a model flag specy-road cannot read (one simple command with one literal "
                "--model / -m value is readable), so the model it launches cannot be checked for recorded guidance "
                f"bypass. Pass the model as one literal --model <id>, or set {GUIDANCE_OPT_IN}: true on its "
                "committed roster entry to use it at your own risk.")
    record = hit.record   # set on every hit that has neither error nor field (_flagged's dict)
    return (f"{head} is excluded from executor and reviewer roles while policy.signed_reviews is on: its profile "
            f"records guidance bypass observed ({record.get('date')}, {record.get('harness')}: "
            f"{str(record.get('evidence') or '').strip()}). Set {GUIDANCE_OPT_IN}: true on its roster entry to use "
            "it at your own risk.")


def guidance_problem(repo_root: Path, config: dict[str, Any], entry: dict[str, Any]) -> str | None:
    """:func:`guidance_bypass_refusal` for a roster entry, its profile read from the integration branch (M21.44): the
    gate, ``handoff status`` and its next step. The profile is resolved only while ``signed_reviews`` is on."""
    if not entry or not config["policy"].get("signed_reviews"):
        return None
    return guidance_bypass_refusal(config, entry, pinned_profile_for_entry(repo_root, entry), repo_root)


def guidance_bypass_warning(config: dict[str, Any], entry: dict[str, Any], profile: Profile | None,
                            repo_root: Path | None = None) -> str | None:
    """The line an executor or reviewer launch prints, once, for an opted-in flagged entry; else ``None``."""
    hit = _guidance_hit(config, entry, profile, repo_root)
    if hit is None or hit.error or not hit.opted_in:
        return None
    head = f"warning: {entry.get('id')} ({hit.label}) opted in at its own risk"
    if hit.field:
        return f"{head}: its {hit.field} passes a model flag specy-road cannot read"
    record = hit.record
    return f"{head}: its profile records guidance bypass observed ({record.get('date')}, {record.get('harness')})"


def guidance_bypass_lines(repo_root: Path) -> list[str]:
    """``validate`` / ``doctor``: one warning per executor or reviewer entry of the pinned roster that a model it
    launches is flagged for (or whose model flag cannot be read), while signed reviews are on. An unreadable roster is
    left to the other checks."""
    config, err = pinned_config(repo_root)
    if err:
        return []
    out = []
    for entry in config.get("roster") or []:
        if not {"executor", "reviewer"} & set(entry.get("roles") or []):
            continue
        hit = _guidance_hit(config, entry, pinned_profile_for_entry(repo_root, entry), repo_root)
        if hit is None or hit.error:
            continue
        head = f"warning: {entry.get('id')} ({hit.label})"
        out.append(f"{head} opted in at its own risk" if hit.opted_in else
                   f"{head} is excluded: set {GUIDANCE_OPT_IN}: true on its roster entry to use it at your own risk")
    return out


@dataclass
class Candidate:
    entry: dict[str, Any]
    profile: Profile | None
    local: bool = False   # added by this clone's roster_add (roster_local), not committed
    guidance_refusal: str | None = None   # guidance_bypass_refusal: kept out of the executor and reviewer pools
    guidance_warning: str | None = None   # guidance_bypass_warning: an opted-in flagged entry, noted when picked

    @property
    def id(self) -> str:
        return str(self.entry.get("id"))

    @property
    def family(self) -> str:
        return str(self.entry.get("family"))

    def score(self, role: str) -> int:
        return (self.profile.role_score(role) or 0) if self.profile and self.profile.ok else 0

    @property
    def cost(self) -> float | None:
        """List price per million tokens, input plus output; ``None`` when unknown."""
        if not self.profile or not self.profile.ok:
            return None
        c = self.profile.data.get("cost_usd_per_mtok") or {}
        try:
            return float(c.get("input")) + float(c.get("output"))
        except (TypeError, ValueError):
            return None

    @property
    def class_rank(self) -> int:
        return CLASS_RANK.get(str(self.entry.get("class") or ""), 1)

    @property
    def billing_rank(self) -> int:
        """0 for a flat-rate route (subscription, OAuth), 1 when unset, 2 for any other (metered)."""
        route = str(self.entry.get("billing_route") or "").lower()
        if not route:
            return 1
        return 0 if any(t in route for t in FLAT_RATE_ROUTES) else 2

    def executor_key(self) -> tuple[int, float, int, int]:
        return (self.class_rank, self.cost if self.cost is not None else float("inf"),
                self.billing_rank, -self.score("executor"))

    def describe(self, role: str) -> str:
        cost = f"${self.cost:g}/MTok" if self.cost is not None else "cost unknown"
        return f"{self.id} ({self.family}; {role} score {self.score(role) or '?'}, {cost})" + (
            " [local]" if self.local else "")


@dataclass
class Assignment:
    node_id: str
    sensitivity: str
    eligibility: str
    coordinator: str | None = None
    coordinator_is_session: bool = False   # no rostered coordinator: the session running the plan coordinates
    executor: str | None = None
    reviewers: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    strong_review: list[dict[str, Any]] = field(default_factory=list)   # item, require_one_of, can_satisfy

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {"node_id": self.node_id, "sensitivity": self.sensitivity, "eligibility": self.eligibility,
                "coordinator": self.coordinator, "coordinator_is_session": self.coordinator_is_session,
                "executor": self.executor, "reviewers": self.reviewers,
                "notes": self.notes, "problems": self.problems, "strong_review": self.strong_review}


def _usable(c: Candidate, sensitivity: str, today: date | None) -> bool:
    return is_available(c.entry, today) and may_handle(c.entry, sensitivity)


def _valid(pool: list[Candidate], a: Assignment) -> list[Candidate]:
    """The pool without invalid profiles, each reported once: `prompt` would refuse them."""
    bad = [c for c in pool if c.profile is not None and not c.profile.ok]
    for c in bad:
        errs = c.profile.errors
        why = f"{c.id}: {errs[0]}" if len(errs) == 1 and errs[0].startswith("invalid profile:") else \
            f"{c.id}: its profile is invalid ({'; '.join(errs)}); fix it or drop the entry"
        if why not in a.problems:
            a.problems.append(why)
    return [c for c in pool if c not in bad]


def _guidance_pool(pool: list[Candidate], a: Assignment) -> list[Candidate]:
    """The pool without entries :func:`guidance_bypass_refusal` excludes, each reason noted once."""
    for c in pool:
        if c.guidance_refusal and f"skipped: {c.guidance_refusal}" not in a.notes:
            a.notes.append(f"skipped: {c.guidance_refusal}")
    return [c for c in pool if not c.guidance_refusal]


def _guidance_note(c: Candidate) -> str:
    return f"; {c.guidance_warning.removeprefix('warning: ')}" if c.guidance_warning else ""


def _pick_executor(cands: list[Candidate], a: Assignment, today: date | None, drift: str | None = None,
                   spread_index: int | None = None) -> None:
    pool = _guidance_pool([c for c in cands if "executor" in (c.entry.get("roles") or [])
                           and _usable(c, a.sensitivity, today)], a)
    if a.eligibility != ANY:
        pool = [c for c in pool if str(c.entry.get("class") or "") == a.eligibility]
    valid = _valid(pool, a)
    capable = [c for c in valid if c.profile is None or c.score("executor") >= MIN_EXECUTOR_SCORE]
    capable.sort(key=Candidate.executor_key)
    if not capable and len(valid) < len(pool):   # the invalid-profile problem is the cause; a hint would mislead
        return
    if not capable and drift:   # the may_process hint would send the adopter to a file routing does not read
        a.problems.append(f"no eligible executor: {drift}")
        return
    if not capable:
        need = f"may_process containing {a.sensitivity!r}"
        if a.eligibility != ANY:
            need += f" and class {a.eligibility!r}"
        a.problems.append(f"no eligible executor: needs a rostered executor with {need}")
        return
    pick = capable[0] if spread_index is None else capable[spread_index % len(capable)]
    a.executor = pick.id
    tags = [f"{k} {pick.entry[k]}" for k in ("class", "billing_route") if pick.entry.get(k)]
    how = "cheapest capable" if spread_index is None else f"round-robin (--spread) over {len(capable)} capable"
    a.notes.append(f"executor: {how} — " + pick.describe("executor") + (f" [{', '.join(tags)}]" if tags else "")
                   + _guidance_note(pick))


def _pick_reviewers(cands: list[Candidate], a: Assignment, config: dict[str, Any], today: date | None) -> None:
    policy = config["policy"]
    required = int(policy["reviewers_required"])
    distinct = bool(policy["reviewers_distinct_families"])
    substitutes = {s.get("use") for s in active_substitutions(config, a.node_id, today)}
    pool = _valid(_guidance_pool([c for c in cands
                                  if (is_rostered_reviewer(config, c.id) or c.id in substitutes)
                                  and _usable(c, a.sensitivity, today) and c.id != a.executor], a), a)
    pool.sort(key=lambda c: (-c.score("reviewer"), c.cost if c.cost is not None else float("inf")))
    _pick_strong(pool, a, substitutes)
    seen = {c.family for c in pool if c.id in a.reviewers}

    def count() -> int:   # distinct families when the policy asks for them; strong picks may share one
        return len(seen) if distinct else len(a.reviewers)

    for c in pool:
        if count() >= required:
            break
        if c.id in a.reviewers or distinct and c.family in seen:
            continue
        a.reviewers.append(c.id)
        seen.add(c.family)
        a.notes.append("reviewer: " + c.describe("reviewer") + (" [substitute]" if c.id in substitutes else "")
                       + _guidance_note(c))
    if count() < required:
        unit = "distinct-family reviewers" if distinct else "reviewers"
        a.problems.append(f"need {required} {unit} that may process {a.sensitivity!r} "
                          f"(other than the executor), found {count()}")


def _pick_strong(pool: list[Candidate], a: Assignment, substitutes: set[Any]) -> None:
    """Record who can satisfy each of ``a.strong_review`` and pick the best-ranked one first: the gate needs one
    passing review per item whatever the families, so an item already met by an earlier pick adds no one."""
    for s in a.strong_review:
        s["can_satisfy"] = [c.id for c in pool if c.id in s["require_one_of"]]
        if not s["can_satisfy"]:
            a.problems.append(f"{s['item']}: none of {', '.join(s['require_one_of'])} can review this leaf "
                              f"(a rostered reviewer or active substitute, available, that may process "
                              f"{a.sensitivity!r}, other than the executor)")
        elif not set(s["can_satisfy"]) & set(a.reviewers):
            c = next(c for c in pool if c.id == s["can_satisfy"][0])
            a.reviewers.append(c.id)
            a.notes.append("reviewer: " + c.describe("reviewer") + (" [substitute]" if c.id in substitutes else "")
                           + f" [strong review: {s['item']}]" + _guidance_note(c))


def _pick_coordinator(cands: list[Candidate], a: Assignment, today: date | None) -> None:
    pool = _valid([c for c in cands if "coordinator" in (c.entry.get("roles") or [])
                   and _usable(c, a.sensitivity, today)], a)
    pool.sort(key=lambda c: -c.score("coordinator"))
    if pool:
        a.coordinator = pool[0].id
    elif not any("coordinator" in (c.entry.get("roles") or []) for c in cands):
        a.coordinator_is_session = True
        a.notes.append("coordinator: this session (no roster entry has the coordinator role; to roster a "
                       "model coordinator see docs/orchestration-workers.md)")
    else:
        a.problems.append(f"no eligible coordinator: needs a rostered coordinator with may_process "
                          f"containing {a.sensitivity!r}")


def assign_leaf(node: dict[str, Any], cands: list[Candidate], config: dict[str, Any],
                today: date | None = None, drift: str | None = None, prefix: str = "",
                spread_index: int | None = None, flagged: set[str] | None = None) -> Assignment:
    """``prefix``: :func:`project_prefix`, so a strong-review zone written from either root meets the leaf's.
    ``spread_index``: the leaf's position in the plan, for ``--spread``; ``None`` picks the cheapest executor.
    ``flagged``: the areas ``policy.quality_routing`` routes a strong reviewer to (:mod:`specy_road.review_tally`)."""
    # The review stack, imported only by a plan: validate reaches this module for its roster
    # warnings.
    from specy_road.review_gate import applicable_items, item_label
    from specy_road.review_tally import quality_review

    a = Assignment(node["id"], node_sensitivity(node), node_eligibility(node))
    a.strong_review = [{"item": item_label(i, item), "require_one_of": list(item["require_one_of"])}
                       for i, item in applicable_items(config["policy"], node.get("touch_zones"), prefix)]
    items, notes = quality_review(config["policy"], node.get("touch_zones"), flagged or set(), prefix)
    a.strong_review += items
    a.notes += notes
    _pick_executor(cands, a, today, drift, spread_index)
    _pick_reviewers(cands, a, config, today)
    _pick_coordinator(cands, a, today)
    return a


