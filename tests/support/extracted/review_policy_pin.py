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
