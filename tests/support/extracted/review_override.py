"""One shared copy of a helper that had identical definitions in several test modules."""
from __future__ import annotations

ROSTER = """version: 1
roster:
  - {id: human, family: human, roles: [coordinator, reviewer]}
  - {id: opus, family: anthropic, roles: [reviewer]}
  - {id: sonnet, family: anthropic, roles: [reviewer]}
  - {id: haiku, family: anthropic, roles: [reviewer]}
  - {id: sol, family: openai, roles: [reviewer]}
  - {id: astra, family: openai, roles: [reviewer]}
  - {id: gem, family: google, roles: [reviewer]}
  - {id: grok, family: xai, roles: [reviewer]}
  - {id: composer, family: cursor, roles: [executor]}
policy: {reviewers_required: 1}
"""

STRONG = ROSTER.replace("policy: {reviewers_required: 1}", "policy:\n  reviewers_required: 1\n"
                        "  strong_review:\n    - {zones: [src], require_one_of: [sonnet]}")


def rebind(entry: dict, *, source_ref: str | None = None, **material) -> dict:
    """``entry`` with its single offer re-scoped and its digests recomputed, so only the bound scope differs."""
    import copy

    from specy_road.operator_decision import canonical_digest

    entry = copy.deepcopy(entry)
    approval = entry["approval"]
    item = approval["request"]["items"][0]
    if source_ref:
        approval["source_ref"] = item["source_ref"] = source_ref
    item["material"].update(material)
    approval["item_digest"] = canonical_digest(item)
    approval["request_digest"] = canonical_digest(approval["request"])
    return entry
