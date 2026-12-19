# Orchestration: roles, hand-offs, and the review gate

Use the [terminology glossary](terminology.md) when describing agent findings or asking a person for a decision.

## Agent quickstart

**Use this doc when:** you coordinate, execute or review a roadmap leaf and need the hand-off files, the review gate, or the rules for sharing one checkout.
**Not for:** choosing models or launching a leaf on another harness — [`orchestration-models.md`](orchestration-models.md) and [`orchestration-workers.md`](orchestration-workers.md).

**Must know without reading on:**
- The executor never reviews its own leaf, and the coordinator's own session is never a reviewer; every review record attests this and the gate checks it. People decide whether to accept a leaf through an operator decision. A historical human record contributes zero passing reviews.
- A review is a file under `work/reviews/<NODE_ID>/` bound to one commit; any later commit (other than one touching only `roadmap/registry.yaml`) makes it stale.
- Order: `specy-road review packet <NODE_ID>` → `specy-road review record <NODE_ID> --model <roster id> --verdict pass|block --file notes.md` → `specy-road finish-this-task --delegated-mark-for-closure`. The packet header and `review status` report a trial merge (`git merge-tree`, nothing checked out) of the integration branch into the leaf's branch: a conflict on any path outside `work/`, `roadmap/`, `planning/`, `roadmap.md` and `roadmap-context.md` means the executor merges and resolves before reviewers run, and `finish-this-task --delegated-mark-for-closure` and `finish-this-task` refuse, before any bookkeeping commit, until it is resolved. The integration ref is the remote-tracking one as last fetched, else the local branch.
- The policy is `roadmap/orchestration.yaml` as read from the integration branch; a feature branch cannot lower its own bar.

**Read further for:**
- the step sequence from pickup to finish → "The flow"
- roster, policy keys, substitutions, model choice → "`roadmap/orchestration.yaml`", "Choosing and prompting models"
- READY, PACKET and REVIEW file shapes and what `review record` rejects → "Hand-off files: `work/reviews/<NODE_ID>/`"
- what counts, `Reviewed-by` trailers, signed reviews, `review status` → [orchestration-review.md](orchestration-review.md)
- grind-session hooks and step mode → "Unattended loops"
- `session start|guard`, the harness hook adapters, several agents in one tree, migrating → "Presence: `specy-road session`", "Working in one shared checkout", "Upgrading from 0.2.x"

**Related:** [`orchestration-models.md`](orchestration-models.md), [`orchestration-workers.md`](orchestration-workers.md), [`orchestration-review.md`](orchestration-review.md), [`grind-session.md`](grind-session.md).

specy-road separates three roles around a roadmap leaf. People can coordinate the work and decide its outcome. Agents such as Claude Code, Grok Build (formerly Cursor), Codex or a local model can execute or review it. Other tools also drive those CLIs as workers; what is specy-road's is the governance around them, set out in [Where specy-road sits](philosophy-and-scope.md#where-specy-road-sits).

- **Coordinator** — picks the leaf, creates the branch or worktree, assembles the review packet, closes the review gate, finishes the leaf, and changes roadmap status.
- **Executor** — reads the brief, changes only the leaf's touch zones, runs the verifiers, commits, writes a hand-off file, and **stops**.
- **Reviewer** — reads the review packet and nothing else, in a fresh session, and records a pass or a block.

## The flow

```text
coordinator  do-next-available-task            → work/brief-<ID>.md, feature/rm-<codename>
executor     implement, commit, commit summary → work/implementation-summary-<ID>.md
executor     write READY-<agent>.md            → work/reviews/<ID>/READY-<agent>.md
coordinator  specy-road review packet <ID>     → work/reviews/<ID>/PACKET.md
reviewer(s)  read PACKET.md, write notes       → specy-road review record <ID> …
coordinator  specy-road review status <ID>     → gate met?
coordinator  specy-road finish-this-task --delegated-mark-for-closure
coordinator  specy-road finish-this-task
```

The review gate applies when `roadmap/git-workflow.yaml` sets
`require_implementation_review_before_finish: true` (the scaffold default).
`roadmap/orchestration.yaml` decides what "reviewed" means.

## `roadmap/orchestration.yaml`

Scaffolded by `specy-road init project`. A repo without the file gets exactly
the defaults shown here, so upgrading does not strand a solo maintainer. The commented starter that `init project` writes has this policy and one more roster entry, a placeholder executor (`my-executor`) to rename to the model you run; `specy-road validate --generate-orchestration` writes the same starter into a repo that has no file, and leaves an existing one alone.

```yaml
version: 1
roster:
  - id: human
    family: human
    roles: [coordinator]
policy:
  reviewers_required: 1
  reviewers_distinct_families: false
  reviewer_fresh_session: true
substitutions: []
```

| Key | Meaning |
|---|---|
| `roster[].id` | The id reviewers pass as `--model`. A review counts only when its model is rostered with the `reviewer` role. |
| `roster[].family` | Vendor family (`anthropic`, `openai`, `human`, …). Independence is judged by family. |
| `roster[].roles` | Any of `coordinator`, `executor`, `reviewer`. |
| `policy.reviewers_required` | Passing reviews needed at the commit under review. Minimum 1. |
| `policy.reviewers_distinct_families` | Count passing reviews by distinct family, so two sessions of one family count once. |
| `policy.reviewer_fresh_session` | Records must attest `fresh_session: true`. |
| `policy.reviewer_reruns_required` | When enabled, a passing review requires at least one classified `executed` entry in `command_evidence` with a command and integer exit code. The reviewer attests to execution. Zero and nonzero exits both count. A block remains eligible on its existing terms. Default `false`. |
| `policy.stall_after_seconds` | A `running` worker with no stdout for this long is flagged `stalled` by `worker sync` and `worker list`, with one `stalled` event per silence ([orchestration-workers.md](orchestration-workers.md#the-model)). Default `600`. |
| `substitutions[]` | A recorded decision letting `use` review in place of a usual reviewer: `slot`, `use` (must be a roster id; its family comes from the roster), optional `scope` (non-empty list of node ids; omit for all), `decided` (does not count before this date), and an expiry — `expires_when` (prose), `expires` (date after which it stops counting), or both. |

Roster entries also accept `profile`, `harness_model` (the model id the harness CLI expects when the roster `id` is not one: [orchestration-models.md](orchestration-models.md#model-profiles-models-and-prompt)), `class` (the tag a leaf's `executor_eligibility` names: [orchestration-models.md](orchestration-models.md#planning-assignments-orchestrate-plan)), `public_key` (for signed reviews: [orchestration-review.md](orchestration-review.md#signed-reviews)), `channels` (including `channels.cli_resume`, the command a worker resume runs: [orchestration-workers.md](orchestration-workers.md#roster-setup)), `may_process`, `subagent_family_lock`, `preflight`, `harness`, `billing_route`, `routing` and `pinned` (a harness that picks its own model does not count as an independent family: [orchestration-models.md](orchestration-models.md#harnesses-that-route-models)), `available`, `paused_until`, and legacy `unavailable_until`; policy also takes `max_workers` (routing, prompts, and `worker delegate` use them), and `escalate_same_acceptance_blocks` (default 3) and `escalate_review_rounds` (default 5), the review-loop escalation thresholds under "The review gate".

**Choosing models.** [`model-profiles/`](../specy_road/templates/project/model-profiles/README.md),
scaffolded into your repo by `init project`, is the canonical guide to filling the roster: it ranks
models by role, lists independent reviewer pairs and pairs that share blind spots, names cheap
first-pass executors, gives the roster `family` value for each model, lists the points where the
research disagrees, and has one profile per model (limits, prices, headless CLI syntax, failure
modes, prompting rules). A roster `id` is your own label; naming it after the shipped profile
(`claude-opus-5-5` below, not `claude-opus-5.5`) finds the profile without `profile:`.

For independent review by two model families:

```yaml
roster:
  - {id: human, family: human, roles: [coordinator]}
  - {id: claude-opus-5-5, family: anthropic, roles: [reviewer]}
  - {id: gpt-6.1-sol, family: openai, roles: [reviewer]}
  - {id: composer-2, family: cursor, roles: [executor]}
policy:
  reviewers_required: 2
  reviewers_distinct_families: true
```

`specy-road validate` fails on a file that is present but invalid, including
duplicate roster ids and a substitute that is not in the roster.

**Local availability overlay.** `roadmap/orchestration.local.yaml` (gitignored,
working tree only) can set `available: false` or `paused_until` on roster
entries by `id` without changing the committed roster. `orchestrate plan`,
`prompt`, `worker delegate` and `review delegate` read those fields merged onto
the integration-branch roster; past review records by a paused model still
count at the commit they reviewed.

**The gate reads this file from the integration branch** — its remote-tracking ref when there is
one, else the local branch — not from the branch under review, so a feature branch cannot lower its
own bar; the gate is also on when either that branch or the working tree sets
`require_implementation_review_before_finish`. In a repo with remotes, the branch's name comes from
`roadmap/git-workflow.yaml` as committed on the remote's default branch (`refs/remotes/<remote>/HEAD`,
which the gate needs. `git clone` sets it; `git remote set-head <remote> <name>` restores it, and
`<name>` is that remote's real default branch. `git remote set-head <remote> --auto` fails when the
remote's HEAD is unborn), whose copy
must also name the same remote as `HEAD`'s; in a repo with no remote, from the copy at `HEAD`. The
working tree and `SPECY_ROAD_INTEGRATION_BRANCH` / `SPECY_ROAD_REMOTE` are ignored. The named branch
must name itself in its own committed copy, and with remotes only `refs/remotes/<remote>/<branch>` is
read. If any of this is missing, unfetched or disagrees, the gate fails closed (on, and nothing passes
it). Outside this protection: a remote whose default branch the feature author can push to, and anyone who can run git in the
finishing clone (they can retarget `refs/remotes/<remote>/HEAD`); unsigned, the gate is cooperative attestation. Change policy on the integration branch; an edit on
a feature branch is ignored by the gate, flagged in the review packet, and, like any commit that touches more than `roadmap/registry.yaml`, makes that branch's reviews stale. Routing reads the roster from the same ref: `orchestrate plan` names it (`roster_ref` in `--json`, `origin/dev` with a remote) and, when the working tree's `roadmap/orchestration.yaml` is absent there, differs, or was deleted while the ref still has it, or the local integration branch has an unpushed commit that adds, deletes or changes it (even when the working tree matches the ref), says so (`roster_drift`) in place of the "needs a rostered executor with may_process …" hint, which would send you to a file routing does not read; `validate` warns the same. With a remote, committing is not enough: commit the roster (or its deletion) to the integration branch and push it, then fetch, to clear it. While the ref has a roster, `validate` does not print its "default policy applies" notice for a missing working-tree file. With no roster on that ref and none in the working tree, both say so and point here: the default roster is one human and no executor, so write one (`specy-road validate --generate-orchestration`), commit and push it.

## Choosing and prompting models

Profiles, `models`, `prompt` and `orchestrate plan`: [orchestration-models.md](orchestration-models.md);
`specy-road worker` (a leaf or a chore on another harness), a roster in one command (`models roster`), a model coordinator and `orchestrate plan --spread`: [orchestration-workers.md](orchestration-workers.md).

**One readiness rule.** `do-next-available-task`, `grind-session --plan` and `orchestrate plan` agree on
which leaves are ready: the same dependency, claim and status check, minus leaves already Complete on an
unmerged `feature/rm-*` branch, minus unauthored leaves (a placeholder planning sheet and no
`acceptance`). `orchestrate plan` lists the unauthored ones apart (`unauthored` in `--json`) and staffs
none of them.

**Executor ranking.** A plan prefers eligible unflagged entries for each executor or reviewer requirement,
including with `--spread`. A flagged entry needs a committed opt-in and can fill a requirement when
no unflagged entry qualifies. Within the preferred executor pool,
`orchestrate plan` orders by roster `class` first
(`cheap`, then untagged or any other tag, then `senior`), then list price from the profile, then
`billing_route` (a label containing `subscription` or `oauth` before none, before any other, such as
`api_key`). A roster whose cheaper entries have no profile, so no price, still routes to what it
declares `cheap` instead of the one priced model; a leaf with `executor_eligibility: senior` still gets
a `senior` executor.

## Human decisions ledger (`roadmap/decisions.yaml`)

Open questions for a person live in **`roadmap/decisions.yaml`** beside `registry.yaml`. The file is
schema-validated (`schemas/decisions.schema.json`, copied by `init project` / `specy-road upgrade --only schemas`).
An id-changing move rewrites `node` here for every entry whose `node` is an old id (any kind and
status, one lookup of the node it had when loaded, so a chain, a swap, or a YAML alias of the
same entry stays correct), in the same transaction as the chunks,
planning sheets and registry. The file is written only when an entry changed; an absent file stays
absent; a file that does not parse, is not UTF-8, cannot be opened, or fails the schema refuses
the move before any write. A falsy root (empty text, `[]`, `{}`, `null`, `false`, or `0`) fails that
schema and is not treated as an empty ledger.
`specy-road validate` prints one stdout notice listing each open decision or human-action and each
active preference whose `node` is a non-empty string naming no live node. Closed entries, expired
preferences and entries with no `node` are omitted, and `--strict` does not count the notice. A
missing ledger, one that is not valid UTF-8 or cannot be opened, or a schema-invalid ledger adds
nothing.
Each **open** entry carries:

| Field | Meaning |
|---|---|
| `id` | Stable handle (for example `D1`); cite it in chat, never ask with a bare id alone |
| `node` | Roadmap leaf the decision belongs to |
| `kind` | `decision` or `human-action` |
| `summary` | Plain-words what this is |
| `why_now` | Why now and what it blocks |
| `options[]` | Each option's `label` and `effect` |
| `recommendation` / `recommendation_reason` | What you recommend and why |
| `default_if_unanswered` | What the agent applies if the human does not answer |
| `asked` | ISO date when opened |
| `needed_by` | Optional ISO date by which an answer is needed |

**CLI:** `specy-road decisions add`, `specy-road decisions list` and `specy-road decisions close`. Schema validation runs before `add` writes the file
and before `list` prints it. `list` prints every open entry, those with `needed_by` first in ascending
date order and those without a deadline last. `close <ID> --answer ...` records the answer and the
closed time in the ledger; no planning-sheet line is needed. A person's decision on a leaf's `human:`
acceptance criterion is a `human-action` entry opened with `add <NODE> --kind human-action --criterion
A#` (any caller may open it; `add` refuses another kind, an `A#` that is not a `human:` criterion of
the node, and a second open entry for the same node and criterion). Only a person closes it: `close`
on such an entry refuses, writing nothing, when stdin is not a terminal, when the caller is not a
person's own terminal (see [Person-only commands](#person-only-commands)), or when git `user.name`
or `user.email` is unset, and there is no `--yes`; otherwise it shows the node, the criterion and the
answer and asks `y/N`, and `y` closes it with `decided_by: operator`, `channel: terminal` and the
answer ending `(recorded by <name> <email>)`. The PM GUI's answer closes it too (`channel: pm-gui`).
`finish-this-task` reads it ([roadmap-authoring.md](roadmap-authoring.md), the `acceptance` row).
`asked` and `needed_by` are calendar dates `YYYY-MM-DD`; `add` rejects any other string
before writing, and `list` rejects a file whose date is not a real calendar day (for example
`2026-99-99` or `2026-02-30`). Datetimes are out of scope for those two fields.

**Coordinator turn discipline:** at the start of each turn, run `specy-road decisions list` (as with
`worker sync`). Search the ledger and planning-sheet decision blocks
(`specy-road search "<topic>" --kind planning`) before asking anything new. Ask at
most four questions at once, each in the self-contained shape above. End any turn that still has open
entries with one **Decisions waiting on you** block listing all of them below your status.

**Routing preferences (`kind: preference`):** a routing rule the human states in chat (say, which
executor takes docs-only leaves until a provider resets) is a ledger entry: `decisions add --kind
preference --summary "<rule>"`, with optional `--role`, `--model` (roster ids, most preferred first),
`--applies-to` (leaf kinds), `--expires` (date, inclusive, or datetime) and `--why`; ids default to
`P1`. Preferences are **per project and session-durable**: they live in the tracked ledger, not one
agent's context, so they survive a context reset, an account switch or a different agent taking over.
They are **not roster config**: availability and pauses come only from the roster (`available`,
`paused_until`), and `orchestrate plan` flags a preferred model the roster lacks or marks unavailable.
`list` shows active preferences first and drops expired ones. `--supersedes <id>` closes the old rule as
it records the new; `close <id> --answer "<why>"` drops it. `orchestrate plan` never
applies them: it prints them (JSON `preferences_not_applied`); the coordinator reads them each session
and before each delegate or review launch. A project with its own `schemas/decisions.schema.json` runs
`specy-road upgrade --only schemas` first.

## Hand-off files: `work/reviews/<NODE_ID>/`

Plain files work across every harness, including IDE chats that cannot see each other. Each file is Markdown whose YAML front matter is the machine-readable part.
The directory always resolves to the **main** worktree: an executor in a linked worktree writes its hand-off there by absolute path, and every command — including the gate run from that worktree — reads the same files. Executors write READY with `specy-road ready <NODE_ID> --model <id> --run '<cmd>'`, which runs each verifier and records its exit and output `tail` ([orchestration-review.md](orchestration-review.md)); new scaffolds also ship `work/handoff-ready.template.md` (for `blocked_on`) and `work/review-record.template.md`.

Records are read from the working tree and are untracked by design (`work/reviews/` is gitignored), so they never travel with a push; the review policy, by contrast, comes from `roadmap/orchestration.yaml` on the integration branch. What persists is the outcome: the gate writes one `Reviewed-by:` trailer per counted passing review into git history.
A repository that never pushes claims still sees its records: `review status <NODE_ID>` on a leaf with no claim lists the READY and REVIEW files with their verdicts, `--ref <branch>` checks them against that branch's commit, and `do-next-available-task --local` claims the leaf in this checkout only. Every read-only review command takes the same `--ref <branch or commit>` in place of a claim: `review packet`, `prompt` (so a second-family reviewer prompt for a Complete node needs no claim; the prompt passes the `--ref` on to the reviewer's `review record`), and `review status`, which for one `<NODE_ID>` also prints each filed record's verdict, model, family and commit, then the gate evaluation, and writes nothing.

### `READY-<agent>.md` — the executor's hand-off

```yaml
---
node_id: M1.2
agent: composer-2.5
branch: feature/rm-login-form
commit: 3f9c2e1          # the implementation commit the executor stopped at
base: 8a71d04            # the commit it branched from
changed_paths: [src/login.ts, tests/login.test.ts]
verify:
  - {cmd: "npm test -- login", exit: 0, tail: "12 passed"}
---
Optional notes for the coordinator.
```

Quote SHAs: `commit` and `base` are read exactly as written, so YAML cannot turn
`0123456` into an octal number here, but quoting keeps other tools reading the file from doing so.

A non-zero `exit`, or no `verify` entry at all, is listed as a problem by
`review status` and marked in the packet; a reviewer, not the gate, judges it.
A READY naming another node or branch is misfiled: listed as invalid, never read by the packet or a worker.

### `PACKET.md` — what a reviewer reads

`specy-road review packet <NODE_ID>` assembles:

1. the brief, with the node's goal and acceptance criteria numbered `A1..An`;
2. the implementation summary;
3. every changed path since the merge base, both sides of a rename or copy,
   with paths outside the touch zones flagged (roadmap bookkeeping is exempt);
   `roadmap/registry.yaml` is labelled toolkit bookkeeping;
4. the diff, `roadmap/registry.yaml` included: only this node's claim row and review-gate stamp are expected there, anything else is under review;
5. verifier output from the newest READY file, plus any `--verify-cmd` run now;
   each section states if it was computed from git, executor-asserted, or run now.

The packet reviews the tip of the node's registered branch **without checking
it out**, so a coordinator in a checkout shared with executors never switches
branches. The branch is the local one, else `<remote>/<branch>` (run
`git fetch` first when the executor worked in another clone); when neither
exists, the command fails rather than review something else. The summary is read
as committed at the reviewed commit; a working-tree or missing one is labelled so, and one
without the `## Added` inventory the executor prompt asks for (helpers, guards, mocks and
tests, each with a reason) is noted, not failed. The reviewer prompt (`specy-road prompt
--role reviewer`) adds an excess checklist — tests pinning internals, unreachable defence,
duplicated logic, overlapping tests — that needs a caller trace or the covering test as
evidence and never recommends removing error handling without one. Changes to `roadmap/orchestration.yaml` or
`roadmap/git-workflow.yaml` are flagged. `--ref` reviews a different branch or
commit, and exits 1 when it does not resolve. An empty diff is explained in the packet and warned about on stderr: the commit adds nothing past its merge base, as when the branch is already merged. `--base <ref>` diffs from the merge base with `<ref>` instead (the commit before the leaf, say); the commit under review stays the same. `-o <path>` writes a copy there too: `work/reviews/<NODE_ID>/PACKET.md`, the only path `prompt --role reviewer` reads, is always written.

### `REVIEW-<model>.md` — one reviewer's verdict

```yaml
---
node_id: M1.2
model: claude-opus-5-5
date: 2026-10-26
verdict: block                       # pass | block
commit: 3f9c2e1                      # must be the packet's "Commit under review"
acceptance: {A1: pass, A2: fail}     # one entry per A# in the brief: pass | fail | n/a
findings:
  correctness: []
  regression: []
  boundary: ["src/session.ts changed outside touch zones"]
  test_integrity: ["login.test.ts assertion loosened"]
command_evidence:
  - {kind: inspection, description: "Read the packet diff for the login handler"}
  - {kind: attempted, command: "npm test", reason: "Sandbox refused the launch"}
  - {kind: executed, command: "npm test -- login", exit_code: 0}
verify_pre_existing: ["pytest -q tests/regression.py"]
required_changes: ["restore the assertion", "revert src/session.ts"]
fresh_session: true
authored_fix: false
is_coordinator: false
---
Free-form notes.
```

File it with:

```bash
specy-road review record M1.2 --model claude-opus-5-5 --verdict block --file notes.md
```

`review record` rejects a record that:

- does not match the schema, or whose flags disagree with the front matter;
- reports a pass with a failing acceptance item or with `required_changes`;
- does not give a result for every acceptance id, or names one the brief lacks;
- claims `authored_fix: true` or `is_coordinator: true`;
- names a commit other than the one under review;
- comes from a model that is not in the roster on the integration branch, or
  that has neither the reviewer role nor an active substitution;
- names the human ID or family. Only an eligible agent can provide review evidence.

It sets `family` from the roster; a `family` written in the file is ignored. When policy
requires distinct families, it relabels every counted record `independence: same-family` or `distinct-family` as reviews arrive. It overwrites `REVIEW-<model>.md` each round and keeps a copy of every record it files under `history/`, the round history escalation counts from. A filing (`review record`) takes the leaf's review lock: it waits up to 10 seconds for another filing, and while a `review delegate` or `prompt --channel cli --run` on the same leaf holds the lock it exits 1, writing nothing, so it never voids that reviewer's run; file again when the run ends (`review status <ID>`).

`review status` reports, per leaf, its review rounds (distinct reviewed commits) and the time from its first review to the latest (`n/a` with a single review). Two or more review rounds per leaf are normal under a two-family policy: the second family often blocks on something the first passed, and each fix is a new commit to review. Escalation (`escalate_review_rounds`, default 5) is what marks a loop that is not converging.

## The review gate

How records count, `Reviewed-by` trailers, signed reviews, `review status`, and review-loop escalation: [orchestration-review.md](orchestration-review.md). The gate never counts a record, pass or block, signed or not, from a model id that filed a valid `READY-<agent>.md` on the leaf (the executor or a fix author), and `review delegate` refuses that model before it writes anything. Another model of the same family still counts, judged against the other reviewers by `reviewers_distinct_families`. A READY is an unsigned file its writer creates, so this check is cooperative attestation, not enforcement, unless signing keys are out of the executor's reach.

## Unattended loops

`grind-session` calls `finish-this-task`, which needs the gate closed. With the gate on, the
loop has to record an independent review each cycle. One way is a pre-finish hook that runs a reviewer from another family headlessly:

```bash
specy-road grind-session --on-complete merge --implement-mode hook \
  --implement-cmd 'executor-cli "$SPECY_ROAD_PROMPT"' \
  --pre-finish-cmd 'ID="$SPECY_ROAD_NODE_ID"; specy-road review packet "$ID" &&
    specy-road prompt "$ID" --role reviewer --model <reviewer-id> --channel paste &&
    reviewer-cli "$(cat work/prompt-"$ID"-reviewer-<reviewer-id>.md)" &&
    specy-road review status "$ID" &&
    specy-road finish-this-task --delegated-mark-for-closure'
```

The reviewer prompt has the reviewer file its own `review record`. A block, or no record,
leaves the gate unmet, so the delegated mark refuses, the hook fails and the loop stops (exit `4`).

The pre-finish script above belongs to the coordinator. It waits for the reviewer process to return before marking. Never put either delegated switch in a worker assignment or reviewer prompt as an action for that agent.

The implement hook runs with `SPECY_ROAD_ORCHESTRATION_ROLE=executor` and the pre-finish hook with
`reviewer`; `finish-this-task` runs in the loop's own process, with whatever role the loop was started
with. `finish-this-task --delegated-mark-for-closure` stamps a gate already met by the evidence when run by an eligible coordinator or person, but an operator
decision (`approve-implementation`) from the pre-finish hook refuses: only the coordinator records one.

### Person-only commands

`decisions accept-deferral`, direct terminal confirmation with `decisions accept-policy`, `decisions close` on a `human:` criterion, and direct confirmation with `approve-implementation` are a
person's own by policy; the check is a cooperative tripwire as explained below. Each needs an interactive terminal, and each refuses, writing nothing, even at one, when
`SPECY_ROAD_ORCHESTRATION_ROLE` is set (to any value), `SPECY_ROAD_WORKER_ID` is set (a readable
record or not), or any harness marker (`CLAUDECODE=1`, `CODEX_THREAD_ID`, `CURSOR_AGENT=1`) is
present, two or more included. Every child specy-road starts for a role carries that role: worker
turns and their preflight (`executor`), `review delegate` and `prompt --role reviewer --channel cli
--run` turns, repair turns and preflights (`reviewer`), and `prompt --channel cli --run` for
`executor`, `rca` and `coordinator`; the role is set after the adapter's own environment, which
cannot replace it. A process that clears every marker still looks like a person at a terminal: this
is a tripwire against accidental agent use, not a security boundary: an agent can clear the markers and supply a pseudo-terminal. A decision’s authority rests on who ran the command, as recorded in the published entry.

From an IDE agent, use **step mode** ([grind-session.md](grind-session.md#driving-the-loop-from-an-ide-agent-step-mode)):
the agent session is the coordinator; it runs `grind-session --step pickup`, hands the prompt to a
fresh executor sub-agent, has a **different** fresh sub-agent of a rostered reviewer model read
`PACKET.md` and file `review record`, runs `finish-this-task --delegated-mark-for-closure` (its shell is not a
TTY), then `grind-session --step finish`. Anything that modifies files runs before the review, since a
later commit makes it stale. Under the default human-only roster the agent cannot close the gate; it stops and asks the operator to decide in a terminal.

## Orchestration state: the read-only snapshot

`specy_road.orchestration.snapshot(repo_root)` is the one read of orchestration state for any
consumer outside the orchestration code: the PM GUI's orchestration view (phase M17) reads it, and
so may a script. It writes nothing: no worker record, registry row, review file, git object or git
index change. For the duration of that call, every list-form `git` subprocess on the calling
thread — its own and the review package's readers — is `git -c core.fsmonitor=false -c core.hooksPath=/dev/null`
with `GIT_OPTIONAL_LOCKS=0`. A shell-string git command is not rewritten. It runs no stall sweep,
ack, fetch, check or harness command.
`worker list` and doctor's claim report read the same state (`specy_road.orchestration.read_state`).
`orchestrate plan` and every other reader of the session plan take their claimed leaves from its claim
read (`read_claims`), and refuse a registry it reads as `unknown` rather than plan as if nothing were
claimed.
Writes stay in the modules that make them (`worker`, `pickup`, `finish`, `review record`). Import
from `specy_road.orchestration` only; `scripts/check_import_layers.py` lists any gate, CLI or
`gui_app` module that imports a module inside it.

The fields are fixed by [`tests/fixtures/orchestration_snapshot_v2.json`](../tests/fixtures/orchestration_snapshot_v2.json)
(`schema: 2`). Schema 1 ([`tests/fixtures/orchestration_snapshot_v1.json`](../tests/fixtures/orchestration_snapshot_v1.json))
keeps every name, type and value; schema 2 only adds fields. A field is added or renamed only under a new schema number.

| Field | What it holds |
| --- | --- |
| `schema` | `2` |
| `leaves.<node id>.claim` | The registry row: `codename`, `branch`, `registered_at` (its `started` date or `null`); `null` for a leaf with workers and no claim |
| `leaves.<node id>.workers[]` | `id`, `harness`, `model`, `status` (the record's state), `pid_alive` (its wrapper is running), `started_at`, `ended_at` (`null` until completed, failed or terminated); schema 2 also `account`, `last_activity`, `flags` |
| `leaves.<node id>.worktrees[]` | `path`, `branch` (`null` when detached), `dirty`: every worktree on the claim's branch and every one a worker of the leaf names; schema 2 also `ahead`, `behind` |
| `leaves.<node id>.reviews[]` | Each `REVIEW-*.md`: `model`, `verdict`, `commit`, `fresh_for_head` (the commit is the branch tip) |
| `leaves.<node id>.status` | `claimed`, `running`, `exited_ok`, `exited_failed`, `abandoned` or `unknown` |
| `leaves.<node id>.ready` | The READY `latest_ready` selects for the registered branch: `commit`, `model` (its `agent`), `at` (the file's mtime, ISO UTC), and `blocked_on` while that READY is current at the commit under review (`null` when there is no READY) |
| `leaves.<node id>.gate` | `state` (the label `review status` reports, from the review gate's public `review_state`, without a trial merge), `approvals` and `blocks` (counted records), `fresh_for_head` (the commit under review is the branch tip) |
| `leaves.<node id>.holds` | `{source: "hold_list", id, reason}` when the leaf is listed in the main checkout's `work/grind-hold.txt` (one id per line, `#` starts a reason), plus `{source: "gate", id, reason}` for each open gate the leaf depends on, as `list-gates` reports |
| `leafless_workers[]` | Workers on a chore, and each worker record that cannot be read |

`account` is the Claude profile name when the worker record (its `claude-config-dir` file) or its roster
entry names the `CLAUDE_CONFIG_DIR` it ran with: that directory's name, or its parent's when the directory
is named `claude` or `.claude`. A quoted roster value keeps its spaces (`CLAUDE_CONFIG_DIR="<dir with spaces>/work/claude"`
is `work`). An unquoted value ends at whitespace. Otherwise `null`. It is never a path, credential or
environment value.
`last_activity` is the newer of the last event time and `last_output_at`. `flags` are the record's flags,
plus `paused_by_limit` while the record's state is `paused_by_limit` (a usage-limit pause is a worker
flag, not a hold). `ahead` and `behind` are integers against the local integration ref, or `unknown`
when that ref or the worktree's branch cannot be read. A non-UTF-8, non-mapping or schema-invalid READY,
review or worker record sets only that source's fields to `unknown`. An unreadable registry leaves
`ready` and `gate` `unknown` as well as `claim`. An unreadable `grind-hold.txt` (it is read only as a
regular file), or a roadmap that cannot be loaded, sets `holds` to `unknown`.

A leaf's status is the first rule that holds:

1. a worker on the leaf is `starting`, `running`, `idle` or `paused_by_limit` (one is enough when there are several): `running`;
2. the registry cannot be read: `unknown`;
3. the claim has no live worker, no live `session` on its branch and no valid READY at the branch tip: `abandoned`, the claims doctor reports under "Claims with no live worker" (a fresh manual claim included);
4. the latest worker (highest attempt) is `completed`: `exited_ok`;
5. the latest worker is `failed` or `terminated`: `exited_failed`;
6. otherwise (a claim kept by a live session or a READY at its tip): `claimed`.

A source that cannot be read sets only its own fields to `unknown`: an unreadable worker record is
listed under `leafless_workers` with its id and every other field `unknown`, and statuses are judged
from the readable records; a registry is known only when it is absent, or is UTF-8 YAML whose top level is empty or a mapping
whose `entries`, if present, is a list (absent, empty and `entries: []` mean no claims); any other
registry makes each `claim` `unknown`; a worker record that is not UTF-8 is unreadable like one that
is not YAML; a worktree git cannot read has `dirty: unknown`.

## Presence: `specy-road session`

The registry shows claimed leaves; work that is not a claim — a design note, a
merge, a review, a verifier's experiments — was invisible to every other agent in the checkout. A session announces itself instead:

```bash
specy-road session start --path src/api docs/api.md --note "rate limits"   # or repeat --path
specy-road session touch            # renew; records expire after 4 hours by default
specy-road session end [<id>]       # yours, or an expired <id>; another agent's live one needs --force from a terminal
specy-road session list [--all]
specy-road session check            # exit 1 if staged paths overlap another live session
specy-road session guard --command "git stash"   # exit 2 with the reason when another session is live
specy-road session guard --format claude-code     # the same, reading a harness hook's stdin
```

`session guard` is the body of a harness hook (routing commands read the roster from the integration
branch, as the gate does): it denies a command that can move or discard another session's work —
`stash`, `reset --hard`, branch switching, `checkout -- …`, `restore <paths>`, `clean -f`, `rm -f`,
`rebase`, `commit --amend`, force push, `add -A`/`-u`/`.`, `commit -a`, a bare `commit`
(`commit --only <paths>`), a commit/add/rm pathspec that is a tree root, `..`, glob, `:` magic,
absolute path or `--pathspec-from-file` (a plain directory such as `src/` passes; so does plain
`rm <files>`, which git refuses for a changed file) — only while another session is live (`--always`
to deny regardless). Each `git` segment is judged, inside `sh -c`, `$(…)`, `<(…)`, `eval`, aliases,
after `if`/`then`/`do`/`!`, and where `git` follows another word (`case … a) git …`, `find -exec git …`);
what the guard cannot see is refused, not waved through: a shell function, a git verb or command name built by expansion
that could be git (`$X`, `git${IFS}…`, `G=git; $G`; not `$HOME/bin/pytest`), `GIT_CONFIG*` in env, `--config-env=alias.*`, an interpreter one-liner.
Working-tree commands count only sessions in the caller's worktree (`git -C`, `stash`, `rebase`,
force-push count every session). The adapters (`--format`) know each harness's stdin shape;
[Wiring the guard into a harness](#wiring-the-guard-into-a-harness) wires them. A non-denial never sets a harness permission
decision (Claude Code gets context only; Codex nothing), so the harness's own prompt policy still applies.

Records are `work/.sessions/<agent-id>.yaml` (gitignored, main worktree): branch, worktree, paths, expiry.
Delegated workers use the broker's `SPECY_ROAD_WORKER_ID`. Coordinators use a valid
`SPECY_ROAD_AGENT_ID`, falling back to `<user>-s<POSIX session id>` (PID if the SID is unavailable).
Separate sandboxes can both see SID 1, and fresh tool shells can have different SIDs.
`start`, `touch`, `end` and the hook resolve the same ID when the harness forwards the launch variable.
`touch` keeps the recorded paths. A crashed record ages out, and an unreadable record counts as live to the
guard until fixed or deleted. `session end` removes only the caller's own record or an expired one: `<id>` and `--agent` pick the target, never the caller. Another agent's live record is refused (it is kept, exit 1) unless a human passes `--force` from a terminal (stdin a TTY), so a closed terminal's record counts as a live peer to the guard until it expires; with no record for the caller's id, `end` names the id `session start` printed and ends nothing. A record keeps the `$USER` that started it, and one another user started is always refused. `review status` lists live sessions first,
`do-next-available-task` warns on touch-zone overlap, `grind-session --plan` and `orchestrate plan` never put two ready leaves sharing a zone in one parallel batch, and `session check` refuses a commit on another live session's paths.

### Wiring the guard into a harness

When more than one agent session works in one checkout, `specy-road session
guard` denies the git commands that move or discard another session's work
(above). Wire it into the harness's
"before a shell command runs" hook. `specy-road session guard --format <harness>
--print-config` prints the snippet on stdout, pure JSON you can paste whole,
and the harness's caveats on stderr.

Assign a unique ID **before** starting each coordinator (for example,
`SPECY_ROAD_AGENT_ID=coord-east codex`). Reserve worker IDs such as `w-0001` for the broker.
Forward the coordinator's `SPECY_ROAD_AGENT_ID` or the delegated worker's
`SPECY_ROAD_WORKER_ID` through any environment filter to both tool shells and hook commands.
An export inside a disposable shell lasts only for that shell and its children.

Verify the wiring for each coordinator and worker. Run `specy-road session list` in a fresh
tool shell and check the caller ID and source. To check the actual hook environment, temporarily
prefix its guard command with `specy-road session list --json >/dev/null 2>>/path/to/private-log &&`,
using a writable private log. Trigger a shell tool call and check that the log shows the
same caller ID and source. Remove the prefix after verification.

**Claude Code** (verified against the hooks docs, 2026-10): a `PreToolUse` hook
matched to `Bash` in `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "specy-road session guard --format claude-code", "timeout": 30}
        ]
      }
    ]
  }
}
```

The hook reads `tool_input.command` from stdin; exit 2 blocks the call and the
reason on stderr reaches the model; on a non-denial the guard emits context
only (an `additionalContext` note, which is how it warns when a command
would be refused if another session were live) and never an `allow`, so
Claude's own permission policy still applies to the call. Any other exit code lets the
call proceed, so the guard exits 2 on an internal error rather than fail
open. Hooks run in `claude -p`; `claude --bare` skips every hook; a sandbox
run (2026-10-28) saw the hook fire and block under
`claude -p --dangerously-skip-permissions` (`bypassPermissions`).

**Codex** (verified against the hooks docs, 2026-10): the same stdin shape,
as a `PreToolUse` hook on `Bash` in `.codex/hooks.json` (or `[hooks]` in
`.codex/config.toml`). Exit 2 with stderr denies; exit 0 with no output is
the documented allow, and Codex marks a hook failed on keys it does not
support, so the guard's allows are silent there. Project hooks load only
when the project's `.codex/` layer is trusted, and each hook definition
must be trusted in `/hooks` (or run with `--dangerously-bypass-hook-trust`).
Codex skips an untrusted hook silently, with nothing in the output, so a
headless run looks guarded when it is not. Hooks fire under `codex exec`; a
sandbox run (2026-10-28) saw the guard block under
`--dangerously-bypass-approvals-and-sandbox` too. The IDE extension is
unverified. Include the launch variable in any Codex shell environment allowlist and
verify the trusted hook separately as described above.

**Cursor / Grok Build** (verified against the hooks docs, 2026-10): a
`beforeShellExecution` hook in `.cursor/hooks.json`. The command arrives as
top-level `command` on stdin; the answer is JSON on stdout,
`{"permission": "allow" | "deny", "agent_message": "…"}`. Empty output on exit
0 counts as a hook *failure*, which fails open unless `failClosed: true`, so
the guard answers every event explicitly and the printed snippet sets
`failClosed: true`. Observed on the agent CLI 2026.10.22 (sandbox run,
2026-10-28): the hook fires under `agent -p`, with and without `--force`, and
`deny` holds; the model saw the short `user_message`, not `agent_message`.
Grok Build also runs `.claude/settings.json` hooks, naming its shell tool `Shell`;
the `claude-code` format judges those too, so either snippet guards Grok Build.
Launch the CLI or IDE with the assigned environment and verify the variable in the
actual tool shell and whichever hook is installed.

Get each snippet with `specy-road session guard --format cursor --print-config`
(or `codex`). The repo's own test suite runs every adapter as a subprocess
with its harness's documented payload (`tests/unit/test_hook_adapters.py`), so an
adapter that drifts from its contract fails in CI, not in someone's IDE.

## Working in one shared checkout

When several agents share one working tree, with or without a roadmap claim (the
scaffold `AGENTS.md` repeats these rules):

- Commit by explicit path (`git commit --only <paths>`); never `git add -A`,
  `git commit -a`, or a bare commit.
- Each agent accounts for the files it touched. `git status` mixes peers' rows.
- Do not use tree-wide commands: `stash`, `reset --hard`, `checkout -- .`,
  `restore .`, `clean -fd`, branch switching, `rebase`, `commit --amend`, force
  push.
- Anything that checks out branches (pickup, finish, grind) runs in its own
  clone or worktree: `git worktree add ../<repo>-<leaf>-<agent> -b <branch> <base>`.
- Run one fresh session per leaf. Context carried over from a previous leaf causes scope bleed.
- Announce yourself with `specy-road session start --path …` before the first
  edit, and check `specy-road session list`. Before any git write, `git status`
  and `git worktree list`: files you did not create belong to another session. Edit only your own section of a file
  others are editing.
- A prompt or plan you hand an agent names the commit it was written against
  (`base: <sha>`); the agent diffs from there before starting.

## Upgrading from 0.2.x

- With the review gate on, `finish-this-task` rechecks the current commit, including leaves stamped before upgrade. Legacy human records remain readable and contribute zero votes. A solo operator can use `approve-implementation` to publish a decision and stamp the leaf. Under signed policy, configure an eligible agent signer or explicitly change the policy. An unpublished decision stays pending until it is published or reconfirmed.
- `roadmap/orchestration.yaml` is optional; `specy-road validate
  --generate-orchestration` writes the commented starter to change the policy.
- `work/reviews/` must be gitignored, as new scaffolds do (`specy-road
  upgrade` adds it to the managed `.gitignore` block): a review binds to
  the commit it read, so committing review files would move the branch past it
  (passing reviews are kept as `Reviewed-by` trailers). No consumer schema changed:
  `orchestration.schema.json` is new in `schemas/` for new scaffolds, and the
  hand-off and review schemas live in the installed package.
