"""Each test reproduces the report's shape first (the command the reviewer ran)
and pins the fail-closed answer. Adapter-level cases run the real
`specy-road session guard --format …` subprocess, as the harness would.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.helpers import REPO, script_subprocess_env
from tests.support.harness import make_worker_repo, wait_for_worker
from specy_road.bundled_scripts import chore_cli
from specy_road.orchestration.workers import worker_ops
from tests.support.guard_cases import (
    BROAD_PATHSPECS,
    DYNAMIC_SHELL_FORMS,
    ENV_ALIAS,
    ENV_CONFIG_ORDINARY,
    ENV_CONFIG_REFUSED,
    EVAL_FORMS,
    EXPLICIT_PATHSPECS,
)
from tests.support.review import make_review_repo
from tests.support.extracted.hook_adapters import DENY, PAYLOADS

from specy_road.orchestration.guard import session_presence as sp
from specy_road.orchestration.guard import tool_call_guard as g
from specy_road.orchestration.guard.tool_call_guard_adapters import ADAPTERS
from tests.support.cli import run_cli

# --- B1: git config supplied through the environment --------------------------

@pytest.mark.parametrize("command", ENV_CONFIG_REFUSED)
def test_env_supplied_git_config_fails_closed(command: str) -> None:
    reason = g.classify(command)
    assert reason and "cannot see" in reason, (command, reason)


@pytest.mark.parametrize("command", ENV_CONFIG_ORDINARY)
def test_env_config_check_leaves_ordinary_commands_alone(command: str) -> None:
    assert g.classify(command) is None, command


@pytest.mark.parametrize("fmt", ["claude-code", "codex", "cursor"])
@pytest.mark.parametrize(("caller", "peer"), [("alice", "bob"), ("bob", "alice")])
def test_every_harness_form_denies_env_alias_with_a_live_peer(
    tmp_path: Path, fmt: str, caller: str, peer: str
) -> None:
    repo = make_review_repo(tmp_path)
    sp.start_session(repo, "alice", paths=["src"])
    sp.start_session(repo, "bob", paths=["src"])
    env = {**script_subprocess_env(), "SPECY_ROAD_AGENT_ID": caller}
    # Run each hook under its coordinator's environment in the same POSIX session.
    r = run_cli(
        ["session", "guard", "--format", fmt], cwd=repo, env=env,
        input=json.dumps(PAYLOADS[fmt](ENV_ALIAS)),
    )
    code, channel = DENY[fmt]
    assert r.returncode == code, (fmt, r.stdout, r.stderr)
    text = r.stdout if channel == "stdout" else r.stderr
    assert "refused in a shared checkout" in text and "GIT_CONFIG" in text
    assert f"(live sessions: {peer})" in text
    if channel == "stdout":
        assert json.loads(r.stdout)["permission"] == "deny"


@pytest.mark.slow
def test_delegated_workers_own_their_shell_and_hook_presence(tmp_path: Path, monkeypatch) -> None:
    repo, harness = make_worker_repo(tmp_path)
    # Every fresh tool shell and hook sees SID 1, as in independent PID namespaces.
    (tmp_path / "sitecustomize.py").write_text("import os\nos.getsid = lambda pid: 1\n")
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path}:{REPO}")
    monkeypatch.setenv("USER", "erin")
    harness.write_text('''
import json, os, subprocess, sys
from pathlib import Path
agent = os.environ["SPECY_ROAD_WORKER_ID"]
cli = [sys.executable, "-m", "specy_road.bundled_scripts.session_cli", "session"]
for command in (["touch", "--note", agent], ["start", "--path", "src"], ["touch"]):
    subprocess.run(cli + command, check=True, stdout=subprocess.DEVNULL)
listed = subprocess.run(cli + ["list", "--json"], check=True, text=True, capture_output=True)
payload = {"tool_name": "Bash", "tool_input": {"command": "git stash"}}
hook = subprocess.run(cli + ["guard", "--format", "claude-code"], input=json.dumps(payload),
                      text=True, capture_output=True)
report = dict(source=listed.stderr, records=json.loads(listed.stdout), hook=hook.stderr,
              code=hook.returncode)
(Path("work") / (agent + ".json")).write_text(json.dumps(report))
''' + harness.read_text())

    workers = []
    previous = {}
    for coordinator in ("east", "west"):
        monkeypatch.setenv("SPECY_ROAD_AGENT_ID", coordinator)
        session = sp.start_session(repo, coordinator, paths=["src"], worktree=repo)
        previous[session.path] = session.path.read_bytes()
        chore_cli.start(repo, coordinator, task="check presence", zones=["src"])
        worker, created = worker_ops.delegate(repo, coordinator, "opus", offline=True)
        assert created
        workers.append(worker.worker_id)
        assert wait_for_worker(repo, worker.worker_id, timeout=30).state == "idle"
        assert {path: path.read_bytes() for path in previous} == previous
        path = sp.session_path(repo, worker.worker_id)
        previous[path] = path.read_bytes()

    # The first worker now sees the second in a fresh hook too.
    worker_ops.message(repo, workers[0], "check again", offline=True)
    assert wait_for_worker(repo, workers[0], timeout=30).state == "idle"
    for worker, peer in zip(workers, reversed(workers)):
        report = json.loads((repo / "work" / f"{worker}.json").read_text())
        assert f"Caller: {worker} (source: SPECY_ROAD_WORKER_ID)" in report["source"]
        assert {row["agent"] for row in report["records"]} == {"east", "west", *workers}
        peers = report["hook"].split("live sessions: ")[1].split(")")[0].split(", ")
        assert report["code"] == 2 and peer in peers and worker not in peers


# --- B15: process substitution and dynamic git verbs -------------------------

@pytest.mark.parametrize("command, fragment", DYNAMIC_SHELL_FORMS)
def test_dynamic_shell_forms_fail_closed(command: str, fragment: str) -> None:
    reason = g.classify(command)
    assert reason and fragment in reason, (command, reason)


def test_process_substitution_with_harmless_git_passes() -> None:
    assert g.classify("diff <(git log -3) <(git log -3 origin/main)") is None


# --- B16: valid JSON that is not a judgeable payload ---------------------------

@pytest.mark.parametrize("text", ["[]", '"x"', "3", "null", "true"])
def test_non_object_payload_raises(text: str) -> None:
    with pytest.raises(ValueError, match="not an object"):
        g.read_payload(text)


@pytest.mark.parametrize("fmt", ["claude-code", "codex", "cursor"])
@pytest.mark.parametrize("text", ["[]", '"x"', "3"])
def test_non_object_payload_denies_at_the_adapter(tmp_path: Path, fmt: str, text: str) -> None:
    repo = make_review_repo(tmp_path)
    r = run_cli(
        ["session", "guard", "--format", fmt, "--repo-root", str(repo)],
        env=script_subprocess_env(),
        input=text,
    )
    code, channel = DENY[fmt]
    assert r.returncode == code, (fmt, text, r.stdout, r.stderr)
    assert "internal error" in (r.stdout if channel == "stdout" else r.stderr)


@pytest.mark.parametrize("payload", [
    {"tool_name": "Bash", "tool_input": {}},
    {"tool_name": "Bash", "tool_input": {"command": None}},
    {"tool_name": "Bash", "tool_input": {"command": ["git", "stash"]}},
    {"tool_name": "Bash"},
])
def test_bash_event_without_a_string_command_is_an_error(payload: dict) -> None:
    for fmt in ("claude-code", "codex"):
        with pytest.raises(ValueError, match="not a string"):
            ADAPTERS[fmt].extract(payload)


def test_cursor_shell_event_without_a_command_is_an_error() -> None:
    with pytest.raises(ValueError, match="not a string"):
        ADAPTERS["cursor"].extract({"hook_event_name": "beforeShellExecution", "cwd": "/tmp"})
    with pytest.raises(ValueError, match="not a string"):
        ADAPTERS["cursor"].extract({"hook_event_name": "beforeShellExecution", "command": 3})


def test_unrelated_tool_events_are_still_ignored() -> None:
    for fmt in ("claude-code", "codex"):
        assert ADAPTERS[fmt].extract({"tool_name": "Read", "tool_input": {"file_path": "x"}}) is None
        assert ADAPTERS[fmt].extract({}) is None
    assert ADAPTERS["cursor"].extract({}) is None
    assert ADAPTERS["cursor"].extract({"hook_event_name": "beforeSubmitPrompt", "prompt": "hi"}) is None


# --- B14 / question 4: a non-denial must not widen the harness's permissions ----

def test_claude_code_non_denials_carry_no_permission_decision() -> None:
    plain = ADAPTERS["claude-code"].on_allow(None)
    assert plain == (None, None, 0)
    out, err, code = ADAPTERS["claude-code"].on_allow("(would deny with another live session: x)")
    assert code == 0 and err is None
    hso = json.loads(out)["hookSpecificOutput"]
    assert "permissionDecision" not in hso and hso["additionalContext"].startswith("(would deny")


def test_codex_non_denials_stay_silent() -> None:
    assert ADAPTERS["codex"].on_allow(None) == (None, None, 0)
    assert ADAPTERS["codex"].on_allow("note") == (None, None, 0)


def test_cursor_non_denial_is_an_explicit_allow_pending_ide_confirmation() -> None:
    """Cursor fails open on empty output, so the answer stays `allow`; runbook §3 confirms its effect in a real IDE."""
    assert json.loads(ADAPTERS["cursor"].on_allow(None)[0]) == {"permission": "allow"}
    notes = ADAPTERS["cursor"].notes
    assert "Grok Build's CLI" in notes and "unverified" in notes and ".cursor/hooks.json" in notes


# --- B17: broad commit / add pathspecs ----------------------------------------

@pytest.mark.parametrize("command", BROAD_PATHSPECS)
def test_broad_pathspecs_are_refused(command: str) -> None:
    reason = g.classify(command)
    assert reason and "explicit repo-relative files" in reason, (command, reason)


@pytest.mark.parametrize("command", EXPLICIT_PATHSPECS)
def test_explicit_pathspecs_pass(command: str) -> None:
    assert g.classify(command) is None, command


# --- Gemini follow-ups: quoted eval, alias expansion vs tree scope -------------

@pytest.mark.parametrize("command, fragment", EVAL_FORMS)
def test_eval_is_judged_by_what_it_runs(command: str, fragment: str) -> None:
    reason = g.classify(command)
    assert reason and fragment in reason, (command, reason)


def test_eval_of_harmless_text_passes() -> None:
    assert g.classify('eval "echo hi"') is None
    assert g.classify("eval make test") is None


def test_repo_alias_naming_another_tree_counts_every_session(tmp_path: Path) -> None:
    """`alias.co = -C ../other checkout main` must not be scoped to the caller's worktree."""
    repo = make_review_repo(tmp_path)
    other = tmp_path / "elsewhere"
    other.mkdir()
    sp.start_session(repo, "alice", paths=["src"], worktree=other)
    assert g.decide(repo, "git checkout main", agent="me").allowed   # alice is in another tree
    subprocess.run(["git", "config", "alias.co", f"-C {other} checkout main"], cwd=repo, check=True)
    v = g.decide(repo, "git co", agent="me")
    assert not v.allowed and "live sessions: alice" in v.reason
