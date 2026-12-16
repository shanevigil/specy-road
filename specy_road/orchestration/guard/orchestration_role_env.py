"""Put ``SPECY_ROAD_ORCHESTRATION_ROLE`` on a harness process environment (M8.5).

Every child specy-road starts for a role exports it: the executor's worker turn
(:func:`specy_road.worker_runner.run`) and preflight, a reviewer's ``review delegate``
and ``prompt --channel cli --run`` turns and preflights, ``prompt --channel cli --run``
for ``executor``, ``rca`` and ``coordinator``, and grind-session's implement
(``executor``) and pre-finish (``reviewer``) hooks. Installed hook commands that read
the environment, and do not pin the role in the command string, still deny, and a
person-only command (:func:`specy_road.review_caller.direct_person_refusal`) refuses.
"""

from __future__ import annotations

from collections.abc import Mapping

ROLE_ENV = "SPECY_ROAD_ORCHESTRATION_ROLE"
CLAUDE_EXECUTOR_AVOID_ENV = {
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
}
#: A reviewer runs ``--bare`` (no auto memory), but ``claude -p`` still waits up to 10 minutes of idle for
#: background work it started (harness-facts), so background tasks are off for it too.
CLAUDE_REVIEWER_AVOID_ENV = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}


def harness_env(
    source: Mapping[str, str],
    role: str,
    *,
    harness_pythonpath: str | None = None,
    harness: str | None = None,
    overlay: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Copy ``source`` for a harness child and set the orchestration role.

    Drops ``PYTHONPATH`` (the wrapper's package path must not leak into adopter
    tests) and ``CLAUDE_CODE_EFFORT_LEVEL`` (a caller's setting must not
    override the profile's ``effort_by_role``). Restores ``PYTHONPATH`` from
    ``harness_pythonpath`` when the caller supplied one. For ``claude-code``
    executors, sets the Claude avoid-list env switches (M8.5); for its reviewers,
    the background-task switch. ``overlay`` (the adapter's own ``Launch.env``) goes
    over all of that, and the role last (:func:`role_env`).
    """
    env = {k: v for k, v in source.items() if k not in ("PYTHONPATH", "CLAUDE_CODE_EFFORT_LEVEL")}
    if harness_pythonpath:
        env["PYTHONPATH"] = harness_pythonpath
    if role == "executor" and harness == "claude-code":
        env.update(CLAUDE_EXECUTOR_AVOID_ENV)
    elif role == "reviewer" and harness == "claude-code":
        env.update(CLAUDE_REVIEWER_AVOID_ENV)
    return role_env(env, role, overlay)


def role_env(source: Mapping[str, str], role: str,
             overlay: Mapping[str, str] | None = None) -> dict[str, str]:
    """``source``, then ``overlay`` over it, then ``role`` as :data:`ROLE_ENV`: the role is reserved, so
    neither the parent's value nor an overlay's can replace it. Nothing else is dropped or changed."""
    return {**source, **(overlay or {}), ROLE_ENV: role}
