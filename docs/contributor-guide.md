# specy-road contributor guide

Use the [terminology glossary](terminology.md) when describing agent findings or asking a person for a decision.

## Agent quickstart

**Use this doc when:** you change the `specy-road` toolkit itself — package, tests, workflows or the PM Gantt SPA — and need the contribution rules and local gate commands.
**Not for:** using specy-road in an application repo ([`install-and-usage.md`](install-and-usage.md)) or cutting a release ([`release-runbook.md`](release-runbook.md)).

**Must know without reading on:**
- Which branch to start from and merge into: the [branch policy](toolkit-development.md#maintainer-workflow-vs-consumer-workflow). Branch names must match `^(feature|fix|chore)/[a-z0-9]+(-[a-z0-9]+)*$`, and non-`chore/` PRs need a `Closes #N` / `Fixes #N` / `Refs #N` line.
- Local CI parity before pushing: `pytest -n auto -q`, `specy-road validate --repo-root tests/fixtures/specy_road_dogfood`, `specy-road export --check --repo-root tests/fixtures/specy_road_dogfood`, `specy-road file-limits`.
- After React/TypeScript changes, from `gui/pm-gantt/`: `npm ci && npm run lint && npm test && npm run build`.
- Never run `specy-road init project` with no path in this repo; scaffold into `/tmp/specy-consumer-sandbox` or `playground/`.
- Malicious code (supply-chain tampering, exfiltration, weakening the gates) means closure, a ban and a report; the maintainer may close any PR.

**Read further for:**
- issue links, exemptions, the malicious-code policy, what a refusal must print → "Project stewardship"
- branch names, release pointers, Trusted Publisher setup, review rounds → "Branching, tagging, and release process"
- the exact gate commands → "Local CI parity"
- building the SPA, updating a clone, hooks, agent skills → "PM Gantt UI: build and install", "Updating an editable clone", "Pre-commit hook", "Agent skills (`specyrd`)"
- pip and npm audits → "Supply-chain & dependency audits"
- a safe scaffold target and further reading → "Trying `init project` safely", "Pointers to deeper docs"

**Related:** [`release-runbook.md`](release-runbook.md), [`supply-chain-security.md`](supply-chain-security.md), [`pm-gui.md`](pm-gui.md).

> The link from README to this guide will only be added **post-release**
> (per F-001 / F-002). Until then, open this file directly from the
> repository.

---

## Project stewardship

`specy-road` is maintained by [@shanevigil](https://github.com/shanevigil).
The maintainer reserves the **right of refusal**: any PR may be closed
for any reason, with or without explanation. Out-of-scope changes,
contested architecture, undisclosed conflicts of interest, or low-effort
contributions are all valid grounds for closure. Don't take it
personally; it's a small project and direction matters.

### Issues come first

Before opening a non-trivial PR, **open or reference an existing
issue**. The PR body must include a closing-keyword link:

```
Closes #123
Fixes #45
Refs #67
```

This is enforced by [`pr-conventions.yml`](../.github/workflows/pr-conventions.yml).
Two exemptions exist:

1. **`chore/<...>` branches** — housekeeping (typo fixes, lint cleanup,
   doc tidying, dependency bumps) does not require an issue.
2. **The `no-issue-required` label** — applied at the maintainer's
   discretion when a contribution warrants an exception (e.g. emergency
   security fix).

### Malicious code policy

specy-road is a coordination tool that runs on contributor laptops and
in CI environments. Any pull request found to contain **malicious code**
— including but not limited to: cryptominers, data-exfiltration shims,
backdoor commits, supply-chain attacks (typosquatting in
`requirements-ci.txt` or `package-lock.json`, lockfile substitution,
post-install hooks that fetch arbitrary code, tampering with the
trusted-publisher config, attempts to weaken the validate / file-limits
/ audit pipeline) — will result in:

1. Immediate closure of the PR.
2. Permanent ban of the contributor from this repository.
3. **Reporting** to GitHub Trust & Safety
   (`https://github.com/contact/report-abuse`) and, where applicable,
   to PyPI (security@pypi.org), npm (security@npmjs.com), CISA, and
   any downstream consumer the maintainer can identify.
4. Public audit-trail preservation — the offending commits and PR
   metadata remain available so other maintainers can recognize the
   pattern.

By submitting a PR you accept this policy. If you spot suspicious
activity in someone else's PR, please report it privately to the
maintainer rather than commenting publicly on the PR thread.

### Refusals

A command that exits non-zero prints what failed, why, and the next command
to run: a `specy-road …` or `git …` command, in backticks or at the start of a
line, that a user can copy as written. A refusal that only says "no" costs a
round trip to diagnose. Where the cause is a set of paths or ids, name them
(a long list is capped, then counted). [`tests/flows/review/test_refusals_name_their_fix.py`](../tests/flows/review/test_refusals_name_their_fix.py)
runs the refusals covered so far through the CLI and checks each names its fix.

---

## Branching, tagging, and release process

### Branch policy

Which branch to start from, where topic branches merge, when a PR is
required and how `main` is promoted are stated once, in
[toolkit-development.md](toolkit-development.md#maintainer-workflow-vs-consumer-workflow).

### Branch-naming convention (enforced)

Branch names **must** match one of these prefixes followed by a kebab-case
description:

```
feature/<kebab-description>     # new functionality
fix/<kebab-description>          # bug fix
chore/<kebab-description>        # housekeeping (no issue link required)
```

The regex enforced by
[`pr-conventions.yml`](../.github/workflows/pr-conventions.yml) is:

```
^(feature|fix|chore)/[a-z0-9]+(-[a-z0-9]+)*$
```

CI-managed branches (`cursor/...`, `dependabot/...`, `ci/...`) are
exempt. Roadmap-driven `feature/rm-<codename>` branches created by
`specy-road do-next-available-task` automatically satisfy the
`feature/...` prefix.

### Releases — see the canonical runbook

For the 0.3 line, the real-harness checks in
**[`docs/agentic-sandbox-runbook.md`](agentic-sandbox-runbook.md)** must
pass before an rc is cut; the release runbook's §3.3 harness is its baseline.

Cutting a release (RC or final) is documented end-to-end in
**[`docs/release-runbook.md`](release-runbook.md)** — the canonical
playbook for both humans and the autonomous coding agent. The runbook
covers:

- The **two flows**: RC (`vX.Y.Z-rcN`, routes to TestPyPI) and final
  (`vX.Y.Z`, routes to PyPI).
- The **agent-vs-human matrix**: which steps the agent runs, and which
  the user owns (the version, the manual tag re-push, the final
  environment approval, and the live confirmation) on the public repository.
- The **command catalogue**: verbatim PR titles, branch names,
  `pyproject.toml` version forms, CHANGELOG headings, tag formats —
  any mismatch will fail CI.
- A **recovery section** documenting every observed failure mode with
  its root cause and fix, including the GitHub anti-recursion guard
  that prevents `GITHUB_TOKEN`-created tags from triggering downstream
  workflows.

The PyPI Trusted Publisher OIDC trust is bound to **this exact workflow
file** ([`release-publish.yml`](../.github/workflows/release-publish.yml))
and **these exact environments** (`pypi` and `testpypi`). One-time
maintainer setup:

1. **PyPI:** at `https://pypi.org/manage/account/publishing/` add a
   pending trusted publisher with owner `shanevigil`, repo `specy-road`,
   workflow `release-publish.yml`, environment `pypi`.
2. **TestPyPI:** same thing at
   `https://test.pypi.org/manage/account/publishing/` with environment
   `testpypi`.
3. **GitHub:** Settings → Environments → `pypi` (tag rule `v*.*.*`;
   requires approval before finals publish to the immutable index) and
   `testpypi` (tag rule `v*.*.*`; RCs publish
   unattended). Keep [`release-runbook.md`](release-runbook.md)
   step 2.12a in sync with the approval settings for each environment.

Renaming the workflow file or the environments will break publishing
until the trust on `pypi.org` and `test.pypi.org` is updated. The
[`tests/repo/test_release_harness.py`](../tests/repo/test_release_harness.py)
suite asserts the workflow names and env names are stable; if a
maintainer renames any of them, those tests will fail before the
release does.

#### Manual smoke (no publish)

The release workflow accepts a `workflow_dispatch` trigger with
`dry_run: true`. This builds the package and runs all verification but
does NOT publish or create a release. Useful when refactoring the
workflow itself.

### Independent review rounds

Before a release line is promoted, it is reviewed by models from **other
families** than the one that wrote it. A round is a **fresh session**, given
a prompt (never this repo's chat history) that pins:

- the SHA and range under review (`git fetch`, `git checkout <sha>`,
  `git log --oneline <from>..<sha>`);
- the read order: design notes, then reference docs, then `CHANGELOG.md`
  `[Unreleased]`, then the code;
- the earlier rounds' test files, so the reviewer checks each fix for
  completeness instead of re-reporting it;
- the standing constraints: no model or search API call from the CLI, no
  MCP server, no daemon, version numbers human-owned, no redesign of a
  taken decision (each design note lists its decisions).

The reviewer commits nothing. It reports **blockers**, **findings**,
**questions** and **verified** guarantees, each with file:line and a
reproduction (a shell transcript or a pytest it ran).

Findings land as one regression test per finding in
`tests/test_review_round<N>_<family>.py` (`tests/test_worker_review_round<N>.py`
for the worker layer; fixtures in `tests/review_repo_helpers.py`), one
CHANGELOG `[Unreleased]` bullet "**<Nth> independent review (<model>):**"
listing the fixes, an edit to the design note wherever a claim changed, and
a stated limit in the reference doc wherever a finding is accepted rather
than fixed. A fix restarts the round at the new SHA.

---

## Local CI parity

Run these from the toolkit repo root before pushing:

The `--repo-root tests/fixtures/specy_road_dogfood` checks exercise the dogfood test fixture, not a canonical toolkit product roadmap.

`tests/conftest.py` wires a **fixture-pollution guard** (`tests/fixture_guard.py`): pytest refuses to start while `git status --porcelain --ignored -- tests/fixtures` lists ignored paths (for example `.specyrd/cache` left by a manual CLI run), naming each path and `git clean -fdX tests/fixtures`, and fails the session if that status changes during the run. If you see either message, clean the tree before pushing.

```bash
source .venv/bin/activate
pip install -e ".[dev,gui]"
specy-road --version   # which build you are actually running
pytest -n auto -q
specy-road validate    --repo-root tests/fixtures/specy_road_dogfood
specy-road export --check --repo-root tests/fixtures/specy_road_dogfood
specy-road file-limits
```

For the PM Gantt SPA changes (under `gui/pm-gantt/`):

```bash
cd gui/pm-gantt
npm ci
npm run lint
npm test
npm run build
```

The CI workflow ([`.github/workflows/validate.yml`](../.github/workflows/validate.yml))
runs an extended pipeline including dependency audits and a PM bundle size
budget. Locally this is optional unless you changed dependencies or the SPA
bundle.

### Lean-code gates

CI also runs three cheap gates that fail only on **regressions** against a
committed baseline (`pip install ruff==0.17.3 pylint==4.1.3` locally):

| Gate | Command | Checks | Baseline |
| --- | --- | --- | --- |
| Complexity | `ruff check specy_road tests scripts` | McCabe `C901`, max 10, every function not marked | A `# noqa: C901` on each of the 23 functions over the limit on 2026-10-28; delete a marker once its function is simplified |
| Duplication | `python scripts/check_clones.py` | new pylint `R0801` clone pairs (6+ similar lines, imports/docstrings/signatures ignored) in `specy_road/` | `constraints/clone-baseline.json`; `--update-baseline` only for deliberate duplication |
| Private imports | `python scripts/check_test_private_imports.py` | new `_private` specy_road names imported, attribute-accessed (also through import aliases such as `wp._x`) or monkeypatched from `tests/` | `constraints/test-private-imports-baseline.txt`; `--update-baseline` only when a public API is impossible |

Each script prints stale baseline entries so baselines shrink over time.

**Mutation testing is report-only.** [`mutation.yml`](../.github/workflows/mutation.yml)
runs `mutmut` weekly (or on dispatch) and publishes a per-module score table
via `scripts/mutation_report.py`. It fails only when `constraints/mutation-baseline.json`
exists and a module drops more than 2 points; there is no global floor. Seed or
refresh the baseline from a full run's artifact: `python scripts/mutation_report.py
mutmut-results.txt --write-baseline constraints/mutation-baseline.json`.

There is deliberately **no tests-per-module cap**: test count is not a defect
proxy, and the mutation report shows which tests earn their keep.

---

## PM Gantt UI: build and install

Architecture overview is in [pm-gui.md](pm-gui.md). For toolkit
contributors editing the React SPA:

```bash
# One-shot: install Python stack and rebuild the SPA
specy-road init gui --install-gui

# Just rebuild the SPA (no pip churn)
specy-road init gui --build-gui

# Or do it manually
cd gui/pm-gantt && npm ci && npm run build
```

The build writes assets into `specy_road/pm_gantt_static/`, which is
shipped inside the wheel. End users do not need npm.

For interactive frontend development with hot-reload, run the Vite dev
server from `gui/pm-gantt/` (port 5173) alongside a separate
`specy-road gui` Uvicorn process pointing at your sandbox repo.

---

## Updating an editable clone

```bash
specy-road self-update --install-gui-stack          # fast-forward + reinstall
specy-road self-update --dry-run --install-gui-stack
```

Use `--reset-to-origin` only when you intentionally want your tree to
match the server (it discards local commits and uncommitted changes; see
warning in `specy-road self-update --help`). `specy-road update` is its deprecated
alias until the release after 0.3.1.

---

## Pre-commit hook

The repo ships with a `.pre-commit-config.yaml`. Install both hook types once
per clone:

```bash
pip install pre-commit
pre-commit install
pre-commit install --hook-type commit-msg
```

Hooks mirror CI minus `pytest` and supply-chain audits: roadmap validate,
markdown export drift, file line-count limits, the lean-code gates and the
public-hygiene file check. The commit-msg hook runs the public-hygiene check
on each commit message.

### Public-hygiene gate

`scripts/check_public_hygiene.py` keeps personal data, one machine's setup
and development-process content out of the public tree and its history. Its
docstring lists every rule; in short:

- **Personal data:** an email address not in
  [`scripts/public_hygiene_allow.txt`](../scripts/public_hygiene_allow.txt)
  (an entry exempts only the address, never its line), and the name tokens and
  username of your local list as whole words.
- **Machine setup:** home, temp and hostname paths, a home path into one of
  your local list's account directories (`~/.<tool>` config paths pass),
  home-prefixed conda and venv paths, a literal `CLAUDE_CONFIG_DIR` path, a
  literal apparmor sysctl value, and your local list's machine and profile
  names. Variable references and placeholders pass.
- **Process content:** research-report and Claude Code session mentions and
  your local list's phrases; in commit messages also `sr/work`, `sr/planning`,
  `sr/roadmap` and `sr/tools` mentions.

Default mode (pre-commit, the WIP line) scans tracked files outside `sr/`.
CI adds the messages of the pushed or pull-request range, and on `main` adds
`--promotion`: a path denylist (`sr/`, design notes, research and prompt
files, except under `specy_road/templates/` and `tests/parity/`) and an
author and committer identity check against the allow file's `public:` and
`bot:` entries. The identity check only reports while `public:` reads
`PUBLIC_IDENTITY_UNSET`.

The values that must never be written down live in a **local list**, never
tracked: `<kind>: <value>` lines (kinds `name`, `handle`, `home`, `machine`,
`phrase`) in `$(git rev-parse --git-common-dir)/info/public-hygiene-local.txt`,
which every linked worktree shares. CI reads the same format from the
`PUBLIC_HYGIENE_LOCAL` repository secret, set on both the private
development repository and the public repository. With neither, the
local-list rules are skipped and the rest still run.

Outside pull requests on the public repository are ported to dev by hand (maintainer 2026-12-07).

A `handle` entry is the repo-owner GitHub handle: a `github.com/<handle>` URL
is not a name hit.

The gate's script and tests build each denied literal by concatenation
(`"Claude-" + "Session:"`) and its docs describe the rules without one, so
they pass with no allow entry.

---

## Agent skills (`specyrd`)

`specyrd init` installs one thin skill per command under
`.agents/skills/<name>/SKILL.md` (Grok Build (formerly Cursor) and Codex read that directory;
`--ai claude-code` adds `.claude/skills/` links), each running `specy-road`.

```bash
specyrd init . --ai cursor               # or --ai claude-code, --ai codex
specyrd init . --ai cursor --role dev    # validate, brief, claim, finish, …
specyrd init . --ai cursor --role pm     # validate, export, author, …
```

These are wrappers — the canonical behavior lives in `specy-road`, not
the skills. Details: [install-and-usage.md](install-and-usage.md#skills-specyrd-init).

---

## Supply-chain & dependency audits

Full policy: [supply-chain-security.md](supply-chain-security.md).

Local audit (Python):

```bash
pip install -r requirements-ci.txt
pip install pip-audit
pip-audit -r requirements-ci.txt
```

The editable `specy-road` package will show as **skipped** when auditing
from a source checkout — that's expected (it's not on PyPI yet, see
F-001).

Local audit (npm, GUI):

```bash
cd gui/pm-gantt
npm ci
npm audit --omit=dev
```

Dependabot, in the private development repository, opens weekly PRs for pip, npm, and GitHub Actions against
`dev`. A person checks the findings and decides each merge. They must target `dev` rather than the
default branch, because `main-release-tag-gate.yml` rejects any PR to
`main` that carries no `release: vX.Y.Z` marker.

---

## Trying `init project` safely

`specy-road init project` with no path uses the current git worktree
root. In **this** repository, that would scaffold consumer files next to
`pyproject.toml` — usually wrong. Use one of:

- `specy-road init project /tmp/specy-consumer-sandbox`
- The gitignored [`playground/`](../playground/README.md)

Then validate against that sandbox: `specy-road validate --repo-root /tmp/specy-consumer-sandbox`.

---

## Pointers to deeper docs

- [git-workflow.md](git-workflow.md) — branching, registry, touch zones,
  PR/MR ceremony, milestone rollups.
- [dev-workflow.md](dev-workflow.md) — the dev task loop in detail.
- [pm-workflow.md](pm-workflow.md) — PM-side workflow including the GUI.
- [pm-gui.md](pm-gui.md) — PM Gantt UI architecture.
- [roadmap-authoring.md](roadmap-authoring.md) — JSON chunk shape,
  manifest order, generated `roadmap.md`.
- [philosophy-and-scope.md](philosophy-and-scope.md) — what the toolkit
  promises and what it leaves to the consumer.
- [roadmap-authoring.md](roadmap-authoring.md#project-layout-and-flow) — the
  project layout and the author → validate → brief flow.
- [supply-chain-security.md](supply-chain-security.md) — dependency
  policy.
