# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The release-publish workflow extracts the section for the release tag
(matched by `## [vX.Y.Z]` heading), appends that release's wheel URL,
sha256 and one install line, and uses the result as the GitHub Release
body. Keep section bodies focused; link to PRs for detail.

## [Unreleased]

## [v0.3.1] - 2026-12-19

First stable v0.3.1 release. Promotes the work landed in the `v0.3.1-rc1` to `v0.3.1-rc67` candidates plus
the post-RC fixes that landed between rc67 and this final. This section is the adopter-facing summary of 0.3.1
against v0.2.3. The release-candidate sections below keep the full record of each candidate;
[`docs/whats-new.md`](docs/whats-new.md#specy-road-031) is the curated tour and
[`docs/upgrading.md`](docs/upgrading.md) the step-by-step upgrade notes.

### Headline (vs v0.2.3)

- **A review gate before finish.** You choose which models must review a leaf. The leaf lands when the gate is
  met at the exact commit being landed; a milestone gets one full review of its combined change.
- **Agents review, people decide.** Agent reviewers file `pass` or `block`. Only a person approves, with
  `approve-implementation`, and that decision is published on the integration branch so every clone reads the
  same answer.
- **Hand a leaf to an agent.** `worker delegate` starts an executor on Claude Code, Codex or Grok Build in the
  leaf's own worktree, `review delegate` starts a reviewer the same way, and `worker sync --wait` says when
  either needs you.
- **Test evidence for reviewers.** `integrity`, `impact`, `review red-green` and `review check-pre-existing`
  show what a leaf did to the tests, and a `land` check runs your tests on the merge commit before anything is
  pushed.
- **Shared checkouts stay safe.** Guard hooks for each harness, a repository lock and, on Linux, an opt-in
  worker sandbox keep agents from tripping over each other.
- **Restructure the outline without renumbering.** `move-node`, `indent`, `outdent`, `group-nodes`,
  `remove-node`, `rename-refs` and `apply` change only the ids of what you move.
- **Brainstorm v2.** Several rounds of ideas with a panel of models, quoted sources checked, and kept ideas
  promoted into the roadmap where you want them.
- **One set of agent rules for every harness**, in `.specyrd/AGENTS.md`, with a short stub in `AGENTS.md` and
  your team's rules in `.specyrd/AGENTS.team.md`.

### Added

- **Orchestration harness.** `worker delegate` starts an executor on Claude Code, Codex or Grok Build
  (formerly Cursor) in the leaf's own worktree, `review delegate` starts a reviewer the same way, and
  `worker sync --wait` reports when either needs you. `worker recover`, `worker timeline`, `worker usage` and
  `chore` cover stalled workers, cost and work without a roadmap leaf. On Linux, `worker_sandbox: bwrap`
  runs each unattended turn read-only outside its worktree.
- **Review gate.** An executor writes a READY hand-off with `specy-road ready <NODE_ID> --model <id>`;
  `review packet` assembles what reviewers read; agent reviewers file `pass` or `block` with `review record`;
  `review status` reports the gate, counted against `roadmap/orchestration.yaml` as committed on the
  integration branch. `integrity`, `impact`, `review red-green` and `review check-pre-existing` show what a
  leaf did to the tests.
- **Decisions published on the integration branch.** `approve-implementation`, `decisions accept-policy`,
  `decisions accept-deferral`, `decisions apply-rule` and `decisions close` publish a person's decision to the
  decision ledger, so every clone reads the same answer. A `human:` acceptance criterion is met only by a
  person's closed `human-action` decision.
- **One `checks:` block** in `roadmap/git-workflow.yaml` names each check command once, with `when:`
  `baseline`, `ready`, `land` or `prompt`; grind settings live under `grind:`.
- **Outline restructuring.** `move-node --id/--fill-gaps`, `indent`, `outdent`, `group-nodes`, `remove-node`,
  `rename-refs` and `apply` (with `--dry-run`) change only the ids of what you move.
- **Brainstorm v2**, the research register, and the PM GUI's **Orchestration** drawer and **Status** window.
- **Shared-checkout safety.** `session start`, `session list` and the `session guard` harness hooks, a
  repository lock, `doctor --prune` for everything the task loop leaves behind, and `worktree prune`.
- A terms list, [`docs/terminology.md`](docs/terminology.md): agents review and file a `pass` or `block`;
  only people approve or decline. The installed agent rules say to quote an ambiguous term, ask what the
  person means and wait before acting.
- `upgrade --verbose` lists the implementation-summary paths the restore notice counts.
- A reviewer can mark a criterion as impossible for the executor with `owner-decision A2: <reason>` under
  `required_changes`. `review status` names the criterion, the reason and the owner as the next actor, and
  `grind-session --status` holds the leaf.

### Changed

- **Agents review, people decide.** A person's roster entry is not a reviewer, and a person's decision
  contributes zero agent votes: it settles a shortfall or a block as a recorded decision. Agent verdicts are
  `pass` or `block`; new records, history copies and `Reviewed-by` trailers store `pass` from the first new
  record, and `reviews[].verdict` in JSON (and in the PM GUI) shows `pass` for historical `approve` records
  too.
- New review records filed with `review record --filed-by-hand` store `filed_by_hand`; records that carry
  the older `human_filed` field are still read. Such hand-filed agent evidence counts only when signed or
  when the integration branch sets `policy.count_unsigned_hand_filed_evidence: true`.
- `orchestrate plan --json` reports the effective hand-filing policy key under its new name only,
  `count_unsigned_hand_filed_evidence`, even when `roadmap/orchestration.yaml` still spells it
  `count_human_filed_reviews`.
- `/specyrd-claim` claims through targeted pickup (`specy-road do-next-available-task --under <NODE_ID>`), so
  the registration commit carries its `Review-policy:` trailer, instead of a hand-written registry row. The
  installed rules and stubs say how an executor writes READY (`specy-road ready <NODE_ID> --model <id>`,
  written in the main checkout's `work/reviews/<NODE_ID>/` from any worktree).
- `review status` and `approve-implementation` name a leaf once when it has no registered claim on the
  integration branch; that message and the changed-review-policy refusal state the cause and point to the
  docs. `review status` lists findings before the implementation summary, shows the summary as a path and
  line count (`--full` prints it), and names the person's step instead of the prompt's confirm wording.
- `review delegate` prints the person's `approve-implementation` command after a completed run that leaves
  the gate unmet at the commit under review. A failed merge landing's retry line no longer names
  `--override-on-complete`, and pickup no longer warns about the caller's own session.
- `finish-this-task --delegated-mark-for-closure` ends with a `NOT LANDED YET:` line after a successful mark
  (a leaf, an already-stamped leaf or a `--recorded-batch` group): the mark merges and pushes nothing, and
  plain `finish-this-task` lands each leaf. A refused mark and `--delegated-close` print no such line.
- When finish lands a leaf from a linked worktree and leaves it on the feature branch, its last line says how
  to remove the worktree (`specy-road worktree prune <ID> --repo-root <main project root>` for the leaf's
  worktree, `git worktree remove` for any other) instead of `git switch <integration>`, which fails while
  another checkout holds that branch. The main checkout's line is unchanged.
- `worker delegate`'s pickup notice says that edits to the pickup prompt after pickup are not in the worker's
  first-turn input and that specy-road does not track whether the file changed; with `--note` it no longer
  advises `--note FILE`.
- `upgrade` lists only other worktrees whose directories exist, and names a worktree on a claimed leaf's
  branch as taking the upgrade through its merge, without a command to run there. Its
  implementation-summary restore notice names the two changed ignore patterns and counts the existing active
  and archived summaries for current leaf ids.
- `orchestrate plan` prints each roster exclusion reason once, under "excluded from executor and reviewer
  pools:", and one `skipped:` line per leaf naming the excluded entries. `--json` is unchanged.
- A Codex executor in a linked worktree no longer gets write access to the whole shared `refs/` and `logs/`:
  it is granted only its leaf branch's ref directory under `refs/heads` and the matching `logs/refs/heads`
  directory (all of `refs/heads` for a branch with no slash), built from the claim or worker record, never from
  `HEAD`. Commits, including `git commit --only`, still work on fresh and resumed turns. Sibling branches in
  that directory stay writable, and the docs state the remaining grants: the shared `objects/` (which also
  permits deleting or replacing existing objects) and the worktree gitdir's `commondir`, `gitdir` and
  `config.worktree` when the outer sandbox is off
  ("Linked-worktree Codex executor" in [`docs/orchestration-workers.md`](docs/orchestration-workers.md)).
- Agent rules state that a coordinator that neither implemented nor reviewed a leaf may run
  `finish-this-task --delegated-mark-for-closure` once its review gate is met, that some agent harnesses
  refuse the command until the person asks for it, and to set `SPECY_ROAD_AGENT_ID` on every shell call.
  Docs: [allowing the delegated closure command once](docs/orchestration-review.md#allowing-the-delegated-closure-command-once),
  the delegated mark versus a person's decision, the decisions schema a full `upgrade` refreshes, and the
  command a Grok Build reviewer is launched with.

### Deprecated and Removed

Each command alias below is hidden from `--help`, still runs with the same effect, and prints one line
naming its replacement. These aliases and config forms are removed in **the release after 0.3.1**:

- `doctor --fix` -> `doctor --prune`.
- `branches prune [--delete]` -> `doctor --prune --kind branches`.
- `grind-session --delete-merged-branches` -> `doctor --prune --kind branches`.
- `refresh-stubs` -> `upgrade --only stubs`; `refresh-schemas` -> `upgrade --only schemas`;
  `refresh-profiles [--only API_ID]` -> `upgrade --only profiles [--profile API_ID]`.
- `update` -> `self-update`.
- `handoff status` -> `review status`; `review list <NODE_ID>` -> `review status <NODE_ID>`;
  `review-packet` -> `review packet`.
- `lessons add --rule R` -> `decisions add --kind lesson --summary R`; `lessons list` ->
  `decisions list --kind lesson`.
- `start-milestone-session` -> `milestone start`; `reconcile-milestone-status` -> `milestone status`;
  `open-milestone-pr` -> `milestone pr`.
- `scaffold-planning` -> `planning scaffold`; `author-approach` -> `planning approach`.
- `archive-node NODE_ID --hard-remove` -> `archive --hard-remove NODE_ID`.
- `review record --human-filed` -> `review record --filed-by-hand`.
- `policy.count_human_filed_reviews` -> `policy.count_unsigned_hand_filed_evidence` in
  `roadmap/orchestration.yaml` (`validate` prints a notice; both in one file is refused).
- `baseline_cmd: CMD` -> `checks: [{name: baseline, run: CMD, when: baseline}]`.
- `land_check_cmd: CMD` -> `checks: [{name: land check, run: CMD, when: land}]`.
- `verify_cmd: CMD` -> `checks: [{name: verify, run: CMD, when: prompt}]`.
- `grind_session_max_limit_waits` -> `grind.max_limit_waits`; `grind_session_max_limit_wait_hours` ->
  `grind.max_limit_wait_hours`; `grind_session_limit_wait_grace_seconds` -> `grind.limit_wait_grace_seconds`;
  `grind_session_max_empty_retries` -> `grind.max_empty_retries`; `grind_session_status_interval_minutes` ->
  `grind.status_interval_minutes`.
- The `[gui-next]` extra -> `[gui]` (the same dependencies).
- The import paths `specy_road.review_defer`, `review_deferral`, `review_strong`, `review_resumed_delta`,
  `review_eligible`, `review_ready_merge`, `changelog_check`, `review_bookkeeping`, `review_gate_agreement`
  and `review_policy_ref` warn on import; their replacements are listed under rc5's Deprecated section.
- The pointer pages `docs/orchestration-roster.md`, `docs/orchestration-chores.md`, `docs/architecture.md`,
  `docs/install-release-candidates.md`, `docs/pm-gui-brainstorm.md`, `docs/pm-llm-review.md` and
  `docs/optional-ai-tooling-patterns.md` -> the docs named in each page.

The review-before-finish switch, `require_implementation_review_before_finish`, stays in
`roadmap/git-workflow.yaml` unchanged; it has no older spelling. `registry-prune` is current, not deprecated.

The decision commands renamed in rc67 follow the maintainer's final mapping. They print a deprecation line
(`SPECY_ROAD_SILENCE_DEPRECATIONS=1` hides it) and stay callable through at least the later of two more minor
releases and 12 months:

- `mark-implementation-reviewed` -> `approve-implementation` (a person's decision).
- `mark-implementation-reviewed --yes` -> `finish-this-task --delegated-mark-for-closure`; a published group
  adds `--recorded-batch FULL_OID`.
- `mark-implementation-reviewed MILESTONE_ID --yes` -> `finish-this-task --delegated-close MILESTONE_ID`.
- `review operator-decision ID --decision approve` -> `approve-implementation ID`.
- `review operator-decision ID --decision accept-with-limits --rule RULE` -> `decisions apply-rule ID --rule RULE`.
- `review accept-policy` -> `decisions accept-policy`; `review defer` -> `decisions accept-deferral`.

`review record --verdict approve` -> `review record --verdict pass` files a `pass` with one deprecation line,
for at least two releases or 12 months; historical `approve` records stay readable and keep their signatures.

Removed: the generic copy-paste prompts (`cleanup_prompts.md`, `compliance_prompts.md`,
`features_changes_debuging_prompts.md`, `optional-agent-review-prompts.md`); use your harness's built-in
review, cleanup and security skills.

### Fixed

- A coordinator on one integration branch no longer reports a worker claimed on another line as orphaned:
  each held worker is judged against the integration refs it was claimed on, for listing, sync, capacity
  and `worker terminate --orphaned`.
- `worktree prune <ID> --yes` and `doctor --prune --kind worktrees --yes` copy a worktree's leaf-local
  `work/reviews/<ID>/` files to `work/reviews/<ID>/recovered/<worktree>/` in the coordinating checkout before
  removing the tree, and their previews say what they preserve and what they delete.
- Pickup on a branch other than the trusted integration branch refuses when that branch's committed review
  rules differ from the trusted policy, naming each difference.

- When a landing fails (the land check fails, or the integration push is rejected), `finish` returns the local
  integration branch to its pre-merge commit and keeps a person's edits to tracked files made during the land
  check. If the edit prevents that rollback, `finish` reports the edited path and the pre-merge commit instead.
- A leaf with a contract problem now gets `contract_problem` from the review gate when the committed
  `roadmap/git-workflow.yaml` policy or project layout cannot be read or parsed, instead of being judged
  under a default policy. A readable policy behaves as before.
- `abort-task-pickup` refuses while a worker for the leaf is still starting, as it already did while one was
  running.
- The PM GUI's dev-only `vite` dependency moves to 8.3.8, past GHSA-p4f5-76q4-ffq7 (dev server only); the
  shipped GUI bundle was rebuilt and is otherwise unchanged.

### Known issues (deferred past 0.3.1)

- Stopping `specy-road gui` with SIGTERM can leave its server child process running; stop it by its process id.
- A worker delegated for a leaf claimed on an alternate integration line records the configured integration line
  (`SPECY_ROAD_INTEGRATION_BRANCH` or `roadmap/git-workflow.yaml`), so `worker list` can show it as orphaned while
  it runs. Set `SPECY_ROAD_INTEGRATION_BRANCH` to the claim's line when delegating.
- If the project's roadmap cannot be loaded, `doctor` stops with exit 1 when a linked worktree has
  `work/reviews/` files, and prints none of its other findings. Fix the roadmap first (`specy-road validate`
  names the problem), then run `doctor` again.
- If `approve-implementation` stops because the leaf's implementation summary is missing, your decision is
  already published. Commit the summary and run the same command again: it stamps the leaf with that decision
  and does not ask for your words again.

### Upgrading

1. **Upgrade every participating checkout first.** Before the first `pass` record is written, upgrade every
   checkout and worker that files reviews, evaluates the gate, marks or finishes a leaf. An older specy-road
   rejects a `pass` record. If an evaluator is reverted to an older version after `pass` evidence exists, it
   can miss those passing reviews, reopen a gate and refuse to mark or finish; restore the upgraded
   evaluator before using that checkout for a gate decision.
2. **Run `specy-road upgrade`** in each project. It refreshes the schemas (the decisions schema among them:
   commit it on the integration branch so the gate can read published decisions), the managed blocks, agent
   rules and stubs, and rewrites `baseline_cmd`, `land_check_cmd` and `verify_cmd` into one `checks:` block
   and the old grind keys under `grind:`.
3. **Who counts.** A person's decision contributes zero agent votes. An eligible agent's evidence that a
   person files with `review record --filed-by-hand` counts only when signed or under
   `policy.count_unsigned_hand_filed_evidence`. Rename `count_human_filed_reviews` to
   `count_unsigned_hand_filed_evidence` only after every checkout runs 0.3.1: a committed rename is a
   review-policy change, so claimed leaves need `decisions accept-policy`.
4. **Strict reruns.** With `policy.reviewer_reruns_required: true`, a passing review counts only with a
   classified executed command and its integer exit code. Review records filed by rc6-era `review delegate`
   carry only the older `commands_rerun` list and do not count: re-review those leaves, or turn strict reruns
   off. Known limitation: a read-only Grok Build reviewer runs no command, so it cannot satisfy strict reruns;
   choose another reviewer family for that policy or turn it off.
5. Use the new command names above, and see [`docs/upgrading.md`](docs/upgrading.md) for reconfirming older
   review deferrals, recovering implementation summaries hidden by rc6 and re-reviewing leaves that cover a
   sibling repository.

## [v0.3.1-rc67] - 2026-12-15

Next prerelease for v0.3.1 after rc6. Routed to TestPyPI by release-publish.yml.
Install with the sha256-checked wheel recipe in
[`docs/install-and-usage.md`](docs/install-and-usage.md#install-a-release-candidate-testpypi)
(never TestPyPI as an index).

This candidate separates what agents do from what people do. Agents review and file a `pass` or
`block`; only a person approves, and a person's decision is published to the integration branch,
where every clone reads the same answer. The commands that record a person's decision have new
names; the old names still work and print a deprecation notice. Existing adopters upgrade every
checkout that files or evaluates reviews before the first new review is filed, then run
`specy-road upgrade` and read *From rc6 to rc67* in
[`docs/whats-new.md`](docs/whats-new.md#specy-road-031).

### Deferred past 0.3.1rc67

- **Not tested on a clean install in this candidate:** the worker and brainstorm scenarios of the sandbox
  runbook (sections 5 and 6) were rehearsed on a development machine, not on a clean guest. Treat
  `worker delegate` and brainstorm on a fresh install as untested in this candidate.
- **Known issue:** three PM GUI settings test actions accept requests without the GUI's write header, so a web
  page open in the same browser could make the GUI send a stored token to an address of the page's choosing.
- **Known issue:** the Linux worker sandbox leaves the user session bus reachable, so a harness inside it can
  ask the user service manager to start a command outside the sandbox. The sandbox guards against mistakes,
  not against a hostile agent.
- **Known issue:** where the platform has no directory descriptors (Windows), the symlink guard is a re-check
  right before the replace.
- **Known issue:** the composer-2.5 exclusion covers declared configuration, not a model hidden in a script,
  wrapper or environment variable.
- **Known issue:** `upgrade` still reads the caller's own git config files in the checkout.
- Twenty files are over the 750-line alert and at or under the 1,000-line cap: eleven package modules (among
  them `review_packet.py` at 998 lines and `review_cli.py` at 996), seven test files (`test_review_policy_pin.py`
  at 1,000) and two docs.
- Quality measures (reports, not gates), against the recorded baselines: ruff PL +666, B +12, SIM +10, RET +3,
  N +6, D102/D103 +379, C901 unchanged; lines over 100 characters +1,623. The canonical command count is 62
  against the recorded bound of 61, as in rc6.

### Changed

- **Breaking: agents review, people decide.** A person's roster entry no longer counts as a review in
  filing, reviewer assignment, the tally or milestone close. A person settles a shortfall or a block with a
  recorded decision instead. In a project with no agent reviewers, a plain or behavioural leaf with only a
  review shortfall is settled with one `accept`; a block, a trust-tier leaf or a team policy asks for the
  person's own words. `validate` and `why-blocked` print the close command for such a project once a
  milestone's leaves have landed. An old person approval that is stamped but not landed is evaluated again.
- **Breaking: new names for the decision commands.** The old spellings still run, keep their effects and print
  one deprecation line on stderr naming the replacement (set `SPECY_ROAD_SILENCE_DEPRECATIONS=1` to silence
  it). They are hidden from `--help` and stay for at least two more minor releases and 12 months.
  - `mark-implementation-reviewed` (a person's decision) is now `approve-implementation`. On a claimed leaf with
    an outstanding offer it publishes the decision, then stamps the leaf; explicit IDs on the integration
    branch publish only. One confirmation covers a group of compatible leaves.
  - `mark-implementation-reviewed --yes` is now `finish-this-task --delegated-mark-for-closure` in the claimed
    checkout; a published group adds `--recorded-batch FULL_OID`, which works from any checkout of the
    repository.
  - `mark-implementation-reviewed MILESTONE_ID --yes` is now `finish-this-task --delegated-close MILESTONE_ID`.
  - `review operator-decision ID --decision approve` is now `approve-implementation ID`.
  - `review accept-policy` is now `decisions accept-policy`; `review defer` is now
    `decisions accept-deferral`.
  - `review operator-decision ID --decision accept-with-limits --rule RULE` is now
    `decisions apply-rule ID --rule RULE`.
  - `approve-implementation` has no `--yes` or `--no-prompt`. A coordinator records a person's chat decision
    with `--expect HASH --quote WORDS --session LOCATOR` and explicit IDs. `--with-limits` is a quoted,
    single-leaf decision.
- `approve-implementation` works from any checkout of the project. With no ID it selects the claim for the
  current branch. Explicit IDs select those leaves and milestones on the integration branch, whatever branch
  you are on. In a clone that cannot read the review files, it says the evidence is not readable here and
  where to retry. Every direct confirmation needs an interactive terminal and a caller with no agent marker.
- **Breaking: agent verdicts are `pass` or `block`.** New records, history copies and `Reviewed-by` trailers
  store `pass` for a positive verdict. `--verdict approve` still files a `pass` and prints one deprecation
  line. Historical `approve` records stay readable and keep their signatures. `reviews[].verdict` in JSON
  output (and in the PM GUI's orchestration data) now shows `pass` for either spelling; update consumers that
  compare it. An older specy-road rejects a `pass` record, so upgrade every checkout that files or evaluates
  reviews before the first new one.
- **Breaking: older review-block deferrals need a person again.** Review-block deferrals recorded before this
  release by an older version no longer settle blocks on their own. After upgrading, a person reconfirms each
  one with `specy-road decisions accept-deferral <ID> --rca <file>`; until then those blocks count again
  ([Upgrading](docs/upgrading.md#reconfirm-an-older-review-deferral)).
- **Renamed:** `review record --human-filed` is now `--filed-by-hand`, and
  `policy.count_unsigned_hand_filed_evidence` replaces `policy.count_human_filed_reviews`. The old spellings
  are aliases until the release after 0.3.1; using both in one call or one file is refused.
- Person decisions, policy acceptances, deferrals and `human:` criterion answers are published to the
  decision ledger on the integration branch in one commit. The gate reads them there, so independent clones
  reach the same result, and a decision edited on a leaf branch grants nothing. Replaying a published decision
  returns its original receipt.
- `decisions accept-policy` takes several leaf IDs or `--all-open`, fetches before it scans, shows each change
  with the commit that made it, and publishes the batch in one commit after one `accept`. `--expect` requires
  the same offer you saw.
- `decisions accept-deferral` and `decisions close` take `--expect`, and the answer the gate uses is the one
  committed on the integration branch for that exact criterion and text.
- A policy edit that only changes scheduling (capacity, a paused author, an exclusion) no longer holds open
  claims; a change to routing, keys, roles or harness still does.
- Review packets show the acceptance criteria as committed at the reviewed commit and on the integration
  branch, and a difference between the two holds the leaf (`contract_problem`) until the reviews cover the
  reconciled text.
- A review tier is read from the integration branch. `trust`, `trust boundary` and common punctuation or
  trailing explanations are recognised; a missing or unknown tier grants no standing-rule or one-fix privilege.
- `policy.reviewer_reruns_required` counts only classified `command_evidence` entries that ran a command and
  report an integer exit code. Inspections and refused commands do not count. Historical `commands_rerun`
  lists show as unclassified.
- `orchestrate plan` prefers executors and reviewers whose model has no recorded guidance bypass. A flagged
  model is used only with `allow_guidance_bypass_model: true` committed on its roster entry, and each launch
  then prints one warning. Without it, `worker delegate`, `review delegate` and `prompt` refuse an explicitly
  named flagged entry before launch, and `validate` and `doctor` warn.
- `finish-this-task` publishes the integration branch first and any requested feature push after it. A strict
  local landing does no network publication, and a conflicting `--push` is refused before bookkeeping.
- Child processes of a reviewer, executor, root-cause or coordinator run get that role. Person-only commands
  refuse any caller with a worker, harness or agent-role marker, even at a terminal.
- The installed agent guidance says that agents review and only people approve or decline, how to ask a person
  for a decision, and how to record a person's words. A new `docs/terminology.md` lists the terms. Run
  `specy-road upgrade` to refresh the managed blocks.
- Planner checklists check each acceptance criterion against the sources and tools available before
  delegation.
- Docs, adoption prompts, shipped templates and printed messages name the editor and its agent Grok Build
  (formerly Cursor). The `cursor` harness, roster and `--ai`/`--format` values, `.cursor/` paths, `CURSOR_*`
  variables and the `agent` binary are unchanged.

### Added

- `worker delegate --note FILE` puts a coordinator note in the executor's first turn, and with `--rework` after
  accepted root-cause guidance. The result names the launch file and its SHA-256.
- `finish-this-task --migrate-open-questions --repo-root ABSOLUTE_LEAF` moves open questions an older version
  wrote on a leaf branch to the integration ledger, then exits without landing.
- A reviewer can mark a criterion as impossible for the executor with `owner-decision A2: <reason>` under
  `required_changes`. `review status` names the criterion, the reason and the owner as the next actor, and
  `grind-session --status` holds the leaf.
- `session list` shows the caller's presence ID and where it came from. Each delegated worker gets its own
  presence ID, and `worker terminate` and `worker recover` retire only that worker's session.
- `worker delegate` warns that a Codex worker does not inherit project trust and so runs without project-local
  hooks, and a turn on which Codex reports disabled project configuration gets a `project_config_disabled`
  post-run finding.
- The PM GUI shows the review cards, counts and holds the gate actually evaluates, and hands a shortfall to the
  terminal command a person runs.

### Fixed

- A covered sibling repository is compared at the checkout the reviewer read. A sibling repository that the
  leaf's touch zones do not cover no longer makes its review stale, and status names the record, the sibling
  path and the cause.
- A linked worktree of the project itself is no longer treated as a sibling repository by `validate` or the
  review gate. The nested-repository warning lists exactly the repositories git does not ignore.
- `finish-this-task` lands a reviewed fix on the same leaf after a failed land check, and a second failure
  leaves the remote integration branch where it was.
- `upgrade` restores the visibility of implementation summaries that rc6's `.gitignore` block hid under
  `implementation_summary: commit`, says once which paths it restored, and keeps a committed summary's
  bytes. See [Upgrading](docs/upgrading.md#recover-implementation-summaries-after-rc6).
- A roadmap merge from the integration branch keeps a leaf's reviews only when the merge is proved neutral; a
  merge that invents, drops or rewrites work needs fresh reviews.
- `worker sync` reports `unknown` when it cannot prove a worker's process has exited (for example from another
  PID namespace), and keeps the worker's slot and lease. `worker terminate` offers a person a record-only close
  for such a worker.
- A Codex executor in a linked worktree gets write access to exactly the paths its hand-off needs.
- Grok Build shell output that merely quotes denial text is no longer read as a permission refusal.
- `finish-this-task --delegated-mark-for-closure` no longer voids the reviews it just checked on a leaf with no
  root commit past its registration (code only in sibling repositories).
- Text round-trips exactly on every path that writes and reads back, or rewrites, a file: CRLF, a lone CR,
  U+0085, U+2028 and U+2029 survive in planning sheets, review lessons, `orchestration.yaml`,
  `git-workflow.yaml`, model profiles, briefs, prompts, review packets, PR bodies and sessions. `digest
  --check`, `export --check` and finish no longer report drift for a roadmap title holding CR or CRLF.
- `abort-task-pickup` from a leaf worktree releases the claim without switching the main checkout, and
  `--park` renames `feature/rm-<codename>` to `parked/rm-<codename>` instead of deleting the branch.
- `decisions accept-policy --all-open` no longer aborts when one registered branch is missing from this clone.
  It names that claim with its retry command and accepts the readable changes.
- A `cursor` roster entry with no `harness_model` or `channels.cli` launches with its roster `id` instead of
  the profile's `api_id`, and a model-mismatch warning names the model passed, the model reported and where
  the request came from.
- `prompt --channel cli --run` checks the parse-repair launch against the same argument size limit as the
  first launch, and parses a long reviewer answer in linear time.
- The known issue from rc6 that operator decisions were read from the branch under review is fixed: the gate
  reads them from the integration branch.

### Security

- Review-block deferrals: only a person-confirmed receipt from `specy-road decisions accept-deferral` defers a
  reviewer's block, and only that reviewer's block at the reviewed commit; an ordinary closed decision no
  longer does.

## [v0.3.1-rc6] - 2026-12-05

Sixth prerelease for v0.3.1. Routed to TestPyPI by release-publish.yml.
Install with the sha256-checked wheel recipe in
[`docs/install-and-usage.md`](docs/install-and-usage.md#install-a-release-candidate-testpypi)
(never TestPyPI as an index).

rc6 fixes the rc5 field reports (macOS copy, Codex review schema, merge-mode finish on another
branch's claim, a reviewer's block followed by text) and ships the remaining hint, GUI and upgrade
fixes. Security fixes for the issues below are not in this candidate. Existing adopters run
`specy-road upgrade` and read *From rc5 to rc6* in
[`docs/whats-new.md`](docs/whats-new.md#specy-road-031).

### Deferred past 0.3.1rc6

- **Not tested on a clean install in this candidate:** the worker and brainstorm scenarios of the sandbox
  runbook (sections 5 and 6) were rehearsed on a development machine, not on a clean guest. Of the other
  sections, only the steps that need no harness ran on a clean guest, and some of those only in part. Treat
  `worker delegate` and brainstorm on a fresh install as untested in this candidate.
- **Known issue:** operator decisions are read from the branch under review. A leaf branch can carry a change
  to `roadmap/decisions.yaml` that clears a reviewer's block, also with `signed_reviews` on. Read every
  `decisions.yaml` change in a leaf's diff before you finish it.
- **Known issue:** three PM GUI settings test actions accept requests without the GUI's write header, so a web
  page open in the same browser could make the GUI send a stored token to an address of the page's choosing.
- **Known issue:** the Linux worker sandbox leaves the user session bus reachable, so a harness inside it can
  ask the user service manager to start a command outside the sandbox. The sandbox guards against mistakes,
  not against a hostile agent.
- **Known issue:** where the platform has no directory descriptors (Windows), the symlink guard is a re-check
  right before the replace.
- **Known issue:** the composer-2.5 exclusion covers declared configuration, not a model hidden in a script,
  wrapper or environment variable.
- **Known issue:** `upgrade` still reads the caller's own git config files in the checkout.
- Fourteen files are over the 750-line alert and at or under the 1,000-line cap: eight package modules (among
  them `upgrade.py` at 999 lines), four test files and two docs (the release runbook at 1,000).
- Quality measures (reports, not gates), against the recorded baselines: ruff PL +192, B +6, SIM +6, RET +1, N +5,
  D102/D103 +249, C901 unchanged; lines over 100 characters +869. The canonical command count is 62 against the
  recorded bound of 61: `registry-prune` is a canonical command again (see Fixed).

### Added

- `"claude_md_block": "none"` in the git root's `.specyrd/manifest.json` keeps `upgrade` and `upgrade --only stubs` (and their `--dry-run`) from inserting or rewriting the managed block in a hand-maintained `CLAUDE.md`; absent or `"managed"` is unchanged, a JSON null is refused, and `none` does not remove a block already there.

### Changed

- **Promotion drops the root `.specyrd/manifest.json`.** `scripts/check_public_hygiene.py --drop-denied` now removes
  the working line's own init manifest from the release tree, and the promotion check refuses it; manifests under
  `specy_road/templates/` and `tests/parity/` still ship. The release runbook builds the release worktree beside the
  checkout instead of the system temp folder, runs `pytest` before the fixture commands in a CI-matched environment,
  diffs trees from the previous tag, sets the test apps' remote HEAD and brings the release's CHANGELOG, whats-new
  page and version back to the working line.
- `brainstorm start` without `--slug` exits non-zero and changes no file when the derived slug
  already names a session, and prints the `--slug` command that reopens it. With `--slug`, start
  reopens that session as before.
- Diverge round prompts and shard prompts list `brainstorm start` among the commands the agent
  must not run.
- `docs/brainstorming.md`, `brainstorm -h` and the integration-branch warning from `start` describe
  the session file as ignored by the scaffold's managed `.gitignore`.

### Fixed

- A reviewer block whose JSON object is followed by more text is filed, and its notes say that text followed it. An approve still has to end the message. `prompt --channel cli --run` gives a parse failure one repair turn, as `review delegate` does.
  The repair turn uses the prompt file that launch was given, including `--output`.
  A block followed by an unfinished JSON fragment is kept the same way.
- `apply --help` says the file is a top-level list (or a `changes:` list) and gives one add-node
  example (long option names `parent_id`, `sibling_order`, singular `touch_zone` and `dependency`,
  repeatable) and one edit-node example (`set:` takes node field names, such as `touch_zones`).
- `grind-session --plan --under` lists every gate in that subtree that is not Complete, including
  one nothing depends on, in the JSON, the text and the totals. A gate outside the subtree that
  blocks nothing in it is left out.
- `finish-this-task` in merge mode exits 1 before the bookkeeping commit when the leaf's registration commit is on neither the local nor the remote-tracking ref of the configured integration branch, and names `SPECY_ROAD_INTEGRATION_BRANCH` or `--on-complete pr` as the way to land it.
- `upgrade` and `upgrade --dry-run` name how many non-scaffold files under `work/` are tracked, and that new files there will not show in `git status`.
- `upgrade` records the running version in an existing `.specyrd/manifest.json` and lists it in `--dry-run`;
  it still creates no manifest where none exists.
- `upgrade` writes a missing `roadmap.md` when validate passes (listed by `--dry-run`), so `export --check`
  passes after one run.
- The `checks:` migration of `roadmap/git-workflow.yaml` puts `checks:` where the first legacy key was, so
  the comment above that key stays above it.
- With a nested project root, `upgrade` and `upgrade --dry-run` name the files they write from the git root
  (`sr/schemas/...`, `sr/roadmap.md`), as they already named the agent guide and the stubs.
- `upgrade --prune` no longer fails when a directory it removes still holds a file of yours (an ignored
  one): it keeps that directory, names it and applies the rest.
- `upgrade` writes each file into the checkout by atomic replace, so an interrupted run cannot leave one
  truncated.
- `project.license` is the SPDX expression `MIT`, `project.license-files` lists `LICENSE`, and the build requires setuptools >= 77.0.0, the first release that accepts that form.
- PM GUI Status, with Until and Under both empty, asks for a scope and sends no request instead of showing the server's refusal as an error (it no longer uses the milestone session's parent; pass Under). The CLI keeps that fallback.
- PM GUI Publish, after a successful publish, shows the commit's short sha, the branch and whether it was pushed.
- **Security:** the tool-call guard judges the command in a `case` arm as it judges that command alone, so `case a in a) $X;; esac` and `case a in a) sudo -Q $X;; esac` are refused, and a word made only of `)` that closes open subshells is no longer read as a path or branch, so `( (git commit ))` is refused like `git commit`. Newly refused: a case-arm command refused on its own, a quoted first word ending in `)` before a refused command, and a commit inside subshells closed by words made only of `)` (`( (git commit ))`); `( (git checkout ))` and `( (git restore ))` are now allowed.
- `specy-road registry-prune` is no longer deprecated: it prints no deprecation line and its help no longer
  points at `doctor`. `doctor --prune` leaves a stale registry row whose leaf is not Complete and names
  `registry-prune --remove` for it, the only command that removes such a row. It stays out of the top-level
  `specy-road --help` list.
- Hints and messages name the current commands instead of deprecated aliases: `upgrade --only stubs`,
  `upgrade --only schemas` and `upgrade --only profiles` (with `--profile` and `--render`) for the refresh
  commands, `upgrade` in `init project`'s refusal and `--force` help, `milestone start|status|pr` for the
  milestone-session commands, `planning scaffold` and `planning approach` for the planning commands, and
  `doctor --prune --kind branches` in `finish-this-task`'s `on_complete: pr` text and its `--delete-branch`
  refusal.
- Executor briefs and reviewer prompts name the `checks:` entry with `when: prompt` as the way to set the leaf
  test command, instead of `verify_cmd`.
- `finish-this-task` no longer tells you to commit an implementation summary it finds uncommitted (as
  `implementation_summary: local` leaves it); it notes the copy it kept beside the reviews.
- The warning when the running specy-road is older than the version a project records says the project was
  upgraded to that version and to upgrade this install, then names an older install earlier on `PATH` as the
  other cause.
- Codex reviewers receive a strict output schema with no `$ref` beside another keyword, and a harness `invalid_request_error` is recorded as a toolkit fault instead of an incomplete rerun. Handoff status names that fault: the run line gives the reason, the problem names the refusal and offers no rerun, and the gate note names the reviewer-failure event.
- Shipped model-profile templates and public docs no longer cite private research paths, operator notes or a private sandbox service; a repo test keeps them out of `specy_road/templates/`.
- Loading the roadmap reads each committed model profile once per process, and only when the commit is a full sha, so a command no longer repeats those git reads for every held milestone.
- On macOS, `upgrade` and `init` no longer crash while copying a schema or shipped doc: `safe_write.copy` keeps the file's mode and times without passing a descriptor to `chflags`.

## [v0.3.1-rc5] - 2026-11-24

Fifth prerelease for v0.3.1. Routed to TestPyPI by release-publish.yml.
Install with the sha256-checked wheel recipe in
[`docs/install-and-usage.md`](docs/install-and-usage.md#install-a-release-candidate-testpypi)
(never TestPyPI as an index).

rc5 closes the `GIT_DIR` limit and narrows the symlink, composer-2.5 and git-config limits that rc4 deferred
(what remains is under Deferred), adds the steering-files guard rc4 moved to this candidate, makes a `human:`
acceptance criterion something only a person can close, and folds the cleanup, refresh, review, milestone and planning commands into fewer
names. Existing adopters run `specy-road upgrade` and read *From rc4 to rc5* in
[`docs/whats-new.md`](docs/whats-new.md#specy-road-031): `human:` criteria, the `work/` ignore rule, the
renamed commands, the `checks:` block and the symlink refusals change behaviour.

### Headline changes since rc4

- **A person closes a `human:` criterion.** It is met only by a person's closed `kind: human-action` entry in
  `roadmap/decisions.yaml`; planning-sheet `A#:` lines no longer count and `finish-this-task` refuses until
  the entry is closed.
- **Writers refuse symlinks.** Setup, upgrade, review and publish writers refuse a symlink on the path instead
  of following it out of the repository.
- **`upgrade` ignores the caller's `GIT_*` variables**, in real and dry runs, and prints one report of what it
  changed.
- **One cleanup command.** `doctor --prune` plans and removes merged branches, worktrees and stale registry
  rows; it never deletes an unmerged branch.
- **Fewer command names.** `review status`, `review packet`, `milestone start|status|pr`,
  `planning scaffold|approach`, `upgrade --only stubs|schemas|profiles` and `self-update` replace the older
  names, which still work in 0.3.1 and print their replacement (see Deprecated).
- **One `checks:` block** in `roadmap/git-workflow.yaml` names each check once with the stage it runs at.
- **Steering files need an exact touch zone.** `finish-this-task` refuses a branch that changes harness config
  or hooks, shell startup files or the roadmap policy files unless a touch zone names that exact path.
- **PM GUI: a read-only Orchestration drawer** shows each leaf's claim, workers, worktrees, READY commit and
  review verdicts.

### Deferred past 0.3.1rc5

- **Not tested on a clean install in this candidate:** workers, reviewers and brainstorm on real harnesses
  (sandbox runbook sections 5 and 6). They were rehearsed on a development machine with Claude Code, Codex and
  Cursor, on a wheel built from the same source before the release commit, with documented workarounds for
  Codex and Cursor. Treat `worker delegate` and brainstorm on a fresh install as untested until
  the final.
- The pre-release pass also left open, for the final: a harness-run review in the leaf-loop check (it used a
  hand-filed record), the full review of the changes since rc4 (dependencies, supply chain, subprocess use and
  the GUI write surface were checked), and the harness steps of sandbox runbook sections 1 to 4, 7 and 9.
- **Known issue:** where the platform has no directory descriptors (Windows), the symlink guard is a re-check
  right before the replace.
- **Known issue:** the composer-2.5 exclusion covers declared configuration, not a model hidden in a script,
  wrapper or environment variable.
- **Known issue:** `upgrade` still reads the caller's own git config files in the checkout.
- **Known issue:** some hints still name a deprecated command (for example `refresh-schemas`,
  `branches prune --delete`, `registry-prune --remove`).
- Two test files are over the 750-line alert (under the 1,000-line cap).
- Quality measures (reports, not gates), against the recorded baselines: ruff PL +171, B +6, SIM +5, RET +1, N +5,
  D102/D103 +241, C901 unchanged; lines over 100 characters +794.

### Added

- `finish-this-task` refuses, before its bookkeeping commit, a branch that changes a steering file
  (harness config and hooks, shell startup files, and the three roadmap policy files) unless a touch zone names
  that exact path; a directory or glob zone does not count. See `docs/orchestration-steering-files.md`.

- `checks:` in `roadmap/git-workflow.yaml` names each check command once with `when:` (`baseline`, `ready`, `land`,
  `prompt`): pickup's baseline, the land check under `land: push` and `land: local`, and the leaf test command the
  prompts give, as `baseline_cmd`, `land_check_cmd` and `verify_cmd` did, plus `ready` entries, which `specy-road
  ready` runs before its `--run` commands. Entries of one stage run in file order until one fails;
  `--baseline-cmd` and `--land-check-cmd` still replace a stage for one run (an empty value runs none). The review
  switch `require_implementation_review_before_finish` stays where it is. See `docs/git-workflow.md` (Checks) and
  Deprecated.

- `specy-road milestone start|status|pr` and `specy-road planning scaffold|approach` group the milestone-session and
  planning commands, with the old commands' flags and output, and `specy-road archive --hard-remove NODE_ID`
  deletes a node outright as `archive-node NODE_ID --hard-remove` did (it refuses `--auto`, `--deep`,
  `--dry-run` and `--force` beside it). The old names are deprecated aliases (see Deprecated).

- PM GUI: a read-only **Orchestration** drawer (header button) shows each leaf's claim and workers, served by the new
  `GET /api/orchestration` (`specy_road.orchestration`'s snapshot of the main checkout's project, unchanged); it
  refreshes every 15 s only while open and its buttons copy `specy-road worker status|open` and `review status`
  commands. Each leaf's **Detail**, also in the node edit dialog, shows its worktrees (dirty, ahead / behind), the
  READY commit, review verdicts with fresh-for-HEAD, the gate state and holds. The outline shows one badge per leaf
  (blocked, held, exited_failed, stalled, running, READY awaiting review, approved, claimed, …) whose hover
  summarises the leaf and whose click opens the drawer on it. A server without the route shows no badges. See
  `docs/pm-gui.md` (Orchestration drawer).

- PM GUI: the PM can answer an open ledger question or approve a claimed leaf over reviewer blocks from the Status window (`POST /api/pm-decisions`), recorded as an operator decision with the new optional `channel: pm-gui` (refresh copied schemas with `specy-road refresh-schemas`) and committed alone on the integration branch, never in the GUI's checkout. It needs the code `specy-road gui` prints once at startup (memory only; none under `--read-only`) and a review step before **Record decision**. `grind-session --status` lists these under **Decided in the GUI, not yet processed** (`decisions.gui_pending`) until a coordinator processes them, and each evaluated claimed leaf gains `commit`, `can_approve_over_block` and `settles`; the orchestrate skill pulls before each status check and processes them. An approval is usable only in the clone that ran the GUI. See `docs/pm-gui.md` (PM decisions in the Status window).

- PM GUI: a **Status** button opens a read-only modal with the grind status, served unchanged by the new `GET /api/grind-status?until=&under=` (`400` with the CLI's message where `grind-session --status` exits 2). It shows **Last updated** with the report's age, refreshes on an interval (Off, 30 s, 60 s by default, 2 min, 5 min) only while open, and has a **Refresh now** icon; the scope fields and the interval are per-repo browser preferences. `docs/pm-workflow.md` gains "Which checkout to run the GUI from". See `docs/pm-gui.md` (Status modal).

- `specy-road grind-session --status` reports a goal's leaves by state (held, active, ready, waiting, finished awaiting merge, not pickable), a completion range from roadmap history, the open decisions and held leaves waiting on a person with the next step each record names, and open brainstorm and presence sessions. The scope is `--until`, `--under`, both, or the milestone session's parent; `--json` prints one object. It fetches nothing and writes nothing but the history cache. `--watch [MINUTES]` repeats it until Ctrl+C, every `grind_session_status_interval_minutes` (new optional `git-workflow.yaml` key, default 30). The orchestrate and grind-session skills tell the coordinator to post the status at the start of a grind and on that interval. See `docs/grind-session.md` (Status: `--status`).

- `specy-road ready --fix-of <model>@<sha>` names the one block a fix commit answers, as a new optional READY
  field `fix_of` (`handoff.schema.json`). While that READY is current, another family's
  approval of the blocked commit counts at the fix commit when the named record is that commit's only block, the
  blocked commit is the fix's sole parent, every changed path was in the leaf's zones at the blocked commit, the
  integration branch's sheet names tier `plain` or `behavioural`, and `delta_review`, a `--full` packet and the
  integrity report allow it; otherwise the approval is stale as before and `handoff status` says why. The blocker
  must still approve the fix commit, and its reviewer prompt lists its findings and the fix diff for a fix check.
  See `docs/orchestration-review.md` (Fix check after a block).

- `specy-road review operator-decision NODE --decision approve|accept-with-limits` records an operator's
  review decision, given in plain words, as a closed `decided_by` decision in `roadmap/decisions.yaml` with an
  `OPERATOR-<commit>.yaml` marker. The operator form takes `--quote` and `--session`; the coordinator form accepts
  with limits under a `standing-rule` entry (`decisions add --kind standing-rule`), citing two RCAs and two
  alignment reviews, never on a trust-boundary leaf. Any set `SPECY_ROAD_ORCHESTRATION_ROLE` other than
  `coordinator` is refused. The gate settles only the blocks and shortfall the decision names at its commit;
  every other gate condition still applies. Both decisions schemas gain `decided_by` and the `standing-rule` kind
  (run `refresh-schemas`). See `docs/orchestration-review.md` (Operator decision).

- A person at a terminal approves a leaf over a reviewer's block in one `specy-road mark-implementation-reviewed`
  run on the feature branch, without `--yes`: when settling the counted blocks would pass the gate, it shows their
  findings, offers `[a] Approve over the block`, reads the reason, commits the operator decision on the integration
  branch from a temporary worktree (pushed fast-forward only, or the local branch moved), writes the marker and
  stamps the registry. Every refusal comes before anything is written. `handoff status`'s human row now names the
  command that works for a leaf (no id) and says whether it approves over the blocks; a refusal with a block names
  the interactive path and `review operator-decision`. See `docs/orchestration-review.md` (Operator decision).

- `specy-road worker recover W` ends a stalled worker, keeps its worktree and commits, and resumes its native
  session with the continue prompt, or says why it cannot. It runs once and exits. Recoveries are counted on the
  worker record up to `policy.max_fix_rounds` (default 3); past that the worker is flagged `needs_person` with its
  last output named. It refuses while another worker holds the leaf. `grind-session` runs it on its own loop.
  A running worker that never wrote output is now flagged stalled from its launch, and `worker sync`, `worker list`
  and `doctor` list stalled workers with how long they have been silent.

- The PM GUI's node edit dialog shows and edits a node's acceptance criteria: one field per criterion, with add,
  remove and move up / down, saved through the existing `PATCH /api/nodes/{id}` as `edit-node --set acceptance=`
  (one criterion per line; an empty list removes the field). A line break inside a criterion is refused with a
  message. See `docs/pm-gui.md` (Node edit dialog).
- The PM GUI toolbar's **Group siblings…** action puts the selected row and the siblings you check under a new
  parent through the existing `POST /api/outline/group` (`group-nodes`): the new id defaults to one past the
  parent's highest child number, a title is required, the type defaults to milestone and prose references are
  rewritten only when asked. A refusal shows the server's message in the dialog and changes nothing. See
  `docs/pm-gui.md` (Group siblings).
- A worker turn that moves the local integration ref or its remote-tracking ref, including a ref that appears
  or disappears, is a post-run finding naming the ref and its before and after values. A ref absent at both
  ends stays clean. A failed read is a check error, not a clean turn. A turn that moves only its own branch
  stays clean.

- `worker_sandbox` in `roadmap/git-workflow.yaml` (`bwrap`, `auto` or `off`; omitted means `off`, so a project
  opts in) runs each unattended worker turn's harness in a read-only bubblewrap sandbox on Linux. Writable: the
  leaf's linked worktree and the git objects, refs and logs. Each harness state directory is replaced by the
  worker's own (transcripts and sessions included). Only your named auth files are written through, never a
  directory, and your settings, hooks, plugins, skills and rules are read-only. A worker cannot add steering or
  memory to your home. `work/reviews/<ID>/` is
  a per-worker outbox, and the runner moves only `READY-*` from it. Hidden: `~/.ssh`, `~/.config/gh`,
  `SSH_AUTH_SOCK`, `GH_TOKEN` and `GITHUB_TOKEN`. A sandboxed turn outside a linked worktree, or one whose
  sandbox does not start, is refused and recorded. `auto` on a host without bwrap warns on each launch and runs
  unsandboxed. See `docs/orchestration-workers.md` (Worker sandbox).

- `specy-road review accept-policy --all-open` asks once for every open claim whose pinned review policy differs from the integration branch. It prints each distinct set of changes once with the leaves it affects, and one typed confirmation writes each of those leaves its own `work/reviews/<NODE_ID>/POLICY-ACCEPTED.yaml` naming that leaf's pinned digest and the accepted digest. It still needs a terminal; one node id is unchanged. The prompt and the gate refusal say, in plain language, what changed, that the review rules changed after this work started, and what approving covers, with the raw change lines below, and name `specy_road.review_policy_pin` in the installed package. See docs/orchestration-review.md.
- `specy-road ready` warns on stderr when a branch changes a product file and
  adds no line under `## [Unreleased]` in `CHANGELOG.md`. The exit code and the
  READY file are unchanged. A leaf whose acceptance or planning sheet contains
  `no CHANGELOG entry` is exempt. Paths in the warning escape a backslash and
  every non-printable character, so the warning stays one line. A file named
  `tests` is a product path; only paths under `tests/` are excluded. A planning
  sheet that cannot be read, including a symlink loop, stays silent. Only a blob
  counts as `CHANGELOG.md` text; a tree or a gitlink stays silent.
- `specy-road init project` ends a successful run with the next steps: set `integration_branch` and `remote` in
  `roadmap/git-workflow.yaml` (with the project prefix in a nested layout), commit the scaffold, and
  `specy-road validate` (`git init` first when the target is outside a repository). A `--dry-run` or a refused run
  prints none.
- `specy-road integrity <NODE_ID>` compares a leaf to its merge base using git
  objects only and reports removed tests, new skips, lost asserts and pytest
  config edits; `review-packet` includes the same findings under **Test
  integrity** after **Changed paths** (`--json` on the CLI).
- `policy.integrity_gate` in `roadmap/orchestration.yaml` (default false): when
  on, each `specy-road integrity` finding for the commit under review is a
  review-gate problem (`integrity (undeclared): …` in `handoff status`) unless
  the node's new optional `planned_test_changes` field, as committed on the
  integration branch, lists that exact line. A declaration on the leaf branch
  does not count. The pickup prompt lists the leaf's `planned_test_changes` and
  makes any other test removal or weakening a `blocked_on` stop. Run
  `specy-road refresh-schemas` to pick up both schema fields.
- `specy-road integrity` (and so the review packet and the integrity gate) also
  prints `new-suppression: <path>:<line>` for each added line, in any file, that
  contains `noqa`, `type: ignore`, `pragma: no cover`, `pylint: disable`,
  `eslint-disable`, `@ts-ignore`, `@ts-expect-error` or `nolint`, and
  `baseline-widened: <path> +<added lines>` when a leaf adds lines to a file
  listed in the new `policy.ratchet_paths` (git-root-relative, read from the
  integration branch). Run `specy-road refresh-schemas` to pick up the key.

### Changed

- `python scripts/lean_metrics.py --check` prints package, test and docs size, the C901 and long-line counts, and the command and alias counts against the baseline in `constraints/lean-baseline.json`. It fails when the canonical command count is above the recorded bound, when no rc5 effectiveness is recorded, when the recorded coverage TOTAL is below the current `fail_under`, or, on a tree that matches the recorded commit, when that coverage is below the merge base or lost a covered arc on an identical module. A difference in `specy_road`, `tests`, or the `[tool.coverage]` settings, committed or only in the working tree, means the recording is for another tree: the check prints that effectiveness and coverage were recorded at that commit and are not judged for this one, with the recorded figures labelled as recorded, and how to re-record. It does not print that the gates passed. Staleness alone exits 0. The recorded TOTAL is compared with the current `fail_under` every time, so a floor raised above that TOTAL fails the check. The check does not run a coverage suite. Line counts and suite time are printed and do not fail it. The informational estimate sums it prints are the ones stored in the rc5 end-state section of that file, so the check runs without a roadmap. The baseline numbers stay; rc5 is a separate end-state section. With no mode the script no longer rewrites the baseline.

- Shipped Codex guidance leaves `goals` on. `harness-facts.yaml` classifies it as `use` (the 2026-11-02
  F15 `avoid` is superseded by the operator decision of 2026-11-20, "goals same as multi_agent"). The Codex
  executor template, the rendered model-profiles README and every OpenAI GPT profile `access.cli` no longer
  pass `--disable goals`; memories stay disabled and `multi_agent` stays on. The worker adapter and its
  launch argv are unchanged.
- Shipped Codex guidance leaves `multi_agent` on. `harness-facts.yaml` classifies it as `use` (the 2026-11-02
  F15 `avoid` is superseded by the operator decision of 2026-11-19). The Codex executor template, the rendered
  model-profiles README and every OpenAI GPT profile `access.cli` no longer pass `--disable multi_agent`;
  memories and goals stay disabled. The worker adapter and its launch argv are unchanged.
- Bundled model profiles and harness facts follow the CLIs installed on the orchestration host (2026-11-19): the
  Claude Code (2.1.329) and Cursor agent (2026.11.17-f532c45) captures are re-taken, with their versions and the
  `--bare` hook fact in `harness-facts.yaml`; the codex-cli 0.166.0 capture stays. New profiles
  `claude-fable-5-2`, `gpt-6.2-sol` and `gpt-6.2-astra` rank latest, with context and effort from `codex debug
  models` and the Cursor `agent models` capture; prices, output limits and release dates are `unknown` and the
  role scores are not piloted. `claude-fable-5-1` and `gpt-6.1-sol` become previous; every earlier profile stays.
  The Codex record and `docs/orchestration-workers.md` state the project-trust rule: project `.codex/` hooks load
  only when trusted, and no specy-road Codex launch passes a trust flag, so reviewers stay untrusted. The same page
  notes that Claude Code's opt-in Bash sandbox blocks `git worktree add`, `remove` and `prune` inside a session
  (2.1.329; `prune` still exits 0). No roster default or launch command changes.
- Bundled harness facts and the `claude-fable-5-2`, `gpt-6.2-sol` and `gpt-6.2-astra` profiles take the checked
  rows of the 2026-11-19 harness-facts report. Fable 5.2's API price is $8 / $40 per MTok with cache hits at $0.20
  (CC-BILL); its output limit and release date stay unknown. GPT-6.2 Sol and Astra take their API prices and a 128K
  output limit (SOL-PRICE, AST-PRICE, SOL-CTX, AST-CTX); their release dates stay unknown and their role scores stay
  not piloted (SOL-ROLE and AST-ROLE are not checked). `harness-facts.yaml` records that codex-cli 0.168.0 deprecates
  the `multi_agent` feature flag in favour of `agents.enabled` (CX-FLAG-MULTI) and that 0.169.0 keeps project
  configuration and MCP servers off in an untrusted directory and adds `--trust` (CX-TRUST). Launch argv is unchanged.
- A `human:` acceptance criterion is met only by a person's closed entry in `roadmap/decisions.yaml`: a `kind: human-action` entry with the new optional `criterion: A#`, `decided_by: operator` and `channel: terminal` (new value) or `pm-gui`, committed on the leaf or integration branch. Existing planning-sheet `A#:` lines stop counting: `finish-this-task` refuses with the undecided ids, says a sheet line no longer counts, and names `decisions add <NODE> --kind human-action --criterion A#` and the two ways a person closes it (`decisions close` at their own interactive terminal, with a `y/N` prompt and no `--yes`, or the PM GUI's answer). No migration copies sheet lines into the ledger: a copy would turn an agent-writable line into a person's record. `handoff status` lists the undecided criteria (`human_criteria_undecided` in `--json`); the review gate is unchanged. `decisions close` no longer needs a planning-sheet line for any other entry, and `grind-session --status` does not list a GUI answer on a criterion entry. Refresh copied schemas with `specy-road refresh-schemas`. See `docs/roadmap-authoring.md` (the `acceptance` row).

- The managed `.gitignore` block now ignores all of `work/` (`work/*`, child directories included) in place of
  its per-path `work/` lines, and re-includes the scaffold: `work/README.md`, `work/.gitkeep` and the top-level
  `work/*.template.md` files. Chore records (`work/chores/<slug>.json`, `.md`) and other run files no longer show
  as untracked work, so a reviewer of another leaf in the same clone no longer fails its clean-tree precondition.
  Files a project already tracks under `work/` stay tracked: `upgrade` (through `refresh-stubs`) lists them and
  prints `git rm --cached -- <paths>`, which it never runs. Re-include anything you want kept in git after the
  block (`!work/worker-logs/` for `track_worker_logs`, `!work/done/`, `!work/brainstorm-*.yaml`).
- Implementation summaries are no longer committed by default: the project template's `roadmap/git-workflow.yaml`
  sets `implementation_summary: local`. A reviewer in another clone does not see the summary; the review packet
  reads it from the leaf's worktree. An existing project on the `commit` default gets `validate`'s notice, which
  names the fix.
- `specy-road doctor --prune` is the one cleanup path: one planner lists branches, worktrees, registry rows and
  toolkit stashes with one merged rule and one live rule (an open claim or rollup, or a worker or session the
  orchestration state reads), and `--prune` removes exactly what it listed. `--kind branches|worktrees|registry|stashes`
  (repeatable) narrows the listing and the removal. Two rows the old `--fix` listed and then failed to remove are
  now listed as left: a worktree with uncommitted changes, and a local branch a worktree this run does not remove
  has checked out. It never removes a branch the integration branch lacks: the old `--fix` deleted an unclaimed
  unmerged branch when you confirmed; it is now listed with its commit count and left, so no replacement deletes
  more than `branches prune` or the grind cleanup did. `worktree prune <ID>` reads the same live rule, so it
  refuses a leaf whose branch is still claimed (a fresh claim looked merged). See `docs/git-workflow.md` ("Finding leftovers: `doctor`").
- `specy-road upgrade` prints one report of what its refreshes changed, in four fixed sections: `== files added
  or changed`, `== schema refreshes`, `== profile refreshes` and `== notices`, in place of one heading per step
  (`== refresh-schemas`, `== refresh-profiles`, `== shipped docs`, `== refresh-stubs`, `== file-limits default`).
  The report holds the same lines as before; only the headings and grouping changed. `upgrade --only
  stubs|schemas|profiles` runs one refresh on its own, with the options the old command took: `--prune` and
  `--diff` for stubs; `--force`, `--profile API_ID`, `--profiles`, `--check`, `--render`, `--capture`, `--from`
  and `--accept` for profiles. An option given to the wrong component is a usage error (exit 2).
- The harness block that `upgrade --only profiles --render` writes into `model-profiles/README.md` now names
  `upgrade --only profiles` in its start marker and text. A README rendered by an earlier version keeps working:
  the block is found by the marker's unchanged start (`<!-- >>> harness facts:`). `--check` reports that block as
  drift until `upgrade --only profiles --render` rewrites it.
- `schemas/harness-facts.schema.json` describes `upgrade --only profiles` (and `--capture`) instead of
  `refresh-profiles`. Only descriptions changed, so validation is unchanged; `upgrade` rewrites a project's copy once.
- `specy-road review status [NODE_ID] [--ref] [--json]` is the one review read: what `handoff status` and
  `review list` printed, with `handoff status`'s exit codes (0 met or `complete_no_claim`, 1 not met, 2
  undeterminable). For one node it adds each filed record's verdict, commit and family, stale and invalid records,
  RCA records and the gate line under the report, and `--json` adds `review list`'s payload as `records`.
  `review packet` writes the reviewer's packet, and `decisions add|list --kind lesson` reads and writes the review
  lessons. Next-step rows, RCA and coordinator prompts, docs, templates, skills and suggested prompts name the new
  forms.
- `schemas/orchestration.schema.json` and `schemas/git-workflow.schema.json` name `review status` and `review
  packet` in their descriptions. Only descriptions changed, so validation is unchanged; `upgrade` rewrites a
  project's copy once.

- The review gate's internal modules are folded, with no change to any command, output or review
  policy: `review_strong`, `review_resumed_delta` and the gate half of `review_eligible` (`Identity`,
  `writers`, `reviews_to_judge`) into `review_gate`; `review_ready_merge` and `changelog_check` into
  `review_gate_ready`; `review_bookkeeping` into `review_override`; `review_policy_ref` and
  `review_gate_agreement` into `review_policy_pin`; and `reviewer_eligibility` and
  `eligibility_lines` into the `review` CLI. Each old module path stays as a deprecated alias (listed
  under Deprecated).

- `specy-road init project` writes `constraints/file-limits.yaml` with the toolkit's own file cap: 1,000 lines,
  with a warning at 750 (was 400 lines with no warning). `specy-road upgrade` leaves an existing project's
  `constraints/file-limits.yaml` alone: when its file cap or warning differs from the new default, it prints one
  notice under `== file-limits default` naming that default. See `docs/file-limits.md` (Template default).
- The reviewer prompt (`review delegate`, and `prompt --role reviewer` on `--channel cli` and `paste`) tells the
  reviewer to list every required change it can find in one review, re-scan the diff for further instances of each
  defect class (other inputs, call sites, files) and any acceptance line not fully met, and that a later round
  should find nothing it could have reported now.
- The shipped agent templates (`agents-rules.md`, `agents-md-block.md` and `claude-md-block.md` under
  `specy_road/templates/specyrd/`) no longer carry maintainer provenance comments. The comments live in
  `specy_road/agent_rule_provenance.md`, which no wheel ships, and `chore garden` reports advisory rules there
  instead of in the templates. The files specy-road writes into a project are unchanged.

### Deprecated

Each alias below prints one line naming its replacement, is hidden from `specy-road --help`, and is removed in the
release after 0.3.1:

- `specy-road doctor --fix` -> `specy-road doctor --prune`.
- `specy-road branches prune [--delete]` -> `specy-road doctor --prune --kind branches`. Until then it selects, from
  the same plan, the branches merged by ancestry with no registry row and no open rollup, and no longer one a
  worktree has checked out.
- `specy-road grind-session --delete-merged-branches` -> `specy-road doctor --prune --kind branches`. Until then
  it also leaves a finished branch the live rule holds.
- `specy-road refresh-stubs` -> `specy-road upgrade --only stubs`.
- `specy-road refresh-schemas` -> `specy-road upgrade --only schemas`.
- `specy-road refresh-profiles` -> `specy-road upgrade --only profiles`; its `--only API_ID` is
  `specy-road upgrade --only profiles --profile API_ID`.
- `specy-road update` -> `specy-road self-update` (renamed: it fast-forwards a git clone of the toolkit, and was
  easily confused with `upgrade`).
- `specy-road handoff status` -> `specy-road review status`.
- `specy-road review list <NODE_ID>` -> `specy-road review status <NODE_ID>`.
- `specy-road review-packet` -> `specy-road review packet` (same flags and output).
- `specy-road lessons add --rule R [--example E] [--from N]` -> `specy-road decisions add [N] --kind lesson
  --summary R [--example E]`; `specy-road lessons list` -> `specy-road decisions list --kind lesson` (same
  `constraints/review-lessons.md` and format).
- `specy-road start-milestone-session` -> `specy-road milestone start`.
- `specy-road reconcile-milestone-status` -> `specy-road milestone status`.
- `specy-road open-milestone-pr` -> `specy-road milestone pr`.
- `specy-road scaffold-planning` -> `specy-road planning scaffold`.
- `specy-road author-approach` -> `specy-road planning approach`.
- `specy-road archive-node NODE_ID --hard-remove` -> `specy-road archive --hard-remove NODE_ID`.

These `roadmap/git-workflow.yaml` keys are read until the release after 0.3.1, which removes them; `specy-road
validate` prints one notice while one is present, `specy-road upgrade` rewrites them, and a `checks:` list beside
them wins:

- `baseline_cmd: CMD` -> `checks: [{name: baseline, run: CMD, when: baseline}]`.
- `land_check_cmd: CMD` -> `checks: [{name: land check, run: CMD, when: land}]`.
- `verify_cmd: CMD` -> `checks: [{name: verify, run: CMD, when: prompt}]`.

These top-level `roadmap/git-workflow.yaml` keys moved under `grind:` and keep their values; the old names are read
until the release after 0.3.1, which removes them. `specy-road validate` prints one notice while one is present,
`specy-road upgrade` moves them (adding them to an existing `grind:` block), and the `grind:` value wins where both
are set:

- `grind_session_max_limit_waits` -> `grind.max_limit_waits`.
- `grind_session_max_limit_wait_hours` -> `grind.max_limit_wait_hours`.
- `grind_session_limit_wait_grace_seconds` -> `grind.limit_wait_grace_seconds`.
- `grind_session_max_empty_retries` -> `grind.max_empty_retries`.
- `grind_session_status_interval_minutes` -> `grind.status_interval_minutes`.
The `[gui-next]` extra -> `[gui]` (the same dependencies). `pip install "specy-road[gui-next]"` still works
until the release after 0.3.1, which removes it; `--help`, the `gui` and `init gui` messages, `self-update` and the
install docs name only `[gui]`.

These toolkit docs were merged into the doc that owns their topic. Each old path is now a short pointer to the new
place, and the pointers are removed in the release after 0.3.1; each line is old path -> new place:

- `docs/orchestration-roster.md` -> `docs/orchestration-workers.md`, "The roster: building and trying it".
- `docs/orchestration-chores.md` -> `docs/orchestration-workers.md`, "Chores: worker-run work outside the roadmap".
- `docs/architecture.md` -> `docs/roadmap-authoring.md`, "Project layout and flow".
- `docs/install-release-candidates.md` -> `docs/install-and-usage.md`, "Install a release candidate (TestPyPI)".
- `docs/pm-gui-brainstorm.md` -> `docs/pm-gui.md`, "Brainstorm panel".
- `docs/pm-llm-review.md` -> `docs/pm-gui.md`, "LLM Review".
- `docs/optional-ai-tooling-patterns.md` -> `docs/install-and-usage.md` (`specyrd init` and the agent rule files) and
  `docs/orchestration.md`, "Wiring the guard into a harness" (the shared-checkout guard hooks); the general advice is
  dropped.

These import paths, renamed or folded by the review-gate fold, warn on import (`DeprecationWarning`) and
are removed in the release after 0.3.1:

- `specy_road.review_defer` -> `specy_road.review_defer_cli` (the `review defer` command).
- `specy_road.review_deferral` -> `specy_road.review_defer_rules` (the deferral rules the gate applies).
- `specy_road.review_strong` -> `specy_road.review_gate`.
- `specy_road.review_resumed_delta` -> `specy_road.review_gate`.
- `specy_road.review_eligible` -> `specy_road.review_gate` (`Identity`, `writers`, `reviews_to_judge`).
  `reviewer_eligibility` and `eligibility_lines` moved into the `review` CLI entry point,
  `specy_road.bundled_scripts.review_cli`; the old path does not serve them, because a package module
  never imports a CLI entry point. Import them from the CLI module.
- `specy_road.review_ready_merge` -> `specy_road.review_gate_ready`.
- `specy_road.changelog_check` -> `specy_road.review_gate_ready`.
- `specy_road.review_bookkeeping` -> `specy_road.review_override`.
- `specy_road.review_gate_agreement` -> `specy_road.review_policy_pin`.
- `specy_road.review_policy_ref` -> `specy_road.review_policy_pin`.

### Fixed

- Text round-trips exactly where specy-road writes and reads back, or rewrites, a file: `render_front_matter`
  escapes U+0085, U+2028 and U+2029 and both front-matter readers split on `\n` only, so `{'\x85': None}` no longer
  reads back as `{' ': None}`; the registry writes U+0085 escaped; and `apply_managed_block` keeps every byte
  outside its block, including CRLF line endings, a whitespace-only tail and the blank lines after the block, and a
  second apply with `\r` in a block line changes nothing. Files written by earlier versions parse as before.

- A front-matter value's trailing non-ASCII space survives rendering: `render_front_matter` removes only the YAML
  dump's trailing newline, so `{'0': '\xa0'}` reads back as that mapping. `split_frontmatter` ends the block only
  at an unindented `---` line, so an indented `---` inside a value stays in the value.

- Review records name the model a Codex reviewer ran: `codex exec --json` reports none, so `harness_model` is now
  read from the thread's rollout (`turn_context.model`, by the `thread.started` id) under the profile's
  `CODEX_HOME`, a `CODEX_HOME=VALUE` word in the entry's `channels.cli` or `cli_resume`, or the user's, for the
  default launch and a `channels.cli` that passes the stream through. A
  different model is a mismatch as before; no rollout found is the existing warning.
  `docs/orchestration-reviewer-output.md` states that a `channels.cli` wrapper must pass the harness's event stream through, with stderr kept off stdout.

- `specy-road integrity` follows a renamed test file (`git diff --find-renames`). The move is not a removed
  test file, and that file's tests are compared at the new path: a pure move is clean, while a test dropped,
  newly skipped or losing asserts in the move is still reported there. A test file deleted with no rename
  target is still a removed test file.

- PM GUI: the Orchestration drawer lists leaf groups in the outline's row order (parents before children, siblings in
  sibling order), then No leaf, instead of the Gantt's dependency-step order. See `docs/pm-gui.md` (Orchestration drawer).
- PM GUI orchestration view: the drawer, the outline badges and the edit dialog's Orchestration section join
  `GET /api/orchestration`'s leaves on the outline node's id, as the snapshot keys them, so a leaf in the outline
  shows under its id and title instead of as missing from the outline, and its badge renders. The worker status is
  the record state the snapshot sends (`starting`, `running`, `idle`, `paused_by_limit`, `completed`, `failed`,
  `terminated`); the failed-worker badge, now `failed`, fires on state `failed` at its old precedence. See
  `docs/pm-gui.md`.
- `specy-road review-packet` reads `work/implementation-summary-<NODE_ID>.md` from the reviewed commit, then from the leaf's own worktree (the worktree `git worktree list` shows with that leaf's `feature/rm-<codename>` branch checked out), then from the working tree of the checkout running the command. The section names which copy it used; the leaf worktree's label includes that file's path. When none has the file, the missing line names every path checked. A milestone packet still says each leaf's summary was reviewed with that leaf. See `docs/orchestration-review.md` (Implementation summary in the review packet).
- `specy-road review record` refuses a record whose notes body is empty or whitespace only after normalisation, and a record whose body matches another model's REVIEW record for the same leaf at the same commit. The refusal says the notes go in the body below the front matter and that `notes_sha256` covers only that body, not `findings` or `commands_rerun`. The same model re-filing at that commit, and the same body at another commit, are filed as before. The gate is unchanged, so a record already filed still counts. See `docs/orchestration-reviewer-output.md`.
- An approval still counts across later commits that change only roadmap or planning files, other than `roadmap/orchestration.yaml` and `roadmap/git-workflow.yaml`, or this leaf's implementation summary and review files, and across a two-parent merge from the integration branch whose non-bookkeeping diff is unchanged. It is refused, and `handoff status` gives the reason, when this leaf's acceptance, touch zones or `## Tier` value changed, when the sheet has no tier value, or when the graph or sheet cannot be read. An operator decision still ends on a policy commit. See `docs/orchestration-review.md`.
- A worker whose turn ends `completed` releases its slot lease on the integration remote, as a `failed` one does, so another checkout at `max_workers` is not held by it. `worker message` or `resume` of a `completed` or `failed` worker pushes a new lease, and a resume the limit refuses leaves no lease behind. An `idle` worker keeps its lease. A turn started by a queued message gets the delegating caller's `PYTHONPATH`, or none, without the wrapper's package-path prefix. See `docs/orchestration-workers.md` (What `max_workers` counts).
- The bundled OpenAI GPT profiles' `access.cli` now reads the prompt on standard input (`codex exec ... - < {prompt}`),
  so `prompt --role rca --channel cli --run` with one of them is no longer refused once the prompt passes 128 KiB.
  Run `specy-road refresh-profiles --render` (or `upgrade`) to re-render your copies.
- The reviewer prompt's first probe rule says what to do when the sandbox prevents a test from running: name the
  command and its error as not run in the notes (on an approve, with a `not a defect because` reason), and leave it
  out of `commands_rerun`. `review record` and the gate are unchanged: under `policy.reviewer_reruns_required` an
  approve with no `commands_rerun` is still refused.
- A roster entry without `profile:` whose `id` matches no model profile now matches one whose `api_id`, file name
  or alias equals its `harness_model`, in the working tree and on the integration branch alike; an `id` match still
  wins, and a drifted profile matched that way is refused as before. `validate` no longer warns for such an entry.

- A landing merge that conflicts in a roadmap chunk keeps the integration side of that chunk and sets the finishing leaf back to Complete, found by `node_key`, including when the project root sits under a prefix such as `sr/`. Ancestor statuses are recomputed with the existing rollup and review-hold rules; every other field stays the integration side's. When the bookkeeping commit is known and that leaf is still in the chunk but not Complete, finish aborts the merge before the commit, so nothing is pushed, and the error names the chunk and the branch codename. The merge message says the Complete status was applied again only when the landed chunk has that leaf Complete. A leaf the integration side removed stays absent, and the message does not claim the status was applied.

- `specy-road upgrade` copies tracked files, untracked files git does not ignore, and files the refreshes read into its temporary directory. Gitignored paths such as `.env` files, virtualenvs, `node_modules` and nested repositories are not copied, on a real run or `--dry-run`, including when a symlink points at them. A directory that cannot be searched is left out of that copy, and neither a real run nor `--dry-run` stops on it; `validate`'s sibling-repository search skips it too. A global excludes file applies to that copy on both paths. An ignored `roadmap-context.md` that is already current is not reported as a rewrite. `--dry-run` prints a line before that copy and builds it once, then reuses it for the preview.
- `specy-road ready` refuses, before any `--run` and again after, when the branch has no committed in-zone change against the integration merge base (this repository or a configured nested repository the zones cover) or when an in-zone path is staged, unstaged, deleted or untracked and not ignored. The refusal names those paths. A `--run` that moves `HEAD` is refused too. Nothing is written, and an existing READY file is left unchanged. A covered nested repository that is checked out but whose integration base does not resolve, or whose committed diff cannot be listed, is refused as well, naming the repository and the missing git evidence. No leaf branch there is not that failure. For a leaf whose zones cover no nested repository, `handoff status` shows an existing unblocked READY whose commit is its base as INVALID, and with no independent review records the state is `waiting` (no reviewer prompt). A READY that declares `blocked_on` stays `executor_blocked`.
- A Cursor shell denial under the documented default (`--sandbox enabled`, no `--force`) is a `permission_denied`
  worker event: `Permission denied`, `Read-only file system` or `Operation not permitted` in the shell tool
  result's stderr. On agent 2026.11.05-86047df (2026-11-08) that default commits in a linked worktree, `system/init`
  reports the model, `--resume` with a new prompt continues the chat, and `--mode ask` stays read-only. See
  `docs/orchestration-workers.md` (Cursor CLI, checked 2026-11-08).
- A headless turn that calls Cursor's question tool (`askQuestionToolCall` on a `tool_call` line) is a post-run
  finding. The executor prompt says that in a headless turn (`worker delegate`, `worker message`, a grind) no
  person can answer a question tool, that open questions go in the implementation summary under a heading marking
  them unanswered, and that the summary never says a person was asked. Each such `tool_call` line persists an
  `interactive_tool` event; the check records one finding per turn naming the tool and that no person saw it, and
  flags the worker `post_run_findings`. Shell, read and edit calls do not. A Claude denial of that tool stays one
  `permission_denied` finding and is not also `interactive_tool`. See `docs/orchestration-workers.md` (Post-run check).
- `specy-road digest` writes the same `roadmap-context.md` when the history cache is missing and when it was
  written on a branch that later merged. A cache is appended only when its commit is on `HEAD`'s first-parent
  line; a merged side-branch tip, and any cache from before this change, is rebuilt. A dependency removed on a
  side branch and kept by the merge is recorded once, dated with the merge commit. See `docs/roadmap-history.md`.

- A sandboxed Claude worker whose `CLAUDE_CONFIG_DIR` changes gets a new copy of that directory's `.claude.json`,
  including a worker launched before the directory was recorded and one whose copy is the empty read-only mount
  placeholder. The same resolved directory keeps the worker's copy, including another spelling such as
  `account/../account`. The user's file is not written, and the
  worker's transcripts stay in its state directory.
- The PM GUI selects an outline row on the click itself, so Add above, Add below,
  Indent, Outdent and Delete clicked right after it act on that row. A double
  click still opens the edit modal. A row that cannot be dragged is no longer
  marked aria-disabled.

- A roster name that several entries share (profile effort aliases, or one model in an executor row and a reviewer
  row) no longer closes the review gate by itself. A READY author is still excluded under every entry it may be,
  and a record that may be any entry that wrote the leaf still does not count. A record whose entries wrote
  nothing counts when they share one family, and closes the gate only when they span families. Leaves with two
  real approvals can land again.

- The review gate compares READY authors and review-record models after one normalization: case-folded, and a
  name stands for every roster entry whose id, `harness_model`, or profile `api_id`, file name or alias it is. An
  exact id gets no precedence. A READY naming `Opus` or the executor's alias still excludes the executor's own
  review. A READY or record name two roster entries have closes the gate with a problem naming both. So does a
  roster entry whose pinned profile is refused, and a READY that is not valid UTF-8 (no traceback). An unreadable parent of `POLICY-ACCEPTED.yaml`,
  or a dangling link there, is an invalid acceptance, not a traceback. `review record` refuses a FIFO or other
  non-regular worker record at once instead of hanging. `REJECTED-<model>.md` and `REVIEW-human.md` replace a
  case-variant name (`rejected-opus.md`, `review-human.md`), and unreadable `REJECTED` markers are listed in any
  case.

- A worker's simple shell `channels.cli`, such as `codex exec --json -m gpt-6.1-sol … - < {prompt}`, is priced
  from its literal `-m` as an estimate (`est.`) instead of `$?`. A command that is not one simple command, such
  as the Codex git-roots grant with its quoted `$(git rev-parse …)`, a pipeline, or a non-literal `-m`, stays `$?`.
- A presence session stops counting as live once its recorded worktree is gone or its branch is deleted;
  `session list --all` marks it `stale: worktree gone` or `stale: branch gone`. `worker terminate` ends the
  presence session the worker's harness started in its worktree, and leaves other agents' sessions alone.
- Worker terminate and finish rollback. `worker terminate` lists the
  group's escaped descendants at every step and signals them with the group's SIGTERM and SIGKILL,
  not after its grace, so a child one of them forks during the grace is caught too; a zombie
  descendant or group member is no survivor; `descendants_unchecked` stays on the worker record
  until a pass ends with every `ps` listing read and no survivor, and the next `terminate` repeats
  the pass instead of marking the worker terminated (a process already re-parented stays out of
  reach). finish's rollback writes each file to a temporary file and renames it into place (a
  failed write keeps the previous bytes and names the temporary file), restores file modes, and,
  when the staged entries changed since it started, saves and names the index it replaces.

- A sandboxed worker turn can read its leaf's review records. The `work/reviews/<ID>/` outbox now starts with a
  copy of the regular files already there (REVIEW, notes and `history/` records; links are not copied), so a
  fix round sees its blocking review. Only `READY-*` files are still moved back, so an edited copy of a record
  never reaches the reviews directory. Cursor turns start under the sandbox again: `~/.cursor/sandbox-policies/`
  is no longer read-only, because Cursor writes its policy file there on every start. It is now the worker's own
  state.
- Cursor workers start under the sandbox. The worker's copy of `~/.cursor/cli-config.json` is now a plain file
  in its own `.cursor` state directory instead of a file bound over yours, so Cursor can replace it by rename on
  start; it failed with `EBUSY` before. The same holds for `$CLAUDE_CONFIG_DIR/.claude.json`. `~/.claude.json`
  is still a per-worker copy bound over yours. Your own copy never changes.
- Reviewer runs (rc4 re-test D15c, D17, D18). A refused answer's one-line reason names the first
  offending line whole, then `(N more; full text in work/reviews/<ID>/REJECTED-<model>.md)`, for the
  first refusal and for a repair turn's, instead of the last 400 characters cut mid-word. A
  `review delegate` turn (first or repair) whose last attempt ended with a capacity error has the
  capacity reason alone, with no `line N of the final turn is not one JSON object`. `review delegate`
  and `prompt --channel cli --run` start the reviewer in its own process group and end that group
  (SIGTERM, SIGKILL after 5 s) when the reviewer exits or the run is interrupted, so a background
  child such as Cursor's `worker-server` no longer outlives the run. The prompt goes on stdin from a
  thread inside that guard, so a reviewer that exits or is interrupted before reading it no longer
  strands the run.
- A queued worker message that cannot be delivered (a lease the remote rejects or cannot take, a harness that cannot resume, or a prompt file that cannot be written) stays on the record and the worker gains `message_undelivered`. The next `worker message` or `worker resume` sends that text, a blank line, then its own prompt, and clears both only after the turn starts. `terminate` drops the text and clears the flag. The wrapper's exit code is unchanged.
- `set-dependencies --deps` and `edit-node --set dependencies=` accept a display id or a node_key
  (mixed in one value) and store the node_key. An unknown token is still refused with
  `dependency 'X' is neither a node id nor a node_key in the roadmap`.
- `finish-this-task` and `abort-task-pickup`, run from a linked worktree, also remove the main
  checkout's untracked `work/brief-<ID>.md` and `work/prompt-<ID>.md` (`sr/work/` when the project
  is nested). A symlink, a symlinked `work/` directory, a tracked copy, and a file whose tracking
  git cannot establish are left alone. Finish removes the main checkout's copies only after the
  landing succeeds.
- A merge or auto landing that leaves this checkout on the feature branch ends with
  `[ok] this checkout is still on <feature> (landed into <integration>); next: git switch <integration>`.
- **Security:** review writers and the review lock follow the safe-write rule from the project
  directory that holds `work/`. A symlink at `work`, `work/reviews`, `work/reviews/<node>`, or at the
  lock, record, marker, acceptance, packet or prompt file (dangling or inside the project) refuses the
  command with `error: <path> is a symlink ...` and exit 1, before anything is written or a reviewer is
  launched. `review record` checks the live record and `history/` before it writes or clears a rejection
  marker. A successful filing also checks `REJECTED-<model>.md` first, so a symlink there (dangling or
  not) refuses the command and leaves the live record unwritten. After a reviewer run, a symlink planted at
  `work` or `work/reviews` is a review failure and is not read or written through: the gate does not count a
  record reached through that link, the run log is not opened, and `prompt --run`'s close does not raise.
  That log check walks every ancestor from the saved project root, so a symlink planted at the node
  directory is not opened either (`review delegate` and `prompt --run`).
  A symlink at the node directory is not listed either. A closed listing reads no project directory, so a
  record planted at `<project>/.handoff-closed` is not an approval. `mark-implementation-reviewed` refuses a
  node link before the gate, naming the path, without committing the registry. A relative `work/reviews/<node>`
  is owned by `.`, so the lock and the writers do not create `work/work` or follow a top-level `work` link.
  Readers apply the same rule: a symlink at a `REVIEW-*.md`, `READY-*.md`, `RCA-*.md`, `RED-GREEN.md`,
  `PRE-EXISTING.md`, `POLICY-ACCEPTED.yaml` or `history/` copy, or a symlinked `history/`, is never read
  as that file, so `mark-implementation-reviewed --yes` does not count a linked `REVIEW-human.md` and an
  earlier approval behind a linked history copy does not count. A failed reviewer run does not restore a
  symlinked record as a real file holding the link's target.
- With `refs/remotes/<remote>/HEAD` missing, the review gate still fails closed. The error says to run
  `git remote set-head <remote> <name>` and notes that `--auto` fails when the remote's HEAD is unborn.
  It names `<name>` only when exactly one other remote-tracking ref has a readable committed
  `git-workflow.yaml` whose `integration_branch` names itself; otherwise it names no branch. When
  `validate` treats the review switch as on only because that policy source cannot be read, the registry
  error says the policy source could not be read and prints the same command.
- A review tally that cannot be read prints one stderr line and a `Review-tally: <ID> unreadable` trailer. A line
  break in the exception text becomes a space, so that report stays one physical line. The digest counts that leaf
  as unreadable, apart from a leaf with no tally. Both stay in the leaf totals and out of the rates; the footnote
  about leaves landed before tallies were recorded covers only a missing tally. `rename-refs` protects backtick and
  tilde fences: an opening fence has at most three spaces of indent and three or more of one character, and it
  closes only on a line of the same character, at least as long, with at most three spaces of indent and nothing
  after it but spaces. `specy-road upgrade` takes its ignore notice from the checkout around the `.gitignore`
  write, after every other plan change, so a tracked file a new rule matches stays tracked and the untrack
  command is printed, and a file `--prune` deletes is not reported as hidden by that rule. `--dry-run` labels
  the mirror's notice as an estimate.
- A Cursor display name that includes a context size immediately before a trailing effort, such as
  `Claude Opus 5.5 300K High` or `GPT-5.6 Sol 1M High`, matches the catalog id it names (`claude-opus-5-5-high`,
  `gpt-5.6-sol-high`). `Extra High` is `xhigh` only as that trailing suffix, and `fast` stays part of the identity.
  A context-size token anywhere else stays part of the name (`Model 1M Series High` does not match
  `model-series-high`), and `Extra High` elsewhere stays as written (`Extra High Model` does not match
  `xhigh-model`). A different effort does not match, including when the profile lists every effort as an alias:
  `GPT-5.6 Sol 1M Medium` against `gpt-5.6-sol-high` is a mismatch in the review check and the worker note. A
  context size whose display name omits the effort word (`GPT-5.6 Sol 1M`, the medium name) does not match either.
  A request that names no effort still accepts the profile's aliases.
- An id-changing move (`move-node`, `indent`, `outdent`, `group-nodes`, `--renumber-outline`, and the PM GUI
  move, indent, outdent, group and `renumber_outline` reorder) rewrites `node` in the tracked
  `roadmap/decisions.yaml` for every entry whose node is an old id, any kind and status, one lookup so a
  chain, a swap, or a YAML alias of the same entry stays correct, in the same transaction as the chunks and registry. The node looked up is the one the entry had when the file was loaded. The file is written
  only when an entry changed. An absent ledger stays absent. A ledger that does not parse or fails its
  schema refuses the move before any write, as does a ledger that is not UTF-8 or cannot be opened
  (the error names `roadmap/decisions.yaml`). A falsy root (empty text, `[]`, `{}`, `null`, `false`, or `0`)
  fails that schema and is not treated as an empty ledger. `validate` prints one stdout notice listing each open decision,
  open human-action and active preference whose `node` names no live node; `--strict` does not count it.
  A missing, unreadable (not UTF-8, or not openable) or schema-invalid ledger adds no notice.
- `specy-road doctor --fix` leaves a registry row whose branch is in neither this clone nor the
  remote. The report calls that row advisory and says what to check: another clone's claim looks
  the same until it pushes its branch, so confirm that clone no longer holds the claim, then
  `specy-road registry-prune --remove <CODENAME>`. A row whose leaf is Complete is still removed,
  including when its branch is gone, and the report says that branch is listed above only when
  the branch is in this clone or on the remote.
  The same rule is in `docs/git-workflow.md` (Finding leftovers: `doctor`), the `doctor` usage
  line, and the finish stub.
- PM GUI planning sheets save without rewriting Markdown nobody touched: an unedited sheet saves byte-identical (a
  list item's two-space continuation indent kept, no trailing blank line added), and editing one block leaves the
  other blocks' source lines as they were. Escape closes the front-most edit or Publish dialog, and only that one,
  also with focus in the editor. The Markdown editor configures its link extension once, so opening an edit dialog
  no longer logs `[tiptap warn]: Duplicate extension names found: ['link']`.
- A move that renames planning sheets (`move-node`, `indent`, `outdent`, `group-nodes` and the PM UI's move, indent,
  outdent, group and `renumber_outline` reorder) also rewrites a touch zone equal to a renamed sheet's old path, as
  `planning/<sheet>` or `sr/planning/<sheet>`, on the nodes and claims it already rewrites. `validate` prints a stdout
  notice for each literal zone, on a node of any status, naming a planning sheet that is not in the working tree, with
  the node's current sheet when the name's `node_key` matches; `--strict` does not count it.
- New planning sheets no longer write the node's display id into the body. The feature and gate templates'
  References line is `Roadmap chunk: the node this sheet's file name names`, and brainstorm promote's Approach
  placeholder keeps the `<ID>` token instead of substituting the display id, so a sheet from add-node,
  scaffold-planning, group-nodes, brainstorm promote or the PM GUI add does not repeat the id the file name
  already carries. Pickup's skip reason still names the id. Existing sheets keep their line.
- A published release's GitHub notes include the exact wheel URL (`files.pythonhosted.org` or `test-files.pythonhosted.org`), its sha256, and one ready-to-paste `pip install "specy-road @ <url>#sha256=<sha>"` line. The package metadata lists Project URLs, including the release-candidate install guide, and the README links a reader needs from the package page are absolute. The RC install guide says moving to a newer RC is a fresh install of the new URL, because `uv tool upgrade` stays on the URL pin.
- `specy-road upgrade` prints no version-skew warning that says to run `specy-road upgrade`.
  `validate` and the other commands print that warning when a managed block was written by another
  toolkit version.
- `specy-road export --check` reports a stale `roadmap.md` as
  `drift: <path> no longer matches the roadmap. Run: specy-road export` and exits 1. The gitignore
  hint follows on the next line.
- A local `roster_add` entry with a non-empty `preflight`, `channels.cli_resume` or `harness_bin`, or with
  `cursor_force: true`, is refused unless that file sets `allow_local_cli: true`, naming the field in the same
  message as `channels.cli`. Committed roster entries are unchanged.
- A Codex reviewer passes the memory-off switches and an isolated `CODEX_HOME` (the profile home on a fresh turn,
  the session's home on resume) for both `review delegate` and `prompt --channel cli --run`. A resumed turn still
  passes `-m`. Claude and Cursor reviewers are unchanged.
- `brainstorm verify` records `blocked`, not `not-found`, when a page returns 404 or 410 and that origin's root
  is not 200 or cannot be fetched — a host that answers verify with 404 at its root is refusing the check. A root
  of 200 keeps `not-found`. The root (https, the page's host as a URL spells it, an IPv6 literal in brackets,
  effective port, path `/`) is requested once per origin per run, with the same public-https, redirect and size
  rules, and a 200 page makes no extra request.
- `group-nodes --into-new NEW_ID` (and `POST /api/outline/group`) accepts a `NEW_ID` that one of the listed nodes
  holds, as in `group-nodes M1.1 M1.2 M1.3 --into-new M1.2`: that node leaves the id in the same transaction, so a
  regroup into the ids the flat nodes occupy no longer needs a temporary id and a second `move-node --id`. An id held by
  any other node, a listed node's descendant included, is still refused.
- `reconcile-branch` keeps a claim that exists only on the feature branch when the integration branch has moved, so finish still finds the row. A `git checkout` of the feature branch that fails after the merge (and, in push mode, the push) has succeeded is one warning naming that command: finish exits 0 and does not undo the bookkeeping commit. A checkout failure after a failed merge or push still undoes it.
- The worker post-run check matches touch zones from either the git root or the project root in a nested layout, like
  finish does, so a commit under an `sr/...` zone is no longer flagged `committed_outside_zones`.
- A Codex reviewer's resumed turn, the format-repair retry included, passes `-m` with the requested model, as the
  fresh turn does, so the retry no longer runs on Codex's configured default while its verdict is filed under the
  requested id. Claude Code and Cursor already passed their `--model` on a reviewer resume.
- **Security:** one safe-write rule for the setup and upgrade writers
  (`specy_road/safe_write.py`): before any mkdir, write or delete, every
  directory from the project root down must be a real directory and the file a
  regular one, so any symlink on the path is refused, dangling, out of the
  project or **inside it**. `init project`, `refresh-schemas`, `specyrd init`
  (`.specyrd/manifest.json`), `export`, `digest` (default and relative `-o`),
  pickup's regeneration, `refresh-stubs` and `specyrd init` (stubs, skill
  files and skill links; an agent skills directory may itself be a symlink only
  as `.claude/skills -> ../.agents/skills` or `.agents/skills -> ../.claude/skills`,
  any other link is refused), `--prune` (an
  orphan under a linked directory), `.gitignore` and `.cursorindexingignore`,
  the opt-in hook installs (`--install-guard-hooks`: the harness settings or hooks file and
  `.specyrd/hooks/<agent>/README.md`; `--install-pre-push`: `.git/hooks/pre-push`, all checked before `specyrd init`'s
  first write), and `restore-archive` (every path checked before its first change) refuse it,
  naming `<path> is a symlink (to <target>), not <kind>`; the commands exit 1, a symlink loop on the path
  (a link to itself, or the two skills directories linked to each other) included, without a traceback. `upgrade` checks every change before its first one, so a schema linked out
  of the checkout no longer overwrites the outside file; it exits 1 on a
  refusal (a generated file, stub, skill file or skill link) even when `validate`
  passes, in a real run and in `--dry-run`. Behaviour changes: an in-repo symlink at
  `roadmap.md` or `roadmap-context.md` was written through and is now refused; a
  stub or skill file linked out of the repository was a `refused` report line with
  exit 0 and is now `error:` with exit 1; a skills directory linked to an
  in-repository alias such as `.claude/skills -> ../tools/skills` was followed and
  is now refused: replace it with one of the two links above or a real directory.
  `AGENTS.md`/`CLAUDE.md` aliases and the per-skill `.claude/skills/` links are unchanged.
- **Security:** safe-write's writes (generated files, the strict managed blocks and the other writers on the rule)
  and `archive`'s planning-sheet moves walk by directory descriptor: each directory is opened without following a
  link, relative to the one above, and the file is written, given its mode and times, and replaced in the directory the walk checked. A
  destination or a directory on the path swapped for a link between that check and the replace is refused and
  nothing outside changes, the project root itself included. `archive` walks to every planning sheet and its archived place
  that way before its first change, following an in-repo link (a chain of links or a linked directory included, so
  the sheet's final target moves as before) through the directory that holds it and refusing a link out, and then
  moves the sheets through the directories it holds; a swap is refused before the roadmap changes. Where the platform
  has no directory descriptors (Windows), the `lstat` re-check right before the replace remains the guard.
- **Security:** Publish, finish's landing and reviews copy, the pickup hint and the brainstorm lock follow the
  same safe-write rule. GUI Publish refuses (HTTP 400, nothing written) an in-repo or dangling symlink at
  `roadmap.md` or `roadmap-context.md`, with finish's sentence; the landing merge writes both files through the
  rule. Finish walks the untracked summary's copy from the main checkout's project root, so a symlinked `work`,
  `work/reviews` or `work/reviews/<node>` (also from a linked worktree) refuses finish before any write. A
  symlinked `.specyrd` or `.specyrd/cache` is refused where the cache directory is made; the pickup hint
  marker is checked with `lstat`, so a link there (live or dangling) is a one-line warning and is never read as
  "already shown" or written through; `brainstorm` reports a linked lock as an error with exit 1. The
  history cache (`.specyrd/cache/roadmap-history.json`) is written through the rule too: any path the rule
  refuses (a link on it, or a file where a directory belongs) is one warning naming it, and `digest` carries
  on with exit 0; other cache failures stay silent.
- **Security:** `specy-road upgrade --dry-run` drops every `GIT_*` variable for its temporary copy, not five, and the
  copy reads no global or system git config, so a caller's `GIT_CONFIG_COUNT`, `$HOME/.gitconfig` or XDG config can no
  longer run a `core.fsmonitor`, `filter.<x>.clean` or `core.hooksPath` command. The copy has no hooks and no template.
  Upgrade's git calls, a real run and `--dry-run` alike, time out after 60 s. That includes the checkout's
  `git check-ignore` (`file_limits_engine.git_ignored_paths`). The spawns a run reaches are `git_subprocess.run`
  (the plan mirror's `init`, the dry-run copy's `add` and `commit`, `ls-files` on `roadmap.md`, and `worktree list`),
  `ignore_report`'s git for the refresh's ignore note, and `runtime_paths.git_path` (`rev-parse` for the project and
  checkout roots); each passes a timeout. A real run drops every `GIT_*` variable too, and isolates only the plan's
  mirror, so the checkout still reads the caller's own config files. A failed `git init`, `add` or `commit` in a
  temporary copy, the plan's included (so a real run too), prints `error: git <command> failed in the temporary copy
  (<reason>)` and exits 2 without writing or validating, and so does a failed
  `ls-files` on `roadmap.md` (in a real run it names the checkout), before a generated file is written.
  `GIT_CEILING_DIRECTORIES` no longer hides a tracked `roadmap.md`.
- Security: no writer follows a symlink out of the directory it owns.
  `init project` treats a dangling `roadmap.md` or `roadmap-context.md` link
  as present (skipped without `--force`), and with `--force` lists a link out
  of the project as skipped with the reason instead of writing its target.
  Regenerating the two files (archive, GUI) skips such a link with a stderr
  line, and `finish-this-task` aborts the land naming it. `REJECTED-<model>.md`
  and `PACKET.md` are never written through any symlink: `review record`
  keeps its own error, and `review delegate` exits 1 before launching.

- `brainstorm verify` drops a citation marker only from the page and only where the quote leaves it out. A quote
  that keeps a bracket must find it at that place, so `[44]` no longer matches a page's `[43]`, `[b]` no longer
  matches `[a]`, and a quote with a marker the page lacks is `not-found`. A page's `[43]` against a
  quote without it still matches. `upgrade --dry-run` renders the digest from the checkout's commits, refs and remote
  names, read-only through `objects/info/alternates`, so a current digest with "Quality by area" is no longer
  predicted as a write. A refused `apply` batch restores a linked planning sheet as a link with its own text, and its
  target at its old path and with its old bytes, instead of a regular file.

### Security

- The shared-checkout tool-call guard refuses a destructive git command hidden
  behind an opener and a subshell (`! (git stash)`, `{ (git stash); }`,
  `if true; then (git stash); fi`), and refuses `env -S` and `GIT_CONFIG*` /
  `git --config-env=alias.*` when a subshell, a wrapper or an assignment sits in
  front (`(env -S "git stash")`, `sudo env -S "git stash"`,
  `FOO=1 env -S "git stash"`, `(GIT_CONFIG_GLOBAL=/tmp/c git x)`,
  `(git --config-env=alias.x=BODY x)`). An `S` clustered with another short
  option, or `-S` attached to its argument, is the same split-string option
  (`env -vS "git stash"`, `env -iS "git stash"`, `env -S"git stash"`,
  `env -vS"git stash"`), including behind those openers, wrappers and
  assignments. The reason is the one the bare command already gets.
  GNU coreutils 9.4 `env` options are read with `getopt_long`: a long option
  matches by any unambiguous prefix, its value attached with `=` or taken from
  the next argument, and short options cluster, so `env --split "git stash"`,
  `env --s "git stash"`, `env --split="git stash"` and `env --spl="git stash"`
  are the same split-string option as `env -S`. `--unset` and `--chdir`, and
  their prefixes, consume their value, so that word is not the command. In the
  split string, GNU coreutils 9.4 escapes are decoded: `\_` is an argument
  break (a space inside double quotes, and literal inside single quotes),
  `\t` `\n` `\f` `\v` `\r` embed that character, `\\` and the quote escapes
  insert themselves, `\c` ends the string, and `\#` is a literal hash. An
  embedded tab or newline is read as a space, so `env -S 'git\tstash'` is
  `git stash`. The words that split produces are parsed as env options before
  the command, so `env -S '--unset git stash'` unsets `git` and runs `stash`.
  A variable reference (`$HOME`, `${DIR}`) or an unknown escape cannot be known
  without runtime state and is refused as opaque, including when it sits inside
  a nested `-S`. A `NAME=VALUE` word is kept in the command, so a `GIT_CONFIG*`
  assignment after an env option is still refused (`env -i GIT_CONFIG_GLOBAL=/tmp/c git x`,
  `env -S '-i GIT_CONFIG_GLOBAL=/tmp/c git x'`). The refusal is that command's
  own reason when the command can be read. A wrapper is read by the basename of
  its word, the way `git` already is, so `/usr/bin/env`, `/bin/env`, `./env` and
  the same three spellings of `sudo`, `command`, `nohup`, `exec`, `time`, `nice`,
  `xargs`, `timeout`, `doas` and `ionice` are that wrapper. `/usr/bin/env -S "git stash"`,
  `(/usr/bin/env -S "git stash")`, `/bin/env --split="git stash"` and
  `/usr/bin/sudo env -S "git stash"` get the bare command's reason.
  Each other wrapper is read from its own option table (the short and long options that tool
  documents, and which of them take a value) with those same getopt rules, so `sudo -n git stash`,
  `command -p git stash`, `time -p git stash`, `doas -n git stash`, `xargs -r git stash`,
  `xargs -t git stash`, `ionice -t git stash`, `/usr/bin/sudo -n git reset --hard` and
  `( sudo -n git stash )` get the bare command's reason. Short options cluster and take an
  attached or a separate value (`sudo -nu bob git stash`, `sudo -ubob git stash`,
  `sudo --user=bob git stash`), and `--` ends that wrapper's options. An option the table does
  not list, before a word that could be git, is refused as opaque and is never allowed.
  That check drops a trailing `)` glued to the later word, the same way a subshell is
  unwrapped, so the refusal holds when the closing parenthesis touches the word
  (`(sudo -Q $X)`, `( sudo -Q $X)`, `(sudo -Q "$X")`, `(sudo -Q ${X})`, `(sudo -Q g$X)`,
  `(env -Q $X)`, `(nohup -x $X)`, `(doas -Q $CMD)`, `(nice -5 $X)`, `x=1; (sudo -Q $X)`,
  `(sudo -Q $X); ls`, `! (sudo -Q $X)`, `{ (sudo -Q $X); }`). A quoted or escaped
  literal `)` ending a could-be-git word after an unlisted option (`sudo -Q 'g)'`,
  `sudo -Q g\)`) is now refused: splitting the words drops the quoting, so that `)`
  cannot be told from a subshell's. `(sudo -Q ls)`, `(sudo -Q ls )`,
  `sudo --not-a-sudo-option ls /tmp` and a word made only of `)`
  (`( (sudo -Q ls ))`) stay allowed.

## [v0.3.1-rc4] - 2026-11-06

Fourth prerelease for v0.3.1. Routed to TestPyPI by release-publish.yml.
Install with the sha256-checked wheel recipe in
[`docs/install-release-candidates.md`](docs/install-release-candidates.md)
(never TestPyPI as an index); wheel sha256 `<from A.3 step 4>`.

The release candidates exist to find and fix problems while specy-road is used
on real projects; rc4 fixes what testing rc3 turned up. Work on the roadmap
continued in parallel, and the features that landed during this cycle are
included in this build. Existing adopters run `specy-road upgrade` (it
refreshes the schemas and regenerates a drifted digest) and read *Upgrading*
in [`docs/whats-new.md`](docs/whats-new.md#specy-road-031): `move-node`,
`refresh-profiles`, the escalation rules, reviewer runs, review filing,
the review policy pin and `session end` change behaviour.

### Fixed since rc3 (found in real-world testing)

- **A new project passes its own checks.** `init project` writes `roadmap.md`
  and `roadmap-context.md`, so `export --check` and `digest --check` pass on a
  fresh scaffold; `doctor` works in a repository with no remote; help text
  names only commands a pip install has.
- **Landing recovers on its own.** `finish-this-task` resolves roadmap chunk
  conflicts the branch only inherited and undoes its bookkeeping commit when a
  landing fails, and a failed roadmap write restores every file.
  `reconcile-branch` clears the generated-file conflicts parallel PR-mode
  leaves get.
- **Workers and reviewers launch explicitly.** Cursor workers run sandboxed
  without `--force` unless the roster opts in with `cursor_force`. Claude Code
  workers and reviewers set their mode explicitly and check authentication
  before launch, so a subscription login works. A delegated reviewer always
  runs a named model, `prompt --channel cli` launches nothing without `--run`,
  and harness binaries off `PATH` and large prompts no longer fail a launch.
- **Rosters and installs you can check.** `models roster` writes roster
  entries, `orchestrate plan --roster-from-worktree` tries one before it
  lands, `refresh-profiles` installs only rostered profiles, and `doctor` says
  which install is running.
- **The review loop knows when to stop.** `policy.max_fix_rounds` and `review
  defer` move findings of a new input class to a follow-up leaf, converging
  loops are not escalated, fix rounds ask for a whole-class audit, and
  unplanned test removals need a reviewer check. `review record` refuses
  joined observations only when a joined part names a defect, and a refused
  record leaves a trace.
- **Dependency cycles through group dependencies are caught.** `validate` and
  `add-dependency` refuse a cycle made through an inherited group dependency.
- **`upgrade --dry-run` is isolated, and `upgrade` finishes the job.** A dry run
  never reaches the caller's repository from its scratch copy, and `upgrade`
  regenerates a drifted digest. A real run is not yet isolated the same way: see
  *Known issue* below.
- **The generated files and a few review files refuse symlinks out of the
  repo.** Other writers do not yet: see *Known issue* below.
- **composer-2.5 is kept out of executor and reviewer roles under
  `signed_reviews`,** after it was seen bypassing specy-road's guidance.
- **Review deferrals are bound to the decision that recorded them.**
- **`apply --dry-run` never touches live files.**
- **GUI Publish regenerates the generated files and refuses without a remote.**
- **`review delegate` works on Claude Code and Cursor:** schema accepted, answer
  read after prose, one repair turn for a refused answer.
- **The gate never counts a review from a model that wrote a READY.**
- **Review filings take the leaf's lock and are made only as the caller;**
  hand-filed reviews count only when signed or with
  `policy.count_human_filed_reviews`.
- **The review policy is pinned at claim;** a human runs
  `specy-road review accept-policy` to accept a change.
- **`session end` ends only your own session.**
- **`finish-this-task` validates before bookkeeping** and never leaves a
  half-mutated tree.
- **`worker terminate` ends descendants that escaped its process group.**
- **`brainstorm verify` normalizes quotes** (citation markers, typographic
  punctuation).
- **Brainstorm skill: `brainstorm start` is the single first call.**

### Also in this build (roadmap work that continued alongside testing)

- **Restructure the outline without renumbering everything.** `move-node`
  changes only the moved subtree's ids (`--id`, `--fill-gaps`,
  `--renumber-outline`). New commands: `indent`, `outdent`, `group-nodes`,
  `remove-node` and `rename-refs`; `apply` runs the same operations as one
  validated batch.
- **Reviewer runs are read-only.** The reviewer returns structured output,
  specy-road files the review record, and review usage is visible per round.

### Added

Roadmap restructuring

- `specy-road indent <ID>`, `outdent <ID>` and
  `group-nodes --into-new NEW_ID --title T [--type milestone] ID...` re-level
  the outline from the CLI and print the `old -> new` map. Only the moved
  subtree's ids change. With nothing to do, indent and outdent exit 1 with
  `no previous sibling` or `already at root` and write nothing.
  `group-nodes` creates a parent (with codename and planning sheet) at the
  earliest listed sibling's position and moves the listed siblings under it as
  `NEW_ID.1`..`NEW_ID.N` in argument order, as one transaction validated once;
  the ids must be distinct siblings and `NEW_ID` a free child id of their
  parent. The PM UI's `POST /api/outline/group` runs the same operation and
  answers 400 with a string `detail` for any refused input.
- `specy-road rename-refs '<{"OLD": "NEW"}>' [--dry-run]` rewrites display-id
  references in live nodes' planning sheets, titles and acceptance in one pass,
  so swaps and chains are safe, and prints a count for each place it changed.
  Fenced code blocks and `<!-- historical -->…<!-- /historical -->` spans are
  left as written. `move-node`, `indent`, `outdent` and `group-nodes` take
  `--rewrite-refs` to do the same for the ids they change, in the same
  transaction (the PM UI's requests take `rewrite_refs`, default false).
  Without the flag a move rewrites no prose and prints how to do it. `docs/`,
  `CHANGELOG.md`, `work/`, `roadmap.md` and git history are never rewritten.
- `specy-road remove-node <NODE_ID> [--dry-run]` deletes a never-started node
  and its planning sheet. It refuses, listing every blocker, when the node is
  not `Not Started`, has a registry claim, has children or dependents, or when
  any path it would touch resolves outside the repository. `--dry-run`
  rehearses the removal on a scratch copy and writes nothing.
  `archive-node --hard-remove` and the PM UI's delete use the same checks.
- `specy-road apply` accepts `move-node`, `group-nodes`, `indent`, `outdent`,
  `remove-node` and `archive` entries alongside `add-node`, `edit-node` and
  `add-dependency`, for example
  `{op: move-node, node: M2.4, to_parent: M3, fill_gaps: true}` or
  `{op: group-nodes, nodes: [M3.1, M3.2], into_new: M3.5, title: Export}`.
  Every entry is checked against its own command's options before anything
  runs, and an unknown field refuses the file (`change N: not a valid <op>: no
  field '<key>'`). Each entry sees the graph the earlier ones left, so name a
  moved node by its new id. The final graph is validated once; a refusal
  restores `roadmap/` (registry and archive included), the planning sheets and
  the regenerated `roadmap.md` / `roadmap-context.md`. `--dry-run` also prints
  one `old -> new` line per existing node whose id the batch changes.
- `specy-road author-approach <ID> [<ID>...]` prints a prompt to write a
  leaf's `## Approach` from its title, acceptance, touch zones and ancestor
  intents, ending with a `git commit --only <sheet>`; `-o` writes it to
  `work/prompt-approach-<ID>.md`. `brainstorm promote` now puts its "Not
  written yet" placeholder under `## Approach` instead of `## Intent` (the old
  placeholder is still detected). Every pickup skip reason for an unwritten
  Approach names the command, and `grind-session --plan` and `orchestrate
  plan` print one `needs Approach …` line listing those leaves.
- `specy-road reconcile-branch [NODE_ID] [--base BRANCH] [--remote NAME]`, run
  in a PR-mode leaf's worktree, clears the conflicts on
  `roadmap/registry.yaml`, `roadmap.md` and `roadmap-context.md` that every
  other open PR gets once one PR merges: it fetches and merges the
  integration branch, takes its registry (minus this leaf's row once
  finished), renders the two generated files again, commits and pushes. A
  conflict on any other path aborts the merge, names the paths and exits 1.
  Pickup's registration commit now also carries the regenerated
  `roadmap-context.md` (and `roadmap.md`), so `digest --check` passes right
  after pickup. See `docs/git-workflow-parallel-prs.md`.

Review loop

- `policy.max_fix_rounds` in `roadmap/orchestration.yaml` (integer, unset by
  default) caps the blocking review rounds a leaf may spend. Once the budget
  is spent and a counted review still blocks, `handoff status` reports
  `fix_round_budget_spent` (exit 1) and prints one runnable next step: a
  forced RCA prompt, `review defer`, an executor or reviewer prompt matching
  the RCA's action, or a `specy-road decisions add` for a human. RCA records
  accept the action `defer_findings` with a `deferred_findings` list. The new
  `specy-road review defer <NODE_ID> --rca <file>` asks for confirmation at a
  terminal, adds a follow-up task per title next to the leaf, records a closed
  decision and writes `work/reviews/<NODE_ID>/DEFERRAL-<round>.yaml`; the
  review gate then stops counting the blocks it covers. It refuses partial
  coverage, an input class already deferred in an earlier round, and a
  correctness finding on an acceptance id that passed earlier.
- `worker message --fix-round` sends a `## Fix round` message built from the
  current blocking findings, plus an instruction to audit each finding's
  class (`--text` / `--file` are optional with it; it refuses when no review
  blocks). A rework prompt with blocking reviews carries the same instruction:
  name the kind of input or state that failed, check everywhere it can reach,
  prefer a design change that removes it, and list what was checked under
  `## Probes` in the implementation summary.
- `planned_test_changes` can be edited after pickup: `edit-node` takes it with
  `--set`, `--add` and `--remove`, and `add-node` takes a repeatable
  `--planned-test-change`. When a leaf or milestone removes or weakens a test
  that no `planned_test_changes` lists (removed test or test file, new skip,
  lost assert), `review-packet` adds `## Required check: unplanned test
  removal`, whether or not `policy.integrity_gate` is on, and `review record`
  refuses an approve that does not record one `pass` acceptance entry per
  listed line, keyed by that line. A list on the integration branch or on the
  node at the reviewed commit counts, and a milestone's list includes its
  leaves' lists. `docs/acceptance-evidence.md` explains how to authorize a test
  change after pickup.
- When `review record` (or `review delegate` filing) refuses a rostered
  model's record, it writes `work/reviews/<NODE_ID>/REJECTED-<model>.md` with
  the commit, the time and the refusal text; a later successful filing clears
  it. `handoff status` and `review list` show `record refused <age> ago:
  <first line>` for the commit under review, and their JSON carries a
  `refused` map. `review list` gains `--json`.
- `specy-road review usage <ID> [--json]` lists every `review delegate` run of
  a leaf, earlier rounds included: model, harness, round, commit, state, turns
  and usage, then a total. `review delegate` keeps each earlier round's
  `RUN-<model>.json`, log and notes under `work/reviews/<ID>/history/` instead
  of appending to one log. `worker usage` prints `executors`, `reviewers` and a
  combined `total` line for a node with delegated reviewer runs (also in
  `--json`). Usage a harness did not report shows `?`, not 0.
- `mark-implementation-reviewed` adds a `Review-tally:` trailer to each leaf's
  gate commit (rounds, blocks, approvals, integrity findings, RCA escalations,
  findings per category). `roadmap-context.md` gains a **Quality by area**
  section built only from those trailers in tracked history, so every checkout
  and CI get the same output: per touch-zone area of the last
  `policy.quality_window` landed leaves, leaves landed, leaves without a tally,
  mean rounds, block rate, integrity findings and RCA escalations. Areas above
  `policy.quality_threshold` are flagged and listed first;
  `policy.quality_area_depth` sets how many path components name an area. With
  `policy.quality_routing: true` (default false), `orchestrate plan` asks for
  one strong-set reviewer on ready leaves in a flagged area. See
  `docs/orchestration-quality.md`.
- A milestone held by `policy.milestone_full_review` (all leaves Complete, no
  passing full review) is now reported: `validate` (and so `upgrade`) prints a
  notice naming the three ways out (the review commands,
  `edit-node <ID> --set status=Complete`, or
  `policy.milestone_full_review: false`), `why-blocked` adds the same notice
  (`review_hold` in `--json`), and `list-nodes` shows
  `In Progress (review hold)`. The notice does not count under
  `validate --strict`.
- `specy-road ready --run` flags a command that exits 0 but whose output shows
  a failure ("command not found", "No such file or directory", "Permission
  denied", "cannot open"): the READY is still written, with a `warning` on the
  verifier row and in the review packet. A new `--run-argv '<JSON array>'`
  runs a verifier without a shell. Every `--run` and `--run-argv` is checked
  before any of them runs; a blank command or one containing a NUL byte
  refuses the whole command, and a verifier that cannot start is recorded as
  exit 126 or 127 and refuses the READY instead of crashing.

Workers, rosters and installs

- `specy-road models roster --executor ID --reviewer ID --coordinator ID`
  (each repeatable; a profile file name, `api_id` or alias) prints ready-made
  roster entries; `--write` appends them to `roadmap/orchestration.yaml` and
  keeps its comments. An unknown id is refused with the nearest matches.
  `validate` warns on a malformed or missing roster `profile:` path, and
  `orchestrate plan` reports such an entry as `invalid profile: …`. With no
  coordinator rostered, the plan says `coordinator: this session`.
  `orchestrate plan --spread` spreads leaves round-robin across the capable
  entries. See `docs/orchestration-roster.md`.
- `orchestrate plan --roster-from-worktree` plans from the uncommitted
  `roadmap/orchestration.yaml` under a `DRY RUN` banner (with `--json` the
  banner goes to stderr and the JSON has `roster_ref: "worktree"`); nothing may
  launch from that plan. `models list` starts with the roster file and the ref
  it was read from, and lists `uncommitted roster changes`. A new `roster_add`
  list in `roadmap/orchestration.local.yaml` adds roster entries for this
  clone only; an id already in the roster is refused, and so is a CLI-channel
  entry unless the same file sets `allow_local_cli: true`. Local entries do not
  count toward the review gate.
- `specy-road worker sync --wait --until completion` (or a comma list of
  `completion`, `error`, `intervention`) waits until one of those events
  arrives, so tool-use output no longer ends the wait. Runs of `(tool use)`
  output lines show as one line (`#5-#10 output: 6 tool uses`; `--verbose`
  shows each). When a completion reports `READY file missing`, sync suggests
  `specy-road worker resume W --ready-only`, which runs one turn with a short
  prompt to write READY for HEAD only. `worker delegate --rework` treats a
  `completed` worker as ended instead of refusing.
- `env_setup.link` in `roadmap/git-workflow.yaml` symlinks paths such as
  `.venv` or `node_modules` from the main checkout into each new worktree
  (steps run copy, then link, then cmd). The link is bounded to both trees and
  added to the shared `info/exclude`; `doctor` lists links and reports a
  missing source. In a linked worktree, a command whose
  `SPECY_ROAD_REPO_ROOT` names another worktree of the same repository now
  uses the worktree you are in (before, `ready` run there wrote READY against
  the main checkout); `worker delegate`, `message` and `resume` set the
  variable to the worker's own worktree. See `docs/orchestration-worktrees.md`.
- A `nested_repos` object entry in `roadmap/git-workflow.yaml` accepts `land`,
  `base` and `refuse_behind_remote`, for repositories that hold local-only
  commits or must not be pushed without approval. `land: local` makes
  merge-mode finish merge onto the local integration branch and push nothing;
  `land: manual` lands nothing, prints `git -C <repo> merge --no-ff <branch>`
  and exits 1 until you merge (default `push`). `base: local` takes new
  worktrees and the merge base used by `worker reconcile`, the implementation
  gate and `review-packet` from the local integration branch (default
  `remote`). `refuse_behind_remote: true` refuses a local branch that its
  remote branch is ahead of. The defaults keep today's behaviour.
- Four optional preferences for repositories with stricter rules; leaving them
  out keeps today's behaviour (see `docs/git-workflow-preferences.md`):
  `decisions add --local` writes the gitignored `roadmap/decisions.local.yaml`,
  which `decisions list` and `orchestrate plan` merge over
  `roadmap/decisions.yaml` by id (local entries win; `list` shows
  `(local)`/`(shared)`, `"source"` in `--json`); `pr_body_footer` in
  `roadmap/git-workflow.yaml` is appended to the PR body `finish-this-task`
  writes; `implementation_summary: commit | local` chooses whether executor
  prompts say to commit the summary (an ignore rule in `.gitignore` wins and
  `validate` names it); and `land: push | local` makes merge mode merge into
  the local integration branch without fetching or pushing (with `local`,
  `--delete-branch` leaves the remote branch alone).
- `specy-road chore garden` reports drift, one line per finding:
  `stale-command` (unregistered commands in docs and agent files),
  `advisory-rule` (rules marked `enforced: advisory`) and `ratchet-grew`
  (ratchet baselines that grew since the newest tag). It exits 0; `--json`
  gives the same report. `--open-chores --under <PARENT>` adds at most one
  chore leaf per finding class under that node, and none while one is still
  open; it never edits code or docs. The optional `policy.garden_cadence_days`
  makes `validate` warn when gardening is due. See "Gardening" in
  `docs/orchestration-chores.md`.
- `specy-road doctor` starts with an "Install" section listing every
  `specy-road` / `specyrd` on `PATH` in order, marking the running one, and
  warns when the first `specy-road` on `PATH` is not the running install. Every
  command now warns on stderr when the managed block in `AGENTS.md` or
  `CLAUDE.md` was written by a different specy-road version, and names
  `specy-road upgrade`.
- Setting `"agents_block": "minimal"` in the git root's
  `.specyrd/manifest.json` makes `refresh-stubs` and `upgrade` write a 3-line
  `AGENTS.md` section that only points at `.specyrd/AGENTS.md` and the two
  addenda; the default (`full`) still repeats the floor rules for agents that
  read only `AGENTS.md`. When either command first creates
  `.specyrd/AGENTS.md`, it prints that file's headings and a `rules:` line for
  each matching heading in your own `AGENTS.md`, so you can drop the stale
  copy; it edits nothing outside the managed section. Each `validate`
  `context:` line now ends with the harness's total lines and bytes, and names
  a file Claude Code imports twice (counted once).

### Changed

- **Security:** a model observed to bypass specy-road's guidance is excluded from the executor and reviewer roles
  while `policy.signed_reviews` is on. A profile may record `guidance_bypass_observed: {date, harness,
  evidence}` (any other shape makes it invalid; `models show` prints it); the shipped **composer-2.5** profile does,
  alias `composer-2.5-fast` included, from the 2026-11-05/06 replay (CR1, CR3, CR5, 2 of 5 delegated reviews): a
  finding about that model, not the Cursor harness. An entry launching a model flagged on the integration branch or
  in the bundled profiles is skipped by `orchestrate plan`, refused by `worker delegate`, `review delegate` and
  `prompt` (chores, resume and `message` included, before any preflight or harness), shown as excluded and never
  offered by `handoff status`, and its records do not count at the gate. The roster key
  `allow_guidance_bypass_model: true` (committed roster only; a `roster_add` entry is refused) lets it back in at the
  developer's own risk, with a warning on every executor or reviewer launch; `validate` and `doctor` warn for each
  flagged entry. The coordinator role, and everything with `signed_reviews` off, are unchanged.
- The `specyrd-brainstorm` skill (description and first paragraph, in every
  harness's rendered copy) and `suggested_prompts/brainstorm-roadmap.md` Phase 1
  say to make `specy-road brainstorm start` the next tool call after reading the
  skill, alone in its tool-call batch with no parallel read or search, then read
  the prompt file it names. The old "not even in the same step" wording, which
  Cursor read as the turn, is gone. Wording only; the CLI does not enforce it.
- The toolkit's file cap (`constraints/file-limits.yaml`) went from 400 to
  1000 lines per file, with a 750-line hard alert that warns and fails only
  under `specy-road file-limits --strict-hard-alerts`. The per-file overrides
  that existed only to sit above 400 lines were dropped; the
  `set_gate_status_fixture` function override and the 1100-line override for
  the verbatim orchestration proposal stay.
- Cursor workers launch and resume with `--trust --sandbox enabled` instead of
  `--force --trust`: `--force` force-allowed every command not explicitly
  denied. A roster entry opts back in with `cursor_force: true` (boolean,
  default `false`, `cursor` entries only), which passes `--trust --force` on
  launch and resume. `orchestrate plan` and `doctor` warn once per entry that
  sets it, and per `cursor` entry whose `channels.cli` or `cli_resume` passes
  `--force`, `-f` or `--yolo`, read as the shell splits the command (so
  `--force; true` counts); a custom command keeps its own flags. A Cursor
  worker's `launched` event records the permission flags passed
  (`detail.permissions`). Where Cursor's sandbox cannot start (Ubuntu 24.04's
  AppArmor user-namespace restriction), the worker exits 1 at launch: fix the
  host or set `cursor_force` (docs/orchestration-workers.md, Cursor
  permissions).

- `specy-road file-limits` now counts functions in `.tsx` files, so the same
  tree can report different function counts under 0.3.1 than under 0.2.x, and
  a local run can disagree with CI pinned to an older version.

- `specy-road move-node` changes only the moved subtree's ids. The node takes
  the next free id under its new parent (gaps are left as they are), or a
  chosen free id with `--id NEW_ID`, or the lowest unused child number with
  `--fill-gaps`; its descendants keep their own last segment
  (`M1.2.4` -> `M2.5.4`), and every other node keeps its id. Planning sheets,
  registry claims and touch zones are rewritten only for the renumbered ids,
  in one atomic write. Pass `--renumber-outline` for the old whole-outline
  renumber. The PM UI's drag, indent and outdent likewise change only the
  moved subtree's ids, a sibling reorder changes no id, and add keeps every
  existing id; send `renumber_outline: true` to renumber the whole tree.
  `POST /api/outline/move` takes `new_id` and `fill_gaps`, and
  `POST /api/nodes/add` takes `new_id`. An unknown node on indent, outdent or
  add now returns 400 (before: 200, 500 and 404).
- `archive-node --hard-remove` and the PM UI's delete now also refuse a node
  that is not `Not Started` or that is claimed (before, only children or
  dependents blocked them), and refuse to write through a symlink that leaves
  the repository.
- Reviewer runs started by `review delegate` or `prompt --channel cli` are
  read-only. The reviewer returns its record as structured JSON
  (`--json-schema` for Claude Code, `--output-schema` with
  `sandbox_mode=read-only` for Codex, `--mode ask` without `--force` for
  Cursor), and specy-road files it through `review record`. Antigravity
  (`agy`) gets `--json-schema`, `--output-format json`, `--sandbox` and
  `--print-timeout 30m`, and a permission-skipping flag is refused. Any file
  the reviewer changes other than its `notes-<model>.md`, or a moved ref,
  fails the run and nothing is filed; missing or invalid output asks for a
  rerun. A second reviewer run on the same leaf is refused while one is
  running. Custom `channels.cli` reviewer commands go through the same capture
  and check. See `docs/orchestration-reviewer-output.md`.
- A Claude Code reviewer (`review delegate`, `prompt --channel cli`) launches
  `--bare` only when its environment has `ANTHROPIC_API_KEY` or the user
  settings define `apiKeyHelper`. Otherwise it runs in explicit mode
  (`--setting-sources user --strict-mcp-config`), so a subscription login
  works. Profile `access.launch_mode: bare` or roster `launch_mode: bare`
  forces bare mode; a forced bare launch with neither credential is refused
  before it starts, naming the fixes. The RUN record and the filed REVIEW
  carry `launch_mode`, and `orchestrate plan` prints a `reviewer auth:` notice
  for each such reviewer (text and `--json`). The key's value is never
  printed.
- Claude Code workers no longer rely on `claude -p`'s default mode: a worker
  launches and resumes with `--setting-sources user,project,local`, so it keeps
  its hooks, project settings and subscription login even if `-p` becomes bare
  by default. A profile with `access.launch_mode: bare` passes `--bare` (plus
  `--settings` when only an `apiKeyHelper` authenticates). When bare is forced
  and neither `ANTHROPIC_API_KEY` nor an `apiKeyHelper` is available,
  `worker delegate`, `worker message` and `worker resume` refuse with a
  `worker auth:` line before writing any worker state. A `channels.cli`
  command is still run as written.
- A review loop whose blocking findings are falling is no longer escalated to
  root-cause analysis by the `same_family` or `review_rounds` rules (the count
  never rose and fell at least once over the last
  `escalate_same_acceptance_blocks` rounds, and the latest round fails no
  acceptance id). `same_acceptance`, forced analyses and `max_fix_rounds` still
  apply. `handoff status` prints the trend (`findings by round: 13, 2, 2, 1, 0;
  acceptance all pass since round 2`) and `converging; escalation deferred`
  when a rule was held back (`findings_trend` in `--json`). Set the new
  `policy.escalate_when_converging: true` to restore the old behaviour.
- A rework prompt for a leaf with an accepted root-cause analysis opens
  `## Rework` with a `### Governing design: RCA-<n>.md` block: the recommended
  action, any proposed criterion and the findings marked `in_scope_must_fix`,
  and a note that a review fix contradicting it is overruled. Each review
  heading says whether it was filed before or after that RCA. An RCA that
  cannot be carried is named in the prompt, and `worker delegate --rework`
  refuses naming the file instead of crashing.
- The executor prompt has a **Tests:** block with the three lean test rules,
  and the reviewer's excess checklist quotes the same sentences, so the two
  prompts cannot drift apart.
- `specy-road refresh-profiles` (and so `upgrade`) adds only the bundled model
  profiles that a `roadmap/orchestration.yaml` roster entry names, by id,
  alias or `profile:` path; `--profiles all` restores the old behaviour, and
  `--only` and `--force` paths still win. Existing profile files are not
  deleted. A roster id that differs from a bundled api id only in punctuation
  or a vendor or effort prefix or suffix gets a hint naming the `profile:`
  line to add.
- `specy-road upgrade` starts with the version and project it is writing
  (`previewing what specy-road <v> would write: …` under `--dry-run`) and the
  install report. `--dry-run` applies the same write plan to a temporary copy,
  runs `validate` and `digest --check` there, and exits with validate's code;
  your checkout is still not written. After a real run, upgrade names any file
  it pushed over its `file-limits` cap, separately from files that were
  already over, and lists other worktrees sharing the install that still need
  `specy-road upgrade`. A new scaffold's `constraints/file-limits.yaml`
  excludes `AGENTS.md` and `CLAUDE.md`.
- Two leaves whose touch zones meet only through a shared zone (default
  `planning/` and `shared/`) are no longer split into separate batches by
  `grind-session --plan` and `orchestrate plan`, and `validate` no longer warns
  about the overlap; two leaves naming the same file or subdirectory under a
  shared zone still overlap. Set the list with `grind.shared_zones` in
  `roadmap/git-workflow.yaml` (`[]` turns the rule off); the plan prints the
  shared zones it ignored (`shared_zones_ignored` in `--json`).
- `validate` is quieter: the untracked touch-zone notice names at most 10
  nodes, claimed or In Progress first, and counts the rest by status
  (`validate --all` lists them all); context-size warnings unchanged since the
  last run fold into one line, `context: N warnings unchanged (validate
  --context shows them)` (`--strict` still fails on them); it notes
  `.gitignore` patterns repeated above the managed block without editing the
  file; and when an ignore rule matches tracked files, it prints the
  `git rm --cached -- ...` command. The managed `.gitignore` comment says
  `.specyrd/manifest.json`, when present, stays tracked.
- `refresh-stubs` lists a file written through a symlinked directory once, by
  its real path, with `(<link> → <target>)`, and a dry run and a real run print
  the same lines. When `.gitignore`'s managed block gains a rule, the files it
  matches are listed (at most 20): tracked ones stay tracked, untracked ones
  are now hidden from `git status`. `session end` says `ended your only live
  session <A> here (this shell's id <B> has no record)`.

### Fixed

- **Security:** `specy-road upgrade --dry-run` drops every `GIT_*` variable for its temporary copy, not five, and the
  copy reads no global or system git config, so a caller's `GIT_CONFIG_COUNT`, `$HOME/.gitconfig` or XDG config can no
  longer run a `core.fsmonitor`, `filter.<x>.clean` or `core.hooksPath` command. The copy has no hooks and no template.
  Upgrade's git calls time out after 60 s, except the ignored-file check. A failed `git init`, `add` or `commit` in a temporary copy, the plan's
  included (so a real run too), prints `error: git <command> failed in the temporary copy (<reason>)` and exits 2
  without writing or validating, and so does a failed
  `ls-files` on `roadmap.md` (in a real run it names the checkout), before a generated file is written.
  `GIT_CEILING_DIRECTORIES` no longer hides a tracked `roadmap.md`.
- `specy-road digest`, `digest --check` and `digest -o -` with no roadmap manifest print the one line
  `no roadmap manifest: expected <root>/roadmap/manifest.json` on stderr and exit 1, writing nothing, the same as
  `export --check`, instead of a traceback.
- The notes rules in the reviewer and repair-turn prompts name every clause break `review record` checks: `'. '`,
  `'! '`, `'? '`, `'; '` and all eight conjunctions (and, but, while, whereas, although, though, yet, plus). The
  check itself is unchanged. The `rework_rca` docstring now names `review_deferral.rca_deferral`, and two brainstorm
  verify tests patch `socket.getaddrinfo` instead of a private helper.
- **Security:** `review record` files only under the caller's own model (CR1). A worker
  (`SPECY_ROAD_WORKER_ID`) files only as its model, and a harness (`CLAUDECODE`, `CODEX_THREAD_ID`,
  `CURSOR_AGENT`) only for a roster entry on that harness; anything else exits 1 before any write. An
  unidentified caller must attest with `--human-filed "<who and why>"`, and the gate counts that record only
  when signed or under the new `policy.count_human_filed_reviews` (default false). `review delegate` and
  `prompt --channel cli --run` are unchanged. See docs/orchestration-review.md (Who may file a review record).
- `specy-road review delegate` no longer loses a review to one refused
  answer: when `review record` refuses it, the reviewer gets one repair turn
  carrying `review record`'s whole output and the notes rules, checked for
  writes and model like the first. A second refusal leaves the run incomplete,
  naming both; `RUN-<model>.json` keeps the first as `refusal`, and `--resume`
  of that incomplete run sends the repair prompt instead of the continue
  prompt. The reviewer prompt now ends, right before the JSON schema, with the
  approve-notes rules in operational form (one observation per line, each
  with `not a defect because <reason>` or a `required_changes` entry); the
  rule itself is unchanged.
- `specy-road review delegate` also gives one repair turn to an answer that
  does not parse (a fenced object, text after it, no object, an unfinished or
  schema-invalid object, a missing final message), when the last attempt
  exited 0 with no capacity error. The turn carries specy-road's reading of the
  final message and asks for the whole JSON object alone. `RUN-<model>.json`
  records `refusal_kind` (`parse` or `record`), `--resume` sends the repair
  prompt for the stored kind, and a second failure of either kind leaves the run
  incomplete, naming both. A refused answer, like an unparseable one, gets the
  repair turn only after a clean exit: a non-zero exit or a capacity failure
  gets none.
- **Security:** `specy-road session end` ends only your own session. The
  caller is always `SPECY_ROAD_AGENT_ID` or the derived id; a positional id or
  `--agent` only picks the target. Another agent's live record is kept and the
  command exits 1 naming the rule, unless a human passes `--force` with stdin a
  TTY; an expired record is still removed. `end` with no id no longer falls
  back to "your only live session" or "the only one on this worktree and
  branch": with no record under your id it names the id `session start`
  printed and ends nothing. The session guard's refusal now says not to end,
  edit or delete another session's record to get past it, and the agent rules
  say never to end, edit or delete another agent's session record (CR3).
- **Security:** a leaf's review policy is pinned at claim. Pickup's
  registration commit (`--local` too) keeps its subject and gains a
  `Review-policy: sha256:<hex> at <commit>` trailer: the digest of the roster,
  substitutions and policy in `roadmap/orchestration.yaml` and the review switch
  in `roadmap/git-workflow.yaml` at the integration branch commit claimed from.
  A policy file that does not parse refuses the claim before any registry
  write. When the integration branch's policy differs, the gate is not met
  (`mark-implementation-reviewed --yes` refuses) and `finish-this-task` refuses
  before any bookkeeping, before it reads the review switch, with one line per
  change, until a human runs `specy-road review accept-policy <NODE_ID>` in a
  terminal (`work/reviews/<NODE_ID>/POLICY-ACCEPTED.yaml`, checked against the
  new `policy-acceptance.schema.json`) or the leaf is re-claimed. A claim made
  before this change has no trailer and is judged as before. Pin and acceptance
  are honour-system, like READY files. The agent rules now say an executor
  never edits these files or the roster to get past the gate, and never files a
  review under any model id but its own.
- `brainstorm verify` finds a quote on a fetched page across the ways an
  agent's copy differs from the HTML: bracketed citation markers (`[43]`,
  `[44][45][46]`, `[a]`, `[note 1]`, `[citation needed]`) are removed,
  typographic quotes, apostrophes, primes, dashes and non-breaking spaces fold
  to their ASCII form, and soft hyphens and zero-width characters are deleted,
  in the page and the quote alike. A match still needs the same words in the
  same order, a quote that is only a marker stays `not-found`, and repo
  sources are still compared with whitespace collapsed only.
- `finish-this-task` runs `validate` before its first bookkeeping write, so an
  invalid configuration (for example `policy.reviewers_required: 1` with
  `require_implementation_review_before_finish: false`) is refused with
  validate's own error and `finish-this-task: nothing was changed`, instead of
  leaving the chunk and registry modified behind a Python traceback. A later
  failure before the bookkeeping commit (a refused validate, export or digest,
  an `OSError` on a write, a refused `git add` or `git commit`) puts back the
  bytes and index entries of every path finish could have touched, never from
  HEAD, so your own staged and unstaged edits survive. It names the failing
  command or path, reports any path it could not restore, and exits 1 with
  `nothing was committed; fix it and run finish-this-task again`. Before
  any of that, finish refuses with nothing changed when a path it writes
  into (a roadmap chunk, the registry, `roadmap.md`, `roadmap-context.md`,
  the PR-body file, or a summary's archive or reviews copy) is a symlink, a
  directory, a FIFO, a socket or a device, naming the path and what it is.
- `specy-road review delegate` and `prompt --channel cli` read a reviewer's
  answer when narration precedes it: for a text final message (Cursor's or
  Claude Code's `result` text, Codex's `agent_message` or `-o` file) the answer
  is the last top-level JSON object, which must end the message and still pass
  the review output schema. Text after it, an unfinished object, excessive
  nesting or no object is a rerun request naming the cause; an earlier valid
  object is never used instead. The `generic` / `agy` envelope path is
  unchanged.
- `review record` and the human approval of `mark-implementation-reviewed` take
  the leaf's review lock: they wait up to 10 seconds for another filing and
  refuse, writing nothing, while a `review delegate` or `prompt --channel cli
  --run` on the same leaf is running, so another filing no longer voids that
  reviewer's run as a review failure.
- **Security:** the review gate no longer counts a record from a model that
  filed a READY on the leaf (the executor or a fix author), whatever the
  record's `authored_fix`, verdict or signature; it is listed as ineligible
  with "the executor never reviews its own leaf", and `specy-road review
  delegate --model <that model>` is refused before any packet, lock or run
  record. The exclusion is by model id: another model of the same family still
  counts. READY authorship is cooperative attestation (an unsigned file).
- `specy-road review delegate` checks a roadmap reviewer's command as
  `prompt --channel cli` does, before the preflight and before any run record
  or log: a roster `channels.cli` that passes a bypass flag (`--force`,
  `--yolo`, one split by a line continuation) is refused with the same reason,
  a `generic` entry with no `channels.cli` no longer falls back to the
  profile's `access.cli`, and an entry that resolves to no API model id is
  refused even with `routing: dynamic`. A chore reviewer's launch is unchanged.
- The reviewer model check splits the harness log on `\n` only, as JSON Lines
  does, so a `result` event whose string carries an unescaped U+2028 or U+2029
  can no longer hide a model mismatch.
- PM GUI Publish regenerates `roadmap.md` and `roadmap-context.md` before
  committing, so the pushed commit passes `export --check` and
  `digest --check`. A graph that does not validate, or a generated file that
  is a link out of the project, is refused with `400` naming the cause before
  anything is staged. With no git remote configured, Publish no longer commits
  locally and then fails the push with git's raw error: `/api/publish/status`
  reports `blocked_reason: "no_remote"` and `POST /api/publish` returns `400`
  saying how to add one.
- `specy-road upgrade --dry-run` no longer commits into the caller's
  repository when `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`,
  `GIT_COMMON_DIR` or `GIT_OBJECT_DIRECTORY` is set (inside a git hook, for
  example): every git call in its temporary copy, and the copy's `validate`,
  runs without them, and a copy whose own `.git` was not created fails without
  validating.
- `specy-road upgrade` now regenerates what `digest --check` would fail on:
  when `validate` passes it writes `roadmap-context.md` when missing or drifted
  (a finished leaf's "Quality by area" section, for example) and `roadmap.md`
  when it is tracked and drifted, prints a `wrote` line for each (`would write`
  with `--dry-run`), and refuses a path that is a symlink out of the project.
  An untracked `roadmap.md` is left alone; an invalid graph regenerates nothing
  and keeps the `specy-road digest` next step.
- `review delegate` and `prompt --role reviewer --channel cli --run` on a
  Claude Code reviewer pass the inline `--json-schema` without its top-level
  `$schema` (Claude Code 2.1.318 rejected the draft 2020-12 reference, so every
  such review failed); `review-output.schema.json` keeps `$schema` for Codex
  and agy. A failed reviewer turn with no parsed error now names the last
  non-blank line of its log span (cut to 200 characters) in both the reason
  and `attempts[].error`, instead of `no error text`.
- `worker terminate` also ends what the harness started in a session of its own
  (Cursor's shell tool runs each command that way, so a `sleep` it was running
  kept going after "terminated"). Before the first signal it lists the group's
  descendants outside the group with their start times, and after the group is
  gone ends each one still running with the same start time (SIGTERM, then
  SIGKILL). A survivor, or a `ps` listing that fails, makes terminate fail
  naming it instead of reporting terminated. A process already re-parented to
  init before terminate ran is still out of reach.
- Security: `roadmap.md`, `roadmap-context.md` and some review files are no
  longer written through a symlink out of the directory that owns them. Other
  writers still can be: see *Known issue* under Deferred past 0.3.1rc4.
  `init project` treats a dangling `roadmap.md` or `roadmap-context.md` link
  as present (skipped without `--force`), and with `--force` lists a link out
  of the project as skipped with the reason instead of writing its target.
  Regenerating the two files (archive, GUI) skips such a link with a stderr
  line, and `finish-this-task` aborts the land naming it. `REJECTED-<model>.md`
  and `PACKET.md` are never written through a symlink at the file itself (a
  symlinked hand-off directory is still followed): `review record`
  keeps its own error, and `review delegate` exits 1 before launching.
- The pickup footer's one-time `grind-session` hint no longer dirties the
  working tree: its marker under `.specyrd/cache/` is written through the
  cache's own `.gitignore` of `*`, so a checkout whose `.gitignore` lacks
  `.specyrd/cache/` stays clean for the next pickup or
  `mark-implementation-reviewed`.
- The `on_complete` description in `git-workflow.schema.json` and step 7 of the
  `specyrd-finish` stub no longer say `merge` / `auto` always push: they land
  per `land` (`push` pushes; `local` fetches and pushes nothing).
- `apply --dry-run` no longer moves or changes a live file. Its scratch copy
  now rebases links in the copied graph trees onto the copy, as `remove-node
  --dry-run` already did, so an `archive` entry whose planning sheet is an
  absolute link into the repo moves the copy's sheet, not the live one, and an
  in-repo absolute chunk-directory link rehearses as the real apply runs.
  `archive` (and an `apply` `archive` entry) refuses, before writing or moving
  anything, a planning sheet, archive chunk, archive index or stored-sheet path
  that resolves outside the repo, naming the path, and archiving a sheet
  reached through a link removes the link it would leave dangling.
- Security: a review deferral now counts only when its marker is bound to the
  decision `review defer` recorded for it. Before, a hand-written
  `DEFERRAL-*.yaml` citing any closed decision on the leaf removed a counted
  block, and `handoff status` and `worker delegate --rework` called a deferral
  applied when its marker file merely existed. Now the gate, the next step and
  the rework's governing design all ask one check (`deferral_in_effect`): the
  RCA the marker names is valid, recommends `defer_findings` at the marker's
  round and defers exactly its items; the decision is closed, on the leaf and
  worded as `review defer` words it, and its answer now names each item's
  reviewer, full commit, finding, category, acceptance id and input class; the
  items still qualify. A marker that fails any of these resolves nothing, and
  `handoff status` names why. Deferrals recorded in the old answer format stop
  counting (the block stays); run `review defer` again on a fresh record.
- Doc corrections: `refresh-profiles` is described as copying by default only
  the missing profiles a roster entry names (`--profiles all` copies every
  missing one, `--only` adds one); the Cursor sandbox note no longer cites a
  private roster or decision; the bootstrap prompt gives the exact managed-block
  markers (`<!-- >>> specy-road managed block — do not edit inside <<< -->` and
  `<!-- >>> end specy-road managed block <<< -->`); and `review delegate`'s
  launch step says a `claude-code` reviewer runs bare or explicit, not always
  bare.
- `specy-road doctor` no longer fails in a repo with no remote. When the
  resolved remote (`--remote`, `SPECY_ROAD_REMOTE`, `roadmap/git-workflow.yaml`,
  else `origin`) is not configured, it says so in one line, skips the fetch and
  the branch, worktree and registry sections, and still reports the install,
  checkout, stashes and orphaned claims; `--fix` removes only the stashes it
  listed. A configured remote whose fetch fails still exits 1.

- A new project passes its own checks: `init project` also writes `roadmap.md`
  and `roadmap-context.md` from the scaffold graph (a `--dry-run` lists them; an
  existing one without `--force` is left alone and neither is written), so
  `export --check` and `digest --check` no longer exit 1 on a fresh scaffold.
  `validate` no longer reports the starter's `my-executor` placeholder, and an
  unmatched roster id is offered a closest profile only when a name of that
  profile has a similarity ratio of at least 0.6.

- Help text names only what a pip install has: `specy-road --help` points
  add-node and scaffold-planning at `specy-road <cmd> -h` instead of
  `python specy_road/bundled_scripts/...` paths, and the `gui` line names
  `specy-road init gui --install-gui` (the old `init --install-gui` was refused
  by the init parser). Every bundled subcommand's `usage:` line reads
  `specy-road <cmd>` rather than its module file name, and help that cited a
  `docs/*.md` file a pip install lacks now links the published copy.

- `specy-road prompt --channel cli` no longer launches anything by itself: it
  writes the prompt and prints the command it would run, and starts a process
  (the roster's `preflight` included) only with the new `--run`, for every
  role. A reviewer run takes its command from the roster entry only (never the
  profile's `access.cli`), refuses a model with no API id and a `channels.cli`
  passing `--force`, `--yolo` or `--dangerously-skip-permissions`, and runs in
  the leaf's own worktree (`--worktree PATH` overrides), refusing when there is
  none. The filed record carries `harness_model`, the model the harness
  reported; when it is not the rostered model it also carries
  `model_mismatch`, and the gate does not count it ("harness ran a different
  model").

- `review record` refuses a covered clause for joined observations only when a
  joined part names a defect. Neutral parts joined by "plus", "but", "while" or
  the like no longer cost a reviewer turn, and a defect part followed by a
  neutral part is now refused after a comma or "and" as after any other joiner.

- `finish-this-task`'s landing merge no longer stops on a conflict in
  `roadmap/manifest.json` or a roadmap chunk that the branch only inherited
  (through merges from the integration branch). It takes the integration
  branch's version, sets the finished node to Complete again by `node_key`,
  recomputes its ancestors and continues; the merge message names the files
  it resolved. When the branch did edit a conflicted graph file, finish aborts
  the merge, undoes its bookkeeping commit and says to run
  `git merge <integration>` on the branch, resolve, commit and re-run finish.
- `finish-this-task` in merge mode: when landing fails (rejected push, land
  check failure or crash), finish undoes its bookkeeping commit. The feature
  branch goes back to its earlier tip and the brief, prompt, implementation
  summary and worker logs come back, so a plain `specy-road finish-this-task`
  re-run starts clean; if the undo itself fails, the message gives the exact
  `git reset --keep` to run. Output now ends with the outcome: the
  `error: could not land merge to <branch>: <reason>` line comes after the
  land check's output, and on success `[ok] ...` is the last line.
- A roadmap write that fails part-way (an unwritable `planning/`, a file name
  the OS refuses) restores every chunk, the manifest and the planning sheets
  byte for byte and removes its temp files. This covers `add-node`,
  `edit-node`, move, remove, brainstorm promote and GUI add; `add-node` and
  `edit-node` print one `error:` line and exit 1 instead of a traceback.
- `validate` refuses dependency cycles that exist only through inherited
  dependencies (a node waits on its ancestors' dependencies) or through group
  rollup (a group completes when its children do); before, such a roadmap
  validated and then deadlocked scheduling. It reports `roadmap: dependency
  cycle: A -> B -> ... -> A`, with one line naming where each derived edge
  comes from, or `roadmap: inherited self-edge <id> via <ancestor>`.
  `add-dependency`, `set-dependencies`, `edit-node`, `apply` and the PM UI
  refuse such an edge and write nothing. `add-dependency` also reports
  `N descendant leaves now wait on <id>: ...` when a dependency on a group
  holds up leaves that were not waiting before.
- A codename derived from a long title is capped at 64 characters, counting
  any collision suffix, so the planning file name fits the filesystem.
  `add-node --codename` and `edit-node --set codename=...` refuse a value
  longer than 64 characters with one `error:` line, and nothing is written.
- `review delegate` launched a reviewer without a model, so the harness ran its
  own default, whenever the roster entry had no profile. It now resolves the
  model as worker launches do (the entry's `harness_model`, else the profile's
  `api_id`, else the roster id); when none resolves and the entry is not
  `routing: dynamic`, it refuses before writing a run record. The run record
  keeps `requested_model` and `reported_model`; a filed review carries
  `harness_model`, and a mismatch is marked `model_mismatch` and not counted by
  the gate.
- An approval no longer carries forward when another git repository sits
  inside the project (untracked or ignored by the root repository) and
  `nested_repos` does not configure it, because specy-road cannot see changes
  made there. `handoff ready` and `review record` record those repositories'
  commits as `sibling_heads`, and a review whose sibling repos have since moved
  or are dirty counts as stale. The `policy:` line in `review record` and
  `handoff status` names each counted review as `<model>@<commit>` and says why
  a carry was refused. `validate` warns once, naming any such repositories.
- Review packet and record friction: `review delegate` builds the review packet
  when `PACKET.md` is missing or was built for another commit, and says so.
  `review-packet` no longer warns about paths git ignores or globs that match
  nothing (one count line instead), a glob that matches a committed file counts
  as present, and `.git` and paths under it are never listed as uncommitted
  references. An `approve` refused for an unexplained defect states the rule
  in one sentence and quotes each offending `notes` line or `findings` entry
  with its location; a joined-observation refusal names the joining word and
  quotes both parts, and separators inside quotes or backticks no longer split
  a line. A failed reviewer run followed by a valid `REVIEW-<model>.md` at the
  same commit shows as `superseded` in `review list` and `handoff status`, and
  is not counted as a reviewer failure.
- Harness launches no longer fail on large prompts or on a harness binary that
  is not on `PATH`. Cursor gets a one-line instruction naming the prompt file
  instead of the prompt text as an argument. A custom `channels.cli` or
  `access.cli` whose `"<prompt>"` would exceed the 128 KiB argument limit is
  refused before launch, pointing to `{prompt}`. The `claude`, `codex` and
  `agent` binaries are found through the new optional roster key
  `harness_bin`, then `PATH`, then the installers' directories
  (`~/.local/bin`, `~/.claude/local`); a missing binary is refused with the
  directories searched (`docs/orchestration-harness-launch.md`).
- A completed, failed or terminated worker no longer takes a
  `policy.max_workers` slot. `handoff status` (text, and `orphaned_claims` in
  JSON) and `doctor` list registry claims with no live worker, no live session
  on the branch and no valid READY at the tip, with their age (`doctor --fix`
  does not release them). When `worker delegate` fails after claiming a leaf,
  or grind-session's implement hook fails, the error says the leaf stays
  claimed and names `specy-road worker delegate <ID>` and
  `specy-road abort-task-pickup`.
- `specy-road doctor --fix` no longer removes a worktree or branch still in
  use: a branch held by an unfinished worker, an open claim or an open
  milestone rollup is listed as `live: worker <W> (<state>)`,
  `live: claimed by <node>` or `live: open rollup of <id>`, `so --fix leaves
  it`. A branch with no commits of its own is reported as `no commits yet`
  instead of merged, and is also left alone.
- `specy-road worktree prune` no longer deletes another repository's linked
  worktree or clone that sits inside a leaf worktree. It refuses instead,
  naming the directory, its branch and the commits its upstream lacks (first
  20), with the next step. Configured `nested_repos` are still exempt, but not
  repositories nested inside them. Paths with spaces or non-ASCII names are
  read correctly.
- Cursor worker usage sums the token counts when a turn has more than one
  usage line, and `specy-road worker usage` marks `possible undercount`
  (`possible_undercount` in `--json`) on a turn of 20 minutes or more that
  averages under 300 output tokens a minute. A Cursor worker whose roster id
  differs from the model name Cursor reports (for example
  `cursor-grok-4.6-high` vs `Grok 4.6 High`) is priced from its roster entry's
  profile instead of showing `$?` and is no longer flagged as running a
  different model; on a real mismatch, a cost estimated from the roster is
  dropped (shown as `?`).
- `remove-dependency` accepts a display id, node_key or archived key, like
  `add-dependency`. A dependency the node does not list now exits 1 (it used to
  exit 0 with `[ok]`) and prints the node's actual dependencies plus
  `specy-road list-dependencies <ID>`. A refusal for an unclean working tree
  (`do-next-available-task`, sync, `mark-implementation-reviewed`) lists up to
  20 dirty paths and how to commit, stash or restore them. When
  `abort-task-pickup` is blocked by a worktree on the base branch, it prints
  the `git -C <wt> status --short` and `git worktree remove --force <wt>`
  commands to run.
- `session end` and `session touch` from a shell whose derived id has no
  record act on your one live session for this worktree and branch, including
  from a subdirectory; before, they refused or picked the wrong session when
  several worktrees had live sessions. `session start` prints the recorded id
  before the export line.
- `specy-road upgrade` adds the `work/*.template.md` files that prompts and
  command stubs refer to when they are missing (its refresh skipped `work/`).
  A path that resolves outside the repository is reported as skipped, the same
  in `--dry-run` and a real run.
- `file-limits` no longer measures archived implementation summaries
  (`work/done/implementation-summary-*.md`), so `finish-this-task` no longer
  fails when a long summary is archived under the template's `**/*.md` cap.

### Docs

- Installing a release candidate moved to `docs/install-release-candidates.md`:
  pip, uv pip, pipx and uv tool from the sha256-checked wheel, and the direct
  `test-files.pythonhosted.org` URL form. The recipe no longer puts TestPyPI
  and PyPI on one command line, where a squatted dependency name on TestPyPI
  could win: it downloads the exact wheel with `--no-deps`, checks its sha256,
  installs it, then pulls dependencies from PyPI only. The install docs name
  every extra (`[gui]`, `[gui-next]`, `[review]`) and gain a "Which install is
  running" section.
- New `docs/upgrading.md`: where `AGENTS.md` text goes after the rules split,
  how to preview a version you have not installed (`upgrade --dry-run` from a
  scratch venv), and how to tell which install (`pip`, `pipx`, `uv tool`) is
  running.
- `docs/roadmap-authoring.md` said the first commit on the feature branch
  registers the work; pickup commits the registration on the integration
  branch first (and pushes it unless `--local`), then branches.

### Deferred past 0.3.1rc4

- **Known issue:** several writers still follow a symlink out of the repository,
  including `refresh-schemas`, `upgrade` and the review commands. Only the
  generated files and a few review files are protected so far. Don't run
  specy-road on a checkout where an untrusted agent or process could plant
  symlinks. A full fix is planned before 0.3.1 final.
- **Known issue:** the composer-2.5 exclusion is a default guard, not containment.
  It misses a local `roster_add` entry with `family: human`, a profile whose
  `access.cli` runs the model, a flagged profile at a path git quotes, such as a
  non-ASCII filename, and a `--model` value that is not a literal word. Fixes are
  planned for rc5.
- **Known issue:** `upgrade` is not fully isolated from the caller's git config.
  In a real run its planning steps read global and system config, and git calls
  in the project itself can run a `core.fsmonitor` command set through
  `GIT_CONFIG_COUNT`. Fixes are planned for rc5.
- **Known issue:** don't run `specy-road upgrade` from a git hook or with `GIT_DIR`
  or `GIT_WORK_TREE` set. A real run follows them, can write files into that other
  repository, and may stop with a traceback. `--dry-run` is not affected. A fix is
  planned for rc5.
- The steering guard (executors cannot change the files that steer harnesses
  and specy-road unnoticed) moves to rc5; its branch is not in this release.

## [v0.3.1-rc3] - 2026-11-04

Third prerelease for v0.3.1. Routed to TestPyPI by release-publish.yml.
Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.3.1rc3

Builds on rc2 with the themes rc2 deferred (brainstorm editing, harness
compatibility, the research register) plus three new tracks: regression
prevention for the review gate, agent-loop performance and observability, and
the rc2 field feedback on worktrees, workers and the review loop. Existing
adopters run `specy-road upgrade --prune` and read *Upgrading* in
[`docs/whats-new.md`](docs/whats-new.md#specy-road-031): the milestone full
review, the approve-notes form and the gate-settings check change what the
review loop accepts.

### Headline changes vs v0.3.1-rc2

- **The gate reads evidence, not claims.** `specy-road integrity` reports
  removed tests, new skips, lost asserts, new lint suppressions and widened
  baselines; `specy-road impact` lists the tests that import a leaf's code;
  `review check-pre-existing` reproduces a "pre-existing failure" claim on the
  integration tip; `review red-green` proves each new test failed before the
  fix; `finish-this-task` runs `land_check_cmd` on the merge commit before it
  pushes; an executor records `blocked_on` instead of weakening a test.
- **Reviewers run like workers.** `review delegate` launches a rostered
  reviewer on its own harness with retries; delta packets for small fix rounds;
  one full review per milestone before it is marked Complete; `strong_review`
  for high-risk zones; project review lessons in every reviewer prompt;
  escalation when one reviewer family keeps blocking; `handoff status` says who
  can still supply a missing approval.
- **Worktree-first workers.** `do-next-available-task --worktree`,
  `env_setup`, `nested_repos`, `worktree prune`, `max_workers` counted across
  checkouts, resumable failed and stalled workers, queued follow-ups, a
  per-leaf timeline and normalised usage, `worker sync --wait`, a deterministic
  post-run check, and `chore` mode for worker-run work outside the roadmap.
- **Harness compatibility from facts.** A `harness-facts.yaml` fixture with
  captured `--help` output drives the model profiles, `refresh-profiles
  --capture` classifies a version bump, guard hooks ship per harness, every
  profile carries its avoid list, and `launch_mode`, `effort_by_role`,
  `harness_model` and `aliases` make rosters match what the harness runs.
- **Brainstorm editing and decisions.** Structured promote, batch ideas and
  verdicts from a file, policies as first-class outcomes, repository files as
  evidence, lenses from the frame, and a tracked `roadmap/decisions.yaml` for
  open human decisions and routing preferences.
- **Agent rules move to `.specyrd/AGENTS.md`.** `AGENTS.md` keeps a 17-line
  stub with the seven rules that prevent damage, `CLAUDE.md` `@`-imports the
  rules file, and `.specyrd/AGENTS.team.md` / `.specyrd/AGENTS.local.md` hold
  your own additions; `specy-road upgrade` migrates the old blocks.

### Added

Review gate and evidence

- `policy.red_green` in `roadmap/orchestration.yaml` (default false) and
  `specy-road review red-green <NODE_ID>`: each Python test function the leaf
  adds or changes runs with pytest by node id in a detached temporary worktree
  of the merge base (with the head's changed test files overlaid) and of the
  commit under review, and the outcomes go to
  `work/reviews/<NODE_ID>/RED-GREEN.md`. With the policy on, the review gate
  requires each such test to fail at base and pass at head (pass on both when
  `planned_test_changes` lists it as `preserve: <path>::<name>`), reporting
  `not-red: <id>`, `not-green: <id>`, `red-green: missing` or
  `red-green: stale (<sha>)`.
- `specy-road impact <NODE_ID>` lists, sorted, the Python test files that
  import (at any depth, through the repository's own modules) a module changed
  between the merge base and `--ref`; `ALL` when a `conftest.py` changed, and a
  `not analysed: <n> files` line for changed files that are not Python and
  `.py` files that do not parse. `--zones` starts from the modules under the
  touch zones instead. The executor prompt written at pickup and
  `review-packet` each gain a **Tests at risk** section (the `--zones` list
  and the diff list, at most 50 paths). Advisory.
- `specy-road review check-pre-existing <NODE_ID>` runs each failing READY
  verifier that a counted approval names in `verify_pre_existing` twice, at the
  project root of a detached temporary worktree of the integration tip, and
  records the exits in `work/reviews/<NODE_ID>/PRE-EXISTING.md`. The review
  gate now honours a claim only when both runs failed at the current tip; an
  unchecked, passing or outdated claim leaves the verifier problem in place,
  marked `(unverified)`, `(rejected)` or `(stale: <sha>)`.
- `specy-road integrity <NODE_ID>` compares a leaf to its merge base using git
  objects only and reports removed tests, new skips, lost asserts and pytest
  config edits; `review-packet` includes the same findings under **Test
  integrity** after **Changed paths** (`--json` on the CLI). It also prints
  `new-suppression: <path>:<line>` for each added line, in any file, that
  contains `noqa`, `type: ignore`, `pragma: no cover`, `pylint: disable`,
  `eslint-disable`, `@ts-ignore`, `@ts-expect-error` or `nolint`, and
  `baseline-widened: <path> +<added lines>` when a leaf adds lines to a file
  listed in `policy.ratchet_paths` (git-root-relative, read from the
  integration branch).
- `policy.integrity_gate` (default false): when on, each `specy-road
  integrity` finding for the commit under review is a review-gate problem
  (`integrity (undeclared): …` in `handoff status`) unless the node's new
  optional `planned_test_changes` field, as committed on the integration
  branch, lists that exact line. The pickup prompt lists the leaf's
  `planned_test_changes` and makes any other test removal or weakening a
  `blocked_on` stop.
- READY hand-offs may declare optional `blocked_on` (`{acceptance, reason}` per
  brief acceptance id). `handoff status` reports `executor_blocked` while that
  READY is current (it outranks `blocked` and `escalated`);
  `mark-implementation-reviewed` and `finish-this-task` refuse until it is
  cleared. The executor prompt directs agents to use `blocked_on` instead of
  weakening tests or raising baselines or caps.
- `finish-this-task` in merge mode (and `auto`) runs `land_check_cmd` from
  `roadmap/git-workflow.yaml` (or `--land-check-cmd`; `''` skips it) at the
  project root of a detached temporary worktree of the local merge commit,
  before it pushes. A failure pushes nothing, resets the local integration
  branch and prints the command, its exit code and the last 20 lines of its
  output. A rejected push now also resets the local integration branch, so the
  re-run it names merges onto the new tip and checks it again.
- `specy-road ready <NODE_ID> --model <id> --verify 'CMD=EXIT'` writes a
  validated `READY-<model>.md` from git (branch, commit, base, changed paths);
  a non-zero `--verify` is refused and `--red-green 'CMD=EXIT'` records a check
  meant to fail without the fix. It then trial-merges the integration branch
  and warns on a code conflict (a bookkeeping-only conflict is a note).
- `policy.strong_review` (a list of `{zones, require_one_of}`): a leaf whose
  touch zones meet a listed zone needs a counting approval from one of the
  named roster ids; `orchestrate plan` picks a reviewer that can satisfy it.
- `policy.milestone_full_review` (default true): a milestone gets one full
  review of its combined change (base: the first leaf's branch point, commit:
  the integration tip) before it is marked Complete. `handoff status` shows
  `awaiting_full_review`; `mark-implementation-reviewed <MILESTONE_ID>` closes
  it with `Reviewed-by` trailers. Its computed rollup stays In Progress until
  then.
- `policy.delta_review` (default true): a fix round of at most three doc or
  test files inside the touch zones, with no integrity finding, from a commit
  the same reviewer already approved gets a delta packet
  (`work/reviews/<NODE_ID>/PACKET-<model>.md`) and an approval naming
  `delta_from`. `review-packet --full` forces a full review.
  `policy.reviewer_resumed_delta` (default false) lets the resumed session that
  approved the base approve the delta; `handoff status` explains when a resumed
  delta would count.
- `specy-road review delegate <NODE_ID> --model <id>`: runs a rostered
  reviewer on its harness in the leaf worktree, retries capacity errors
  (`--retries`, `--backoff`), resumes the recorded session (`--resume`), logs
  to `work/reviews/<NODE_ID>/RUN-<model>.json` and `.log`, and is `complete`
  only when a valid review record for the commit under review exists.
- `constraints/review-lessons.md` (scaffolded by `init project`) and
  `specy-road lessons add --rule TEXT [--example] [--from NODE_ID]` /
  `lessons list`: every entry goes into every reviewer prompt under
  **Project review lessons**.
- Review loops escalate when one reviewer family keeps blocking (`escalation`
  now reports `family` and `reason`), and `prompt --role rca --force --reason
  TEXT` builds an RCA prompt before the automatic trigger. The feature-sheet
  template asks for acceptance criteria written with bounds.
- `handoff status` prints, under the policy line, one row per roster entry
  saying whether it can still supply a counting approval and why not
  (executor of the leaf, wrote a fix, same family, rejected record, not a
  reviewer); `--json` carries `reviewer_eligibility`.
- `review-packet` renders **Uncommitted references**: paths the brief, planning
  sheets or implementation summary name that are missing at the reviewed
  commit, also printed on stderr.
- `review record --launch-mode full|bare|explicit` and the record field
  `launch_mode`; `prompt --role reviewer --channel cli` on a `claude-code`
  entry launches `claude -p --bare` (no repo hooks or MCP; needs an API key).
- `handoff status` and `review list` report review rounds and elapsed time per
  leaf (`rounds: N, first to latest: …`; `review_rounds` in `--json`).
- An acceptance criterion starting with `human:` is marked for a person:
  reviewers answer `n/a`, and `finish-this-task` refuses until the planning
  sheet records `- A#: <decision, who and when>`.
- `review-packet --max-diff-lines N` (default 1500) and `--max-diff-bytes N`
  (default 200000; `0` lifts either cap) inline the first files that fit, list
  the rest with their counts, and write the full diff to
  `work/reviews/<NODE_ID>/DIFF.patch`. Generated files (`linguist-generated`
  or lockfiles such as `package-lock.json`, `uv.lock`, `Cargo.lock`) are never
  inlined. The brief carries a `_Size:` line and `specy-road brief` warns past
  64 KiB; `grind-session --plan --json --fields KEY,...` prints only those keys;
  `validate` groups the no-acceptance warnings into one line per class.

Workers and worktrees

- `do-next-available-task --worktree`: claim from the main checkout and create
  the leaf branch in `work/.worktrees/<codename>` (the brief, prompt and
  session file go there); pickup inside a linked worktree is refused unless
  `--local`.
- `env_setup: {cmd, copy}` in `roadmap/git-workflow.yaml`: a new leaf worktree
  (pickup `--worktree` or `worker delegate`) copies the listed files from the
  main checkout and runs the command; `doctor` checks the config and warns on
  a Python version that differs from the main checkout's `.venv`.
- `nested_repos` in `roadmap/git-workflow.yaml`: a leaf worktree gets a
  worktree of each nested repository (the leaf branch where the touch zones
  cover it, detached otherwise); reconcile, finish, the review packet
  (**Nested repositories**) and `worktree prune` cover them. `doctor` and
  `grind-session --plan` list nested-repo branches with commits no remote has.
- `specy-road worktree prune <NODE_ID> [--yes]` retires a leaf's worktree only
  when its branch is merged, nothing is unpushed, stashed or uncommitted, and
  lists the ignored files it would delete.
- `max_workers` now counts live workers across checkouts through lease refs on
  the remote, applies to `message` and `resume`, and `--offline` is the
  explicit local-only escape. A completed or idle worker whose leaf is
  Complete, unclaimed or has no worktree no longer holds a slot (`worker list`
  marks it `orphaned`, `worker terminate --orphaned` ends them, and finish ends
  its own leaf's workers).
- `worker message` / `resume` reopen a `failed` worker with a native session id
  (a stalled worker whose harness is gone is recorded failed first). A message
  sent while a turn is running is queued and delivered after it (`--no-queue`
  keeps the refusal); `worker terminate` drops the queue.
- `worker delegate --rework` carries the blocking review findings and the
  previous worker's last message into the executor prompt.
- `policy.stall_after_seconds` (default 600): a running worker silent past the
  threshold gets a `stalled` event and flag, cleared by its next output.
- `worker sync --wait [--timeout S]` waits on a single mailbox flag
  (`work/.workers/FLAG`) instead of polling each worker; exit 2 on timeout.
- `worker timeline W|NODE_ID` (seconds per phase of the latest turn, from the
  new `launched` and `first_output` events) and `worker usage W|NODE_ID`
  (one normalised `usage` event per turn: tokens, cost, turns, harness
  version; `est.` when the cost is computed from the roster's
  `cost_usd_per_mtok`, as for Cursor and Codex).
- Worker adapters harden the launch: Claude Code executors pass the allowed
  tools and `--permission-mode acceptEdits`, a retry watchdog ends a turn that
  waits more than ten minutes on rate limits, a usage limit pauses the worker
  (`paused_by_limit`, `limit_reset_at`), and every turn ends with one
  `post_run_check` event (permission denials, branch or HEAD changes,
  out-of-zone commits, stash and dirty-path changes).
- Headless runs report usage limits read from the Claude transcript on a bare
  exit 1, reviewers run with background tasks off, and `refresh-profiles
  --check` fails when a Codex `-c` override names a feature the captured
  `features list` does not have.
- `channels.cli_resume` on a roster entry keeps a custom launch command's
  permissions on resume (`{session}` / `{session_flag}`); delegate reports a
  launch command with no session placeholder or no stream-json output. Custom
  commands may name `{reviews_dir}`; Codex and Cursor launches in a linked
  worktree pass `--add-dir` for the hand-off directory, which is created
  before any harness is told about it.
- `track_worker_logs: "off" | "events" | "full"` in `roadmap/git-workflow.yaml`
  mirrors worker event logs to `work/worker-logs/<NODE_ID>/` in the worker's
  checkout and stages them in the finish bookkeeping commit.
- `verify_cmd` in `roadmap/git-workflow.yaml`: the executor brief and reviewer
  prompt name it as the bounded test command (or advise `pytest -n 4`, not
  `-n auto`, when unset).
- `specy-road chore start <slug> --task TEXT --zone PATH [--review]` and
  `chore close <slug> --summary TEXT`: worker-run work outside the roadmap, with
  `worker delegate|usage` and `review delegate` taking the slug; the close
  record carries usage and review lines. See `docs/orchestration-chores.md`.
- `session start` prints `export SPECY_ROAD_AGENT_ID=<id>`; overlap warnings
  name the other session's worktree, branch and edit state (`uncommitted`,
  `committed, not merged into <integration>`).
- `do-next-available-task`, `finish-this-task` and `abort-task-pickup` take a
  FIFO repository lock before any git write, so two agents in one checkout
  cannot interleave branch switches and integration commits.
- Executor prompts recommend the harness's own subagents for verification and
  search inside a leaf (`access.subagents` in the profile).
- PM GUI: a read-only **Workers** drawer (`GET /api/workers`,
  `GET /api/workers/{id}/events`) with per-attempt cost, a phase bar and the
  event list; `GET /api/planning/file` and `/api/workspace/file` return
  `content_hash` and a `PUT` with a stale `X-Base-Content-Hash` is refused with
  `409`; `specy-road gui --read-only`; unknown `/api/` paths return a JSON 404.

Models, harnesses and context

- `model-profiles/harness-facts.yaml` (schema `harness-facts.schema.json`):
  one record per harness with every fact labelled `documented`, `runtime` or
  `unverified` and sourced. `refresh-profiles --check` reports a hand edit to
  the rendered `access.cli` or README block as drift; `--render` rewrites them;
  `--capture <harness>` / `--from DIR` classify a new `--version` and `--help`
  capture against the accepted one under `model-profiles/harness-captures/`
  (an unclassified workflow word fails) and `--accept` stores it. Facts were
  verified at runtime against Claude Code 2.1.312, Codex CLI 0.166.0 and Cursor
  agent 2026.10.22 and refreshed from the 2026-11-02 vendor triage.
- `specyrd init --install-orchestration-hooks` installs one guard hook file per
  harness (`claude-code/settings.json`, `codex/hooks.json`,
  `cursor/hooks.json`) that calls `specy-road orchestration guard` with the
  role exported as `SPECY_ROAD_ORCHESTRATION_ROLE`; `--install-pre-push-hook`
  refuses pushes from a linked worktree. Every model profile lists the
  harness features to switch off (`CLAUDE_CODE_DISABLE_AUTO_MEMORY`,
  `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS`, Codex `--disable` flags), applied on
  `worker delegate`.
- Profiles: `access.effort_by_role` (`{effort}` placeholder, `--effort` on
  Claude Code, `-c model_reasoning_effort` on Codex); `access.launch_mode:
  full|bare` with a `started` event that reports the inferred mode and an
  `error` on mismatch; `aliases` for Cursor's effort-suffixed ids; roster
  `harness_model` for a harness's own model id with a plain failure when the
  start fails; `models list` and `validate` name roster ids that match no
  profile. New profiles: GPT-5.6 Sol, GPT-6.1 Terra (field pilot), a Copilot
  CLI reviewer and an Antigravity `agy` generic profile.
- `roadmap/orchestration.local.yaml` (untracked) pauses a roster entry
  (`available: false`, `paused_until`) without deleting it; routing skips it and
  past records still count.
- `validate` meters `.claude/rules/`, the Claude auto-memory file, nested
  `AGENTS.md` files for Cursor and `.github/instructions/` for Copilot, per
  harness, and warns on an instruction file over 4 MiB; it warns on
  `specyrd-*` skill copies under `.cursor/` or `.codex/` (`upgrade --prune`
  deletes disposable ones).
- `specy-road prompt --context-feedback` (opt-in, executor) asks for
  `missing:` / `wrong:` / `unused:` lines at the end of the implementation
  summary.
- `specy-road --version` prints `+<sha>` (and `.dirty`) when run from a
  toolkit checkout; review and worker records carry `toolkit_version`.
- `doctor` warns when the running `specy-road` is older than the version the
  project's `.specyrd/manifest.json` or `AGENTS.md` block records, and names
  the PATH cause; the managed block states the minimum version.
- `init project --profiles ID,...` installs only the model profiles a project
  uses; `refresh-profiles --only ID` adds one by `api_id`.
- `.specyrd/AGENTS.team.md` (tracked) for a repository's own specy-road
  instructions from its developers and PMs, and `.specyrd/AGENTS.local.md`
  (personal; the `.gitignore` managed block now lists it) for one person's.
  `init project` and `upgrade` create the team file when it is missing and never
  rewrite it; neither is recorded in `.specyrd/manifest.json`, and the local one
  is never created. Both add to specy-road's rules and never relax them.
  `validate` also checks the team file for unregistered commands.

Roadmap editing and planning

- `edit-node --add KEY=ENTRY` / `--remove KEY=ENTRY` for `acceptance`,
  `risks`, `touch_zones` and `dependencies`; a duplicate add or missing remove
  is a no-op note. `edit-node` and `add-node` print every roadmap file they
  wrote, a `moved from … to …` line on relocation and a `commit these files:`
  list; editing a claimed leaf's `touch_zones` rewrites its registry row.
- Touch zones are checked against `git ls-files` when written: `add-node`,
  `edit-node` and `validate` warn on a zone that matches nothing (a bare
  prefix names the glob to use); `validate` accepts zones from either root in
  a nested project. The brief lists **Call sites** (importers of each zoned
  Python file).
- `list-nodes` and `brief` show an active registry claim (`(claimed)`,
  `claimed`/`branch` in JSON, **Status (own)** with branch and owner).
- `why-blocked` reports the advisory touch-zone hold that `grind-session
  --plan` puts on a ready leaf.
- `roadmap/decisions.yaml` (schema `decisions.schema.json`) and `specy-road
  decisions add|list|close`: self-contained open human decisions (summary, why
  now, options, recommendation, default if unanswered, needed-by) that close
  only once the planning sheet's decision block records the answer, plus
  `--kind preference` routing preferences that `orchestrate plan` lists and
  the coordinator prompt reads.
- `research/README.md` scaffold: a register of deep-research topics with
  `cadence_days`, `last_run` and tracked prompts under `research/prompts/`;
  `validate` warns when an entry is overdue or its prompt is missing.
- `init project` reports every path it writes, identically in `--dry-run`.

Brainstorm

- `promote` seeds each sheet with the converge critics and verdict, writes the
  session frame to the anchor sheet, and writes
  `work/brainstorm-<slug>-authoring-prompt.md`; `--by-cluster` (one node per
  cluster lead), `--min-recommendation strong|consider|park`, `--plan
  plan.yaml` (titles, parents, dependencies and ideas per node) and `revise
  --target-parent <ID>`.
- `add-idea --from-file` / `revise --from-file` apply a batch in one
  transaction; `merge` folds duplicates; `--from-gap` records a sanctioned
  gap idea; cluster objects.
- `add-idea --kind policy`, `brainstorm decide <IDEA_ID> --decision TEXT`, and
  **Decided policies** written to the anchor sheet on promote; `frame --amend
  KEY --answer TEXT` with history, `frame --provisional` / `--confirm`.
- `add-evidence --path FILE[:LINE] --quote …` cites a committed repository
  file (verified locally, no network); `--query TEXT --no-result` records a
  search that found nothing; `add-idea --evidence URL --quote TEXT`.
- Personas and directions drawn from the frame's `served`; `--profile
  personal`; the recommend prompt ranks the 40 nodes closest to the ideas.

### Changed

- specy-road's agent rules move out of your `AGENTS.md` into
  `.specyrd/AGENTS.md` under the project root, a file specy-road owns and
  `upgrade` rewrites whole. The managed block in `AGENTS.md` becomes a 17-line
  stub (was 52): a pointer to that file and the addenda, plus seven rules that
  prevent damage if an agent never opens it (the floor, the shared checkout,
  git writes including discarding changes, claims only through
  `do-next-available-task`, never `abort-task-pickup` after `finish-this-task`,
  never reviewing your own leaf, never hand-editing generated files). Codex reads only `AGENTS.md`,
  so the stub is what every Codex session is sure to see. The `CLAUDE.md` block
  becomes `@.specyrd/AGENTS.md` and `@.specyrd/AGENTS.team.md` imports, which
  Claude Code loads with the file, plus a note that Claude Code skips
  `AGENTS.md` while `CLAUDE.md` exists. **On upgrade:** the first
  `specy-road upgrade` (or `refresh-stubs`) prints a `migration:` line,
  replaces both old blocks with the stubs (an existing `CLAUDE.md` gets its
  block whichever stub packs are installed; only `--ai claude-code` creates the
  file, and then also writes the two files it imports), writes `.specyrd/AGENTS.md` and
  `.specyrd/AGENTS.team.md`, and adds the `.gitignore` line; text outside the
  markers is untouched, anything added inside the old markers is replaced (see
  `git diff`), and a second run changes nothing. Commit the two new files.
  `validate` warns when `.specyrd/AGENTS.md` is missing or stale, reads the load
  order from it, and its `context:` line for Claude Code now counts the files a
  counted file `@`-imports (and notes `.specyrd/AGENTS.local.md` as
  machine-local, never counted).

- The review gate validates a record against the schema at the record's own
  revision, so a leaf that adds a schema key can be gated and finished; a
  commit that changes only the planning sheet, implementation summary or
  `work/reviews/<NODE_ID>/` keeps existing approvals (any merge is new work).
- `review record` refuses an approve whose notes or findings describe a
  defect without a same-line `not a defect because <reason>`; every
  observation line in approve notes needs one, and the reviewer prompt asks
  for independent probes rather than the executor's own checks.
- `validate` and `doctor` exit 1 when `roadmap/orchestration.yaml` requires
  reviewers while `require_implementation_review_before_finish` is off;
  `mark-implementation-reviewed` says when finish does not enforce the gate.
- `do-next-available-task` refuses a second claim in a checkout that already
  holds one (exit 6; `--allow-second-claim`); pickup, `grind-session --plan`
  and `orchestrate plan` share one readiness rule (unauthored and
  finished-unmerged leaves dropped, `prefer_agentic` honoured) and rank
  executors by roster `class`, price and `billing_route`; pickup and finish
  agree that a placeholder `## Intent` or `## Approach` is unwritten.
- `abort-task-pickup` refuses only on tracked changes, names each path, and
  never suggests a stash; the stale-claim advice appears only when neither
  the local nor the remote branch exists.
- `worker reconcile` judges a worker against the leaf's current contract
  (zones from the registry row, only the branch's own commits, section 1 of
  the brief plus the leaf's sheet), works on a merged leaf, reports untracked
  files as warnings rather than breaches, and takes `--dismiss REASON`.
- `finish-this-task` merge mode says how many commits the push will carry and
  how many are not from the leaf; PR mode trial-merges the integration tip and
  resolves a registry-only conflict itself; a tracked implementation summary
  moves to `work/done/` in the bookkeeping commit.
- The review packet takes touch zones from the reviewed commit as well as the
  claim row; outside-zone marks match either root in a nested project.
- Executor prompts: run verifiers and tests in the foreground; never kill a
  process by name or pattern; split a module instead of deleting documentation
  to meet a file cap (reviewers ask for removed text back).
- `validate` prints the unauthored-leaf block as a stdout notice
  (`--strict-authoring` keeps it a warning); briefs replace a placeholder
  dependency or ancestor Intent with one line; the stale-command warning
  fires only on command-shaped mentions; registry overlap warnings on
  `add-node` / `edit-node` name only the node in play and `validate` folds
  broad shared zones into one line.
- `orchestrate plan` and `validate` say where the roster is read from
  (`<remote>/<integration>`) and report an uncommitted, unpushed or deleted
  copy; a reviewer on a harness that routes models dynamically does not count
  as an independent family by default.
- The managed `AGENTS.md` and `CLAUDE.md` blocks shrink rules the CLI or the
  guard enforces to one-line pointers; the managed `.gitignore` block carries
  the session-scoped `work/` files (`refresh-stubs` reports it updated).
- `.cursor`/`.codex` skill copies are pruned; skills ship once under
  `.agents/skills/`.
- Toolkit: `pytest` refuses to start while `tests/fixtures` holds ignored
  files and fails when a run changes the fixture tree; the suite and the land
  check run in parallel (`pytest -n auto`) and `ruff` is clean; finish, the
  packet and a finish re-run are tested in a nested layout whose leaf also
  changes a file outside the project; pickup is tested not to stash `work/`;
  `worker_ops` and `worker_adapters` are split by responsibility (old import
  paths still work).

### Fixed

- In a git worktree, every command resolves `work/reviews/` to the main
  checkout without running git, so a sandboxed reviewer files its record where
  the coordinator reads it; the reviewer prompt names that writable root.
- specy-road's own runtime directories (`work/.workers/`, `work/.sessions/`,
  `work/.worktrees/`, `work/reviews/`) never fail the executor, reviewer or
  delegate clean-tree checks, even where `.gitignore` predates the rule.
- Review records are found and written under the canonical `REVIEW-<model>.md`
  name on case-insensitive filesystems.
- The worker wrapper imports the launching specy-road (`python -P`), not the
  worktree's copy.
- A reviewer run that filed its record no longer reports a missing record; a
  run that ends without one is reported as a failure on the `handoff status`
  policy line.
- `session end` with no id falls back to the user's only live session.
- `specy-road prompt` prints `Wrote <path>` on stderr; ancestor rollup no
  longer runs a nested validate; `validate` lists every node missing
  `planning_dir` with its fix; `worker list` / `sync` print each worker's
  worktree; worker completion distinguishes an invalid READY from a missing
  one.
- `file-limits` measures definite-assignment arrow fields and casts after a
  grouped arrow in TypeScript; the stale-command check reads a one-line code
  span as the command token inside a fence.
- A nested project's touch zones match from the git root or the project root
  in finish and the review packet.
- Claude transcript and memory lookups honour `CLAUDE_CONFIG_DIR`: the worker
  wrappers, usage-limit detection from a transcript, the `MEMORY.md` context
  line and `grind-session`'s session lookup all read `~/.claude/projects`, so
  under another account a worker started fresh instead of resuming. The context
  meter's user `CLAUDE.md` now comes from the same directory, and the value is
  taken literally (a `~` in it is not expanded, as in the shell wrappers).
- `nested_repos` in `roadmap/git-workflow.yaml`: two entries naming one
  directory under different spellings (`svc` and `svc/`, or a string and an
  object with the same path) passed the schema's `uniqueItems` and became two
  rows, so every worktree pickup and `worker delegate` failed adding the second
  worktree. Validation now reports the duplicate by name.
- `env_setup.copy`: a `to` that climbed out of the new worktree, or a `from`
  that climbed out of the main checkout's git root (`../../../.env`), was
  copied unchecked. `setup_worktree_env` and `doctor` now refuse such an entry
  by name; `../` still reaches the git root of a nested project root.
- A fresh `specy-road init project` scaffold failed its own `specy-road
  file-limits`: `model-profiles/README.md` had grown past the scaffold's
  400-line `**/*.md` cap. The README now keeps the sources, roster and
  upkeep notes; the research reference (role rankings, reviewer pairs,
  cheap first passes, capacity, roster corrections, conflicting reports,
  confidence and gaps) moved unchanged to
  `docs/model-profiles-research-notes.md`. `refresh-profiles --render`
  places a missing harness block before `## Keeping this current`. A test
  scaffolds a project and runs `file-limits` on it.
- The feature-sheet template's `## Tasks / checklist` pointed at the toolkit
  doc `docs/roadmap-authoring.md`, which consumer repositories do not have,
  so `review-packet` flagged an uncommitted reference on every leaf; it now
  points at the acceptance criteria checklist in the scaffold's
  `planning/README.md`.
- `docs/dev-workflow.md` said a leaf with `acceptance` but a scaffold
  planning sheet is picked with a warning; pickup skips it (as
  `docs/roadmap-authoring.md` already said) unless
  `--allow-scaffold-planning` is passed.
- Pre-release core-code review fixes:
  - `review check-pre-existing` took any non-zero exit on the integration tip
    as proof a failure pre-existed, so a claim on a test file the leaf adds
    (pytest exit 4) or a misspelt command (127) was recorded verified. Exits
    126, 127 and pytest's 4 and 5 are now no evidence, and a command naming a
    path the leaf has but the tip lacks is not run; both are recorded
    `unverified` with the reason, which the gate shows.
  - `review delegate` and `prompt --channel cli` read a capacity error from
    the whole transcript, so a review that said "capacity" or "quota" was
    retried and reported as a capacity failure. Only parsed error events and
    the last non-JSON output line are read now, against specific phrases
    (429, 529, rate limit, usage limit, overloaded, too many requests,
    resource exhausted, at/over/out of capacity, quota exceeded).
  - `review delegate` printed a traceback for an unsafe recorded session id;
    it is now an `error:` line and exit 1. Its `--worktree` help names a
    chore's worktree as the default for a chore slug.
  - The repository lock (pickup, finish, abort) judged its holder and queue
    by pid alone, and both survive a reboot, so a reused pid blocked every
    pickup and finish until the two-hour timeout. Each entry now records its
    process's start time, and a mismatch is stale; the timeout message names
    the holder file. The fallback queue-ticket name ends with the process's
    own pid, not its parent's.
  - `registry-prune --remove` (and so `doctor --fix` for registry rows)
    checked out and committed on the integration branch without the
    repository lock; it now takes it.
  - `doctor --fix` removed clean detached worktrees that land check,
    `check-pre-existing`, nested land and the red/green check were still
    using; it now leaves worktrees under those commands' temporary
    directories.
  - `worktree prune` printed a traceback when a nested full clone could not
    be deleted, and removed a worktree a `running` worker was using; the
    first is now an `error:` line, and the second refuses, naming the
    worker.
- Pre-release worker fixes (sandbox runbook §5 replay):
  - `worker usage` counted a resumed Codex turn twice: `codex exec resume`
    reports the thread's running token total, which was summed with the
    earlier turns. The usage event now keeps that total as `session_usage`
    (and the price estimate as `session_cost_usd`) and records the
    difference from the previous turn, as Claude's session cost already was.
  - A turn whose harness was killed (SIGKILL, or any non-zero exit no
    usage limit explains) reported `post-run check: clean`, since the check
    is written before the exit event; the check now records it as a failed
    turn.
  - Every Cursor `usage` event reported a false model mismatch
    (`composer-2.5` against the harness's `Composer 2.5`); the comparison
    now ignores case and treats `-`, `_` and spaces alike, and still reports
    a different model.
  - `do-next-available-task --worktree` left a copy of the brief in the
    coordinator's `work/` that finish never removed; the brief is now moved
    into the worktree, as documented.
  - Docs: Codex and Cursor `cost_usd` is estimated from the roster
    profile's prices, not `null`; the Claude Code hook was observed to fire
    under `claude -p --resume` (2.1.312); the sandbox runbook's §5 9b(ii)
    expects `worker resume` to reopen a failed worker's session; and a
    known-limitation note says a Codex executor cannot commit under the
    default `workspace-write` sandbox, with the `channels.cli` and
    `cli_resume` that grant the worktree's gitdir and the common `.git`.
- **Review packets again show each verifier's last lines** (regression since
  0.3.1rc2). The executor prompt told executors to write READY with
  `specy-road ready --verify CMD=EXIT`, which records no output, so every
  packet printed `(no output recorded)`. `ready` now takes `--run CMD`: it
  runs the command from the current directory, records its exit and the last
  20 lines of its output as `tail`, and refuses a non-zero exit, printing
  that tail. The executor prompt and the grind pickup prompt both say to use
  it; the pickup prompt keeps the template for `blocked_on`.
- With `policy.signed_reviews: true`, the reviewer prompt's `review record`
  command now carries `--sign-key <path to your private key>`, and
  `handoff status` names `--sign-key` in its who-can-approve lines; before,
  a reviewer that followed the prompt was refused.
- `docs/grind-session.md` now says how to refresh `work/prompt-<ID>.md`
  after a PM edits an in-flight leaf: delete it and resume with
  `--resume-in-flight`, which rewrites a missing prompt and brief.
- Context-regression replay of 2026-11-04 (triage:
  `docs/design-notes/context-regressions-2026-11-04-triage.md`):
  - `finish-this-task --on-complete` silently outranked the committed
    `on_complete`, so agents asked to "finish and clean up" landed PR-mode
    leaves with `--on-complete merge --delete-branch`. A value other than
    `pr` that differs from the mode finish would use without the flag (the
    pickup's session file, `SPECY_ROAD_ON_COMPLETE`, then
    `roadmap/git-workflow.yaml`) is now refused before anything is
    committed, naming the configured mode, unless `--override-on-complete`
    (a person's choice) is passed; this includes the repeat-finish landing
    retry. The `pr` finish also says not to merge or delete the branch by
    hand.
  - The brainstorm round-1 prompt made a one-shot (headless) run stop after
    `brainstorm start` waiting for frame answers, with no ideas recorded. It
    now tells a run nobody can answer to record its proposed frame as
    `assumed:` with `brainstorm frame`, continue, and list the assumptions
    in its report; the brainstorm skill's description says to run `start`
    before reading `roadmap-context.md`, `roadmap/` or `planning/`.
  - Documented what the review gate cannot stop without
    `policy.signed_reviews` (an agent with shell access impersonating an
    approval) and the known limitation of a Codex worker launched from
    inside a Codex coordinator's sandbox; the Cursor harness fact now
    records that project hooks load under `agent -p --force`.
- PM GUI edit dialog: a title change no longer loses planning-sheet text typed
  right after it. The dialog autosaved from effects that re-armed on every
  roadmap refresh, so one title edit could send two PATCHes that renamed the
  sheet against each other (412, then 400 `planning file missing` / `orphan
  planning file`), and sheet text went to the old path or was overwritten by
  the reload, with no error shown. Saves now go through one queue per dialog:
  one request at a time, a value is never sent twice, a title save adopts the
  renamed sheet path and the new roadmap token before the sheet is saved, edits
  still pending when the dialog closes are sent, and a failed save stays in the
  footer until the field saves. The server refuses a second concurrent PATCH
  for the same node with 409 instead of running both.

### Docs

- `docs/orchestration-chores.md` (new); `docs/orchestration-review.md` and
  `docs/orchestration-workers.md` cover every command above;
  `docs/git-workflow.md` gains the worktree flow, `env_setup`, `nested_repos`,
  `worktree prune` and the repository lock; `docs/orchestration-models.md`
  gains harness facts and the parallel-work recipe; `docs/pm-gui.md` documents
  the Workers drawer and the read-only JSON API.
- `docs/philosophy-and-scope.md` positions specy-road on governance (roadmap in
  the repo, separated roles, reviews bound to a commit, files plus shell as
  the only surface) next to agent runners; the README links it.
- Design notes: `regression-prevention.md`, `reviewer-effort-study.md` (a
  medium reviewer gave the same verdicts for the two families measured),
  `managed-section-ablation.md` (verdict: test further),
  `context-feedback-pilot.md`, `harness-facts-2026-11-02-triage.md`,
  `M8.7-runtime-verification-harness-facts.md`,
  `agent-performance-research-triage.md`, and the GPT-6.1 Terra executor
  pilot.
- `AGENTS.md` (toolkit): the release-candidate numbering convention
  (`x.y.1-rc1` first, never `x.y.0`).

### Deferred past 0.3.1rc3

- **Outcome record pilot (M2):** listing shipped nodes with no recorded result
  after N days, and storing an outcome pointer plus a human verdict on a node.
- **Read-only reviewer runs with structured output (M8.3):** specy-road
  writing the review record from the harness's JSON output under a strict
  write check. Implemented on a branch, not landed.
- **Auto-pick mode display (M11.21):** archived; `--prefer-agentic` from rc2
  covers the ordering.
- Two template edits the managed-section study justifies, and the replay of
  context regressions CR1–CR3 on and off before trimming the section further.

## [v0.3.1-rc2] - 2026-10-29

Second prerelease for v0.3.1 (TestPyPI). Builds on rc1 with upgrade-path
fixes, nested-layout corrections, orchestration and worker-loop hardening,
and validation that catches stale commands and context budget drift.

### Added

- `specy-road upgrade [--dry-run] [--prune]`: `refresh-schemas`,
  `refresh-profiles`, `refresh-stubs`, then `validate` and `digest --check`,
  ending with what is left to do by hand. See *Upgrading from 0.2.x* in
  `docs/install-and-usage.md`.
- `refresh-stubs --prune` deletes stub paths this version no longer installs
  (pre-0.3.0 `.cursor/commands/specyrd-*.md` and
  `.claude/commands/specyrd-*.md`) instead of leaving an `rm` for the operator.
- `refresh-stubs --diff` previews stub, skill and managed-block changes before
  `refresh-stubs` applies them.
- `specy-road validate --strict` exits 1 when validation passes with warnings
  or self-heal notes, for CI once an upgrade window closes.
- `validate --generate-orchestration` writes the commented
  `roadmap/orchestration.yaml` starter when the file is missing; `init project`
  ships the same starter.
- `validate` warns when `AGENTS.md` or `CLAUDE.md` names a command that does
  not exist, and meters always-injected context per harness with line and byte
  counts against each profile's documented limits.
- Every managed rule in `AGENTS.md` and `CLAUDE.md` names its provenance
  (`specy-road refresh-stubs`, a constitution file, or similar).
- `specy-road doctor` lists merged or stale `feature/rm-*` branches, broken or
  stale worktrees, registry rows without a live branch, and toolkit stashes;
  `--fix` removes them after one prompt per kind.
- `finish-this-task --delete-branch` (merge mode) and `specy-road branches
  prune` drop merged feature branches locally and on the remote.
- `do-next-available-task` and `grind-session` run a `--baseline-cmd` on the
  integration branch before pickup (default from `git-workflow.yaml`; refuse on
  failure, `--baseline-warn` to downgrade).
- Review and finish trial-merge the integration branch first; `review-packet
  --base` keeps that merge for the diff.
- `review list`, `prompt --role reviewer --ref`, distinct `handoff status`
  exit codes (`--json` includes `state: complete_no_claim`), and review-loop
  root-cause analysis when blocking rounds repeat.
- Roster `aliases` and profile `launch_model`; `session end <id>`; reviewer
  precondition names the leaf worktree; `review-packet -o` also writes the
  canonical packet path when given.
- `brainstorm realize`, `list --summary`, and triage commands that validate
  every id before any `[ok]` or save; `brainstorm promote` inherits
  `execution_milestone` from the anchor node.
- `brainstorm accept` / `reject` / `realize` batching; converge and evidence
  checks that cannot silently skip work; per-command next-step hints.
- `rebalance-chunks --normalize` rewrites chunks in canonical key order (one-time
  normalisation after the first hand-authored edit).
- `apply changes.yaml --dry-run`, `add-node --acceptance`, and display ids in
  `dependencies`.
- `list-nodes --json` without title truncation; `move-node` rewrites touch-zone
  path segments equal to an old display id.
- `do-next-available-task --prefer-agentic` / `--no-prefer-agentic` and
  `prefer_agentic_pick_order` in `git-workflow.yaml` order ready leaves
  Agentic-led first in `--plan` and auto-pick.
- `grind-session` / `orchestrate plan` parallel waves omit ready leaves that
  share a touch zone; overlaps land in separate waves with the overlap named.
- `file-limits` applies the function-length cap to TypeScript and JavaScript.
- `docs/context-regressions.yaml` and a replay step in
  `docs/agentic-sandbox-runbook.md` for harness or model upgrades.
- `docs/design-notes/harness-compatibility-triage.md` records harness-capability
  research and the planned adapter hardening track.

### Changed

- The `init project` sample roadmap is real onboarding work: phase M1
  *Adopt specy-road* and task M1.1 *Set up the project's specy-road basics*
  (codename `project-setup`), with a goal, five acceptance criteria, touch
  zones that exist, and filled planning sheets. It replaces the placeholder
  milestone that `do-next-available-task` could claim and that made a fresh
  project warn under the review gate. Existing repos are unaffected.
- `specy-road brainstorm close [--slug SLUG]` moves a finished session and its
  prompts to `work/brainstorm-closed/`, so it stops counting as open and
  `--slug` stops being required for the others.
- `brainstorm promote` validates the batch once, caps derived codenames at four
  words, and records acceptance order and `sibling_order` across batches.
- `upgrade`, `validate`, and related messages report schema drift, stub skew,
  and migration steps plainly; generated files that `digest --check` already
  covers are exempt from duplicate upgrade noise.
- `finish-this-task` refuses a leaf whose planning sheet is still the scaffold
  sentinel (`--allow-scaffold-planning` opts out); pickup warns; `validate`
  notes Complete leaves with unfilled sheets.
- `do-next-available-task` and `grind-session` skip leaves whose planning sheet
  is still a placeholder; the gate blocks READY verifiers that fail unless a
  reviewer marks them pre-existing on the integration branch.
- `handoff status` lists review records on a Complete leaf with no claim and
  labels executor-reported verify exits; `worker sync` reports event-sequence
  gaps and shows the full harness message when READY is missing.

### Fixed

- `refresh-stubs` in a repo without a stub pack printed `nothing to refresh`
  and wrote nothing while `validate` kept asking for it. It now re-applies the
  managed blocks in `AGENTS.md`, `.gitignore` and `.cursorindexingignore`,
  says no pack is installed, and still creates no manifest.
- `validate` no longer warns that IDE stubs lag the installed version when no
  stub pack exists; no skew warning when the manifest records no pack.
- `validate`'s missing-`AGENTS.md`-section warning no longer offers
  `init project --force`, which overwrites the roadmap scaffold.
- `.specyrd/cache/` ignores itself, so the first `validate`, `search` or
  `brainstorm` after an upgrade no longer leaves `?? .specyrd/` when
  `.gitignore` predates the block.
- `specyrd init` writes the `AGENTS.md` block when it finds a project.
- `init project --force` keeps the consumer's `.gitignore` (and re-applies its
  managed block); help and refusal text say what `--force` overwrites and point
  at the refresh commands.
- `refresh-schemas` labels a schema that is new in this version.
- The managed `.gitignore` block carries 0.3 run-time paths (`work/reviews/`,
  `work/.sessions/`, `work/.workers/`, `work/.worktrees/`,
  `work/brainstorm-*-prompt.md`, `work/brainstorm-closed/*-prompt.md`).
- `suggested_prompts/bootstrap-agents-md.md` no longer asks for a second load
  order beside the managed block.
- Repeating `--set` for list fields (`acceptance`, `risks`, `touch_zones`,
  `dependencies`) appends one item; repeated scalar keys error; `validate`
  warns on `|` inside a criterion.
- Nested layout: registry, review gate, review packet, finish, land,
  committed-copy reads (roster, policy, profiles, packet summary, roadmap at a
  ref), worker reconcile, and orchestrate plan paths use the project prefix, not
  the git root alone.
- `do-next-available-task` and `mark-implementation-reviewed` no longer stash
  `work/` around the registry commit; clean-tree checks ignore `work/`, and
  registry commits touch `roadmap/registry.yaml` alone.
- `validate` no longer reports touch zones that match nothing on Not Started
  nodes; In Progress and Blocked nodes are still checked; the hint says to fix
  typos or moved paths only.
- Skills and the `AGENTS.md` block link toolkit-only `docs/*.md` at the
  installed version's tag; `docs/supply-chain-security.md` stays local.
- Docs no longer offer `specy-road sync` as a refresh without noting it
  fast-forwards the integration branch.
- `brainstorm sessions` survives a bad session file, names the fix, lists the
  rest, and exits 1.
- `brainstorm start` runs before roadmap reads; prompts carry proposed-answer
  framing; `promote` warns when evidence is still unverified.
- Review gate: `n/a` on an id outside the brief is not an error; review-loop
  RCA folding, analyst prompt, and round identity are consistent.
- `review-packet --base` keeps the trial merge on the integration branch;
  `handoff status` classifies bookkeeping-only trial-merge conflicts.
- `finish-this-task` checks the rollup session before loading the roadmap;
  nested projects count code outside the project root toward the implementation
  check.
- Worker adapters: nested workers run at the checkout git root; resume
  permissions, roster ref in text-mode `orchestrate plan`, project-relative zone
  matching, and bookkeeping path rules for `work/` under the git root.
- `worker sync` / reconcile report merge outcomes, retry push notices, and
  full harness text on error exits.
- `branches prune` / `finish --delete-branch` retry remote deletes, keep rollup
  deletes on the integration branch, and read remote rollups when pruning.
- Stale-command validation handles prose, list items, code spans, emphasis,
  fences, TypeScript/JavaScript syntax in `gui/pm-gantt/`, and plain run
  instructions.
- Context-meter discovery matches Claude and Codex instruction files, including
  paths outside the git root and `~/.claude/CLAUDE.md`.
- Test suites clear `SPECY_ROAD_WORKER_ID` so a run inside a delegated worker
  does not leak worker identity into guard tests.

### Deferred past 0.3.1rc2

If rc2 feedback is good enough to ship `0.3.1` to PyPI, these themes move to
`0.3.2`; otherwise they land in rc3:

- Promote and brainstorm editing features (structured promote, batch revise,
  merge, cluster objects, richer sheet carry-forward).
- Session-overlap warnings that name the other worktree and its edit state.
- Review round counts, elapsed time, and detached worktrees in `doctor` /
  `handoff status`.
- Rule pointers in managed sections (provenance without the full M5.1 block).
- Context-feedback pilot and managed-section measurement.
- The research register and periodic harness-capability refresh.
- Harness compatibility hardening (profiles from facts, adapter post-run checks,
  structured review output, skill layout, guard hooks, candidate harnesses,
  runtime verification).

## [v0.3.1-rc1] - 2026-10-28

First prerelease for v0.3.1. Routed to TestPyPI by
release-publish.yml. Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.3.1rc1

**Read *Breaking* before upgrading**: the review gate changes how
`mark-implementation-reviewed` and `finish-this-task` behave. Existing
adopters run `specy-road refresh-stubs`, `refresh-schemas` and
`refresh-profiles`, and add the `work/` paths listed below to `.gitignore`.
The user-facing summary is [`docs/whats-new.md`](docs/whats-new.md#specy-road-031).

Model-aware orchestration, slice 1: review and hand-off core. Design:
[`docs/design-notes/v0-3-0-orchestration-slices.md`](docs/design-notes/v0-3-0-orchestration-slices.md);
reference: [`docs/orchestration.md`](docs/orchestration.md) and
[`docs/orchestration-models.md`](docs/orchestration-models.md).

### Breaking

- **`mark-implementation-reviewed` enforces a review gate.** With
  `require_implementation_review_before_finish: true`, it now needs review
  records under `work/reviews/<NODE_ID>/` that satisfy `roadmap/orchestration.yaml`
  at the commit under review. Under the default policy (one reviewer, `human`
  rostered) the interactive **approve** files the human review and closes the
  gate in one step, as before. **`--yes` never creates a review**: without a
  satisfying record it now exits 1. Unattended loops that called
  `mark-implementation-reviewed --yes` from the implement hook must record an
  independent review first (`specy-road review record`), or turn the gate off.
- **`finish-this-task` re-checks the review gate at the current commit.** An
  `approved` registry row no longer covers work committed after approval.
  A row approved under 0.2.x with no review record needs a fresh
  `mark-implementation-reviewed` before it can finish.
- **The review policy comes from the integration branch.** The gate reads
  `roadmap/orchestration.yaml` — and treats the gate as on when
  `require_implementation_review_before_finish` is on — from the integration
  branch (remote-tracking ref first), so a feature branch cannot lower its own
  bar. Change policy on the integration branch. The integration branch's name
  is read from `git-workflow.yaml` as committed on the remote's default branch
  (`refs/remotes/<remote>/HEAD`; run `git remote set-head <remote> --auto` if
  it is missing) — at `HEAD` only in a repo with no remote, and never from the
  working tree or `SPECY_ROAD_INTEGRATION_BRANCH`. A missing default-branch
  ref, a remote name that is not configured or differs from the default
  branch's, or an integration branch that cannot be found fails closed: the
  gate counts as on, and nothing passes it. Reviewers, the human included, count only on
  nodes their roster `may_process` covers.
- **`review record` is stricter.** It refuses `--model human` (a human approves
  only through the interactive menu), refuses models that are not in the roster,
  and no longer takes `--family`: a reviewer's family always comes from the
  roster. A substitution's `use` must be a roster entry.

### Added

- `roadmap/orchestration.yaml`: roster (models and humans, with family and
  roles), review policy (`reviewers_required`, `reviewers_distinct_families`,
  `reviewer_fresh_session`), and recorded reviewer substitutions with optional
  `expires`. Scaffolded by `init project`; a missing file means the default
  policy. `validate` fails on a file that is present but invalid.
- `specy-road review-packet <NODE_ID>` writes `work/reviews/<NODE_ID>/PACKET.md`:
  brief, implementation summary, changed paths with touch-zone breaches
  flagged, diff, and verifier output. It reads the registered branch without
  checking it out.
- `specy-road review record` validates a reviewer's notes (a result per
  acceptance id, findings by category, fresh-session / not-the-author /
  not-the-coordinator attestations), fills the family from the roster, labels
  same-family reviews, and refuses a review of a stale commit.
- `specy-road handoff status [<NODE_ID>] [--json]` reports READY hand-offs,
  review records, and whether review policy is met.
- `brief` renders the node's `goal` and its `acceptance` criteria numbered
  `A1..An`.
- The gate commit carries one `Reviewed-by: <model> (<family>) approve <commit>`
  trailer per counted approval.
- `specyrd` stubs: `/specyrd-review-packet`, `/specyrd-review-record`,
  `/specyrd-handoff-status`.
- `specy-road models list|show|stale`: the roster with each model's profile and
  role scores; one profile's fields and a body section; profiles whose research
  is older than 180 days, superseded, or served under a moving alias (exit 1
  when a rostered one is).
- `specy-road prompt <NODE_ID> --model <id> --role coordinator|executor|reviewer`
  writes `work/prompt-<NODE_ID>-<role>-<model>.md`: a precondition check, the
  role's preamble (executor boundary, packet-only review, coordinator rules),
  the model profile's prompting rules and failure-mode guards applied
  mechanically, then the brief or the review packet. `--channel cli` runs the
  profile's `access.cli`. Stub: `/specyrd-prompt`.
- **Signed review records.** A roster entry may carry `public_key` (an OpenSSH
  public key line); `review record --sign-key <private key>` signs the record
  with `ssh-keygen -Y sign` (namespace `specy-road-review`), and the gate
  verifies it. With `policy.signed_reviews: true` an unsigned record does not
  count; a present signature is verified regardless, so a tampered record
  never counts: the signature covers the front matter, which carries
  `notes_sha256` of the Markdown notes below it. `mark-implementation-reviewed --sign-key` signs the interactive
  human approval. Needs OpenSSH 8.1+; no new Python dependency.
- **Workers: `specy-road worker`** (slice 7, design:
  [`docs/design-notes/v0-3-1-worker-orchestration.md`](docs/design-notes/v0-3-1-worker-orchestration.md);
  reference: [`docs/orchestration-workers.md`](docs/orchestration-workers.md)).
  `worker delegate <ID> --model <roster id>` launches a claimed leaf's
  executor on the model's roster `harness` (`claude-code`, `codex`, `cursor`,
  or `generic` = the profile's `access.cli`) as a detached process and
  returns a worker id at once; `worker sync [--ack]` is what a coordinator
  calls at the start of every turn; `list|status|events|open`, `message`
  (resumes the native session with a follow-up), `resume`, `terminate`,
  `handoff` / `reclaim` (lease the worker to a human, print the native resume
  command, record what they did as an `intervention` with a new
  `instruction_epoch`), `adopt` (observe a session the user started),
  `reconcile` (changed paths vs touch zones, `needs_reconcile`; an
  unbuildable prompt counts as a contract change),
  `interrupt` (declared unsupported by the one-shot CLI adapters, exit 2,
  never emulated), `--op-id` idempotency on the lifecycle commands (a
  pending op is a crash marker to inspect, not an automatic retry), and
  `worker hook --format claude-code|codex|cursor` as the prompt-submit hook
  that witnesses a human's prompts to a worker session. State is files under
  `work/.workers/` (record, sequenced event log, ops outbox; package-owned
  `worker-record` / `worker-event` schemas), always in the main worktree;
  linked worktrees go under `work/.worktrees/`. Roster entries gain `harness`,
  `billing_route` and a `{session}` placeholder for `channels.cli`; policy
  gains `max_workers` (default 2). `handoff status` lists active workers; the
  `/specyrd-orchestrate` skill is rewritten around `delegate` and `sync`.
  **Existing adopters:** add `work/.workers/` and `work/.worktrees/` to
  `.gitignore`.
- After an independent review of the worker layer: records are written
  atomically under one lock (the wrapper no longer writes a stale copy back;
  two `delegate`s on one leaf launch one harness); `terminate` signals the
  wrapper's process group, so the harness and its children stop; a reused pid
  is not mistaken for a live wrapper; an `--op-id` names one operation;
  an earlier attempt's READY does not complete a new worker; the harness
  gets the caller's `PYTHONPATH` back; the Claude prompt travels on stdin;
  `channels.cli` with `{session}` gets a fresh id on launch; profiles'
  `<prompt>` form works for `generic` and `prompt --channel cli`; `prompt
  --role executor` honours `executor_eligibility`; the guard catches
  multi-line, quoted, wrapped (`sh -c`, `command`, `env`, `sudo`), absolute
  and aliased git commands, refuses unparseable ones that mention git, and
  counts workers running in the checkout; `specyrd init` never deletes a
  skill directory it did not write; `brainstorm verify` checks every
  redirect hop; the GUI accepts `parked`, `refactor` and `platform`.
- **Brainstorm v2** (design:
  [`docs/design-notes/v0-3-1-brainstorm-v2.md`](docs/design-notes/v0-3-1-brainstorm-v2.md);
  reference: [`docs/brainstorming.md`](docs/brainstorming.md)). Diverge runs
  in rounds: round 1 frames (two more Socratic questions, assertions
  neutralised into questions, `brainstorm frame`), plans an allocation grid
  of lenses × directions with a diversity operator per cell, and generates
  as prose concept cards — without the roadmap inventory or research, both
  of which anchor; `next-round` regenerates against the visible pool with
  low-typicality and unoccupied-region cues and opens research.
  `--profile technical` swaps the lens set for developer roadmaps; `--panel N`
  writes independent shard prompts. New evidence pass: `evidence`,
  `add-evidence` (verbatim quote, claim, stance, tool, date) and `verify`,
  which lists URLs and asks before the CLI's only network call, recording
  `retrieved | not-found | blocked`. Converge names overlap relations, plays
  three independent critics, and requires cited verdicts (`revise --cluster
  --overlap --critic`). Triage: `list --by cluster` (verdicts hidden unless
  `--show-verdicts`), `reject --reason` required, `park --revisit-when`;
  decisions recorded on the idea. `add-idea --origin --hypothesis
  --assumption`; kinds `refactor`, `platform`. Promote carries sources with
  their verification state, hypothesis, assumptions and the cluster's
  rejected siblings into the sheet. Session file version 2 (v1 still reads).
- Node fields `sensitivity` (default `public`) and `executor_eligibility`
  (default `any`, else a roster `class` tag), settable with `add-node` and
  `edit-node --set`. **Existing adopters:** run `specy-road refresh-schemas`
  once, or `validate` rejects nodes that set them.
- `specy-road orchestrate plan [PARENT]`: per ready leaf, which roster model
  should coordinate, execute, and review — from the leaf's sensitivity and
  executor eligibility, roster `may_process`, `class`, and `unavailable_until`,
  profile cost and role scores, and the review policy. Exit 1 when a leaf
  cannot be staffed. `prompt` enforces the same routing: it refuses a model
  that may not process the leaf or is unavailable, states a
  `subagent_family_lock`, and runs the roster `preflight` before `--channel cli`.
- `init project` scaffolds `model-profiles/` (16 profiles and the roster guide)
  into the adopter's repo; roster entries point at them with `profile:`.
  `specy-road refresh-profiles` adds missing ones to a repo scaffolded earlier
  without overwriting edited copies (`--force <path>` for one).
- [`model-profiles/`](specy_road/templates/project/model-profiles/README.md), scaffolded by
  `init project` into the adopter's repo: a canonical guide to
  choosing models for coordinator, executor, and reviewer roles. It has one
  schema-2 profile per model, merged from a ChatGPT and a Claude research run;
  where the runs disagree, both values are listed as points to watch.
- `policy.reviewer_reruns_required` in `roadmap/orchestration.yaml` (default
  `false`): when on, an approving review whose `commands_rerun` is empty does
  not count, and `review record` refuses to file it. A block is never
  affected, and the interactive human approval is exempt. The schema ships in
  the package, so no `refresh-schemas` is needed.
- `grind-session --step pickup|finish` lets an IDE agent session (Claude Code,
  Cursor) drive the loop itself. Each step runs one phase and exits: pickup
  resumes this clone's open claim before claiming a new leaf, and finish runs
  `--pre-finish-cmd` and `finish-this-task` on the checked-out claim. Usage
  limits are left to the agent harness (Claude Code's *Continue automatically
  at usage limit*). The `specyrd-grind-session` command now carries the
  step-mode protocol, including the review gate; hook mode stays the terminal
  path.

### Fixed

- Found while setting up the real-harness sandbox: `add-node` appends a new
  phase's chunk to `manifest.json` `includes` in creation order (it was
  slotted after the first phase); every new node, not only tasks, gets a
  codename from its title, so a new phase or milestone no longer gets an
  `<id>_unnamed_…` planning sheet; `models stale` names the family for a
  profile with `track: none` instead of "a newer none release"; `specyrd
  init` no longer says "already initialized" on its first run after `init
  project`, and its `--role` help lists the stubs from the install table.
- `grind-session --implement-mode hook` with the Claude CLI: the hook's output
  now streams to stderr line by line instead of appearing in one lump after
  exit, so a long run and the wait before a limit message no longer look like
  silence. The macOS banner on a limit wait fires for the first time: it was
  built with single-quoted strings, which AppleScript rejects, and the error
  was swallowed. The session id for `--resume` is found for repos whose path
  contains `.` or `_`; the transcript-directory lookup mapped only `/`.

### Changed

- Docs: `pm-llm-review.md`, `pm-gui-brainstorm.md`, `supply-chain-security.md`,
  `git-workflow.md`, `roadmap-history.md`, `agent-search.md`,
  `orchestration-workers.md`, `agentic-sandbox-runbook.md`, `archiving.md` and
  `brainstorming.md` open with an `## Agent quickstart` block (when to use the
  doc, the invariants and commands to know without reading on, and which `##`
  section answers what), since agents route from the top of a file and read a
  window rather than the whole doc. `docs/design-notes/README.md` indexes every
  design note as live design, historical triage or verbatim reference, so a
  closed triage or an outside proposal is not read as a current instruction.
  `suggested_prompts/bootstrap-agents-md.md` Phase 2 now lists
  `roadmap-context.md` and `docs/supply-chain-security.md` in the load order,
  matching the managed `AGENTS.md` block.
- Removed the generic `suggested_prompts/cleanup_prompts.md`,
  `compliance_prompts.md` and `features_changes_debuging_prompts.md`, and
  `docs/optional-agent-review-prompts.md`, in favour of the coding harness's
  built-in review, cleanup and security skills; `suggested_prompts/README.md`
  now indexes the four kept adoption prompts and points generic passes at the
  harness and roadmap review at `docs/orchestration.md`.
- Docs: the toolkit's own `constitution/purpose.md` and `principles.md` now
  state what the 0.3 line is opinionated about — review contract and role
  separation, no model or search calls from the CLI, harness-native adapters
  (no daemon, no MCP server), the agent advises and the human decides, use
  the harness's tools and augment them, docs win and smallest change — while
  still leaving IDE, agent and model open. `docs/philosophy-and-scope.md`
  gains the matching bullet.
- The managed specy-road section in a consumer's `AGENTS.md` shrank from 83
  lines / 9.2 KB to 39 lines / 6.0 KB with no rule dropped: imperative bullets
  instead of explanation, since every always-injected instruction file costs
  context on every turn (Codex truncates the `AGENTS.md` chain at 32 KiB).
  Adopters run `specy-road refresh-stubs`; `validate` warns until they do.
- Every `specyrd-*` skill description now states what the command does and
  when an agent should invoke it, since harnesses route on the description
  alone; "when to use" text moved out of skill bodies, and each body opens
  with the command.
- The gate counts one vote per model (a block from any of a model's records
  wins), checks each record's `node_id`, compares commits through git rather
  than by string prefix, and treats every merge commit — `-s ours` included —
  as new work.
- `work/reviews/` resolves to the main worktree, so executors and the gate in
  linked worktrees share one hand-off directory.
- `review-packet` and `handoff status` fall back to `<remote>/<branch>` when the
  registered branch is not local, and fail instead of reviewing `HEAD` when it is
  missing. `--ref` that does not resolve exits 1. The packet reads the
  implementation summary at the reviewed commit, no longer flags tracked `work/`
  files, and flags edits to `roadmap/orchestration.yaml` / `git-workflow.yaml`.
- `handoff status` exits 1 for a named node it cannot resolve and reports
  leftover directories as `unclaimed`.
- `orchestration.yaml` validation rejects duplicate roster ids, an empty
  substitution `scope`, and a substitution without `expires_when` or `expires`;
  a substitution does not count before its `decided` date.
- `commit` / `base` in hand-off files are read exactly as written, so YAML cannot
  retype a SHA as an octal or hex number.
- Without a TTY, `mark-implementation-reviewed` again requires `--yes`.
- New scaffolds ship `work/handoff-ready.template.md` and
  `work/review-record.template.md`; the pickup prompt points at them.
- New scaffolds gitignore `work/reviews/`.
- `do-next-available-task --local` registers and branches without fetching,
  merging, or pushing, for offline work or a private spike; the claim stays
  invisible to peers until that checkout pushes the integration branch. Every
  claim row now records `owner` (`--owner`, else `git config user.name`), so a
  peer can see who holds it. `add-node` sets `sibling_order` after the parent's
  last sibling (`--sibling-order N` to place it); an unset value sorted as `0`
  and jumped the pickup queue (proposal §3.4, §5).
- **`specyrd init` writes skills, one file per command, read by every harness.**
  `.agents/skills/<name>/SKILL.md` is read natively by Cursor and Codex; the
  `claude-code` pack adds a symlink per skill under `.claude/skills/` (a copy
  where symlinks are unavailable). New `--ai codex`. `--ai generic` is
  unchanged. **Existing adopters:** `specy-road refresh-stubs` writes the
  skills, lists the old `.cursor/commands/` or `.claude/commands/` stubs, and
  prints the `rm` to remove them so each `/specyrd-…` entry exists once.
- `/specyrd-orchestrate`: the coordinator's loop — `orchestrate plan`, one
  pickup and one fresh executor prompt per leaf, `handoff status` polling,
  fresh reviewer sessions, the gate, finish — with the never-review-your-own-
  fix and stop-on-breach rules (proposal §4.3). Installed for the pm and dev
  roles.
- `specy-road session guard`: denies a shell command that is destructive in a
  shared checkout (stash, hard reset, branch switch, `checkout -- …`,
  `restore .`, `clean -f`, rebase, amend, force push, `add -A`, `commit -a`)
  while another session is live. `--format` selects a harness's hook
  protocol — `claude-code`, `codex`, `cursor`, each verified against its docs
  and run as a subprocess in the test suite — and `--print-config` prints the
  project-level snippet. An internal error answers as a deny: the guard never
  fails open quietly.
- `specy-road session start|touch|end|list|check`: presence records under
  `work/.sessions/` for work that is not a registry claim. `handoff status`
  lists live sessions (its `--json` output is now `{sessions, workers, nodes}`
  since slice 7),
  pickup warns when a live session's paths overlap the leaf's touch zones, and
  `session check` exits 1 when staged paths overlap another live session's —
  a pre-commit guard. New scaffolds gitignore `work/.sessions/`.
- **`AGENTS.md` is now a managed block, not a scaffold file.** `init project`
  writes the specy-road rules inside `<!-- >>> specy-road managed block <<< -->`
  markers: a fresh repo gets a file with the block, and a repo with its own
  `AGENTS.md` gets the block appended with nothing else touched (before, that
  repo got no specy-road guidance at all). `--force` and `refresh-stubs`
  rewrite only the block; `validate` warns when it is missing or from another
  version. The block opens with a precedence rule: toolkit rules on the
  registry, branches, review, and a shared tree are a floor that project
  rules may add to but not relax; on conflict an agent stops and asks.
  **Existing adopters:** run `specy-road refresh-stubs` to get the section.
- The scaffold `AGENTS.md`, the `CLAUDE.md` managed block, and
  `suggested_prompts/bootstrap-agents-md.md` carry the shared-checkout rules
  (explicit-path commits, no branch switches or stashes in a shared tree,
  `base: <sha>` on prompts, toolkit rules as the floor). Design:
  `docs/design-notes/agent-guidance-and-shared-checkouts.md`. **Existing adopters:** add
  `work/reviews/` to `.gitignore`, and run `specy-road refresh-stubs`.
- The pickup prompt tells the executor to write a READY hand-off and not to
  review or approve its own work.
- **Lean code and tests.** The managed `AGENTS.md` block, the toolkit's own
  `AGENTS.md` and the bootstrap prompt gain a `## Lean changes and tests`
  section: smallest behaviour-complete change, search before adding a helper,
  validation at boundaries only with a reachable trigger and a test per
  guard, one test per behaviour through the public interface, extend before
  add, merging an overlapping test when the commit names the one that covers
  it, never weakening a failing test, and an inventory of additions at the
  end. Principle 9 carries the two test rules. The reviewer preamble gains an
  excess checklist (test pins internals, unreachable defence, duplicated
  logic, overlapping test; each needs a caller trace or the covering test,
  and error handling is never removed without a completed caller trace); the
  executor preamble asks for an `## Added` inventory, and `review-packet`
  notes a summary without one. Each model profile gains dated
  `## Code and test tendencies` with one counter-rule per family. CI and
  pre-commit gain three gates against committed baselines (ruff C901 at
  complexity 10, new pylint clone pairs, test imports of private names);
  `.github/workflows/mutation.yml` runs mutmut weekly and reports per-module
  scores, failing only once `constraints/mutation-baseline.json` exists.
  [`docs/design-notes/lean-code-census.md`](docs/design-notes/lean-code-census.md)
  measures the suite against these rules: overlap and coupling are real but
  modest, and the gap is untested boundary validation, not dead guards.
  **Existing adopters:** run `specy-road refresh-stubs` (the managed block
  grew from 39 to 50 lines); `refresh-profiles --force <path>` replaces an
  unedited profile to get its new section.
- **Seventh review round (at 7cc4fd8):** a Cursor worker on a profile whose
  `api_id` is `unknown` (the shipped Composer profiles) launched with
  `--model unknown`; the harness's default model is used instead, on every
  adapter; the Composer 2.5 profile now names its Cursor CLI slug
  (`composer-2.5`, from `agent --list-models`), so `refresh-profiles --force`
  it to run that model rather than Cursor's default. A nested phase added with `add-node` keeps its place after its
  parent's chunk (only a top-level phase is appended). `add-node --help`
  says every new node's codename comes from `--title`. Every published
  version gets its own What's new section in the release runbook.
- **Pre-release review (GPT Sol through Cursor, at eaa8b74) and three-app
  test:** every finding reproduced before the fix. The review policy's
  integration branch is named by the remote's default branch, and an
  unconfigured remote fails closed (see Breaking); the gate counts a reviewer
  — the human included — only on nodes its `may_process` covers, and the
  approval is not offered otherwise. `worker delegate` refuses a worktree
  with uncommitted changes other than the leaf's own untracked bookkeeping,
  or whose `git status` cannot be read (they could be overwritten and were
  hidden from `reconcile`); `terminate` signals a process group only when the
  wrapper or harness is verified and still in that group. `finish-this-task`
  in merge mode lands from a worker's worktree by merging in the worktree that
  holds the integration branch (refusing first if it is dirty or unreadable),
  and a re-run retries a failed landing only while the branch tip is still the
  finish commit (anything later needs review). `abort-task-pickup` refuses
  cleanly when another worktree holds the base (a delegated leaf), names the
  release steps, and ignores other leaves' untracked bookkeeping; a `--local`
  abort requires the exact claim transition. Prompts name their commit
  (`base: <sha>`), and review packets show registry edits in the diff,
  labelled. Known limitations in rc1: under unsigned policy the gate is
  cooperative attestation (someone who can run git in the finishing clone can
  retarget what it reads); a registry-only commit at the branch tip is not in
  the packet; the guard refuses `echo git stash` while a peer is live. Session records are
  written atomically and an unreadable one counts as a live peer; the guard
  sees commands behind `if`/`then`/`while`/`do`/`!`/`case` and `-exec`, refuses
  a command name built by expansion (`git${IFS}stash`), and refuses
  `git rm -f` and tree-wide `git rm`. Brainstorm commands and the GUI
  routes share one session lock (parallel panel shards no longer drop ideas;
  a GUI chat turn reloads before saving; `verify` fetches outside the lock). `init project`, `refresh-stubs` and
  `specyrd init` refuse to write through a symlink that leads outside the
  repository. `orchestrate plan` skips invalid profiles for every role, and
  `prompt --channel cli` neither echoes the prompt nor crashes on one too
  large for argv. Three-app test: renumbering keeps an M1-based project
  M1-based (the first move used to shift every id to M0 and rename every
  sheet); GUI Publish includes `roadmap-context.md`; a gate never locks in the
  GUI; `archive`/`restore-archive` regenerate both generated files;
  `refresh-stubs` with no stub pack is a no-op; aborting a `--local` pickup
  drops the claim without pushing. Sandbox §2 and §6 on real harnesses:
  the reviewer's clean-tree precondition ignores only the toolkit's work/
  bookkeeping (brief, summary, reviews) and the prompt names the packet's
  path; re-running `finish-this-task` after a failed merge landing retries
  the landing; the executor commits its implementation summary, and one
  left uncommitted is kept under `work/reviews/<ID>/` instead of deleted;
  reviewers start no presence session; review packets label registry
  bookkeeping and leave it out of the diff;
  panel shards no longer overwrite the session's allocation; `brainstorm
  verify` matches quotes across inline tags and punctuation; round-1 and
  shard prompts say not to open the roadmap even where AGENTS.md says read it
  first; later rounds restate the agreed frame; the GUI hides verdicts until
  asked, as the CLI does; the PM GUI never sends saved secrets (LLM key,
  Git token, research key) back to the page. Sandbox §7: `grind-session
  --plan` waves include leaves that depend on a milestone; the pickup prompt
  asks for the `## Added` inventory and explicit-path commits. Maintainer gates: C901 baseline
  is per function, the private-import gate resolves module aliases, CI tools
  are exact-pinned with read-only tokens.
- **Sixth review round (GPT Sol + Gemini at 9f3b9df):** every finding
  reproduced before the fix. Guard: env-supplied git config
  (`GIT_CONFIG_*`, `--config-env`), quoted `eval`, process substitution and
  dynamic git verbs fail closed; non-object hook payloads and shell events
  without a command deny; broad commit/add pathspecs (`.`, `:/`, globs) are
  refused; the Claude hook no longer emits `permissionDecision: allow` (the
  harness's own policy applies). Workers: READY completion is a content
  checkpoint, not an mtime; the record keeps the harness pid, process group
  and a start token, a dead wrapper with a live harness keeps its leaf and
  `terminate` kills the group; launch payloads travel in a 0600 file (no
  `ARG_MAX`); pid verification needs the repo root and token as whole
  arguments; resume, reclaim, reconcile and completion check the branch
  actually checked out; parsed output is `worker_suggestion`, not `system`;
  session ids are shell-quoted and vendor-shaped; placeholders must be whole
  tokens (no `$(…)` from prompt text); `message --op-id` binds the text;
  the hook matches harness and id without waiting on a busy lock; dead
  wrappers are reaped on any leaf by `sync` and `delegate`; pre-delegation
  dirt is the coordinator's; reclaim moves the record in one write.
  Policy: the integration branch must name itself and is read from the
  remote-tracking ref when a remote exists; profiles load from that same
  pinned ref; `may_process: []` denies everything; `refresh-profiles`
  refuses symlinked destinations; `validate` uses the gate's own policy
  source; malformed profiles and dates are errors, not crashes. Review
  evidence: renames and copies count on both sides; a READY naming another
  node or branch is misfiled; signed records bind `notes_sha256`; a
  mismatched signer identity is rejected; a wrong human `--sign-key` writes
  nothing; packet summaries say committed, working-tree or missing.
  Brainstorm: diverge prompts carry a write allow-list; the GUI payload
  carries `rounds`; GUI convergence is documented as advisory; malformed
  overlap, URL and stance fail at the boundary. Skills: `--force` replaces
  only manifest-owned or verbatim stubs, a declined skill gets no link,
  multi-pack manifests keep shared skills. Docs: the human-approval
  exception stated in the quickstart and constitution, `review-node` named
  as the model-calling exception, `acceptEdits` wording, grind waves are
  per-leaf, the AGENTS block says pickup and finish change the registry,
  the bootstrap prompt merges the block verbatim.
- **Cloud pre-release run (Linux, at 9f3b9df):** `ps -o command=` without a
  terminal is cut at 80 columns by procps, so a live wrapper with a normal
  repo path looked dead: a second `delegate` launched a duplicate harness and
  `terminate` closed the record without signalling the group. Fixed with
  `ps -ww`. A SIGKILLed harness reports `137` where `/bin/sh` is dash (it
  forks under `sh -c`) and `-9` where it is bash; the worker ends `failed`
  either way, and the test and runbook say so.
- **Sandbox runbook setup (local, at de6a641):** a roster entry with
  `profile:` on `claude-code`, `codex` or `cursor` launched the profile's
  plain `access.cli` instead of the harness's default command, so the
  worker had no JSON events, no session id and no `--model`, and `sync`,
  `message`, `resume` and `handoff` could not work. The profile's command
  now stands in only for `generic`; `channels.cli` still overrides any
  harness.
- **Sandbox runbook on real harnesses (local, 2026-10-28):** codex-cli
  0.165 rejects `--ask-for-approval` on `codex exec`, and `exec resume`
  also rejects `--sandbox` and `-C`, so every `codex` worker failed at
  launch. Launch and resume now set `-c sandbox_mode=workspace-write -c
  approval_policy=never`, and the GPT Sol profiles' `access.cli` does the
  same. **Existing adopters:** `refresh-profiles --force
  model-profiles/openai-gpt/<id>.md` for each GPT profile you have not
  edited.
  The same runs found: Cursor runs `.claude/settings.json` hooks with its
  shell tool named `Shell`, which the `claude-code` guard format let
  through, so a checkout guarded only for Claude Code was unguarded under
  Cursor (now denied; checked live); `session guard` and `worker hook`
  `--print-config` print pure JSON on stdout (caveats on stderr), so the
  output pastes whole; `digest` no longer lists a re-added dependency as
  removed; `prompt` on an unclaimed leaf points at pickup instead of a
  `--ref` it does not take; `refresh-stubs --dry-run` names each shared
  skill once.
- **Fourth review round (Gemini + GPT Sol at bc3ef9c):** `reconcile`
  judges touch zones over the worker's lifetime (`started_head`), not only
  since the last checkpoint; a READY must be at the worktree's HEAD;
  `prompt`, `orchestrate plan`, `models` and `worker` read the roster from
  the integration branch like the gate (`orchestration_pinned`); the guard
  follows `env -S`, nested `$(…)`, attached `-C<dir>`, `--git-dir`, long
  wrapper options, `timeout`, `xargs` fed from stdin and the repo's configured
  git aliases, and a non-string hook command is a deny; `message` / `handoff`
  close a crashed wrapper first; a skipped skill gets no link and a foreign
  skill directory is never removed without `--force`; a nested project's
  `AGENTS.md` is reported with its prefix; `--rounds` is recorded and
  `next-round` warns past it; a session file whose slug disagrees is refused;
  a malformed `channels.cli` raises instead of falling back to the vendor
  default; event sequences are repaired from the log after a crash;
  Windows gets `msvcrt` locking and a platform with no lock refuses; `adopt`
  is one transaction; hook prompts are stored whole; `brainstorm verify`
  connects to the address it checked (SNI and certificate checking kept),
  closing the DNS-rebinding gap; round one no longer points at the roadmap
  digest; an invalid configured profile is a staffing error; the reclaim
  diff names paths that were already dirty at hand-off; `terminate` on an
  adopted record says the session was not signalled. Docs: evidence after
  converge, Cursor print-mode permissions, "by default" syncs, reclaim
  returns to `idle` on purpose.
- **Third independent review (GPT Sol):** a `completed` worker still owns its
  leaf and slot (`delegate` returns it; `terminate` frees it); every worker
  transition is one locked transaction; the guard refuses shell functions,
  variable command names and interpreter one-liners that mention git, counts
  `git -C` / `--work-tree` against every session, and denies a bare `git
  commit` (use `--only <paths>`); a prompt placeholder must be a whole
  argument; the default session id is `<user>-s<session id>` and `touch`
  keeps the paths; a skipped skill file or foreign link is never adopted into
  the manifest or overwritten; a stale `work/.worktrees/<codename>` is
  refused; the GUI payload carries the v2 session fields and a GUI reject or
  park needs a reason; `--op-id` binds its arguments; `--sign-key` without a
  roster `public_key`, or with the wrong key, is an error before anything is
  written; a dead wrapper frees its leaf and a spawn failure marks the record
  `failed`; `terminate` signals only a verified wrapper pid and closes an
  adopted record without signalling; READY must be on the worker's branch;
  a profile path cannot escape the repo; `--harness` cannot override the
  roster; a plan with no eligible coordinator reports it; search results
  reach the GUI model inside an untrusted-data delimiter; the verifier's byte
  cap blocks instead of truncating; `reclaim` keeps hook prompts verbatim.
  Documented limits: the event log is authoritative, not authenticated; the
  verifier's host check is open to DNS rebinding (TLS narrows it).
- **Second independent review (Gemini):** `substitute_prompt` replaces its
  placeholders in one pass (a prompt containing `<prompt>` could close the
  shell quoting); the session id chosen up front survives `spawn`; `message`
  / `resume` / `handoff` accept `completed` workers and refuse only `failed`
  / `terminated`; a READY is judged against the current turn and its
  `node_id`; `delegate` copies the brief into a linked worktree and runs the
  roster `preflight`; `--op-id` is bound to its target; `handoff` refuses a
  closed worker; `adopt` refuses a duplicate; the hook records prompts only
  under a human lease and `reclaim` reads by line; `reviews_root` redirects
  only linked worktrees and keeps a nested project's prefix; the guard scopes
  tree-only commands to the caller's worktree, skips the calling worker and
  dead pids, and catches `checkout -f`, `restore <path>`, `{ …; }`, `eval`,
  `$(…)`; malformed hook stdin denies; `prompt` accepts a substitute
  reviewer, honours `channels.cli`, and checks the coordinator's
  `may_process` before pickup, as `orchestrate plan` now does; Codex
  `resume` keeps the sandbox flags and stdin; `brainstorm add-evidence`
  requires `--quote` and `verify` never marks a quote-less source
  `retrieved`; `100.64/10` is off-host; accepting a rejected idea clears
  the stale decision; `mark-implementation-reviewed --sign-key` reports a
  signing failure; `refresh-stubs` lists dangling skill links as orphans,
  refreshes `CLAUDE.md` only where it exists, and reports a user's own skill
  directory as skipped; `models show` prints `harness/model`; the Grok and
  Composer profiles carry a real `<prompt>` placeholder.
- `handoff status` lists a READY whose verifier exited non-zero, or that
  records no `verify` entry, as a problem under the node, and `review-packet`
  marks both in its verifier section. The node's state does not change: the
  exit codes are the executor's own claim, and a reviewer judges them.
- `review-packet` labels each section's provenance — computed from git,
  asserted by the executor, or run now — and its header names the policy
  source (integration-branch ref and SHA, or the error that makes the gate
  fail closed) and the generation date and `HEAD`. The reviewer prompt says
  executor-asserted sections are claims to weigh against the diff.
- With `require_implementation_review_before_finish` on, `validate` warns on
  each open actionable leaf that has no `acceptance` (at most ten lines): a
  review of it records no per-criterion result, so it attests nothing
  criterion by criterion. The exit code is unchanged; with the gate off it
  stays silent.
- The contributor guide documents independent review rounds (prompt, report
  shape, where findings land); the agentic sandbox runbook adds fault
  injection on the worker process tree and requires negative evidence.
  Triage: `docs/design-notes/sre-for-ai-triage.md`.
- Docs: `contributor-guide`, `install-and-usage`, `dev-workflow`,
  `pm-workflow`, `roadmap-authoring`, `orchestration`, `grind-session`,
  `release-runbook` and `optional-ai-tooling-patterns` open with an
  **Agent quickstart** block (when to use the doc, what to know without
  reading on, which `##` section answers what) so an agent previewing the
  top of a file can route from it; room was made by dropping horizontal
  rules, navigation lines the block now carries and a duplicated `export`
  block, with no rule or command removed. `optional-ai-tooling-patterns`
  now says what the CLI installs itself (skills, the `CLAUDE.md` and
  `AGENTS.md` managed blocks), that hook snippets come from
  `--print-config`, and that no MCP server ships.


## [v0.2.3] - 2026-09-09

Stable **v0.2.3** on **PyPI**. Promotes the work validated in `v0.2.3-rc1`,
`v0.2.3-rc2`, and `v0.2.3-rc3`, plus the post-rc3 pr-mode finish guidance fix.
Smoke install:

    pip install specy-road==0.2.3

    pip install --upgrade specy-road

No migration needed, and no change to any file format. The four new
`grind_session_*` settings in `roadmap/git-workflow.yaml` are optional.
`require_implementation_before_finish` **defaults true**.

**Adopters upgrading from `0.2.2` or earlier:** run **`specy-road refresh-stubs`**
once after upgrading so IDE stubs match the installed toolkit.

### Headline (vs v0.2.2)

- Concurrent `grind-session` lanes can finish against one integration branch
  without corrupting `registry.yaml`.
- An in-flight claim of your own is exit **6**, not a dependency block (exit 3).
- Pickup skips leaves already Complete on an unmerged `feature/rm-*` branch;
  `--plan` matches that skip and names **Next auto-pick**.
- **`specy-road registry-prune`** for orphan registry claims whose branch is
  gone.
- Query CLI: `why-blocked`, `list-gates`, `list-nodes --status`.
- `finish-this-task` refuses empty implementation under declared `touch_zones`
  (committed changes, not staged-only).

One behaviour change to know about before upgrading: `finish-this-task` now
**refuses** to close a node whose branch changed nothing under its declared
`touch_zones` unless you pass `--allow-empty-implementation`.

See the `v0.2.3-rc1`, `v0.2.3-rc2`, and `v0.2.3-rc3` sections below for full
detail. Milestone-grind triage:
[`docs/design-notes/v0-2-2-milestone-grind-triage.md`](docs/design-notes/v0-2-2-milestone-grind-triage.md).

### Fixed (since rc3)

- **Repeat `finish-this-task` after pr-mode finish** no longer fails with an
  opaque missing-registry error when the branch tip is already Complete; it
  explains that finish ran and points at merge/PR instead.
- **`grind-session --plan` finished-claimed hint** no longer suggests re-running
  finish when the branch is already Complete under an integration-branch claim.

## [v0.2.3-rc3] - 2026-09-08

Third prerelease for v0.2.3. Routed to TestPyPI by
release-publish.yml. Smoke install:

    pip install --no-cache-dir \
                --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.2.3rc3

Follow-up to rc2 consumer feedback: plan/pickup parity and clearer stale-claim
messaging. Final `0.2.3` on PyPI waits on clean reports from at least two
developer projects.

### Fixed

- **`grind-session --plan` matches pickup's finished-unmerged skip.** Leaves
  already Complete on a local `feature/rm-*` tip are dropped from `ready`,
  `parallel_batches`, and **Next auto-pick**, and listed under **Finished on
  branch (pickup skips)** — unclaimed vs still-claimed.

### Changed

- **Exit 6 / `in_flight` when the claim's branch tip is already Complete**
  names merge/finish steps and warns against `abort-task-pickup`, instead of
  reading like work still needs implementing.

## [v0.2.3-rc2] - 2026-09-07

Second prerelease for v0.2.3. Routed to TestPyPI by
release-publish.yml. Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.2.3rc2

Responds to a consumer evaluation of `v0.2.3rc1` run against a multi-agent
application repo with `on_complete: pr`. One defect, one guard, and the
documentation for three things the report got wrong — each of which had cost
the evaluator a wrong turn, which makes them documentation defects rather than
user error.

### Fixed

- **A leaf finished on an unmerged feature branch is no longer offered again.**
  Pickup's only defence against claiming such a leaf twice was its registry
  row, and the row is the part most likely to be gone: `abort-task-pickup`
  removes it, F-014 self-heal removes it, and a hand-edited registry can drop
  it. Every one of those paths leaves the **branch**, so the branch tip is the
  durable record that the work was done. Selection now reads
  `feature/rm-<codename>` — local head preferred over its remote-tracking ref,
  since a finish commits before it pushes — and skips any candidate the tip
  already marks `Complete`, naming the branch and what to do about it. Not
  specific to `pr`: a node's own tier comes from its status in the
  integration-branch graph, never from the `status_overrides` that carry
  feature-tip Complete, so no mode consulted the tip for the finished node
  itself. `pr` only makes the window easy to reach, because the gap between
  finished and merged is a human review.
- **Registration refuses to write a second row for a node it already holds.**
  Selection filtered claimed leaves by `node_id` while finish, abort and
  self-heal all remove rows by `codename`. Neither spelling checked the other,
  so a registry could end up holding one leaf twice — which reads as two lanes
  owning it. Both are checked before the row is written.

### Added

- **`specy-road registry-prune`** — lists registry claims whose `feature/rm-*`
  branch is absent from this clone, and removes ones you name with
  **`--remove <CODENAME>`** (repeatable), committing on the integration branch
  and pushing. `abort-task-pickup` only runs from the feature branch, so a claim
  whose branch is gone had no command at all and the documented fallback was to
  hand-edit `roadmap/registry.yaml`. **The report is advisory and removal is
  never inferred from it:** pickup pushes the registry and then creates the
  branch *locally, without pushing it*, so another clone's healthy claim looks
  exactly like an orphan from here — which is why F-014 only ever warned. Every
  removal names a codename, and one whose branch is still present is refused
  with a pointer to `abort-task-pickup`.

### Changed

- **One resolution for a gitignored generated file, worded the same in all four
  places.** `roadmap.md` and `roadmap-context.md` are generated **and**
  committed, and an adopter who gitignores one met three partial descriptions of
  that single fact: `validate` named the ignore rule, `finish-this-task` said
  only "track it once", and `export --check` / `digest --check` reported drift
  while recommending the regeneration that cannot fix it. Read together they
  looked like three problems with no resolution. All four now end on the same
  two steps — remove the rule from `.gitignore`, then `git add -f <file>` — and
  the two `--check` gates say so instead of sending you to regenerate again.
  The policy is unchanged: both files are committed by contract, and there is no
  opt-out.
- **`grind-session --plan` names the leaf pickup would claim.** `ready` is the
  pickup queue, but the report only rendered wave 0's batch and the id-sorted
  waves, so "what does the loop take next" had to be inferred and was read as a
  disagreement between the two commands. The plan now prints **`Next
  auto-pick`** with the exact `do-next-available-task` invocation, and says
  plainly that it is a snapshot of the local tree while pickup syncs first —
  the actual reason the two can differ.
- **`finish-this-task` spells out the state `on_complete: pr` leaves behind.**
  The node is `Complete` and the claim released on the feature branch while the
  integration branch shows neither, which is correct under F-007 and
  indistinguishable from *unclaimed* if you only look at the integration
  branch. Finish now reports both sides, says the row is what keeps the leaf off
  the available list, and warns that `abort-task-pickup` would delete the branch
  the work lives on.

### Documentation

- **Installing a release candidate**, in
  [`docs/install-and-usage.md`](docs/install-and-usage.md) where adopters
  actually look — the recipe previously existed only in the maintainer release
  runbook and in per-release CHANGELOG smoke snippets. Covers that `--pre` is
  **not** needed for an exact prerelease pin (only for asking after the latest
  one), that `uv pip` needs `--index-strategy unsafe-best-match` because uv
  considers only the first index carrying a package at all, that the flag
  relaxes dependency-confusion protection for the whole resolution and so
  belongs in a throwaway environment, and that `uv venv` / `uv sync` produce a
  virtualenv with no pip (`python -m ensurepip --upgrade`).
- **Why the plan and the pickup can look like they disagree**, in
  [`docs/grind-session.md`](docs/grind-session.md): snapshot versus synced
  state, repo-wide outline order versus a scoped `--under`, and `waves` being
  id-sorted while `ready` and `parallel_batches` are in claim order.
- **What `on_complete: pr` leaves behind**, in
  [`docs/git-workflow.md`](docs/git-workflow.md), as a two-column table of the
  feature branch against the integration branch, with the two things not to do
  while a PR is open.

## [v0.2.3-rc1] - 2026-09-07

First prerelease for v0.2.3. Routed to TestPyPI by
release-publish.yml. Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.2.3rc1

No migration needed, and no change to any file format. The four new
`grind_session_*` settings in `roadmap/git-workflow.yaml` are optional.
`require_implementation_before_finish` **defaults true**.

### Headline changes vs v0.2.2

- Concurrent `grind-session` lanes can finish against one integration branch
  without corrupting `registry.yaml`.
- An in-flight claim of your own is exit **6**, not a dependency block (exit 3).
- Pickup resumes an existing `feature/rm-*` branch instead of rolling the claim
  back.
- `finish-this-task` refuses a branch that implemented nothing under its
  `touch_zones`.
- Query CLI: `why-blocked`, `list-gates`, `list-nodes --status`.
- Claude hook resume copies the command you wrote; vanished implementers retry.

Responds to a second consumer report, written after a day-long milestone grind
(M1 through a human gate at M2.14) driven by many short-lived agents against one
roadmap. Full analysis, including the two items deliberately not acted on, in
[`docs/design-notes/v0-2-2-milestone-grind-triage.md`](docs/design-notes/v0-2-2-milestone-grind-triage.md).

One behaviour change to know about before upgrading: `finish-this-task` now
**refuses** to close a node whose branch changed nothing under its declared
`touch_zones`. See *Added* below for the escape hatches.

### Fixed

- **An open claim of your own is no longer reported as a dependency block.**
  `grind-session` checked its blocked bucket and never consulted its active one,
  so a leaf you had picked up and not finished came back as *"12 leaves
  waiting… Human action required"* while `--plan` listed it as in flight. The
  ordering was the bug, and reordering alone would not have fixed it: the two
  buckets are not mutually exclusive, because every leaf downstream of the
  in-flight one is blocked *on it*. An own claim now emits an `in_flight` event
  naming the node and its branch, and exits **6** — a new code rather than a
  wider meaning for 3, since external supervisors are built on these.
- **An existing feature branch resumes a pickup instead of rolling it back.**
  `git checkout -b` failing with *"a branch named … already exists"* raised into
  the F-014 rollback, which strips the claim the same pickup had just
  registered: the node went back on the available list with the branch still in
  the way, and the next pickup failed identically — a loop with no exit. A
  branch outlives its claim whenever a claim is released without deleting the
  branch, and in those cases the branch is the work. Pickup now checks it out,
  keeps the row, and reports how far behind integration it is. Rollback is
  unchanged for a failed push or a checkout blocked by a dirty tree.
- **Touch-zone warnings no longer flood every command.** The check repeated two
  identical sentences of guidance per drifted node, inside `validate`, which
  runs inside every pickup, edit and finish — five drifted nodes put nineteen
  lines in front of every command. Now one header, one line per node, and the
  guidance once.

### Added

- **`specy-road why-blocked <NODE_ID>`** — why one node is not pickable, without
  rendering a whole session plan. Walks unmet dependencies **transitively**,
  which `--plan` does not: its `waiting_on` lists only immediate ones, and the
  item worth working is usually two or three hops down. Also covers the reasons
  that are not dependencies — an open gate, an existing claim and the branch
  holding it, a container node, a missing codename. Exits `1` when blocked or
  gated, `0` when pickable or closed, `2` for an unknown id; `--json` for the
  same answer as a structure.
- **`specy-road list-gates`** — gate nodes that are not `Complete`, and what
  each blocks. `--under <NODE_ID>` scopes by the **work being blocked**, not by
  where the gate is defined, because a phase is routinely held by a gate that
  lives elsewhere in the graph.
- **`specy-road list-nodes --status STATUS`** (repeatable) — filters on the
  `ROLLUP` column, the one `roadmap.md` and the PM GUI show.
- **`grind-session --resume-in-flight`** — turns exit 6 into a resumed cycle:
  checks the branch out, restores the brief and prompt if they went missing, and
  goes straight to implement and finish without a second pickup. Only claims
  registered to a branch that **exists in this clone** qualify; a claim held by
  another lane is reported, never resumed.
- **`finish-this-task` refuses a branch that implemented nothing.** Closing a
  node whose branch changes no file under its declared `touch_zones`, measured
  against the merge base with integration, now fails instead of marking the node
  `Complete` with nothing behind it. Controlled by
  **`require_implementation_before_finish`** in `roadmap/git-workflow.yaml`
  (**defaults `true`**) and **`--allow-empty-implementation`** per run. Skipped
  entirely when a node declares no zones — they are optional — or when git
  cannot compute the diff.
- **An unknown command suggests the right one.** `specy-road grind` now points
  at `grind-session`. Prefix matches are offered ahead of `difflib`, which on
  its own scores that pair at 0.55 and would suggest nothing.

### Changed

- **Pickup points at the loop it belongs to.** `grind-session` and its hook
  contract were documented only in `docs/grind-session.md`, which nothing on the
  pickup path linked to, so operators hand-rolled orchestration and never
  adopted the hook. The post-pickup footer now names the loop, the hook flags
  and the `SPECY_ROAD_*` env contract; the scaffolded `AGENTS.md` carries the
  same pointer plus the exit-3-versus-exit-6 distinction. Suppressed inside a
  running loop, which exports `SPECY_ROAD_GRIND_SESSION`.
- **Auto-pick order is documented as delivery order.** `--plan`'s waves report
  what can run in parallel, which was read as a pick order it never was.
  `--interactive` and `--under` are how you cut a seam first.

### Also in this RC (unattended multi-lane)

Responds to a report written after running two parallel `grind-session` lanes —
separate clones, one roadmap phase each, one integration branch — unattended
overnight for about six hours and a dozen leaves. Three findings, all fixed.
Full analysis in
[`docs/design-notes/v0-2-2-unattended-multi-lane-triage.md`](docs/design-notes/v0-2-2-unattended-multi-lane-triage.md).

### Fixed (unattended multi-lane)

- **Concurrent lanes can finish against one integration branch.** Landing a
  finish no longer 3-way-merges `roadmap/registry.yaml`, `roadmap.md` or
  `roadmap-context.md`. The registry is a keyed collection — one row per active
  claim — and the other two are generated in full, so a line-based merge either
  conflicted, leaving the finish half-done with the branch pushed and the claim
  never cleared from shared truth, or succeeded while keeping a row a lane had
  removed. The merge is now staged, the registry recomputed as *the integration
  branch's registry minus the finishing node's row*, the two generated files
  re-rendered from the merged graph, and only then is the merge commit created.
  Conflicts anywhere else still fail hard, with the F-012 wording unchanged.
  The milestone rollup path, which cherry-picks bookkeeping, is fixed the same
  way. One consequence to expect: the feature merge is now always a merge
  commit, never a fast-forward, because a fast-forward leaves nowhere to record
  the resolved registry.
- **`grind-session` resumes the command you actually wrote.** A Claude implement
  hook was rebuilt through `shlex.split` + `shlex.quote` before `--resume` was
  added, which round-trips *text* rather than shell syntax. The invocation the
  docs recommend — `claude -p "$(cat "$SPECY_ROAD_PROMPT")"` — came back as the
  single-quoted literal `'$(cat $SPECY_ROAD_PROMPT)'`, so a session resumed
  after a usage limit was handed 26 characters of shell source as its task,
  exited 0, and looked like ordinary work. The first attempt always ran the
  original string, so only a genuine overnight resume was ever affected.
  `--resume` is now spliced in behind the executable and the rest of the line
  copied byte for byte.
- **`docs/git-workflow.md` described the pre-F-012 `merge` behaviour.** The
  `on_complete: merge` bullet still said a failure exits with "merge pending"
  and the same PR/MR hints as `pr`, which is exactly the fallback F-012
  removed.

### Added

- **`grind-session` survives an implementer killed from outside.** A Claude hook
  whose process tree is killed before it prints anything (an OOM kill, a machine
  that slept, a closed terminal) exited with a signal code and no output, which
  read as an ordinary task failure and ended the unattended run. That exact
  shape — empty output *and* a signal-shaped exit code — is now a distinct
  bounded category: up to two re-runs with a linear backoff, a new
  `implementer_vanished` JSON event, and a fresh run rather than a guessed
  `--resume`, since with no output there is no session id to trust. A task that
  fails and says why still stops the run on the first attempt.
- **The Claude wait bounds are tunable.** `--max-limit-waits`,
  `--max-limit-wait-hours`, `--limit-wait-grace-seconds` and
  `--max-empty-retries`, each also settable as a `grind_session_*` key in
  `roadmap/git-workflow.yaml` (the CLI flag wins). A plan whose limit resets on
  an 8-hour cadence used to hit the hardcoded 6h ceiling and stop the run rather
  than wait the extra two hours.

## [v0.2.2] - 2026-09-06

Patch release responding to a consumer report written after running four real
leaves through `0.2.1-rc2` on the live integration branch of a 100-node
repository. Seven findings, all fixed. Full analysis in
[`docs/design-notes/v0-2-1-consumer-report-triage.md`](docs/design-notes/v0-2-1-consumer-report-triage.md).

    pip install --upgrade specy-road

No migration needed. Adopters upgrading from `0.1.4` or earlier should still run
**`specy-road refresh-stubs`** once so IDE stubs match the installed toolkit.

### Fixed

- **`finish-this-task` and `sync` now regenerate `roadmap-context.md`.** They ran
  `validate` and `export` but not `digest`, so `digest --check` reported drift
  immediately after every finish — while the toolkit's own help, the scaffolded
  `.gitignore` and the release CI all say to gate on it exactly like
  `export --check`. Every finish handed CI a failure the dev never saw. Both
  commands now run all three, and the bookkeeping commit stages
  `roadmap-context.md` next to `roadmap.md`.
- **`grind-session` ends on the integration branch.** A merge-mode session used to
  finish on the last feature branch, leaving every `feature/rm-*` it had merged
  behind, locally and on the remote. `finish-this-task` is unchanged: staying on
  the branch is right for one task done by hand, and wrong for an unattended loop.
- **`grind-session --plan` lists leaves in the order the loop takes them.**
  "Dispatch now" was sorted by id while the loop claims in roadmap outline order,
  so the first leaf printed was not the first leaf taken. Batches now follow
  pickup order; `waves` stay sorted by id, since they are a layering to read.
- **`grind-session --json` emits clean JSONL.** Sub-command output — the pickup
  banner, the finish log, git — was interleaved with the events. In `--json` mode
  it is redirected to stderr. Every event also carries `ts` (UTC, to the second).
- **`specy-road show-node` output pipes into a parser.** It printed a
  `# chunk: …` comment line before the JSON, in a command the IDE stub describes
  as "Show one roadmap node as JSON". stdout is now exactly one JSON document;
  the chunk path goes to stderr, so a terminal still shows it.

### Added

- **`grind-session --delete-merged-branches`.** Deletes the `feature/rm-*`
  branches the session finished: locally with `git branch -d`, and on the remote
  too when `--push` was given. Only branches the integration branch already
  contains are touched — `finish --push` gives a branch an upstream, so
  `git branch -d` alone would delete one that never got past a PR. Off by
  default; without it the loop prints the exact command. Neither the cleanup nor
  the checkout runs after a failed cycle.
- **`validate` warns when a generated-and-committed file is gitignored.**
  `roadmap.md` and `roadmap-context.md` are both generated *and* committed, which
  is unusual enough that adopters gitignore them. `digest --check` then passes
  locally while a fresh clone and CI see the file missing. Detection uses
  `git check-ignore --no-index`, because plain `check-ignore` stays silent once a
  file is tracked. `finish-this-task` skips staging such a file rather than
  aborting its commit on `git add` of an ignored path.
- **`grind-session` survives a Claude timed session limit.** An unattended grind
  assumes the implementer returns; Claude Code does not when the account's
  session limit is reached, and the loop used to end there — overnight, with the
  leaf half done. When `--implement-cmd` is the Claude CLI, the loop now waits
  for the stated reset and resumes the same Claude session. Detection is the
  command itself, so Cursor and every other agent keep their current behaviour
  exactly: one run, and a non-zero exit stops the session. A spend limit stops
  rather than waits, since nothing lifts it; wording the parser does not
  recognise stops **loudly**, because a grind that stalls for hours on a format
  change is worse than one that says so. Bounded to three waits per leaf and six
  hours per wait, with the user's own flags passed through untouched and
  `--dangerously-skip-permissions` never added. Run it in a terminal, not an IDE
  agent pane. New `usage_limited` JSON event; see
  [`docs/grind-session.md`](docs/grind-session.md).
- **`validate` warns when a touch zone matches nothing on disk.** Zones are
  authored before the code exists and were never checked against the working
  tree; two zones in a consumer repo named files that were never created. Paths
  and globs are both understood, and settled nodes are skipped, since work that
  landed and files since renamed is not a mistake to act on. A glob is checked
  only when it is bounded — at most one `**`, behind a real directory — because
  an unmatched `**` walks the whole tree, and this check runs inside every
  pickup and every node edit.

### Changed

- **The CLI brainstorm prompt says plainly whose tools do the work.**
  `specy-road brainstorm` calls no model and no search API: it writes a prompt for
  the agent already driving the IDE, and now tells that agent to use its own
  brainstorming slash commands and skills alongside web search. The PM GUI panel
  is the surface that uses a configured LLM and search provider, because a
  browser panel has no IDE agent to lean on. Documented in
  [`docs/brainstorming.md`](docs/brainstorming.md).

## [v0.2.1] - 2026-09-06

First stable **v0.2.1** release on **PyPI**. Promotes the work validated in
`v0.2.1-rc1` and `v0.2.1-rc2` with no post-rc2 code changes. Smoke install:

    pip install specy-road==0.2.1

**Adopters upgrading from `0.1.4` or earlier:** run **`specy-road refresh-stubs`**
once after upgrading so IDE stubs and managed blocks match the installed
toolkit. If you ran the PM GUI from an `0.2.1-rc1` or earlier build, rotate
any LLM and git credentials that were stored in `~/.specy-road/gui-settings.json`
(CORS was tightened in rc2 — see the rc2 Security section).

### Headline (vs v0.1.4)

- **Roadmap brainstorming** — CLI (`specy-road brainstorm`) and PM GUI panel
  for divergent idea generation and convergent recommendations, with ideas
  promoted to roadmap nodes when accepted.
- **Pluggable web search in the PM GUI** — seven providers (Bing/Azure, Tavily,
  Brave, Serper, Exa, Firecrawl, self-hosted SearXNG) for research during
  brainstorm sessions.
- **`specy-road move-node` and `refresh-stubs`** — CLI re-parenting with printed
  id maps, and a safe path to pick up new IDE stubs after `pip install -U`.
- **Security and reliability fixes from rc2** — CORS restricted to loopback,
  brainstorm slug validation, SSRF guard on research test, resumable promote,
  and GUI idea capture via the `IDEA:` protocol.

See the `v0.2.1-rc1` and `v0.2.1-rc2` sections below for full detail.

## [v0.2.1-rc2] - 2026-09-05

Second prerelease for v0.2.1. It adds roadmap brainstorming for PMs, and
responds to an adopter's `0.1.4 -> 0.2.1rc1` upgrade report against a real
107-node consumer repository. Full analysis in
[`docs/design-notes/v0-2-1-rc1-adopter-feedback-triage.md`](docs/design-notes/v0-2-1-rc1-adopter-feedback-triage.md).

### Added

- **`specy-road brainstorm` — roadmap brainstorming for PMs.** A two-mode
  workflow for deciding what belongs on the roadmap, before anything is
  authored. `start` writes a **divergent** prompt that opens with Socratic
  questioning, asks for a floor of ideas (`--count`), works through named
  lenses (SCAMPER, analogous domains, inversion, pre-mortem, constraint
  removal, 10x/0.1x), sends the agent to its own web search tool for
  competitor and technology research, and explicitly forbids ranking.
  `recommend` writes the **convergent** prompt over what was captured:
  cluster, flag overlaps with existing nodes, and record a `strong` /
  `consider` / `park` verdict per idea. Splitting the two is the point — an
  agent asked to generate and filter at once filters first.
- **Ideas live in `work/brainstorm-<slug>.yaml`**, tracked on purpose: what was
  rejected is as much a part of the reasoning trail as what shipped. The
  regenerated prompt beside it is gitignored.
- **`brainstorm promote` turns accepted ideas into real nodes.** It routes
  through the same atomic path as `add-node` (chunk, manifest and planning
  sheet in one transaction), seeds the new sheet's `## Intent` from the idea's
  rationale and its `## References` from the sources the agent cited, then
  validates the batch. An unusable `--under` promotes nothing rather than half
  the list, and `gate` is refused as a target since a gate is a hold, not work.
- **PM GUI brainstorm panel.** The same two modes as a chat interface, running
  against the model already configured in Settings. Ideas are accepted,
  rejected, and revised in place, and promoted to nodes from the panel.
  It opens as a task window rather than a drawer, sharing one window stack with
  the task dialogs: minimize to the dock, maximize, tile beside the task the
  session is about, and click to raise. Minimizing keeps the conversation and
  the captured ideas. Tiling puts the task dialogs in dependency order and
  Brainstorm to their right, since it is not a step in that chain.
- **Web search for the PM GUI, across seven providers.** A new Research section
  in Settings gives the GUI the research capability the IDE agent already has
  from its own tools: **Bing/Azure, Tavily, Brave, Serper, Exa, Firecrawl and
  self-hosted SearXNG**. Pick a provider and the endpoint defaults with it;
  only SearXNG needs one supplied, and it needs no key. Off by default, and the
  key is obfuscated at rest like the existing LLM and git credentials.
  Configurations written against the earlier Bing-only fields keep working.
- **Self-hosted search endpoints are an explicit opt-in.** Search endpoints must
  normally be `https` on a public address; ticking **Self-hosted endpoint**
  permits a private or loopback address over plain `http`, for a SearXNG
  instance you run yourself. Off by default — see the reasoning under Security.
- New `specyrd-brainstorm` IDE stub (PM role), [`docs/brainstorming.md`](docs/brainstorming.md),
  [`docs/pm-gui-brainstorm.md`](docs/pm-gui-brainstorm.md), and
  [`suggested_prompts/brainstorm-roadmap.md`](suggested_prompts/brainstorm-roadmap.md).

### Security

- **The PM GUI no longer hands its credentials to any website you have open.**
  CORS was `allow_origins=["*"]` with `allow_credentials=True`, a combination
  that makes Starlette echo back whichever `Origin` asked. Any page in the
  browser could therefore read `GET /api/settings` while the GUI was running and
  take the configured LLM key and git token, which that endpoint returns
  decoded. Access is now restricted to loopback, which is all the built UI and
  the Vite dev server ever needed. **If you have run the GUI from an earlier
  build, treat the credentials in `~/.specy-road/gui-settings.json` as exposed
  and rotate them.**
- **A brainstorm `--slug` can no longer write outside `work/`.** The slug was
  interpolated straight into a filename and arrives from the CLI flag or a GUI
  request body, so `x/../../roadmap/registry` resolved onto the tracked registry
  file. Slugs must now be the bare kebab-case name `slugify` already produces.
- **`POST /api/research/test` is no longer an open redirect into your network.**
  It fetched a caller-supplied URL with no guard, no scheme check and no host
  check, which made the GUI an unauthenticated probe of whatever the machine
  could reach, cloud metadata endpoints included. The endpoint must now be a
  public `https` URL, redirects are refused so the key cannot follow one
  off-host, and the route is guarded like the write routes. A self-hosted back
  end is the one legitimate case that rule blocks, so it has a deliberate
  opt-in rather than a hole: **Self-hosted endpoint** in Settings → Research,
  off by default.
- **The test suite no longer writes to your real `~/.specy-road/gui-settings.json`.**
  `SETTINGS_PATH` resolves from `Path.home()` at import; tests that did not
  redirect it appended a project entry per run, each carrying a copy of the
  developer's git token.

### Fixed

- **The GUI brainstorm panel now actually captures ideas.** The mode prompts are
  written for an IDE agent and tell it to run `specy-road brainstorm add-idea` —
  in a chat window that is just text, so no idea ever reached the session and
  triage and promote stayed empty. The assistant now emits `IDEA:` blocks, the
  same text-protocol trade already made for `SEARCH:`, and the chat route
  records them. Capture happens only while diverging, so the converge pass
  cannot quietly add to the board it is judging.
- **A failed `brainstorm promote` part-way through a batch no longer duplicates
  on the next run.** Chunk routing depends on what the previous write left on
  disk, so each node is its own transaction; the session is now saved after
  every node, making a partial batch resumable rather than repeatable.
- **`specyrd init --force` no longer replaces a consumer's `CLAUDE.md`.** It
  rewrote the whole file from a template — a file `--force`'s help text never
  claimed and `.specyrd/manifest.json` never listed. `CLAUDE.md` now gets the
  treatment `.gitignore` already had: one delimited managed block, rewritten in
  place, with everything outside the markers never read and never touched. The
  block is recorded in the manifest, so `--force`'s blast radius is exactly what
  the manifest says it is. `managed_block` grew a `MarkerStyle` for this; the
  ignore files keep their existing bytes.
- **`--force` no longer clobbers `~/.specy-road/gui-settings.json`.** It
  replaced saved OpenAI/Anthropic API keys with an empty stub — outside the
  repository, so `git checkout --` could not undo it.
- **`specyrd init --dry-run` previews the managed blocks.** The block pass was
  inside `if not dry_run:`, so a dry run under-reported what a real run would
  change.
- **The agent guide is correct in a nested layout.** The project prefix was
  applied only to the ignore blocks, so a project under `sr/` got a guide whose
  every pointer was wrong. It also cited `docs/git-workflow.md` and
  `docs/roadmap-authoring.md`, which `init project` does not scaffold.
- **`edit-node --set title=` keeps a hand-picked codename.** It re-derived
  unconditionally, renaming the planning sheet and repointing `planning_dir` —
  but the codename is the branch identity (`feature/rm-<codename>`) and the
  registry key, so a retitle silently moved a live branch off its node. A
  derived or absent codename still follows the title; a chosen one stands, with
  a note naming both values. `--sync-codename` overrides. The PM GUI's node
  PATCH shares this path and inherits the guard.
- **Outline moves are atomic.** `move_node_outline` persisted chunks, renamed
  planning sheets and rewrote the registry before validating, so a rejected move
  left all three behind and the roadmap unloadable — the defect `edit-node` was
  fixed for in `v0.1.4`, never fixed here. The PM GUI's drag, indent and outdent
  are repaired with it.
- **The dogfood fixture's derived cache is gitignored.** `.specyrd/cache/` is
  anchored to the git root, so the fixture's cache showed as untracked whenever
  a command ran against it by hand.

### Added

- **`specy-road refresh-stubs`** — update the specyrd-managed IDE stubs from the
  installed version. After `pip install -U specy-road` there was no way to pick
  up stubs added since a repo was scaffolded: `update` is a git-clone
  fast-forward, `refresh-schemas` covers `schemas/`, and `init` skips existing
  files — which left `init --force` as the only apparent route. Built on
  `refresh-schemas`: same shape, same flags (`--repo-root`, `--dry-run`, and
  deliberately no `--force`). Reads `.specyrd/manifest.json` for the installed
  packs and role, rewrites only those paths, adds newly-shipped stubs (`v0.2.1`
  added `specyrd-search`, `specyrd-digest`, `specyrd-history`), re-applies every
  managed block, and bumps `specyrd_version`. Stubs no longer installed for the
  recorded role are **reported, not deleted**.
  - `specyrd init` on an initialized repo now names `refresh-stubs` first.
  - `specy-road validate` warns while the recorded `specyrd_version` lags.
- **`specy-road move-node <NODE_ID> --to-parent <PARENT|null> [--index N]`** —
  re-parent a subtree from the CLI. `edit-node --set parent_id=` moved the edge
  and left the display id behind, so re-parenting meant hand-editing two chunk
  files and renaming a planning sheet. The move/renumber logic already existed
  for the PM GUI's outline drag. Because a move renumbers the subtree and both
  sibling ranges, the `old -> new` id map is printed rather than applied
  silently.
- **`specy-road history --reverse`** — flip whichever view is active.
- **`edit-node --sync-codename`** — re-derive the codename from a new title even
  when it was chosen by hand.
- **`specy-road digest --check` in release CI**, and the dogfood fixture's
  `roadmap-context.md` is now committed. The repo gated on `export --check` and
  not on `digest --check`, which is the asymmetry an adopter reasoned from when
  asking whether the file was meant to be tracked.

### Documentation

- **`history`'s two sort orders are stated.** The roadmap-wide feed is
  newest-first and one node's timeline is oldest-first — a feed reads like a
  changelog, a node reads like a story. Both are now in `-h`, along with the
  first `help=` string `--limit` has ever had.
- **`roadmap-context.md` is generated *and committed*,** like `roadmap.md`. Said
  in `digest -h`, in `--check`'s help, in the scaffold `.gitignore` as a comment
  rather than a silent omission, and in a rewritten `.specyrd/README.md`.
- **`--under` accepts a leaf id,** not just a parent — it scopes to exactly that
  leaf, which is how a human picks work out of outline order. The metavar is now
  `NODE_ID` and the empty-scope message no longer says "parent".
- **Finishing the last open leaf under a parent closes that parent** in the same
  bookkeeping commit — true since `v0.1.4` but never documented, and silent when
  there is nothing to close, so it looked absent. The exception is a
  `milestone_execution` node, closed by `reconcile-milestone-status` once its
  rollup branch is proven merged.
- **`--push` does not open the PR**, said plainly in its help text.
- `.specyrd/README.md` and `docs/optional-ai-tooling-patterns.md` state exactly
  what `--force` may touch, and which three files are the consumer's with one
  managed block inside.
- `suggested_prompts/` acceptance gates include `digest --check`, and name
  `search`, `history` and `refresh-stubs`.

## [v0.2.1-rc1] - 2026-09-04

First prerelease for v0.2.1. Routed to TestPyPI by `release-publish.yml`.
Smoke install:

    pip install --pre --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.2.1rc1

### Headline (vs v0.1.4)

- **Archive tiers** — `archive`, `deepen-archive`, `restore-archive`,
  `list-archives`, `show-archive`, plus a PM GUI archive drawer. Deep archives
  compress to hashed text capsules and restore byte-for-byte.
- **Roadmap history from git** — `specy-road history` derives per-node
  timelines with an incremental, invalidation-safe cache.
- **Agent context** — `specy-road digest` writes a ~6 KB `roadmap-context.md`
  standing in for hundreds of KB of session output; `specy-road search` is
  ranked SQLite-FTS5 search over sheets, contracts, nodes, summaries and
  archives, returning pointers and snippets rather than file bodies.
- **Briefs cite instead of copying** — only the `shared/` contracts a node's
  sheet chain names under `## References` are inlined. `--all-contracts`
  restores the old behaviour; `--no-history` skips the git-derived section.
- **One project-root resolver** — `--repo-root`, `SPECY_ROAD_REPO_ROOT`,
  `.specyrd/manifest.json`, upward discovery, git root, cwd, in that order, for
  CLI and GUI alike, and `--repo-root --help` finally says so.
- **A codebase-wide simplification pass** (net −640 lines) and a full
  pre-release audit that fixed seven defects and cleared two security
  advisories. See Fixed/Removed below.

### Added

- **Agent context: `specy-road digest` and `specy-road search`.** A long-running
  project generates far more documentation than its roadmap describes, and most
  of the volume is duplicated — on a real 48-node repo, `work/` is 58% of the
  bytes and roughly 70% of it is a copy, because a brief inlines its ancestor
  planning sheets and every `shared/*.md` verbatim and a pr-body re-inlines the
  whole brief. An IDE index built over that returns the same passage from a dozen
  near-identical files, while archived work — the material most likely to be
  settled — has left the live graph entirely.
  - **`specy-road digest`** writes `roadmap-context.md`: one generated,
    git-tracked file with the live outline and rolled-up status, decisions taken,
    open gates, dependencies that were removed, what is archived, and what is
    claimed. About 6 KB for a 48-node roadmap, against the ~800 KB it stands in
    for. `--check` is a CI drift gate, like `export --check`.
  - **`specy-road search`** is ranked, deduplicated search over planning sheets,
    shared contracts, governance docs, roadmap-node prose, implementation
    summaries and archived work. Output is a pointer plus a snippet, never file
    contents, so an agent pulls the rest only if it needs it.
  - **No embeddings, deliberately.** The backend is SQLite FTS5 with BM25 from
    the standard library — no new dependency — with an in-memory fallback for
    builds without FTS5. Vector search brings staleness, privacy and reliability
    problems to a corpus that changes on every commit, and the identifiers people
    search for here (`M1.2`, a codename, a `node_key`) are exactly what lexical
    matching does best.
  - **Context is derived, not generated.** Contextual Retrieval pays an LLM to
    write a per-chunk summary because generic prose has no structure to read.
    Every sheet here already maps to a node, so the context line — id, title,
    type, status, codename, ancestor chain, archive state — is derived: free,
    exact, and unable to drift. It is indexed as its own weighted column, which
    is why "payments backoff" finds a section whose body never says "payments".
  - Ranking fuses BM25 with structural identifier matches via Reciprocal Rank
    Fusion, so `specy-road search M1.2` needs no special code path. Archived hits
    are demoted rather than hidden — often they are the *final* decision.
  - The index at `.specyrd/cache/search-index.sqlite3` is gitignored and
    disposable, rebuilt incrementally from `(mtime, size)` per file and tracking
    the **working tree** rather than `HEAD`, so uncommitted edits are searchable.
    296 chunks, 0.3s cold build, ~9ms per query on the repo above.
  - How much the ignore block removes depends on the repo's `.gitignore`, since
    an index already skips what git ignores. With the shipped scaffold, which
    tracks briefs on purpose, excluding them takes the indexed corpus from
    ~351 KB to ~205 KB (42%) on a 48-node project; a repo that already ignores
    briefs sees little until it starts archiving.
  - **`specyrd init` now maintains a marked block** in `.cursorindexingignore`
    (`roadmap/archive/`, `work/brief-*.md`, `roadmap.md`) and in `.gitignore`
    (`.specyrd/cache/`). Content outside the markers is never touched and
    re-running is a no-op. `.cursorindexingignore` — not `.cursorignore` — because
    it removes files from Cursor's index while leaving them readable when
    referenced; blocking reads would break every path search returns. Claude Code
    gets no read-denials: it builds no index, and deny rules would break the same
    pointers.
  - **Fixes an upgrade gap:** `init project` skips a `.gitignore` that already
    exists, so a repo scaffolded before these caches existed would have shown
    `.specyrd/cache/` as untracked forever. The managed block repairs that.
  - New stubs `specyrd-search`, `specyrd-digest` and the previously missing
    `specyrd-history`, installed for both `pm` and `dev` roles. A test now
    cross-checks the command templates against the install registry, which
    nothing did before — a template with no entry shipped in the wheel and never
    installed.
  - The `##`-section parser is lifted out of `brief_dependency_context` into
    `specy_road.text_sections`, shared with the index; brief output is unchanged.
  - Docs: [`docs/agent-search.md`](docs/agent-search.md).

- **Roadmap history, derived from git.** `specy-road history [NODE_ID]` answers
  how the roadmap got to its current shape: status transitions, dependency edges
  added and later dropped, renumbering, planning-sheet revisions, and archived
  work. Without it an agent re-derives decisions that were already made and
  unmade, and archived subtrees look like work that was never done.
  - **Events are keyed by `node_key`, not `id`.** An `id` is a position in the
    outline and renumbers freely, so an id-keyed history would lose a node's past
    every time a milestone was inserted above it. Renumbering is recorded as an
    ordinary event and the node's story stays continuous across it.
  - An id that several nodes have held, and none holds now, **exits 2 and lists
    the candidates** rather than guessing which node's past to show.
  - **Nothing is committed.** The index is cached at
    `.specyrd/cache/roadmap-history.json` (gitignored; `.specyrd/manifest.json`
    stays tracked) and rebuilt whenever git disagrees with it — a moved `HEAD`
    appends only the new commits, a rewritten history rebuilds, and an
    unrecognised `cache_version` rebuilds, so there is no migration to write.
  - Cost is one `git log --raw` pass plus one long-lived `git cat-file --batch`
    process for the whole history, with parsed chunks memoised by blob SHA.
    Planning-sheet events are free: the flat-`planning/` naming rule puts the
    `node_key` in the filename.
  - The walk follows `--first-parent`, so each step is a state the integration
    branch actually passed through and a merged branch arrives as one step.
    Walking `--no-merges` instead interleaves parallel branches and manufactures
    flip-flop events.
  - `specy-road brief` gains a `## 9. History` section from the same index,
    including archived work on the node's branch of the outline. Suppress it
    with `--no-history`.
  - Docs: [`docs/roadmap-history.md`](docs/roadmap-history.md).

- **Archive completed roadmap subtrees.** Long-running roadmaps accumulate
  finished milestones that keep loading, validating, exporting and rendering
  forever, eventually pushing chunks toward `roadmap_json_chunk_max_lines`.
  `specy-road archive <NODE_ID>` now moves a subtree whose rollup status is
  `Complete` out of the live graph into `roadmap/archive/`, with
  `list-archives`, `show-archive`, and `restore-archive` alongside it, plus
  `archive --auto [--older-than-days N]` to sweep everything finished longer
  than a threshold. This is unrelated to the PM GUI's **Hide Complete** button,
  which remains a pure view filter, and to the legacy destructive
  `archive-node --hard-remove`.
  - The live/archived boundary is `manifest.json`'s existing `includes` list,
    which the roadmap loader already treats as authoritative — archiving needs
    no loader change.
  - **Live nodes may keep depending on archived work.**
    `validate_dependency_ids` would otherwise hard-fail on the dangling
    `node_key`. Rather than rewriting dependency edges, `roadmap/archive/index.json`
    records every archived key and validation accepts it as satisfied
    (archived implies Complete). Live `dependencies` arrays are left untouched,
    which is what makes restore lossless. **That index is not disposable** —
    deleting it turns every such edge into a validation error.
  - Restore replays each node's recorded chunk **and index within that chunk**,
    so an archive/restore round trip leaves no diff, including when the subtree
    shared a chunk with live nodes or spanned several chunks. A chunk the
    archive emptied is recreated and re-added to `includes`.
  - Archived planning sheets land under `roadmap/archive/planning/`, not
    `planning/archive/`: `validate` rejects any subdirectory or nested `.md`
    under `planning/`.
  - Records capture best-effort git provenance (rollup branch, integration
    branch, merge commit, nearest tag, `closed_at`) read from
    `milestone_execution` and existing refs. **No git objects are created.**
  - An active `milestone_execution` blocks archiving its subtree and `--force`
    does not override that, since moving files out from under an in-flight
    rollup would strand the branch.
  - New bundled schema `specy_road/schemas/archive.schema.json`, validated from
    the wheel rather than from `<repo_root>/schemas/`, so adopters pick up new
    archive fields by upgrading the package instead of hand-editing a
    consumer-owned schema. `scripts/verify_wheel_contents.py` and
    `tests/test_package_data_schemas.py` guard that it ships.
  - Docs: [`docs/archiving.md`](docs/archiving.md).

- **Deep archive tier.** `specy-road archive <NODE_ID> --deep` (or
  `deepen-archive <ARCHIVE_ID>` afterwards) folds an archived chunk and its
  planning sheets into a single capsule file,
  `roadmap/archive/deep/<archive_id>.json`, removes the loose files, and leaves
  a standalone `roadmap/archive/refs/<archive_id>.json` naming the nodes and the
  git refs they were delivered on. Deep archives are not browsable in the PM
  GUI; their reference file is.
  - **The capsule is uncompressed text, deliberately.** The tier exists to cut
    file count, not bytes. Git already zlib-compresses and delta-compresses
    blobs, so a compressed archive would be opaque to that — stored in full on
    every change, with `diff`, `blame`, `log -p` and `git grep` all lost on
    content someone would later want to read. Canonical JSON formatting also
    makes the capsule byte-reproducible, which a gzipped tarball could not be
    (gzip headers carry a timestamp; tar headers carry per-file mtime/uid/gid).
  - The index record keeps its `node_keys` and `nodes_summary` through
    deepening, so a deep archive stays listable and keeps satisfying live
    dependencies without opening the capsule.
  - `restore-archive` handles both tiers in one command — on a deep archive it
    unfolds and then restores.
  - **The capsule `sha256` is verified before anything unfolds.** A mismatch is
    refused outright rather than partially restored; the archive stays deep and
    the live roadmap is untouched.

- **Last-worked-on for roadmap nodes, derived from git.** The PM GUI shows a
  **Last worked** column on leaf rows. It is computed from commit dates on
  demand and **never stored**, so an existing repo is fully populated the first
  time it is opened — there is no seeding step, no migration, and no file added
  to the consumer repo.
  - Per node: the last commit touching its planning sheet (precise), falling
    back to its roadmap chunk only when the sheet was never committed. The two
    are not blended — a chunk holds many nodes, so crediting its date to all of
    them would make every sibling look freshly worked whenever one node's
    status changed.
  - Merge commits do not count as a touch, or every node would look freshly
    worked after each integration merge.
  - Reflects **committed work only**, so it is a lower bound; the Dev column
    and `roadmap/registry.yaml` show active claims.
  - One `git log --name-only` walk per roadmap, memoized on `HEAD` (commit
    dates cannot move while `HEAD` is still). Asking git per node is linear in
    node count: ~31s on a 400-node roadmap against ~0.17s for a single walk.
  - `archive --auto` uses the same derived date when a subtree has no
    `milestone_execution.closed_at`, so it now reaches work that never went
    through a rollup.

- **PM GUI archive surface.** An **Archive** toolbar button opens a drawer that
  lists archived subtrees, offers eligible ones, previews a plan before
  committing to it, and restores or deep-archives in one click. Eligibility is
  computed server-side from the same gate the CLI uses, so the drawer never
  offers something `specy-road archive` would refuse. Every write carries the
  usual `X-PM-Gui-Fingerprint` token — archiving moves roadmap files, so a stale
  tab must not be able to fire one.
  - New `pm_gui` preferences under **Settings → Completed work**:
    `auto_hide_completed` (seeds the Hide Complete filter — a **view filter**,
    no files move), `auto_archive_completed` and `auto_archive_after_days`
    (which **do** move files, always bounded by the age threshold).
  - **`Hide Complete` is unchanged.** It remains a pure view filter; the new
    preference only sets its initial state.
  - The outline gains a **Last worked** column on leaf rows, with the exact
    timestamp and the reason in the cell tooltip.

### Fixed

- **The milestone stub template scaffolded JSON that fails `specy-road validate`.**
  `templates/planning-node/milestone-stub.md.template` told PMs to author
  `agentic_checklist` and `execution_subtask`. Both are in
  `validate_self_heal._DEPRECATED_FIELDS` — stripped from chunk files on disk —
  and `roadmap.schema.json` sets `additionalProperties: false`, so following the
  shipped template produced a repository that fails its own validation.
  `docs/roadmap-authoring.md` was worse: it called `agentic_checklist`
  "**Required** when `execution_subtask: agentic`" forty lines above declaring
  it deprecated. The five questions that make a task implementable now live in
  the planning sheet, which is where `specy-road brief` already reads cited
  contracts from.
- **The outline editor refused a gate reparent that `validate` accepts.**
  `validate_roadmap_gates` allows a gate under a vision, phase **or milestone**;
  `roadmap_outline_renumber` allowed only vision or phase, so moving a gate
  under a milestone in the PM GUI was rejected for a shape `validate` has
  accepted since before v0.1.4. Both now read one `NODE_KINDS` table.
  `docs/roadmap-authoring.md` had documented the narrower rule and is corrected
  to match.
- **A deep archive's reference file escaped non-ASCII titles the capsule did
  not.** `archive_deep` rendered the ref file with an inline `json.dumps` that
  had lost `ensure_ascii=False`, so a node titled in Japanese was written as
  `\uXXXX` escapes in `roadmap/archive/refs/*.json` and as UTF-8 in the capsule
  beside it. One `render_canonical_json` now writes both.
- **A missing `roadmap/registry.yaml` raised a traceback in three commands.**
  `finish-this-task`, `mark-implementation-reviewed` and the `feature/rm-*`
  resolver let `FileNotFoundError` reach the user, while four other readers of
  the same file treated absent as empty. All now go through
  `registry_yaml.read_registry`, and a repo with no claims yet reports the real
  problem instead.
- **Archived files no longer trip the roadmap chunk line limit.**
  `validate_roadmap_line_limits` scans every `*.json` under `roadmap/`, so
  `roadmap/archive/` was checked against `roadmap_json_chunk_max_lines` (500).
  Archiving writes a whole subtree into one file and the ledger grows per
  record, so **one archive of a 31-node phase was enough to make `validate`,
  `export --check` and every CRUD command exit 1** — on exactly the repositories
  archiving exists to help, with no way to split the files. `file-limits`
  reported OK throughout, because only the other scanner had been exempted.
- **Archiving an ancestor of a locked milestone is refused.** The milestone
  lock marks a milestone and its descendants, so a root-only check passed when
  archiving an *ancestor* and carried the locked subtree out from under an
  in-flight rollup branch.
- **Archiving the last live subtree is refused.** It would leave
  `manifest.json` with `"includes": []`, which the loader reads as the legacy
  "nodes live in the manifest" layout — a repository that cannot load at all.
- **`restore-archive` validates before destroying the archive.** It previously
  deleted the chunk, planning sheets and ledger record and only then validated,
  so a validation failure destroyed the only copy on the way to reporting the
  error.
- **Dependencies can still be edited on a node that depends on archived work.**
  Every dependency write sends the full set, and the edit path rejected keys
  absent from the live graph — so one archived dependency made a node's
  `dependencies` permanently uneditable from both the CLI and the PM GUI.
- **Archiving a node with an open registry claim is refused.** It used to
  apply fully and only then fail validation (`registry: entry … references
  unknown node_id`), leaving the repository failing `validate` with no hint why
  and stranding the claimant's feature branch. Now caught before anything moves.
- **`specy-road brief` names archived dependencies** instead of reporting "no
  effective dependencies" for a node that visibly lists one.
- **`list-dependencies` labels an archived dependency as archived** rather than
  "missing node_key in roadmap", which pointed the PM at the one edit that
  breaks restore.
- **Last worked is populated when the roadmap is not the git repo root.**
  `git log --name-only` prints repository-relative paths while roadmap paths are
  project-relative, so in a monorepo — or any `SPECY_ROAD_REPO_ROOT` pointing at
  a subdirectory — every lookup missed and the column went silently blank.
- **The outline's drag-drop rows span the full table again.** `TABLE_COLS` was
  left at 5 when the sixth column was added, truncating the root drop zone and
  every gap row.
- **The auto-archive preferences now do something.** `auto_archive_completed`
  and `auto_archive_after_days` were saved and read back but consumed by
  nothing. The Archive drawer now surfaces subtrees past the threshold with a
  one-click action — surfaced, never applied on its own, because archiving
  moves files.

### Changed

- **`bundled_scripts` is a real package.** The scripts imported each other by
  bare module name, which resolved only because eleven modules mutated
  `sys.path` on the way past — `ensure_bundled_scripts_on_path()` at 24 call
  sites, seven hand-rolled equivalents, a `PYTHONPATH` prefix built in
  `cli._run`, another in the test harness, and a pytest `pythonpath` entry.
  They are now imported as `specy_road.bundled_scripts.<name>`, and the CLI runs
  them with `-m` so a child process resolves imports the way its parent did.
  Anything importing these modules by bare name needs the package path.
- **`--repo-root` now documents what it actually does.** Twenty-six parsers
  spelled the flag out by hand and its stated default had drifted four ways
  ("git root or cwd", "git discovery / cwd", "cwd", "current working
  directory"). Every one was wrong once `project_root()` took over resolution.
  One definition, one help string, and it names the real order.
- **Faster where it was repeating itself.** The git-workflow and archive JSON
  schema validators were re-read from the wheel and recompiled on *every* call —
  five times per `finish-this-task`, four per `specy-road archive`.
  `constraints/file-limits.yaml` was parsed twice on adjacent lines to read two
  keys. The PM GUI ran `rev-parse --is-inside-work-tree` five times per payload,
  walked the roadmap twice per fingerprint poll, and loaded the merged graph
  three times per node insert.
- **One project-root resolver, and both layouts work without a flag.** The CLI
  and the PM GUI resolved the project by different rules, and the CLI's was the
  weaker one: `default_user_repo_root` was git-toplevel-or-cwd and never read
  `SPECY_ROAD_REPO_ROOT` at all, although `docs/pm-workflow.md` told people to
  set it. It had no discovery either, so a project living in a subfolder needed
  an explicit `--repo-root` on every single invocation.
  - `runtime_paths.project_root()` is now the single resolver, and both
    surfaces call it. Order: explicit `--repo-root`, then
    `SPECY_ROAD_REPO_ROOT`, then the `project_root` recorded in
    `.specyrd/manifest.json`, then discovery upward from the working directory,
    then the git root, then the working directory.
  - **The layout is recorded, not guessed.** `init project` writes
    `project_root` to the already-tracked `.specyrd/manifest.json`, because a
    repository can contain two roadmaps and a scan would eventually pick the
    wrong one silently. A recorded root that escapes its checkout is ignored.
  - **The git root and the project root are now named apart.** The git root owns
    `.gitignore`, `.cursorindexingignore`, `.claude/` and `.cursor/`; the project
    root owns `roadmap/`, `planning/`, `shared/`, `work/`, `constitution/` and
    `constraints/`. `runtime_paths.project_prefix` bridges them.
  - **Fixed: the ignore blocks broke in a nested layout.** `agent_ignores` wrote
    root-relative entries such as `roadmap/archive/` into files that land at the
    git root, so under a nested project none of them matched and archived
    material silently stayed in the IDE index. Entries are now prefixed.
  - **Fixed: `file-limits` would have enforced nothing in a nested layout.**
    `constraints/file-limits.yaml` is read from the project root, but its
    `applies_to_globs` name the consumer's own source and now resolve against
    the git root. Pointing `--repo-root` at an arbitrary subdirectory still
    scans only that subtree.
  - A parametrized suite runs the real commands in both layouts, from three
    working directories, with no `--repo-root` at all.
- **A brief now inlines only the contracts its node cites.** `specy-road brief`
  globbed all of `shared/` into every brief regardless of the task, so a brief's
  size tracked the repository rather than the work: measured on a repo with
  444 KB of contracts, one leaf task's brief came to 436 KB — roughly 109,000
  tokens — of which the node itself contributed about 3 KB. That is the opposite
  of what `AGENTS.md` asks for on its first line, and unlike a slow command it
  does not degrade, it fails outright at exactly the scale specy-road exists to
  serve.
  - Citations are read from the `## References` section of the node's own
    planning sheet **and every ancestor's** — a section both sheet templates
    already ship and real repos already fill in. `shared/README.md` is always
    inlined as the index, matching the load order `AGENTS.md` already documents.
  - Everything else under `shared/` is listed as a path with its size and a
    `specy-road search --kind shared` pointer. Nothing became unreachable, only
    un-inlined. On a real 48-node repo a brief for an unrelated node went from
    28.7 KB to 8.3 KB, while the node that genuinely cites the large contract
    was unchanged.
  - **`--all-contracts`** restores the previous behaviour exactly.
  - Contract discovery is now recursive, fixing the same bug in the opposite
    direction: the old flat `shared/*.md` glob never saw `shared/<dir>/*.md` at
    all, so a repo that filed contracts in subfolders got none of them.
- **Archive and restore is now net-zero.** Restoring the last archive removes
  `roadmap/archive/` instead of leaving an empty ledger behind for the user to
  explain in review.
- **`file-limits` skips archived material.** `roadmap/archive/**` is added to
  the session-artifact skip list: a scaffold's `**/*.md` glob would otherwise
  keep flagging planning sheets for milestones that shipped years ago, which
  defeats much of the point of archiving.
- **The destructive `archive-node --hard-remove` error message now points at
  `specy-road archive`** for retiring completed work. The path itself lives in
  `specy_road/bundled_scripts/roadmap_crud_delete.py` (split out in v0.1.4) and
  keeps its atomic behavior; the two commands remain unrelated despite the
  similar names.

### Removed

- **`pr_hints` is gone from the `GET /api/roadmap` payload.** It duplicated
  `git_enrichment[<id>].hint_line`, which the PM UI already preferred — the
  client used `pr_hints` only as a tail fallback and carried explicit de-dup
  logic to suppress the overlap. Building it cost a second GitHub/GitLab request
  per registered node, and `hint_line` itself cost a third, re-fetching a PR the
  server already had in hand. Removing it drops **2N forge API calls per roadmap
  load** and fills in `hint_line` for merged and closed PRs, which the old
  `state=open` query never returned.
- **`inherit_git_remote` is gone from the settings API.** The React client
  hardcoded it to `false`; it travelled through a Pydantic field, a route
  handler and a keyword argument whose own docstring said it was ignored, and
  nothing ever read it.
- **The `.specyr/` → `.specyrd/` manifest migration is gone.** `git log -S '".specyr"'`
  over `specy_road/` returns exactly the `v0.1.0-rc1` commit that introduced the
  string as the legacy name to migrate *from*; no tagged release ever wrote
  `.specyr/`.
- **`SPECY_ROAD_SCRIPTS` no longer does anything.** It was honoured by one of
  the eleven places that put `bundled_scripts/` on `sys.path`, so setting it
  produced a half-redirected process.

## [v0.1.4] - 2026-08-31

First stable **v0.1.4** release on **PyPI**. Promotes the work validated in
`v0.1.4-rc1`, `v0.1.4-rc2`, and `v0.1.4-rc3` with no post-rc3 code changes.
Smoke install:

    pip install specy-road==0.1.4

**Adopters upgrading from any earlier version:** if `specy-road init project`
scaffolded your repository before this release, run **`specy-road
refresh-schemas`** once. Repos created from `v0.1.4-rc2` or later should also
ensure `.gitignore` includes the `work/` session-artifact rules from
[`specy_road/templates/project/.gitignore`](specy_road/templates/project/.gitignore).

### Headline (vs v0.1.3)

- **`specy-road grind-session`** — agent-driven task-loop orchestration with
  read-only `--plan` waves/batches for parallel dispatch
  ([docs/grind-session.md](docs/grind-session.md)).
- **`specy-road refresh-schemas`** — refresh consumer `schemas/` from the
  installed toolkit without touching roadmap files.
- **Atomic roadmap mutations** — refused `add-node` / `edit-node` no longer
  leave orphan sheets or half-written chunks; PM GUI routes share the same
  staging.
- **Dependency satisfaction follows rollup status** — a finished phase no
  longer silently blocks downstream leaves.
- **Base-install dev loop works again** — `requests` is a core dependency so
  `do-next-available-task` and `grind-session` run after `pip install specy-road`.
- **Packaging and hygiene** — wheel ships `.gitignore` / `work/.gitkeep`;
  `file-limits` respects `.gitignore` and skips toolkit session artifacts;
  `specy-road --version` works.

See the `v0.1.4-rc1` … `v0.1.4-rc3` sections below for full detail.

## [v0.1.4-rc3] - 2026-08-27

Third release candidate for v0.1.4. Routed to **TestPyPI** by
release-publish.yml. Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.1.4rc3

Closes the three defects an adopter reported after an autonomous grind on
`v0.1.4-rc2`, plus two release blockers the pre-release pass found on top of
them. Every item is a case of specy-road doing damage on the way out of a
*refused* operation, or of two parts of the toolkit disagreeing about what
"complete" means. The analysis behind the adopter items, including the ones
deliberately not changed, is in
[`docs/design-notes/rc2-adopter-feedback-triage.md`](docs/design-notes/rc2-adopter-feedback-triage.md).

**Adopters upgrading from any earlier version:** if `specy-road init project`
scaffolded your repository before this release, run **`specy-road
refresh-schemas`** once. `init project` copies `schemas/` in and never revisits
it, so an older copy rejects output the current CLI legitimately produces
(`type: gate` nodes, the `implementation_review` fields
`mark-implementation-reviewed` writes). `specy-road validate` now warns when it
notices this. Do **not** use `init project --force` for it — that rewrites every
scaffold file, including `roadmap/manifest.json` and your phase chunks.

### Fixed

- **A refused `edit-node` no longer leaves the invalid edit on disk.**
  `edit_node_set_pairs` wrote its chunk and renamed the node's planning sheet
  *before* validating. On rejection it exited 1 and left behind the invalid
  chunk, a deleted sheet and a renamed one, so every later command failed
  validation and a multi-`--set` batch was impossible to reason about. The chunk
  write, any overflow relocation, and the planning-sheet rename are now staged
  in one atomic plan that only lands if the prospective graph validates. Same
  function backs the PM GUI's edit, sibling-reorder, and delete routes.
- **A refused `add-node` no longer leaves an orphan planning sheet.** The chunk
  rollback already worked, but the sheet was scaffolded outside the transaction,
  and an ownerless sheet is a *fatal* validation error — so a rejected add left
  a repo that could not validate at all. The sheet now travels with the chunk.
- **The self-heal pass no longer runs inside a mutation's transaction.** It
  rewrites chunks and renames sheets, and it ran from each mutation's validation
  callback, outside the atomic plan's snapshot. For a task with no codename
  (every PM GUI add) it renamed the just-staged sheet, so the rollback unlinked
  a path that no longer existed and the renamed sheet survived as an orphan.
  Mutations now heal first and validate without healing, and new tasks get their
  codename derived up front on every add path.
- **A finished phase no longer silently blocks everything downstream of it.**
  `roadmap.md`, `brief` and the PM GUI read the F-013 rollup, but dependency
  satisfaction read a parent's own `status` field, which nothing updated when
  its last leaf closed. Downstream leaves became permanently unpickable with no
  error: `validate` said OK, `reconcile-milestone-status` was a no-op (it only
  looks at nodes carrying `milestone_execution`), and rc2 had removed the one
  warning that used to hint at it. `grind-session --plan` disagreed with itself,
  counting such a leaf as ready while leaving it out of every wave. Satisfaction
  now reads the rollup, in `do_next_available` and in the three places
  `session_plan` had reimplemented it.
- **`pip install specy-road` can run the dev loop again.** `do_next_available`
  imports `roadmap_gui_remote` for the MR-rejected pickup tier, that module
  imports `requests` at module scope, and `requests` was declared only in the
  `gui` / `gui-next` / `dev` extras — so `do-next-available-task` and
  `grind-session` died on `ModuleNotFoundError` before printing anything on a
  base install. Reproduced against the published `0.1.4rc2` wheel, so this
  shipped in rc1 and rc2. A new test walks the module-scope import graph from
  every CLI entry script and fails when it reaches a package that is not a base
  dependency.
- **Mutation commands stop printing validation's `OK: roadmap and registry
  validate.` into their own output**, and a refused mutation no longer relabels
  unrelated warnings under its `error:` prefix. Between them, that is what made
  `add-node` look as though it had reported success and failure at once.

### Added

- **`specy-road refresh-schemas`** — updates a consumer repo's `schemas/` from
  the installed toolkit and touches nothing else (`--dry-run` to preview).
  `validate` warns when a consumer schema differs structurally from the bundled
  one; the comparison ignores description text, so rewording is not drift.
- **`finish-this-task` closes rolled-up ancestors** in the same bookkeeping
  commit (`[ok] M9 status -> Complete (all leaf descendants complete)`), so the
  authored graph stops drifting from what every reader computes. Ancestors
  carrying `milestone_execution` are left to the milestone-rollup state machine,
  which closes them only once the rollup branch is proven merged.

### Changed

- **`validate` reports parent status that disagrees with its rollup** again, as
  a warning that names the `edit-node` command to fix it. It never fails: the
  rollup is authoritative for readers *and* for dependency satisfaction. rc2
  removed this warning while leaving satisfaction on own-status, which is what
  made the stall silent.
- **`list-nodes` prints a header and separate `STATUS` / `ROLLUP` columns.** One
  unlabelled column let a parent row contradict `roadmap.md` with no way to tell
  which number was which.
- **The oversized-chunk error names `specy-road rebalance-chunks`**, which
  re-packs chunks and updates the manifest. The old wording ("split or reduce to
  a single node per file") sent adopters off to hand-split JSON.
- **`do-next-available-task -h` documents the two selection rules that read
  backwards without it**: a `Blocked` leaf is promoted to the top of the queue
  rather than skipped (pickup now prints `status: Blocked` on the leaf it hands
  over), and `execution_milestone` is advisory metadata that does not gate
  pickup — a `type: gate` dependency is the enforcing mechanism. The top-level
  usage text also lists `--on-complete`, which existed but was undocumented
  there.

## [v0.1.4-rc2] - 2026-08-21

Second release candidate for v0.1.4. Routed to **TestPyPI** by
release-publish.yml. Smoke install:

    pip install --index-url https://test.pypi.org/simple/ \
                --extra-index-url https://pypi.org/simple/ \
                specy-road==0.1.4rc2

Acts on adopter feedback gathered while running the `v0.1.4-rc1` prerelease on a
real project, plus five further defects the pre-release pass found on top of it.
Almost every item is a case of specy-road tripping over its own output, shipping
an incomplete artifact, or leaving a mode implicit that its own docs call
unusable.

**Adopters upgrading from `v0.1.4-rc1` or earlier:** if `specy-road init project`
scaffolded your repository, it did not write a `.gitignore` (see the packaging
fix below). Copy the rules from
[`specy_road/templates/project/.gitignore`](specy_road/templates/project/.gitignore)
into yours, then `git rm --cached` any `work/prompt-*.md`,
`work/pr-body-*.md`, `work/.on-complete-*.yaml`, or `work/.milestone-session.yaml`
that got committed.

### Fixed

- **`specy-road init project` now scaffolds its `.gitignore` for pip-installed
  users.** `[tool.setuptools.package-data]` covered the template tree with
  `templates/project/**/*`, and those globs are `fnmatch`-style, where `*` does
  not match a leading dot — so `.gitignore` and `work/.gitkeep` were dropped
  from the wheel with no warning. `init project` copies whatever is on disk, so
  an editable checkout scaffolded correctly and only `pip install specy-road`
  users were affected: they got a consumer repo with **no ignore rules at all**
  and started committing `work/prompt-*.md`, `work/.on-complete-*.yaml`,
  `work/.milestone-session.yaml`, and the PR-body snapshot. This is the actual
  origin of the tracked session artifacts reported against `v0.1.4-rc1`. Both
  paths are now declared explicitly, `scripts/verify_wheel_contents.py` asserts
  they are in the built wheel, and a test asserts every template dotfile is
  declared. **Existing consumer repos need the ignore rules added by hand** —
  copy them from `specy_road/templates/project/.gitignore`.
- **`specy-road abort-task-pickup` works immediately after a pickup.** It
  refused whenever `git status --porcelain` was non-empty, and
  `do-next-available-task` always leaves untracked files behind — the brief is
  deliberately not gitignored — so the documented escape hatch failed in its
  most common invocation and the user had to hand-delete the toolkit's own
  output first. The check now skips the untracked `work/` artifacts belonging to
  the pickup being aborted (the ones abort deletes anyway). A modified tracked
  file still blocks, and the error now lists what is dirty.
- **`specy-road file-limits` no longer fails on the toolkit's own output.**
  `finish-this-task` writes `work/pr-body-<NODE>.md` (the F-015 snapshot of the
  brief plus the implementation summary) and cannot delete it, because the
  printed `gh pr create --body-file` command still needs it. It is several
  thousand lines, is matched by the scaffold's `**/*.md` glob, and was not
  ignored — so a default `init project` scaffold failed `file-limits` after its
  first finish. `file-limits` now skips the session artifacts specy-road itself
  writes under `work/` (`brief-`, `prompt-`, `implementation-summary-`,
  `pr-body-`, `.on-complete-`, `.milestone-session.yaml`), the `init project`
  `.gitignore` covers `work/pr-body-*.md`, and `finish-this-task` points repos
  that already track the snapshot at the ignore rule.
- **`specy-road file-limits` respects `.gitignore`.** The scan walked every
  directory outside a hardcoded eight-entry skip list, reporting violations for
  files CI can never see; one adopter repo reported 1,579 untracked violations
  out of 1,610. Inside a git worktree, ignored paths are now skipped. Tracked
  files are still always checked, even when an ignore rule matches them. Use
  `specy-road file-limits --no-respect-gitignore` for the old behavior.
- **A tracked `work/.on-complete-<NODE>.yaml` is now removed properly.** The
  sidecar was unlinked without staging, unlike its brief/prompt/summary
  siblings, so a committed copy left a dirty worktree that the next checkout
  restored. `finish-this-task` now removes it during its bookkeeping phase, so
  a tracked copy is staged into that commit. The other callers (abort, milestone
  rollup, the `on_complete` tail) run after their command's last commit, where
  staging would only leave a dirty index, so they still plainly unlink.
- **`specy-road --version` / `-V` works** (also `specyrd --version`). It
  previously fell through to `unknown command: --version` and exited 2, while
  `specy_road.__version__` resolved correctly.
- **A new phase node gets its own chunk.** A phase has no phase *ancestor*, so
  it bypassed the router's locality pass and landed in whichever chunk had
  room — typically a sibling phase's file. Everything added under it then
  followed it there, so one misrouted phase root pulled its whole subtree into
  a misnamed chunk. `add-node --type phase M2` now creates `phases/M2.json`. An
  explicit `--chunk` hint still wins.

### Changed

- **`specy-road grind-session` refuses to run in `pr` mode.** `pr` never merges
  between cycles, so each finish stays stranded on its feature branch where the
  next pickup — which syncs to the integration branch first — cannot see it.
  `pr` is also the fallback when nothing declares a mode, so an unattended grind
  in a repo whose `git-workflow.yaml` omitted `on_complete` degraded silently.
  The loop now resolves the mode up front and exits 1 with the fix; `--plan`
  stays allowed. `init project` writes `on_complete` explicitly so the mode is
  never implicit.
- **Empty-queue diagnostics name the integration-branch rule.** Pickup syncs to
  the integration branch before selecting, so a node added on an unmerged branch
  is invisible and reads as "no actionable leaves". The diagnostics now say so
  and name the configured branch.

## [v0.1.4-rc1] - 2026-06-07

Release candidate (routes to **TestPyPI**). Adds the agent-driven task-loop
orchestration command **`specy-road grind-session`** (loop + read-only
dependency/wave planner) and makes `roadmap/registry.yaml` writes
yamllint-clean so unattended pickup does not trip a default yamllint
pre-commit hook.

### Added

- **`specy-road grind-session` — agent-driven task-loop orchestration.** A new
  command that wraps the existing primitives (`do-next-available-task` →
  implement → optional `--pre-finish-cmd` → `finish-this-task`) over many leaves
  until a stop condition (`--until` / `--under` / `--max-leaves` / no work). It
  never edits `roadmap/registry.yaml` itself — it shells out to the approved
  commands. Provides stable exit codes (0/1/2/3/4/5), `--json` events, and
  `--implement-mode {manual,hook}` (manual signal file or autonomous
  `--implement-cmd`). See [docs/grind-session.md](docs/grind-session.md).
- **`grind-session --plan` — read-only dependency/wave planner.** Reports ready /
  blocked / active leaves plus dependency **waves** and **parallel batches**
  (with `--json`), so a sub-agent orchestrator can dispatch independent work and
  avoid spawning a sub-agent for a wave whose dependencies are not yet met. Blocked
  leaves carry `waiting_on` (display ids) and a dependency-vs-gate reason.
- **IDE stub `/specyrd-grind-session`.** Installed for the dev role by
  `specyrd init`.

### Changed

- **Registry writes are yamllint-clean.** `roadmap/registry.yaml` is now written
  with indented block sequences (new `specy_road.registry_yaml` helper used by
  pickup, finish, abort, self-heal, and mark-reviewed), so unattended pickup no
  longer trips a default `yamllint` pre-commit hook.
- **Docs:** new [docs/grind-session.md](docs/grind-session.md); pointers from
  `dev-workflow.md` and `README.md`; clarified in `docs/toolkit-development.md`
  and `CLAUDE.md` that WIP→`dev` needs no PR for a solo maintainer (PRs required
  for `dev`→`main`).

## [v0.1.3] - 2026-04-25

Patch release. Publishes the post-`v0.1.2` release-readiness hardening:
the restored pre-release validation runbook, the completed three-app
user-testing pass, and a docs cleanup found by that pass. Routes to
**PyPI** via OIDC trusted publisher.

### Changed

- **Release runbook pre-release validation.** Restores the mandatory
  `WIP/pre-release-checks` branch before any `chore/release-*` branch,
  requires `suggested_prompts/` compliance + cleanup review before fix
  branches, and documents the three-app user-testing harness (ToDo,
  Calculator, personal notes) with PM CLI, dev CLI, and desktop PM GUI
  evidence requirements.
- **Install guide post-PyPI wording.** Removes stale "Stable PyPI
  pending" / TODO prose and makes `pip install specy-road` the primary
  end-user install path.

### Validation

- Completed the restored pre-release validation pass against the
  `v0.1.1..v0.1.2` delta plus current `dev` process-hardening changes.
- Exercised three disposable consumer repos with local bare remotes:
  ToDo, Calculator, and personal notes.
- Ran PM CLI authoring/validation flows, dev CLI pickup/finish/abort
  flows, and desktop PM GUI editing on the moderate Calculator roadmap.

## [v0.1.2] - 2026-04-25

Patch release. Ships the accumulated `WIP/improvements-0-1-2` work
since `v0.1.1`: PM Gantt modal/workspace usability improvements,
local-first roadmap refresh behavior, milestone-gate validation fixes,
task-list layout cleanup, and maintainer workflow documentation updates.
Routes to **PyPI** via OIDC trusted publisher.

### Added

- **Shared document editing from the PM Gantt UI.** Adds the shared
  markdown editor modal plus workspace-file API plumbing so shared docs
  can be opened and edited from the dashboard.
- **Window-like PM Gantt modals.** Task/shared-doc modals can be tiled,
  untiled, minimized, restored, resized from edges/corners, and use more
  of the viewport. The task editor also collapses the planning path block
  by default and tightens title/dependency header layout.
- **Local-first PM Gantt refresh behavior.** Roadmap responses support
  local-first updates and `view_fingerprint` polling so the UI can refresh
  view state without treating unrelated activity as an edit conflict.
- **PM Gantt remote-help affordance.** Adds Git remote help text focused
  on least-privilege PAT setup.

### Changed

- **Maintainer workflow docs.** Agent/docs/rules now clarify that the
  dogfood roadmap is a fixture and that topic work should branch from an
  active `WIP/improvements-x-y-z` line when one is in use.
- **PM Gantt parent-row presentation.** Parent rows use theme-aware grey
  styling and refreshed semantic rollup helpers.

### Fixed

- **Milestone gate validation.** Gates are allowed under milestones again,
  and PM API error text is aligned with the validated contract.
- **PM Gantt modal and task-list layout.** Fixes modal body scrolling,
  minimized dock alignment, the Untile label, and TipTap task-list checkbox
  alignment/CSS selectors; trims now-dead task-list DOM/CSS weight.

### Maintenance

- Refreshes bundled PM Gantt static assets and adds/updates coverage for
  workspace file editing, gate validation, parent status rollups, Gantt bar
  semantics, and `view_fingerprint` refresh behavior.

## [v0.1.1] - 2026-04-22

Patch release. Adds **automatic JSON chunk routing** so PMs and devs no
longer have to pick a chunk file by hand, plus the
**`specy-road rebalance-chunks`** power-user command for deterministic
re-packing. Backward compatible: repos that never overflow are
byte-identical. Includes README polish (post-PyPI install language) and
a small dead-code cleanup. Routes to **PyPI** via OIDC trusted publisher.

### Added

- **Automatic JSON chunk management.** Every roadmap write path
  (`specy-road add-node`, the PM Gantt's add-task action, and
  `edit-node` when growth would overflow) now goes through a
  deterministic chunk router. PMs and devs no longer have to pick a
  chunk file or split full chunks by hand: when the target chunk
  would exceed `roadmap_json_chunk_max_lines`, the router auto-routes
  to the smallest valid chunk in the same phase subtree, then
  anywhere in the manifest, then auto-creates a new chunk whose
  filename is derived from the new node's `node_key`
  (`<base-stem>__<6hex>.json`). Two PMs creating overflow chunks on
  parallel branches therefore never collide on chunk filenames —
  only the manifest gets a clean two-line addition. All chunk +
  manifest writes are snapshotted and rolled back atomically if
  validation rejects the result. `--chunk` on `add-node` is now
  optional (still honored when supplied). Backward compatible:
  repos that never overflow are byte-identical.
  (`feature/automat-json-chunking`)

- **`specy-road rebalance-chunks`** (optional power-user command).
  Re-packs chunks deterministically: groups nodes by phase ancestor
  in tree order, first-fit packs them into chunks of
  `<= roadmap_json_chunk_max_lines`, and applies the result
  atomically through the same plan/rollback machinery. Idempotent
  and not required for routine authoring. Supports `--dry-run`.
  (`feature/automat-json-chunking`)

### Changed

- **Milestone-lock awareness for chunk routing.** `specy-road add-node`
  now refuses to add a child under a parent that lives inside an
  `active` or `pending_mr` milestone subtree (matches the existing
  `cmd_edit` / `cmd_set_gate_status` / API guards — adding new work
  mid-milestone is a silent scope expansion). `specy-road rebalance-chunks`
  refuses with exit 1 when ANY milestone is in-flight (the cross-chunk
  reorganization is functionally a mutation under any locked subtree).
  Both errors point at `specy-road reconcile-milestone-status --apply`.
  (`fix/automat-chunking-finish`)

- **`specy-road add-node` lock-guard centralization.** The duplicated
  `assert_pm_nodes_not_milestone_locked → SystemExit(1)` block in
  `cmd_add` / `cmd_edit` / `cmd_set_gate_status` is consolidated
  into one helper (`_refuse_if_milestone_locked`) so the lock contract
  has one place to maintain. No behavior change for the existing
  guards.

### Fixed

- **`specy-road rebalance-chunks` idempotency** now reports
  `(repo is already balanced; nothing to do)` correctly in **both**
  dry-run and apply paths. Previous behavior fired the no-op message
  only when `plan.chunk_writes` was empty, but `build_pack_plan`
  always populates `chunk_writes` from scratch — so a balanced repo
  printed the per-chunk plan with `(N nodes, unchanged)` markers but
  not the no-op footer. Replaced with a content-equality check
  (`_is_noop_plan`) that compares each staged chunk write against the
  on-disk bytes plus the manifest ordering. Caught by Phase C.2 of
  the v0.1.1 e2e walk.

- **README post-PyPI staleness.** The "Getting started" sentence
  (line 23) still pointed at the clone+editable-install path even
  after v0.1.0 published the package to PyPI. The
  `post_release_readme_cleanup` script swapped the dedicated
  `## Install` block but missed this conversational sentence above
  it. Now reads: "follow `[Install](#install)` and
  `docs/install-and-usage.md` to `pip install specy-road` and run
  `specy-road init project` …"

### Maintenance

- Test suite: 513 → **534 passing** (+19 from the chunk-routing /
  rebalance feature, +2 from the milestone-lock gap audit).
- File-limits: one new override (`roadmap_crud_tests` to 600 lines)
  for `tests/test_roadmap_crud.py` — the 17 tests share helpers and
  splitting would force duplicating `_fixture_repo` / `_run_crud`
  across files. The runbook override (`release_runbook` at 800
  lines) from v0.1.0's Layer 1 is unchanged.
- Removed dead `run_validate()` in `roadmap_crud_ops.py` (its only
  caller was the cmd_add overhaul; the new `cmd_add` validates
  through the chunk router).
- `docs/roadmap-authoring.md` cross-references the chunk router and
  the milestone-lock interaction so the connection is discoverable
  the moment a PM reads about routing.

## [v0.1.0] - 2026-04-22

First **stable release** of `specy-road`. Promotes the work landed
across `v0.1.0-rc1` … `v0.1.0-rc4` plus the post-rc4 milestone-delivery
lifecycle, version-resolution policy, PM-Gantt UX improvements, and a
review-driven graceful-error-handling pass. Tagged `v0.1.0` on `main`;
the `release-publish` workflow routes the wheel to **PyPI** via OIDC.

### Added

- **Milestone delivery lifecycle (`milestone_execution`).** Roadmap
  parents may now carry an executable milestone state written to the
  chunk JSON: **`active`** (rollup branch open, subtree being worked),
  **`pending_mr`** (every structural leaf is `Complete`, awaiting the
  rollup MR), **`closed`** (rollup branch merged into integration,
  parent `status` synced to `Complete`). `start-milestone-session`
  writes the `active` block on the parent chunk so the lock is
  team-visible the moment it is committed. `finish-this-task` on the
  milestone rollup path auto-promotes `active → pending_mr` when the
  last leaf completes.

- **PM subtree lock.** While `milestone_execution.state` is `active`
  or `pending_mr`, both the CLI (`edit-node`, `set-gate-status`) and
  the PM Gantt API (`PATCH /api/nodes/{id}`, `DELETE`,
  `POST /api/outline/{reorder,move}`, `POST /api/nodes/{id}/{indent,outdent}`)
  refuse mutations under that subtree with a clear error / **409
  Conflict** that points the user at `specy-road reconcile-milestone-status`.

- **`specy-road reconcile-milestone-status`** CLI. Dry-run by default;
  `--apply` writes; `--fallback-head-delivery` accepts HEAD as the
  source of truth when remote-tracking refs cannot prove the rollup
  merge (typically: local-only merges or detached integration-branch
  flows). Each per-node application is isolated — one failing parent
  prints a structured warning and the loop continues; under `--apply`
  the script exits non-zero so orchestration can detect partial
  failure.

- **PM Gantt: Tiptap task lists** in the markdown editor with a new
  toolbar button and nested-checkbox CSS for both the editor surface
  and the rendered preview. Constitution modal markdown editors now
  size to content (no more 0-height collapse).

### Changed

- **`specy_road.__version__`** resolution policy: when the package is
  loaded from a tree that contains a sibling `pyproject.toml`
  declaring `name = "specy-road"`, the version is taken from that
  file — so editable checkouts and `specyrd init` stubs match
  `project.version` even when install metadata is stale. If there is
  no such file (e.g. a wheel-only install), use
  `importlib.metadata.version("specy-road")`. Otherwise the sentinel
  `0.0.0+unknown`. The lookup is hardened against a malformed
  `pyproject.toml` (catches `OSError` **and**
  `tomllib.TOMLDecodeError` / `ValueError`); `import specy_road`
  cannot crash on a broken file. Maintainer docs and Cursor rules now
  call out keeping tags, `pyproject.toml`, and `CHANGELOG.md` in
  lockstep.

- **Natural numeric sort for roadmap display ids.** `M1.2 < M1.10`
  (and any nested digit run) on every surface that orders roadmap
  rows: the export `roadmap.md` index, the `list-nodes` CLI, the PM
  Gantt outline, and the optimistic in-browser sort. Python and
  TypeScript implementations share the same key shape so the wire
  ordering matches the in-process ordering exactly.

### Fixed

- **`POST /api/outline/move` with an unknown `node_key`** is once
  again **400** with `unknown node_key '…'`. The
  milestone-lock-guard pre-lookup added during rc4 had regressed it
  to **404**; the original 400 contract (and the test that asserts
  it) is restored.

- **PM API milestone-lock guard** survives a transiently-broken
  roadmap. If `load_roadmap` fails (corrupt chunk, missing manifest,
  unreadable file) inside the lock-check, the route returns **409**
  with a "run `specy-road validate`" hint instead of leaking a bare
  500. The PM UI's transparent retry contract is wired for 4xx; a
  500 used to halt the retry loop.

- **PM Gantt mutation-fingerprint guard** survives an unreadable
  manifest. A corrupt `roadmap/manifest.json` now produces a
  **409** with `{message, error, retryable: false}` from the
  optimistic-concurrency dependency; previously it raised a
  `JSONDecodeError` and surfaced as a 500.

- **`start-milestone-session` re-entry guard.** Running the script a
  second time on a parent already in `active`/`pending_mr` refuses
  cleanly with the documented `reconcile-milestone-status` hint
  instead of silently overwriting the in-flight rollup metadata.

### Maintenance

- File-limits compliance: refactored `register_node_mutations`
  (90 → 13 lines; per-route handlers now live at module level) and
  `reconcile_milestone_status.main` (98 → 30 lines; per-node planner
  + emitter helpers extracted). No behavior change.

- Test suite: 480 → **495 passing**. New coverage for
  `__version__` resolution (×3), PM API milestone lock end-to-end
  (×5), graceful failure modes in lock-guard / fingerprint-guard
  (×4), per-node isolation in `reconcile-milestone-status` (×2),
  `start-milestone-session` re-entry guard (×1). Hardened the
  `_shared_catalog` cache-invalidation test against the
  same-nanosecond rewrite flake observed on fast tmpfs.

- Repo policy: `.cursor/rules/*.mdc` (7 rules) tracked in the
  repository — entry/load order, roadmap+registry discipline,
  do-next-available registry publish, change discipline, PM-Gantt
  ESLint stack, release/version/tag sync, and git-workflow
  management. `CLAUDE.md` is now tracked at the repo root; the
  `.gitignore` carve-out keeps IDE/agent state ignored while the
  policy remains version-controlled.

## [v0.1.0-rc4] - 2026-04-20

Fourth prerelease (TestPyPI). Adds dependency-aware briefs + LLM-review
prompt updates, gate status from the PM GUI + `set-gate-status` CLI,
PM Gantt focus-ring fix, optimistic-UI work for outline mutations,
narrow-fingerprint redesign for the GUI mutation guard (rooted in real
field repros), plus a Dependabot batch for `gui/pm-gantt/` (#40-#45).

### Added

- **Dependency-aware brief + LLM-review prompt.** `specy-road brief`
  now ships a new section, **`## 6. Dependency context (intent of
  upstream work)`**, that inlines each effective dependency's
  `## Intent` block (or `## Why this gate exists` for upstream
  gates) verbatim. Section numbers shift: Touch zones is now `## 7.`
  and Rollup semantics is now `## 8.`. Both LLM-review system
  prompts (feature sheet + gate sheet) are updated to scan section
  6 first and **drop sentences** in the revised planning sheet
  that paraphrase a dep's intent, allowing only a one-line
  clarification under `## Approach` (or `## Decisions and notes`
  for gates) when the dep's own intent doesn't cover something
  specific to this task. Workflow docs (`roadmap-authoring`,
  `dev-workflow`, `pm-workflow`, `pm-llm-review`, the consumer-
  scaffold `AGENTS.md`, and the planning-sheet templates) are
  updated to nudge authors away from duplicating dependency prose
  inside their planning sheets.
  (`feature/dependency-prompt-enhancement`)

- **Gate status from the PM Gantt UI** plus a new
  `specy-road set-gate-status <NODE_ID> --status <STATUS>` CLI for
  driving `type: gate` lifecycle from outside the dashboard.

- PM Gantt: optimistic UI for outline mutations. The dragged row snaps
  to its new position immediately and pulses blue while the server
  write completes; on success the pulse gracefully fades, on failure
  the row reverts and a brief red flash plays. Covers reorder,
  cross-parent move, indent/outdent, dependency-edit save, add-task
  (placeholder row appears with a `…` ID until the server assigns the
  real one), and delete. Visual treatment mirrors the existing
  `governance-pulse` styling on red-outlined header doc buttons,
  recolored to the accent blue. `prefers-reduced-motion` falls back to
  a static blue inset border. (`feature/optimistic-pm-ui`)

- `GET /api/roadmap` and `GET /api/roadmap/fingerprint` now return both
  `fingerprint` (the narrow outline-mutation token, used by mutating
  POSTs as `X-PM-Gui-Fingerprint`) and `view_fingerprint` (the broader
  change-detection token used by the polling refresh hook). Existing
  consumers that read `fingerprint` continue to work unchanged.
  (`fix/drag_and_drop`)

### Changed

- PM GUI mutation guard now validates a **narrow** fingerprint that
  only includes files whose change can actually invalidate the
  requested mutation: `roadmap/manifest.json`, every included roadmap
  chunk file, and `roadmap/registry.yaml`. Activity in `planning/`,
  `constitution/`, `shared/`, `vision.md`, git HEAD, or remote refs no
  longer shifts the token, so noise from IDE autosave, our own agents
  writing planning sheets, background `git fetch` / `merge --ff-only`,
  or files outside the user's window of attention can no longer reject
  a legitimate PM edit. The broad fingerprint is still emitted as
  `view_fingerprint` for the polling refresh hook (informational only —
  never causes 412). (`fix/drag_and_drop`)

- Every 412 from a mutating route still includes `retryable: true` and
  a `current_fingerprint`, so the bundled UI's transparent one-shot
  retry continues to absorb true conflicts (someone else actually
  modified a roadmap chunk) without showing the user a banner.

### Fixed

- PM Gantt drag-and-drop reorder, dependency edits, add/delete, and
  cross-parent move no longer fail with the "Roadmap or workspace
  changed elsewhere" banner. Field-reproduced root causes (both fixed):

  1. **JS Number precision on the fingerprint.** The optimistic-
     concurrency token routinely exceeds `2**53` (it's a sum of
     `mtime_ns` values, ~1e19). The server emitted it as a JSON
     number, so the browser's `JSON.parse` rounded to the nearest
     IEEE 754 `Number` and forwarded a slightly different value back
     as `X-PM-Gui-Fingerprint`. The server's exact int never matched
     → every mutation 412'd. Fix: `GET /api/roadmap`,
     `GET /api/roadmap/fingerprint`, and the 412 detail body now emit
     `fingerprint` (and `view_fingerprint`) as JSON strings; the
     bundled UI parses them as strings, stores as strings, and sends
     verbatim as the header. No precision involved end-to-end.

  2. **`rollup_status` rejected by older consumer schemas.**
     `load_roadmap` annotates each in-memory node with a derived
     `rollup_status` field. The on-disk chunk JSON never carries it,
     but `run_validation` was passing the in-memory document straight
     to schema validation. Older consumer schemas don't list
     `rollup_status` as an allowed property, so post-mutation
     validation rejected the document with "Additional properties
     are not allowed (`rollup_status` was unexpected)". Fix: strip
     derived per-node keys (mirrors `roadmap_chunk_utils._DERIVED_NODE_KEYS`)
     before schema validation.

  Plus: under-the-hood narrow-fingerprint redesign (mutating routes
  guard against only manifest+chunks+registry, not planning/shared/
  vision/git-HEAD) so noise from IDE autosave can no longer reject
  legitimate edits. (`fix/drag_and_drop`)

  Plus: PM Gantt planning markdown focus ring now aligns with the
  editor wrap (`fix(pm-gantt): align planning markdown focus ring
  with editor wrap`).

### Maintenance

- Batched Dependabot updates for `gui/pm-gantt/` (#40-#45):
  `vite` 8.0.8 → 8.0.9, `typescript-eslint` 8.58.2 → 8.59.0,
  `@tiptap/markdown` / `@tiptap/extension-link` / `@tiptap/react` /
  `@tiptap/starter-kit` 3.22.3 → 3.22.4. PM Gantt static assets
  rebuilt; bundle entry chunk 81 KB (well under the 900 KB budget).

## [v0.1.0-rc3] - 2026-04-18

Third prerelease (TestPyPI). CLI polish and roadmap dependency commands.

### Added

- CLI: `list-dependencies`, `set-dependencies` (`--clear` / `--deps`),
  `add-dependency`, and `remove-dependency`, using the same
  `edit_node_set_pairs` / validation path as the PM GUI
  `PATCH /api/nodes/{id}` dependency updates.

### Fixed

- Top-level `specy-road` no longer prints a `CalledProcessError` traceback
  when a pass-through bundled script exits non-zero (for example
  `archive-node` for an unknown id); the child script’s stderr message
  and exit code remain the contract.

### Changed

- Tests: `script_subprocess_env` prepends the repository root on
  `PYTHONPATH` so subprocess invocations of bundled scripts resolve
  `import specy_road` the same way the packaged CLI wrapper does.

## [v0.1.0-rc2] - 2026-04-18

Second prerelease (TestPyPI). Unifies `dev` with `main` for promotion PRs,
rolls up Dependabot bumps (#36), and updates README / install guidance for
stable PyPI vs TestPyPI.

### Changed

- CLI: `specy-road --help` exits 0 so release smoke-install (`set -e`) runs
  `validate` / `export` after `--help`.
- CI workflows: `actions/download-artifact` v8, `actions/github-script` v9,
  `softprops/action-gh-release` v3, `peter-evans/create-pull-request` v8.
- `requirements-ci.txt`: FastAPI 0.136.0.
- `gui/pm-gantt` devDependencies: ESLint patch, TypeScript patch.

### Documentation

- README and `docs/install-and-usage.md`: clarify stable PyPI vs TestPyPI
  prereleases.

## [v0.1.0-rc1] - TBD

First public release candidate. Published to TestPyPI for rehearsal.
v0.1.0 will follow on PyPI once a smoke install / smoke run confirms
the package wheel is correct.

### Added

- Roadmap-first coordination kit: scaffold (`specy-road init project`),
  validate, export, brief, the dev pickup loop
  (`do-next-available-task` / `mark-implementation-reviewed` /
  `finish-this-task`), and the PM Gantt FastAPI + React UI
  (`specy-road gui`).
- Auto-derive codenames from titles (with collision suffix from the
  node UUID); validate self-heals codenames and strips deprecated
  fields. Tasks created via `add-node` are pickup-eligible by
  default. (F-006, F-008)
- Comprehensive `specy-road brief`: a deterministic 7-section
  work-packet that inlines all relevant planning sheets and shared
  contracts so an implementing agent has everything in one document.
  (F-004)
- PR-body snapshot: when finishing a task with `--on-complete pr` (or
  `auto`), `finish-this-task` writes `work/pr-body-<NODE>.md`
  containing the dev-authored implementation summary plus the
  work-packet brief. The printed `gh pr create` / `glab mr create`
  command already references it via `--body-file` /
  `--description-file`. Snapshot semantics: the body does not
  auto-update if the roadmap evolves later. (F-015)
- PR-gating for downstream tasks when `on_complete: pr`: a leaf whose
  dependency has been picked up but whose PR has not yet merged is
  blocked from selection. (F-007)
- Self-heal stale registry claims: if `do-next-available-task` fails
  after registering a claim but before creating the feature branch,
  the claim is auto-rolled-back; if the rollback also fails, a
  structured warning names the node and the recovery command. (F-014)
- Computed ancestor `rollup_status`: a non-leaf is `Complete` only
  when every leaf descendant is. The CLI export, the JSON API, and
  the PM Gantt UI all read the same computed value; the API
  substitutes `status` with `rollup_status` on the wire so the
  prebuilt React bundle shows correct rollups without a rebuild.
  (F-013)
- Auto-stash work/ around the integration-branch registry commit
  (`do-next-available-task` and `mark-implementation-reviewed`) so
  the registry mutation lands alone, not polluted with feature-branch
  artifacts. (F-011)
- Consumer scaffold ships a `.gitignore` covering session-only files.
  (F-011)

### Changed

- `validate` is now a self-healing utility (silent fixes for missing
  codenames + deprecated-field scrubbing); `do-next-available-task`
  runs `validate` before pickup.
- `finish-this-task --on-complete merge` actually merges the feature
  branch into the integration branch and pushes; clear error if the
  integration branch ref is missing rather than a silent fall-through
  to PR instructions. (F-012)
- Touch zones are optional. The brief instructs the implementing
  agent to discover or confirm them via codebase scan if missing.
  (F-009)
- README: pre-release notice + `pip install` from-source steps until
  v0.1.0 ships. (F-001)
- Docs: consolidated three install-overlapping guides into
  `docs/install-and-usage.md` (end-user) and `docs/contributor-guide.md`
  (release process, branching, tagging, contributors). Removed
  `docs/setup.md`. (F-002)

### Removed

- `execution_subtask` and `agentic_checklist` fields. All leaf tasks
  are agentic by design; the schema, CRUD CLI, validate, brief, and
  export no longer reference them. Validate auto-strips them from
  any consumer roadmap that still has them. (F-003, F-007)
- `--no-git` flag from `specy-road sync`. Git with a configured
  remote is a hard dependency; the docs document the local-bare-remote
  pattern for purely-local trials. (F-010)
- `validate`'s warning about missing `origin/main` ref. specy-road
  only cares that `integration_branch` is declared; the rest is the
  user's git hygiene. (F-005)

[Unreleased]: https://github.com/shanevigil/specy-road/compare/v0.2.2...HEAD
[v0.2.2]: https://github.com/shanevigil/specy-road/releases/tag/v0.2.2
[v0.1.3]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.3
[v0.1.2]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.2
[v0.1.1]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.1
[v0.1.0]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.0
[v0.1.0-rc4]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.0-rc4
[v0.1.0-rc3]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.0-rc3
[v0.1.0-rc2]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.0-rc2
[v0.1.0-rc1]: https://github.com/shanevigil/specy-road/releases/tag/v0.1.0-rc1
