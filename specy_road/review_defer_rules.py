"""Qualify proposed review deferrals and verify their published integration receipts."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from jsonschema import Draft202012Validator

from specy_road.operator_decision import (
    canonical_digest, committed_claim, committed_project_tree, committed_root_commit, integration, request_item,
)
from specy_road.orchestration.records.decisions import committed_decisions, decision_by_id, decision_publication_commit
from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref
from specy_road.review_policy_pin import policy_source
from specy_road.review_files import RCA_PREFIX, ReviewFile, reviews_dir, reviews_listing
from specy_road.review_target import full_sha, same_commit

if TYPE_CHECKING:   # review_gate imports this module
    from specy_road.review_gate import GateResult
    from specy_road.review_rca import Round

DEFERRAL_PREFIX = "DEFERRAL-"
CATEGORIES = ("correctness", "regression", "boundary", "test_integrity")
_TEXT = {"type": "string", "minLength": 1}
#: The marker's shape, checked where the file is read; anything else resolves nothing.
MARKER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["node_id", "rca", "round", "decision", "deferred"],
    "properties": {
        "node_id": _TEXT, "rca": _TEXT, "decision": _TEXT,
        "round": {"type": "integer", "minimum": 1},
        "deferred": {"type": "array", "minItems": 1, "items": {
            "type": "object",
            "required": ["reviewer", "commit", "finding", "category", "acceptance_id",
                         "input_class"],
            "properties": {
                "reviewer": _TEXT, "finding": _TEXT, "input_class": _TEXT,
                "commit": {"type": "string", "pattern": "^[0-9a-f]{7,40}$"},
                "category": {"enum": list(CATEGORIES)},
                "acceptance_id": {"type": "string", "pattern": "^A[1-9][0-9]*$"},
                "round": {"type": "integer", "minimum": 1},
            },
        }},
    },
}


def normalise_input_class(text: str) -> str:
    """Two input classes match when equal after lower-casing and collapsing whitespace (no fuzzy
    match)."""
    return " ".join(str(text).lower().split())


def round_of(rounds: list[Round], commit: str) -> int | None:
    """The 0-based index of the round whose commit ``commit`` names (short or full SHA), else
    ``None``."""
    commit = str(commit)
    return next((i for i, rnd in enumerate(rounds)
                 if rnd.commit.startswith(commit) or commit.startswith(rnd.commit)), None)


@dataclass
class Marker:
    name: str
    data: dict[str, Any]

    @property
    def items(self) -> list[dict[str, Any]]:
        return self.data["deferred"]


@dataclass
class Evidence:
    """What :func:`qualify_deferral` judges items against: the leaf's review rounds, its valid RCA
    records and applied markers, the record the items come from (``source``, never its own evidence)
    and the round it covers."""
    rounds: list[Round]
    rcas: list[ReviewFile]
    markers: list[Marker]
    source: str
    covers: int
    problems: list[str] = field(default_factory=list)   # malformed markers, reported by the caller


def deferral_evidence(repo_root: Path, node_id: str, source: str, covers: int) -> Evidence:
    """The one way both callers build :class:`Evidence`, from
    :func:`specy_road.review_rca.loop_state`."""
    ev = _loop_evidence(repo_root, node_id, source, covers)
    ref, _ = policy_source(repo_root)
    for rca, entry in _applied(repo_root, node_id, ref, full_sha(repo_root, ref), ev):
        ev.markers.append(_receipt_marker(rca, entry))
    return ev


def _loop_evidence(root: Path, node_id: str, source: str, covers: int) -> Evidence:
    from specy_road.review_rca import loop_state   # review_rca imports this module

    loop = loop_state(root, node_id)
    return Evidence(loop.rounds, [r for r in loop.rcas if r.ok], [], source, covers, loop.marker_problems)


def _receipt_marker(rca: ReviewFile, entry: dict) -> Marker:
    """Expose a committed disposition to the earlier-input-class qualification rule."""
    return Marker(entry["id"], {"rca": rca.path.name, "deferred": rca.data["deferred_findings"]})


def _earlier_classes(ev: Evidence, before: int) -> list[tuple[str, str]]:
    """``(file, input class)`` named before round ``before`` (1-based): RCA records whose trigger
    round is earlier, and applied deferrals of findings from earlier rounds; the source record and
    its marker excluded."""
    named = [(r.path.name, x.get("input_class")) for r in ev.rcas
             if r.path.name != ev.source and int(r.data["trigger"]["round"]) < before
             for x in (r.data.get("deferred_findings") or [])
             + ((r.data.get("criterion_rewrite") or {}).get("finding_disposition") or [])]
    for m in ev.markers:
        if m.data["rca"] != ev.source:
            named += [(m.name, x["input_class"]) for x in m.items
                      if (i := round_of(ev.rounds, x["commit"])) is not None and i + 1 < before]
    return named


def _passed_before(rounds: list[Round], idx: int) -> dict[str, int]:
    """Acceptance id -> the first round before ``idx`` (1-based) where a record marked it
    ``pass``."""
    out: dict[str, int] = {}
    for i, rnd in enumerate(rounds[:idx], 1):
        for r in rnd.records:
            for a, v in (r.data.get("acceptance") or {}).items():
                if v == "pass":
                    out.setdefault(a, i)
    return out


def _binds(item_finding: str, original: str) -> bool:
    """An item cites an original finding by its text, optionally after a ``<round>/<reviewer>: ``
    prefix."""
    cited, text = " ".join(str(item_finding).split()), " ".join(str(original).split())
    return bool(text) and (cited == text or cited.endswith(": " + text))


def qualify_deferral(items: list[dict[str, Any]], ev: Evidence) -> list[str]:
    """Why ``items`` (one record's ``deferred_findings``, or one marker's ``deferred``) may not be
    deferred; empty when they may. Every deferral rule lives here:

    * **round** — an item's round is its blocking commit's round, which must hold a blocking record
      from its reviewer and be no later than the round the source record covers;
    * **new input class** — its class (normalised) matches none named before its own round;
    * **binding** — per block (reviewer and round), each item binds one to one to a finding of that
      record with the same category and text, and every finding is bound;
    * **coverage** — every acceptance id the block fails is named by an item;
    * **protected criteria** — no correctness item names an id an earlier round passed; and since a
      record does not tie findings to criteria, a block with a correctness finding that fails such
      an id never is.
    """
    out: list[str] = []
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for x in items:
        who = f"{x['reviewer']} @ {str(x['commit'])[:12]}"
        idx = round_of(ev.rounds, x["commit"])
        if idx is None or not any(r.data["model"] == x["reviewer"] and r.data["verdict"] == "block"
                                  for r in ev.rounds[idx].records):
            out.append(f"{who}: no blocking record from {x['reviewer']} at that commit in the "
                       "review history")
            continue
        if idx + 1 > ev.covers:
            out.append(f"{who}: that commit is round {idx + 1}, later than round {ev.covers} the "
                       "record covers")
            continue
        cls = normalise_input_class(x["input_class"])
        hit = next((n for n, c in _earlier_classes(ev, idx + 1)
                    if c and normalise_input_class(c) == cls), None)
        if hit:
            out.append(f"{who}: input class {x['input_class']!r} was already named in {hit}; "
                       "it is not new")
        groups.setdefault((x["reviewer"], idx), []).append(x)
    for (reviewer, idx), group in groups.items():
        out += _block_problems(ev.rounds, idx, reviewer, group)
    return out


def _block_problems(rounds: list[Round], idx: int, reviewer: str,
                    items: list[dict[str, Any]]) -> list[str]:
    """The binding, coverage and protected-criteria rules for one block; only
    :func:`qualify_deferral` calls it."""
    rec = next(r.data for r in rounds[idx].records if r.data["model"] == reviewer)
    who = f"{reviewer} @ round {idx + 1}"
    free = [(cat, text) for cat, texts in (rec.get("findings") or {}).items()
            for text in texts or []]
    out = []
    for x in items:
        hit = next((o for o in free if o[0] == x["category"] and _binds(x["finding"], o[1])), None)
        if hit is None:
            out.append(f"{who}: {x['finding']!r} is no unlisted {x['category']} finding of that "
                       "record")
        else:
            free.remove(hit)
    out += [f"{who}: {cat} finding {text!r} is not deferred" for cat, text in free]
    failed = sorted(a for a, v in (rec.get("acceptance") or {}).items() if v == "fail")
    out += [f"{who}: {a} fails and no item names it" for a in failed
            if a not in {x["acceptance_id"] for x in items}]
    passed = _passed_before(rounds, idx)
    out += [f"{who}: a correctness finding on {x['acceptance_id']}, which round "
            f"{passed[x['acceptance_id']]} marked pass" for x in items
            if x["category"] == "correctness" and x["acceptance_id"] in passed]
    if (rec.get("findings") or {}).get("correctness") and \
            (prot := [a for a in failed if a in passed]):
        out.append(f"{who}: the block has a correctness finding and fails {', '.join(prot)}, "
                   f"which round {passed[prot[0]]} marked pass; the record does not tie findings "
                   "to criteria, so it is never deferred")
    return out


def marker_path(repo_root: Path, node_id: str, rca_name: str) -> Path:
    """``DEFERRAL-<round>.yaml`` beside ``RCA-<round>.md`` (gitignored, like the records it
    qualifies)."""
    stem = Path(rca_name).stem.removeprefix(RCA_PREFIX)
    return reviews_dir(repo_root, node_id) / f"{DEFERRAL_PREFIX}{stem}.yaml"


@cache
def _marker_validator() -> Draft202012Validator:
    return Draft202012Validator(MARKER_SCHEMA)


def load_markers(repo_root: Path, node_id: str) -> tuple[list[Marker], list[str]]:
    """``(valid markers, one problem line per malformed one)``; never raises on a marker's
    content."""
    d = reviews_dir(repo_root, node_id)
    good, bad = [], []
    for p in sorted(d.glob(f"{DEFERRAL_PREFIX}*.yaml")) if d.is_dir() else []:
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            bad.append(f"{p.name}: unreadable deferral marker, resolves nothing — "
                       f"{type(e).__name__}")
            continue
        errs = sorted(_marker_validator().iter_errors(data), key=lambda e: list(e.path))
        if not errs and data["node_id"] != node_id:
            bad.append(f"{p.name}: deferral marker for {data['node_id']!r}, not {node_id!r}; "
                       "resolves nothing")
        elif errs:
            loc = "/".join(str(x) for x in errs[0].path) or "(root)"
            bad.append(f"{p.name}: malformed deferral marker, resolves nothing — {loc}: "
                       f"{errs[0].message}")
        else:
            good.append(Marker(p.name, data))
    return good, bad


def write_marker(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def answer_item(x: dict[str, Any]) -> str:
    """How ``review defer`` names one deferred item in its decision's answer (``commit`` already
    full), and what :func:`deferral_in_effect` looks for there."""
    return (f"{x['finding']} (reviewer {x['reviewer']!r}, commit {x['commit']}, {x['category']} on "
            f"{x['acceptance_id']}, input class {x['input_class']!r})")


def follow_up_groups(items: list[dict]) -> dict[str, list[str]]:
    """Collect distinct normalized acceptance lines for each proposed sibling."""
    groups: dict[str, list[str]] = {}
    for item in items:
        lines = groups.setdefault(" ".join(item["follow_up_title"].split()), [])
        criterion = " ".join(item["follow_up_acceptance"].split())
        if criterion not in lines:
            lines.append(criterion)
    return groups


def deferral_material(root: Path, oid: str, leaf: dict, rca: ReviewFile, ev: Evidence) -> dict:
    """The exact committed leaf, qualified rounds, and planned follow-up contracts offered."""
    items = rca.data["deferred_findings"]
    return {"node": leaf["id"], "title": leaf["title"], "contract": leaf.get("acceptance", []),
            "project": committed_root_commit(root, oid),
            "qualified_rounds": sorted({round_of(ev.rounds, x["commit"]) + 1 for x in items}),
            "followups": [{"parent": leaf.get("parent_id") or "(root)", "title": title, "acceptance": lines}
                          for title, lines in follow_up_groups(items).items()]}


def effect_finding(root: Path, item: dict, followup_node: dict) -> dict:
    """Bind one proposed finding to its full reviewed commit and follow-up identity."""
    sha = full_sha(root, item["commit"])
    if not sha:
        raise ValueError(f"unknown or ambiguous reviewed commit {item['commit']}")
    return {key: item[key] for key in ("reviewer", "category", "finding", "input_class")} | {
        "commit": sha, "criterion": item["acceptance_id"],
        "followup_id": followup_node["id"], "followup_key": followup_node["node_key"],
    }


def deferral_provenance(ev: Evidence, rca: ReviewFile) -> list[dict]:
    """Identify the exact RCA and qualification evidence in stable round and reviewer order."""
    records = [(rca.path.name, rca)]
    records += [(f"round {number}/{r.data['model']}", r)
                for number, rnd in enumerate(ev.rounds[:ev.covers], 1)
                for r in sorted(rnd.records, key=lambda x: x.data["model"])]
    records += [(r.path.name, r) for r in ev.rcas if r.data["trigger"]["round"] < ev.covers]
    return [{"source_class": label, "byte_digest": hashlib.sha256((r.on_disk or r.path).read_bytes()).hexdigest()}
            for label, r in records]


def _followups_at(root: Path, node_id: str, oid: str, items: list[dict],
                  expected_ids: dict[str, str]) -> tuple[dict, dict[str, dict]]:
    """Read the source node and the exact sibling contracts from a committed graph."""
    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(root, oid)) or []
    leaf, = [n for n in nodes if n.get("id") == node_id and n.get("node_key")]
    follows = {}
    for title, lines in follow_up_groups(items).items():
        matches = [n for n in nodes if n.get("parent_id") == leaf.get("parent_id") and n.get("type") == "task"
                   and n.get("id") != node_id and n.get("title") == title and n.get("node_key")
                   and n.get("acceptance") == lines and n.get("id") == expected_ids[title]]
        follows[title], = matches
    return leaf, follows


def _typed_receipt(root: Path, node_id: str, oid: str, source: str, entry: dict, entries: list[dict],
                   ev: Evidence, rca: ReviewFile) -> bool:
    approval = entry["approval"]
    if approval["action"] != "defer-findings":
        return False
    effect = approval["effect"]
    items = rca.data["deferred_findings"]
    provenance = deferral_provenance(ev, rca)
    if (effect["rca_digest"] != provenance[0]["byte_digest"] or approval.get("provenance") != provenance
            or effect["round"] != ev.covers or effect["author"] != rca.data["model"]
            or len(effect["findings"]) != len(items)):
        return False
    titles = [" ".join(x["follow_up_title"].split()) for x in items]
    ids = {title: f["followup_id"] for title, f in zip(titles, effect["findings"], strict=True)}
    leaf, follows = _followups_at(root, node_id, oid, items, ids)
    material = request_item(entries, approval)["material"]
    node, claim, registration = committed_claim(root, oid, leaf)
    return (approval["source_ref"] == f"refs/heads/{integration(source)[1]}"
            and approval["node_key"] == node["node_key"] and approval.get("claim_branch") == claim.get("branch")
            and approval.get("registration_commit") == registration
            and approval["item_key"] == f"{rca.path.name}:{canonical_digest(provenance)}"
            and material == deferral_material(root, oid, leaf, rca, ev)
            and effect["findings"] == [effect_finding(root, x, follows[t]) for x, t in zip(items, titles, strict=True)])


def _legacy_receipt(root: Path, node_id: str, oid: str, entry: dict, rca: ReviewFile) -> bool:
    """Match the historical writer's entire disposition, including the published sibling contracts."""
    if "channel" in entry or "decided_by" in entry:
        return False
    options = [{"label": "defer", "effect": "the follow-up leaf owns the findings; the gate stops counting "
                "those blocks at their commit"}, {"label": "keep fixing", "effect": "the findings stay "
                "must-fix in this leaf"}]
    expected = {"options": options, "recommendation": "defer", "default_if_unanswered": "keep fixing",
                "recommendation_reason": "the findings name input classes no earlier round named",
                "why_now": f"{rca.path.name} recommends defer_findings: {rca.data['recommended_action']['instructions']}"}
    if any(entry.get(k) != v for k, v in expected.items()):
        return False
    items = rca.data["deferred_findings"]
    prefix, sep, rest = entry["answer"].partition(f" from {rca.path.name}: ")
    if not sep or not prefix.startswith("Deferred by ") or not prefix.removeprefix("Deferred by ").strip():
        return False
    ids = {}
    for index, item in enumerate(items):
        full = {**item, "commit": full_sha(root, item["commit"])}
        start = f"{answer_item(full)} -> "
        if not full["commit"] or not rest.startswith(start):
            return False
        dest, separator, rest = rest[len(start):].partition("; ")
        title = " ".join(item["follow_up_title"].split())
        if ids.setdefault(title, dest) != dest or bool(separator) != (index + 1 < len(items)):
            return False
    expected_summary = f"Defer {len(items)} review finding(s) of {node_id} to {', '.join(sorted(set(ids.values())))}"
    if entry["summary"] != expected_summary or not (published := decision_publication_commit(root, oid, entry)):
        return False
    original, prior = _followups_at(root, node_id, published, items, ids)
    leaf, current = _followups_at(root, node_id, oid, items, ids)
    return (original["node_key"] == leaf["node_key"]
            and all(prior[t]["node_key"] == current[t]["node_key"] for t in ids))


def deferral_receipt(root: Path, node_id: str, rca: ReviewFile, ev: Evidence, ref: str,
                     oid: str, entries: list[dict] | None = None) -> dict | None:
    """Return the committed disposition which still qualifies this RCA at the named destination."""
    if not rca.ok or rca.data["recommended_action"]["type"] != "defer_findings":
        return None
    if qualify_deferral(rca.data["deferred_findings"], ev):
        return None
    if entries is None:
        entries = committed_decisions(root, oid)["entries"]
    for entry in entries:
        if (entry.get("node"), entry.get("kind"), entry.get("status")) != (node_id, "decision", "closed"):
            continue
        try:
            if "approval" in entry:
                valid = _typed_receipt(root, node_id, oid, ref, entry, entries, ev, rca)
            else:
                valid = _legacy_receipt(root, node_id, oid, entry, rca)
        except (OSError, ValueError):
            continue   # missing/ambiguous node or unreadable qualification evidence
        if valid:
            return entry
    return None


def _applied(root: Path, node_id: str, ref: str | None, oid: str | None,
             ev: Evidence | None = None) -> list[tuple[ReviewFile, dict]]:
    if not ref or not oid or not any(reviews_listing(root, node_id).glob(f"{RCA_PREFIX}*.md")):
        return []
    try:
        entries = committed_decisions(root, oid)["entries"]
    except ValueError:
        return []
    if not any(e.get("node") == node_id and e["kind"] == "decision" and e["status"] == "closed" for e in entries):
        return []
    ev = replace(ev, markers=[]) if ev else _loop_evidence(root, node_id, "", 0)
    applied = []
    for rca in sorted(ev.rcas, key=lambda r: int(r.data["trigger"]["round"])):
        ev.source, ev.covers = rca.path.name, int(rca.data["trigger"]["round"])
        entry = deferral_receipt(root, node_id, rca, ev, ref, oid, entries)
        if entry:
            applied.append((rca, entry))
            ev.markers.append(_receipt_marker(rca, entry))
    return applied


def rca_deferral(repo_root: Path, node_id: str, rca_name: str) -> list[str] | None:
    """An empty list marks a qualified integration decision for the named RCA."""
    ref, _ = policy_source(repo_root)
    for rca, _entry in _applied(repo_root, node_id, ref, full_sha(repo_root, ref)):
        if rca.path.name == Path(rca_name).name:
            return []
    return None


def deferral_in_effect(repo_root: Path, node_id: str, m: Marker) -> list[str]:
    """Compatibility lookup for a historical marker naming a now-committed deferral."""
    ref, _ = policy_source(repo_root)
    applied = _applied(repo_root, node_id, ref, full_sha(repo_root, ref))
    entries = [entry for rca, entry in applied if rca.path.name == m.data["rca"]]
    if decision_by_id(entries, m.data["decision"]):
        return []
    return [f"{m.name}: no matching published deferral"]


def apply_deferrals(repo_root: Path, result: GateResult) -> None:
    """Remove only reviewer/commit pairs covered by a fully qualified committed receipt."""
    if not result.blocks or not any(reviews_listing(repo_root, result.node_id).glob(f"{RCA_PREFIX}*.md")):
        return
    ev = _loop_evidence(repo_root, result.node_id, "", 0)
    applied = _applied(repo_root, result.node_id, result.integration_ref, result.integration_oid, ev)
    for block in list(result.blocks):
        idx = round_of(ev.rounds, block.review.data["commit"])
        historical = next((r for r in ev.rounds[idx].records if r.data["model"] == block.model), None
                          ) if idx is not None else None
        if not historical or any(historical.data.get(k) != block.review.data.get(k) for k in ("findings", "acceptance")):
            continue   # another filing at the same SHA cannot acquire the original block's disposition
        ids = [entry["id"] for rca, entry in applied if any(x["reviewer"] == block.model and same_commit(
            repo_root, x["commit"], block.review.data["commit"]) for x in rca.data["deferred_findings"])]
        if ids:
            result.blocks.remove(block)
            result.ineligible.append((block.review, "deferred by " + ", ".join(ids)))
