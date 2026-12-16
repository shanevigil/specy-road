"""Resolve the three files a landing merge must never 3-way-merge.

``roadmap/registry.yaml`` is a **keyed collection** -- one row per active claim
-- and ``roadmap.md`` / ``roadmap-context.md`` are generated in full from the
graph. Git merges all three as free text, which fails two ways once more than
one lane finishes against a single integration branch:

* it **conflicts**, and the finish is left half-done -- the feature branch
  pushed with its bookkeeping commit, never merged, the claim never cleared
  from shared truth;
* or it **succeeds and is wrong**. A line-based diff has no notion of "this row
  must be gone", so an unrelated nearby edit that shifts line context can
  retain a row both lanes removed. No conflict markers, no error, wrong shared
  state. The absence of a conflict is not evidence of a correct result.

The post-merge content of these three paths is never actually ambiguous.
``do-next-available-task`` registers every claim **on the integration branch**
and pushes it immediately, so integration's committed registry is current for
every claim except the one now finishing. The only safe post-condition is
therefore one computed from integration's own content:

    integration's registry at fetch time, minus the finishing node's row

-- independent of the feature branch's necessarily-stale copy -- with the two
generated files re-rendered from the merged graph.

A conflict in the roadmap graph itself resolves to integration's version only
when the branch merely inherited it (:mod:`specy_road.finish_land_roadmap_graph`).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from specy_road import safe_write
from specy_road.errors import SpecyError, inherited_init
from specy_road.bundled_scripts.export_roadmap_md import reexport_roadmap_md
from specy_road.roadmap_chunk_utils import discover_manifest_path
from specy_road.digest import DEFAULT_OUTPUT, render_digest
from specy_road.fs_atomic import read_text_exact
from specy_road.finish_land_roadmap_graph import (
    GraphResolveError,
    branch_roadmap_edits,
    leaf_landed_complete,
    own_roadmap_edit_refusal,
    resolve_graph,
    split_conflicts,
)
from specy_road.generated_files import (
    GENERATED_COMMITTED,
    gitignore_resolution_hint,
    refused_generated_files,
    unstageable_generated_files,
)
from specy_road.git_subprocess import git_code, git_ok
from specy_road.registry_remote_overlay_merge import read_registry_at_ref
from specy_road.registry_yaml import REGISTRY_REL, registry_path, write_registry
from specy_road.review_policy_pin import policy_source, review_required
from specy_road.runtime_paths import project_prefix

#: Branch prefix a roadmap leaf's work lives on.
FEATURE_RM_PREFIX = "feature/rm-"

#: Paths whose landed content is a function of the integration branch plus the
#: merged graph, never of a line-based 3-way merge.
DETERMINISTIC_PATHS: tuple[str, ...] = (REGISTRY_REL.as_posix(), *GENERATED_COMMITTED)

#: Reading one blob out of a ref; short, because a hung git must not hang a merge.
_REF_READ_TIMEOUT = 4.0


class DeterministicResolveError(SpecyError, RuntimeError):
    """Resolution could not complete; the caller must abort the merge."""

    __init__ = inherited_init


def codename_from_branch(branch: str) -> str | None:
    """``feature/rm-x`` -> ``x``; anything else -> ``None``."""
    if not branch.startswith(FEATURE_RM_PREFIX):
        return None
    return branch[len(FEATURE_RM_PREFIX):] or None


def unmerged_paths(repo: Path) -> list[str]:
    """Repo-relative paths git left conflicted, or ``[]`` when it cannot say."""
    ok, out = git_ok(["diff", "--name-only", "--diff-filter=U"], repo)
    if not ok:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def merge_in_progress(repo: Path) -> bool:
    """Whether a merge is actually staged and waiting for its commit.

    ``git merge --no-commit`` of an ancestor prints "Already up to date.",
    exits 0 and writes no ``MERGE_HEAD``. Committing then would fabricate a
    stray non-merge commit on the shared branch, so the caller checks first.
    """
    code, _ = git_code(["rev-parse", "-q", "--verify", "MERGE_HEAD"], repo)
    return code == 0


def _resolve_graph(
    repo: Path, codename: str | None, paths: Sequence[str], bookkeeping: str | None
) -> list[str]:
    """:func:`resolve_graph`, its failure reported as this module's error. Paths to stage."""
    try:
        return resolve_graph(repo, codename, paths, bookkeeping)
    except GraphResolveError as exc:
        raise DeterministicResolveError(str(exc)) from exc


def _has_roadmap_graph(repo: Path) -> bool:
    """Whether this repo has a roadmap manifest to render from at all.

    A repo can legitimately have none -- a consumer that has not run
    ``init project`` yet, or the toolkit's own tests -- and such a repo must
    still be able to land a merge.
    """
    try:
        discover_manifest_path(repo)
    except FileNotFoundError:
        return False
    return True


def destination_registry(repo: Path, ref: str) -> dict | None:
    """Read the selected revision's registry, distinguishing absence from a failed read."""
    doc = read_registry_at_ref(repo, ref, _REF_READ_TIMEOUT)
    if doc is not None:
        return doc
    rel = REGISTRY_REL.as_posix()
    ok, paths = git_ok(["ls-tree", "--name-only", ref, "--", rel], repo, _REF_READ_TIMEOUT)
    if ok and not paths:
        return None
    raise DeterministicResolveError(
        f"could not read {ref}:{project_prefix(repo)}{rel}; correct the destination "
        "registry or retry the read before finishing"
    )


def _resolve_registry(repo: Path, codename: str | None, other_ref: str) -> str | None:
    """Write integration's registry minus ``codename``. Rel path, or ``None``.

    ``None`` means this repo has no registry on either side of the merge -- a
    repo without roadmap bookkeeping still merges, it just has nothing here to
    resolve.

    Read from the refs rather than the worktree: mid-merge the working copy may
    hold conflict markers, and ``git show`` is the only view of either side
    that is guaranteed clean.
    """
    head = destination_registry(repo, "HEAD")
    doc = head if head is not None else read_registry_at_ref(repo, other_ref, _REF_READ_TIMEOUT)
    if doc is None:
        return None
    rel = REGISTRY_REL.as_posix()
    entries = [e for e in (doc.get("entries") or []) if isinstance(e, dict)]
    if codename is not None and any(e.get("codename") == codename for e in entries):
        doc["entries"] = [e for e in entries if e.get("codename") != codename]
        write_registry(registry_path(repo), doc)
    elif head is not None:
        # Nothing to remove: restore integration's blob byte for byte rather
        # than re-dumping it. write_registry normalises YAML and drops
        # comments, and the scaffolded registry ships with a header comment.
        # This also clears any conflict stage for the path.
        code, detail = git_code(["checkout", "HEAD", "--", rel], repo)
        if code:
            raise DeterministicResolveError(f"could not restore {rel} from HEAD: {detail}")
    else:
        # The registry exists only on the feature side; HEAD has no blob to
        # restore, so write the parsed document out.
        write_registry(registry_path(repo), doc)
    return rel


def _regenerate_generated_files(repo: Path) -> list[str]:
    """Re-render ``roadmap.md`` and ``roadmap-context.md``. Paths to stage.

    ``[]`` when the repo has no roadmap graph at all. Both renderers reach the
    roadmap loader, which reports a malformed graph by raising ``SystemExit``
    rather than returning -- hence the unusual except clause. This function is
    the one place in the landing path that can fail loudly, and its caller
    turns that into an aborted merge rather than a traceback.
    """
    if not _has_roadmap_graph(repo):
        return []
    linked = refused_generated_files(repo)   # any symlink, in-repo too; both checked before either is written
    if linked:
        raise DeterministicResolveError("; ".join(linked.values()))
    try:
        reexport_roadmap_md(repo)
        safe_write.write(repo, repo / DEFAULT_OUTPUT, render_digest(repo))
    except (Exception, SystemExit) as exc:
        raise DeterministicResolveError(
            f"could not regenerate {', '.join(GENERATED_COMMITTED)} from the "
            f"merged roadmap graph: {exc}"
        ) from exc
    refused = set(unstageable_generated_files(repo))
    for name in sorted(refused):
        print(
            f"[warn] not staging {name}: it is gitignored and untracked, so "
            f"`git add` would refuse it and abort this merge commit."
        )
        hint = gitignore_resolution_hint(repo, name)
        if hint:
            print(f"  {hint}")
    return [n for n in GENERATED_COMMITTED if n not in refused]


def resolve_deterministic_paths(
    repo: Path,
    *,
    codename: str | None,
    other_ref: str = "MERGE_HEAD",
    graph_paths: Sequence[str] = (),
    bookkeeping: str | None = None,
) -> list[str]:
    """Resolve all three paths in the staged merge. Returns paths to stage.

    ``graph_paths`` are conflicted roadmap graph files the branch only
    inherited (:func:`branch_roadmap_edits`): they take HEAD's version first,
    and ``bookkeeping``'s Complete status is applied to it again, so the
    rendered files below see the merged graph.

    Registry first: both ancestor completion and ``render_digest`` read the
    registry from the **worktree** to list claims still in flight, so the
    digest must be rendered after the row is gone. Reordering these two lines
    silently reintroduces the drift.
    """
    # Standalone roadmap rendering has no committed registry to reconcile.
    has_destination = codename is not None or git_ok(["rev-parse", "--verify", "HEAD"], repo)[0]
    rel = _resolve_registry(repo, codename, other_ref) if has_destination else None
    staged = [rel] if rel is not None else []
    staged.extend(_resolve_graph(repo, codename, graph_paths, bookkeeping))
    staged.extend(_regenerate_generated_files(repo))
    return staged


def _failed(
    repo: Path, integration_branch: str, feature_branch: str, detail: str
) -> tuple[bool, str]:
    """Abort the staged merge and report in the caller's established wording."""
    if merge_in_progress(repo):
        code, error = git_code(["merge", "--abort"], repo)
        if code:
            detail += f"; git merge --abort failed: {error}"
    return (
        False,
        f"git merge {feature_branch} into {integration_branch} failed: {detail}",
    )


def _reconcile_digest(repo: Path) -> bool:
    """Re-render the digest now that the merge commit exists. True when amended.

    ``roadmap-context.md`` lists dependency edges that were added and later
    removed, and that section comes from a ``git log --first-parent`` walk of
    **HEAD**. Rendered before the merge commit exists, the walk cannot reach
    the feature branch's commits at all -- under ``--first-parent`` they only
    become visible as the merge's own step -- so a leaf that dropped an edge
    would land a digest missing that line and hand CI the ``digest --check``
    drift this toolkit tells people to gate on.

    One pass converges: the amend only ever touches the registry and the two
    generated files, and the event feed is built from ``roadmap/*.json`` and
    ``planning/*.md`` alone, so nothing it rewrites can change the feed.
    """
    if not _has_roadmap_graph(repo):
        return False
    target = repo / DEFAULT_OUTPUT
    fresh = render_digest(repo)
    if safe_write.check(repo, target).is_file() and read_text_exact(target) == fresh:
        return False
    safe_write.write(repo, target, fresh)
    if DEFAULT_OUTPUT in set(unstageable_generated_files(repo)):
        return False
    for args in (["add", "--", DEFAULT_OUTPUT], ["commit", "--amend", "--no-edit"]):
        code, error = git_code(args, repo)
        if code:
            raise DeterministicResolveError(f"git {' '.join(args)} failed: {error}")
    return True


def reconcile_or_rollback(repo: Path, pre_sha: str) -> str | None:
    """Reconcile the digest against the new commit. Error text, or ``None``.

    On failure the branch is reset to where it was: nothing has been pushed
    yet, so rolling back is strictly better than leaving a commit whose digest
    we know is stale.
    """
    try:
        if _reconcile_digest(repo):
            print(f"[ok] {DEFAULT_OUTPUT} reconciled against the new commit")
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - see module docstring
        git_code(["reset", "--hard", pre_sha], repo)
        return f"could not reconcile {DEFAULT_OUTPUT}: {exc}"
    return None


def _commit_message(
    feature_branch: str, integration_branch: str, codename: str | None,
    graph: Sequence[str] = (), applied: bool = False,
) -> list[str]:
    """Subject and body for the resolved merge commit."""
    subject = f"Merge branch '{feature_branch}' into {integration_branch}"
    minus = f" minus rm-{codename}" if codename else ""
    body = (
        f"roadmap/registry.yaml resolved to {integration_branch}{minus}; "
        "roadmap.md and roadmap-context.md regenerated from the merged graph. "
        "These three files are keyed or generated, not mergeable: a line-based "
        "3-way merge can retain a row both lanes removed."
    )
    return ["-m", subject, "-m", body, *_graph_note(
        feature_branch, integration_branch, graph, applied,
    )]


def _graph_note(
    feature_branch: str, integration_branch: str, graph: Sequence[str], applied: bool,
) -> list[str]:
    """A commit-message paragraph naming the graph files resolved; ``[]`` when none were.

    The Complete-status sentence is present only when ``applied`` is true.
    """
    if not graph:
        return []
    note = (
        f"{', '.join(graph)} resolved to {integration_branch}: {feature_branch} "
        "only inherited its changes there"
    )
    if applied:
        note += ", and finish's Complete status was applied again"
    return ["-m", note + "."]


def resolvable_conflict(
    repo: Path, git_output: str, *, codename: str | None,
    branch: str, integration_branch: str, bookkeeping_sha: str | None = None,
) -> tuple[list[str], str | None, str | None]:
    """Classify a conflicted merge or pick: ``(graph paths, bookkeeping sha, problem)``.

    ``problem`` is ``None`` when every conflict is one this module resolves;
    otherwise it is the failure detail -- git's own output for a conflict
    outside the bookkeeping, or the refusal naming the graph files the branch
    edited itself -- and the caller must abort.
    """
    unmerged = unmerged_paths(repo)
    graph, stray = split_conflicts(repo, unmerged, DETERMINISTIC_PATHS)
    if not unmerged or stray:
        # Either not a content conflict at all, or a real one in the
        # source. Both are the caller's existing hard failure.
        return [], None, git_output
    own, bookkeeping = branch_roadmap_edits(
        repo, graph, codename=codename, bookkeeping=bookkeeping_sha,
    )
    if own:
        ref = policy_source(repo)[0] if review_required(repo) else None
        remedy = own_roadmap_edit_refusal(own, branch, ref or integration_branch)
        if ref and ref.startswith("refs/remotes/"):
            remote = ref.removeprefix("refs/remotes/").split("/", 1)[0]
            remedy += f". Refresh the selected integration ref with `git fetch {remote}` before merging"
        return [], None, remedy
    return graph, bookkeeping, None


def _stage_resolution(
    repo: Path, codename: str | None, graph: list[str], bookkeeping: str | None,
) -> None:
    """Stage the resolved registry, graph and generated files together."""
    staged = resolve_deterministic_paths(repo, codename=codename, graph_paths=graph, bookkeeping=bookkeeping)
    if staged:
        code, out = git_code(["add", "--", *staged], repo)
        if code:
            raise DeterministicResolveError(f"staging {', '.join(staged)} failed: {out}")


def merge_feature_deterministically(
    repo: Path,
    *,
    integration_branch: str,
    feature_branch: str,
    feature_sha: str | None = None,
    bookkeeping_sha: str | None = None,
) -> tuple[bool, str]:
    """Merge ``feature_branch`` into the checked-out integration branch.

    The merge is staged rather than committed so the three deterministic paths
    can be recomputed from the integration branch plus the merged graph before
    the commit exists. Conflicts confined to those paths are resolved and the
    merge lands; a conflict anywhere else aborts and reports exactly as before.

    Returns ``(True, "")``, or ``(False, message)`` with the merge aborted and
    the integration branch unchanged. Never raises: the caller's whole contract
    is that it can report a failure and check the feature branch back out.
    """
    codename = codename_from_branch(feature_branch)
    ok, pre_sha = git_ok(["rev-parse", "HEAD"], repo)
    if not ok:
        return False, f"could not read {integration_branch} HEAD before merging"

    graph: list[str] = []
    bookkeeping: str | None = None
    if merge_in_progress(repo):
        return False, f"{integration_branch} already has a merge in progress"
    code, out = git_code(
        ["merge", "--no-commit", "--no-ff", "--no-overwrite-ignore", feature_sha or feature_branch], repo,
    )
    if code != 0:
        graph, bookkeeping, problem = resolvable_conflict(
            repo, out, codename=codename,
            branch=feature_branch, integration_branch=integration_branch, bookkeeping_sha=bookkeeping_sha,
        )
        if problem is not None:
            return _failed(repo, integration_branch, feature_branch, problem)
        print(
            "[ok] resolving generated bookkeeping conflict in "
            f"{', '.join(unmerged_paths(repo))} from {integration_branch}"
        )

    if not merge_in_progress(repo):
        return True, ""  # already up to date; its bookkeeping is already here

    try:
        _stage_resolution(repo, codename, graph, bookkeeping)
    except DeterministicResolveError as exc:
        return _failed(repo, integration_branch, feature_branch, str(exc))

    applied = leaf_landed_complete(repo, codename, bookkeeping) if graph else False
    code, out = git_code(
        ["commit", *_commit_message(
            feature_branch, integration_branch, codename, graph, applied,
        )],
        repo,
    )
    if code != 0:
        return _failed(repo, integration_branch, feature_branch, f"commit: {out}")

    problem = reconcile_or_rollback(repo, pre_sha)
    if problem is not None:
        return (
            False,
            f"git merge {feature_branch} into {integration_branch} failed: {problem}",
        )
    return True, ""
