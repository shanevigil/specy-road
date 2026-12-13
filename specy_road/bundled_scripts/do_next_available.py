"""Task queue selection for ``do_next_task`` (actionable leaves only).

Uses ``roadmap_gui_lib`` for registry/settings and ``roadmap_gui_remote`` for
``build_registry_enrichment`` / ``enrichment_is_mr_rejected`` so CLI ordering
matches the PM GUI’s forge enrichment rules.

Eligible-task order within each tier follows ``ordered_tree_rows`` (outline /
``sibling_order``), not merged JSON chunk list order. With ``prefer_agentic``,
each tier is ordered by execution milestone first (:data:`EXECUTION_PICK_RANK`)
and outline second. :data:`unauthored_leaves` is the pickup / ``--plan`` skip set (M11.15).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

from specy_road.roadmap_gui_lib import load_settings, registry_by_node_id
from specy_road.registry_yaml import read_registry, registry_path
from specy_road.roadmap_gui_remote import build_registry_enrichment, enrichment_is_mr_rejected
from specy_road.repo_ops import working_tree_clean
from specy_road.roadmap_index import RoadmapIndex
from specy_road.git_subprocess import git_ok
from specy_road.checks_config import check_commands
from specy_road.node_kinds import is_pickable
from specy_road.planning_scaffold_check import pickup_unauthored_leaves as unauthored_leaves


#: ``prefer_agentic`` order: Agentic-led, Mixed, unset, then Human-led last,
#: because Human-led is the one value that says an unattended loop should wait.
EXECUTION_PICK_RANK = {"Agentic-led": 0, "Mixed": 1, None: 2, "Human-led": 3}


def execution_pick_rank(node: dict) -> int:
    return EXECUTION_PICK_RANK.get(node.get("execution_milestone"), EXECUTION_PICK_RANK[None])


def _git_state(repo_root: Path) -> dict[str, str]:
    """HEAD, branch and tree status: what a read-only baseline leaves as it found it."""
    on_branch, ref = git_ok(["symbolic-ref", "-q", "HEAD"], repo_root)
    clean = working_tree_clean(repo_root, except_work=True)
    return {
        "HEAD": git_ok(["rev-parse", "HEAD"], repo_root)[1],
        "branch": ref if on_branch else "(detached)",
        "working tree": "clean" if clean else "changed outside work/",
    }


def run_baseline_gate(repo_root: Path, base: str, *, cli: str | None, warn_only: bool) -> None:
    """Run the baseline commands on ``base`` before a leaf is claimed from it.

    A red integration branch is inherited by every leaf picked from it, and the
    agent implementing that leaf then "fixes" failures it did not cause. The
    commands are the ``checks:`` entries with ``when: baseline``, or ``--baseline-cmd``
    (:func:`specy_road.checks_config.check_commands`), run in order until one fails.
    """
    for cmd in check_commands(repo_root, "baseline", cli=cli):
        if not _baseline_passed(repo_root, base, cmd, warn_only=warn_only):
            return


def _baseline_passed(repo_root: Path, base: str, cmd: str, *, warn_only: bool) -> bool:
    """Run one baseline command; whether it passed.

    Exit 1 when the command fails, unless ``warn_only`` (then ``False``); exit 1
    either way when it moved HEAD, switched branch or changed files: pickup
    registers from what it leaves.
    """
    print(f"baseline on {base}: {cmd}")
    before = _git_state(repo_root)
    rc = subprocess.run(cmd, shell=True, cwd=repo_root).returncode
    after = _git_state(repo_root)
    moved = [f"{k} {before[k]} -> {after[k]}" for k in before if after[k] != before[k]]
    if moved:
        print(f"error: the baseline command must only check, but it moved git state: "
              f"{'; '.join(moved)}.\n  No leaf was claimed. Restore {base!r} and make "
              "the command read-only with respect to git.", file=sys.stderr)
        raise SystemExit(1)
    if rc == 0:
        return True
    if warn_only:
        print(f"warning: baseline failed on {base!r} (exit {rc}); picking up anyway "
              "(--baseline-warn). The leaf starts from a red base.", file=sys.stderr)
        return False
    print(f"error: baseline failed on {base!r} (exit {rc}); no leaf was claimed.\n"
          f"  Fix {base!r} first, so the next leaf does not inherit the failure, "
          "or pass --baseline-warn to pick up anyway.", file=sys.stderr)
    raise SystemExit(1)


def _claimed_node_ids(reg: dict) -> set[str]:
    return {e["node_id"] for e in reg.get("entries", []) if "node_id" in e}


def statuses_by_node_key(
    nodes: list[dict],
    status_overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Map node_key -> lowercased **rollup** status (dependencies reference node_key UUIDs).

    A dependency may point at a phase or milestone, whose own ``status`` field is
    bookkeeping that nothing updates when its last leaf closes. Reading own
    status here made a finished parent look unfinished forever, and silently:
    ``roadmap.md``, ``brief``, and the PM GUI all showed it Complete while
    pickup refused every leaf downstream of it. Rollup (F-013) is the single
    authoritative model, so satisfaction reads it too.

    ``status_overrides`` is keyed by node_key and replaces own statuses *before*
    the rollup is computed, so a leaf whose feature branch is already Complete
    also counts toward its ancestors' rollup.
    """
    return RoadmapIndex(nodes, status_overrides=status_overrides).status


def interactive_deps_blocked_entries(
    nodes: list[dict],
    reg: dict,
    *,
    integration_statuses: dict[str, str],
    ready_ids: Iterable[str],
) -> list[tuple[dict, list[str]]]:
    """Leaves that look pickable except dependencies fail on integration-only statuses."""
    index = RoadmapIndex(nodes)
    ready_set = set(ready_ids)
    claimed = _claimed_node_ids(reg)
    pairs: list[tuple[dict, list[str]]] = []
    for n in nodes:
        nid = n["id"]
        if nid not in index.leaf_ids or nid in ready_set:
            continue
        if not n.get("codename"):
            continue
        if nid in claimed:
            continue
        stv = (n.get("status") or "Not Started").lower()
        if stv in ("complete", "cancelled", "in progress"):
            continue
        unmet = index.unmet(n, integration_statuses)
        if not unmet:
            continue
        pairs.append((n, unmet))
    tail = 10**9

    def sort_key(t: tuple[dict, list[str]]) -> int:
        return index.outline_position.get(t[0]["id"], tail)

    pairs.sort(key=sort_key)
    return pairs


def blocked_pick_notice(node: dict) -> str | None:
    """Explain a Blocked pick, or ``None`` when the leaf is not Blocked.

    ``_collect_do_next_tiers`` offers Blocked leaves first. Handing one over
    without saying so reads as "nothing was blocking this", which is the
    opposite of what the tiering meant.
    """
    if (node.get("status") or "").strip().lower() != "blocked":
        return None
    return (
        "status: Blocked — offered first because a blocked leaf is the one "
        "most worth unblocking. Check why before implementing."
    )


def _sort_by_outline(
    items: list[dict], order_index: dict[str, int], *, prefer_agentic: bool = False
) -> list[dict]:
    tail = 10**9

    def key(n: dict) -> tuple[int, int]:
        rank = execution_pick_rank(n) if prefer_agentic else 0
        return rank, order_index.get(n["id"], tail)

    return sorted(items, key=key)


def load_branch_enrichment(root: Path) -> dict[str, dict[str, Any]]:
    """Same enrichment as the PM GUI when settings/registry load; `{}` on any failure (offline-safe)."""
    try:
        reg = read_registry(registry_path(root))
        by_reg = registry_by_node_id(reg)
        settings = load_settings(root)
        gr = settings.get("git_remote") or {}
        return build_registry_enrichment(by_reg, gr, repo_root=root, remote="origin")
    except (OSError, RuntimeError, KeyError, TypeError, ValueError):
        return {}


def _leaf_diagnostics(nodes: list[dict], reg: dict) -> dict[str, list[str] | int]:
    """Deterministic diagnostics when no actionable leaf exists."""
    index = RoadmapIndex(nodes)
    claimed = _claimed_node_ids(reg)

    leaf_nodes = [n for n in nodes if n.get("id") in index.leaf_ids]
    leaf_nodes = _sort_by_outline(leaf_nodes, index.outline_position)

    claimed_leaf_ids: list[str] = []
    deps_blocked_leaf_ids: list[str] = []
    closed_leaf_ids: list[str] = []
    non_agentic_leaf_ids: list[str] = []
    missing_codename_leaf_ids: list[str] = []
    open_leaf_ids: list[str] = []

    for n in leaf_nodes:
        nid = n["id"]
        status = (n.get("status") or "Not Started").lower()
        if not is_pickable(n):
            # Gate nodes mark decisions for people, never pickable leaves.
            non_agentic_leaf_ids.append(nid)
            continue
        if nid in claimed:
            claimed_leaf_ids.append(nid)
            continue
        if not n.get("codename"):
            missing_codename_leaf_ids.append(nid)
            continue
        if index.unmet(n):
            deps_blocked_leaf_ids.append(nid)
            continue
        if status in ("complete", "cancelled"):
            closed_leaf_ids.append(nid)
            continue
        open_leaf_ids.append(nid)

    return {
        "total_nodes": len(nodes),
        "leaf_nodes": len(leaf_nodes),
        "open_leaf_ids": open_leaf_ids,
        "claimed_leaf_ids": claimed_leaf_ids,
        "deps_blocked_leaf_ids": deps_blocked_leaf_ids,
        "closed_leaf_ids": closed_leaf_ids,
        "non_agentic_leaf_ids": non_agentic_leaf_ids,
        "missing_codename_leaf_ids": missing_codename_leaf_ids,
    }


def _collect_do_next_tiers(  # noqa: C901 — baseline 2026-10-28; simplify, then drop this
    nodes: list[dict],
    base_ok,
    st,
    enr: dict[str, dict[str, Any]],
) -> tuple[list[dict], list[dict], list[dict]]:
    blocked: list[dict] = []
    seen: set[str] = set()
    for n in nodes:
        if not base_ok(n):
            continue
        if st(n) == "blocked":
            blocked.append(n)
            seen.add(n["id"])
    mr_rejected: list[dict] = []
    for n in nodes:
        if n["id"] in seen or not base_ok(n):
            continue
        if st(n) in ("complete", "cancelled"):
            continue
        if enrichment_is_mr_rejected(enr.get(n["id"])):
            mr_rejected.append(n)
            seen.add(n["id"])
    rest: list[dict] = []
    skip_rest = {"complete", "in progress", "cancelled", "blocked"}
    for n in nodes:
        if n["id"] in seen:
            continue
        if not base_ok(n):
            continue
        if st(n) in skip_rest:
            continue
        rest.append(n)
    return blocked, mr_rejected, rest


def available_nodes(
    nodes: list[dict],
    reg: dict,
    enrich: dict[str, dict[str, Any]] | None = None,
    *,
    status_overrides: dict[str, str] | None = None,
    virtual_complete_keys: set[str] | None = None,
    prefer_agentic: bool = False,
) -> list[dict]:
    """Actionable leaf candidates: blocked first, then MR-rejected, then the rest.

    Within each tier, order follows outline (tree) order, not merged chunk order.
    ``prefer_agentic`` sorts each tier by execution milestone before outline; the
    tiers themselves, and which leaves are eligible, do not change.

    ``status_overrides`` merges into per-node_key statuses for dependency checks only
    (e.g. feature-branch tips Complete before PR merges into the integration branch).

    ``virtual_complete_keys`` prefers leaves that depend on those keys within the
    non-blocked, non-MR-rejected tier (``rest``).
    """
    index = RoadmapIndex(nodes, status_overrides=status_overrides, claimed=_claimed_node_ids(reg))
    ready_ids = {n["id"] for n in index.ready()}
    enr = enrich or {}

    def st(node: dict) -> str:
        return (node.get("status") or "Not Started").lower()

    def base_ok(n: dict) -> bool:
        return n["id"] in ready_ids

    blocked, mr_rejected, rest = _collect_do_next_tiers(nodes, base_ok, st, enr)

    vc = virtual_complete_keys or set()
    rest_dep: list[dict] = []
    rest_other: list[dict] = []
    for n in rest:
        nk = n.get("node_key")
        deps = index.effective_dependencies.get(nk, set()) if nk else set()
        if deps & vc:
            rest_dep.append(n)
        else:
            rest_other.append(n)

    return [
        n
        for tier in (blocked, mr_rejected, rest_dep, rest_other)
        for n in _sort_by_outline(tier, index.outline_position, prefer_agentic=prefer_agentic)
    ]
