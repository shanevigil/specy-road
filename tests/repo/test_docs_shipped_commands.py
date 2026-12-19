"""The docs adopters read name only commands, options and config keys that ship.

Scanned: ``README.md``, ``AGENTS.md``, ``CLAUDE.md``, ``docs/**/*.md``,
``constitution/**/*.md`` and ``constraints/README.md``. ``CHANGELOG.md`` is not
scanned: it records old names on purpose.

Two rules, each failing as ``<path>: <token>``:

* **Commands.** Invocations are extracted as for the suggested prompts
  (:mod:`tests.support.doc_invocations`: shell fences and single-line code spans
  that begin with ``specy-road`` or ``specyrd``, ``shlex``, cut at a shell
  operator or a bare ``--``, documented placeholders skipped). A command path or
  option that is not canonical in the parity inventory fails. One that the CLI
  still accepts as a deprecated alias (a ``tests/parity/command_map.yaml`` row
  retires it) is reported as deprecated, as a warning, not as a failure.
* **Removed config tokens.** A code span whose text is exactly one of
  :data:`REMOVED_TOKENS`, or a YAML key in a fence that is exactly one, fails
  unless the same line names its replacement. Prose outside code spans is
  ignored, so a migration note stays legal.
"""

from __future__ import annotations

import re
import subprocess
import warnings
from importlib import resources
from pathlib import Path

import pytest

from tests.parity.support import repo_copy
from tests.support.cli import run_cli, run_in_process
from tests.support.doc_invocations import classify_tokens, prompt_invocations

REPO = Path(__file__).resolve().parents[2]
RC3_CONSUMER = REPO / "tests" / "parity" / "fixtures" / "rc3_consumer"

#: Each removed ``roadmap/git-workflow.yaml`` key or extra, and the text a line must
#: hold to name its replacement. The grind keys are the five ``upgrade`` moves under
#: ``grind:`` (``specy_road.git_workflow_config.GRIND_MOVED_KEYS``).
REMOVED_TOKENS = {
    "baseline_cmd": ("checks",),
    "land_check_cmd": ("checks",),
    "verify_cmd": ("checks",),
    **{
        f"grind_session_{key}": (f"grind.{key}", "grind:")
        for key in (
            "max_limit_waits",
            "max_limit_wait_hours",
            "limit_wait_grace_seconds",
            "max_empty_retries",
            "status_interval_minutes",
        )
    },
    "gui-next": ("[gui]", "`gui`"),
}

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_SPAN = re.compile(r"`([^`\n]+)`")
_YAML_KEY = re.compile(r"^\s*(?:-\s+)?([A-Za-z0-9_.-]+)\s*:")


def scanned_docs() -> list[Path]:
    """The adopter-facing docs this check reads."""
    paths = [
        REPO / "README.md",
        REPO / "AGENTS.md",
        REPO / "CLAUDE.md",
        REPO / "constraints" / "README.md",
    ]
    paths += sorted((REPO / "docs").rglob("*.md")) + sorted((REPO / "constitution").rglob("*.md"))
    return [path for path in paths if path.is_file()]


def removed_tokens_on(line: str, in_fence: bool) -> list[str]:
    """Removed tokens written as a code span (or a fenced YAML key) on ``line``
    whose replacement the line does not name."""
    found = [span.strip() for span in _SPAN.findall(line)]
    if in_fence and (key := _YAML_KEY.match(line)):
        found.append(key.group(1))
    return [
        token
        for token in found
        if token in REMOVED_TOKENS
        and not any(names_replacement(new, line) for new in REMOVED_TOKENS[token])
    ]


def names_replacement(replacement: str, line: str) -> bool:
    """True when ``line`` holds ``replacement`` as a whole token, not inside a longer word
    (``checks:`` names ``checks``; ``checksums`` does not)."""
    return re.search(rf"(?<![\w.-]){re.escape(replacement)}(?![\w-])", line) is not None


def doc_findings(path: Path, shown: str) -> tuple[list[str], list[str]]:
    """``(problems, deprecated)``, each ``<shown>: <token>``, for one doc."""
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    deprecated: list[str] = []
    for _lineno, tokens in prompt_invocations(text):
        bad, old = classify_tokens(tokens)
        problems.extend(f"{shown}: {token}" for token in bad)
        deprecated.extend(f"{shown}: {token}" for token in old)
    in_fence = False
    for line in text.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        problems.extend(f"{shown}: {token}" for token in removed_tokens_on(line, in_fence))
    return problems, deprecated


@pytest.mark.repo
def test_shipped_docs_name_only_canonical_commands_and_current_config() -> None:
    problems: list[str] = []
    for path in scanned_docs():
        found, deprecated = doc_findings(path, path.relative_to(REPO).as_posix())
        problems.extend(found)
        for item in deprecated:
            warnings.warn(f"deprecated alias in docs: {item}", stacklevel=1)
    assert problems == []


@pytest.mark.parametrize(
    ("body", "problems", "deprecated"),
    [
        pytest.param("`specy-road validate --repo-root DIR`\n", [], [], id="canonical command"),
        pytest.param(
            "```bash\nspecy-road no-such-command\n```\n",
            ["no-such-command"],
            [],
            id="unknown command",
        ),
        pytest.param(
            "`specy-road validate --no-such-flag`\n", ["--no-such-flag"], [], id="unknown option"
        ),
        pytest.param("`specy-road validate -- --no-such-flag`\n", [], [], id="argument after --"),
        pytest.param(
            "`specy-road brief <NODE_ID> -o work/brief-<NODE_ID>.md`\n", [], [], id="placeholder"
        ),
        pytest.param(
            "Set `baseline_cmd` in the workflow file.\n",
            ["baseline_cmd"],
            [],
            id="removed config token",
        ),
        pytest.param(
            "```yaml\ngrind_session_max_empty_retries: 2\n```\n",
            ["grind_session_max_empty_retries"],
            [],
            id="removed yaml key",
        ),
        pytest.param(
            "`verify_cmd` is now a `checks:` entry.\n", [], [], id="same-line replacement"
        ),
        pytest.param(
            "```yaml\nbaseline_cmd: echo checksums\n```\n",
            ["baseline_cmd"],
            [],
            id="replacement inside another word",
        ),
        pytest.param("Install the `gui-next` extra.\n", ["gui-next"], [], id="removed extra"),
        pytest.param("The old baseline_cmd and gui-next are gone.\n", [], [], id="prose mention"),
        pytest.param("`specy-road --version`\n", [], [], id="root option"),
        pytest.param("`specy-road digest -o -`\n", [], [], id="bare dash is stdout"),
        pytest.param(
            "```bash\nspecy-road session end   # <id>; another agent's\n```\n",
            [],
            [],
            id="shell comment",
        ),
        pytest.param(
            "```bash\nspecy-road grind-session --pre-finish-cmd 'a &&\n  b' --no-such-flag\n```\n",
            ["--no-such-flag"],
            [],
            id="quote across lines",
        ),
        pytest.param(
            "`>>> specy-road managed block <<<`\n", [], [], id="redirect target is a file"
        ),
        pytest.param("`specy-road refresh-stubs`\n", [], ["refresh-stubs"], id="deprecated alias"),
        pytest.param(
            "`specy-road review record --human-filed`\n",
            [],
            ["--human-filed"],
            id="deprecated option",
        ),
        pytest.param(
            "`specy-road refresh-stubs --no-such-option`\n",
            ["--no-such-option"],
            ["refresh-stubs"],
            id="unknown option after a deprecated command",
        ),
        pytest.param(
            "`specy-road lessons no-such-step`\n",
            ["no-such-step"],
            ["lessons"],
            id="unknown subcommand under a deprecated group",
        ),
        pytest.param(
            "`specy-road validate --human-filed`\n",
            ["--human-filed"],
            [],
            id="retired option on another command",
        ),
    ],
)
def test_a_doc_finding_names_the_path_and_the_token(
    tmp_path: Path, body: str, problems: list[str], deprecated: list[str]
) -> None:
    path = tmp_path / "doc.md"
    path.write_text(body, encoding="utf-8")
    assert doc_findings(path, "doc.md") == (
        [f"doc.md: {token}" for token in problems],
        [f"doc.md: {token}" for token in deprecated],
    )


def _packaged_decisions_schema() -> bytes:
    schema = (
        resources.files("specy_road")
        / "templates"
        / "project"
        / "schemas"
        / "decisions.schema.json"
    )
    return schema.read_bytes()


def test_init_and_upgrade_leave_the_current_decisions_schema_and_claim_guidance(
    tmp_path: Path,
) -> None:
    """A fresh ``init project`` and an ``upgrade`` of an rc3 project (its copied decisions schema
    and version-1 roster, plus an old hand-written claim stub) both end with the packaged decisions
    schema and a claim stub that claims through targeted pickup."""
    fresh = tmp_path / "fresh"
    subprocess.run(["git", "init", "-q", "-b", "main", str(fresh)], check=True)
    assert run_cli(["init", "project", "--profiles", "none", str(fresh)], cwd=fresh).returncode == 0
    made = run_in_process(
        ["specyrd", "init", str(fresh), "--ai", "claude-code", "--no-prompt", "--role", "dev"],
        cwd=fresh,
    )
    assert made.returncode == 0, made.stderr

    old = repo_copy(RC3_CONSUMER, tmp_path / "old")
    installed = run_in_process(
        ["specyrd", "init", str(old), "--ai", "claude-code", "--no-prompt", "--role", "dev"],
        cwd=old,
    )
    assert installed.returncode == 0, installed.stderr
    assert (old / "schemas" / "decisions.schema.json").read_bytes() != _packaged_decisions_schema()
    stub = old / ".agents" / "skills" / "specyrd-claim" / "SKILL.md"
    stub.write_text("Add an entry to roadmap/registry.yaml:\nentries:\n", encoding="utf-8")
    upgraded = run_cli(["upgrade", "--repo-root", str(old)], cwd=old)
    assert upgraded.returncode == 0, upgraded.stdout + str(upgraded.stderr)

    for root in (fresh, old):
        assert (
            root / "schemas" / "decisions.schema.json"
        ).read_bytes() == _packaged_decisions_schema()
        text = (root / ".agents" / "skills" / "specyrd-claim" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        assert "do-next-available-task --under" in text
        assert "entries:" not in text
