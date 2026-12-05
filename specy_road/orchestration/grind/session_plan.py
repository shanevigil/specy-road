"""Read-only session-plan analysis for ``specy-road grind-session``.

Classifies roadmap leaves (ready / blocked / active / closed / gated) and lays
out **dependency waves** + **parallel batches** so an orchestrator can plan
sub-agent work without trial-and-error pickup:

* ``ready``    — deps satisfied, unclaimed: pickable *now* (same set/order as
  ``do-next-available-task`` would claim after sync). When ``grind-session
  --plan`` runs, :mod:`session_plan_git` drops leaves already Complete on an
  unmerged ``feature/rm-*`` tip so ``ready`` / ``parallel_batches`` match pickup.
* ``blocked``  — unmet effective dependencies; each carries ``waiting_on``
  (display ids) and a ``reason`` (``dependency`` or ``gate``).
* ``active``   — already claimed (registry) or status *In Progress* (in flight).
* ``unauthored`` — would be ready, but the planning sheet is still a placeholder
  and the node has no acceptance; pickup skips them unless ``--allow-unauthored``.
* ``waves``    — leaves layered by dependency depth; a leaf in wave *k* is
  ready once its own dependencies are Complete (they all sit in waves ``< k``;
  the rest of those waves need not be). This is what lets an orchestrator
  avoid spawning a sub-agent for a not-yet-ready wave (e.g. ``M11.1`` while
  ``M10.5`` is still in flight).
* ``parallel_batches`` — per wave, the subset that is *ready and unclaimed*,
  i.e. the sets of independent leaves an orchestrator can dispatch in parallel,
  wave by wave; a leaf sharing a touch zone with an earlier one moves to the next set.

Pure functions only: no git, no disk writes. Callers load the roadmap + registry
and pass them in.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from specy_road.bundled_scripts.do_next_available import execution_pick_rank
from specy_road.roadmap_index import RoadmapIndex
from specy_road.roadmap_layout import natural_id_sort_key
from specy_road.orchestration.grind.session_plan_render import (
    DEFAULT_SHARED_ZONES,
    session_plan_to_dict,
    split_on_zone_overlap,
)
from specy_road.milestone_subtree import subtree_node_ids
from specy_road.milestone_subtree import leaf_ids_under_parent, structural_leaf_ids
from specy_road.node_kinds import is_gate

__all__ = [
    "BlockedLeaf", "SessionPlan", "UnauthoredLeaf", "Wave",
    "compute_session_plan", "session_plan_to_dict",
]


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class BlockedLeaf:
    node_id: str
    codename: str
    waiting_on: list[str]
    reason: str  # "dependency" | "gate"


@dataclass
class UnauthoredLeaf:
    node_id: str
    codename: str
    reason: str


@dataclass
class Wave:
    index: int
    node_ids: list[str]
    touch_zones: dict[str, list[str]] = field(default_factory=dict)  # leaf id -> its zones


@dataclass
class SessionPlan:
    under: str | None
    ready: list[str]
    blocked: list[BlockedLeaf]
    active: list[str]
    closed: list[str]
    gated: list[str]
    gates_open: list[str]
    needs_codename: list[str]
    waves: list[Wave]
    parallel_batches: list[list[str]]
    finished_unmerged: list[str] = field(default_factory=list)
    finished_claimed: list[str] = field(default_factory=list)
    unauthored: list[UnauthoredLeaf] = field(default_factory=list)
    totals: dict[str, int] = field(default_factory=dict)
    #: ready leaf id -> its ``execution_milestone`` (``None`` when unset).
    ready_execution: dict[str, str | None] = field(default_factory=dict)
    prefer_agentic: bool = False
    #: ``nested_repos.unpushed_branches``: filled by ``session_plan_git`` (this module reads no git).
    nested_unpushed: list[dict] = field(default_factory=list)
    shared_zones: tuple[str, ...] = DEFAULT_SHARED_ZONES  # ``shared_zones.resolve_shared_zones``


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _status(node: dict) -> str:
    """A node's own status, for bucketing the node itself (not its dependents).

    Dependency satisfaction must use ``RoadmapIndex.unmet`` instead, which
    rolls parent status up from leaf descendants. Mixing the two is what made
    ``grind-session --plan`` report a leaf as ready in ``totals`` while leaving
    it out of every wave.
    """
    return (node.get("status") or "Not Started").lower()


def _sorted_ids(ids) -> list[str]:
    return sorted(ids, key=natural_id_sort_key)


def _pickup_order(index: RoadmapIndex, *, prefer_agentic: bool) -> list[dict]:
    """The leaves pickup may claim, in the order it claims them.

    :meth:`RoadmapIndex.ready` (outline order) less In Progress leaves; Blocked leaves first,
    because a blocked leaf is the one most worth unblocking; with ``prefer_agentic``, each tier
    by execution milestone (``execution_pick_rank``) before outline. The plan has no forge
    enrichment, so pickup's MR-rejected tier is empty here.
    """
    ready = [n for n in index.ready() if _status(n) != "in progress"]

    def tier_then_rank(node: dict) -> tuple[bool, int]:
        return _status(node) != "blocked", execution_pick_rank(node) if prefer_agentic else 0

    return sorted(ready, key=tier_then_rank)   # stable: outline order within each key


def _scope_leaf_ids(nodes: list[dict], under: str | None) -> set[str]:
    leaves = structural_leaf_ids(nodes)
    if under:
        return leaves & subtree_node_ids(under, nodes)
    return leaves


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def _classify(
    nodes: list[dict],
    reg: dict,
    *,
    under: str | None,
    unauthored: dict[str, str],
    prefer_agentic: bool = False,
) -> dict:
    """Bucket scoped leaves into ready / unauthored / blocked / active / closed / gated."""
    claimed = {e["node_id"] for e in reg.get("entries", []) if "node_id" in e}
    index = RoadmapIndex(nodes, claimed=claimed)
    scope = _scope_leaf_ids(nodes, under)

    pickable = [
        n for n in _pickup_order(index, prefer_agentic=prefer_agentic) if n["id"] in scope
    ]
    ready_order = [n["id"] for n in pickable if n["id"] not in unauthored]
    ready_set = {n["id"] for n in pickable}

    buckets: dict[str, list] = {
        "ready": ready_order,
        "unauthored": [
            UnauthoredLeaf(n["id"], n.get("codename") or "", unauthored[n["id"]])
            for n in pickable if n["id"] in unauthored
        ],
        "blocked": [],
        "active": [],
        "closed": [],
        "gated": [],
        "needs_codename": [],
    }
    for n in nodes:
        nid = n.get("id")
        if nid not in scope or is_gate(n.get("type")):
            continue
        st = _status(n)
        if st in ("complete", "cancelled"):
            buckets["closed"].append(nid)
            continue
        if nid in ready_set:
            continue
        if nid in claimed or st == "in progress":
            buckets["active"].append(nid)
            continue
        if not n.get("codename"):
            buckets["needs_codename"].append(nid)
            continue
        unmet = index.unmet(n)
        if not unmet:
            # Deps met but not pickable for a reason already handled above; skip.
            continue
        waiting_on = _sorted_ids(index.by_key[d]["id"] for d in unmet)
        gate_blocked = any(is_gate(index.by_key[d].get("type")) for d in unmet)
        leaf = BlockedLeaf(
            node_id=nid,
            codename=n.get("codename") or "",
            waiting_on=waiting_on,
            reason="gate" if gate_blocked else "dependency",
        )
        buckets["blocked"].append(leaf)
        if gate_blocked:
            buckets["gated"].append(nid)

    return {
        "buckets": buckets,
        "index": index,
        "claimed": claimed,
        "scope": scope,
        "gates_open": _open_gates_blocking(index, scope, under),
    }


def _under_subtree_ids(index: RoadmapIndex, under: str | None) -> set[str]:
    """Ids in ``under``'s subtree, or every id when the plan is not scoped."""
    if under:
        return subtree_node_ids(under, index.nodes)
    return set(index.by_id)


def _open_gates_blocking(
    index: RoadmapIndex, scope: set[str], under: str | None
) -> list[str]:
    """Not-Complete gates in the ``--under`` subtree, plus an outside gate a scoped leaf waits on.

    With no ``under`` the subtree is the whole graph, so a gate nothing depends on is listed.
    A gate outside the subtree is listed only when it blocks a scoped leaf.
    """
    inside = _under_subtree_ids(index, under)
    blocking = {
        index.by_key[dep]["id"]
        for nid in scope
        for dep in index.unmet(index.by_id[nid])
        if is_gate(index.by_key[dep].get("type"))
    }
    open_inside = {
        node["id"]
        for node in index.nodes
        if node.get("id") in inside and is_gate(node.get("type"))
        and index.status.get(node.get("node_key"), "") != "complete"
    }
    return _sorted_ids(open_inside | (blocking - inside))


# ---------------------------------------------------------------------------
# Wave layering
# ---------------------------------------------------------------------------


def _compute_waves(nodes: list[dict], ctx: dict) -> list[Wave]:
    """Layer schedulable leaves by dependency depth (finish-to-start)."""
    buckets = ctx["buckets"]
    index: RoadmapIndex = ctx["index"]
    gated = set(buckets["gated"])

    blocked_dep_ids = {
        b.node_id for b in buckets["blocked"] if b.reason == "dependency"
    }
    # Unauthored leaves still get a wave: writing the sheet makes them ready,
    # and their dependents need somewhere to sit after them.
    schedulable = (
        set(buckets["ready"]) | blocked_dep_ids | set(buckets["active"])
        | {u.node_id for u in buckets["unauthored"]}
    ) - gated
    unmet = {nid: set(index.unmet(index.by_id[nid])) for nid in schedulable}
    # Per unmet dependency key, its leaves (the node itself, or a container's
    # descendants) that are not Complete; the dep resolves once all are placed.
    incomplete = {n["id"] for n in nodes if _status(n) != "complete"}
    open_leaves = {
        d: leaf_ids_under_parent(index.by_key[d]["id"], nodes) & incomplete
        for d in set().union(*unmet.values())
    }

    assigned: dict[str, int] = {}
    remaining = set(schedulable)
    wave_idx = 0
    while remaining:
        layer = []
        for nid in remaining:
            # Schedulable iff every unmet dep is resolved by an earlier wave.
            if all(open_leaves[d] <= assigned.keys() for d in unmet[nid]):
                layer.append(nid)
        if not layer:
            break  # remaining depend on unschedulable nodes (gate/external)
        for nid in layer:
            assigned[nid] = wave_idx
            remaining.discard(nid)
        wave_idx += 1

    waves: list[Wave] = []
    max_wave = max(assigned.values(), default=-1)
    for k in range(max_wave + 1):
        ids = _sorted_ids(nid for nid, w in assigned.items() if w == k)
        zones = {
            i: list(index.by_id[i]["touch_zones"]) for i in ids if index.by_id[i].get("touch_zones")
        }
        waves.append(Wave(index=k, node_ids=ids, touch_zones=zones))
    return waves


def _parallel_batches(waves: list[Wave], ready_order: list[str], shared=DEFAULT_SHARED_ZONES) -> list[list[str]]:
    """Per wave, the ready+unclaimed leaves an orchestrator can dispatch now.

    Ordered as pickup will actually claim them (tier, then roadmap outline
    order), not by id: ``waves`` are id-sorted so the human wave listing reads
    predictably, but a reader who dispatches ``parallel_batches[0]`` in order
    must see the same first leaf that ``grind-session`` takes. Leaves sharing a
    touch zone never share a set (:func:`split_on_zone_overlap`).
    """
    position = {nid: i for i, nid in enumerate(ready_order)}
    out: list[list[str]] = []
    for w in waves:
        dispatchable = sorted(
            (nid for nid in w.node_ids if nid in position),
            key=position.__getitem__,
        )
        out.extend(split_on_zone_overlap(dispatchable, w.touch_zones, shared))
    return out


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compute_session_plan(
    nodes: list[dict],
    reg: dict,
    *,
    under: str | None = None,
    unauthored: dict[str, str] | None = None,
    prefer_agentic: bool = False,
    shared_zones: tuple[str, ...] = DEFAULT_SHARED_ZONES,
) -> SessionPlan:
    """``unauthored`` (id -> reason, from ``planning_sheet_bootstrap.unauthored_leaves``)
    moves those leaves from ``ready`` to ``unauthored``; the caller reads the sheets.
    ``prefer_agentic`` orders ``ready`` as pickup does with the same setting."""
    ctx = _classify(
        nodes, reg, under=under, unauthored=unauthored or {}, prefer_agentic=prefer_agentic
    )
    buckets = ctx["buckets"]
    waves = _compute_waves(nodes, ctx)
    batches = _parallel_batches(waves, buckets["ready"], shared_zones)
    ready_ids = set(buckets["ready"])
    plan = SessionPlan(
        under=under,
        ready=list(buckets["ready"]),
        blocked=list(buckets["blocked"]),
        active=_sorted_ids(buckets["active"]),
        closed=_sorted_ids(buckets["closed"]),
        gated=_sorted_ids(buckets["gated"]),
        gates_open=list(ctx["gates_open"]),
        needs_codename=_sorted_ids(buckets["needs_codename"]),
        waves=waves,
        parallel_batches=batches,
        unauthored=list(buckets["unauthored"]),
        ready_execution={
            n["id"]: n.get("execution_milestone") for n in nodes if n.get("id") in ready_ids
        },
        prefer_agentic=prefer_agentic, shared_zones=tuple(shared_zones),
    )
    plan.totals = {
        "ready": len(plan.ready),
        "blocked": len(plan.blocked),
        "active": len(plan.active),
        "closed": len(plan.closed),
        "gated": len(plan.gated),
        "gates_open": len(plan.gates_open),
        "needs_codename": len(plan.needs_codename),
        "waves": len(plan.waves),
    }
    if plan.unauthored:
        plan.totals["unauthored"] = len(plan.unauthored)
    return plan
