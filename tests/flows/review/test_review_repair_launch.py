"""``prompt --channel cli --run`` repair turns: a non-zero first step, an oversized repair command,
Codex's ``-o`` file, and a Cursor prompt path whose given and resolved spellings differ."""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

import yaml

from tests.review_delegate_helpers import (
    delegate_repo, delegate_roster, fake_calls, set_steps, verdict_step)
from tests.support.cli import run_main
from tests.support.line_breaks import BREAKS
from tests.support.review import git, make_review_repo, review_output

from specy_road import review_files as rf
from specy_road.bundled_scripts import role_prompt
from specy_road.orchestration.workers.worker_adapter_base import ARG_LIMIT
from specy_road.orchestration.workers.worker_adapter_parsers import substitute_prompt
from specy_road.orchestration.workers.worker_adapters import ADAPTERS
from specy_road.review_answer import Rerun, final_answer
from specy_road.review_record_write import repair_prompt

_CODEX = """#!{python}
import json, os, sys
spec = json.loads(open(os.environ["FAKE_CODEX_SPEC"]).read())
sys.stdin.read()
argv = sys.argv[1:]
calls = json.loads(open(spec["calls"]).read()) if os.path.exists(spec["calls"]) else []
step = spec["steps"][len(calls)]
wrote = False
if step.get("write_o") and "-o" in argv:
    open(argv[argv.index("-o") + 1], "w").write(step["o"])
    wrote = True
calls.append({"argv": argv, "wrote_o": wrote})
open(spec["calls"], "w").write(json.dumps(calls))
print(json.dumps({"type": "thread.started", "thread_id": "t-1"}), flush=True)
print(json.dumps({"type": "turn.started"}), flush=True)
message = step["message"]
item = {"type": "item.completed", "item": {"type": "agent_message", "text": message}}
print(json.dumps(item), flush=True)
print(json.dumps({"type": "turn.completed", "usage": {}}), flush=True)
"""

_CURSOR = """#!{python}
import json, os, sys
spec = json.loads(open(os.environ["FAKE_CURSOR_SPEC"]).read())
calls = json.loads(open(spec["calls"]).read()) if os.path.exists(spec["calls"]) else []
calls.append(sys.argv[1:])
open(spec["calls"], "w").write(json.dumps(calls))
text = spec["steps"][len(calls) - 1]
print(json.dumps({"type": "result", "subtype": "success", "result": text}), flush=True)
"""

_REPAIR_HEADING = "## Your final message could not be read"


def _run(repo: Path, model: str, *extra: str) -> int:
    return run_main(
        role_prompt, "M1.1", "--model", model, "--role", "reviewer", "--channel", "cli", "--run",
        *extra, "--repo-root", str(repo))


def _packet(repo: Path) -> None:
    reviews = rf.reviews_dir(repo, "M1.1")
    reviews.mkdir(parents=True, exist_ok=True)
    (reviews / "PACKET.md").write_text(
        "# Review packet\n\n**Commit under review:** HEAD\n", encoding="utf-8")


def _install(directory: Path, name: str, script: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(script.replace("{python}", sys.executable), encoding="utf-8")
    path.chmod(0o755)


def _roster_cli(repo: Path) -> str:
    data = yaml.safe_load((repo / "roadmap" / "orchestration.yaml").read_text(encoding="utf-8"))
    return next(entry["channels"]["cli"] for entry in data["roster"] if entry["id"] == "opus")


def _parse_reason(answer: dict) -> str:
    """The parse failure ``prompt --run`` repairs: a passing review object plus prose."""
    text = json.dumps(answer) + "\nThat is my review."
    line = json.dumps({"type": "result", "subtype": "success", "result": text, "session_id": "s"})
    got = final_answer(ADAPTERS["claude-code"], line + "\n", None)
    assert isinstance(got, Rerun)
    return got.reason


def _command_sizes(repo: Path, cli: str, prompt: Path, reason: str, pad: int) -> tuple[int, int]:
    """Sizes of the ``<prompt>`` argv element, and of it with the repair section quoted in."""
    packet = rf.reviews_dir(repo, "M1.1") / "PACKET.md"
    packet.write_text("# Review packet\n\n" + ("x" * pad) + "\n", encoding="utf-8")
    text, _prof, err = role_prompt.build_prompt(
        repo, "M1.1", role="reviewer", model="opus", read_back=True)
    assert err is None, err
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text(text, encoding="utf-8")
    full = text.rstrip("\n") + "\n\n" + repair_prompt(reason, "parse")
    quoted = shlex.quote(text)
    cmd = substitute_prompt(cli, prompt)
    assert quoted in cmd
    repaired = cmd.replace(quoted, shlex.quote(full))
    assert repaired != cmd
    return len(cmd.encode()) + 1, len(repaired.encode()) + 1


def _fit_repair(repo: Path, cli: str, prompt: Path, reason: str) -> tuple[int, int]:
    """Pad the packet until the first argv passes the size check and the repair argv does not."""
    first, second = _command_sizes(repo, cli, prompt, reason, 0)
    assert first < ARG_LIMIT and second > first
    pad = ARG_LIMIT - first
    first, second = _command_sizes(repo, cli, prompt, reason, pad)
    if not (first <= ARG_LIMIT < second):
        pad += ARG_LIMIT - first
        first, second = _command_sizes(repo, cli, prompt, reason, pad)
    assert first <= ARG_LIMIT < second, (first, second, pad)
    return first, second


def test_a_non_zero_first_step_launches_once_and_files_nothing(tmp_path: Path) -> None:
    """The first fake exits non-zero: one launch, no repair turn, no record."""
    repo, spec = delegate_repo(tmp_path)
    set_steps(repo, spec, {"exit": 1, "raw": "no json"})
    assert _run(repo, "opus") == 1
    assert len(fake_calls(spec)) == 1
    assert not list(rf.reviews_dir(repo, "M1.1").glob("REVIEW-*.md"))


def test_an_oversized_repair_command_is_a_rerun_without_a_second_launch(
        tmp_path: Path, capsys) -> None:
    """``<prompt>`` fits the first argv; the repair section quoted in exceeds the OS limit."""
    repo, spec = delegate_repo(tmp_path, delegate_roster("{fake} <prompt>"))
    answer = verdict_step(repo)["answer"]
    set_steps(repo, spec, {"raw": json.dumps(answer) + "\nThat is my review."})
    prompt = repo / "work" / "prompt-M1.1-reviewer-opus.md"
    _fit_repair(repo, _roster_cli(repo), prompt, _parse_reason(answer))
    capsys.readouterr()
    assert _run(repo, "opus") == 1
    err = capsys.readouterr().err
    assert "use {prompt}" in err and "over the OS limit" in err
    assert len(fake_calls(spec)) == 1
    assert not list(rf.reviews_dir(repo, "M1.1").glob("REVIEW-*.md"))


def test_an_inlined_prompt_keeps_its_line_breaks_in_the_repair_launch(tmp_path: Path) -> None:
    """A packet holding CRLF, a lone CR, U+0085, U+2028 and U+2029 is inlined as ``<prompt>``; the repair
    launch swaps in that exact text plus the parse section, not a copy with CR and CRLF translated."""
    repo, spec = delegate_repo(tmp_path, delegate_roster("{fake} <prompt>"))
    (rf.reviews_dir(repo, "M1.1") / "PACKET.md").write_text(
        f"# Review packet\n\n{BREAKS}\n", encoding="utf-8", newline="")
    answer = verdict_step(repo)["answer"]
    set_steps(repo, spec, {"raw": json.dumps(answer) + "\nThat is my review."}, {"answer": answer})
    assert _run(repo, "opus") == 0
    first, second = ("\n".join(call) for call in fake_calls(spec))
    assert BREAKS in first and _REPAIR_HEADING not in first
    assert BREAKS in second and _REPAIR_HEADING in second


def test_a_codex_repair_files_the_message_not_the_first_output_file(
        tmp_path: Path, monkeypatch) -> None:
    """The first ``-o`` is a passing review plus prose. The repair writes no ``-o``; its message is filed."""
    repo = make_review_repo(tmp_path, orchestration=(
        "version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
        "  - {id: sol, family: openai, roles: [reviewer], harness: codex}\n"))
    _packet(repo)
    head = git(repo, "rev-parse", "HEAD")
    first = review_output(head, model="sol")
    first["notes"] = "## Findings\n\n# first-turn-notes\n"
    repair = review_output(head, model="sol")
    repair["notes"] = "## Findings\n\n# repair-turn-notes\n"
    calls = tmp_path / "codex-calls.json"
    spec = tmp_path / "codex-spec.json"
    spec.write_text(json.dumps({"calls": str(calls), "steps": [
        {"write_o": True, "o": json.dumps(first) + "\nThat is my review.", "message": "see -o"},
        {"write_o": False, "message": json.dumps(repair)},
    ]}))
    _install(tmp_path / "bin", "codex", _CODEX)
    monkeypatch.setenv("FAKE_CODEX_SPEC", str(spec))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    assert _run(repo, "sol") == 0
    seen = json.loads(calls.read_text(encoding="utf-8"))
    assert [row["wrote_o"] for row in seen] == [True, False]
    record = rf.load_review(rf.review_path(repo, "M1.1", "sol"), ["A1", "A2"])
    assert record.ok, record.errors
    assert "# repair-turn-notes" in record.body
    assert "# first-turn-notes" not in record.body


def test_a_cursor_repair_uses_the_resolved_prompt_path(tmp_path: Path, monkeypatch) -> None:
    """``--repo-root`` is a symlink and the prompt is named through it, so the two spellings differ.

    The repair argv carries the ``-repair`` sibling of the resolved path. The original file has
    no repair section.
    """
    repo = make_review_repo(tmp_path, orchestration=(
        "version: 1\nroster:\n  - {id: human, family: human, roles: [coordinator, reviewer]}\n"
        "  - {id: comp, family: cursor, roles: [reviewer], harness: cursor}\n"))
    _packet(repo)
    link = tmp_path / "via"
    link.symlink_to(repo, target_is_directory=True)
    prompt = link / "work" / "prompt-M1.1-reviewer-comp.md"
    resolved = prompt.resolve()
    assert str(prompt) != str(resolved)
    head = git(repo, "rev-parse", "HEAD")
    answer = review_output(head, model="comp")
    calls = tmp_path / "cursor-calls.json"
    spec = tmp_path / "cursor-spec.json"
    spec.write_text(json.dumps({"calls": str(calls), "steps": [
        json.dumps(answer) + "\nThat is my review.", json.dumps(answer),
    ]}))
    _install(tmp_path / "bin", "agent", _CURSOR)
    monkeypatch.setenv("FAKE_CURSOR_SPEC", str(spec))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    assert _run(link, "comp", "--output", str(prompt)) == 0
    seen = json.loads(calls.read_text(encoding="utf-8"))
    assert len(seen) == 2
    repair = resolved.with_name(f"{resolved.stem}-repair{resolved.suffix}")
    given_repair = prompt.with_name(f"{prompt.stem}-repair{prompt.suffix}")
    second = "\n".join(seen[1])
    assert str(repair) in second
    assert str(given_repair) not in second
    assert _REPAIR_HEADING not in resolved.read_text(encoding="utf-8")
    assert _REPAIR_HEADING in repair.read_text(encoding="utf-8")
    record = rf.load_review(rf.review_path(repo, "M1.1", "comp"), ["A1", "A2"])
    assert record.ok, record.errors
