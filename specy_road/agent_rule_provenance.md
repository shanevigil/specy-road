# Provenance of the shipped agent rules

For maintainers; no wheel ships this file. It holds the three agent templates in
`specy_road/templates/specyrd/` with a provenance comment on the line after each rule: what
the rule prevents, what enforces it, and where it came from. Each template is its section
below with those comment lines removed, and `tests/test_agents_md_block.py` checks that they
match, so edit a rule in both places. `specy-road chore garden` reports each comment marked
`enforced: advisory` here when it scans a checkout that contains this file.

<!-- template: agents-rules.md -->
# specy-road: rules for every agent

Written by specy-road {{SPECYRD_VERSION}}. specy-road owns this file and `specy-road upgrade` rewrites it whole, so do not edit it. Paths are relative to the project root (the directory holding `AGENTS.md` and `roadmap/`), not to this file.

**Addenda.** Read `.specyrd/AGENTS.team.md` (this repository's specy-road instructions, from its developers and PMs) and `.specyrd/AGENTS.local.md` (your own, gitignored) when present. They add to these rules; they never relax the floor below.
<!-- prevents: a team's or developer's own specy-road notes going unread, or read as permission to relax the toolkit's rules | enforced: advisory; init creates the team file and gitignores the local one, and upgrade never rewrites either | ref: agent-guidance and shared-checkouts design note, 2026-11-04 -->

**Precedence.** These rules on the registry, branches, review, and a shared working tree are a floor: project rules may add to them, never relax them. If a project rule conflicts with one here, stop and ask a human which applies; do not pick one.
<!-- prevents: a project rule quietly relaxing the toolkit's registry, branch, review or shared-tree rules, or an agent picking a side on a conflict | enforced: advisory; validate warns when this file or the AGENTS.md stub is missing or differs from the installed version | ref: agent-guidance and shared-checkouts design note decision 4 -->
**Docs win.** On any other conflict, prefer tracked repo docs over chat history. This repository keeps its roadmap graph, contracts and planning narrative beside its code: follow those contracts; don't invent new workflows.
<!-- prevents: an agent acting on stale chat history over the tracked docs that replaced it | enforced: advisory | ref: the CLAUDE.md block's Non-negotiables before 2026-11-04 -->

### Load order

0. `roadmap-context.md` (`specy-road digest`) — read it before crawling `planning/` or `work/` (brainstorming: run `brainstorm start` before reading this or anything else, then open its `work/brainstorm-*` prompt; round 1 and panel shards must not read the roadmap)
1. `constitution/purpose.md`
2. `constitution/principles.md`
3. `constraints/README.md`

By task:

4. `roadmap/manifest.json` + chunks: your node, parents, dependencies; `planning/<id>_<slug>_<node_key>.md` per node with `planning_dir`, ancestors too
5. `docs/supply-chain-security.md`: dependencies or release
6. `shared/README.md`, then only cited contracts

Focused brief: `specy-road brief <NODE_ID> -o work/brief-<NODE_ID>.md`. Its `## 6. Dependency context` inlines each dependency's `## Intent`: read that instead of dependency sheets, and never paraphrase dependencies in a planning sheet you author.

## Roadmap model

- **Merged graph (source of truth):** `roadmap/manifest.json` lists ordered `includes` of **JSON** chunk files under `roadmap/` (e.g. `phases/M1.json`). That is the data model, not YAML.
<!-- prevents: agents writing a merged YAML roadmap, or editing roadmap.md, instead of the JSON chunks | enforced: specy-road validate loads only the manifest and its includes | ref: docs/roadmap-authoring.md -->
- **Registration overlay:** `roadmap/registry.yaml` records who claimed which node and their touch zones. It is not a merge chunk and does not replace the graph.
<!-- prevents: registry rows treated as graph data, or listed as a manifest include | enforced: specy-road validate checks the registry against the graph separately | ref: docs/git-workflow.md -->
- **Generated files:** `roadmap.md` (`specy-road export`) and `roadmap-context.md` (`specy-road digest`) are generated and committed. Edit the graph, then regenerate — never the other way round.
<!-- prevents: hand edits to generated files that the next export or digest overwrites | enforced: export --check and digest --check drift gates | ref: docs/roadmap-authoring.md -->

## Finding things

- Do not grep `planning/` or `work/`: briefs and pr-bodies re-inline their sources. Use `specy-road search "<query>"` (`--scope archived` for completed work; a `<NODE_ID>` for one node) and `specy-road history <NODE_ID>`.
<!-- prevents: grep hits repeated across briefs and pr-bodies that re-inline one source, flooding the context window | enforced: advisory; search ranks and deduplicates (specy_road/search_index.py) | ref: CHANGELOG v0.2.1-rc1, agent context: digest and search -->
- Archived material is excluded from IDE indexing (`.cursorindexingignore`) but readable: search returns the path, you open it.
<!-- prevents: an agent concluding archived work is gone and redoing it because the IDE index hides it | enforced: the .cursorindexingignore managed block (specy_road/agent_ignores.py) | ref: CHANGELOG v0.2.1-rc1, specyrd init maintains a marked block -->

## Lean changes and tests

- Make the smallest behaviour-complete change; no configurability, fallbacks or abstractions the task did not ask for.
<!-- prevents: speculative options, fallbacks and abstractions nobody asked for | enforced: the reviewer prompt's excess checklist (bundled_scripts/role_prompt.py) | ref: lean-code census design note -->
- Before adding a helper, search for an existing one (`specy-road search`, then grep the verb and noun); reuse or extend it and name it in your summary.
<!-- prevents: a second helper written beside one that already does the job | enforced: the reviewer checklist's Duplicated logic class | ref: lean-code census design note -->
- Validate at boundaries only (CLI args, files, network, env, agent input). No guard or `except` without a nameable reachable trigger and a test that reaches it.
<!-- prevents: defensive guards for impossible states; the census found 41 percent of defensive lines never executed | enforced: the reviewer checklist's Unreachable defence class | ref: lean-code census design note, defensive lines -->
- One test per observable behaviour, through the public interface. Assert outputs, raised errors or file/state effects, not call order or mock counts; never import or patch a `_`-prefixed name in a test.
<!-- prevents: tests pinned to internals that break on a behaviour-preserving refactor | enforced: CI private-import baseline (constraints/test-private-imports-baseline.txt) and the reviewer checklist's Test pins internals class | ref: lean-code census design note, private-name coupling -->
- Extend or parametrize an existing test before adding one. A review finding needs a new test only for a distinct regression.
<!-- prevents: near-duplicate tests; 70 percent of traced tests covered no line of their own | enforced: the reviewer checklist's Overlapping test class | ref: lean-code census design note, whole suite -->
- Merging or removing a test is allowed when another test covers the behaviour and the commit names it. This overrides any general "never remove or edit tests" instruction.
<!-- prevents: redundant tests kept forever because a harness-wide instruction forbids touching tests | enforced: advisory; the commit must name the covering test | ref: lean-code census design note -->
- Never weaken, rewrite or delete a failing behavioural test to make the suite pass.
<!-- prevents: a green suite bought by removing the test that caught the bug | enforced: reviewers judge the diff through review packet | ref: tests/test_lean_rules.py -->
- Never commit machine-, user- or developer-specific values (home or temp paths, hostnames); resolve them at run time.
<!-- prevents: a contributor's home directory, temp paths or hostname published in the repo and its history | enforced: advisory in adopter repos; the toolkit's own CI and pre-commit hooks run scripts/check_public_hygiene.py | ref: AGENTS.md, Lean changes and tests -->
- Stop when the behaviour list is covered and the gates pass. Then list every helper, branch or guard, mock and test you added, each with its reason.
<!-- prevents: open-ended polishing and additions the reviewer never hears about | enforced: review packet flags a summary with no Added inventory (bundled_scripts/review_packet.py) | ref: tests/test_lean_rules.py -->

## Task loop

- **Task pickup:** `specy-road do-next-available-task` syncs the integration branch, claims a leaf, never an ancestor (the row records `owner`), pushes the claim, then creates `feature/rm-*`; don't rename the node's title mid-flight. `--local` skips the sync and push, so no one else sees the claim; prefer the default.
<!-- prevents: two agents claiming one leaf because a claim never reached the remote | enforced: pickup syncs, registers and pushes by default, and claims only leaves; --local is the only opt-out | ref: docs/dev-workflow.md, tests/test_do_next_task_pickup.py -->
- Release a claim with `specy-road abort-task-pickup` on `feature/rm-*` — never as cleanup after `finish-this-task`: it deletes the branch, which under `on_complete: pr` is the only place the finished work exists.
<!-- prevents: finished work lost when abort deletes the only branch that holds it | enforced: finish-this-task warns that abort would delete the branch | ref: CHANGELOG v0.2.3-rc2, finish spells out what on_complete pr leaves behind -->
- After `finish-this-task` with `on_complete: pr` the leaf is `Complete` and its claim released only on its feature branch until the PR merges: leave its integration-branch registry row alone; pickup will not re-pick it.
<!-- prevents: a finished, unmerged leaf claimed and implemented twice | enforced: pickup reads the feature-branch tip (bundled_scripts/do_next_finished_unmerged.py) | ref: tests/test_do_next_finished_unmerged.py, docs/git-workflow.md -->
- Pickup decides what is ready and in what order (`Blocked` first, then MR-rejected, then outline order, not chunk order; a phase or milestone dependency is met when every leaf under it is `Complete`, not by its own `status`; only a `type: gate` dependency holds work back, never `execution_milestone`): take its pick, choose by number with `--interactive`, or scope to a subtree with `--under <NODE_ID>`.
<!-- prevents: agents waiting on a milestone hint or on a parent status nobody flips, or reading a pick in outline order as a bug | enforced: pickup tiers, outline order and rollup dependency satisfaction (bundled_scripts/do_next_available.py) | ref: CHANGELOG v0.1.4, dependency satisfaction follows rollup status; docs/grind-session.md; tests/test_do_next_queue.py -->
- **Review roles:** the executor never reviews its own leaf, and a coordinator's session is never a reviewer. People can accept the leaf with an operator decision in `approve-implementation`. From any project checkout, a person can select leaf or milestone IDs and confirm each displayed sign-off or settlement. A coordinator records a chat approval with `approve-implementation ID --expect HASH --quote WORDS --session LOCATOR`. Relay the cards and command from `review status` for each compatible group. People can decide in their terminal. Show the exact policy, leaf or milestone offer and explain that the reply will enter the shared ledger. Transcribe only the operator’s specific direction following that offer, with their literal words, the full displayed digest and an honest session locator. A generic overnight instruction grants no authority. Executor: commit, write `work/implementation-summary-<NODE_ID>.md`, then write READY with `specy-road ready <NODE_ID> --model <id> --run '<cmd>'` (one `--run` per verifier; `<id>` is your roster id, or your own model's id when it has no roster entry, never another agent's). From a linked worktree, `ready` writes it into the main checkout's `work/reviews/<NODE_ID>/`. Stop. Agent reviewers read only `specy-road review packet <NODE_ID>` output and file verdicts with `specy-road review record`. Never `finish-this-task --delegated-mark-for-closure` on your own work: it refuses unless the current gate passes. A coordinator that neither implemented nor reviewed a leaf may run `finish-this-task --delegated-mark-for-closure` once its review gate is met; some agent harnesses refuse that command until the person asks for it in the conversation. Workers and reviewers never run `finish-this-task`, including either delegated switch. A coordinator or a person retries pending stamps in their registered checkouts with `finish-this-task --delegated-mark-for-closure --recorded-batch FULL_OID` or immediately closes an earned milestone with `finish-this-task --delegated-close MILESTONE_ID`. An executor never edits `roadmap/orchestration.yaml`, `roadmap/git-workflow.yaml` or the roster to get past the review gate, and never files a review under any model id but its own. Agents review. Only people approve or decline. Ask a person to "take a look" for informal input or "approve or decline" for a recorded decision. Never ask a person to "review this". Quote ambiguous terms, ask what the person means and wait. An explicit verdict value is clear. Record a person's chat decision by command, quoting them verbatim. See docs/terminology.md.
<!-- prevents: an agent filing a passing verdict on its own work, or an unattended coordinator closing a gate nobody reviewed, or a policy edit after the claim (CR1) | enforced: finish-this-task --delegated-mark-for-closure refuses without recorded reviews that meet the policy (specy_road/review_gate.py); policy pinned at claim (specy_road/review_policy_pin.py) | ref: docs/orchestration.md, tests/test_mark_implementation_reviewed_gate.py -->
- **Shared checkouts and other agents.** Other agents may be working in this checkout, with or without a claim, and nothing warns you. Run `specy-road session start --path <paths you will edit>` before your first edit and `specy-road session list` to see who else is live; before any git write, run `git status` and `git worktree list`, and treat files you did not create as someone else's. Never end, edit or delete another agent's session record (`work/.sessions/`), and never override its work: `session end` refuses a live record that is not yours, and only a human at a terminal may force it. Use your own `git worktree add ../<repo>-<task>`, and run `do-next-available-task` and `grind-session` (they switch branches) from there whenever `session list` shows anyone else. Edit only the files your task names, and only your own section of a file others are editing (`CHANGELOG.md` above all). A plan or prompt should name its commit (`base: <sha>`); if it does not, ask, and diff from that commit before starting. If a rule in this file conflicts with one from the toolkit (registry, branches, review, the shared tree), the toolkit's is the floor: stop and ask rather than relax it. Set `SPECY_ROAD_AGENT_ID=<id>` on every shell call, as a prefix (`SPECY_ROAD_AGENT_ID=<id> specy-road …`). Some agent harnesses run each call in a new shell, where an earlier `export` is gone.
<!-- prevents: one session's commit landing on another session's paths, an agent ending a peer's session to get past the guard (CR3), and plans written against a commit that has since moved | enforced: session check exits 1 when staged paths overlap another live session's; session end refuses another agent's live record without --force from a terminal (bundled_scripts/session_cli.py); the rest is advisory | ref: agent-guidance and shared-checkouts design note, what happened; tests/test_session_end_others.py -->
- **Git in a shared tree:** commit only with `git commit --only <paths>`; never stash, hard-reset, discard changes, clean, rebase, amend or switch branches in a tree another session may be using. The opt-in tool-call guard (`specy-road session guard`) refuses these while another session is live; `docs/orchestration.md` lists them all.
<!-- prevents: one session's stash, reset, branch switch or git add -A landing on another session's uncommitted work | enforced: session guard denies these while another session is live, once the opt-in harness hooks are installed (specy_road/orchestration/guard/tool_call_guard.py) | ref: docs/orchestration.md, Presence; tests/test_tool_call_guard.py -->
- **Running many leaves:** do not hand-roll a loop around `do-next-available-task`. `specy-road grind-session` runs pickup → implement → optional pre-finish check → `finish-this-task` and never edits the registry directly; pickup and finish make the registry changes. `--plan` is read-only. Terminal: `specy-road grind-session --on-complete merge --implement-mode hook --implement-cmd '<your agent command>'` — each cycle runs it once with `SPECY_ROAD_NODE_ID`, `SPECY_ROAD_BRANCH`, `SPECY_ROAD_BRIEF`, `SPECY_ROAD_PROMPT`, `SPECY_ROAD_REPO_ROOT`; a non-zero exit stops the session; the default `--implement-mode manual` waits for a ready-signal file. IDE session: `--step pickup`, implement the prompt it names, `--step finish`; pickup resumes your open claim first.
<!-- prevents: hand-rolled loops that edit the registry directly and drift from what pickup and finish record | enforced: grind-session drives pickup and finish itself | ref: docs/grind-session.md -->
- **Workers on other harnesses:** `specy-road worker delegate <NODE_ID> --model <roster id>` hands a claimed leaf off at once; `specy-road worker sync` at the start of each turn reports what happened. One writer per worker: `worker handoff` before a human opens its native session, `worker reclaim` after. See `docs/orchestration-workers.md`.
<!-- prevents: two writers on one worker's branch when a human opens its native session mid-run | enforced: worker handoff and reclaim (bundled_scripts/worker_cli.py) | ref: v0.3.1 worker-orchestration design note -->
- **When nothing is pickable:** exit `3` is a dependency or gate block that needs a human; exit `6` is a claim this checkout holds — finish it, `abort-task-pickup`, `--resume-in-flight` (grind) or `--allow-second-claim`. Ask `specy-road why-blocked <NODE_ID>` or `specy-road list-gates`; see `docs/grind-session.md`.
<!-- prevents: an unattended loop retrying a block that needs a human, treating its own open claim as a dependency block, or one checkout claiming a second leaf | enforced: grind-session exit codes 3 and 6 (bundled_scripts/grind_session_events.py); do-next-available-task exit 6 (bundled_scripts/do_next_task_held_claim.py) | ref: docs/grind-session.md -->

## Common commands

```bash
specy-road validate          # graph + registry + planning artifacts
specy-road export --check    # roadmap.md drift gate
specy-road digest --check    # roadmap-context.md drift gate
specy-road file-limits       # per-file line caps
```
<!-- template: agents-md-block.md -->
## specy-road

Written by specy-road {{SPECYRD_VERSION}} (minimum {{SPECYRD_VERSION}}); `specy-road upgrade` rewrites only this section. The rest is the project's own.

**Read `.specyrd/AGENTS.md` before responding to a person or doing roadmap, registry or git work:** it holds specy-road's full rules (load order, task loop, review, lean changes). Then read `.specyrd/AGENTS.team.md` (this repository's additions) and `.specyrd/AGENTS.local.md` (yours, gitignored) when present; they add to the rules, never relax the floor below.
<!-- prevents: an agent working from this stub alone, or reading the addenda as permission to relax the toolkit's rules | enforced: advisory; validate warns when this stub or .specyrd/AGENTS.md is missing or stale | ref: agent-guidance and shared-checkouts design note, 2026-11-04 -->

The rules below hold even if you read nothing else:

- **Floor:** specy-road's rules on the registry, branches, review and a shared working tree are a floor; project rules may add to them, never relax them. On a conflict, stop and ask a human.
<!-- prevents: a project rule or addendum quietly relaxing the toolkit's rules, or an agent picking a side on a conflict | enforced: advisory | ref: agent-guidance and shared-checkouts design note decision 4 -->
- **Shared checkout:** other agents may be working here. Before any git write run `git status` and `git worktree list`, treat files you did not create as someone else's, and work in your own worktree. Never end, edit or delete another agent's session record, and never override its work: `session end` refuses a live record that is not yours.
<!-- prevents: one session's commit or cleanup landing on another session's uncommitted work, or an agent ending a peer's session to get past the guard (CR3) | enforced: session check exits 1 when staged paths overlap another live session's; session end refuses another agent's live record without --force from a terminal (bundled_scripts/session_cli.py) | ref: agent-guidance and shared-checkouts design note, what happened; tests/test_session_end_others.py -->
- **Git writes:** commit only with `git commit --only <paths>`; never stash, hard-reset, discard changes (`git restore`, `git checkout -- <path>`), clean, rebase, amend or switch branches in a tree another session may be using. The opt-in tool-call guard refuses all of these, and `git add -A`/`commit -a`, while another session is live.
<!-- prevents: a stash, reset, discard, branch switch or git add -A destroying or capturing another session's work, which no later step can undo | enforced: session guard denies these while another session is live, once the opt-in harness hooks are installed (specy_road/orchestration/guard/tool_call_guard.py) | ref: docs/orchestration.md, Presence; tests/test_tool_call_guard.py -->
- **Claims:** `specy-road do-next-available-task` registers the claim on the integration branch, then creates `feature/rm-<codename>`; take roadmap work only that way, and never hand-edit `roadmap/registry.yaml`.
<!-- prevents: two agents implementing one leaf because a claim was hand-written or never reached the remote | enforced: pickup syncs, registers and pushes by default | ref: docs/git-workflow.md, tests/test_do_next_task_pickup.py -->
- **Abort:** never run `specy-road abort-task-pickup` as cleanup after `finish-this-task`: it deletes the branch, which under `on_complete: pr` is the only place the finished work exists.
<!-- prevents: finished work lost when abort deletes the only branch that holds it | enforced: finish-this-task warns that abort would delete the branch | ref: CHANGELOG v0.2.3-rc2, finish spells out what on_complete pr leaves behind -->
- **Review:** never review your own leaf or run `finish-this-task --delegated-mark-for-closure` on it. A coordinator that neither implemented nor reviewed a leaf may run `finish-this-task --delegated-mark-for-closure` once its review gate is met; some agent harnesses refuse that command until the person asks for it in the conversation. Never edit `roadmap/orchestration.yaml`, `roadmap/git-workflow.yaml` or the roster to pass the gate, or file a review under another model id. Agents review; only people approve or decline. Ask people to "take a look" or to "approve or decline", never to "review this". If a term is ambiguous, ask first. See docs/terminology.md.
<!-- prevents: work merged with no independent review, or a policy edit after the claim (CR1) | enforced: finish-this-task --delegated-mark-for-closure refuses without recorded reviews that meet the policy (specy_road/review_gate.py); pinned at claim (specy_road/review_policy_pin.py) | ref: docs/orchestration.md, tests/test_mark_implementation_reviewed_gate.py -->
- **Generated files:** never hand-edit `roadmap.md` or `roadmap-context.md`; edit the graph under `roadmap/`, then run `specy-road export` and `specy-road digest`.
<!-- prevents: hand edits to generated files that the next export or digest silently overwrites, or that drift from the graph | enforced: export --check and digest --check drift gates | ref: docs/roadmap-authoring.md -->
<!-- template: claude-md-block.md -->
## specy-road

Written by specy-road {{SPECYRD_VERSION}}; `specy-road upgrade` rewrites only this section. Everything outside the markers around it is yours.

@{{PROJECT_PREFIX}}.specyrd/AGENTS.md
@{{PROJECT_PREFIX}}.specyrd/AGENTS.team.md

- The two imports above are specy-road's rules for every agent and this repository's additions to them; Claude Code loads both with this file. Read `{{PROJECT_PREFIX}}.specyrd/AGENTS.local.md` too when it exists (personal, gitignored). Addenda add to the rules, never relax them.
<!-- prevents: Claude Code sessions missing the rules that AGENTS.md only points at | enforced: Claude Code expands @ imports at launch; validate counts the imported files | ref: https://code.claude.com/docs/en/memory, Import additional files -->
- Claude Code skips `{{PROJECT_PREFIX}}AGENTS.md` while this file exists, so the project's own rules there reach you only if this file imports it (`@{{PROJECT_PREFIX}}AGENTS.md`, outside these markers).
<!-- prevents: a team's AGENTS.md rules silently unread in every Claude Code session | enforced: advisory | ref: https://code.claude.com/docs/en/memory, When Claude Code reads AGENTS.md -->
