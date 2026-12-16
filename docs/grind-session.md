# Agent-driven loop: `specy-road grind-session`

## Agent quickstart

**Use this doc when:** you run or supervise `specy-road grind-session` — planning waves for sub-agents, driving the loop from a terminal or an IDE chat, or reading its exit codes and events.
**Not for:** the single-leaf primitives it shells out to ([`dev-workflow.md`](dev-workflow.md)) or the review gate itself ([`orchestration.md`](orchestration.md)).

**Must know without reading on:**
- It orchestrates approved commands only: it never implements code and never edits `roadmap/registry.yaml`; every cycle shells out to `specy-road do-next-available-task` and `specy-road finish-this-task`.
- Run it with `--on-complete merge` (or `auto`); it exits 1 when the effective mode is `pr`. `--plan` is read-only and always allowed.
- Plan first: `specy-road grind-session --plan --json`; dispatch `parallel_batches[0]` only, and never a node under `blocked` or `gated`.
- From an IDE chat use step mode — `specy-road grind-session --step pickup --json --on-complete merge`, implement, `specy-road grind-session --step finish --json`; hook mode (`--implement-mode hook --implement-cmd '…'`) needs a real terminal.
- Exit `3` is a dependency or gate block that needs a human; exit `6` means this worktree already holds a claim (`--resume-in-flight`).

**Read further for:**
- which mode fits your situation → "When to use it"
- `ready`/`blocked`/`waves`, plan versus pickup, the JSON shape → "Planner first: `--plan`"
- a goal's leaves by state, a completion range, what waits on a person, `--watch` → "Status: `--status`"
- the cycle, in-flight claims, `why-blocked`, implement modes, step mode, Claude usage limits, the baseline and pre-finish hooks, cleanup, hook-run requirements → "The loop"
- flags, codes and JSONL events → "Stop conditions", "Exit codes", "JSON events (`--json`)"
- yamllint and milestone rollup branches → "Registry / pre-commit (yamllint) compatibility", "Relationship to milestone sessions"

**Related:** [`dev-workflow.md`](dev-workflow.md), [`orchestration.md`](orchestration.md), [`orchestration-workers.md`](orchestration-workers.md).

`grind-session` orchestrates the **task loop** over many leaves so a human or a
coding agent does not have to re-invoke pickup/finish by hand. It also exposes a
**read-only planner** (`--plan`) that tells an orchestrator what is ready, what
is blocked, and how work parallelizes — so sub-agent orchestration can dispatch
independent work safely and skip waves whose dependencies are not met yet.

## When to use it

| Goal | Use |
| --- | --- |
| Plan sub-agent batches / see what is ready vs blocked | `grind-session --plan [--json]` |
| How far a goal is, when it may finish, what waits on a person | `grind-session --status --until NODE [--json]` |
| One agent grinds many leaves autonomously | `grind-session --implement-mode hook --implement-cmd …` |
| An IDE agent session (Claude Code, Grok Build (formerly Cursor)) drives the loop itself | `grind-session --step pickup`, implement, `grind-session --step finish` |
| A human drives the loop, implementing between cycles | `grind-session` (manual mode, default) |
| One integration PR for a whole milestone subtree | `milestone start` + `--milestone-subtree` (see dev-workflow.md) |

The loop lands each finished leaf on the integration branch, so run it with
**`--on-complete merge`** (or `auto`). `pr` mode does not merge between cycles,
so downstream dependencies stay blocked and the loop cannot continue
autonomously — use `--plan` + per-leaf runs instead.

**This is enforced, not just advised.** `grind-session` resolves the effective
mode before the first pickup and exits 1 if it is `pr` — including the case
where nothing declared a mode at all and `pr` came from the built-in default.
Set it once in `roadmap/git-workflow.yaml` (`on_complete: merge`) or pass
`--on-complete merge` per run. `--plan` is read-only and always allowed.

## Planner first: `--plan`

```bash
specy-road grind-session --plan --json            # machine-readable; --fields KEY,... keeps only those keys
specy-road grind-session --plan                   # human-readable report
specy-road grind-session --plan --under M10       # scope to a subtree
```

`--plan` is **read-only**: it reads the local roadmap + registry and prints a
classification plus a dependency **wave** layout. No git, no pickup. With
`--json`, `--fields KEY,...` prints only those top-level keys (no `event` or
`ts`) — the keys of the shape below; an unknown key is an error (exit 2) that
names the valid ones, and `--fields` is accepted only with `--plan --json`.

### What the planner reports

- **`ready`** — unclaimed leaves whose dependencies are satisfied, in pickup's exact order.
- **`blocked`** — leaves with unmet effective dependencies. Each entry has
  `waiting_on` (the blocking node **display ids**) and a `reason`:
  `dependency` (waiting on other work) or `gate` (waiting on a human `type: gate`).
- **`unauthored`** — leaves pickup skips (with a `reason`): the planning sheet still has
  planning scaffold's or brainstorm promote's placeholder text and the node has no
  `acceptance`. `--allow-unauthored` (on `--plan`, the loop and `--step`) makes them ready.
- **`active`** — leaves already claimed in the registry or marked *In Progress*
  (in flight; do **not** re-dispatch).
- **`waves`** — all schedulable leaves layered by dependency depth: a leaf sits
  in wave `k` when its own unmet dependencies all sit in waves `< k` (for a
  phase or milestone dependency, all of its unfinished leaves do). The wave
  number is a reading aid, not a barrier — a leaf becomes pickable when **its
  own** dependencies are `Complete`, whatever else its wave's predecessors hold.
- **`parallel_batches`** — per wave, the ready+unclaimed leaves you can dispatch
  **in parallel right now**, in the order pickup will claim them (the same order
  as `ready`). `waves` stay sorted by id, because they are the dependency layering you read rather than a dispatch order.
  No set holds two leaves sharing a touch zone (the same path, or one a directory prefix of the other): the later one moves to the next set, and `zone_overlaps` (`node_id`, `waits_for`, `zones`) names the overlap; dispatch it once `waits_for` lands. A *shared zone* named as a zone overlaps nothing (`grind.shared_zones` in `roadmap/git-workflow.yaml`, default `[planning/, shared/]`, `[]` for none; validate's registry overlap warning uses the same rule), but two leaves naming the same file under it still do; `shared_zones_ignored` (printed once) names those the split ignored.
- **`gated`** / **`gates_open`** — leaves stuck behind an open human gate, and
  the gate ids that need a PM decision.

### When the plan and the pickup seem to disagree

`ready` **is** the pickup queue — one function, so the *set* cannot drift — and
`--plan` prints its head, with its `execution_milestone`, as **`Next auto-pick`**.
When the two still look different, it is scope or timing rather than disagreement:

- **The plan is a snapshot; pickup syncs first.** `--plan` reads your local
  working tree (including local `feature/rm-*` branch tips), while
  `do-next-available-task` fetches and fast-forwards the integration branch
  before selecting. A leaf shown **in flight** becomes the next pick once its
  claim is released.
- **Leaves already Complete on an unmerged feature branch** are omitted from
  `ready`, `parallel_batches`, and **Next auto-pick** — the same rule pickup
  applies after sync. The plan lists them under **Finished on branch (pickup
  skips)**: unclaimed (registry row gone) vs still claimed (merge the PR or
  finish on the branch; do not `abort-task-pickup`).
- **Pickup without `--under` is repo-wide**, in roadmap outline order, so an
  earlier milestone wins over a later one even when both are ready. Pass the
  same `--under` to both, or pick by number with `--interactive`. There is no
  "prefer this subtree" flag: outline order is the delivery order by design.
  The one opt-in reorder, `--prefer-agentic` (Agentic-led first per tier), applies to both.

### Orchestration pattern (sub-agents)

The planner is designed so a parent agent can parallelize without trial and
error. A worked example — `M10.3, M10.4` are ready, `M10.5` depends on both, and
`M11.1` depends on `M10.5`:

```text
## Suggested sub-agent batches

**Dispatch now (parallel, in pickup order):** M10.3, M10.4  — 2 independent leaf/leaves, all dependencies satisfied, listed in the order the loop will claim them.

**Later waves (a leaf starts once its own dependencies are Complete; wave = dependency depth):**
- wave 1: M10.5
- wave 2: M11.1
```

Recommended orchestration prompt:

> Run `specy-road grind-session --plan --json`. Spawn one sub-agent per node in
> `parallel_batches[0]` (they are independent — run them concurrently). Do **not**
> start a node until every id in its `waiting_on` is `Complete`; nodes in later
> waves become ready one by one as their own dependencies finish. Re-run the
> planner after each completion to pick up the next batch.
> Never start a node listed under `blocked`/`gated`; gates require a human.

To run a leaf on a *different* harness than the one you are in (a Codex
worker from a Grok Build chat, say) and read its events back next turn, use
`specy-road worker delegate` after pickup — see
[orchestration-workers.md](orchestration-workers.md).

This is the fix for the common failure where an orchestrator spawns a sub-agent
for `M11.1` while `M10.5` is still in flight: the planner shows `M11.1` in a
later wave and under `blocked` with `waiting_on: ["M10.5"]`, so it is not
dispatched until `M10.5` completes.

### `--plan --json` shape

```json
{
  "event": "plan",
  "ts": "2026-09-06T12:00:00Z",
  "under": null, "prefer_agentic": false,
  "ready": ["M10.3", "M10.4"], "ready_execution": {"M10.3": "Agentic-led", "M10.4": null},
  "blocked": [
    {"node_id": "M10.5", "codename": "…", "waiting_on": ["M10.3", "M10.4"], "reason": "dependency"},
    {"node_id": "M11.1", "codename": "…", "waiting_on": ["M10.5"], "reason": "dependency"}
  ],
  "active": [], "closed": ["M10.1", "M10.2"], "gated": [], "gates_open": [], "needs_codename": [], "unauthored": [],
  "waves": [{"index": 0, "node_ids": ["M10.3", "M10.4"]}, {"index": 1, "node_ids": ["M10.5"]}, {"index": 2, "node_ids": ["M11.1"]}],
  "parallel_batches": [["M10.3", "M10.4"]], "zone_overlaps": [], "shared_zones_ignored": ["planning/"],
  "totals": {"ready": 2, "blocked": 2, "active": 0, "closed": 2, "gated": 0, "gates_open": 0, "needs_codename": 0, "waves": 3}
}
```


## Status: `--status`

```bash
specy-road grind-session --status --until M7.6           # a goal and everything it needs
specy-road grind-session --status --under M7 --json      # a subtree, one JSON object
specy-road grind-session --status --watch                # again every interval, until Ctrl+C
```

`--status` answers the questions a maintainer asks during a grind: how many leaves are left, done and active,
when the goal may finish, and what waits on a person. It is read-only: no fetch, no git writes, no harness call
(the history cache under `.specyrd/cache/` is the only file it may write, as `specy-road history` does). It
cannot be combined with `--plan` or `--step`.

**Scope.** `--until NODE` takes the node's leaves, then, for every node added that is not Complete, its effective
dependencies (a group dependency adds its leaves, each expanded the same way); a Complete dependency adds its
leaves as done and is not followed further. `--under NODE` takes the subtree; both flags take the intersection.
With neither, the parent in `work/.milestone-session.yaml` is used as `--under`; with no session file the command
exits 2. The loop plans `--under` only and stops after it picks `--until`, so it can run ready leaves under
`--under` that `--until` does not need; status does not count those.

**Buckets.** Gate nodes are not counted. Each other leaf is in one bucket, first match wins: done, cancelled,
**held** (an open gate among its unmet dependencies; a claimed leaf whose review is `escalated`,
`fix_round_budget_spent` or `executor_blocked`, or whose review policy changed since the claim; or a live worker
leased to `human` or flagged `needs_person`), **active** (claimed or In Progress, with its review state and live
worker), **ready**, **waiting** (with `waiting_on`), **finished, awaiting merge** (Complete on its feature branch,
not merged; counted in remaining) and **not pickable** (unauthored, needs a codename). Remaining is total minus
done and cancelled. Review state is evaluated only for claimed leaves in scope, without the trial merge.

**Estimate.** From the earliest status-to-Complete event of each done leaf (matched by `node_key`, timed by its
author date): with fewer than 5 completions or under 24 hours between the first and the last it says not enough
data. Otherwise earliest and latest are now plus remaining divided by the faster and the slower of the overall
rate, (n-1)/(last-first), and the rate over the last 7 days. The output prints the method and its inputs, and
assumes held and waiting leaves clear at the past pace.

Scoped status includes the operator cards for eligible leaves and milestones and one command per compatible group. Relay each group with its command. The person can decide in their terminal or direct a coordinator to record the displayed policy, leaf decision or milestone closure. Publish a chat reply only after showing the offer and explaining where the exact words will be recorded. The receipt identifies the publication commit.

**Decisions.** Open `decision` and `human-action` entries of the merged ledger, those in scope with every
recorded field (pros and cons are printed as not recorded: the schema has no field for them), the rest one line
each; then each held leaf with the next step its record names (`set-gate-status`, the RCA prompt, the budget's
next command, the executor's `blocked_on` lines, `decisions accept-policy`, `worker reclaim` or `worker status`).
Nothing is invented: a field a record lacks is listed under `missing`.

**Decided in the GUI, not yet processed** (`decisions.gui_pending`, whatever the scope): closed entries with
`channel: pm-gui` (the PM GUI's Status window, [pm-gui.md](pm-gui.md)) that no coordinator has acted on, judged
from local refs and files without a fetch, each with its `next` steps. An approval over a block is listed while the
leaf is not Complete and the registry on its own branch (`feature/rm-<codename>`) has no `implementation_review:
approved`; next: `specy-road finish-this-task --delegated-mark-for-closure` on that branch, then `finish-this-task`, or, when
this clone has no `OPERATOR-<commit>.yaml` marker, "process it from the clone that ran the GUI". An answer is
listed while the planning sheet on the local integration branch has no `<ID>: <answer>` line in its decision block
(a line only on a leaf branch does not count); next: commit that line on the integration branch, then act on it.
An answer on an entry with a `criterion` (a leaf's `human:` acceptance criterion) is never listed:
`finish-this-task` reads it from the ledger.
The GUI pushes to the integration branch, so a coordinator pulls it (`git pull --ff-only`) before each status
check. Each claimed leaf whose review was evaluated also carries `commit`, `can_approve_over_block` and `settles`
(what an approval over its blocks would name), which the GUI reads.

**Sessions.** Open brainstorm sessions (slug, mode, idea count) and every live presence session (agent, branch,
note, expiry), whatever the scope. A presence record has no role, so no session is classed as a planner: a planner
starts with `specy-road session start --note 'planner: <topic>'` so its note says what it is.

**JSON.** `--status --json` prints one object with `generated_at`, `source` (`branch`, `head`, `fetched`: false),
`goal`, `scope`, `totals`, `held`, `active`, `ready`, `waiting`, `awaiting_merge`, `not_pickable`, `estimate`
(`method`, `inputs`, `earliest`, `latest`, `reason`), `decisions` (`ledger`, `ledger_outside_scope`, `held`,
`gui_pending`),
`sessions` (`brainstorm`, `presence`) and `missing`.

**Watch.** `--status --watch [MINUTES]` prints the report again after each interval, each after a separator line
with its `last updated` time, until Ctrl+C (exit 0); with `--json` each report is one line. The interval is
MINUTES, else `grind.status_interval_minutes` in `roadmap/git-workflow.yaml`, else 30; a value below 1 exits
2. `--watch` is for a person's terminal: a coordinator in a chat runs `--status` once per interval instead
(the bundled orchestrate and grind-session skills say how).

## The loop

Each cycle:

```mermaid
flowchart LR
  plan[compute plan] --> ready{ready leaf?}
  ready -- no --> blocked[own claim? -> resume or exit 6\nblocked? -> exit 3\nelse no work -> exit 0/2]
  ready -- yes --> pickup[baseline-cmd? then do-next-available-task]
  pickup --> impl[implement: manual signal | hook cmd]
  impl --> pre[pre-finish-cmd?]
  pre --> finish[finish-this-task]
  finish --> stop{stop condition?}
  stop -- no --> plan
  stop -- yes --> tidy[checkout integration branch\n+ optional branch cleanup]
  tidy --> done[exit 0]
```

Before each pickup the planner re-runs, so the loop **stops at blocked work and
gates instead of failing a pickup**: if nothing is ready but leaves are blocked
(dependency or gate), it stops with exit code `3`.

### Blocked, or just already busy?

Running out of ready leaves has two very different causes, reported separately.
An **open claim of your own** — you picked a leaf up and never finished it — is
exit `6` and an `in_flight` event naming the node and its branch:

```text
[grind-session] in_flight: nothing pickable — this worktree already holds a claim on M1.3.2 (feature/rm-tradelog-rest-complete).
  finish it (specy-road finish-this-task), release it (specy-road abort-task-pickup), or re-run with --resume-in-flight.
```

When the branch tip is already **Complete** but the integration branch has not
merged it yet, the message instead points at merge/finish (not implement) and
warns against `abort-task-pickup`, which would delete the finished work.

A **dependency or gate block** is exit `3`, and genuinely needs a human to go
and complete something else first.

The two are checked in that order, and the order matters: they are not mutually
exclusive. Every leaf downstream of your in-flight one is blocked *on it*, so in
a normal grind both buckets are non-empty when the loop stops, and only the claim
tells you what to do next.

**`--resume-in-flight`** turns the first case into a resumed cycle: the branch is checked out, the brief and prompt are restored if they went missing, and the leaf goes straight to implement and finish without a second pickup.
**After a PM edits an in-flight leaf**, delete `work/prompt-<ID>.md` (and `work/brief-<ID>.md`) and resume: both are rewritten from the current graph and planning sheet; an existing one is kept, so a hand edit survives. (`specy-road prompt <ID> --role executor` writes a different file, `work/prompt-<ID>-executor-<model>.md`.)
Only claims
registered to a branch that **exists in this clone** qualify — a claim held by
another lane reaches `active` through the shared registry or an *In Progress*
status, and resuming one would put two implementers on the same node.

A resumed cycle **always runs `--implement-cmd` again**, even when the work is
done and only the review gate stopped finish (exit `1`, or `4` from the pre-finish
hook). A new commit from that run makes earlier READY files and reviews stale.
To finish without re-implementing, use step mode: `--step pickup` (checks out the
claim, never implements) if HEAD is not on it, then `grind-session --step finish
--json --on-complete merge --pre-finish-cmd '<review, then finish-this-task --delegated-mark-for-closure>'`.
Then restart the hook loop without `--resume-in-flight`.

### Asking about one node (`why-blocked`, `list-gates`)

`--plan` answers for the whole session; these two answer narrower questions
without rendering the plan and reading it back.

**`specy-road why-blocked <NODE_ID>`** explains why one node is not pickable.
Unlike the plan's `waiting_on`, which lists only immediate dependencies, it walks
the chain **transitively** — the item actually worth working is usually two or
three hops down — and covers the reasons that are not dependencies at all: an
open gate, an existing claim (naming the branch holding it), a container node
that is never picked up directly, or a missing codename.

```text
M2.4 is waiting on 1 unmet dependency/dependencies.

waiting on:
  - M2.3 [Not Started] Ledger export
    - M2.1 [In Progress] Trade log REST — claimed on feature/rm-tradelog-rest
```

It exits `1` when the node really is blocked or gated, `0` when it is pickable or
already closed, and `2` for an unknown id, so a supervisor can branch on the
answer without parsing prose. `--json` returns the same structure.

**`specy-road list-gates`** lists gate nodes that are not `Complete` and what each
blocks. `--under <NODE_ID>` scopes by the **work being blocked**, not by where the
gate is defined, because a phase is routinely held by a gate defined elsewhere.

### Implement modes

- **`manual`** (default): after pickup the loop waits for a *ready signal*. Create
  the signal file (`--ready-signal`, default `work/.session-ready`) — or press
  Enter on a TTY — once implementation is done. Best for a human in the loop.
- **`hook`**: runs `--implement-cmd` per cycle (autonomous). The command receives
  env vars: `SPECY_ROAD_NODE_ID`, `SPECY_ROAD_BRANCH`, `SPECY_ROAD_BRIEF`,
  `SPECY_ROAD_PROMPT`, `SPECY_ROAD_REPO_ROOT`. A non-zero exit stops the session.

### Driving the loop from an IDE agent (step mode)

Hook mode needs a process that runs the whole session, which an IDE chat pane
is not. `--step` turns the loop inside out: the agent session is the
coordinator, and each call runs one phase and exits.

```bash
specy-road grind-session --step pickup --json --on-complete merge   # -> picked | resumed
# implement work/prompt-<ID>.md (a fresh sub-agent per leaf, or `worker delegate` + `worker sync --wait`), verify, review
specy-road grind-session --step finish --json --until M7.6         # -> finished [+ stopped]
```

| Step | Does | Exit |
| --- | --- | --- |
| `pickup` | resumes this clone's open claim (`resumed`), else claims the next ready leaf (`picked`); never implements | `0`; `1` resume failed; `5` pickup failed; `3` / `2` nothing pickable |
| `finish` | `--pre-finish-cmd` then `finish-this-task` on the checked-out `feature/rm-*` claim; `stopped until_reached` when it was `--until` | `0`; `4` pre-finish failed; `1` finish failed, or HEAD is not a claim (`hook_failed phase=locate_claim`) |

Pickup checks for an open claim **before** a ready leaf, the reverse of the
loop, so re-running it after an interruption lands on the same leaf instead of
stacking a second claim. Ownership still needs a registry row and a local
branch. Finish decides the claim by the current branch alone, so several open
claims are never ambiguous.

Step mode rejects `--implement-mode hook`, `--implement-cmd`, `--plan` and
`--delete-merged-branches`. `--max-leaves` and `--max-cycles` do not apply:
the agent decides when to stop. With the review gate on, the coordinator arranges an
independent review. Once the reviewer files its verdict and the gate passes, the coordinator runs `finish-this-task --delegated-mark-for-closure` between
implement and finish; see [orchestration.md](orchestration.md#unattended-loops).
Any step that modifies files runs **before** review, because a later commit
makes the reviews stale, so `--pre-finish-cmd` here should only check. To wait for a delegated worker between steps, run `specy-road worker sync --wait` instead of a sleep loop: it returns on the worker's next event ([orchestration-workers.md](orchestration-workers.md#the-loop)).

**Usage limits** are the agent harness's to handle. Claude Code 2.1.234+ waits
out a limit in an interactive session and carries on when *Continue
automatically at usage limit* is on. Sub-agents in flight are lost, so re-run
`--step pickup` (it reports `resumed`) and start a fresh executor. Grok Build and
Codex have no auto-continue; re-run pickup when the chat resumes. In-session
schedulers such as `/loop` stop with the session and are blocked by the same
limit, so they can poll but cannot restart one. The installed
`specyrd-grind-session` command carries the full protocol for the agent.

### Baseline and pre-finish hooks

`--baseline-cmd "make test"` runs in each pickup on the integration branch, after
the sync and before the claim: a red base is caught before a leaf inherits it, and
no implementer "fixes" failures it did not cause. Failure claims nothing and stops
the session (exit `5`); `--baseline-warn` only warns. Default: the `checks:` entries
with `when: baseline` in `git-workflow.yaml`. Writes under `work/` are allowed; any other file change, a new
HEAD or a branch switch refuses the pickup, even with `--baseline-warn`.
`--pre-finish-cmd "make test && specy-road validate"` runs before `finish-this-task`;
a non-zero exit stops the session (exit `4`) and leaves the feature branch intact.

### Running Claude as the implementer

Claude Code is a valid `--implement-cmd`, with one wrinkle no other agent has: a
Claude account hits **timed session limits**, and the hook then exits non-zero
through no fault of the implementation. An overnight grind should not end there,
so when the command is the Claude CLI the loop reads its output, waits for the
stated reset, and resumes **the same Claude session**:

```bash
specy-road grind-session --until M7.6 --on-complete merge --json \
  --implement-mode hook \
  --implement-cmd 'claude -p --permission-mode acceptEdits "$(cat "$SPECY_ROAD_PROMPT")"'
```

Detection is by the command itself — the first word must be `claude`. Grok Build and
every other agent keep today's behaviour exactly: one run, and a non-zero exit
stops the session.

What the loop will and will not wait for:

| Claude said | grind-session does |
| --- | --- |
| a limit with a reset time | emits `usage_limited`, waits until it lifts (plus two minutes), resumes the session |
| a spend limit | stops — no reset time exists to wait for |
| a limit it cannot parse | stops **loudly**, saying the output format may have changed |
| nothing at all, on a signal-shaped exit | emits `implementer_vanished`, re-runs the command after a short backoff — a fresh run, never a `--resume`, because there is no session id to trust |
| anything else non-zero | stops as it always has |

That second-to-last row is deliberately narrow: it needs **both** empty output
**and** a signal-shaped exit code (negative, or 128+). A task that fails and
explains itself still stops the run on the first attempt. What it catches is
something outside the run killing the process — an OOM kill, a machine that
slept, a closed terminal.

Your own flags are passed through untouched. The loop splices `--resume <id>` in
behind the executable and copies the rest of your command byte for byte, so a
`"$(cat "$SPECY_ROAD_PROMPT")"` is re-evaluated on the resumed attempt — the
prompt file is still on disk, because `finish-this-task` has not run. It never
adds `--dangerously-skip-permissions`.

Bounds — CLI flag wins over `roadmap/git-workflow.yaml` (under `grind:`), which
wins over the default:

| Bound | CLI flag | `roadmap/git-workflow.yaml` | Default |
| --- | --- | --- | --- |
| waits per leaf | `--max-limit-waits N` | `grind.max_limit_waits` | 3 |
| ceiling on any one wait | `--max-limit-wait-hours H` | `grind.max_limit_wait_hours` | 6 |
| grace after the stated reset | `--limit-wait-grace-seconds S` | `grind.limit_wait_grace_seconds` | 120 |
| re-runs when it dies silently | `--max-empty-retries N` | `grind.max_empty_retries` | 2 |

If your plan's limit resets on an **8-hour** cadence, the 6h default ceiling
stops the run rather than waiting the extra two hours. Pass
`--max-limit-wait-hours 9`.

**Run hook mode in a terminal, not in an IDE agent pane.** It needs a process
that can be waited on and resumed; a chat panel cannot be. The machine also has
to stay awake for the wait — use `caffeinate`, and `tmux` if you detach. From
an IDE agent, use [step mode](#driving-the-loop-from-an-ide-agent-step-mode).

If you are on Claude Code 2.1.234 or later with *"Continue automatically at usage
limit"* enabled, Claude may ride out the limit itself and exit 0. That is fine:
the loop treats a zero exit as success and does not resume a second time.

### Ending the session

A session that stops on its own terms — a bound reached, or no work left — ends by
checking out the **integration branch**. `finish-this-task` deliberately leaves you
on the feature branch, which is right for one task by hand and wrong for a loop that
merged a dozen.

`--delete-merged-branches` also deletes the `feature/rm-*` branches the session
finished: locally with `git branch -d`, and on the remote too when `--push` was
given. A branch is deleted only if the integration branch already contains it, so a
leaf that fell back to a PR keeps its branch, and never while the cleanup planner's
live rule holds it (an open claim or rollup, a running worker, a live session).
Without the flag the loop prints the exact command instead. The flag is a hidden,
deprecated alias, removed in the release after 0.3.1: it prints one line naming
`specy-road doctor --prune --kind branches`, which removes merged branches after any
session (see [git-workflow.md](git-workflow.md#finding-leftovers-doctor)).

Nothing here changes the exit code, and none of it runs after a failed cycle — a
failure leaves the feature branch exactly as it was so you can fix and resume.

### Requirements for autonomous (hook) runs

For an unattended loop to keep cycling:

- **Leave a clean working tree.** Your `--implement-cmd` (and `--pre-finish-cmd`)
  must **commit** their changes and not leave untracked/uncommitted files — the
  next pickup refuses to run on a dirty tree. Gitignore build artifacts (e.g.
  `__pycache__/`, coverage files) so tools you run in the pre-finish hook do not
  dirty the tree.
- **Land work on the integration branch each cycle** with `--on-complete merge`
  (or `auto`). With `pr`, the just-finished work never reaches the integration
  branch, so the next cycle re-evaluates the same state and downstream stays
  blocked.
- **Implementation review gate.** If `roadmap/git-workflow.yaml` sets
  `require_implementation_review_before_finish: true`, `finish-this-task` requires
  an earned stamp, and `finish-this-task --delegated-mark-for-closure` requires eligible review evidence or an applicable published person decision satisfying `roadmap/orchestration.yaml` (the gate trusts
  each record's self-attested `authored_fix` / `is_coordinator` flags and excludes, by model id, any model
  that wrote a READY on the leaf; READY authorship is cooperative attestation too, so run the reviewer as a separate session).
  For a fully autonomous loop either set the flag to `false`, or have the coordinator’s
  `--pre-finish-cmd` launch an independent reviewer who files its verdict with
  `specy-road review record`. After the reviewer returns, the coordinator script runs `specy-road finish-this-task --delegated-mark-for-closure` — see [orchestration.md](orchestration.md#unattended-loops).

### Examples

```bash
# Autonomous: implement each leaf under M7 with an agent CLI, gate on tests,
# land per-leaf merges, stop after finishing M7.6 (machine-readable events).
specy-road grind-session \
  --under M7 --until M7.6 --on-complete merge --json \
  --implement-mode hook --implement-cmd 'my-agent --prompt "$SPECY_ROAD_PROMPT"' \
  --pre-finish-cmd 'make test && specy-road validate'

# Human-in-the-loop: pick one leaf, implement, then `touch work/.session-ready`.
specy-road grind-session --max-leaves 1 --on-complete merge
```

## Stop conditions

| Flag | Stops when |
| --- | --- |
| `--until NODE_ID` | that node has been finished (inclusive) |
| `--max-leaves N` | N leaves have been finished this session |
| `--under NODE_ID` | only leaves under `NODE_ID` are considered — a parent scopes to its subtree, a leaf id targets exactly that leaf |
| `--max-cycles N` | safety bound on iterations (default 100) |
| *(default)* | no actionable leaves remain |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Ended normally (bound reached, or no actionable work left) |
| `1` | Generic failure — implement hook or `finish-this-task` failed, the resolved `on_complete` was `pr` and the loop refused to start, or `--step finish` found no claim on the current branch |
| `2` | No actionable leaves at start |
| `3` | Blocked on a dependency or gate — human action required |
| `4` | `--pre-finish-cmd` failed |
| `5` | Pickup (`do-next-available-task`) register/commit/git failed, or its `--baseline-cmd` failed |
| `6` | Nothing pickable because **this worktree already holds a claim** |

## JSON events (`--json`)

One JSON object per line. `event` is one of: `plan`, `picked`, `resumed`,
`implementing`, `pre_finish`, `finished`, `blocked`, `in_flight`, `hook_failed`,
`stopped`, `cleanup`, `usage_limited`, `implementer_vanished`. Every event carries
`ts`, UTC to the second, right after `event`. `hook_failed` names a `phase`:
`pickup`, `resume`, `implement`, `pre_finish`, `finish`, or `locate_claim`
(`--step finish` off a claim branch).

**stdout is only JSON.** In `--json` mode the sub-commands' own output — the pickup
banner, the finish log, git — is redirected to **stderr**, so the stream stays
parseable as JSONL. Redirect stderr to a file if you want to keep it.

```json
{"event":"picked","ts":"2026-09-06T12:00:04Z","node_id":"M10.2","branch":"feature/rm-vault-mcp-secrets","brief":"work/brief-M10.2.md","prompt":"work/prompt-M10.2.md"}
{"event":"finished","ts":"2026-09-06T12:31:18Z","node_id":"M10.2"}
{"event":"blocked","ts":"2026-09-06T12:31:20Z","reason":"dependency","waiting_on":["M10.5"],"count":1,"node_id":"M11.1"}
{"event":"in_flight","ts":"2026-09-06T12:31:20Z","node_id":"M1.3.2","codename":"tradelog-rest-complete","branch":"feature/rm-tradelog-rest-complete","count":1,"others":[]}
{"event":"stopped","ts":"2026-09-06T12:31:20Z","reason":"until_reached","node_id":"M11.6"}
{"event":"usage_limited","ts":"2026-09-06T12:10:05Z","node_id":"M10.2","reset_at":"2026-09-06T23:20:00Z","wait_seconds":40620,"attempt":1}
{"event":"implementer_vanished","ts":"2026-09-06T12:12:00Z","node_id":"M10.2","rc":137,"attempt":1,"max_retries":2,"retry_in_seconds":30}
{"event":"cleanup","ts":"2026-09-06T12:31:22Z","integration_branch":"dev","remote":"origin","checked_out":true,"deleted_local":["feature/rm-vault-mcp-secrets"],"deleted_remote":["feature/rm-vault-mcp-secrets"],"failed":[],"warnings":[],"hint":null}
```

## Registry / pre-commit (yamllint) compatibility

Unattended pickup commits `roadmap/registry.yaml` on the integration branch.
specy-road writes that file **yamllint-clean** (block sequences indented), so a
default `yamllint` pre-commit hook does not break the loop. A recommended
consumer `.yamllint`:

```yaml
extends: default
rules:
  document-start: disable   # specy-road files omit the '---' marker
  line-length: disable      # touch zones / paths can be long
```

If you add other YAML to the same hook, keep `roadmap/registry.yaml` writes going
through `specy-road` (do not hand-edit) so the indentation stays consistent.

## Relationship to milestone sessions

- **`grind-session`** drives the *per-leaf* loop (each leaf lands on integration
  via `on_complete`), and `--plan` helps you parallelize across leaves.
- **`milestone start` + `--milestone-subtree`** collects a whole subtree
  onto one rollup branch for a *single* integration PR. Use that when you want one
  PR per milestone instead of per leaf. `grind-session --milestone-subtree` passes
  the flag through to pickup. See [dev-workflow.md](dev-workflow.md#milestone-scoped-execution-rollup-branch).
