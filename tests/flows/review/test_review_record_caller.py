"""``review record`` files only under the caller's own model (M21.31, CR1).

The caller is a worker (``SPECY_ROAD_WORKER_ID``), one harness marker, or unidentified; an unidentified caller
attests with ``--filed-by-hand``, and the gate counts that record only signed or under
``policy.count_human_filed_reviews``. ``review delegate`` files through ``file_review`` and is not checked.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests.helpers import script_subprocess_env
from tests.support.same.run_review_cli_5df07e4aaa50 import run_review_cli
from tests.review_delegate_helpers import delegate_repo, handoff_status_node
from tests.support.review import make_review_repo, review_output, review_text, git

from specy_road.bundled_scripts import role_prompt
from specy_road.review_caller import HARNESS_MARKERS
from specy_road.review_files import review_path, reviews_dir
from specy_road.orchestration.workers.worker_state import create_record, record_path

pytestmark = pytest.mark.real_review_caller

OPUS, SOL = "claude-opus-5-5", "gpt-6.1-sol"
CLAUDE, CURSOR = {"CLAUDECODE": "1"}, {"CURSOR_AGENT": "1"}


def _roster(*, opus_pub: str | None = None, count_human: bool = False) -> str:
    key = f", public_key: \"{opus_pub}\"" if opus_pub else ""
    return ("version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
            f"  - {{id: {OPUS}, family: anthropic, roles: [reviewer], harness: claude-code{key}}}\n"
            f"  - {{id: {SOL}, family: openai, roles: [reviewer], harness: codex}}\n"
            f"policy: {{reviewers_required: 1, count_human_filed_reviews: {str(count_human).lower()}}}\n")


def _env(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> None:
    for _, var, _ in HARNESS_MARKERS:
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def _tree(repo: Path) -> list[tuple[str, bytes]]:
    root = reviews_dir(repo, "M1.1").parent
    return sorted((str(p), p.read_bytes() if p.is_file() else b"") for p in root.rglob("*")) if root.exists() else []


def _record(repo: Path, model: str, *extra: str, verdict: str = "pass", note_verdict: str = "pass") -> int:
    notes = repo.parent / f"notes-{model}.md"
    head = git(repo, "rev-parse", "HEAD")
    notes.write_text(review_text(head, model=model, verdict=note_verdict, commands_rerun=["pytest -q"]))
    return run_review_cli("review", "record", "M1.1", "--model", model, "--verdict", verdict, "--file",
                          str(notes), "--repo-root", str(repo), *extra)


def _worker(repo: Path, monkeypatch: pytest.MonkeyPatch, model: str) -> None:
    monkeypatch.setenv("SPECY_ROAD_WORKER_ID", create_record(repo, "M1.1", "cursor", model, repo).worker_id)


def _filed(repo: Path, model: str) -> dict:
    return yaml.safe_load(review_path(repo, "M1.1", model).read_text().split("---\n")[1])


@pytest.mark.parametrize("env, model, worker, says", [
    (CURSOR, OPUS, None, f"{OPUS} is a claude-code roster entry and this command runs under cursor"),   # CR1 r1
    (CURSOR, SOL, None, f"{SOL} is a codex roster entry and this command runs under cursor"),         # CR1 r3
    ({}, SOL, "composer-2.5", "runs under a worker of composer-2.5"),
    (CLAUDE, OPUS, "composer-2.5", "runs under a worker of composer-2.5"),   # the worker wins over its marker
    ({**CURSOR, **CLAUDE}, OPUS, None, "--filed-by-hand"),   # two markers: unidentified
    ({}, OPUS, None, "--filed-by-hand"),
])
def test_a_caller_that_is_not_the_model_is_refused_and_writes_nothing(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, env, model, worker, says) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, env)
    if worker:
        _worker(repo, monkeypatch, worker)
    before = _tree(repo)
    assert _record(repo, model) == 1
    err = capsys.readouterr().err
    assert says in err and "nothing was written" in err
    assert _tree(repo) == before


@pytest.mark.parametrize("worker_id, body", [("../w-1", None), ("w-0042", None), ("w-0042", b"{not: [yaml"),
                                             ("w-0042", b"- a list\n"), ("w-0042", b"\xff\xfe not utf-8\n"),
                                             ("w-0042", b"? [a, b]\n: c\n")])
def test_a_worker_id_that_does_not_resolve_is_refused_without_a_traceback(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, worker_id, body) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, CLAUDE)
    if body is not None:
        record_path(repo, worker_id).parent.mkdir(parents=True, exist_ok=True)
        record_path(repo, worker_id).write_bytes(body)
    monkeypatch.setenv("SPECY_ROAD_WORKER_ID", worker_id)
    before = _tree(repo)
    assert _record(repo, OPUS) == 1
    err = capsys.readouterr().err
    assert "SPECY_ROAD_WORKER_ID" in err and "Traceback" not in err
    assert _tree(repo) == before


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX FIFOs")
def test_a_fifo_worker_record_is_refused_at_once(tmp_path: Path) -> None:
    """A FIFO with no writer at ``work/.workers/<id>.yaml`` is refused, not waited on (M22.19)."""
    repo = make_review_repo(tmp_path, orchestration=_roster())
    record_path(repo, "w-0001").parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(record_path(repo, "w-0001"))
    notes = repo.parent / "notes.md"
    notes.write_text(review_text(git(repo, "rev-parse", "HEAD"), model=OPUS, commands_rerun=["pytest -q"]))
    env = {k: v for k, v in script_subprocess_env().items() if k not in {var for _, var, _ in HARNESS_MARKERS}}
    before = _tree(repo)
    done = subprocess.run([sys.executable, "-m", "specy_road.cli", "review", "record", "M1.1", "--model", OPUS,
                           "--verdict", "approve", "--file", str(notes), "--repo-root", str(repo)],
                          capture_output=True, text=True, timeout=5, env={**env, "SPECY_ROAD_WORKER_ID": "w-0001"})
    assert done.returncode == 1 and "not a regular file" in done.stderr and "Traceback" not in done.stderr
    assert _tree(repo) == before


@pytest.mark.parametrize("attest", ["", "   ", "\t", "me\nbecause", "me\n", "me\rbecause", "me\u2028because"])
def test_an_attestation_must_be_one_non_empty_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
                                                   attest: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, {})
    before = _tree(repo)
    assert _record(repo, OPUS, "--filed-by-hand", attest) == 1
    assert "--filed-by-hand takes one non-blank line" in capsys.readouterr().err
    assert _tree(repo) == before


@pytest.mark.parametrize("extra", [(), ("--filed-by-hand", "alice, pasted notes")])
def test_the_models_own_harness_files_and_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
                                                 extra) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, CLAUDE)
    assert _record(repo, OPUS, *extra) == 0
    assert {"filed_by_hand", "human_filed"}.isdisjoint(_filed(repo, OPUS))
    assert ("--filed-by-hand ignored" in capsys.readouterr().err) == bool(extra)
    assert handoff_status_node(repo, capsys)["policy_met"]


@pytest.mark.parametrize("values", [("", "old"), ("new", ""), ("same", "same")])
def test_filing_with_both_flags_writes_nothing(tmp_path: Path, values: tuple[str, str]) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    before = _tree(repo)
    assert _record(repo, OPUS, "--filed-by-hand", values[0], "--human-filed", values[1]) == 2
    assert _tree(repo) == before


def test_the_workers_own_model_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, CURSOR)   # a worker's model need not match its inherited marker's harness
    _worker(repo, monkeypatch, SOL)
    assert _record(repo, SOL) == 0
    assert handoff_status_node(repo, capsys)["policy_met"]


@pytest.mark.parametrize("attest", ["  alice, notes pasted from a claude.ai chat ", "Alice\tpasted independent review",
                                    "Zoë \x07 by hand", os.fsdecode(b"me \xff, by hand")])
@pytest.mark.parametrize("flag,key", [("--filed-by-hand", "count_unsigned_hand_filed_evidence"),
                                       ("--human-filed", "count_human_filed_reviews")])
@pytest.mark.parametrize("count_human", [False, True])
def test_a_hand_filed_record_counts_only_under_the_policy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
                                                         count_human: bool, attest: str, flag: str, key: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster(count_human=count_human).replace("count_human_filed_reviews", key))
    _env(monkeypatch, {})
    assert _record(repo, OPUS, flag, attest) == 0
    warnings = [line for line in capsys.readouterr().err.splitlines() if line.startswith("warning:")]
    assert len(warnings) == int(flag == "--human-filed")
    assert all("--filed-by-hand" in line and "the release after 0.3.1" in line for line in warnings)
    path = review_path(repo, "M1.1", OPUS)
    history, = (path.parent / "history").glob("*.md")
    assert path.read_bytes() == history.read_bytes()
    assert "human_filed" not in _filed(repo, OPUS)
    assert _filed(repo, OPUS)["filed_by_hand"] == attest.strip()
    run_review_cli("review", "status", "M1.1", "--json", "--repo-root", str(repo))
    status = capsys.readouterr()
    assert not status.err
    st = json.loads(status.out)["nodes"][0]
    assert all("count_human_filed_reviews" not in problem for problem in st["problems"])
    assert st["policy_met"] is count_human
    said = "filed by hand and unsigned; policy.count_unsigned_hand_filed_evidence is off"
    assert any(said in p for p in st["problems"]) is not count_human


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs OpenSSH ssh-keygen")
@pytest.mark.parametrize("flag", ["pass", "approve"])
@pytest.mark.parametrize("notes", ["pass", "approve"])
def test_a_signed_hand_filed_record_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys,
                                          flag: str, notes: str) -> None:
    key = tmp_path / "opus_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", OPUS, "-f", str(key)], check=True)
    repo = make_review_repo(tmp_path, orchestration=_roster(opus_pub=Path(f"{key}.pub").read_text().strip()))
    _env(monkeypatch, {})
    assert _record(repo, OPUS, "--filed-by-hand", "alice, by hand", "--sign-key", str(key),
                   verdict=flag, note_verdict=notes) == 0
    notices = capsys.readouterr().err.count("verdict 'approve' is deprecated")
    assert notices == int("approve" in (flag, notes))
    assert _filed(repo, OPUS)["verdict"] == "pass"
    assert _filed(repo, OPUS)["filed_by_hand"] == "alice, by hand"
    assert handoff_status_node(repo, capsys)["policy_met"]


# A codex harness: writes the verdict to its -o file, says it as its last message and ends the turn cleanly.
FAKE_CODEX = """#!{python}
import json, os, sys
argv = sys.argv[1:]
sys.stdin.read()
open(argv[argv.index("-o") + 1], "w").write(os.environ["FAKE_CODEX_ANSWER"])
print(json.dumps({{"type": "thread.started", "thread_id": "00000000-0000-4000-8000-000000000000"}}))
print(json.dumps({{"type": "item.completed",
                  "item": {{"type": "agent_message", "text": os.environ["FAKE_CODEX_ANSWER"]}}}}))
print(json.dumps({{"type": "turn.completed", "usage": {{}}}}), flush=True)
"""


@pytest.mark.slow
def test_review_delegate_from_a_cursor_coordinator_files_the_codex_reviewer_and_counts(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=_roster())
    reviews_dir(repo, "M1.1").mkdir(parents=True)
    (reviews_dir(repo, "M1.1") / "PACKET.md").write_text("# Review packet\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "codex").write_text(FAKE_CODEX.format(python=sys.executable))
    (bin_dir / "codex").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_CODEX_ANSWER", json.dumps(review_output(git(repo, "rev-parse", "HEAD"), model=SOL)))
    _env(monkeypatch, CURSOR)   # the coordinator runs under Cursor; the reviewer is a codex entry
    assert run_review_cli("review", "delegate", "M1.1", "--model", SOL, "--backoff", "0",
                          "--repo-root", str(repo)) == 0
    assert {"filed_by_hand", "human_filed"}.isdisjoint(_filed(repo, SOL))
    assert handoff_status_node(repo, capsys)["policy_met"]


def test_the_paste_prompt_keeps_the_plain_line_and_adds_the_human_sentence(tmp_path: Path) -> None:
    repo, _spec = delegate_repo(tmp_path)
    pasted = role_prompt.build_prompt(repo, "M1.1", role="reviewer", model="opus", read_back=False)[0]
    line = next(x for x in pasted.splitlines() if "`specy-road review record M1.1 --model opus" in x)
    assert "--filed-by-hand" not in line
    assert "A person filing an agent's verdict from a terminal with no harness marker adds `--filed-by-hand \"<who and why>\"`" \
        in pasted


# --- M16.8.43 A3: the direct-person check -------------------------------------------------------------------------

@pytest.mark.parametrize("env, refused", [
    ({}, None),                                                             # zero markers: a plain terminal
    (CLAUDE, "under harness claude-code"),
    ({**CLAUDE, **CURSOR}, "under claude-code, cursor"),                    # two markers: refused, unlike caller()
    ({"SPECY_ROAD_ORCHESTRATION_ROLE": "coordinator"}, "runs as an agent"),
    ({"SPECY_ROAD_ORCHESTRATION_ROLE": ""}, "runs as an agent"),
    ({"SPECY_ROAD_WORKER_ID": "w-0404"}, "names no readable worker record"),
    ("worker", f"under worker {OPUS}"),
], ids=["none", "one_marker", "two_markers", "coordinator_role", "empty_role", "unreadable_worker", "worker"])
def test_the_direct_person_check(tmp_path: Path, env, refused) -> None:
    from specy_road.review_caller import caller, direct_person_refusal

    repo = make_review_repo(tmp_path, orchestration=_roster())
    if env == "worker":
        env = {"SPECY_ROAD_WORKER_ID": create_record(repo, "M1.1", "cursor", OPUS, repo).worker_id}
    why = direct_person_refusal(repo, env)
    assert why is None if refused is None else refused in why
    if env == {**CLAUDE, **CURSOR}:
        assert caller(repo, env) is None   # hand-filing still treats two markers as unidentified


@pytest.mark.skipif(not hasattr(os, "openpty"), reason="requires a POSIX terminal")
@pytest.mark.parametrize("gate_met", [True, False], ids=["signoff", "settlement"])
@pytest.mark.parametrize("source", ["person", "pipe", "worker", "harness", "role"])
def test_direct_approval_requires_a_person_at_a_terminal(tmp_path, monkeypatch, capsys, gate_met, source):
    from specy_road import cli

    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, CLAUDE)
    if gate_met:
        assert _record(repo, OPUS) == 0
    (repo / "work").mkdir(exist_ok=True)
    (repo / "work" / "implementation-summary-M1.1.md").write_text("## Summary\nCompleted work.\n")
    _env(monkeypatch, {})
    monkeypatch.delenv("SPECY_ROAD_ORCHESTRATION_ROLE", raising=False)
    monkeypatch.delenv("SPECY_ROAD_WORKER_ID", raising=False)
    if source == "worker":
        _worker(repo, monkeypatch, OPUS)
    if source == "role":
        monkeypatch.setenv("SPECY_ROAD_ORCHESTRATION_ROLE", "coordinator")
    if source == "harness":
        _env(monkeypatch, CLAUDE)
    before = git(repo, "show-ref")
    if source == "pipe":
        reader, writer = os.pipe()
    else:
        writer, reader = os.openpty()
    try:
        os.write(writer, b"y" if gate_met else b"accept I accept the missing review\n")
        with os.fdopen(reader, "r") as stream:
            monkeypatch.setattr(sys, "stdin", stream)
            code = cli.run(["approve-implementation", "M1.1", "--repo-root", str(repo)])
    finally:
        os.close(writer)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    if source == "person":
        assert code == 0, output
        assert ("a person signed off" if gate_met else "approved (person decision") in output
        assert ("leaf-signoff" if gate_met else "leaf-outcome") in git(repo, "show", "dev:roadmap/decisions.yaml")
        assert "implementation_review: approved" in git(repo, "show", "HEAD:roadmap/registry.yaml")
    else:
        assert code == 1, output
        assert "--quote" in output or "--delegated-mark-for-closure" in output
        assert git(repo, "show-ref") == before


@pytest.mark.parametrize("replies,expected", [
    (["yes", "q"], 0), (["q", "yes"], 0), (["", "decline"], 0),
    (["q", "EOF"], 0), (["EOF"], 1), (["yes", "invalid"], 1), (["invalid", "yes"], 1),
])
def test_independent_approval_groups_report_each_result(tmp_path, monkeypatch, capsys, replies, expected):
    from specy_road import cli
    from tests.support.review import NODE, commit_file

    repo = make_review_repo(tmp_path, orchestration=_roster())
    _env(monkeypatch, CLAUDE)
    assert _record(repo, OPUS) == 0
    _env(monkeypatch, {})
    git(repo, "checkout", "-q", "dev")
    rel = "roadmap/phases/M1.json"
    graph = json.loads((repo / rel).read_text())
    graph["nodes"].append({**NODE, "id": "M1.2", "node_key": "22222222-2222-5222-8222-222222222222",
                           "codename": "other", "sibling_order": 2})
    commit_file(repo, rel, json.dumps(graph), "Add another leaf")
    registry = yaml.safe_load((repo / "roadmap/registry.yaml").read_text())
    registry["entries"].append({**registry["entries"][0], "codename": "other", "node_id": "M1.2",
                                 "branch": "feature/rm-other"})
    commit_file(repo, "roadmap/registry.yaml", yaml.safe_dump(registry), "chore(rm-other): register as in-progress")
    for nid, branch in [("M1.1", "thing"), ("M1.2", "other")]:
        worktree = tmp_path / branch
        args = ["-b", "feature/rm-other", str(worktree), "dev"] if branch == "other" else [str(worktree), "feature/rm-thing"]
        git(repo, "worktree", "add", "-q", *args)
        if branch == "other":
            commit_file(worktree, "src/other.py", "answer = 42", "Implement other leaf")
        (worktree / "work").mkdir(exist_ok=True)
        (worktree / "work" / f"implementation-summary-{nid}.md").write_text("## Summary\nImplemented.\n")
    capsys.readouterr()
    cli.run(["review", "status", "M1.1", "M1.2", "--json", "--repo-root", str(repo)])
    groups = json.loads(capsys.readouterr().out)["groups"]
    assert len(groups) == 2
    ids = [g["request"]["items"][0]["material"]["node"] for g in groups]
    answers = iter(replies)

    def respond(prompt):
        response = next(answers)
        if response == "EOF":
            raise EOFError
        if response == "yes":
            return "y" if "Sign off" in prompt else "accept I accept the shortfall"
        return response

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", respond)
    assert cli.run(["approve-implementation", *ids, "--repo-root", str(repo)]) == expected
    captured = capsys.readouterr()
    output = captured.out + captured.err
    from specy_road.orchestration.records.decisions import committed_decisions
    written = [entry["node"] for entry in committed_decisions(repo, "dev")["entries"]]
    assert written == [nid for nid, reply in zip(ids, replies) if reply == "yes"]
    for index, nid in enumerate(ids):
        if index == len(replies):
            assert f"{nid}: not confirmed" in output
        elif replies[index] in {"", "q", "decline", "EOF"}:
            assert f"{nid}: cancelled" in output
        elif replies[index] == "yes":
            assert f"{nid}: stamped" in output
        else:
            assert nid in output and "expected" in output
