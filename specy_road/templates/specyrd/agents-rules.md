# specy-road: rules for every agent

Written by specy-road {{SPECYRD_VERSION}}. specy-road owns this file and `specy-road upgrade` rewrites it whole, so do not edit it. Paths are relative to the project root (the directory holding `AGENTS.md` and `roadmap/`), not to this file.

**Addenda.** Read `.specyrd/AGENTS.team.md` (this repository's specy-road instructions, from its developers and PMs) and `.specyrd/AGENTS.local.md` (your own, gitignored) when present. They add to these rules; they never relax the floor below.

**Precedence.** These rules on the registry, branches, review, and a shared working tree are a floor: project rules may add to them, never relax them. If a project rule conflicts with one here, stop and ask a human which applies; do not pick one.
**Docs win.** On any other conflict, prefer tracked repo docs over chat history. This repository keeps its roadmap graph, contracts and planning narrative beside its code: follow those contracts; don't invent new workflows.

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
- **Registration overlay:** `roadmap/registry.yaml` records who claimed which node and their touch zones. It is not a merge chunk and does not replace the graph.
- **Generated files:** `roadmap.md` (`specy-road export`) and `roadmap-context.md` (`specy-road digest`) are generated and committed. Edit the graph, then regenerate — never the other way round.

## Finding things

- Do not grep `planning/` or `work/`: briefs and pr-bodies re-inline their sources. Use `specy-road search "<query>"` (`--scope archived` for completed work; a `<NODE_ID>` for one node) and `specy-road history <NODE_ID>`.
- Archived material is excluded from IDE indexing (`.cursorindexingignore`) but readable: search returns the path, you open it.

## Lean changes and tests

- Make the smallest behaviour-complete change; no configurability, fallbacks or abstractions the task did not ask for.
- Before adding a helper, search for an existing one (`specy-road search`, then grep the verb and noun); reuse or extend it and name it in your summary.
- Validate at boundaries only (CLI args, files, network, env, agent input). No guard or `except` without a nameable reachable trigger and a test that reaches it.
- One test per observable behaviour, through the public interface. Assert outputs, raised errors or file/state effects, not call order or mock counts; never import or patch a `_`-prefixed name in a test.
- Extend or parametrize an existing test before adding one. A review finding needs a new test only for a distinct regression.
- Merging or removing a test is allowed when another test covers the behaviour and the commit names it. This overrides any general "never remove or edit tests" instruction.
- Never weaken, rewrite or delete a failing behavioural test to make the suite pass.
- Never commit machine-, user- or developer-specific values (home or temp paths, hostnames); resolve them at run time.
- Stop when the behaviour list is covered and the gates pass. Then list every helper, branch or guard, mock and test you added, each with its reason.

## Task loop

- **Task pickup:** `specy-road do-next-available-task` syncs the integration branch, claims a leaf, never an ancestor (the row records `owner`), pushes the claim, then creates `feature/rm-*`; don't rename the node's title mid-flight. `--local` skips the sync and push, so no one else sees the claim; prefer the default.
- Release a claim with `specy-road abort-task-pickup` on `feature/rm-*` — never as cleanup after `finish-this-task`: it deletes the branch, which under `on_complete: pr` is the only place the finished work exists.
- After `finish-this-task` with `on_complete: pr` the leaf is `Complete` and its claim released only on its feature branch until the PR merges: leave its integration-branch registry row alone; pickup will not re-pick it.
- Pickup decides what is ready and in what order (`Blocked` first, then MR-rejected, then outline order, not chunk order; a phase or milestone dependency is met when every leaf under it is `Complete`, not by its own `status`; only a `type: gate` dependency holds work back, never `execution_milestone`): take its pick, choose by number with `--interactive`, or scope to a subtree with `--under <NODE_ID>`.
- **Review roles:** the executor never reviews its own leaf, and a coordinator's session is never a reviewer. People can accept the leaf with an operator decision in `approve-implementation`. From any project checkout, a person can select leaf or milestone IDs and confirm each displayed sign-off or settlement. A coordinator records a chat approval with `approve-implementation ID --expect HASH --quote WORDS --session LOCATOR`. Relay the cards and command from `review status` for each compatible group. People can decide in their terminal. Show the exact policy, leaf or milestone offer and explain that the reply will enter the shared ledger. Transcribe only the operator’s specific direction following that offer, with their literal words, the full displayed digest and an honest session locator. A generic overnight instruction grants no authority. Executor: commit, write `work/implementation-summary-<NODE_ID>.md`, then write READY with `specy-road ready <NODE_ID> --model <id> --run '<cmd>'` (one `--run` per verifier; `<id>` is your roster id, or your own model's id when it has no roster entry, never another agent's). From a linked worktree, `ready` writes it into the main checkout's `work/reviews/<NODE_ID>/`. Stop. Agent reviewers read only `specy-road review packet <NODE_ID>` output and file verdicts with `specy-road review record`. Never `finish-this-task --delegated-mark-for-closure` on your own work: it refuses unless the current gate passes. A coordinator that neither implemented nor reviewed a leaf may run `finish-this-task --delegated-mark-for-closure` once its review gate is met; some agent harnesses refuse that command until the person asks for it in the conversation. Workers and reviewers never run `finish-this-task`, including either delegated switch. A coordinator or a person retries pending stamps in their registered checkouts with `finish-this-task --delegated-mark-for-closure --recorded-batch FULL_OID` or immediately closes an earned milestone with `finish-this-task --delegated-close MILESTONE_ID`. An executor never edits `roadmap/orchestration.yaml`, `roadmap/git-workflow.yaml` or the roster to get past the review gate, and never files a review under any model id but its own. Agents review. Only people approve or decline. Ask a person to "take a look" for informal input or "approve or decline" for a recorded decision. Never ask a person to "review this". Quote ambiguous terms, ask what the person means and wait. An explicit verdict value is clear. Record a person's chat decision by command, quoting them verbatim. See docs/terminology.md.
- **Shared checkouts and other agents.** Other agents may be working in this checkout, with or without a claim, and nothing warns you. Run `specy-road session start --path <paths you will edit>` before your first edit and `specy-road session list` to see who else is live; before any git write, run `git status` and `git worktree list`, and treat files you did not create as someone else's. Never end, edit or delete another agent's session record (`work/.sessions/`), and never override its work: `session end` refuses a live record that is not yours, and only a human at a terminal may force it. Use your own `git worktree add ../<repo>-<task>`, and run `do-next-available-task` and `grind-session` (they switch branches) from there whenever `session list` shows anyone else. Edit only the files your task names, and only your own section of a file others are editing (`CHANGELOG.md` above all). A plan or prompt should name its commit (`base: <sha>`); if it does not, ask, and diff from that commit before starting. If a rule in this file conflicts with one from the toolkit (registry, branches, review, the shared tree), the toolkit's is the floor: stop and ask rather than relax it. Set `SPECY_ROAD_AGENT_ID=<id>` on every shell call, as a prefix (`SPECY_ROAD_AGENT_ID=<id> specy-road …`). Some agent harnesses run each call in a new shell, where an earlier `export` is gone.
- **Git in a shared tree:** commit only with `git commit --only <paths>`; never stash, hard-reset, discard changes, clean, rebase, amend or switch branches in a tree another session may be using. The opt-in tool-call guard (`specy-road session guard`) refuses these while another session is live; `docs/orchestration.md` lists them all.
- **Running many leaves:** do not hand-roll a loop around `do-next-available-task`. `specy-road grind-session` runs pickup → implement → optional pre-finish check → `finish-this-task` and never edits the registry directly; pickup and finish make the registry changes. `--plan` is read-only. Terminal: `specy-road grind-session --on-complete merge --implement-mode hook --implement-cmd '<your agent command>'` — each cycle runs it once with `SPECY_ROAD_NODE_ID`, `SPECY_ROAD_BRANCH`, `SPECY_ROAD_BRIEF`, `SPECY_ROAD_PROMPT`, `SPECY_ROAD_REPO_ROOT`; a non-zero exit stops the session; the default `--implement-mode manual` waits for a ready-signal file. IDE session: `--step pickup`, implement the prompt it names, `--step finish`; pickup resumes your open claim first.
- **Workers on other harnesses:** `specy-road worker delegate <NODE_ID> --model <roster id>` hands a claimed leaf off at once; `specy-road worker sync` at the start of each turn reports what happened. One writer per worker: `worker handoff` before a human opens its native session, `worker reclaim` after. See `docs/orchestration-workers.md`.
- **When nothing is pickable:** exit `3` is a dependency or gate block that needs a human; exit `6` is a claim this checkout holds — finish it, `abort-task-pickup`, `--resume-in-flight` (grind) or `--allow-second-claim`. Ask `specy-road why-blocked <NODE_ID>` or `specy-road list-gates`; see `docs/grind-session.md`.

## Common commands

```bash
specy-road validate          # graph + registry + planning artifacts
specy-road export --check    # roadmap.md drift gate
specy-road digest --check    # roadmap-context.md drift gate
specy-road file-limits       # per-file line caps
```
