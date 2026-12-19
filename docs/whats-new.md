# What's new in specy-road

## Agent quickstart

**Use this doc when:** summarising a release for users, or checking what changed for an adopter upgrading.
**Not for:** the complete change list ([`CHANGELOG.md`](../CHANGELOG.md)) or how to cut a release ([`release-runbook.md`](release-runbook.md)).
**Must know:** one `## specy-road X.Y.Z` section per published version, newest first; *Upgrading* lists the breaking changes and adopter commands.

The curated, user-facing summary of each release: what you can now do, and
what to change when you upgrade. Newest first. For every change, including
fixes and internal work, see the [CHANGELOG](../CHANGELOG.md).

## specy-road 0.3.1

*Released 2026-12-19.*

0.3.1 adds an orchestration harness to specy-road. With it you can put a
crew of frontier coding models to work on your roadmap, such as Claude, Codex
and Grok Build (formerly Cursor), each running through its own CLI harness in its own worktree. You
choose which models implement and which review. specy-road launches them,
keeps track of them while you work, and holds each leaf until its review gate is met.

The release candidates exist to find and fix problems while specy-road is used
on real projects. rc3 through rc6 fixed what that testing turned up: a fresh
project now passes its own checks, landings recover from inherited conflicts,
workers and reviewers launch with explicit permissions and authentication, and
specy-road's writers refuse symlinks instead of following them. rc6 fixes
what the rc5 field reports found: `upgrade` no longer crashes on macOS, Codex
reviewers get a schema they accept, finish in merge mode refuses a leaf claimed
on another branch, and a reviewer's block followed by text is kept, with one
repair turn for a `--run` review. rc67 separates what agents do from what people do: agents review and file a
`pass` or a `block`, and only a person approves. A person's decision is
published to the integration branch, so every clone reads the same answer and
a leaf branch cannot change it. The final adds the fixes found after rc67:
workers claimed on another integration line are no longer reported as
orphaned, `worktree prune` keeps a leaf's local review files, and a Codex
executor in a linked worktree no longer gets write access to all of the shared
`refs/` and `logs/`. Work on the
roadmap continued alongside the testing, and what landed is included in this
release, such as the test evidence the review gate checks for itself, reviewers
that run like workers in read-only mode, commands to restructure the outline
without renumbering the rest of the roadmap, and an orchestration drawer in the
PM GUI.

It's worth upgrading if more than one agent or vendor works in your repo, or
if you want independent review before work lands. The review gate is a
**breaking change**, so read *Upgrading* first. rc5 and rc67 rename several commands (the old names still work in 0.3.1), and
rc5 changes how a `human:` acceptance criterion is met.

### Highlights

- **A review gate before finish.** You choose which models must review a leaf.
  The leaf finishes when the review gate is met at the exact commit being
  landed, a person can settle a shortfall with `approve-implementation`, and a
  milestone gets one full review of its combined change. [Read
  more](orchestration-review.md)
- **Test evidence for reviewers.** `integrity`, `impact` and `review
  red-green` show what a leaf did to the tests, `review check-pre-existing`
  separates old failures from new ones, and a `land` check in `checks:` runs
  your tests on the merge commit before anything is pushed. [Read
  more](orchestration-review.md#test-integrity-in-the-review-packet)
- **Hand a leaf to an agent.** `worker delegate` starts an executor on Claude
  Code, Codex or Grok Build in the leaf's own worktree, and `review delegate`
  starts a reviewer the same way. `worker sync --wait` tells you when either
  one needs you. [Read more](orchestration-workers.md)
- **Shared checkouts stay safe.** Guard hooks for each harness and a
  repository lock stop agents from tripping over each other during pickup and
  finish, and on Linux an opt-in sandbox keeps each worker turn out of
  everything but its own worktree. Model profiles and launch commands come
  from one sourced file, `harness-facts.yaml`. [Read
  more](orchestration-models.md#harness-facts-what-upgrade---only-profiles-renders)
- **Restructure the outline without renumbering everything.** `move-node`,
  `indent`, `outdent` and `group-nodes` change only the ids of what you move.
  `remove-node` deletes a node that never started, `rename-refs` updates notes
  that cite old ids, and `apply` runs a batch of these as one checked change.
  [Read more](roadmap-authoring.md#batch-edits-apply)
- **Brainstorm v2.** Run several rounds of ideas with a panel of models, check
  every quoted source against its page or your own files, record decisions,
  and promote the ideas you keep into the roadmap exactly where you want them.
  [Read more](brainstorming.md)
- **One set of agent rules for every harness.** specy-road's rules now live in
  `.specyrd/AGENTS.md`. Your `AGENTS.md` keeps a short stub with the safety
  rules, `CLAUDE.md` imports the full set, your team's own rules go in
  `.specyrd/AGENTS.team.md`, and a context meter shows how much each harness
  loads. [Read more](install-and-usage.md#agent-rules-agentsmd-and-specyrd)

### Agents review, people decide

[`terminology.md`](terminology.md) is the terms list the toolkit now uses
everywhere: agents review and file a `pass` or a `block`; only people approve or
decline. Ask a person to "take a look" for informal input and to "approve or
decline" for a recorded decision. The installed agent rules tell an agent that
meets an ambiguous term to quote it, ask what the person means and wait, and the
docs, prompts, templates and printed messages were swept to match.

- **`pass` from the first new record.** `review record --verdict pass` writes
  `pass` in the record, its history copy and new agent `Reviewed-by` trailers.
  `--verdict approve` still files a `pass` with one deprecation line (for at
  least two releases or 12 months), and
  historical `approve` records stay readable with their signatures intact.
  `reviews[].verdict` in JSON output and the PM GUI shows `pass` for either
  spelling.
- **Final command names.** A person decides with `approve-implementation`
  (was `mark-implementation-reviewed`, and `review operator-decision
  --decision approve`). A coordinator marks an earned leaf with
  `finish-this-task --delegated-mark-for-closure` (was
  `mark-implementation-reviewed --yes`) and closes an earned milestone with
  `finish-this-task --delegated-close MILESTONE_ID`. `review accept-policy`,
  `review defer` and `review operator-decision --decision accept-with-limits`
  are now `decisions accept-policy`, `decisions accept-deferral` and
  `decisions apply-rule`. The old names print one deprecation line and stay
  callable through at least the later of two more minor releases and 12 months
  ([full table](upgrading.md#review-and-decision-command-names)).
- **Hand-filed agent evidence.** `review record --filed-by-hand` (was
  `--human-filed`) records that a person filed an eligible agent's notes; the
  record stores `filed_by_hand`. It counts only when signed or under
  `policy.count_unsigned_hand_filed_evidence` (was
  `policy.count_human_filed_reviews`). A person's own decision contributes zero
  agent votes.
- **Upgrade before the first `pass`.** Upgrade every checkout and worker that
  files reviews, evaluates the gate, marks or finishes a leaf before the first
  `pass` record is written: an older specy-road rejects a `pass` record. If an
  evaluator is later reverted to an older version, it can miss the passing
  reviews, reopen a gate and refuse to mark or finish; restore the upgraded
  evaluator before using that checkout for a gate decision
  ([Upgrading](upgrading.md#upgrade-review-participants-before-filing-a-pass)).

### Review gate and hand-offs

An executor writes a READY hand-off with `specy-road ready`; `review packet`
assembles the brief, diff (capped, with generated files listed by size), test
integrity and tests at risk; reviewers in fresh sessions record verdicts; the
gate counts them against `roadmap/orchestration.yaml` as committed on the
integration branch (`/specyrd-claim` claims through
`do-next-available-task --under <NODE_ID>`, so the claim pins that policy in
its `Review-policy:` trailer). Pickup on a branch other than the trusted
integration branch refuses when that branch's committed review rules differ,
and names each difference. `review status` says who can still supply a missing
passing review, small fix rounds get a delta packet, and a leaf that cannot meet a
criterion without weakening a test records `blocked_on` instead. A person approves over a shortfall or a reviewer's block with
`approve-implementation`, from any checkout of the project; the decision is
published on the integration branch. Only a person's receipt from
`decisions accept-deferral` defers a reviewer's block. Agents file `pass` or
`block`; only people approve.

    specy-road review packet M1.2 && specy-road integrity M1.2; specy-road review status M1.2

### Restructuring the outline

A move changes only the moved subtree's ids, so ids cited in sheets and notes
stay true; `--id` or `--fill-gaps` picks the new id, and
`--renumber-outline` keeps the old whole-tree renumber. `group-nodes` puts
siblings under a new parent in one transaction, `remove-node` names every
blocker before it deletes anything, and `validate` refuses a dependency cycle
made through an inherited group dependency.

    specy-road group-nodes --into-new M3.5 --title "Export" M3.1 M3.2 --rewrite-refs

### Workers

Pick a leaf up into its own worktree, delegate it, keep working, and check in
when you like. Failed and stalled workers resume, `worker recover` restarts a
stalled one in its own session, follow-ups queue behind a running turn,
`worker timeline` and `worker usage` show where the time and tokens went, and
`chore` runs worker work that has no roadmap leaf. Grok Build workers launch
with `--sandbox enabled` and without `--force` unless the roster sets `cursor_force`
(Grok Build's own sandbox was confirmed only where it was checked; the outer worker
sandbox is what refuses writes outside the worktree); Claude Code
workers and reviewers check authentication before launch, so a subscription
login works; `finish-this-task` resolves roadmap conflicts a branch only
inherited and undoes its bookkeeping when a landing fails. On Linux,
`worker_sandbox: bwrap` in `roadmap/git-workflow.yaml` runs each unattended
turn read-only outside the leaf's worktree, with your SSH and GitHub
credentials hidden. A Codex executor in a linked worktree gets write access
to its leaf branch's ref directory under `refs/heads`, not to all of the
shared `refs/` and `logs/`; sibling branches in that directory stay writable
([what it can still write](orchestration-workers.md)). A
coordinator judges each held worker against the integration branch it was
claimed on, so a worker on another line is not reported as orphaned or
ended by `worker terminate --orphaned`.

    specy-road do-next-available-task --worktree && specy-road worker delegate M1.2 --model claude-opus-5.5

### Models, roster and prompts

`init project` scaffolds model profiles, a roster and `harness-facts.yaml`.
`orchestrate plan` suggests a model for each ready leaf, which you can
accept or change (strong reviewers for high-risk zones, routing preferences
from the decisions ledger); `prompt` writes the
role prompt with the model's rules, the project's review lessons and
per-role effort applied; `upgrade --only profiles --capture` classifies a
harness upgrade before you trust it. `models roster` writes roster entries for
the models you name, and `orchestrate plan --roster-from-worktree` tries a
roster before it lands. `policy.max_fix_rounds` and `decisions accept-deferral` move
findings of a new input class to a follow-up leaf instead of another fix round.

    specy-road orchestrate plan

### Shared checkouts and worktrees

`session start` records who is working where; `session guard` plugs into
Claude Code, Codex and Grok Build hooks and refuses destructive git while another
session is live. `env_setup` and `nested_repos` make a fresh leaf worktree
usable. `finish-this-task` refuses a branch that changes a harness's settings
or hooks, a policy file or a shell startup file unless a touch zone names that
exact path. `doctor` lists what the task loop left behind and `doctor --prune`
removes it; `worktree prune` retires one worktree only when nothing would be
lost, and first copies the leaf's local review files to
`work/reviews/<ID>/recovered/`. When finish lands a leaf from a linked
worktree, its last line names `specy-road worktree prune <ID>` instead of
`git switch`, which fails while another checkout holds the integration branch.
A linked worktree of your own repository is
not a sibling repository: `validate`, READY, REVIEW and the gate treat only
independent repositories under the project root as siblings, and the
`validate` warning lists exactly the ones git does not ignore (honouring a
final `!` re-include), while review evidence still records every independent
repository, ignored or not.

    specy-road worktree prune M1.2

### Orchestration in the PM GUI

The header's **Orchestration** drawer shows each leaf's claim, workers,
worktrees, READY commit, review verdicts and holds, and the outline shows one
status badge per leaf. The drawer is read-only: its buttons copy the matching
`worker` or `review status` command. The **Status** window shows the same goal
report as `grind-session --status`, and lets you answer an open decision or
approve a claimed leaf over a reviewer's block, with a code `specy-road gui`
prints when it starts.

    specy-road grind-session --status --under M3

### Brainstorm v2

Round 1 diverges without anchoring on the roadmap; later rounds and panel
shards widen it; `verify` checks each quote on its page or in your repository;
converge clusters ideas with critics; `decide` records a policy; `promote`
lands nodes by cluster, by plan file or under the parent you name, with the
converge judgement on each sheet.

    specy-road brainstorm start --topic "Offline notes" --under M3 --rounds 2

### Decisions and research

Open questions for a human live in `roadmap/decisions.yaml`, each
self-contained with a default if unanswered; the coordinator prompt reads
them. A `human:` acceptance criterion is met only when a person closes its
`human-action` entry, at their own terminal or in the PM GUI. `research/`
tracks deep-research topics with a cadence, and `validate` says when one is
due.

    specy-road decisions list

### Upgrading from 0.2.x

- **The review gate.** New projects scaffold with it on
  (`require_implementation_review_before_finish: true` in
  `roadmap/git-workflow.yaml`); where it is on, a leaf lands only once agent
  reviews meet the policy or a person decides with `approve-implementation`,
  and `finish-this-task --delegated-mark-for-closure` never creates a review. Unattended loops must
  record an independent review first, or turn the gate off on the
  integration branch.
- **The two gate settings must agree.** `validate` and `doctor` now exit 1
  when `roadmap/orchestration.yaml` requires reviewers but the switch above is
  off. Fix: set the switch to `true`, or remove `orchestration.yaml`.
- **Milestones need a full review** (`policy.milestone_full_review`, default
  on): a milestone's rollup stays In Progress until a review of its combined
  change passes and `finish-this-task --delegated-close <MILESTONE_ID>` (or a
  person's `approve-implementation <MILESTONE_ID>`) closes it.
  Set the key to `false` on the integration branch to keep the old rollup.
- **Passing review notes have a form.** `review record` refuses a passing review that
  describes a defect without `not a defect because <reason>` on the same
  line. Reviewer prompts say how; records already filed are not re-checked.
- **`finish-this-task` re-checks the gate at the current commit**; a 0.2.x
  registry stamp with no review record needs a fresh mark
  (`finish-this-task --delegated-mark-for-closure`) or a person's decision.
  Only a bookkeeping-only commit (planning sheet, implementation summary,
  review files) keeps earlier passing reviews.
- **The policy comes from the integration branch**, named by the remote's
  default branch. If your clone has no `origin/HEAD`, run
  `git remote set-head origin --auto`, or the gate stays shut.
- **One claim per checkout.** `do-next-available-task` refuses a second claim
  in a checkout that already holds one (exit 6); finish or abort it, or pass
  `--allow-second-claim`. Use `--worktree` to run several leaves from one
  main checkout.
- **`review record`** refuses `--model human` and models not in the roster.
- **Agent rules move out of `AGENTS.md`.** The first `upgrade` replaces the
  old specy-road block in `AGENTS.md` (and in an existing `CLAUDE.md`) with a
  stub, writes `.specyrd/AGENTS.md` and `.specyrd/AGENTS.team.md`, and prints a
  `migration:` line. Text outside the markers is kept; anything you added
  inside the old markers is replaced, so move it to `.specyrd/AGENTS.team.md`
  (check `git diff`). Commit the two new files.
- Then run, once per repo: `specy-road upgrade --prune`. It refreshes
  schemas (new policy keys, `planned_test_changes`, `decisions.schema.json`,
  `harness-facts.schema.json`, the git-workflow keys `checks`,
  `track_worker_logs`, `nested_repos`, `env_setup`), the profiles you lack,
  skills and the managed blocks (the `.gitignore` block now ignores all of
  `work/` except its scaffold files), deletes the pre-0.3 command stubs and
  stray skill copies, and validates. `harness-facts.yaml` and the captures
  ship with `init project`; `upgrade --only profiles --check` reads the
  toolkit's copy, so an existing repo needs nothing more. Add
  `constraints/review-lessons.md` with `specy-road decisions add --kind lesson`
  when you want it, and `specyrd init --install-orchestration-hooks` for the
  per-harness guard hooks. See
  [Upgrading from 0.2.x](install-and-usage.md#upgrading-from-02x).

- **From rc6 to rc67:**
  - **Upgrade every checkout before the first new review.** Reviews are now
    filed as `pass` or `block`, and an older specy-road rejects a `pass`
    record. Upgrade each checkout and worker that files, evaluates or finishes
    reviews first. JSON consumers of `reviews[].verdict` see `pass` for old
    `approve` records too
    ([Upgrading](upgrading.md#upgrade-review-participants-before-filing-a-pass)).
  - **New command names.** A person approves with `approve-implementation`
    (was `mark-implementation-reviewed`). An earned stamp is
    `finish-this-task --delegated-mark-for-closure` (was
    `mark-implementation-reviewed --yes`; it is the mark step only, merges and
    pushes nothing, and ends with a `NOT LANDED YET` line: run plain
    `finish-this-task` to land the leaf), and an earned milestone is closed
    with `finish-this-task --delegated-close MILESTONE_ID`. `review
    accept-policy` and `review defer` are now `decisions accept-policy` and
    `decisions accept-deferral`. The old names still work and print one
    deprecation line; set `SPECY_ROAD_SILENCE_DEPRECATIONS=1` to hide it.
    They stay callable through at least the later of two more minor releases
    and 12 months
    ([full table](upgrading.md#review-and-decision-command-names)).
  - **A person's roster entry no longer counts as a review.** People decide
    with `approve-implementation`. A project with no agent reviewers settles a
    plain leaf's shortfall with one `accept`.
  - **Renamed hand-filing option and key.** `review record --filed-by-hand`
    replaces `--human-filed`, and `policy.count_unsigned_hand_filed_evidence`
    replaces `policy.count_human_filed_reviews`. The old spellings work until
    the release after 0.3.1.
  - **Publish the refreshed decisions schema.** A full `specy-road upgrade`
    refreshes `schemas/decisions.schema.json` with the other schemas;
    `specy-road upgrade --only schemas` refreshes the schemas alone. Check the
    schema and commit it on the integration branch, so the gate can read
    published decisions there.
  - **In-flight leaves that cover a sibling repository need fresh reviews.**
    A passing review recorded by an older version does not name the checkout
    the reviewer read, so it no longer counts for a leaf whose touch zones
    cover a sibling repository. Re-review from a checkout that contains the
    sibling
    ([Upgrading](upgrading.md#re-review-in-flight-leaves-that-cover-a-sibling-repository)).
  - **Review-block deferrals recorded before this release need a person
    again.** Deferrals recorded by an older version no longer settle blocks
    on their own. After upgrading, a person reconfirms each one with
    `specy-road decisions accept-deferral <ID> --rca <file>`; until then those
    blocks count again
    ([Upgrading](upgrading.md#reconfirm-an-older-review-deferral)).
  - **Implementation summaries hidden by rc6.** `specy-road upgrade` restores
    them under `implementation_summary: commit` and names the changed ignore
    patterns and a count of the existing summaries for current leaves;
    `--verbose` lists the paths
    ([Upgrading](upgrading.md#recover-implementation-summaries-after-rc6)).
  - **Questions written on a leaf branch by an older version.** Move them with
    `finish-this-task --migrate-open-questions --repo-root ABSOLUTE_LEAF`
    ([git workflow](git-workflow.md)).
  - **Flagged models need an opt-in.** A roster entry whose model has a
    recorded guidance bypass is skipped by `orchestrate plan` and refused by
    `worker delegate` unless `allow_guidance_bypass_model: true` is committed
    on it ([workers](orchestration-workers.md#models-observed-to-bypass-the-guidance-allow_guidance_bypass_model)).
  - **Review rules that can hold a leaf after upgrading.** Read what each one
    requires: the
    [review contract](orchestration-review.md#when-a-criterion-needs-an-owner-decision)
    on the integration branch,
    [strict reruns](upgrading.md#upgrade-before-filing-classified-command-evidence),
    the [policy pinned at claim](orchestration-review.md#review-policy-pinned-at-claim)
    and [where a decision must be published](orchestration-review.md#operator-decision).
  - Then run `specy-road upgrade` to refresh the agent guidance and managed
    blocks.

- **From rc5 to rc6:**
  - **`finish-this-task` in merge mode refuses a leaf claimed on another
    branch.** When the leaf was registered against a branch other than the
    configured integration branch, finish exits before its bookkeeping
    commit. To land it, re-run with
    `SPECY_ROAD_INTEGRATION_BRANCH=<that branch>` or use
    `--on-complete pr`.
  - **A hand-maintained `CLAUDE.md`.** Set `"claude_md_block": "none"` in the
    git root's `.specyrd/manifest.json`, and `upgrade` leaves its managed
    block alone.
  - **`registry-prune` is not deprecated after all.** `doctor --prune` leaves
    a stale registry row whose leaf is not Complete and names
    `registry-prune --remove` for it.

- **From rc4 to rc5:**
  - **A `human:` acceptance criterion needs a person's decision.** A
    planning-sheet `A#:` line no longer counts: `finish-this-task` refuses the
    leaf and names the undecided criteria. Fix: open one with
    `specy-road decisions add <NODE> --kind human-action --criterion A#
    --summary "<question>"`; a person then closes it with `decisions close` at
    their own terminal, or answers it in the PM GUI's Status window. An agent
    cannot close it
    ([acceptance criteria](roadmap-authoring.md)).
  - **Steering files need an exact touch zone.** `finish-this-task` refuses a
    branch that changes harness settings or hooks (under `.claude/`, `.codex/`
    or `.cursor/`), `roadmap/orchestration.yaml`, `roadmap/git-workflow.yaml`
    or a shell startup file, unless a touch zone names that exact path; a
    directory or glob zone does not count. Fix: add the exact path to the
    leaf's touch zones with `edit-node` and have an independent agent review it, or make the change
    on the integration branch
    ([steering files](orchestration-steering-files.md)).
  - **Symlinks are refused, not followed.** A command that writes a path with
    any symlink on it now stops with exit 1, including an in-repository link
    at `roadmap.md` or `roadmap-context.md` and a skills directory linked
    anywhere other than `.claude/skills -> ../.agents/skills` or
    `.agents/skills -> ../.claude/skills`. Fix: replace the link with a real
    file or directory, or with one of those two skills links.
  - **`ready` needs committed work.** `specy-road ready` refuses when the
    branch has no committed change inside the leaf's touch zones, or when an
    in-zone path has uncommitted changes. Fix: commit the work first.
  - **`review record` refuses an empty or copied notes body.** Fix: put the
    reviewer's own notes in the body below the front matter.
  - **Local roster entries that change a launch** (`preflight`,
    `channels.cli_resume`, `harness_bin` or `cursor_force: true` in a
    `roster_add` entry) are refused unless that file sets
    `allow_local_cli: true`. Fix: set it, or commit the entry to the roster.
  - **`doctor --prune` is the one cleanup command, and it never deletes an
    unmerged branch.** The old `doctor --fix` deleted an unclaimed, unmerged
    branch when you confirmed; `doctor --prune` lists it with its commit count
    and leaves it. Fix: delete such a branch with git once you are sure.
    `--kind branches|worktrees|registry|stashes` narrows the listing.
  - **`work/` is ignored as a whole.** The managed `.gitignore` block ignores
    everything under `work/` except `work/README.md`, `work/.gitkeep` and the
    top-level `work/*.template.md` files. Files you already track there stay
    tracked; `upgrade` lists them and prints a `git rm --cached` command
    without running it. That command never names a committed implementation
    summary (active or archived) or, under `track_worker_logs: events` or
    `full`, a tracked worker log: those are listed as retained, and when every
    match is retained no command is printed. A longer list ends with
    `git ls-files -ci --exclude-standard`, a read-only inventory that may
    include those protected paths. Fix: re-include anything you want in git
    after the block, for example `!work/worker-logs/` when you use
    `track_worker_logs`.
  - **New projects keep implementation summaries local**
    (`implementation_summary: local` in a fresh scaffold): the review packet
    reads the summary from the leaf's worktree, so a reviewer in another clone
    does not see it. With the setting omitted or explicitly `commit` (existing
    projects), the managed `.gitignore` block keeps the active and archived
    summary paths addable, pickup asks the executor to commit the summary by
    explicit path, and finish archives it. If a rule of your own still ignores
    a summary path, `validate` prints a notice naming the path, Git's deciding
    `source:line:pattern` and the repair (the lines to add after that rule, or
    `upgrade --only stubs` when the managed block decides); explicit `local`
    stays quiet. A conflict on the active summary means executor prompts ask
    for a local summary; an archive-only conflict keeps the commit prompt, and
    normal finish cleanup can then remove the tracked active summary without
    archiving it.
  - **Renamed commands.** The old names still work in 0.3.1, print one line
    naming the replacement, and are removed in the release after it:
    - `doctor --fix`, `branches prune` and
      `grind-session --delete-merged-branches` -> `doctor --prune` (with
      `--kind branches`); `registry-prune` stays: `doctor --prune` leaves a
      stale registry row whose leaf is not Complete and names
      `registry-prune --remove` for it;
    - `refresh-stubs`, `refresh-schemas` and `refresh-profiles` ->
      `upgrade --only stubs|schemas|profiles`; `update` -> `self-update`;
    - `handoff status` and `review list` -> `review status`; `review-packet`
      -> `review packet`; `lessons add|list` ->
      `decisions add|list --kind lesson`;
    - `start-milestone-session`, `reconcile-milestone-status` and
      `open-milestone-pr` -> `milestone start|status|pr`;
      `scaffold-planning` and `author-approach` ->
      `planning scaffold|approach`; `archive-node --hard-remove` ->
      `archive --hard-remove`.
  - **One `checks:` block.** In `roadmap/git-workflow.yaml`, `baseline_cmd`,
    `land_check_cmd` and `verify_cmd` become `checks:` entries with
    `when: baseline`, `land` or `prompt` (a new `ready` stage runs inside
    `specy-road ready`), and the `grind_session_*` keys move under `grind:`
    (for example `grind.max_empty_retries`). The old keys still work in 0.3.1;
    `validate` prints a notice and `upgrade` rewrites them
    ([checks](git-workflow.md#checks-checks)).
  - **The `[gui-next]` extra is now `[gui]`** with the same dependencies;
    `pip install "specy-road[gui-next]"` still works in 0.3.1.
  - **`upgrade` prints one report** in four sections (`== files added or
    changed`, `== schema refreshes`, `== profile refreshes`, `== notices`)
    instead of one heading per step. Update any script that reads the old
    headings.
  - The bundled Codex profiles leave `multi_agent` and `goals` on and pass the
    prompt on standard input.
  - Run `specy-road upgrade`. It refreshes the schemas (for the new keys such
    as `checks`, `worker_sandbox`, the decisions ledger's `criterion`,
    `decided_by` and `channel`, and the READY hand-off's `fix_of`), rewrites the
    old `git-workflow.yaml` keys, the managed `.gitignore` block and your
    profile copies. See [Upgrading](upgrading.md).

- **From rc3 to rc4:**
  - `move-node` changes only the moved subtree's ids; pass
    `--renumber-outline` for the old whole-outline renumber.
  - `upgrade --only profiles` (and so `upgrade`) adds only the profiles your
    roster names; `--profiles all` adds every bundled one.
  - Reviewer runs are read-only: a reviewer that writes files (caches, build
    output, its own `REVIEW-*.md`) now fails, and a custom reviewer command
    must print the review record as JSON
    ([reviewer output](orchestration-reviewer-output.md)). A reviewer entry
    with no resolvable model needs `harness_model` or `routing: dynamic`.
  - Converging review loops are no longer escalated to root-cause analysis;
    `policy.escalate_when_converging: true` restores that.
  - Grok Build workers no longer get `--force`. Where Grok Build's sandbox cannot
    start (Ubuntu 24.04's AppArmor default), fix the host or set
    `cursor_force: true` on the roster entry
    ([Grok Build permissions](orchestration-workers.md)).
  - `validate` refuses a dependency cycle through inherited group
    dependencies; `remove-dependency` on a dependency the node does not list
    exits 1; explicit codenames over 64 characters are refused.
  - `review record` checks the caller against the agent’s roster entry. A person filing
    that agent’s notes from a plain terminal adds `--filed-by-hand "<who and why>"`, and the
    gate checks the signature when present. Unsigned evidence counts only if the integration
    branch allows unsigned reviews and sets `policy.count_unsigned_hand_filed_evidence: true`
    ([who may file](orchestration-review.md#who-may-file-a-review-record)).
  - A leaf's review policy is pinned when it is claimed. If who may review,
    what evidence counts or how many passing reviews are required changes on
    the integration branch after the claim, the gate stays shut until a person
    runs `specy-road decisions accept-policy <ID>` in a terminal, or the leaf
    is re-claimed; a scheduling-only edit (capacity, a paused reviewer) keeps
    the claim
    ([policy pin](orchestration-review.md#review-policy-pinned-at-claim)).
  - `session end` ends only your own session; ending another agent's live
    session needs `--force` from a terminal.
  - PM GUI Publish refuses when the repository has no git remote; add one
    first.
  - Run `specy-road upgrade`. It refreshes the schemas (for the new optional
    keys such as `max_fix_rounds`, `escalate_when_converging`,
    `count_unsigned_hand_filed_evidence`, `cursor_force` and `harness_bin`) and
    regenerates a drifted `roadmap-context.md` (and a tracked `roadmap.md`),
    so `digest --check` passes without a separate step.
    See [Upgrading](upgrading.md).

### Removed

- The generic copy-paste prompts (`cleanup_prompts.md`,
  `compliance_prompts.md`, `features_changes_debuging_prompts.md`,
  `optional-agent-review-prompts.md`): use your harness's built-in review,
  cleanup and security skills; roadmap review lives in `orchestration.md`.

### Known limitations in 0.3.1

- **Symlinks.** specy-road's writers refuse any symlink on the path they
  write, inside the repository or out of it. On Windows, which has no
  directory descriptors, a link swapped in between that check and the write is
  caught only by a re-check just before the write.
- **The composer-2.5 exclusion** applies only while `policy.signed_reviews` is
  on, and it reads the roster and profiles as written: a model launched from
  inside a script, a wrapper or an environment variable is not seen.
- **`upgrade` reads your own git config in the checkout.** A real run drops
  your `GIT_*` environment variables and isolates its planning copy, but its
  git calls in the checkout still read your global and system git config, as
  any git command there does.
- The review gate is cooperative attestation unless you require signed
  reviews: someone who can run commands in the clone that finishes (for
  example retarget `origin/HEAD`) can change what the gate reads.
  `finish-this-task` refuses an unreviewed change to the files that steer
  harnesses and specy-road, but a change inside an exact touch zone lands
  once the gate passes.
- The review policy pin, READY authorship and the caller check on
  `review record` are honour-system: an agent that edits those files or sets a
  harness marker can get past them. Someone who can publish to the integration
  branch can record a schema-valid decision there. `signed_reviews` is the
  strong check.
- `worker terminate` cannot reach a process the harness started that was
  already re-parented to init before terminate ran.
- The brainstorm skill's "start is the single first call" is wording only;
  the CLI does not enforce it.
- The guard errs towards refusing: `echo git stash` is refused while
  another session is live.
- A landing that has reached only the local integration branch keeps its
  worker's slot until the remote is fetched up to it.
- PM GUI: after changing the LLM key, *Test LLM* can report the old key's
  result until the server restarts; stopping `specy-road gui` can leave its
  server process on the port.
- The worker and brainstorm scenarios of the sandbox runbook (sections 5 and
  6) were rehearsed on a development machine, not on a clean guest. Of the
  other sections, only the steps that need no harness ran on a clean guest,
  and some of those only in part. Treat `worker delegate` and brainstorm on a
  fresh install as untested in this release.
- **PM GUI test routes.** Three settings test actions accept requests without
  the GUI's write header. While the GUI runs, a web page open in the same
  browser could make it send a stored token to an address of the page's
  choosing. Run the GUI only while you are not browsing untrusted sites, or
  keep tokens in environment variables rather than GUI settings.
- **The Linux worker sandbox leaves the user session bus reachable.** A
  harness inside it can ask the user service manager to start a command
  outside the sandbox. Treat the sandbox as a guard against mistakes, not as
  containment of a hostile agent.

Full list of changes: [CHANGELOG](../CHANGELOG.md#v031---2026-12-19).
