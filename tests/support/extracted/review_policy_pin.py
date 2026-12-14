"""One shared copy of a helper that had identical definitions in several test modules."""
from __future__ import annotations

from specy_road.registration_pickup_commit import registration_commit_message

SUBJECT = registration_commit_message("thing", include_ci_skip=True)


def seed_legacy_receipt(repo, node_id, pinned, accepted):
    """Install the receipt produced by older versions for migration and safe-read cases."""
    import yaml

    from specy_road.review_policy_pin import acceptance_path

    path = acceptance_path(repo, node_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"node_id": node_id, "pinned_sha256": pinned, "accepted_sha256": accepted,
                                    "user": "operator", "at": "2026-01-01"}))

def fixture_digest(orchestration: str) -> str:
    """Encode the fixture's expected committed fields independently of the production projection."""
    import hashlib
    import json
    import yaml

    source = yaml.safe_load(orchestration)
    fields = {key: source.get(key) for key in ("policy", "roster", "substitutions")}
    fields["require_implementation_review_before_finish"] = True
    encoded = json.dumps(fields, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def historical_block_approval(candidate, observed, raw_digest):
    """The typed block receipt shape predating projection, with the fixture's Git objects."""
    import hashlib
    import json

    key = "11111111-1111-5111-8111-111111111111"
    effect = {"candidate": candidate, "disposition": "accept-with-limits", "need": 1, "have": 0,
              "limits": [], "blocks": [{"commit": candidate, "reviewer": "opus",
                                        "findings": ["correctness: A1 regressed"]}]}
    material = {"node": "M1.1", "title": "Thing", "contract": ["a.py exists", "nothing else breaks"],
                "policy_digest": raw_digest, "evidence": [], "sheet": f"planning/M1.1_thing_{key}.md",
                "tier": None, "eligible": [["astra", "openai"], ["gem", "google"], ["grok", "xai"],
                                           ["haiku", "anthropic"], ["opus", "anthropic"], ["sol", "openai"]],
                "project": observed, "approvals": [], "signed": False, "verifier": [], "strong": [],
                "policy_pin": None, "would_pass": True}
    scope = {"action": "leaf-outcome", "source_ref": "refs/heads/dev", "claim_branch": "feature/rm-thing",
             "item_key": key, "node_key": key}
    item = {**scope, "effect": effect, "material": material}
    request = {"version": 1, "items": [item], "skips": []}
    wires = [json.dumps(part, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
             for part in (item, request)]
    item_digest, request_digest = (hashlib.sha256(wire.encode("utf-8")).hexdigest() for wire in wires)
    return {**scope, "effect": effect, "version": 1, "observed_oid": observed,
            "quote": "accept as-is", "locator": "chat-7", "recorder": "T <t@e.com>",
            "recorded_utc": "2026-12-01T12:00:00+00:00", "item_digest": item_digest,
            "request_digest": request_digest, "request": request}
