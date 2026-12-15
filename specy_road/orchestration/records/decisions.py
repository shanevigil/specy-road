"""Tracked open human decisions in ``roadmap/decisions.yaml`` (M11.34).

The same ledger holds the human's routing preferences (``kind: preference``,
M11.58): rules stated in chat, such as which executor takes docs-only leaves,
kept where a later session, an account switch or another agent can read them.
Whether a model is available or paused is never a preference; that stays in the
roster's ``available`` / ``paused_until`` fields. A standing operator rule
(``kind: standing-rule``, M22.51) quotes the operator in ``why_now``; ``decisions
apply-rule`` accepts a leaf with limits under it. It is neither an
open question nor a routing preference.

``decisions add --local`` writes this clone's gitignored overlay, ``roadmap/decisions.local.yaml``
(M15.22), instead of the tracked ledger, so a preference applies in this clone at once, with no
commit or PR on an integration branch the project protects. Readers (``decisions list``,
``orchestrate plan``) merge it over the tracked ledger (:func:`load_merged`): an entry whose id is
in both is the local one, and every local entry is listed as local. Both files take the same
schema.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from specy_road.runtime_paths import project_template_root
from specy_road.orchestration.records import write_text
from specy_road.orchestration_config import _paused_until_error
from specy_road.registry_yaml import dump_registry_text

DECISIONS_REL = Path("roadmap") / "decisions.yaml"
DECISIONS_LOCAL_REL = Path("roadmap") / "decisions.local.yaml"   # this clone only (M15.22)
PREFERENCE = "preference"
STANDING_RULE = "standing-rule"
LOCAL = "local"
SHARED = "shared"
_SCHEMA_REL = Path("schemas/decisions.schema.json")
_DECISION_HEADINGS = {"decisions and notes", "decisions"}
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DECISION_LINE = re.compile(
    r"^\s*(?:[-*+]\s*(?:\[[ xX]\]\s*)?)?([A-Za-z][A-Za-z0-9._-]*)\s*:\s*(\S.*)$"
)


def decisions_path(root: Path, local: bool = False) -> Path:
    return root / (DECISIONS_LOCAL_REL if local else DECISIONS_REL)


def read_decisions(path: Path, *, missing_ok: bool = True) -> dict[str, Any]:
    if not path.is_file():
        if not missing_ok:
            raise FileNotFoundError(path)
        return {"version": 1, "entries": []}
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {"version": 1, "entries": []}


def write_decisions(path: Path, doc: dict[str, Any]) -> None:
    errs = schema_errors(doc, schema_path_for_write(path.parent.parent))
    if errs:
        raise ValueError("decisions.yaml: " + "; ".join(errs))
    write_text(path, dump_registry_text(doc))


def bundled_schema_path() -> Path:
    return project_template_root() / _SCHEMA_REL


def schema_path_for_write(project_root: Path) -> Path:
    consumer = project_root / _SCHEMA_REL
    if consumer.is_file():
        return consumer
    return bundled_schema_path()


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

    from specy_road.operator_decision import approval_request_errors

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
    return approval_request_errors(entries) or _implementation_outcome_errors(entries)


def _implementation_outcome_errors(entries: list[dict]) -> list[str]:
    """Verify the confirmation and independent authority recorded by the new action variants."""
    from specy_road.operator_decision import request_item

    errors = []
    for entry in entries:
        approval = entry.get("approval", {})
        action = approval.get("action")
        if action not in {"leaf-signoff", "milestone-outcome"}:
            continue
        item = request_item(entries, approval)
        material, effect = item["material"], item["effect"]
        if material["node"] != entry["node"]:
            errors.append(f"{entry['id']}: request names another node")
        if action == "leaf-signoff":
            if effect["have"] < effect["need"] or not material["would_pass"]:
                errors.append(f"{entry['id']}: a sign-off requires an independent passing gate")
        elif why := _milestone_outcome_problem(approval, material, effect):
            errors.append(f"{entry['id']}: {why}")
    return errors


def _milestone_outcome_problem(approval: dict, material: dict, effect: dict) -> str | None:
    if approval["observed_oid"] != effect["candidate"] or material["node"] not in effect["closures"]:
        return "milestone closure must include the target at its reviewed parent"
    enabled = material["milestone_full_review"] and material["review_required"]
    disposition = effect["disposition"]
    if enabled == (disposition == "disabled"):
        return "milestone disposition disagrees with its effective policy"
    if disposition == "signoff" and effect["have"] < effect["need"]:
        return "milestone sign-off requires independent review quorum"
    if disposition == "settlement":
        if effect["shortfall"] != max(0, effect["need"] - effect["have"]):
            return "milestone shortfall differs from the counted quorum"
        if not effect["shortfall"] and not effect["blocks"]:
            return "milestone settlement requires a block or a shortfall"
    elevated = any(leaf["tier"] not in ("plain", "behavioural") for leaf in material["descendants"])
    words = disposition == "settlement" and (bool(effect["blocks"]) or material["has_agent_reviewers"] or elevated)
    if words != material["words_required"]:
        return "confirmation requirement differs from the milestone evidence"
    if words and approval["quote"].strip().casefold() in {"accept", "approve", "yes", "y"}:
        return "milestone settlement requires the person's words"
    return None


def committed_decisions(root: Path, ref: str) -> dict:
    """Read the project layout, ledger and copied schema from the same integration object."""
    from specy_road.operator_decision import committed_blob, committed_project_tree

    cwd, tree = committed_project_tree(root, ref)
    ledger_path = DECISIONS_REL.as_posix()
    schema_path = _SCHEMA_REL.as_posix()
    upgrade = "inspect the copied schema; if outdated, run specy-road upgrade --only schemas and publish it on integration"
    try:
        schema = committed_blob(cwd, tree, schema_path)
        if schema is None:
            schema = bundled_schema_path().read_text("utf-8")
        ledger = committed_blob(cwd, tree, ledger_path)
        doc = yaml.safe_load(ledger) if ledger is not None else {"version": 1, "entries": []}
        errors = ledger_errors(doc, schema)
    except (yaml.YAMLError, SchemaError, ValueError, TypeError, KeyError) as exc:
        raise ValueError(f"{ref}:{ledger_path} and {schema_path}: {exc}; {upgrade}") from exc
    if errors:
        raise ValueError(f"{ref}:{ledger_path}: " + "; ".join([*errors, upgrade]))
    return doc


def decision_publication_commit(root: Path, oid: str, entry: dict) -> str | None:
    """The first integration commit in the uninterrupted history of this exact receipt.

    A layout change can select an existing ledger without changing its bytes. Check layout
    and ledger changes on the integration line, using the project and schema at each commit.
    """
    from specy_road.git_subprocess import git_text

    revisions = git_text(["log", "--first-parent", "--format=%H", oid, "--",
                          ":(top,literal).specyrd/manifest.json", f":(top,glob)**/{DECISIONS_REL.as_posix()}",
                          f":(top,glob)**/{_SCHEMA_REL.as_posix()}"], root)
    publication = None
    for revision in (revisions or "").split():
        try:
            historical = committed_decisions(root, revision)
        except ValueError:
            return None  # an unreadable predecessor cannot establish where the entry first appeared
        if entry not in historical["entries"]:
            break
        publication = revision
    approval = entry.get("approval", {})
    if publication and approval.get("action") in ("leaf-outcome", "leaf-signoff", "milestone-outcome", "policy-acceptance"):
        from specy_road.history_git import is_first_parent_ancestor

        observed = approval.get("observed_oid")
        if approval["action"] == "milestone-outcome" and observed != git_text(["rev-parse", f"{publication}^1"], root):
            return None
        if not observed or not is_first_parent_ancestor(root, observed, f"{publication}^1"):
            return None
    return publication


def legacy_criterion_matches(root: Path, oid: str, entry: dict, node: dict, text: str) -> bool:
    """Bind an older person-channel closure through its original open question and contract."""
    from specy_road.operator_decision import committed_claim, human_criteria
    from specy_road.review_target import full_sha

    if (entry.get("kind") != "human-action" or entry.get("status") != "closed"
            or entry.get("decided_by") != "operator" or entry.get("channel") not in ("terminal", "pm-gui")
            or entry.get("node") != node["id"] or not entry.get("answer")):
        return False
    publication = decision_publication_commit(root, oid, entry)
    parent = full_sha(root, f"{publication}^") if publication else None
    if not parent:
        return False
    expected = {k: v for k, v in entry.items() if k not in ("answer", "closed", "decided_by", "channel")}
    expected["status"] = "open"
    try:
        prior = committed_decisions(root, parent)["entries"]
        if [e for e in prior if e["id"] == entry["id"]] != [expected]:
            return False
        for revision in (parent, publication):
            historical, _, _ = committed_claim(root, revision, {"id": entry["node"], "node_key": node["node_key"]})
            if human_criteria(historical).get(entry["criterion"]) != text:
                return False
    except ValueError:
        return False
    return True


def schema_errors(doc: Any, schema_path: Path | None = None) -> list[str]:
    path = schema_path or bundled_schema_path()
    if not path.is_file():
        return [f"missing schema at {path}"]
    try:
        return ledger_errors(doc, path.read_text(encoding="utf-8"))
    except (SchemaError, OSError, ValueError, TypeError, KeyError) as exc:
        return [f"{path}: {exc}"]


def _asked(asked: str | None) -> str:
    """An entry's ``asked`` date: the one given, checked, or today."""
    return require_iso_date("asked", asked) if asked else date.today().isoformat()


def require_iso_date(name: str, value: str) -> str:
    """YYYY-MM-DD only; calendar-invalid strings (2026-13-40) are refused too."""
    text = value.strip()
    if not _ISO_DATE.fullmatch(text):
        raise ValueError(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}")
    try:
        date.fromisoformat(text)
    except ValueError as e:
        raise ValueError(f"{name} must be an ISO date YYYY-MM-DD, got {value!r}") from e
    return text


def open_entries(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in doc.get("entries") or []
            if isinstance(e, dict) and e.get("status") == "open"]


def open_questions(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Open decision and human-action entries: what the human is asked, in needed-by order."""
    return sort_for_list([e for e in open_entries(doc)
                          if e.get("kind") not in (PREFERENCE, STANDING_RULE)])


def _open_unexpired(e: dict[str, Any], now: datetime | date | None) -> bool:
    """Open, and its ``expires`` (a date, inclusive, or a datetime) has not passed."""
    # Same boundary rule as a roster pause, so `expires` and `paused_until` read alike.
    from specy_road.orchestration.orchestrate_assign import _pause_active

    if e.get("status") != "open":
        return False
    return not e.get("expires") or _pause_active({"paused_until": e["expires"]}, now)


def preference_active(e: dict[str, Any], now: datetime | date | None = None) -> bool:
    """An open preference whose ``expires`` has not passed."""
    return e.get("kind") == PREFERENCE and _open_unexpired(e, now)


def standing_rule_active(e: dict[str, Any], now: datetime | date | None = None) -> bool:
    """An open standing operator rule whose ``expires`` has not passed."""
    return e.get("kind") == STANDING_RULE and _open_unexpired(e, now)


def active_preferences(
    doc: dict[str, Any], now: datetime | date | None = None
) -> list[dict[str, Any]]:
    """Open, unexpired preferences, oldest first; expired ones are dropped, not closed."""
    prefs = [e for e in open_entries(doc) if preference_active(e, now)]
    return sorted(prefs, key=lambda e: ((e.get("asked") or ""), e.get("id") or ""))


def load_checked_decisions(root: Path) -> dict[str, Any] | None:
    """The tracked ledger, checked against the decisions schema.

    ``None`` when ``roadmap/decisions.yaml`` is absent. A directory at that
    path counts as absent, and ``decisions.local.yaml`` is not read. The raw
    YAML value is what the schema sees. A falsy root (empty text, ``[]``,
    ``{}``, ``null``, ``false``, or ``0``) is schema-invalid and is not
    replaced with an empty ledger. :func:`read_decisions` still does that
    replacement for other callers; this function does not call it. A YAML
    parse error, or any ``UnicodeError`` or ``OSError`` while reading, raises
    ``ValueError`` naming the file, as do schema errors.
    """
    path = decisions_path(root)
    if not path.is_file():
        return None
    name = DECISIONS_REL.as_posix()
    try:
        with path.open(encoding="utf-8") as f:
            doc = yaml.safe_load(f)
    except (yaml.YAMLError, UnicodeError, OSError) as e:
        raise ValueError(f"{name}: {e}") from e
    errs = schema_errors(doc, schema_path_for_write(root))
    if errs:
        raise ValueError(f"{name}: " + "; ".join(errs))
    return doc


def notice_decisions_naming_no_node(
    root: Path, live_ids: set[str], now: datetime | date | None = None
) -> None:
    """One stdout notice for open questions and active preferences naming no live node.

    Entries with no ``node``, closed entries and expired preferences are omitted.
    Every ``ValueError`` from :func:`load_checked_decisions` prints nothing:
    a parse error, a file that is not UTF-8 or cannot be opened, or a value
    the schema rejects, including a falsy root. An absent ledger prints nothing.
    """
    try:
        doc = load_checked_decisions(root)
    except ValueError:
        return
    if doc is None:
        return
    rows = []
    for entry in (*open_questions(doc), *active_preferences(doc, now)):
        node = entry.get("node")
        if isinstance(node, str) and node and node not in live_ids:
            rows.append(f"{entry['id']} [{entry['kind']}] node {node}")
    if rows:
        print(
            "roadmap: notice — roadmap/decisions.yaml names no live node:\n  "
            + "\n  ".join(rows)
        )


def plan_preferences(
    root: Path, now: datetime | date | None = None
) -> tuple[list[dict[str, Any]], str | None]:
    """Active preferences for ``orchestrate plan``, ``roadmap/decisions.local.yaml`` merged over
    the tracked ledger; an unreadable ledger is a warning, never a plan failure."""
    doc, _local_ids, errs = load_merged(root)
    if errs:
        return [], f"{errs[0]}; preferences not shown; run `specy-road decisions list`"
    return active_preferences(doc, now), None


def sort_for_list(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(e: dict[str, Any]) -> tuple:
        nb = (e.get("needed_by") or "").strip()
        asked = (e.get("asked") or "").strip()
        return (0 if nb else 1, nb or "9999-12-31", asked, e.get("id") or "")

    return sorted(entries, key=key)


def next_decision_id(doc: dict[str, Any], prefix: str = "D") -> str:
    used = {e.get("id") for e in doc.get("entries") or [] if isinstance(e, dict)}
    n = 1
    while True:
        cand = f"{prefix}{n}"
        if cand not in used:
            return cand
        n += 1


def decision_by_id(entries: list[dict], entry_id: str) -> dict[str, Any] | None:
    """Return the first entry with the requested ID in this ledger."""
    return next((e for e in entries
                 if isinstance(e, dict) and e.get("id") == entry_id), None)


def _close(entry: dict[str, Any], answer: str) -> None:
    """Close ``entry`` in place with ``answer``, stamped now."""
    from specy_road.clock import utc_now_iso   # writers only

    entry.update(status="closed", answer=answer, closed=utc_now_iso())


def _unfenced_lines(text: str) -> list[str]:
    """Lines outside CommonMark fenced code blocks, so examples cannot close an entry.

    Reuses the fence opener/closer that ``validate_stale_commands`` also reads
    (:mod:`specy_road.text_sections`: backtick and tilde runs, matching lengths).
    """
    from specy_road.text_sections import (
        _fence_closes,
        _fence_marker,
        _opening_is_code_span,
    )

    open_fence: tuple[str, int] | None = None
    out: list[str] = []
    for line in text.splitlines():
        if open_fence is not None:
            if _fence_closes(line, open_fence):
                open_fence = None
            continue
        marker = _fence_marker(line)
        if marker is not None and not _opening_is_code_span(line):
            open_fence = (marker[0], marker[1])
            continue
        out.append(line)
    return out


def recorded_on_sheet(sheet_text: str, decision_id: str, answer: str) -> bool:
    """True when ``id: answer`` is in the planning-sheet decision block.

    CommonMark fences are stripped from the whole sheet first, then the
    decision block is the first level-2 section whose heading normalises to
    ``decisions and notes`` or ``decisions``. A heading that exists only
    inside a fence is not that block.
    """
    from specy_road.text_sections import find_section

    unfenced = "\n".join(_unfenced_lines(sheet_text))
    block = find_section(unfenced, _DECISION_HEADINGS)
    if not block:
        return False
    want = answer.strip()
    for line in block.splitlines():
        m = _DECISION_LINE.match(line)
        if m and m.group(1) == decision_id and m.group(2).strip() == want:
            return True
    return False


def format_open_entry(e: dict[str, Any]) -> str:
    nb = e.get("needed_by")
    deadline = f"  needed-by: {nb}" if nb else ""
    opts = "; ".join(f"{o['label']} ({o['effect']})" for o in e.get("options") or [])
    return (
        f"{e['id']} [{e['kind']}] node {e['node']}{deadline}\n"
        f"  {e['summary']}\n"
        f"  why now: {e['why_now']}\n"
        f"  options: {opts}\n"
        f"  recommendation: {e['recommendation']} — {e['recommendation_reason']}\n"
        f"  default if unanswered: {e['default_if_unanswered']}"
    )


def format_preference(e: dict[str, Any]) -> str:
    scope = [f"role {e['role']}"] if e.get("role") else []
    if e.get("models"):
        scope.append("prefer " + ", ".join(e["models"]))
    if e.get("applies_to"):
        scope.append("leaf kinds " + ", ".join(e["applies_to"]))
    if e.get("expires"):
        scope.append(f"expires {e['expires']}")
    lines = [f"{e['id']} [preference] " + ("; ".join(scope) or "every role and leaf"),
             f"  {e['summary']}"]
    if e.get("why_now"):
        lines.append(f"  why: {e['why_now']}")
    return "\n".join(lines)


def coordinator_decision_lines() -> list[str]:
    return [
        "## Human decisions ledger",
        "",
        "At the **start of every turn**, after `specy-road worker sync`, run "
        "`specy-road decisions list`. Before asking the human anything, search "
        "`roadmap/decisions.yaml` and each relevant planning sheet's decision block "
        "(`specy-road search \"<topic>\" --kind planning`) so you do not repeat a "
        "question that is already open or answered.",
        "",
        "Ask at most **four** open questions in one turn. Each question must be "
        "self-contained (no bare ids): say what it is, why now and what it blocks, "
        "each option and its effect, your recommendation and reason, the default you "
        "will apply if unanswered, and any needed-by date. Register new ones with "
        "`specy-road decisions add`.",
        "",
        "End **every** turn that still has open decision or human-action entries with "
        "one **Decisions waiting on you** block below your status, listing **all** of "
        "them in the same self-contained shape.",
        "",
        "## Routing preferences",
        "",
        "The human's routing preferences (which executor or reviewer to use, for which "
        "leaf kinds, until when) are `kind: preference` entries in the same ledger; "
        "`specy-road decisions list` shows the active ones first. Read them at the "
        "**start of every session** and again **before each** `worker delegate` or "
        "reviewer launch, and apply them: `orchestrate plan` lists them but does not "
        "apply them itself.",
        "",
        "Whenever the human states a preference in chat, record it at once with "
        "`specy-road decisions add --kind preference --summary \"<rule in plain words>\"` "
        "plus `--role`, `--model <roster id>` (repeat, most preferred first), "
        "`--applies-to <leaf kind>` and `--expires` when they apply. When the human "
        "changes one, record the new rule with `--supersedes <id>`; when they drop it, "
        "`specy-road decisions close <id> --answer \"<why>\"`. Whether a model is "
        "available or paused is not a preference: set `available` / `paused_until` in "
        "the roster (`roadmap/orchestration.local.yaml` needs no push).",
        "",
    ]


def add_entry(
    root: Path,
    *,
    node_id: str,
    kind: str,
    summary: str,
    why_now: str,
    options: list[dict[str, str]],
    recommendation: str,
    recommendation_reason: str,
    default_if_unanswered: str,
    decision_id: str | None = None,
    needed_by: str | None = None,
    asked: str | None = None,
    local: bool = False,
    criterion: str | None = None,
) -> dict[str, Any]:
    path = decisions_path(root, local)
    doc = read_decisions(path)
    entry_id = decision_id or next_decision_id(doc)
    if decision_by_id(doc.get("entries") or [], entry_id) is not None:
        raise ValueError(f"decision id {entry_id!r} already exists")
    entry: dict[str, Any] = {
        "id": entry_id,
        "node": node_id,
        "kind": kind,
        "summary": summary.strip(),
        "why_now": why_now.strip(),
        "options": options,
        "recommendation": recommendation.strip(),
        "recommendation_reason": recommendation_reason.strip(),
        "default_if_unanswered": default_if_unanswered.strip(),
        "asked": _asked(asked),
        "status": "open",
    }
    if needed_by:
        entry["needed_by"] = require_iso_date("needed_by", needed_by)
    if criterion:
        entry["criterion"] = criterion
    doc.setdefault("entries", []).append(entry)
    write_decisions(path, doc)
    return entry


def add_preference(
    root: Path,
    *,
    summary: str,
    role: str | None = None,
    models: list[str] | None = None,
    applies_to: list[str] | None = None,
    expires: str | None = None,
    why: str | None = None,
    node_id: str | None = None,
    preference_id: str | None = None,
    supersedes: str | None = None,
    asked: str | None = None,
    local: bool = False,
    kind: str = PREFERENCE,
) -> dict[str, Any]:
    """Record a routing preference, or with ``kind=STANDING_RULE`` a standing operator rule whose
    ``why`` quotes the operator; ``supersedes`` closes an open preference in the same write."""
    path = decisions_path(root, local)
    doc = read_decisions(path)
    entries = doc.setdefault("entries", [])
    entry_id = preference_id or next_decision_id(doc, "P")
    if decision_by_id(entries, entry_id) is not None:
        raise ValueError(f"decision id {entry_id!r} already exists")
    if expires and (err := _paused_until_error("expires", expires.strip())):
        raise ValueError(err)
    entry: dict[str, Any] = {"id": entry_id, "kind": kind, "summary": summary.strip()}
    for key, val in (("node", node_id), ("role", role), ("why_now", (why or "").strip()),
                     ("models", models), ("applies_to", applies_to),
                     ("expires", (expires or "").strip())):
        if val:
            entry[key] = val
    entry["asked"] = _asked(asked)
    entry["status"] = "open"
    if supersedes:
        old = decision_by_id(entries, supersedes)
        if not old or old.get("kind") != PREFERENCE or old.get("status") != "open":
            raise ValueError(f"--supersedes {supersedes!r} is not an open preference")
        _close(old, f"superseded by {entry_id}")
    entries.append(entry)
    write_decisions(path, doc)
    return entry


def close_entry(root: Path, decision_id: str, answer: str, *, sheet_text: str | None = None,
                ledger_only: bool = False, local: bool = False, decided_by: str | None = None,
                channel: str | None = None) -> dict[str, Any]:
    """Close an open entry; no planning-sheet line is needed (M22.69). ``sheet_text`` and
    ``ledger_only`` are no longer read: ``decisions accept-deferral`` and the PM GUI still pass them.
    ``decided_by`` and ``channel`` are recorded when given."""
    path = decisions_path(root, local)
    doc = read_decisions(path)
    e = decision_by_id(doc.get("entries") or [], decision_id)
    if e is None:
        print(f"error: no decision {decision_id!r} in {path.relative_to(root).as_posix()}",
              file=sys.stderr)
        raise SystemExit(1)
    if e.get("status") != "open":
        print(f"error: decision {decision_id!r} is not open", file=sys.stderr)
        raise SystemExit(1)
    _close(e, answer.strip())
    e.update({k: v for k, v in (("decided_by", decided_by), ("channel", channel)) if v})
    write_decisions(path, doc)
    return e


def _load(root: Path, *, local: bool) -> tuple[dict[str, Any], list[str]]:
    """One ledger and its problems, each naming the file; a missing file is an empty ledger."""
    rel = (DECISIONS_LOCAL_REL if local else DECISIONS_REL).as_posix()
    try:
        doc = read_decisions(decisions_path(root, local))
    except (OSError, yaml.YAMLError) as e:
        return {}, [f"{rel} could not be read ({e})"]
    errs = (schema_errors(doc, schema_path_for_write(root)) if isinstance(doc, dict)
            else ["(root): not a mapping"])
    return (doc, []) if not errs else ({}, [f"{rel} fails its schema ({e})" for e in errs])


def load_local_decisions(root: Path) -> tuple[dict[str, Any], list[str]]:
    """Read only this clone's overlay when the shared ledger comes from an integration commit."""
    if not decisions_path(root, True).exists():
        return {"version": 1, "entries": []}, []
    return _load(root, local=True)


def merge_ledgers(shared: dict[str, Any], local: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    """``shared`` with ``local``'s entries over it by id (local wins), and the ids that came from
    ``local``.

    Both are schema-checked first (:func:`load_merged`), so every entry is a mapping with an id."""
    mine = local.get("entries") or []
    ids = {e["id"] for e in mine}
    kept = [e for e in shared.get("entries") or [] if e["id"] not in ids]
    return {"version": shared.get("version", 1), "entries": kept + mine}, ids


def _listed_shared(root: Path) -> tuple[dict, list[str]]:
    """Use integration when displayed from a different branch or an outdated checkout."""
    from specy_road.git_subprocess import current_branch_name
    from specy_road.operator_decision import integration
    from specy_road.review_policy_pin import policy_source
    from specy_road.review_target import full_sha

    ref, error = policy_source(root)
    if error:
        return {}, [error]
    if not ref or (current_branch_name(root) == integration(ref)[1] and full_sha(root, "HEAD") == full_sha(root, ref)):
        return _load(root, local=False)
    try:
        return committed_decisions(root, ref), []
    except ValueError as exc:
        return {}, [str(exc)]


def load_merged(root: Path, *, listed: bool = False) -> tuple[dict[str, Any], set[str], list[str]]:
    """The ledger this clone reads: ``(merged doc, local ids, problems)``; with problems the doc is
    empty. With ``listed``, feature checkouts display the committed integration questions."""
    shared, errs = _listed_shared(root) if listed else _load(root, local=False)
    local, local_errs = load_local_decisions(root)
    if errs or local_errs:
        return {"version": 1, "entries": []}, set(), errs + local_errs
    doc, ids = merge_ledgers(shared, local)
    return doc, ids, []


def next_free_id(root: Path, prefix: str) -> str:
    """The next ``<prefix>#`` used in neither ledger, so a new entry neither shadows nor is shadowed
    by one."""
    both = [*(read_decisions(decisions_path(root)).get("entries") or []),
            *(read_decisions(decisions_path(root, True)).get("entries") or [])]
    return next_decision_id({"entries": both}, prefix)


def close_shared_criterion(project: Path, target: dict, answer: str, *, channel: str,
                           recorder: str, ref: str, expected_material: dict, quote: str,
                           prefilled: bool = True, origin: Path | None = None) -> dict:
    """Bind a person's answer to the same question and criterion shown before confirmation."""
    from specy_road.git_subprocess import git_text
    from specy_road.operator_decision import build_approval, criterion_material

    if origin is not None:
        overlay, errors = load_local_decisions(origin)
        if errors or decision_by_id(overlay["entries"], target["id"]):
            raise ValueError("the question's destination changed during confirmation")
    oid = git_text(["rev-parse", "HEAD"], project)
    path = decisions_path(project)
    doc = read_decisions(path)
    entry = decision_by_id(doc.get("entries") or [], target["id"])
    if not entry or entry.get("status") != "open":
        raise ValueError(f"{target['id']} is no longer open on integration")
    material = criterion_material(project, entry, oid)
    if material != expected_material:
        raise ValueError(f"{target['id']} or its criterion changed; read the new question")
    # Keep the original open question as shown, independent of the mutable ledger entry.
    material["question"] = dict(entry)
    if channel == "terminal" and prefilled:
        material["proposed_answer"] = quote
    _close(entry, answer)
    entry.update(decided_by="operator", channel=channel)
    entry["approval"] = build_approval(
        action="criterion-answer", node_key=material["node_key"], claim_branch=material.pop("claim_branch"),
        registration_commit=material.pop("registration_commit"), source_ref=ref, observed_oid=oid,
        item_key=entry["id"],
        material=material, effect={"criterion": entry["criterion"], "answer": answer},
        recorder=recorder, quote=quote, locator=channel,
    )
    write_decisions(path, doc)
    return entry
