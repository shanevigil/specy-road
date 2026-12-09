"""Read committed decision authority and bind approvals to their canonical requests."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from specy_road.clock import utc_now_iso
from specy_road.git_subprocess import git_text
from specy_road.review_policy_pin import committed_blob, committed_project_tree
from specy_road.runtime_paths import project_template_root


def canonical_digest(value: Any) -> str:
    """Hash the canonical UTF-8 JSON representation used for requests and receipts."""
    wire = json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(wire.encode("utf-8")).hexdigest()


def integration(ref: str) -> tuple[str | None, str]:
    """``(remote or None, branch)`` of the ref the gate reads policy from."""
    if ref.startswith("refs/remotes/"):
        remote, ib = ref.removeprefix("refs/remotes/").split("/", 1)
        return remote, ib
    return None, ref.removeprefix("refs/heads/")


def build_approval(*, action: str, node_key: str, claim_branch: str | None,
                   registration_commit: str | None, source_ref: str, observed_oid: str,
                   item_key: str, material: dict, effect: dict, recorder: str, quote: str,
                   locator: str, **attribution: Any) -> dict:
    """Record a singleton offer. Observation and attribution do not change its digest."""
    source_ref = f"refs/heads/{integration(source_ref)[1]}"
    scope = {"action": action, "node_key": node_key, "source_ref": source_ref, "item_key": item_key}
    if claim_branch:
        scope["claim_branch"] = claim_branch
    if registration_commit:
        scope["registration_commit"] = registration_commit
    # Reviewers/families may arrive as tuples. Store JSON arrays, as the serialized request does.
    offered = {"criterion": effect["criterion"]} if action == "criterion-answer" else effect
    item = json.loads(json.dumps({**scope, "effect": offered, "material": material}, allow_nan=False))
    request = {"version": 1, "items": [item], "skips": []}
    return {
        **scope, "version": 1, "effect": effect, "request": request,
        "item_digest": canonical_digest(item), "request_digest": canonical_digest(request),
        "observed_oid": observed_oid, "recorder": recorder, "quote": quote, "locator": locator,
        "recorded_utc": utc_now_iso(), **attribution,
    }


def _request_errors(entries: list[dict]) -> list[str]:
    """Check relationships between records which JSON Schema cannot express."""
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        if approval := entry.get("approval"):
            groups.setdefault(approval["request_digest"], []).append(entry)
    errors = []
    for digest, members in groups.items():
        request = members[0]["approval"].get("request")
        if not request or canonical_digest(request) != digest:
            errors.append(f"{digest}: missing or mismatched canonical request")
            continue
        keys = [item["item_key"] for item in request["items"]]
        if keys != sorted(set(keys)) or len(keys) != len(members):
            errors.append(f"{digest}: request members must be unique, complete and ordered")
            continue
        for index, (entry, item) in enumerate(zip(members, request["items"], strict=True)):
            approval = entry["approval"]
            fields = ("item_key", "node_key", "action", "source_ref", "claim_branch",
                      "registration_commit")
            offered = ({"criterion": entry["criterion"]} if approval["action"] == "criterion-answer"
                       else approval["effect"])
            if (canonical_digest(item) != approval["item_digest"]
                    or any(item.get(k) != approval.get(k) for k in fields) or offered != item["effect"]
                    or (index and "request" in approval)):
                errors.append(f"{entry['id']}: approval differs from its canonical item")
            if "proposed_answer" in item["material"] and item["material"]["proposed_answer"] != approval["quote"]:
                errors.append(f"{entry['id']}: proposed answer differs from the confirmed words")
            if approval["action"] == "criterion-answer" and approval["effect"] != {
                "criterion": entry["criterion"], "answer": entry["answer"]
            }:
                errors.append(f"{entry['id']}: criterion or answer differs from its approved effect")
    return errors


def request_item(entries: list[dict], approval: dict) -> dict:
    """Find a validated member's canonical offer, including when the first group member stores it."""
    request = next(e["approval"]["request"] for e in entries
                   if e.get("approval", {}).get("request_digest") == approval["request_digest"]
                   and "request" in e["approval"])
    return next(item for item in request["items"] if item["item_key"] == approval["item_key"])


@lru_cache(maxsize=32)
def decision_validator(schema_text: str) -> Draft202012Validator:
    """Compile a schema by content so refreshing a copied schema takes effect immediately."""
    from referencing import Registry

    schema = json.loads(schema_text)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER,
                                registry=Registry())


def ledger_errors(doc: Any, schema_text: str) -> list[str]:
    """Validate schema shape, action attribution, and request digests."""
    from referencing.exceptions import Unresolvable

    validator = decision_validator(schema_text)
    errors = []
    try:
        failures = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    except Unresolvable as exc:
        raise ValueError(f"unresolved decisions schema reference: {exc}") from exc
    for error in failures:
        location = "/".join(str(x) for x in error.path) or "(root)"
        errors.append(f"{location}: {error.message}")
    if errors:
        return errors
    # A valid JSON Schema can still be the wrong schema (for example {} accepts every value).
    match validator.schema:
        case {
            "$id": "https://specy-road.local/schemas/decisions.schema.json",
            "additionalProperties": False,
            "properties": {"version": {"const": 1}, "entries": {"items": {"$ref": "#/$defs/entry"}}},
            "$defs": {"entry": {"additionalProperties": False}},
        }:
            pass
        case _:
            return ["expected the strict version-1 decisions ledger schema"]
    entries = doc["entries"]
    seen = {}
    for entry in entries:
        eid = entry["id"]
        if eid in seen:
            # Legacy YAML may list the same ordinary mapping twice through an anchor.
            if (seen[eid] is not entry or entry["kind"] == "standing-rule"
                    or "approval" in entry or "migration_source" in entry):
                return ["duplicate decision id in the ledger"]
        seen[eid] = entry
    return _request_errors(entries)


def committed_decisions(root: Path, ref: str) -> dict:
    """Read the project layout, ledger and copied schema from the same integration object."""
    cwd, tree = committed_project_tree(root, ref)
    ledger_path = "roadmap/decisions.yaml"
    schema_path = "schemas/decisions.schema.json"
    try:
        schema = committed_blob(cwd, tree, schema_path)
        if schema is None:
            schema = (project_template_root() / "schemas/decisions.schema.json").read_text("utf-8")
        ledger = committed_blob(cwd, tree, ledger_path)
        doc = yaml.safe_load(ledger) if ledger is not None else {"version": 1, "entries": []}
        errors = ledger_errors(doc, schema)
    except (yaml.YAMLError, SchemaError, ValueError, TypeError, KeyError) as exc:
        raise ValueError(f"{ref}:{ledger_path} and {schema_path}: {exc}") from exc
    if errors:
        raise ValueError(f"{ref}:{ledger_path}: " + "; ".join(errors))
    return doc


def committed_claim(root: Path, oid: str, expected: dict, branch: str | None) -> tuple[dict, dict, str | None]:
    """Read one stable leaf and its unique registration from the authority object."""
    from specy_road.review_policy_pin import committed_yaml, newest_registration_commit
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(root, oid)) or []
    matching = [n for n in nodes if n["id"] == expected["id"] or n["node_key"] == expected["node_key"]]
    if (len(matching) != 1 or matching[0]["node_key"] != expected["node_key"]
            or matching[0]["id"] != expected["id"]
            or any(n.get("parent_id") == expected["id"] for n in nodes)):
        raise ValueError(f"{expected['id']} has no unique matching leaf at {oid}")
    node = matching[0]
    claims = committed_yaml(root, oid, "roadmap/registry.yaml").get("entries", [])
    rows = [r for r in claims if r.get("node_id") == node["id"]]
    if len(rows) != 1 or not branch or rows[0].get("branch") != branch:
        raise ValueError(f"{node['id']} is no longer claimed on {branch} at {oid}")
    return node, rows[0], newest_registration_commit(root, node["codename"], oid)


def settlement_claim(root: Path, oid: str, source: str, expected: dict, branch: str | None,
                     candidate: str) -> tuple[dict, dict, str | None]:
    """Verify the current review candidate before publishing an approval."""
    from specy_road.review_target import ReviewTargetError, default_ref, reviewed_commit

    node, claim, registration = committed_claim(root, oid, expected, branch)
    try:
        target = default_ref(root, claim, integration(source)[0] or "origin")
    except ReviewTargetError as exc:
        raise ValueError(str(exc)) from exc
    base = git_text(["merge-base", oid, target], root)
    if not base or reviewed_commit(root, target, base) != candidate:
        raise ValueError(f"the review candidate on {branch} changed; inspect the current decision offer")
    return node, claim, registration


def is_human_item(text: str) -> bool:
    """Whether the acceptance criterion requires a person's decision."""
    return text.strip().lower().startswith("human:")


def human_criteria(node: dict) -> dict[str, str]:
    """``A#`` -> text of ``node``'s criteria that start with ``human:``."""
    from specy_road.brief_acceptance import acceptance_ids

    items = [a for a in node.get("acceptance") or [] if isinstance(a, str) and a.strip()]
    return {aid: text for aid, text in zip(acceptance_ids(node), items) if is_human_item(text)}


def criterion_material(project: Path, entry: dict, oid: str) -> dict:
    """The open question and its contract at the observed integration commit."""
    from specy_road.review_policy_pin import committed_yaml, newest_registration_commit
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(project, oid)) or []
    matches = [node for node in nodes if node.get("id") == entry["node"]]
    if len(matches) != 1:
        raise ValueError(f"{entry['node']} has no unique criterion owner at {oid}")
    node = matches[0]
    text = human_criteria(node).get(entry["criterion"])
    if not text or not node.get("node_key"):
        raise ValueError(f"{entry['node']} {entry['criterion']} has no human criterion at {oid}")
    claim = next((r for r in committed_yaml(project, oid, "roadmap/registry.yaml").get("entries", [])
                  if r.get("node_id") == node["id"]), {})
    return {"node_key": node["node_key"], "node": node["id"], "title": node["title"],
            "project": min(git_text(["rev-list", "--max-parents=0", oid], project).splitlines()),
            "claim_branch": claim.get("branch"),
            "registration_commit": newest_registration_commit(project, node["codename"], oid),
            "criterion_text": text, "question": entry}


def decision_publication(root: Path, oid: str, entry: dict) -> str | None:
    """The first integration commit in the uninterrupted history of this exact receipt.

    A layout change can select an existing ledger without changing its bytes. Check layout
    and ledger changes on the integration line, using the project and schema at each commit.
    """
    revisions = git_text(["log", "--first-parent", "--format=%H", oid, "--",
                          ":(top,literal).specyrd/manifest.json", ":(top,glob)**/roadmap/decisions.yaml",
                          ":(top,glob)**/schemas/decisions.schema.json"], root)
    publication = None
    for revision in (revisions or "").split():
        try:
            historical = committed_decisions(root, revision)
        except ValueError:
            return None  # an unreadable predecessor cannot establish where the entry first appeared
        if entry not in historical["entries"]:
            break
        publication = revision
    return publication
