"""Read committed decision authority and bind approvals to their canonical requests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path
from typing import Any

import yaml

from specy_road.clock import utc_now_iso
from specy_road.git_subprocess import git_root, git_stdout, git_text, run
from specy_road.review_target import REGISTER_SUBJECT, full_sha
from specy_road.runtime_paths import SPECYRD_MANIFEST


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


def approval_request_errors(entries: list[dict]) -> list[str]:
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


class PolicyUnreadable(ValueError):
    """A policy input (committed policy, pin trailer, acceptance file) is present but cannot be
    read."""


#: Every failure a read, decode, parse or shape step can raise on bad input.
UNREADABLE = (OSError, ValueError, TypeError, AttributeError, RecursionError, yaml.YAMLError)


def committed_blob(cwd: Path, tree: str, path: str) -> str | None:
    """Read a regular file from an immutable tree, distinguishing absence from read failure."""
    listed = run(["ls-tree", tree, "--", path], cwd)
    if not listed.ok:
        raise ValueError(f"{tree}:{path}: {listed.message}")
    if not listed.out:
        return None
    if listed.out.split()[0] not in ("100644", "100755"):
        raise ValueError(f"{tree}:{path}: expected a regular file")
    blob = run(["cat-file", "blob", f"{tree}:./{path}"], cwd)
    if not blob.ok:
        raise ValueError(f"{tree}:{path}: {blob.message}")
    return blob.out


@lru_cache(maxsize=128)
def _project_prefix_at(top: Path, oid: str) -> Path:
    manifest = committed_blob(top, oid, SPECYRD_MANIFEST.as_posix())
    if manifest is None:
        # Legacy projects may have only a roadmap manifest. Resolve its directory
        # from the commit so independent checkouts select the same project.
        if committed_blob(top, oid, "roadmap/manifest.json") is not None:
            return Path(".")
        listing = run(["ls-tree", "-r", "--full-tree", "--name-only", "-z", oid], top)
        if not listing.ok:
            raise ValueError(f"{oid}: cannot read the legacy project layout")
        roots = [Path(name).parent.parent for name in listing.out.split("\0")
                 if Path(name).parts[-2:] == ("roadmap", "manifest.json")]
        if not roots:
            return Path(".")
        if len(roots) != 1:
            raise ValueError(f"{oid}: multiple roadmap manifests without a recorded project_root")
        return roots[0]
    layout = json.loads(manifest)
    recorded = layout.get("project_root", ".") if isinstance(layout, dict) else None
    prefix = Path(recorded) if isinstance(recorded, str) and recorded.strip() else None
    if prefix is None or prefix.is_absolute() or ".." in prefix.parts:
        raise ValueError(f"{oid}: invalid project_root in {SPECYRD_MANIFEST}")
    return prefix


def committed_project_tree(root: Path, rev: str) -> tuple[Path, str]:
    """Git cwd and tree for project-relative reads of the layout recorded at one commit.

    A project directory absent from this checkout still has a subtree object. Reading that
    tree from the Git root lets the ordinary graph and policy readers serve either layout.
    """
    oid = full_sha(root, rev)
    top = git_root(root)
    if not oid or top is None:
        raise ValueError(f"cannot resolve integration commit {rev!r}")
    prefix = _project_prefix_at(top, oid)
    if root.resolve() == top / prefix:
        return root, oid
    if prefix == Path("."):
        return top, oid
    tree = git_text(["rev-parse", "--verify", f"{oid}:{prefix.as_posix()}"], top)
    if not tree or git_text(["cat-file", "-t", tree], top) != "tree":
        raise ValueError(f"{oid}: project_root {prefix} has no project tree")
    return top, tree


def committed_yaml(repo_root: Path, rev: str, rel: str) -> dict[str, Any]:
    try:
        cwd, tree = committed_project_tree(repo_root, rev)
        text = git_stdout(["show", f"{tree}:./{rel}"], cwd)
        data = yaml.safe_load(text) if text else None
    except UNREADABLE:   # an unreadable file is never a traceback
        return {}
    return data if isinstance(data, dict) else {}


def policy_git_read(root: Path, args: list[str]) -> str | None:
    """git's output; ``None`` only when git ran and exited non-zero (a path or commit that is not
    there). Output git could not deliver or decode (``GitResult.failure``) raises
    :class:`PolicyUnreadable`: never read as absent."""
    r = run(args, root)
    if r.failure:
        raise PolicyUnreadable(
            f"`git {' '.join(args)}` output cannot be read ({r.failure}: {r.message})")
    return r.out if r.ok else None


def newest_registration_commit(root: Path, codename: str, tip: str) -> str | None:
    """The newest registration commit of ``codename`` reachable from ``tip``, or ``None``.

    ``chore(rm-<codename>): register as in-progress``, the first hit of the ``git log``
    walk :func:`pin_of` uses. This is that commit, not the policy commit named in its
    trailer, so a claim with no trailer still has a commit to find.
    """
    subject = f"chore(rm-{codename}): {REGISTER_SUBJECT}"
    log = policy_git_read(root, ["log", "--format=%H %s", f"--grep={REGISTER_SUBJECT}",
                           "--fixed-strings", tip]) or ""
    return next((sha for sha, _, subj in (line.partition(" ") for line in log.splitlines())
                 if subj.startswith(subject)), None)


def committed_root_commit(root: Path, oid: str) -> str:
    """Stable project identity, including histories joined from multiple roots."""
    roots = git_text(["rev-list", "--max-parents=0", oid], root)
    if not roots:
        raise ValueError(f"cannot determine the root commit of {oid}")
    return min(roots.splitlines())


def offer_bound_here(root: Path, source: str | None, oid: str, approval: dict, material: dict) -> bool:
    """Whether an offer read at ``oid`` names this repository and the integration branch ``source``."""
    try:
        project = committed_root_commit(root, oid)
    except ValueError:
        return False
    return (bool(source) and material.get("project") == project
            and approval.get("source_ref") == f"refs/heads/{integration(source)[1]}")


def _unique_node(nodes: list[dict], expected: dict, oid: str) -> dict:
    """Require all supplied identifiers to select the same single keyed node."""
    identity = {key: expected[key] for key in ("id", "node_key") if key in expected}
    matches = [n for n in nodes if any(n.get(k) == v for k, v in identity.items())]
    if (len(matches) != 1 or not matches[0].get("node_key")
            or any(matches[0].get(k) != v for k, v in identity.items())):
        raise ValueError(f"{expected.get('id', expected.get('node_key'))} has no unique matching identity at {oid}")
    return matches[0]


@dataclass
class ReviewContract:
    """The two committed contract inputs and the reason they cannot be used together."""

    reviewed: dict | None
    integration: dict | None
    problem: str | None
    milestone: bool
    integration_oid: str | None

    def hold(self, root: Path) -> str | None:
        """Enforce agreement for leaves subject to implementation review."""
        from specy_road.git_workflow_config import require_implementation_review_before_finish

        if self.milestone or not self.problem:
            return None
        if self.integration_oid is None or require_implementation_review_before_finish(root):
            return self.problem
        return self.committed_policy_hold(root, self.integration_oid)

    def committed_policy_hold(self, root: Path, oid: str) -> str | None:
        """Hold the contract if the integration policy is enabled or unreadable."""
        from specy_road.git_workflow_config import GIT_WORKFLOW_REL

        try:
            cwd, tree = committed_project_tree(root, oid)
            content = committed_blob(cwd, tree, GIT_WORKFLOW_REL.as_posix())
            policy = yaml.safe_load(content) if content else None
            if policy is not None and not isinstance(policy, dict):
                raise ValueError("expected a mapping")
        except (ValueError, yaml.YAMLError) as exc:
            return f"{self.problem}; {GIT_WORKFLOW_REL}: {exc}"
        return self.problem if policy and policy.get("require_implementation_review_before_finish") else None


def _contract_side(root: Path, oid: str | None, expected: dict) -> tuple[dict | None, bool]:
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    try:
        cwd, tree = committed_project_tree(root, oid or "")
        nodes = load_roadmap_nodes_at_ref(cwd, tree) or []
        node = _unique_node(nodes, {"node_key": expected.get("node_key")}, oid or "")
        if not isinstance(node.get("id"), str) or not node["id"]:
            return None, False
    except ValueError:
        return None, False
    return node, any(n.get("parent_id") == node["id"] for n in nodes)


def compare_contract(root: Path, node: dict, reviewed_oid: str | None,
                     integration_oid: str | None) -> ReviewContract:
    """Compare the ordered acceptance of one stable identity at two Git objects."""
    from specy_road.brief_acceptance import acceptance_text

    reviewed, _ = _contract_side(root, reviewed_oid, node)
    integrated, milestone = _contract_side(root, integration_oid, node)
    objects = (f"contract_problem for {node.get('node_key')}: reviewed {reviewed_oid or '(missing)'}, "
               f"integration {integration_oid or '(missing)'}")
    problem = None
    if reviewed is None or integrated is None:
        milestone = bool(milestone and integrated and integrated.get("id") == node["id"])
        unresolved = [side for side, item in (("reviewed", reviewed), ("integration", integrated))
                      if item is None]
        problem = f"{objects}: missing or ambiguous node identity on {', '.join(unresolved)}"
    elif node.get("id") not in (reviewed["id"], integrated["id"]):
        milestone = False
        problem = f"{objects}: stable key does not identify {node.get('id')} at either commit"
    else:
        pairs = zip_longest(acceptance_text(reviewed), acceptance_text(integrated))
        for number, (left, right) in enumerate(pairs, 1):
            if left != right:
                problem = f"{objects}: A{number} differs: reviewed {left!r}, integration {right!r}"
                break
    return ReviewContract(reviewed, integrated, problem, milestone, integration_oid)


def committed_claim(root: Path, oid: str, expected: dict | None = None,
                    branch: str | None = None) -> tuple[dict, dict, str | None]:
    """Resolve a committed node, its registry row, and its registration at one object.

    A branch requires one matching active claim. A question may precede pickup.
    Migration identifies the expected node from its branch's unique claim.
    """
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    claims = committed_yaml(root, oid, "roadmap/registry.yaml").get("entries") or []
    if expected is None:
        rows = [row for row in claims if row.get("branch") == branch]
        if len(rows) != 1:
            raise ValueError(f"{oid}: {branch} has no unique active claim")
        expected = {"id": rows[0]["node_id"]}
    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(root, oid)) or []
    node = _unique_node(nodes, expected, oid)
    if branch is None:
        claim = next((row for row in claims if row.get("node_id") == node["id"]), {})
    else:
        rows = [row for row in claims if row.get("node_id") == node["id"]]
        if (not branch or len(rows) != 1 or rows[0].get("branch") != branch
                or any(n.get("parent_id") == node["id"] for n in nodes)):
            raise ValueError(f"{node['id']} has no unique active claim on {branch} at {oid}")
        claim = rows[0]
    codename = node.get("codename")
    return node, claim, newest_registration_commit(root, codename, oid) if codename else None


def settlement_claim(root: Path, oid: str, source: str, expected: dict, branch: str | None,
                     candidate: str) -> tuple[dict, dict, str | None]:
    """Verify the current review candidate before publishing an approval."""
    from specy_road.review_target import ReviewTargetError, default_ref, reviewed_commit

    if why := compare_contract(root, expected, candidate, oid).hold(root):
        raise ValueError(why)
    node, claim, registration = committed_claim(root, oid, expected, branch or "")
    try:
        target = default_ref(root, claim, integration(source)[0] or "origin")
    except ReviewTargetError as exc:
        raise ValueError(str(exc)) from exc
    base = git_text(["merge-base", oid, target], root)
    if not base or reviewed_commit(root, target, base, node=node) != candidate:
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
    node, claim, registration = committed_claim(project, oid, {"id": entry["node"]})
    text = human_criteria(node).get(entry["criterion"])
    if not text:
        raise ValueError(f"{entry['node']} {entry['criterion']} has no human criterion at {oid}")
    return {"node_key": node["node_key"], "node": node["id"], "title": node["title"],
            "project": committed_root_commit(project, oid),
            "claim_branch": claim.get("branch"),
            "registration_commit": registration,
            "criterion_text": text, "question": entry}


def claim_introduction(root: Path, oid: str, node_id: str, branch: str) -> str | None:
    """Find the start of the current manual claim when no pickup subject identifies it."""
    rel = "roadmap/registry.yaml"
    history = git_text(["log", "--first-parent", "--format=%H", oid, "--", rel], root)
    first = None
    for revision in (history or "").splitlines():
        rows = committed_yaml(root, revision, rel).get("entries") or []
        if not any(row.get("node_id") == node_id and row.get("branch") == branch for row in rows):
            break
        first = revision
    return first


def implementation_targets(root: Path, oid: str) -> tuple[list[dict], set[str]]:
    """Load node identities and parents from the integration tree used to build the offer."""
    from specy_road.roadmap_load_at_ref import load_roadmap_nodes_at_ref

    nodes = load_roadmap_nodes_at_ref(*committed_project_tree(root, oid))
    if nodes is None:
        raise ValueError(f"cannot read the roadmap at {oid}")
    return nodes, {node["parent_id"] for node in nodes if node.get("parent_id")}


def selected_target(nodes: list[dict], parents: set[str], identifier: str) -> tuple[dict, bool]:
    """Classify a display ID or stable key without reading the invoking branch's roadmap."""
    found = [node for node in nodes if identifier in (node["id"], node.get("node_key"))]
    if len(found) != 1:
        raise ValueError(f"unknown or ambiguous roadmap ID {identifier}")
    node = found[0]
    milestone = node["id"] in parents
    if node.get("type") not in (("phase", "milestone") if milestone else ("milestone", "task")):
        raise ValueError(f"{identifier}: unsupported implementation target ({node.get('type')})")
    return node, milestone
