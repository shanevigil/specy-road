# Release runbook (canonical)

## Agent quickstart

**Use this doc when:** the user asks to publish a specy-road RC or final release, or a release workflow failed and you need the recovery step.
**Not for:** day-to-day branching and PR conventions ([`contributor-guide.md`](contributor-guide.md)) or installing an RC as a consumer ([`install-and-usage.md`](install-and-usage.md#install-a-release-candidate-testpypi)).

**Must know without reading on:**
- The user chooses the version (step 2.2): see [`AGENTS.md`](../AGENTS.md#version-numbers-human-owned) (Version numbers).
- Two flows: RC `vX.Y.Z-rcN` → TestPyPI, final `vX.Y.Z` → PyPI; `pyproject.toml` must read `X.Y.ZrcN` / `X.Y.Z` (PEP 440, no dash) and match the tag — `python scripts/check_release_version.py vX.Y.Z[-rcN]` must print `ok:`.
- Branch `chore/release-vX-Y-Z[-rcN]`, PR to `main` titled `release: vX.Y.Z[-rcN]` (leading `v` mandatory), CHANGELOG heading `## [vX.Y.Z[-rcN]] - YYYY-MM-DD`.
- The private development repository does 2.4, 2.5, 2.5a, 2.6 and 2.7 on a new commit whose parent is the selected WIP snapshot and whose tree is that snapshot plus those edits, still containing `sr/`. It does not strip denied paths and does not open the release PR. The next step runs the export in the private development repository's export instructions, with `--source` that commit. The public repository pushes the printed branch and runs the PR, CI, landing, tag gate, publish and smoke install. See A.2.
- Every release also writes or updates the `## specy-road X.Y.Z` section of `docs/whats-new.md` and points the README's **What's new** line at it (step 2.5a, "A.2 Author the release commit").
- The user owns the tag re-push when `RELEASE_TAG_TOKEN` is unset (footgun ④), the `pypi` environment approval on finals (footgun ⑨), and the live-on-index confirmation; the agent prints the commands and waits. Steps 2.2, 2.12, 2.12a and 2.18 apply to the public repository.
- After publish, `git merge --ff-only` of that source commit into private `dev` runs only when `dev` is its ancestor; otherwise stop and recover (A.4). The private remote receives the printed `tree/<tag>` tag and never a `v*` tag.

**Read further for:**
- RC or final, and the verbatim strings CI checks → "0. Decision tree (1 minute)", "1. Quick-reference command catalogue"
- who does which step → "2. Agent vs human matrix"
- the pre-release checks branch, harness review pass, three-app testing → "3. Mandatory pre-release checks branch (before `chore/release-*`)"
- step by step → "A. RC release to TestPyPI", "B. Final release to PyPI"
- a failed job → "6. Recovery" (If something goes wrong)
- the local gate commands and what else to keep in sync → "8. Pre-release verification gate (always run, locally and in CI)", "9. Where this runbook lives in the docs graph"

**Related:** [`contributor-guide.md`](contributor-guide.md), [`agentic-sandbox-runbook.md`](agentic-sandbox-runbook.md), [`install-and-usage.md`](install-and-usage.md), [`../AGENTS.md`](../AGENTS.md).

> **Audience:** maintainers and the autonomous coding agent. This is the
> single source of truth for cutting any `specy-road` release. The
> [contributor guide](contributor-guide.md) defers here for release
> mechanics.

Both flows share the same step shape; the differences are pulled out
explicitly in each section. The "what blew up last time" footguns are baked
in as inline **recovery callouts**, so the next operator does not re-discover them.

## 0. Decision tree (1 minute)

```text
Is the change publish-worthy at all?
├─ No  → land normal PRs to dev in the private development repository; no release needed.
└─ Yes:
    Does it need real-world install testing first?
    ├─ Yes → cut an RC (Section A). Land further fixes on dev as
    │        normal PRs; cut additional RCs as needed (rc1, rc2, …).
    └─ No  → cut the final (Section B).
```

Tag suffix encodes the routing — `release-publish.yml` decides
TestPyPI vs PyPI from `vX.Y.Z-…` vs `vX.Y.Z`. **The version inside
`pyproject.toml` MUST match the tag** (the `check_release_version.py`
gate refuses the publish otherwise — this is a feature; do not
weaken it).

## 1. Quick-reference command catalogue

These are the canonical strings the agent (and humans) should use
verbatim. Mismatches against any of these will fail CI:

| Item | Value (verbatim) |
|---|---|
| **Branch name (RC)** | `chore/release-vX-Y-Z-rcN` (kebab-cased; e.g. `chore/release-v0-2-0-rc1`) |
| **Branch name (final)** | `chore/release-vX-Y-Z` (e.g. `chore/release-v0-2-0`) |
| **PR title (RC)** | `release: vX.Y.Z-rcN` (e.g. `release: v0.2.0-rc1`) |
| **PR title (final)** | `release: vX.Y.Z` (e.g. `release: v0.2.0`) |
| **PR base** | `main` (always; `chore/release-...` PRs do **not** stop in `dev`) |
| **`pyproject.toml` `project.version` (RC)** | `X.Y.ZrcN` (PEP 440; **no dash**, e.g. `0.2.0rc1`) |
| **`pyproject.toml` `project.version` (final)** | `X.Y.Z` (e.g. `0.2.0`) |
| **CHANGELOG heading (RC)** | `## [vX.Y.Z-rcN] - YYYY-MM-DD` |
| **CHANGELOG heading (final)** | `## [vX.Y.Z] - YYYY-MM-DD` |
| **Tag created on merge** | `vX.Y.Z-rcN` or `vX.Y.Z` (with leading `v`, mirroring the title; the public tag gate creates this tag) |
| **Private tag** | `tree/vX.Y.Z[-rcN]` (on the private remote; not the tag the public tag gate creates) |
| **Pre-flight check** | `python scripts/check_release_version.py vX.Y.Z[-rcN]` (must print `ok:`) |

The leading **`v` is mandatory** in the PR title and tag — the
[`main-release-tag-gate.yml`](../.github/workflows/main-release-tag-gate.yml)
regex rejects `release: 0.2.0`. Do not write the bare form anywhere.

The branch-name pattern `chore/...` is also load-bearing: it
satisfies the **[issue-link exemption](../.github/workflows/pr-conventions.yml)**
in `pr-conventions.yml`, so the release PR does not need a `Refs #N`
line in the body.

## 2. Agent vs human matrix

When the user asks the agent (me) to *"publish vX.Y.Z[-rcN]"*, the
agent owns every step in this matrix except those flagged **user**.

Steps **2.12** and **2.12a** are conditional on repository
configuration. Intended Settings (keep in sync; a waiting job
reports as in-progress, not blocked):

- `testpypi`: RCs publish unattended
- `pypi`: requires approval before finals publish to the immutable index
- `RELEASE_TAG_TOKEN`: optional. Unset → step 2.12 applies.

Confirm before starting:

```bash
gh secret list | grep RELEASE_TAG_TOKEN || echo "unset: step 2.12 applies"
gh api repos/<owner>/<repo>/environments \
  --jq '.environments[] | "\(.name): \([.protection_rules[]?.type]|join(","))"'
```

Step **2.18** stays with the user regardless: it is a judgement call,
not a mechanical gate. Rows 2.2, 2.12, 2.12a and 2.18 apply to the
public repository.

| # | Step | Owner | Why |
|---|------|-------|-----|
| 2.1 | `git fetch origin` | agent | the private worktree is cut from the selected WIP snapshot; do not check out the release branch in a shared tree. |
| 2.2 | Decide RC vs final, choose version number | **user** | The maintainer picks the exact tag. The agent must highlight published PyPI vs declared checkout vs latest git tag (and an optional proposal) and **wait** — see [`AGENTS.md`](../AGENTS.md) (Version numbers). |
| 2.2a | Complete the mandatory pre-release checks branch (§3) | agent, in the agentic sandbox | prompt-driven cleanup/compliance + 3-app user testing must pass before any release branch is cut. |
| 2.3 | In the private development repository, start a worktree at the selected WIP snapshot | agent | Steps 2.4–2.7 land on a new commit whose parent is that snapshot and whose tree still contains `sr/`. Do not strip denied paths and do not open the release PR here. |
| 2.4 | Bump `pyproject.toml` `project.version` to PEP 440 form | agent | exact format matters. |
| 2.5 | Add `## [vX.Y.Z[-rcN]] - YYYY-MM-DD` to `CHANGELOG.md` | agent | uses today's UTC date. |
| 2.5a | Write or update `## specy-road X.Y.Z` in `docs/whats-new.md`; point the README's **What's new** line at it | agent drafts, **user** approves the wording | the curated, user-facing page; the CHANGELOG stays the full record. See "What's new" in A.2. |
| 2.6 | Run `python scripts/check_release_version.py vX.Y.Z[-rcN]` locally | agent | must print `ok:`. |
| 2.7 | Run gate suite (validate, export --check, file-limits, pytest, gui-pm-gantt build, pip-audit, npm audit) | agent | identical to CI, on the private tree that still contains `sr/`. |
| 2.7a | Commit that tree, then run the export in the private development repository's export instructions, with `--source` that commit | agent | Parent is the WIP snapshot. Push the printed `tree/<tag>` to the private remote and never a `v*` tag. |
| 2.8 | On the public repository, push the printed branch and open the PR to `main` titled `release: vX.Y.Z[-rcN]` | agent | uses the printed `git push` and `gh pr create`, or `ManagePullRequest`. The commit already exists. |
| 2.9 | Wait for CI; resolve any failures | agent | runbook §6 covers each footgun. |
| 2.10 | Land the PR (when CI is CLEAN/MERGEABLE) by squash or by merge | agent | `gh pr merge --squash` or `gh pr merge --merge`, on the public repository. Either is accepted when no WIP commit is reachable from public `main`. The public tag is the commit this landing creates on `main`. |
| 2.11 | Wait for `main-release-tag-gate.yml` `tag-main-commit` job | agent | watch the workflow. |
| 2.12 | **Re-push the tag** so `release-publish.yml` triggers | **user, only when `RELEASE_TAG_TOKEN` is unset** | GitHub anti-recursion: a tag created by `GITHUB_TOKEN` does **not** fire downstream workflows. With the secret configured the gate pushes the tag as a different identity and the publish starts on its own; the job's own notice says which path it took. **Do not** re-push if a publish run has already started. See §6, footgun ④. |
| 2.12a | **Approve the deployment** if the target environment requires approval | **user, finals only (`pypi`)** | The `pypi` environment requires approval; `testpypi` does not. The publish job sits in `waiting`, not `failed`, so nothing alerts you. See §6, footgun ⑨. |
| 2.13 | Verify `release-publish.yml` ran and `Publish to PyPI` (or `TestPyPI`) succeeded | agent | `gh run watch` on the new tag. |
| 2.14 | Smoke-install from PyPI/TestPyPI in a fresh venv; verify `__version__` | agent | catches bad wheels. |
| 2.16 | Fast-forward private `dev` to the source commit with `git merge --ff-only` | agent | only when `dev` is an ancestor of that commit; otherwise stop and follow the recovery in A.4. |
| 2.17 | On the public repository, delete the `chore/release-...` branch and any `cursor/...` session aliases | agent | the public repository keeps `main`. Do not delete private `dev` or a WIP line. |
| 2.18 | **Confirm the release is live** (final: PyPI page; RC: TestPyPI page) | **user** | the agent reports the URLs and waits for the user to confirm the release is live. |
| 2.18a | Try the RC in the maintainer's dependent projects and report anything that went wrong (or nothing) | **user** | no checklist; the agent files each report as an intake entry. A fix may lead to another RC, at the user's call. |

## 3. Mandatory pre-release checks branch (before `chore/release-*`)

Before building the private snapshot commit, prove the current
candidate line is ready from a user's point of view. This pass runs in
the private development repository. It is a release-readiness branch,
not the release branch.

An agent runs this section in agentic sandbox guests
([agentic-sandbox-runbook.md](agentic-sandbox-runbook.md)), before
Section A, on a wheel built from the candidate branch head. No harness
credential, key or token is copied to a guest: a step that needs a
harness login (the 3.2 review skills, signed-in harness scenarios) runs
in a session that already has one, or is recorded as skipped with that
reason.

**0.3 line:** also play out [`agentic-sandbox-runbook.md`](agentic-sandbox-runbook.md)
(workers, brainstorm v2, signed reviews, skills on real harnesses) and
record its scenarios in the same evidence file as §3.3 before §3.1.

### 3.1 Branch order

1. Sync the integration line:

   ```bash
   git fetch --all --prune
   git checkout dev
   git pull --ff-only origin dev
   ```

   Start from the branch the [branch policy](toolkit-development.md#maintainer-workflow-vs-consumer-workflow)
   names instead of `dev` when it names another.

2. Create the pre-release validation branch:

   ```bash
   git checkout -b WIP/pre-release-checks
   git push -u origin WIP/pre-release-checks
   ```

3. **Before creating any fix branches**, run the harness's built-in
   review, cleanup and security skills (§3.2) against the delta from the
   previous release tag to this candidate branch. The review pass is
   first because it marshals the agent to review what changed since the
   last release against the repository's documented standards.

4. If the prompt pass finds issues, create short-lived branches from
   `WIP/pre-release-checks` (for example
   `fix/pre-release-cli-contract`, `fix/pre-release-pm-gui`, or
   `docs/pre-release-prompt-alignment`), fix one logical issue per
   branch, and merge each branch back into `WIP/pre-release-checks`.
   Re-run the relevant prompt/gate after each merge.

5. Run the three-app user-testing harness in §3.3 on the updated
   `WIP/pre-release-checks` branch. If user testing finds issues, use
   the same short-lived-branch pattern, merge back into
   `WIP/pre-release-checks`, and re-run the affected checks.

6. When **all** prompt checks and app tests pass, merge
   `WIP/pre-release-checks` back into `dev` (or into the active
   release-train WIP branch if that is the agreed integration line).
   Only after that merge may the operator build the private snapshot
   commit (A.2).

If the entire pass produces no code/docs changes, record the passing
evidence in the release notes/PR body and delete
`WIP/pre-release-checks`. Do **not** build the snapshot commit until this
branch is green or explicitly closed as no-op.

### 3.2 Harness-native cleanup and compliance pass

specy-road no longer ships generic review prompts. Use the coding harness's
built-in review, simplification and security-review skills (see
[`suggested_prompts/README.md`](../suggested_prompts/README.md)), pointed at
the repository's documented standards (`constitution/`, `constraints/README.md`,
`docs/supply-chain-security.md`) and at the delta below. The roadmap-specific
review contract stays in [`orchestration.md`](orchestration.md).

Use the previous private tag as the baseline, compared as trees. The
public tag gate's `v*` tag is not in this repository. Diff against
`tree/vX.Y.Z` (or `tree/vX.Y.Z-rcN`), leaving out `sr/` (it stays here
and does not ship):

```bash
git fetch origin --tags
git diff --stat      tree/vX.Y.Z HEAD -- . ':(exclude)sr/'
git diff --name-only tree/vX.Y.Z HEAD -- . ':(exclude)sr/'
```

Baseline rule (each range below is that tree diff, `sr/` excluded):

- For the first RC or a final with no RCs, diff from the latest
  **final** private tag (for example, `tree/v0.1.1` before `tree/v0.1.2`).
- For follow-up RCs in the same train, diff from the previous RC's
  private tag (for example, `tree/v0.2.0-rc1` before `v0.2.0-rc2`), and
  include a short note confirming the latest final-to-current delta
  was already reviewed earlier in the train.
- For a final after one or more RCs, diff from the latest RC's private
  tag for post-RC changes, then also skim the latest-final-to-HEAD
  summary so the final release notes still cover the whole train.

At minimum, cover these checks on the changed code/docs:

- **Architecture and vision compliance** against `constitution/`
- **Scoped code review** against the previous release tag
- **Test coverage gaps**
- **Dependency and security review** when dependencies, packaging,
  subprocess behavior, path handling, GUI/API surfaces, or release
  workflows changed
- **Pre-release gate check** (the deterministic gates in §8)
- **File and function size**, **documentation hygiene**, and **dead code**

Every FAIL is a release blocker. A WARNING must either be fixed or
explicitly accepted in the release notes/PR body with rationale. The
toolkit's deterministic gates are roadmap validation/export/file-limits,
`pytest`, PM Gantt lint/test/build when `gui/pm-gantt/` changed, and the
supply-chain audits.

### 3.3 Three-app user-testing harness

Minimum evidence to capture in the release PR/body or an attached
`work/pre-release-checks-<version>.md` note:

- app repo paths + remotes for all three disposable apps
- exact CLI commands run (or a terminal log path) and final pass/fail
  result for each app
- selected node IDs used for brief generation, pickup, completion, or
  abort testing
- PM GUI screenshot/recording artifact paths for the desktop test
- any accepted warnings from §3.2 with rationale

Create three disposable consumer app repositories on a sandbox guest, outside
the toolkit tree (for example under `/tmp/specy-road-pre-release-apps/`):

1. **ToDo application**
2. **Calculator application**
3. **Personal notes app**

Build a wheel at the `WIP/pre-release-checks` head (`python -m build --wheel`),
install it with the `[gui]` extra into a fresh virtual environment on the
guest, and use that `specy-road` executable for all app tests, never an
editable install. Record the commit, the wheel file name and its sha256. Each app must be a real git repo with a configured
remote (a local bare remote is fine) so registry and branch workflows
exercise the same assumptions as users' repos. Set the remote HEAD too:
the review gate pins its policy to the remote's default branch, and a
fresh `git remote add` leaves `origin/HEAD` unset.

```bash
git init --bare ../todo-app-remote.git
git remote add origin ../todo-app-remote.git
git push -u origin main
git remote set-head origin main
```

At least one of the three apps must have a **moderate-complexity
roadmap**, not just a smoke scaffold. The moderate roadmap should
include multiple phases, gates, dependencies, planning sheets, shared
contracts, and enough leaf tasks to exercise ordering, validation,
brief generation, and registry pickup.

For each app, run the PM-oriented CLI flow:

- `specy-road init project`
- roadmap authoring commands such as `add-node`, `edit-node`,
  dependency updates, and gate status updates as appropriate for the
  app's roadmap
- `specy-road validate`
- `specy-road export --check` (then `specy-road export` if the index
  intentionally changed)
- `specy-road file-limits`

For each app, run the developer-oriented CLI flow:

- generate at least one `specy-road brief <NODE_ID>`
- pick up at least one eligible leaf with
  `specy-road do-next-available-task`
- verify the registry claim is committed/pushed on the integration
  branch and that the feature branch is created
- complete or abort the pickup using the documented command path for
  the scenario under test, then verify the registry is clean

For at least one app (preferably the moderate roadmap), run the PM GUI
through the guest's browser automation (screenshots fetched to the host),
or the desktop when run by hand:

- launch `specy-road gui --repo-root <APP_REPO>`
- open the dashboard in the browser
- create or edit a task, update dependencies/gate status where
  applicable, and save
- exercise planning/shared-document editing if those surfaces changed
  in the release candidate
- validate that the GUI write is reflected on disk and that
  `specy-road validate` plus `specy-road export --check` pass

Capture evidence for the release PR/body: commands run, app paths,
selected node IDs, GUI screenshots or recordings when GUI behavior was
changed, and the final pass/fail result for each app. Remove disposable
apps after the release unless the user explicitly asks to keep them for
inspection.

## A. RC release to TestPyPI

Use case: "I want to test a candidate end-to-end before the real
publish." Result: a `vX.Y.Z-rcN` artifact on **TestPyPI**, installed by
downloading the exact pinned wheel with `--no-deps`, checking its sha256,
and installing it with dependencies from PyPI only. Never use or announce
TestPyPI as `--index-url` plus PyPI as `--extra-index-url`: that lets any
dependency resolve from TestPyPI ([supply-chain-security.md](supply-chain-security.md#release-candidates-from-testpypi)).

An exact prerelease pin needs no `--pre`; asking for the *latest* prerelease
does, which is why §A.1 uses it against an unpinned name. The consumer-facing
recipe (pip, uv, pipx and uv tool) is
[install-and-usage.md](install-and-usage.md#install-a-release-candidate-testpypi).
Point adopters there rather than at this runbook; A.3 step 5 announces it.

### A.1 Pre-flight verification (the verify-then-cut pattern)

Before bumping any version: confirm both registries are still serving
known-good artifacts. This is the "verify-then-cut" pattern documented
in §0; it gives both registries a fresh-known-good signal without
mirroring finals to TestPyPI.

```bash
# 1. Latest stable from PyPI installs cleanly
python -m venv /tmp/verify-pypi
/tmp/verify-pypi/bin/pip install -q --upgrade pip
/tmp/verify-pypi/bin/pip install -q specy-road
/tmp/verify-pypi/bin/specy-road --help | head -5
/tmp/verify-pypi/bin/python -c "import specy_road; print(specy_road.__version__)"

# 2. Latest prerelease from TestPyPI installs cleanly (skip if no
#    previous RC exists yet)
python -m venv /tmp/verify-testpypi
/tmp/verify-testpypi/bin/pip install -q --upgrade pip
/tmp/verify-testpypi/bin/pip download -q --pre --no-deps --only-binary :all: \
  -d /tmp/verify-testpypi/rc --index-url https://test.pypi.org/simple/ specy-road
/tmp/verify-testpypi/bin/pip install -q /tmp/verify-testpypi/rc/specy_road-*.whl
/tmp/verify-testpypi/bin/specy-road --help | head -5
```

If either install fails, **stop**: investigate before cutting another
release. The agent reports both versions and asks the user how to
proceed.

### A.2 Author the release commit

In the private development repository, record the selected WIP snapshot (the improvements-line tip, or an earlier commit the maintainer names). Build the edits in a new worktree at that snapshot so the caller's checkout stays put. The new commit's parent is that snapshot. Its tree is the snapshot plus the edits below, and it still contains `sr/`. Do not strip denied paths and do not open the release PR in this repository. No step merges the WIP line into the public `chore/release-*` branch or `main`.

```bash
git fetch origin
PRIVATE="$(git rev-parse --show-toplevel)"   # this private development repository; A.4 returns here
WIP=$(git rev-parse origin/WIP/improvements-x-y-z)   # the selected snapshot
RELEASE="$(git rev-parse --path-format=absolute --git-common-dir)/../../specy-road-release-v0-2-0-rc1"
git worktree add --detach "$RELEASE" "$WIP"
cd "$RELEASE"
```

The worktree sits beside the main checkout, not in the system temp folder: the worker sandbox hides the temp folder, so the worker tests the pre-flight runs fail in a worktree created there. The path is derived from the repository, so no machine path is written down.

Bump `pyproject.toml`:

```toml
[project]
version = "0.2.0rc1"   # PEP 440: NO dash between Z and rc
```

Add a CHANGELOG block at the top (above `## [Unreleased]`):

```markdown
## [v0.2.0-rc1] - YYYY-MM-DD

First prerelease for v0.2.0. Routed to TestPyPI by
release-publish.yml. Install with the TestPyPI recipe in
docs/install-and-usage.md (Install a release candidate).

### Headline changes vs v0.1.0

- ...
```

Leave the wheel's URL and sha256 out: they exist only after the publish, and
release-publish.yml appends them to the GitHub Release body itself.

#### What's new

`docs/whats-new.md` is the curated page for adopters deciding whether to
upgrade; `CHANGELOG.md` stays the exhaustive record (create the file on
first use with a header saying so). Newest first, one section per
published version `X.Y.Z`, patches included: its first RC writes it, and
later RCs and the final update that same section. Write what users can now do, not
which module changed; leave refactors, test counts and review rounds to
the CHANGELOG. Each section, in order:

- `## specy-road 0.2.0`: version only, so the anchor `#specy-road-020`
  holds from first RC to final.
- A status line: `*Release candidate v0.2.0-rc1, YYYY-MM-DD (TestPyPI).*`,
  at the final `*Released YYYY-MM-DD.*`; then one paragraph on what the
  release is about and who should upgrade.
- `### Highlights`: 3–7 bullets, each a bold phrase, what users can now
  do, and a link to its doc.
- One `###` per feature area: why it matters and one command that runs.
- `### Upgrading from 0.1.x`: breaking changes and removals first, each
  with its fix, then adopter commands (`upgrade`, `upgrade --only stubs`, …).
- A closing link to the release's CHANGELOG heading. About 150 lines in all.

The README carries one line under its tagline (add it if missing,
repoint it each release):
`**What's new:** [specy-road 0.2.0](docs/whats-new.md#specy-road-020) — <summary>.`

Local pre-flight (mirrors what CI will run). Run it in an environment that
matches CI ([`.github/workflows/validate.yml`](../.github/workflows/validate.yml)),
because the working line does not run CI and a CI-only failure otherwise
first shows on the release PR:

- CI's Python (3.12) and Node (20) versions.
- A fresh virtual environment, outside the worktree so `git add -A` cannot
  pick it up, installed from `requirements-ci.txt` only, plus the pip upgrade
  and `pip-audit` that validate.yml installs in its own steps: no other
  packages from your own environment.
- CI's variables set: `CI=true` and `GITHUB_ACTIONS=true`.

```bash
python3.12 -m venv "$RELEASE-venv"
"$RELEASE-venv/bin/pip" install -q -r requirements-ci.txt
"$RELEASE-venv/bin/pip" install -q --upgrade 'pip>=25.3' pip-audit
. "$RELEASE-venv/bin/activate"
export CI=true GITHUB_ACTIONS=true
node --version    # v20.x
```

`pytest` runs before the fixture commands: `validate` and `export` leave a
cache under the fixture's `.specyrd/`, and pytest then refuses to start. When
re-running, clear it first with `rm -rf tests/fixtures/specy_road_dogfood/.specyrd`.

```bash
python scripts/check_release_version.py v0.2.0-rc1
pytest -q
specy-road validate --repo-root tests/fixtures/specy_road_dogfood
specy-road export   --check --repo-root tests/fixtures/specy_road_dogfood
specy-road file-limits
( cd gui/pm-gantt && npm ci && npm run lint && npm test && npm run build )
pip-audit --ignore-vuln CVE-2026-3219   # validate.yml's ignore list
( cd gui/pm-gantt && npm audit --omit=dev )
```

All green → commit. The only parent is the selected snapshot, and `sr/` is still in the tree.

```bash
git add -A
git commit -m "release: v0.2.0-rc1"
test "$(git rev-parse HEAD^)" = "$WIP"
git rev-parse --verify HEAD:sr
SOURCE=$(git rev-parse HEAD)
```

The next step runs the export in the private development repository's export instructions, with `--source` `$SOURCE`. Those instructions name the other arguments. Run the printed `git tag` here and push that `tree/v0.2.0-rc1` tag to the private remote. Never push a `v*` tag to the private remote.

On the public repository, run the printed `git push` and `gh pr create` (base `main`, title `release: v0.2.0-rc1`, the leading `v` mandatory). Do not run them in the private repository. The GitHub Release body comes from the `## [v0.2.0-rc1]` block in CHANGELOG.

### A.3 Watch CI, merge, manage the tag

The PR will run:

- `validate-release-intent` (from `main-release-tag-gate.yml`):
  asserts the title carries the `v`-prefixed marker and the version
  matches `pyproject.toml`. Phase B.1 of this runbook (the pre-merge
  check) catches the version mismatch *here*, before merge.
- `roadmap` (from `validate.yml`): the full validation pipeline.
- `branch-naming` + `issue-link` (from `pr-conventions.yml`): the
  `chore/...` prefix auto-exempts the issue-link gate.

When all are green, on the public repository, land by squash or by GitHub's merge commit. Both are accepted when no WIP commit is reachable from the resulting `main` (the export's public commit's only parent is already `main`'s previous tip, so neither landing brings the WIP line along):

```bash
gh pr merge <N> --squash   # or: gh pr merge <N> --merge
```

After the landing:

1. **`main-release-tag-gate.yml` `tag-main-commit`** creates tag
   `v0.2.0-rc1` on the commit the landing added to `main`: the squash
   commit, or GitHub's two-parent merge commit. It does not tag the WIP
   snapshot. Read the job notice:
   - *Tag pushed with RELEASE_TAG_TOKEN…* → `release-publish.yml`
     starts on its own. **Do not** delete and re-push the tag
     (that starts a second publish; the duplicate upload then
     fails because the artifacts already exist).
   - *RELEASE_TAG_TOKEN is not configured…* → GitHub's
     anti-recursion guard applies (`GITHUB_TOKEN` tags do not
     start workflows). Continue to step 2.

2. **Only if `release-publish.yml` has not started**, the user
   re-pushes the tag. Check first:

   ```bash
   gh run list --workflow release-publish.yml --branch v0.2.0-rc1 --limit 1
   ```

   If that is empty, the agent prints these commands and waits:

   ```bash
   git fetch origin --tags
   git push origin :refs/tags/v0.2.0-rc1
   git push origin v0.2.0-rc1
   ```

   See §6, footgun ④. RCs (`testpypi`) publish unattended. Finals pause for
   approval (B.3 and footgun ⑨).

3. **The agent verifies** `release-publish.yml` ran successfully:

   ```bash
   gh run list --workflow release-publish.yml --branch v0.2.0-rc1 --limit 1
   gh run watch <run-id> --exit-status
   ```

4. **Smoke-install from TestPyPI** in a fresh venv:

   ```bash
   python -m venv /tmp/smoke
   /tmp/smoke/bin/pip install --upgrade pip
   /tmp/smoke/bin/pip download --no-deps --only-binary :all: -d /tmp/smoke/rc \
     --index-url https://test.pypi.org/simple/ specy-road==0.2.0rc1
   sha256sum /tmp/smoke/rc/specy_road-0.2.0rc1-py3-none-any.whl
   /tmp/smoke/bin/pip install /tmp/smoke/rc/specy_road-0.2.0rc1-py3-none-any.whl
   /tmp/smoke/bin/specy-road --help
   /tmp/smoke/bin/python -c "import specy_road; print(specy_road.__version__)"
   ```

   The version printed must be `0.2.0rc1`. The `sha256sum` must match the
   wheel in the publish run's `dist/` and on TestPyPI's file listing
   (`https://test.pypi.org/project/specy-road/0.2.0rc1/#files`).

5. **Announce the RC.** The human publishing the release posts the
   announcement (GitHub Release notes, chat, or mail). It carries the
   filled-in pip, pipx and uv tool commands, with `[gui]`, from
   [install-and-usage.md](install-and-usage.md#install-a-release-candidate-testpypi), and the
   wheel's direct `test-files.pythonhosted.org` URL and its sha256 from
   step 4, so adopters copy them and never use TestPyPI as an index.

6. **The maintainer tries the RC.** The maintainer installs the candidate as
   announced in their own dependent projects and reports what they find, or
   that nothing went wrong. The agent files each report as an intake entry and
   names no dependent project in the repository.

### A.4 Cleanup

A.3 leaves you in the public repository. Return to the private development repository before removing its worktree and before the WIP and `dev` updates. `$PRIVATE` is that checkout, recorded in A.2. The public clone's git directory is a different repository; do not take the worktree path from it.

```bash
cd "$PRIVATE"
git worktree remove "$RELEASE"
```

On the public repository, not in `$PRIVATE`, after the PR has landed, delete `chore/release-v0-2-0-rc1`.

Bring the source commit's CHANGELOG section, `docs/whats-new.md` section and
`project.version` onto the WIP line. Apply only what that commit changed in those
three files since the selected snapshot (`$WIP` from A.2), so work landed on
the line since then stays. `tree/v0.2.0-rc1` is that source commit. Run this in `$PRIVATE` again, not in the public clone:

```bash
cd "$PRIVATE"
git fetch origin tag tree/v0.2.0-rc1
git checkout WIP/improvements-x-y-z
git pull --ff-only
git diff "$WIP" tree/v0.2.0-rc1 -- CHANGELOG.md docs/whats-new.md pyproject.toml | git apply --3way
git diff -- pyproject.toml      # only project.version changed
git commit --only CHANGELOG.md docs/whats-new.md pyproject.toml -m "chore: bring v0.2.0-rc1 CHANGELOG, whats-new and version back to the working line"
git push
```

Resolve any conflict by hand, keeping the line's own `[Unreleased]` entries.

After publish, `git merge --ff-only` of that source commit into private `dev` runs only when `dev` is an ancestor of it. Otherwise stop. Do not rebase, amend, or move `tree/v0.2.0-rc1`. That tag is the published source commit. Commits added on the WIP line do not change the published source commit's ancestry, so do not retry the fast-forward. Never push a `v*` tag to the private remote.

```bash
cd "$PRIVATE"
git checkout dev
git pull --ff-only
git merge-base --is-ancestor HEAD tree/v0.2.0-rc1 && git merge --ff-only tree/v0.2.0-rc1 && git push origin dev
```

When that check fails, stop. Leave `tree/v0.2.0-rc1` where it is. From that `dev` checkout, merge the published commit into `dev` so `dev` keeps the commits `git log tree/v0.2.0-rc1..dev` lists. The merge commit is new; the tagged commit is not rewritten.

```bash
git merge --no-ff tree/v0.2.0-rc1 -m "chore: merge published source commit tree/v0.2.0-rc1 into dev without moving it"
git push origin dev
```

## B. Final release to PyPI

Same shape as Section A. Differences:

- `pyproject.toml` version is `X.Y.Z` (no `rc`).
- Tag is `vX.Y.Z` (no suffix).
- Routes to **PyPI**.

### B.1 Pre-flight verification (verify-then-cut)

Same as A.1: confirm `pip install specy-road` and the latest
TestPyPI prerelease both still install cleanly. If you cut RCs
leading up to this final, the most recent RC's version should match
your final's planned semver (e.g. final `v0.2.0` follows `v0.2.0-rc1`,
`v0.2.0-rc2`, …).

### B.2 Author the release commit

In the private development repository, from a fresh shell, record this checkout and the selected WIP snapshot once. Create one final-release worktree, then edit and commit in it. The new commit's parent is that snapshot. Its tree still contains `sr/`. Do not strip denied paths and do not open the release PR here.

```bash
git fetch origin
PRIVATE="$(git rev-parse --show-toplevel)"   # this private development repository; B.4 returns here
WIP=$(git rev-parse origin/WIP/improvements-x-y-z)   # the selected snapshot
RELEASE="$(git rev-parse --path-format=absolute --git-common-dir)/../../specy-road-release-v0-2-0"
git worktree add --detach "$RELEASE" "$WIP"
cd "$RELEASE"
```

Bump `pyproject.toml`:

```toml
[project]
version = "0.2.0"
```

CHANGELOG:

```markdown
## [v0.2.0] - YYYY-MM-DD

First stable v0.2.0 release. Promotes the work landed in `vX.Y.Z-rcN`
candidates plus any post-RC fixes that landed on dev between the
last RC and this final.

### Headline (vs v0.1.0)

- ...
```

What's new: set the status line to `*Released YYYY-MM-DD.*`, fold
in post-RC changes, and point the CHANGELOG link at the final's heading.
On the README, under the tagline, add or repoint the What's new line from A.2:
`**What's new:** [specy-road 0.2.0](docs/whats-new.md#specy-road-020) — <summary>.`

Before the commit, in this worktree, run A.2's version check and local gate suite. Use the CI-matching environment under A.2's Local pre-flight (`python3.12 -m venv "$RELEASE-venv"` and the installs that follow), with this `$RELEASE`. The check and the suite, with `v0.2.0` in place of `v0.2.0-rc1`:

```bash
python scripts/check_release_version.py v0.2.0
pytest -q
specy-road validate --repo-root tests/fixtures/specy_road_dogfood
specy-road export   --check --repo-root tests/fixtures/specy_road_dogfood
specy-road file-limits
( cd gui/pm-gantt && npm ci && npm run lint && npm test && npm run build )
pip-audit --ignore-vuln CVE-2026-3219   # validate.yml's ignore list
( cd gui/pm-gantt && npm audit --omit=dev )
```

All of those green, then commit.

```bash
git add -A
git commit -m "release: v0.2.0"
test "$(git rev-parse HEAD^)" = "$WIP"
git rev-parse --verify HEAD:sr
SOURCE=$(git rev-parse HEAD)
```

The next step runs the export in the private development repository's export instructions, with `--source` `$SOURCE`, and pushes the printed `tree/v0.2.0` tag to the private remote, never a `v*` tag. On the public repository, push the printed branch and open the PR titled `release: v0.2.0`.

### B.3 Merge, manual tag re-push, verify

Identical to A.3 with these adjustments:

- The tag is `v0.2.0` (not `-rcN`).
- The `pypi` environment requires approval (step 2.12a). After
  the publish job appears, a person listed under “Required reviewers” approves the deployment
  using “Review deployments” on the run page. Do not treat `waiting` as a hang.
- Smoke install from real PyPI:

  ```bash
  python -m venv /tmp/smoke
  /tmp/smoke/bin/pip install --upgrade pip
  /tmp/smoke/bin/pip install specy-road==0.2.0
  /tmp/smoke/bin/specy-road --help
  /tmp/smoke/bin/python -c "import specy_road; print(specy_road.__version__)"
  ```

### B.4 Fast-forward and cleanup

Same as A.4, including the return to `$PRIVATE` before the worktree removal and the WIP and `dev` updates, with `v0.2.0` and `tree/v0.2.0` in place of `v0.2.0-rc1` and `tree/v0.2.0-rc1`. The three-file apply onto the WIP line stays. `git merge --ff-only` of the source commit into private `dev` runs only when `dev` is its ancestor; otherwise stop and follow A.4's recovery. On the public repository, delete `chore/release-v0-2-0` and any `cursor/*` session aliases. Do not push a `v*` tag to the private remote.

## 6. Recovery: "If something goes wrong"

Each entry maps a real failure mode observed in production to its fix.

### ① PR title doesn't match the regex

**Symptom:** `validate-release-intent` job fails:

> PRs targeting main must declare exactly one release version. Use a
> title like 'release: v0.1.0'…

**Cause:** The title is `release: 0.1.0` (missing `v`) or `release vX.Y.Z` (missing colon) or has extra punctuation.

**Fix:** edit the PR title to exactly `release: vX.Y.Z` (or
`release: vX.Y.Z-rcN`). Re-run the workflow.

### ② `issue-link` check fails on a release PR

**Symptom:** `pr-conventions.yml` `issue-link` job fails:

> Non-chore PRs must reference an issue in the body — e.g. 'Fixes #123' or 'Refs #123'.

**Cause:** The branch is not `chore/release-...`. The release PR was
opened from a `cursor/...` or `feature/...` branch.

**Fix:** Push the same commit to a `chore/release-vX-Y-Z[-rcN]`
branch and re-open the PR from there. Alternatively, add `Refs #N`
to the PR body (where `#N` is a tracking issue) — but the
`chore/...` branch is the canonical fix.

### ③ Pre-merge version-vs-marker mismatch

**Symptom:** new pre-merge `check-release-version-vs-marker` job
(added in Phase B.1) fails:

> error: pyproject version 'X.Y.Z' does NOT match tag 'vA.B.C'…

**Cause:** `pyproject.toml`'s `project.version` is out of sync with
the PR title. Most common when an RC PR is repurposed as a final
without re-bumping the version.

**Fix:** edit `pyproject.toml` to match the PR title (PEP 440 form;
RCs are `X.Y.ZrcN`, no dash). Push the fix to the same branch.

### ④ The release tag does not trigger `release-publish.yml`

**Symptom:** PR merged, `tag-main-commit` succeeded with notice
`Created release tag 'vX.Y.Z'…`, but **no run** of
`release-publish.yml` appears in the Actions tab.

**Cause:** GitHub policy: refs created by `GITHUB_TOKEN` do **not**
trigger workflow runs (anti-recursion guard). The tag exists on the
remote but `on.push.tags` did not fire.

**Permanent fix:** set a `RELEASE_TAG_TOKEN` repository secret to a
fine-grained PAT or GitHub App token with **Contents: write** here.
`tag-main-commit` passes it to `actions/github-script`, so the tag is
created by that identity and the publish starts on its own. The job
falls back to `GITHUB_TOKEN` when the secret is absent, so an unset
secret degrades to the manual path below rather than failing the
release, and its notice says which path it took.

**Before deleting the tag, check that no publish run exists:**

```bash
gh run list --workflow release-publish.yml --branch vX.Y.Z --limit 1
```

If a run is already in progress or complete, stop — a second tag
push starts a second publish, and the duplicate upload fails.

**One-off fix (no secret, no run yet):** re-push the tag from a
local clone of the public repository so it carries a different identity.
The private remote never receives a `v*` tag.

```bash
git fetch origin --tags
git push origin :refs/tags/vX.Y.Z   # or vX.Y.Z-rcN
git push origin vX.Y.Z
```

### ⑨ The publish job sits in `waiting` and never starts

**Symptom:** `release-publish.yml` fired and `Validate` + `Build
distribution` are green, but the publish job shows a clock icon and
`gh run view` reports `status=waiting`, **not** `failed`. Nothing looks
wrong at a glance and no notification is sent.

**Cause:** the target environment requires approval. The `pypi` environment
pauses finals for approval. RCs on `testpypi` publish unattended.

```bash
gh api repos/<owner>/<repo>/actions/runs/<run-id>/pending_deployments \
  --jq '.[] | "env=\(.environment.name) can_approve=\(.current_user_can_approve) reviewers=\([.reviewers[].reviewer.login]|join(","))"'
```

**Fix:** a person listed under “Required reviewers” approves the deployment
on the run page using “Review deployments”. Only they can — anyone else sees
`current_user_can_approve: false`.

**To change the gate:** Settings → Environments → edit “Required reviewers”.
Then update step 2.12a so the matrix matches reality. Keep approval required for `pypi` because a PyPI upload cannot
be deleted or replaced.

### ⑤ `tag-main-commit` "No PR found for commit" race

**Symptom:** `main-release-tag-gate.yml` `tag-main-commit` job fails
on `push` to `main` with:

> No PR found for commit \<sha\>. main requires PR-based release
> merges with release markers.

**Cause:** GitHub's commit→PR association sometimes lags 10–30s
after merge. The job ran before the API was eventually-consistent.

**Fix:** Re-run the failed workflow from the Actions UI. The Phase
B.3 hardening (added in this same PR) makes the job retry up to 3
times with a 30s sleep between attempts, so this should be
self-healing going forward.

### ⑦ `check_release_version.py` rejects the publish

**Symptom:** `release-publish.yml` `Build distribution / Verify
pyproject version matches tag` step fails with:

> error: pyproject version 'X.Y.Zrc4' does NOT match tag 'vA.B.C'…

**Cause:** A bad merge landed the wrong commit on `main` — typically
because a tool re-used a stale head ref (this happened in the v0.1.0
release). The tag points at a `main` commit whose `pyproject.toml`
still carries the previous version.

**Fix:** This is the canary the workflow is supposed to be. **PyPI
was not polluted.** Recovery:

1. Delete the bad tag: `git push origin :refs/tags/vX.Y.Z`.
2. Inspect `main` HEAD's `pyproject.toml`. If the wrong commit is on
   `main`, a follow-up release PR with the correct version bump is
   the cleanest fix — `main` already has the bad merge, and rewriting
   `main` history is forbidden by branch protection.
3. Re-run the runbook from §A.2 / §B.2 with a fresh release PR that
   bumps the version *correctly* on top of the current `main`.

The pre-merge check added in Phase B.1 is designed to catch this
*before* the merge happens, so this footgun should be a one-time
v0.1.0 thing.

### ⑧ Stale `cursor/*` session aliases accumulate

**Symptom:** After a release, the remote has `cursor/release-...-f3d0`
or similar branches lingering.

**Cause:** The `ManagePullRequest` tool the agent uses pushes the
working branch under a fixed session ref. Multiple opens-and-aborts
across a session can leave several of these.

**Fix:** End-of-release cleanup script:

```bash
# List candidate session aliases (review before deleting)
git ls-remote --heads origin | grep 'cursor/' | awk '{print $2}' | sed 's|refs/heads/||'

# Delete each one once you've confirmed it's session debris
for b in cursor/foo-f3d0 cursor/bar-f3d0; do
  git push origin --delete "$b"
done
```

The agent does this automatically at the end of every release per the
matrix step 2.17.

## 8. Pre-release verification gate (always run, locally and in CI)

These are the gates `release-publish.yml` already runs in CI; the
agent runs them **locally first** to catch issues before opening the
PR.

Use the CI-matched environment from A.2's pre-flight. `pytest` runs before
the fixture commands, whose cache under the fixture's `.specyrd/` stops pytest
from starting (on a re-run, `rm -rf tests/fixtures/specy_road_dogfood/.specyrd` first).

```bash
# Python / roadmap
python scripts/check_release_version.py vX.Y.Z[-rcN]
pytest -q
specy-road validate --repo-root tests/fixtures/specy_road_dogfood
specy-road export   --check --repo-root tests/fixtures/specy_road_dogfood
specy-road file-limits

# PM Gantt frontend
( cd gui/pm-gantt && npm ci && npm run lint && npm test && npm run build )

# Supply-chain audits
pip-audit --ignore-vuln CVE-2026-3219   # validate.yml's ignore list
( cd gui/pm-gantt && npm audit --omit=dev )
```

The publish build unpacks the sdist and the wheel and runs `scripts/check_public_hygiene.py --promotion` on those directories before either publish job. `scripts/verify_wheel_contents.py` checks both archives for a denied member path or denied text. A failed scan stops the publish. The trusted-publisher steps are unchanged.

All eight commands must exit 0. The PM Gantt build is reproducible
byte-for-byte against `specy_road/pm_gantt_static/`; if `git status`
shows changes after the build, **commit them** as part of the release
PR (the bundle ships inside the wheel).

### 8.1 Quality measures recorded for each release

These are reports, not gates. A rise is written into the release notes
and does not fail a test, CI, or this checklist.
`python scripts/lean_metrics.py --check` prints the first two after its
other deltas.

- [ ] Each ruff quality-family total and its delta from the commit
  recorded in `scripts/ruff_quality_baseline.json`: C901, PL, B, SIM,
  RET, N, and D102/D103
- [ ] The line-width total against `scripts/line_width_baseline.json`
- [ ] The import-cycle count, from the committed report in
  `constraints/import-layers-baseline.json`

## 9. Where this runbook lives in the docs graph

| Doc | Role |
|---|---|
| **`docs/release-runbook.md`** (this file) | the canonical release playbook for humans + agents |
| [`docs/contributor-guide.md`](contributor-guide.md) | general contributor doc; the "Release process" section defers here |
| [`AGENTS.md`](../AGENTS.md) | agent entry point; cites this runbook for any release task |
| [`.github/workflows/main-release-tag-gate.yml`](../.github/workflows/main-release-tag-gate.yml) | enforces the marker; this runbook documents how to satisfy it |
| [`.github/workflows/release-publish.yml`](../.github/workflows/release-publish.yml) | does the actual publish; this runbook documents its inputs |
| [`scripts/check_release_version.py`](../scripts/check_release_version.py) | the version-vs-tag gate; this runbook documents what it checks |
| `docs/whats-new.md` | curated per-release highlights and upgrade steps, linked from the README; written at step 2.5a |

If you change any of these files, audit this runbook for staleness
in the same PR.
