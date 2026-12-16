"""The roster and profiles as the integration branch has them: what prompts, plans and workers must route by.

The review gate reads ``roadmap/orchestration.yaml`` from the integration
branch (``review_policy_pin.policy_source``), never from the working tree an agent
can edit without a trace. Routing has to read the same file: a working-tree
roster could widen ``may_process`` on an outside model, add a ``channels.cli``
or ``preflight`` command, or name a reviewer the gate will later refuse.

The same goes for a model profile: its ``access.cli`` is executed by
``prompt --channel cli`` and ``worker delegate``, so
:func:`pinned_profile_for_entry` reads it from the same ref and refuses a
working-tree copy that differs from it. Outside git the working tree is all
there is. :func:`roster_source` names the ref, and says when the working-tree
or local integration branch's roster is not what routing reads, or when there is none.
"""

from __future__ import annotations

import copy
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from specy_road.git_subprocess import git_stdout, git_text
from specy_road.orchestration.model_profiles import (
    GUIDANCE_BYPASS_KEY,
    PROFILES_REL,
    Profile,
    bundled_profiles_root,
    list_profiles,
    match_entry,
    parse_profile,
    profiles_dir,
    profile_for_entry,
    profile_rel_problem,
)
from specy_road.orchestration_config import (
    DEFAULT_CONFIG,
    ORCHESTRATION_REL,
    effective_config,
    load_orchestration_config,
    orchestration_yaml_path,
    parse_orchestration_text,
)
from specy_road.review_policy_pin import integration_name, policy_source
from specy_road.review_target import full_sha
from specy_road.orchestration.roster_local import GUIDANCE_OPT_IN, merge_local_roster
from specy_road.orchestration.roster_profile_check import (
    profile_value_form_problem, profile_value_problem,
)


#: ``roster_ref`` of a plan built with ``worktree=True``: a dry run nothing may launch from.
WORKTREE_REF = "worktree"


def pinned_config(repo_root: Path, *, worktree: bool = False) -> tuple[dict[str, Any], str | None]:
    """``(config, error)`` from the integration branch; an unreadable branch is an error, not a fallback.

    This clone's ``roster_add`` entries (:mod:`specy_road.roster_local`) follow the pinned ones.
    ``worktree=True`` reads the working tree's file instead; only ``orchestrate plan --roster-from-worktree``
    passes it, and every delegation entry point keeps the pinned roster."""
    if worktree:
        config, err = effective_config(repo_root)
    else:
        ref, err = policy_source(repo_root)
        if err:
            return {}, err
        config, err = effective_config(repo_root, ref)
    if err:
        return config, err
    local_err = merge_local_roster(repo_root, config,
                                   lambda e: pinned_profile_for_entry(repo_root, e, worktree=worktree))
    return (copy.deepcopy(DEFAULT_CONFIG), local_err) if local_err else (config, None)


def roster_diff(repo_root: Path) -> tuple[dict[str, Any] | None, str | None]:
    """The working tree's roster against the pinned one, by entry id: ``{added, removed, changed}`` with
    ``changed`` mapping an id to its differing fields; ``None`` when they agree (or outside git).

    The two files are compared as written, before this clone's availability overlay, which would
    otherwise apply the same values to both and hide an edited field."""
    ref, err = policy_source(repo_root)
    if err or ref is None:
        return None, err
    pinned, err = _file_roster(repo_root, ref)
    mine, mine_err = _file_roster(repo_root) if not err else ([], None)
    if err or mine_err:
        return None, err or f"working tree: {mine_err}"
    old = {str(e.get("id")): e for e in pinned}
    new = {str(e.get("id")): e for e in mine}
    changed = {i: sorted(k for k in {*old[i], *new[i]} if old[i].get(k) != new[i].get(k))
               for i in old.keys() & new.keys() if old[i] != new[i]}
    diff = {"added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys()),
            "changed": dict(sorted(changed.items()))}
    return (diff if any(diff.values()) else None), None


def _file_roster(repo_root: Path, ref: str | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """The validated file's roster at ``ref`` (working tree when ``None``), with no overlay applied;
    an absent file is the default roster, as :func:`effective_config` has it."""
    data, err = load_orchestration_config(repo_root, ref)
    if err:
        return [], err
    return (DEFAULT_CONFIG if data is None else data).get("roster") or [], None


class RosterReport(NamedTuple):
    ref: str | None             # where routing reads the roster: <remote>/<branch> or <branch>; None outside git
    drift: str | None           # a roster the adopter can see that routing does not read, and the remedy
    none_anywhere: bool = False  # no roster at the ref, on the local branch or in the working tree
    on_ref: bool = False        # the ref has a roster, so routing does not use the default one


def roster_source(repo_root: Path) -> tuple[str | None, str | None]:
    """``(ref, drift)`` from :func:`roster_report`."""
    report = roster_report(repo_root)
    return report.ref, report.drift


def roster_report(repo_root: Path) -> RosterReport:
    """Where :func:`pinned_config` reads the roster from, and a sentence when routing ignores a roster
    (or a deletion) the adopter can see.

    Three copies are compared: the working tree's ``roadmap/orchestration.yaml``, the local
    integration branch's when it has unpushed commits, and the ref's. A working tree that differs from
    both (edited, added or deleted) says commit to the integration branch (and push); a roster added,
    deleted or changed on the unpushed local branch says push, whatever the working tree holds. With
    no roster anywhere the sentence says so and points at the docs, since the default roster has no
    executor; ``validate`` reports that case as a notice rather than a warning."""
    full, err = policy_source(repo_root)
    if err or full is None:
        return RosterReport(None, None)
    ref = full.removeprefix("refs/remotes/").removeprefix("refs/heads/")
    local, rel = orchestration_yaml_path(repo_root), ORCHESTRATION_REL.as_posix()
    try:
        mine = local.read_text(encoding="utf-8") if local.is_file() else None
    except OSError:
        mine = None
    committed = _blob(repo_root, full, rel)
    remote, ib = _integration(repo_root, full, ref)
    # The local integration branch counts only when it is ahead of the ref: a stale one is not news.
    branch = _blob(repo_root, f"refs/heads/{ib}", rel) if remote and _unpushed(repo_root, full, ib) else committed
    where = f"{ref}, where the roster is read from"
    on_ref = committed is not None
    if mine != committed and mine != branch:   # neither copy: an uncommitted edit, addition or deletion
        fix = f"committed to {ib} and pushed to {remote}" if remote else f"committed to {ib}"
        if mine is None:
            return RosterReport(ref, f"{rel} is deleted in the working tree but still on {where}; routing "
                                     f"uses the copy there until the deletion is {fix}", on_ref=on_ref)
        if committed is None:
            return RosterReport(ref, f"{rel} is not on {where}, so routing uses the default roster "
                                     f"(no models) until it is {fix}")
        return RosterReport(ref, f"{rel} in the working tree differs from {where}; routing uses the copy "
                                 f"there until the change is {fix}", on_ref=on_ref)
    push = f"until {ib} is pushed to {remote}"
    if branch != committed and committed is None:
        return RosterReport(ref, f"{rel} is committed on the local {ib} but not on {where}, so routing "
                                 f"uses the default roster (no models) {push}")
    if branch != committed and branch is None:
        return RosterReport(ref, f"{rel} is deleted on the local {ib} but still on {where}; routing uses "
                                 f"the copy there {push}", on_ref=on_ref)
    if branch != committed:
        return RosterReport(ref, f"{rel} on the local {ib} differs from {where}; routing uses the copy "
                                 f"there {push}", on_ref=on_ref)
    if mine is None and committed is None:
        return RosterReport(ref, f"no {rel} on {where}, nor in the working tree, so routing uses the default "
                                 "roster (one coordinator, no agent executor or reviewer); see docs/orchestration.md to write and "
                                 "commit one", none_anywhere=True)
    return RosterReport(ref, None, on_ref=on_ref)


def _unpushed(repo_root: Path, full: str, ib: str) -> bool:
    """The local ``ib`` has commits the remote-tracking ref lacks (a merely stale one is not news)."""
    return (git_text(["rev-list", "--count", f"{full}..refs/heads/{ib}"], repo_root) or "0").strip() != "0"


def _integration(repo_root: Path, full: str, ref: str) -> tuple[str | None, str]:
    """``(remote, branch)`` behind the roster ref; ``remote`` is ``None`` when it is a local branch."""
    if not full.startswith("refs/remotes/"):
        return None, ref
    named, _err = integration_name(repo_root, (git_text(["remote"], repo_root) or "").split())
    if named is None:   # policy_source just resolved it; split the ref as a fallback
        remote, _, ib = ref.partition("/")
        return remote, ib
    return named[0], named[1]


def _full_sha_text(sha: str) -> bool:
    """Whether ``sha`` is a full commit id. A ref name is not: it moves, so a read under it is not cached."""
    return len(sha) == 40 and all(c in "0123456789abcdef" for c in sha)


def _read_blob(repo_root: Path, sha: str, rel: str) -> str | None:
    """The committed text, or ``None`` when absent; a symlink in the tree counts as absent."""
    mode = git_text(["ls-tree", sha, "--", rel], repo_root) or ""
    if not mode or mode.startswith("120000"):
        return None
    return git_stdout(["show", f"{sha}:./{rel}"], repo_root)   # ./ = project-root relative (nested layout)


@cache
def _cached_blob(root: str, sha: str, rel: str) -> str | None:
    """``_read_blob`` for one process, keyed by resolved root, full commit sha and path."""
    return _read_blob(Path(root), sha, rel)


def _blob(repo_root: Path, sha: str, rel: str) -> str | None:
    """The committed text. A full commit sha is read once per process; a ref name is read every time."""
    if _full_sha_text(sha):
        return _cached_blob(str(Path(repo_root).resolve()), sha, rel)
    return _read_blob(repo_root, sha, rel)


def _pinned_at(repo_root: Path, sha: str, rel: str, ref: str) -> Profile:
    """The committed profile, refused when the working-tree copy would be a different thing to run."""
    committed = _blob(repo_root, sha, rel)
    local = repo_root / rel
    if committed is None:
        return Profile(local, {}, errors=[
            f"{rel} is not committed on the integration branch ({ref}); "
            "commit it there first — its access.cli is executed, so it is read from the pinned ref"])
    try:
        mine = local.read_text(encoding="utf-8") if local.is_file() else None
    except OSError:
        mine = None
    if mine is not None and mine != committed:
        return Profile(local, {}, errors=[
            f"{rel} in the working tree differs from the copy on the integration branch ({ref}); "
            "commit it to the integration branch first (dispatch runs only the committed profile)"])
    return parse_profile(local, committed)


def _listed_profiles(repo_root: Path, sha: str) -> tuple[str, ...] | None:
    """The committed profile paths at ``sha`` (``None`` when git cannot list them). One listing for routing and the
    guidance flags: NUL-delimited ``ls-tree -z``, since under ``core.quotePath`` a plain listing quotes a non-ASCII
    name (``"model-profiles/caf\\303\\251.md"``) and the ``.md`` filter would drop it."""
    out = git_stdout(["ls-tree", "-r", "-z", "--name-only", sha, "--", PROFILES_REL.as_posix()], repo_root)
    return None if out is None else tuple(
        p for p in out.split("\0") if p.endswith(".md") and not p.endswith("/README.md"))


@cache
def _cached_profile_paths(root: str, sha: str) -> tuple[str, ...]:
    return _listed_profiles(Path(root), sha) or ()


def _committed_profile_paths(repo_root: Path, sha: str) -> tuple[str, ...]:
    """Committed profile paths. A full sha is listed once per process; a ref name is listed every time."""
    if _full_sha_text(sha):
        return _cached_profile_paths(str(Path(repo_root).resolve()), sha)
    return _listed_profiles(repo_root, sha) or ()


def _pinned_for_id(repo_root: Path, sha: str, path: str, ref: str, model_id: Any) -> Profile | None:
    """The pinned profile when it is ``model_id``, including one refused because the working tree differs.

    A refusal carries no front matter, so :meth:`Profile.for_id` can see only the file name and an
    alias or ``api_id`` would miss it. The committed text is what decides the match; the refusal
    itself is what is returned, so dispatch still stops.
    """
    pinned = _pinned_at(repo_root, sha, path, ref)
    if pinned.ok:
        return pinned.for_id(model_id)
    text = _blob(repo_root, sha, path)
    if text is not None and parse_profile(pinned.path, text).for_id(model_id):
        return pinned
    return pinned.for_id(model_id)


def _invalid_explicit_profile(repo_root: Path, rel: Any) -> Profile | None:
    """A refused profile for an explicit ``profile:`` value, or ``None`` when path checks pass."""
    if not rel:
        return None
    why = profile_rel_problem(repo_root, str(rel))
    if why:
        return Profile(repo_root / str(rel), {}, errors=[why])
    why = profile_value_form_problem(repo_root, rel)
    if why:
        return Profile(repo_root / str(rel), {}, errors=[why])
    return None


def _worktree_profile_for_entry(repo_root: Path, entry: dict[str, Any], rel: Any) -> Profile | None:
    if rel and not (repo_root / str(rel)).is_file():
        why = profile_value_problem(repo_root, rel)
        if why:
            return Profile(repo_root / str(rel), {}, errors=[why])
    return profile_for_entry(repo_root, entry)


def _integration_profile_for_entry(repo_root: Path, entry: dict[str, Any], rel: Any, ref: str,
                                   sha: str) -> Profile | None:
    if rel:
        rel_posix = Path(str(rel)).as_posix()
        if _blob(repo_root, sha, rel_posix) is None and not (repo_root / rel).is_file():
            why = profile_value_problem(repo_root, rel)
            if why:
                return Profile(repo_root / str(rel), {}, errors=[why])
        prof = _pinned_at(repo_root, sha, rel_posix, ref)
        return prof.for_id(entry.get("id")) or prof
    paths = _committed_profile_paths(repo_root, sha)
    return match_entry(entry, paths, lambda path, key: _pinned_for_id(repo_root, sha, path, ref, key))


def pinned_profile_for_entry(repo_root: Path, entry: dict[str, Any], *, worktree: bool = False,
                             resolved: tuple[str, str] | None = None) -> Profile | None:
    """The roster entry's profile as committed on the integration branch (working tree outside git, or
    with ``worktree=True``, the dry run :func:`pinned_config` describes).

    ``profile:`` names the path; without it a committed profile whose ``api_id``,
    file name or ``aliases`` include the entry's ``id``, else its ``harness_model``, is used in
    :func:`~specy_road.model_profiles.match_entry`'s order, as :func:`profile_for_entry` does.
    ``resolved`` is ``(ref, sha)`` when this evaluation already resolved the integration branch,
    so a roster is not resolved again per entry. ``sha`` is a full commit id, or the ref name when
    that id cannot be resolved; only a full id is cached. The working-tree copy is still compared
    on every call.
    """
    rel = entry.get("profile")
    if bad := _invalid_explicit_profile(repo_root, rel):
        return bad
    if worktree:
        return _worktree_profile_for_entry(repo_root, entry, rel)
    if resolved is None:
        ref, err = policy_source(repo_root)
        if err:
            return Profile(repo_root / str(entry.get("profile") or entry.get("id")), {}, errors=[err])
        if ref is None:
            return profile_for_entry(repo_root, entry)
        sha = full_sha(repo_root, ref) or ref
    else:
        ref, sha = resolved
    return _integration_profile_for_entry(repo_root, entry, rel, ref, sha)


def flags_of(profiles: list[Profile] | tuple[Profile, ...]) -> dict[str, dict[str, Any]]:
    """``api_id`` and each alias -> the ``guidance_bypass_observed`` value of every profile that sets one, whatever
    its shape: a malformed record still flags (the profile is invalid besides), it never clears."""
    out: dict[str, dict[str, Any]] = {}
    for p in profiles:
        if p.data.get(GUIDANCE_BYPASS_KEY) is None:
            continue
        record = p.data[GUIDANCE_BYPASS_KEY] if isinstance(p.data[GUIDANCE_BYPASS_KEY], dict) else {}
        aliases = p.data.get("aliases") if isinstance(p.data.get("aliases"), list) else []
        for name in (p.data.get("api_id"), *aliases):
            if name:
                out.setdefault(str(name), record)
    return out


@cache
def bundled_flags() -> dict[str, dict[str, Any]]:
    """:func:`flags_of` the profiles this specy-road version ships."""
    return flags_of(list_profiles(bundled_profiles_root()))


class GuidanceSource(NamedTuple):
    """Everything the M21.44 rule reads, from one place: the integration branch (the working tree outside git).

    ``flags``: :func:`flags_of` the committed profiles plus the bundled ones (a copy only ever adds a flag).
    ``profiles``: the committed profiles by project-relative path, so a model's identity survives a working-tree
    copy that differs (drift). ``opt_ins``: committed roster ids that set ``allow_guidance_bypass_model: true``.
    ``signed``: the committed ``policy.signed_reviews``. ``error``: a read failed, so nothing above is known."""
    root: Path
    flags: dict[str, dict[str, Any]]
    profiles: dict[str, Profile]
    opt_ins: frozenset[str] = frozenset()
    signed: bool = False
    error: str | None = None

    def committed(self, profile: Profile | None) -> Profile | None:
        """The committed copy of ``profile`` (same path), whatever the working tree holds."""
        if profile is None:
            return None
        try:
            rel = Path(profile.path).resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return None
        return self.profiles.get(rel)


def _failed(repo_root: Path, why: str) -> GuidanceSource:
    return GuidanceSource(repo_root, dict(bundled_flags()), {}, error=why)


def _source(repo_root: Path, texts: dict[str, str], roster_text: str | None) -> GuidanceSource:
    profiles = {rel: parse_profile(repo_root / rel, text) for rel, text in texts.items()}
    data, err = parse_orchestration_text(roster_text, repo_root) if roster_text is not None else (None, None)
    if err:
        return _failed(repo_root, err)
    data = data or {}
    return GuidanceSource(repo_root, {**flags_of(list(profiles.values())), **bundled_flags()}, profiles,
                          frozenset(str(e.get("id")) for e in data.get("roster") or [] if e.get(GUIDANCE_OPT_IN) is True),
                          bool((data.get("policy") or {}).get("signed_reviews")))


def _committed_text(repo_root: Path, sha: str, rel: str) -> tuple[str | None, str | None]:
    """``(text, error)``: ``None`` text when absent or a symlink; a git failure is the error, never absent."""
    mode = git_text(["ls-tree", sha, "--", rel], repo_root)
    if mode is not None and (not mode or mode.startswith("120000")):
        return None, None
    text = git_stdout(["show", f"{sha}:./{rel}"], repo_root) if mode is not None else None
    return (text, None) if text is not None else (None, f"cannot read {rel} on the integration branch ({sha[:12]})")


def _committed_source(repo_root: Path, sha: str) -> GuidanceSource:
    listing = _listed_profiles(repo_root, sha)
    if listing is None:
        return _failed(repo_root, f"cannot list {PROFILES_REL.as_posix()}/ on the integration branch ({sha[:12]})")
    texts = {}
    for rel in listing:
        text, err = _committed_text(repo_root, sha, rel)
        if err:
            return _failed(repo_root, err)
        if text is not None:
            texts[rel] = text
    roster, err = _committed_text(repo_root, sha, ORCHESTRATION_REL.as_posix())
    return _failed(repo_root, err) if err else _source(repo_root, texts, roster)


def _worktree_source(repo_root: Path) -> GuidanceSource:
    """Outside git: the working tree's profiles and roster; an unreadable file is the error."""
    root = profiles_dir(repo_root)
    try:
        texts = {p.relative_to(repo_root).as_posix(): p.read_text(encoding="utf-8")
                 for p in sorted(root.rglob("*.md")) if p.name != "README.md"} if root.is_dir() else {}
        path = orchestration_yaml_path(repo_root)
        roster = path.read_text(encoding="utf-8") if path.is_file() else None
    except OSError as e:
        return _failed(repo_root, f"cannot read the model profiles or roster: {e}")
    return _source(repo_root, texts, roster)


_SOURCES: dict[tuple[str, str], GuidanceSource] = {}


def guidance_source(repo_root: Path) -> GuidanceSource:
    """:class:`GuidanceSource` for ``repo_root``, read at the integration branch's commit (cached by that commit
    when the read succeeded). One bounded rule: a git or file read that fails is an ``error`` (eligibility is
    refused), never an empty read; a committed profile whose front matter does not parse flags nothing, and is
    refused as an invalid profile wherever it is routed."""
    ref, err = policy_source(repo_root)
    if err:
        return _failed(repo_root, err)
    if ref is None:
        return _worktree_source(repo_root)
    sha = full_sha(repo_root, ref)
    if not sha:
        return _failed(repo_root, f"cannot resolve the integration branch ({ref})")
    key = (str(Path(repo_root).resolve()), sha)
    if key not in _SOURCES:
        src = _committed_source(repo_root, sha)
        if src.error:
            return src
        _SOURCES[key] = src
    return _SOURCES[key]
