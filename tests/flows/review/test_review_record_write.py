"""M8.3: reviewer runs are read-only and specy-road files the review record from their final JSON."""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from tests.support.same.run_review_cli_5df07e4aaa50 import run_review_cli
from tests.review_delegate_helpers import (
    FAKE_AGY,
    FAKE_CODEX,
    delegate_repo,
    delegate_roster,
    fake_calls,
    fake_prompts,
    fake_reviewer_run,
    set_steps,
    strict_problems,
    verdict_step,
    wrote_paths,
)
from tests.support.review import (
    NODE,
    commit_file,
    make_review_repo,
    review_output,
    review_text,
    git,
)
from tests.support.cli import run_main
from tests.support.extracted.review_signing import roster as signing_roster
from tests.support.same.key_5acf3bfe8b72 import key as signing_key

from specy_road import review_files as rf
from specy_road.bundled_scripts import review_cli, role_prompt
from specy_road.orchestration.model_profiles import load_profile
from specy_road.review_delegate import DelegateError, delegate, load_run
from specy_road.review_gate import evaluate_gate
from specy_road.review_record_write import (file_review, output_schema, review_run_lock, reviewer_env, snapshot,
                                            strict_schema, written)
from specy_road.review_rejected import rejected_path
from specy_road.review_signing import notes_digest
from specy_road.orchestration.workers.worker_adapter_base import file_instruction
from specy_road.orchestration.workers.worker_adapter_codex import profile_home
from specy_road.orchestration.workers.worker_adapters import (
    Codex,
    Cursor,
    Unsupported,
    reviewer_cli,
)
from tests.support.extracted.review_record_write import GENERIC

def _record(repo: Path) -> Path:
    return rf.review_path(repo, "M1.1", "opus")


# --- A2: the tripwire (git status of the leaf worktree; the hand-off directory by content hash) ----------------------

@pytest.mark.parametrize("rel", [
    "src/a.py",                                         # a changed tracked file
    "new.txt",                                          # a new untracked file
    "work/unrelated-output.txt",                        # a new untracked file in the project's work/
    "work/reviews/M1.1/scratch.md",                     # a new file in the (git-ignored) hand-off directory
    "work/reviews/M1.1/review-output.schema.json",      # the schema specy-road wrote before the run, changed
    "work/reviews/M1.1/PACKET.md",                      # the packet, changed
])
def test_a_write_the_tripwire_sees_is_a_review_failure_and_files_nothing(tmp_path: Path, rel: str) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {**verdict_step(repo), "write": {"path": str(repo / rel), "text": "x = 2\n"}})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert run["state"] == "incomplete" and run["outcome"] == "review_failure"
    assert wrote_paths(run["reason"]) == [rel]
    assert not _record(repo).exists()                                 # the verdict in its output is not filed


@pytest.mark.slow
@pytest.mark.parametrize("name", ["notes-opus.md", "RUN-opus.json", ".review-run.lock"])
def test_the_notes_and_specy_roads_own_run_files_are_not_the_reviewers_writes(tmp_path: Path, name: str) -> None:
    repo, spec = delegate_repo(tmp_path)
    path = rf.reviews_dir(repo, "M1.1") / name
    set_steps(repo, spec, {**verdict_step(repo), "write": {"path": str(path), "text": "{}\n"}})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert run["outcome"] == "recorded", run["reason"]


@pytest.mark.slow
def test_a_run_that_files_its_own_record_is_a_review_failure_and_the_record_is_put_back(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, verdict_step(repo, "block"))
    assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["state"] == "complete"
    filed = _record(repo).read_bytes()
    commit_file(repo, "src/a.py", "print('fixed')\n", "fix")
    approve = review_output(git(repo, "rev-parse", "HEAD"), model="opus")
    text = "---\n" + json.dumps({k: v for k, v in approve.items() if k != "notes"}) + "\n---\nmine\n"
    set_steps(repo, spec, {**verdict_step(repo), "write": {"path": str(_record(repo)), "text": text}})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert run["outcome"] == "review_failure" and "REVIEW-opus.md" in run["reason"]
    assert _record(repo).read_bytes() == filed                        # the earlier block, not the self-filed approve


def test_the_tripwire_compares_git_status_entries_and_hand_off_files_by_content(tmp_path: Path) -> None:
    """The exact rules: a status entry new, or with another code or content; a hand-off file added, removed or
    changed, but the notes and run files. A file already dirty before the run counts when it changes again."""
    repo = make_review_repo(tmp_path)
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True, exist_ok=True)
    (repo / "src" / "a.py").write_text("dirty before the run\n")
    (repo / "untracked.txt").write_text("before\n")
    (reviews / "PACKET.md").write_text("packet\n")
    before = snapshot(repo, reviews, "opus")
    assert written(before, snapshot(repo, reviews, "opus", before)) == []
    for name in ("RUN-opus.log", "RUN-opus.json", "notes-opus.md", ".review-run.lock"):
        (reviews / name).write_text("specy-road's\n")
    assert written(before, snapshot(repo, reviews, "opus", before)) == []
    (repo / "src" / "a.py").write_text("dirty, then changed by the reviewer\n")
    (repo / "untracked.txt").write_text("after\n")
    (reviews / "PACKET.md").unlink()
    (reviews / "RUN-sol.log").write_text("not this run's\n")
    assert written(before, snapshot(repo, reviews, "opus", before)) == [
        "src/a.py", "untracked.txt", "work/reviews/M1.1/PACKET.md", "work/reviews/M1.1/RUN-sol.log"]


def test_the_reviewer_process_writes_no_bytecode_or_pytest_cache() -> None:
    env = reviewer_env({"PYTEST_ADDOPTS": "-q"})
    assert env["PYTHONDONTWRITEBYTECODE"] == "1" and env["PYTEST_ADDOPTS"] == "-q -p no:cacheprovider"
    assert env["GIT_OPTIONAL_LOCKS"] == "0"                                  # no index.lock from a read-only git status
    assert reviewer_env(env) == env


# --- A3: missing or malformed output is a rerun request (end to end; the per-row table is test_review_answer) --------

UNFINISHED = "the final message ends inside an unfinished JSON object"
SCHEMA = "does not match the review output schema"
CUT = "is not one JSON object (a cut-off or stray line)"


@pytest.mark.slow
@pytest.mark.parametrize("raw,why", [
    ('{"verdict": "approve", "commit": ', UNFINISHED),
    ('{"verdict": "approve"}', SCHEMA),
    ("Verdict:\nVERDICT", None),                          # prose before the object: the object is filed (M21.25)
    ("```json\nVERDICT\n```", "the final message does not end with a JSON object"),   # a fenced object
    ("VERDICT\n{}", SCHEMA),                              # two objects: the last is the answer
    ("[\nVERDICT\n]", "the final message holds no JSON object"),                      # inside an array
    ('{"wrapper": "draft", "review":\nVERDICT', UNFINISHED),  # nested in an unterminated outer object
])
def test_malformed_output_is_a_rerun_request_never_a_verdict(tmp_path: Path, raw: str, why: str | None) -> None:
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"raw": raw.replace("VERDICT", json.dumps(verdict_step(repo)["answer"]))})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    if why is None:
        assert run["state"] == "complete" and run["outcome"] == "recorded", run["reason"]
        assert _record(repo).exists()
        return
    assert run["state"] == "incomplete" and run["outcome"] == "rerun"
    assert run["reason"].startswith("rerun requested: ") and why in run["reason"]
    assert not _record(repo).exists()


def test_output_review_record_refuses_is_a_rerun_request(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    stale = review_output(git(repo, "rev-parse", "HEAD~1"), model="opus")   # not the commit under review
    set_steps(repo, spec, {"answer": stale})
    run = delegate(repo, "M1.1", "opus", sleep=lambda s: None)
    assert run["outcome"] == "rerun" and "review record refused the output" in run["reason"]
    assert "Re-review the current commit" in run["reason"] and not _record(repo).exists()


@pytest.mark.slow
def test_an_answer_with_null_optional_fields_files_the_same_record_as_one_without(tmp_path: Path) -> None:
    repo, spec = delegate_repo(tmp_path)
    plain = verdict_step(repo)["answer"]
    nulls = {**plain, "toolkit_version": None, "model_version": None, "delta_from": None, "verify_pre_existing": None}
    texts = []
    for answer in (plain, nulls):
        set_steps(repo, spec, {"answer": answer})
        assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["outcome"] == "recorded"
        texts.append(_record(repo).read_text(encoding="utf-8"))
    assert texts[0] == texts[1] and "null" not in texts[1]
    set_steps(repo, spec, {"answer": {**plain, "commit": None}})              # a required field stays required
    assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["outcome"] == "rerun"


@pytest.mark.slow
def test_a_valid_result_then_a_truncated_result_line_is_a_rerun_through_the_cli(tmp_path: Path, capsys) -> None:
    """Sol F2: a schema-valid result event, then ``{"type":"result","result":`` before exit 0. The truncated line
    is inside the final turn, so the earlier result never stands in."""
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {**verdict_step(repo), "after": '{"type":"result","result":'})
    with pytest.raises(SystemExit) as e:
        review_cli.main(["review", "delegate", "M1.1", "--model", "opus", "--backoff", "0", "--json",
                         "--repo-root", str(repo)])
    run = json.loads(capsys.readouterr().out)
    assert e.value.code == 1 and run["state"] == "incomplete" and run["outcome"] == "rerun"
    assert CUT in run["reason"] and not _record(repo).exists()
    set_steps(repo, spec, verdict_step(repo))                                 # the same result alone is filed
    assert delegate(repo, "M1.1", "opus", sleep=lambda s: None)["outcome"] == "recorded"


# --- A1: the prompt asks for the object; the schema is the record's -----------------------------------------------

def test_the_output_schema_is_the_record_schema_less_what_specy_road_fills() -> None:
    record = json.loads((Path(rf.__file__).parent / "schemas" / "review-record.schema.json").read_text())
    schema = output_schema()
    assert set(schema["properties"]) == set(record["properties"]) - {
        "family", "independence", "notes_sha256", "signature", "launch_mode", "sibling_heads", "harness_model",
        "model_mismatch", "human_filed", "filed_by_hand", "sibling_checkout"} | {"notes"}
    assert schema["required"] == [*record["required"], "notes"] and schema["additionalProperties"] is False


def test_a_pasted_reviewer_prompt_asks_for_the_object_and_still_files_by_hand(tmp_path: Path) -> None:
    repo, _spec = delegate_repo(tmp_path)
    pasted = role_prompt.build_prompt(repo, "M1.1", role="reviewer", model="opus", read_back=False)[0]
    read_back = role_prompt.build_prompt(repo, "M1.1", role="reviewer", model="opus")[0]
    assert pasted.rstrip().endswith("```") and "## Your final message: one JSON object" in pasted
    assert "you still file the record yourself" in pasted and "specy-road files your record" not in pasted
    assert "**specy-road files your record.**" in read_back and "## Your final message" in read_back


# --- A5: Cursor and Codex reviewer commands ------------------------------------------------------------------------

def test_cursor_reviewer_runs_ask_mode_without_force(tmp_path: Path) -> None:
    prompt = tmp_path / "p.md"
    prompt.write_text("review it")
    fresh = Cursor().reviewer_launch(prompt, "gpt-6.1-sol", tmp_path, schema=tmp_path / "s.json")
    told = file_instruction(prompt.resolve())   # M15.9 A1: the prompt file is named, its text never on argv
    assert fresh.argv == ["agent", "-p", "--output-format", "stream-json", "--mode", "ask", "--trust",
                          "--model", "gpt-6.1-sol", told] and fresh.session_id is None
    resumed = Cursor().reviewer_launch(prompt, None, tmp_path, session=("s1", True))
    assert resumed.argv == ["agent", "-p", "--resume", "s1", "--output-format", "stream-json", "--mode", "ask",
                            "--trust", told] and resumed.session_id == "s1"
    assert "--force" not in Cursor().launch(prompt, tmp_path, None, None).argv          # executors: sandboxed
    assert "--force" in Cursor().launch(prompt, tmp_path, None, None, force=True).argv  # unless the roster opts in


def test_codex_reviewer_runs_read_only_with_the_output_schema(tmp_path: Path) -> None:
    prompt, schema, out = tmp_path / "p.md", tmp_path / "s.json", tmp_path / "OUTPUT-sol.json"
    prompt.write_text("review it")
    fresh = Codex().reviewer_launch(prompt, "gpt-6.1-sol", tmp_path, "high", schema=schema, output=out)
    memory = ["-c", "features.memories=false", "-c", "memories.use_memories=false",
              "-c", "memories.generate_memories=false"]
    assert fresh.argv == ["codex", "exec", "--json", "-m", "gpt-6.1-sol", "-c", "model_reasoning_effort=high",
                          "-c", "sandbox_mode=read-only", "-c", "approval_policy=never", *memory,
                          "--output-schema", str(schema), "-o", str(out), "-"]
    assert fresh.env == {"CODEX_HOME": str(profile_home("gpt-6.1-sol"))}
    assert fresh.stdin == "review it"
    resumed = Codex().reviewer_launch(prompt, "gpt-6.1-sol", tmp_path, session=("t1", True), schema=schema, output=out)
    assert resumed.argv == ["codex", "exec", "resume", "--json", "-m", "gpt-6.1-sol", "-c", "sandbox_mode=read-only",
                            "-c", "approval_policy=never", *memory, "t1", "-"]
    assert resumed.env == {"CODEX_HOME": str(profile_home("gpt-6.1-sol"))}


@pytest.mark.slow
def test_a_codex_review_delegate_files_the_verdict_from_its_output_file(tmp_path: Path, monkeypatch) -> None:
    repo = make_review_repo(tmp_path, orchestration=(
        "version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
        "  - {id: sol, family: openai, roles: [reviewer], harness: codex}\n"))
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    (reviews / "PACKET.md").write_text("# Review packet\n")
    bin_dir, spec = tmp_path / "bin", tmp_path / "codex-spec.json"
    bin_dir.mkdir()
    script = FAKE_CODEX.format(python=sys.executable).replace(
        'open(spec["calls"], "w").write(json.dumps(sys.argv[1:]))',
        'open(spec["calls"], "w").write(json.dumps({"argv": sys.argv[1:], '
        '"CODEX_HOME": os.environ.get("CODEX_HOME")}))')
    (bin_dir / "codex").write_text(script)
    (bin_dir / "codex").chmod(0o755)
    spec.write_text(json.dumps({"calls": str(tmp_path / "codex-calls.json"),
                                "answer": review_output(git(repo, "rev-parse", "HEAD"), model="sol")}))
    user_home = tmp_path / "user-codex"
    user_home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(user_home))   # the caller's home: the launch must replace it
    monkeypatch.setenv("FAKE_CODEX_SPEC", str(spec))
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    run = delegate(repo, "M1.1", "sol", sleep=lambda s: None)
    assert run["state"] == "complete" and run["outcome"] == "recorded", run["reason"]
    seen = json.loads((tmp_path / "codex-calls.json").read_text())
    argv = seen["argv"]
    assert seen["CODEX_HOME"] == str(profile_home("sol"))
    for flag in ("features.memories=false", "memories.use_memories=false", "memories.generate_memories=false"):
        assert argv[argv.index(flag) - 1] == "-c"
    assert "sandbox_mode=read-only" in argv and "--force" not in argv
    schema = json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text())
    assert strict_problems(schema) == []                                    # OpenAI strict mode accepts it
    assert list(schema["properties"]["acceptance"]["properties"]) == ["A1", "A2"]   # the leaf's ids
    out = Path(argv[argv.index("-o") + 1])                                  # a private scratch file, removed after
    assert repo not in out.parents and reviews not in out.parents and not out.exists()
    rec = rf.load_review(rf.review_path(repo, "M1.1", "sol"), ["A1", "A2"])
    assert rec.ok and rec.data["verdict"] == "pass" and rec.data["launch_mode"] == "full"


def test_prompt_channel_cli_runs_a_cursor_reviewer_read_only_and_files_its_answer(tmp_path: Path, monkeypatch) -> None:
    repo = make_review_repo(tmp_path, orchestration=(
        "version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
        "  - {id: comp, family: cursor, roles: [reviewer], harness: cursor}\n"))
    rf.reviews_dir(repo, "M1.1").mkdir(parents=True)
    (rf.reviews_dir(repo, "M1.1") / "PACKET.md").write_text("# Review packet\n")
    answer = review_output(git(repo, "rev-parse", "HEAD"), model="comp")
    answer["command_evidence"] = [
        {"kind": "inspection", "description": "Read packet"},
        {"kind": "attempted", "command": "pytest", "reason": "Shell refused"},
        {"kind": "executed", "command": "pytest -q", "exit_code": 7},
    ]
    calls = fake_reviewer_run(monkeypatch, [json.dumps({"type": "result", "subtype": "success",
                                                        "result": json.dumps(answer)})])
    assert run_main(role_prompt, "M1.1", "--model", "comp", "--role", "reviewer", "--channel", "cli", "--run",
                    "--repo-root", str(repo)) == 0
    call = next(c for c in calls if list(c["cmd"][:2]) == ["agent", "-p"])   # the reviewer launch, by its argv
    assert call["cmd"][:7] == ["agent", "-p", "--output-format", "stream-json", "--mode", "ask", "--trust"]
    prompt = repo / "work" / "prompt-M1.1-reviewer-comp.md"   # M15.9 A1: named on argv, its text in the file
    assert "--force" not in call["cmd"] and call["cmd"][-1] == file_instruction(prompt.resolve())
    assert "**specy-road files your record.**" in prompt.read_text(encoding="utf-8")
    record = rf.load_review(rf.review_path(repo, "M1.1", "comp"), ["A1", "A2"])
    assert record.ok and record.data["command_evidence"] == answer["command_evidence"]


# --- custom reviewer commands: captured, write-checked and filed too ------------------------------------------------



@pytest.mark.slow
@pytest.mark.parametrize("writes", [False, True])
def test_prompt_channel_cli_captures_a_custom_reviewer_command_and_checks_its_writes(tmp_path: Path, capsys,
                                                                                     writes: bool) -> None:
    repo, spec = delegate_repo(tmp_path, GENERIC)
    step = {**verdict_step(repo, model="gem"), "plain": True}
    set_steps(repo, spec, {**step, "write": {"path": str(repo / "work" / "out.txt"), "text": "x"}} if writes else step)
    rc = run_main(role_prompt, "M1.1", "--model", "gem", "--role", "reviewer", "--channel", "cli", "--run",
                  "--repo-root", str(repo))
    err = capsys.readouterr().err
    assert (rc, rf.review_path(repo, "M1.1", "gem").exists()) == ((1, False) if writes else (0, True))
    failure = next((line for line in err.splitlines() if line.startswith("review_failure: ")), "")
    assert bool(failure) is writes and (not writes or wrote_paths(failure) == ["work/out.txt"])
    prompt = (repo / "work" / "prompt-M1.1-reviewer-gem.md").read_text()
    assert "**specy-road files your record.**" in prompt


@pytest.mark.slow
@pytest.mark.parametrize("harness", ["codex", "cursor"])
def test_a_plain_text_wrapper_on_a_codex_or_cursor_entry_is_filed_from_its_final_message(tmp_path: Path, capsys,
                                                                                          harness: str) -> None:
    """The roster shape of a wrapper script as `channels.cli` (`codex exec … "<prompt>"`, `agent -p --output-format
    text`): no event stream, so the final message's JSON object is the answer."""
    repo, spec = delegate_repo(tmp_path, GENERIC.replace("harness: generic", f"harness: {harness}"))
    set_steps(repo, spec, {**verdict_step(repo, model="gem"), "plain": True})
    assert run_main(role_prompt, "M1.1", "--model", "gem", "--role", "reviewer", "--channel", "cli", "--run",
                    "--repo-root", str(repo)) == 0
    assert rf.load_review(rf.review_path(repo, "M1.1", "gem"), ["A1", "A2"]).ok
    run = json.loads((rf.reviews_dir(repo, "M1.1") / "RUN-gem.json").read_text())
    assert run["source"] == "prompt-cli" and run["state"] == "complete" and not run["events"]   # M11.72's record


# --- A1: Antigravity (agy, a generic harness) gets --json-schema from the adapter -------------------------------------

def test_agy_reviewer_commands_get_the_schema_and_read_only_flags(tmp_path: Path) -> None:
    schema = tmp_path / "review-output.schema.json"
    assert reviewer_cli('agy -p "<prompt>" --model g', schema) == (
        f'agy --json-schema {schema} --output-format json --sandbox --print-timeout 30m -p "<prompt>" --model g')
    kept = reviewer_cli("agy --json-schema=s.json --output-format stream-json --sandbox --print-timeout 1h -p x", schema)
    assert kept == "agy --json-schema=s.json --output-format stream-json --sandbox --print-timeout 1h -p x"
    assert reviewer_cli("/opt/bin/agy -p x", schema).startswith(f"/opt/bin/agy --json-schema {schema} ")
    assert reviewer_cli('wrapper agy -p "<prompt>"', schema) == 'wrapper agy -p "<prompt>"'
    with pytest.raises(Unsupported, match="--dangerously-skip-permissions"):
        reviewer_cli("agy -p x --dangerously-skip-permissions", schema)


def test_the_shipped_agy_profile_gets_only_the_flags_it_lacks_as_a_reviewer(tmp_path: Path) -> None:
    profile = load_profile(Path(rf.__file__).parent / "templates" / "project" / "model-profiles" / "google-antigravity"
                           / "agy-gemini-4-argon-high.md")
    schema = tmp_path / "review-output.schema.json"
    cli = reviewer_cli(profile.cli(), schema)
    assert cli == profile.cli().replace("agy ", f"agy --json-schema {schema} --sandbox ", 1)   # keeps json and 60m


@pytest.mark.slow
@pytest.mark.parametrize("bin_name,program", [
    ("bin", lambda b: "agy"),                                          # found on PATH
    ("tools with spaces", lambda b: f'"{b}/agy"'),                     # a quoted path with spaces stays one word
    ("tools with spaces", lambda b: f"'{b}/agy'"),
    ("tools with spaces", lambda b: f"{b}/agy".replace(" ", "\\ ")),
], ids=["on-path", "double-quoted", "single-quoted", "backslash-escaped"])
def test_an_antigravity_review_delegate_passes_json_schema_and_files_structured_output(tmp_path: Path, monkeypatch,
                                                                                       bin_name: str,
                                                                                       program) -> None:
    bin_dir, spec = tmp_path / bin_name, tmp_path / "agy-spec.json"
    cli = f'{program(bin_dir)} -p "<prompt>"'.replace("'", "''")      # in a single-quoted YAML string
    repo = make_review_repo(tmp_path, orchestration=GENERIC.replace("{fake} {prompt}", cli))
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    (reviews / "PACKET.md").write_text("# Review packet\n")
    bin_dir.mkdir()
    (bin_dir / "agy").write_text(FAKE_AGY.format(python=sys.executable))
    (bin_dir / "agy").chmod(0o755)
    spec.write_text(json.dumps({"calls": str(tmp_path / "agy-calls.json"),
                                "answer": review_output(git(repo, "rev-parse", "HEAD"), model="gem")}))
    monkeypatch.setenv("FAKE_AGY_SPEC", str(spec))
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    run = delegate(repo, "M1.1", "gem", sleep=lambda s: None)
    assert run["state"] == "complete" and run["outcome"] == "recorded", run["reason"]
    argv = json.loads((tmp_path / "agy-calls.json").read_text())
    assert argv[:7] == ["--json-schema", str(reviews / "review-output.schema.json"), "--output-format", "json",
                        "--sandbox", "--print-timeout", "30m"]
    assert json.loads((reviews / "review-output.schema.json").read_text())["title"] == "specy-road reviewer output"


# --- M22.62: empty notes, and a notes body another model already filed at this commit -------------------------------

_TWO = (
    "version: 1\nroster:\n"
    "  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
    "  - {id: opus, family: anthropic, roles: [reviewer]}\n"
    "  - {id: sol, family: openai, roles: [reviewer]}\n"
)
_BODY = "Reviewed the diff.\n"
_FIND_A = {"correctness": ["the empty case"], "regression": [], "boundary": [], "test_integrity": []}
_FIND_B = {"correctness": ["the shared case"], "regression": [], "boundary": [], "test_integrity": []}


def _submit(repo: Path, model: str, body: str, **extra) -> int:
    """``review record`` for ``model`` at HEAD; ``body`` is the notes below the front matter, with no notes key."""
    verdict = str(extra.pop("verdict", "approve"))
    text = review_text(git(repo, "rev-parse", "HEAD"), model=model, verdict=verdict, **extra)
    front, _old = text.rsplit("---\n", 1)
    path = repo.parent / f"{model}-notes.md"
    path.write_text(front + "---\n" + body, encoding="utf-8")
    return run_review_cli("review", "record", "M1.1", "--model", model, "--verdict", verdict, "--file", str(path),
                          "--repo-root", str(repo))


@pytest.mark.parametrize("flag", ["--human-filed", "--filed-by-hand"])
def test_only_the_filing_option_supplies_the_attestation(tmp_path: Path, flag: str) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    notes = tmp_path / "agent.md"
    notes.write_text(review_text(git(repo, "rev-parse", "HEAD"), model="opus",
                                 sibling_heads={"app": "deadcafe"}, sibling_checkout={"kind": "fake"},
                                 human_filed=None, filed_by_hand={"unexpected": "type"}))
    args = ("review", "record", "M1.1", "--model", "opus", "--verdict", "approve", "--file", str(notes),
            "--repo-root", str(repo))
    assert run_review_cli(*args, flag, "  Transcribed agent notes  ") == 0
    stored = rf.load_review(rf.review_path(repo, "M1.1", "opus"))
    assert stored.ok and stored.data["filed_by_hand"] == "Transcribed agent notes"
    assert "human_filed" not in stored.data
    assert stored.data["sibling_checkout"] == {"kind": "main"}
    assert "sibling_heads" not in stored.data


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs OpenSSH ssh-keygen")
def test_signed_checkout_binding_verifies_from_either_checkout(tmp_path: Path) -> None:
    key, public = signing_key(tmp_path, "opus")
    repo = make_review_repo(tmp_path, orchestration=signing_roster(public))
    leaf = tmp_path / "linked"
    git(repo, "worktree", "add", "--detach", str(leaf))
    head = git(leaf, "rev-parse", "HEAD")
    notes = tmp_path / "notes.md"
    notes.write_text(review_text(head, model="opus"))
    assert run_review_cli("review", "record", "M1.1", "--model", "opus", "--verdict", "pass",
                          "--file", str(notes), "--repo-root", str(leaf), "--sign-key", str(key)) == 0
    path = rf.review_path(repo, "M1.1", "opus")
    stored = rf.load_review(path)
    assert stored.data["sibling_checkout"] == {"kind": "linked", "id": leaf.name}
    for checkout in (repo, leaf):
        assert evaluate_gate(checkout, NODE, head).passed
    stored.data["sibling_checkout"] = {"kind": "main"}
    path.write_text(rf.render_front_matter(stored.data, stored.body))
    for checkout in (repo, leaf):
        gate = evaluate_gate(checkout, NODE, head)
        assert not gate.passed and "does not verify" in gate.ineligible[0][1]
    for malformed in ("../other", "C:\\other", "invalid\0id"):
        stored.data["sibling_checkout"] = {"kind": "linked", "id": malformed}
        path.write_text(rf.render_front_matter(stored.data, stored.body))
        assert not rf.load_review(path).ok


def _says_empty(text: str) -> None:
    assert "body below the front matter" in text and "notes_sha256 covers only" in text


def _says_shared(text: str) -> None:
    assert "opus" in text and "sol" in text
    assert "same notes body after normalisation" in text
    assert "findings and commands_rerun are not in the digest" in text
    assert "notes template" in text and "own notes" in text
    assert "copied" not in text.lower()


@pytest.mark.parametrize("body", ["", "\n\n", "   \n", " \n\t \n"])
def test_review_record_refuses_an_empty_or_whitespace_notes_body(tmp_path: Path, body: str, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", body) == 1
    err = capsys.readouterr().err
    _says_empty(err)
    _says_empty(rejected_path(rf.reviews_dir(repo, "M1.1"), "opus").read_text(encoding="utf-8"))
    assert not rf.review_path(repo, "M1.1", "opus").exists()


def test_file_review_refuses_whitespace_only_notes_as_a_rerun(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    answer = review_output(git(repo, "rev-parse", "HEAD"), model="opus")
    answer["notes"] = " \n\t "
    before = snapshot(repo, reviews, "opus")
    outcome = file_review(repo, "M1.1", "opus", reviews, answer=answer, before=before,
                          after=snapshot(repo, reviews, "opus", like=before))
    assert outcome.state == "rerun", outcome.reason
    _says_empty(outcome.refusal)
    assert not rf.review_path(repo, "M1.1", "opus").exists()
    assert rejected_path(reviews, "opus").is_file()


@pytest.mark.parametrize("body", [_BODY, _BODY.replace("\n", "\r\n"), _BODY + " \n\n  \n"])
def test_review_record_refuses_another_models_matching_notes_body(tmp_path: Path, body: str, capsys) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    capsys.readouterr()
    assert _submit(repo, "sol", body, verdict="block", findings=_FIND_B, commands_rerun=["pytest -n 4"]) == 1
    err = capsys.readouterr().err
    marker = rejected_path(rf.reviews_dir(repo, "M1.1"), "sol").read_text(encoding="utf-8")
    _says_shared(err)
    _says_shared(marker)
    assert rf.review_path(repo, "M1.1", "opus").is_file()
    assert not rf.review_path(repo, "M1.1", "sol").exists()


def test_a_matching_body_is_refused_when_the_stored_notes_sha256_differs(tmp_path: Path, capsys) -> None:
    """The digest is taken again from the stored body; a stale notes_sha256 field is not the candidate."""
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    path = rf.review_path(repo, "M1.1", "opus")
    lines = path.read_text(encoding="utf-8").splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("notes_sha256: "))
    lines[index] = "notes_sha256: " + "ab" * 32
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    capsys.readouterr()
    assert _submit(repo, "sol", _BODY, verdict="block", findings=_FIND_B, commands_rerun=["pytest -n 4"]) == 1
    _says_shared(capsys.readouterr().err)


def test_one_changed_word_in_the_notes_body_is_filed(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    assert _submit(repo, "sol", "Reviewed the patch.\n", verdict="block", findings=_FIND_B,
                   commands_rerun=["pytest -n 4"]) == 0
    assert rf.load_review(rf.review_path(repo, "M1.1", "sol")).ok


def test_the_same_model_refiles_its_own_notes_body(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    assert rf.review_path(repo, "M1.1", "opus").is_file()
    assert not rejected_path(rf.reviews_dir(repo, "M1.1"), "opus").exists()


def test_the_same_notes_body_at_another_commit_is_filed(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    commit_file(repo, "src/a.py", "print('b')\n", "next")
    assert _submit(repo, "sol", _BODY, verdict="block", findings=_FIND_B, commands_rerun=["pytest -n 4"]) == 0
    assert rf.load_review(rf.review_path(repo, "M1.1", "sol")).ok


def test_a_schema_invalid_record_is_not_a_notes_body_candidate(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    text = review_text(git(repo, "rev-parse", "HEAD"), model="opus", verdict="block", findings=_FIND_A,
                       commands_rerun=["pytest -q"])
    front, _old = text.rsplit("---\n", 1)
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    (reviews / "REVIEW-opus.md").write_text(front.replace("model: opus\n", "model: opus\nnotes: []\n", 1) + "---\n"
                                            + _BODY, encoding="utf-8")
    listed = rf.list_reviews(repo, "M1.1")
    assert len(listed) == 1 and not listed[0].ok
    assert _submit(repo, "sol", _BODY, verdict="block", findings=_FIND_B, commands_rerun=["pytest -n 4"]) == 0


@pytest.mark.slow
def test_a_notes_body_only_in_history_is_filed(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    assert _submit(repo, "opus", _BODY, verdict="block", findings=_FIND_A, commands_rerun=["pytest -q"]) == 0
    assert _submit(repo, "opus", "Reviewed the patch.\n", verdict="block", findings=_FIND_A,
                   commands_rerun=["pytest -q"]) == 0
    assert notes_digest(rf.load_review(rf.review_path(repo, "M1.1", "opus")).body) != notes_digest(_BODY)
    assert any(notes_digest(r.body) == notes_digest(_BODY) for r in rf.list_review_history(repo, "M1.1"))
    assert _submit(repo, "sol", _BODY, verdict="block", findings=_FIND_B, commands_rerun=["pytest -n 4"]) == 0


def test_two_file_review_calls_with_different_bodies_differ_in_notes_sha256(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    head = git(repo, "rev-parse", "HEAD")
    digests = []
    for model, notes in (("opus", "alpha"), ("sol", "beta")):
        answer = review_output(head, model=model)
        answer["notes"] = notes
        before = snapshot(repo, reviews, model)
        outcome = file_review(repo, "M1.1", model, reviews, answer=answer, before=before,
                              after=snapshot(repo, reviews, model, like=before))
        assert outcome.state == "recorded", outcome.reason
        digests.append(rf.load_review(rf.review_path(repo, "M1.1", model)).data["notes_sha256"])
    assert len(set(digests)) == 2


def _prompt_run(repo: Path) -> int:
    return run_main(
        role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "--channel", "cli", "--run",
        "--repo-root", str(repo))


def test_prompt_cli_run_repairs_an_approve_followed_by_prose(tmp_path: Path) -> None:
    """One parse-repair turn.

    The second prompt carries the parse reason, then the answer is filed.
    """
    repo, spec = delegate_repo(tmp_path)
    answer = verdict_step(repo)["answer"]
    set_steps(repo, spec, {"raw": json.dumps(answer) + "\nThat is my review."}, verdict_step(repo))
    assert _prompt_run(repo) == 0
    prompts = fake_prompts(spec)
    assert len(prompts) == 2
    assert "## Your final message could not be read" in prompts[1]
    assert "does not end with a JSON object" in prompts[1]
    run = load_run(repo, "M1.1", "opus")
    assert run["state"] == "complete" and run["outcome"] == "recorded", run.get("reason")
    assert _record(repo).is_file()


@pytest.mark.parametrize("placeholder", ["{prompt}", "<prompt>"])
def test_a_custom_prompt_path_is_what_the_repair_turn_reads(
        tmp_path: Path, placeholder: str) -> None:
    """``--output`` is the prompt file. The repair turn reads that file, not the default name."""
    cli = "{fake} " + placeholder + " {session_flag}"
    repo, spec = delegate_repo(tmp_path, delegate_roster(cli))
    custom = repo / "work" / "custom-review-prompt.md"
    answer = verdict_step(repo)["answer"]
    set_steps(repo, spec, {"raw": json.dumps(answer) + "\nThat is my review."}, verdict_step(repo))
    rc = run_main(
        role_prompt, "M1.1", "--model", "opus", "--role", "reviewer", "--channel", "cli", "--run",
        "--output", str(custom), "--repo-root", str(repo))
    assert rc == 0, rc
    delivered = fake_prompts(spec)[1] if placeholder == "{prompt}" else fake_calls(spec)[1][0]
    assert delivered is not None
    assert "## Your final message could not be read" in delivered
    assert "does not end with a JSON object" in delivered
    assert "## Your final message could not be read" not in custom.read_text(encoding="utf-8")
    assert "prompt-M1.1-reviewer-opus.md" not in "\n".join(fake_calls(spec)[1])
    assert _record(repo).is_file()


def test_prompt_cli_run_stops_after_two_parse_failures(tmp_path: Path) -> None:
    """Two parse failures leave the run incomplete, naming both reasons, with no third launch."""
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"raw": "no json here"}, {"raw": "still no json"})
    assert _prompt_run(repo) == 1
    assert len(fake_prompts(spec)) == 2
    run = load_run(repo, "M1.1", "opus")
    assert run["state"] == "incomplete"
    head, tail = run["reason"].split("; after the repair turn, ")
    assert "holds no JSON object" in head and "holds no JSON object" in tail
    assert not _record(repo).exists()


def test_an_empty_body_already_on_file_still_counts_in_the_gate(tmp_path: Path) -> None:
    repo = make_review_repo(tmp_path, orchestration=_TWO)
    head = git(repo, "rev-parse", "HEAD")
    front, _old = review_text(head, model="opus").rsplit("---\n", 1)
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True)
    (reviews / "REVIEW-opus.md").write_text(front + f"notes_sha256: {notes_digest('')}\n---\n", encoding="utf-8")
    gate = evaluate_gate(repo, NODE, head)
    assert [a.model for a in gate.approvals] == ["opus"] and gate.passed and not gate.ineligible


# --- M22.88: Codex strict schema has no $ref beside another keyword -----------------------------------------------

_REMOVAL = "removed-test: tests/test_x.py::test_old"


def _ref_sibling_paths(node: object, at: str = "") -> list[str]:
    """Paths of objects that hold ``$ref`` beside any other key."""
    found: list[str] = []
    if isinstance(node, dict):
        if "$ref" in node and len(node) > 1:
            found.append(at or "/")
        for key, value in node.items():
            found.extend(_ref_sibling_paths(value, f"{at}/{key}"))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(_ref_sibling_paths(value, f"{at}/{index}"))
    return found


def _legacy_strict(ids: list[str], removals: list[str]) -> dict:
    """The strict schema before a ``$ref`` with a sibling was inlined."""
    base = output_schema()
    props = {k: v if k in base["required"] else {"anyOf": [v, {"type": "null"}]} for k, v in base["properties"].items()}
    acc = base["properties"]["acceptance"]
    (removal,) = acc["patternProperties"].values()
    keys = {a: acc["additionalProperties"] for a in ids}
    keys |= {r: {"anyOf": [{"type": "string", "enum": [removal["const"]], "description": removal["description"]},
                           {"type": "null"}]} for r in removals}
    props["acceptance"] = {"type": "object", "description": acc["description"], "additionalProperties": False,
                           "required": list(keys), "properties": keys}
    return {**base, "required": list(props), "properties": props}


def _strict_instance(schema: dict, **over: object) -> dict:
    """One strict-mode object: every property present, ``over`` applied, acceptance keys filled the same way."""
    inst = {k: None for k in schema["properties"]}
    acc = {k: None for k in schema["properties"]["acceptance"]["properties"]}
    body: dict = {
        "node_id": "M1.1", "model": "sol", "date": "2026-11-30", "verdict": "pass", "commit": "a" * 40,
        "findings": {k: ["noted"] for k in ("correctness", "regression", "boundary", "test_integrity")},
        "fresh_session": True, "authored_fix": False, "is_coordinator": False, "notes": "reviewed",
        "commands_rerun": ["pytest -q"], "verify_pre_existing": ["pytest -n 4"],
        "required_changes": ["fix the check"],
        "acceptance": {"A1": "pass", "A2": "fail", _REMOVAL: "pass"},
    }
    body.update(over)
    acc.update(body.pop("acceptance"))
    inst.update(body)
    inst["acceptance"] = acc
    return inst


def test_the_strict_schema_has_no_ref_beside_another_key_and_admits_the_same_values() -> None:
    """A leaf with acceptance ids and one unplanned removal. A $ref with a sibling fails this, naming the path."""
    schema = strict_schema(["A1", "A2"], [_REMOVAL])
    paths = _ref_sibling_paths(schema)
    assert paths == [], "strict schema has $ref beside another key at " + ", ".join(paths)
    old = _legacy_strict(["A1", "A2"], [_REMOVAL])
    admitted = _strict_instance(schema)
    samples = [
        admitted,
        _strict_instance(schema, commands_rerun=None),
        _strict_instance(schema, verify_pre_existing=None),
        _strict_instance(schema, acceptance={"A1": "pass", "A2": "n/a", _REMOVAL: None}),
        _strict_instance(schema, verdict="maybe"),
        _strict_instance(schema, commands_rerun="pytest -q"),
        _strict_instance(schema, commands_rerun=[""]),
        _strict_instance(schema, acceptance={"A1": "pass", "A2": "pass", _REMOVAL: "fail"}),
    ]
    extra = _strict_instance(schema)
    extra["extra"] = 1
    samples.append(extra)
    for value in samples:
        assert Draft202012Validator(old).is_valid(value) == Draft202012Validator(schema).is_valid(value)
    assert Draft202012Validator(schema).is_valid(admitted)
    assert not Draft202012Validator(schema).is_valid(samples[-1])
    record = output_schema()["properties"]
    assert set(record["commands_rerun"]) == {"$ref", "description"}   # the non-strict schema is unchanged


def test_descriptions_beside_ref_still_reach_the_reviewer_in_the_strict_schema() -> None:
    record = json.loads((Path(rf.__file__).parent / "schemas" / "review-record.schema.json").read_text())
    text = json.dumps(strict_schema(["A1", "A2"], [_REMOVAL]))
    for key in ("commands_rerun", "verify_pre_existing"):
        description = record["properties"][key]["description"]
        assert description and description in text
