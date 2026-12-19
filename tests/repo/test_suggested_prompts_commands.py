"""Suggested prompts name canonical commands and options from the parity inventory.

Invocations are the shell-fence lines and the single-line code spans that begin
with ``specy-road`` or ``specyrd``. Each is tokenised with :func:`shlex.split`
and cut at an unquoted shell operator or a bare ``--``. An operator
separates commands only outside quotes, longest match first (``&&`` before
``&``, ``||`` before ``|``, ``>>`` before ``>``), so ``validate;`` and
``&&specy-road`` split and ``--title "A; B"`` does not. A documented
placeholder token is skipped, including a ``<NAME>`` glued where a redirect
would be. An option token (it starts with ``-``) is never a placeholder: its
name, the text before ``=``, is checked even when the value is one. A command
path or option that is not a canonical name in the M16.1.1 parity inventory
fails as ``<file>: <token>``. A name ``tests/parity/command_map.yaml`` retires
is not canonical, including a hidden alias the CLI still accepts.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.doc_invocations import command_problems

REPO = Path(__file__).resolve().parents[2]
PROMPTS = REPO / "suggested_prompts"


@pytest.mark.repo
def test_suggested_prompts_name_only_canonical_commands() -> None:
    problems = []
    for path in sorted(PROMPTS.glob("*.md")):
        problems.extend(command_problems(path))
    assert problems == []


@pytest.mark.parametrize(
    ("body", "tokens"),
    [
        ("`specy-road validate --no-such-flag`\n", ["--no-such-flag"]),
        ("```bash\nspecy-road refresh-stubs\n```\n", ["refresh-stubs"]),
        ("`specy-road validate <NODE_ID> --dry-run`\n", ["--dry-run"]),
        ("`specy-road validate --no-such-flag=<VALUE>`\n", ["--no-such-flag"]),
        ("`specy-road validate --no-such-flag=...`\n", ["--no-such-flag"]),
        ("`specy-road validate --no-such-flag=…`\n", ["--no-such-flag"]),
        ("`specy-road validate --no-such-flag={VALUE}`\n", ["--no-such-flag"]),
        (
            "`specy-road validate --no-such-flag=<VALUE> --also-bad=...`\n",
            ["--no-such-flag", "--also-bad"],
        ),
        ("`specy-road validate --repo-root=<PATH>`\n", []),
        ("`specy-road validate --repo-root=...`\n", []),
        ("`specy-road validate --strict={on}`\n", []),
        ("`specy-road validate;`\n", []),
        ("`specy-road validate &&specy-road refresh-stubs`\n", ["refresh-stubs"]),
        ("`specy-road validate;specy-road refresh-stubs`\n", ["refresh-stubs"]),
        ("`specy-road validate||specy-road refresh-stubs`\n", ["refresh-stubs"]),
        ("`specy-road validate&specy-road refresh-stubs`\n", ["refresh-stubs"]),
        ("`specy-road validate>>out`\n", []),
        ("`(specy-road refresh-stubs)`\n", ["refresh-stubs"]),
        (
            '`specy-road brainstorm start --topic "costs & benefits" --no-such-flag`\n',
            ["--no-such-flag"],
        ),
        (
            '`specy-road add-node --title "A; B" --no-such-flag`\n',
            ["--no-such-flag"],
        ),
        (
            "`specy-road add-node --title 'A; B' --no-such-flag`\n",
            ["--no-such-flag"],
        ),
        (
            '`specy-road add-node --title "A;B" --no-such-flag`\n',
            ["--no-such-flag"],
        ),
        (
            '`specy-road add-node --title "&&" --no-such-flag`\n',
            ["--no-such-flag"],
        ),
    ],
)
def test_a_bad_token_fails_naming_the_file_and_the_token(
    tmp_path: Path, body: str, tokens: list[str]
) -> None:
    """Each clause of the placeholder and operator rules, named by file and token.

    An unknown option, a retired alias, and an option after a separate
    placeholder fail. So does an option whose value is a placeholder
    (``<VALUE>``, ``...``, ``…``, braces), including two such options on one
    line. A canonical option with those values is not a problem. A canonical
    command with ``;`` or ``>>`` glued on passes. A retired command after
    ``&&``, ``;``, ``||`` or ``&``, including one wrapped in ``()``, fails.
    An option after a quoted ``&``, ``;`` or ``&&`` fails too.
    """
    path = tmp_path / "prompt.md"
    path.write_text(body, encoding="utf-8")
    assert command_problems(path) == [f"{path}: {token}" for token in tokens]
