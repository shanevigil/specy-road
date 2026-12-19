# Roadmap index

<!-- specy-road: generated index from merged roadmap (manifest.json + chunk files) — do not edit by hand -->

Gate maps milestone execution: **Human-led** / **Agentic-led** / **Mixed**. All leaf tasks are agentic by design.

Status shown is the **computed rollup status**: for leaves, the node's own status; for non-leaves, the roll-up over leaf descendants (Complete when every leaf descendant is Complete; otherwise the most-pressing non-complete status).

| ID | Title | Type | Gate | Status |
|----|-------|------|------|--------|
| `M16` | lean core: harden and optimize code and docs, all delivered functionality kept | phase | — | Not Started |
| `M16.1` | Freeze, rules, parity harness and baselines | milestone | — | In Progress |
| `M16.1.1` | Parity harness: command inventory, golden --help transcripts, an end-to-end leaf loop and dogfood outputs | task | Agentic-led | Complete |
| `M16.1.2` | Parity harness: a review-gate decision table covering every review policy | task | Agentic-led | Complete |
| `M16.1.3` | Triage: the maintainer decides each held feature leaf not absorbed by an M16 leaf | task | Human-led | Complete |
| `M16.1.4` | Constitution names orchestration as part of the product, bounds scope with a 'not' list, and drops contradictions | task | Agentic-led | Complete |
| `M16.1.5` | AGENTS.md is the one agent entry with a task-conditional load order; CLAUDE.md is a pointer | task | Agentic-led | Complete |
| `M16.1.6` | Review-policy evidence: how often each optional review policy changed a gate outcome | task | Mixed | Complete |
| `M16.1.7` | Baseline metrics, a coverage floor in CI, and the M16 working rules written down | task | Agentic-led | Complete |
| `M16.1.8` | A 100-character line-width report against a baseline, and the consumer file-limit default decided | task | Agentic-led | Complete |
| `M16.1.9` | Tests: public scenarios for milestone sessions, rollup and reconcile, written before the milestone and nested-repo fold | task | Agentic-led | Complete |
| `M16.1.10` | Tests: public scenarios for outline moves, edit-field setters, archive, scaffold and update, written before the CRUD fold | task | Agentic-led | Complete |
| `M16.1.11` | Ruff quality rule families reported per file against a baseline, with per-release totals | task | Agentic-led | Complete |
| `M16.1.12` | Shipped agent templates carry no maintainer provenance comments | task | — | Complete |
| `M16.2` | Mechanical clean-up, layering and the in-process CLI | milestone | — | In Progress |
| `M16.2.1` | Delete dead and unwired code from a decided list, and add vulture as an advisory CI step | task | Agentic-led | Complete |
| `M16.2.2` | Shared clock and atomic-write helpers replace the nine now() copies and the hand-written atomic writers | task | Agentic-led | Complete |
| `M16.2.3` | Git queries and registry I/O go through one helper each | task | Agentic-led | Complete |
| `M16.2.4` | One roadmap index answers every graph query: by id, by key, effective dependencies, unmet, ready | task | Agentic-led | Complete |
| `M16.2.5` | Library modules imported by the package move out of bundled_scripts | task | Agentic-led | Complete |
| `M16.2.6` | A committed report of the import cycles and package-to-entry-point imports | task | Agentic-led | Complete |
| `M16.2.7` | Break the 45-module import cycle through the graph loader, the brief and validate | task | Agentic-led | Complete |
| `M16.2.8` | Break the 25-module import cycle between roadmap CRUD, worker ops and the chore CLI | task | Agentic-led | Complete |
| `M16.2.9` | Commands run in the CLI's process: no python -m re-launch, no cwd globals | task | Agentic-led | Complete |
| `M16.2.10` | Every command exposes build_parser(), imports lazily and shares the common argument helpers | task | Agentic-led | Complete |
| `M16.2.11` | One SpecyError base for the 15 error classes, printed and turned into an exit code once | task | Agentic-led | Complete |
| `M16.2.12` | Review packets and prompts show a held milestone's rollup as the public loader does | task | Agentic-led | Complete |
| `M16.2.13` | The review stack stops importing the graph loader: roadmap_load and review_gate leave the shared import cycle | task | Agentic-led | Complete |
| `M16.3` | Orchestration state model and the cap-driven folds | milestone | — | In Progress |
| `M16.3.1` | Orchestration subpackage with one public interface and one state model for the gate, the CLI and the PM GUI | task | Agentic-led | Complete |
| `M16.3.2` | Fold the cap-driven splits in pickup and finish into their parents | task | Agentic-led | Complete |
| `M16.3.3` | Nested-repo landing folds into nested_repos, breaking its cycle, and the two session-file readers become one | task | Agentic-led | Complete |
| `M16.3.4` | One LLM client module replaces the provider code inside review_node | task | Agentic-led | Complete |
| `M16.3.5` | The brainstorm CLI becomes two modules and the three managed-block writers share one engine | task | Agentic-led | Complete |
| `M16.3.6` | Fold the remaining single-importer siblings from the code report's misc list | task | Agentic-led | Complete |
| `M16.3.7` | Fold the PM UI server and roadmap CRUD splits, after the orchestration snapshot is fixed | task | Agentic-led | Complete |
| `M16.4` | One command surface and one checks: config (aliases kept for rc5) | milestone | — | In Progress |
| `M16.4.1` | doctor --prune is the one cleanup path; branches prune, registry-prune and the grind cleanup become aliases | task | Agentic-led | Complete |
| `M16.4.2` | upgrade absorbs the refresh commands and prints one report of what changed for the repo; update becomes self-update | task | Agentic-led | Complete |
| `M16.4.3` | review status, review packet, and decisions --kind lesson replace handoff status, review list, review-packet and lessons | task | Agentic-led | Complete |
| `M16.4.4` | milestone and planning command groups, and archive --hard-remove replaces archive-node | task | Agentic-led | Complete |
| `M16.4.5` | One checks: block replaces baseline_cmd, land_check_cmd and verify_cmd with the same commands at the same points | task | Agentic-led | Complete |
| `M16.5` | Orchestration subpackage, roster split and review-gate folds | milestone | — | In Progress |
| `M16.5.1` | Worker runtime moves into orchestration/workers with import-path edits only | task | Agentic-led | Complete |
| `M16.5.2` | worker_ops parts and the worker siblings fold into their parents, and the module-class swap goes | task | Agentic-led | Complete |
| `M16.5.3` | Roster, model profiles, harness facts, orchestrate and role prompts move into orchestration | task | Agentic-led | Complete |
| `M16.5.7` | Shared-checkout guard and session presence move into orchestration | task | Agentic-led | Complete |
| `M16.5.9` | Grind session and its plan move into orchestration, read the index and the snapshot, and fold their cap siblings | task | Agentic-led | Complete |
| `M16.5.10` | Chore, decision and lesson records share internal adapters and keep their files byte for byte | task | Agentic-led | Complete |
| `M16.5.11` | Grind settings move under grind: in git-workflow.yaml, migrated by upgrade | task | Agentic-led | Complete |
| `M16.5.12` | Fold the review gate fragments; no review policy is deprecated | task | Agentic-led | Complete |
| `M16.5.13` | The review packet fragments fold into review_packet | task | Agentic-led | Complete |
| `M16.6` | Docs and tests reorganised by topic | milestone | — | In Progress |
| `M16.6.1` | Docs by topic: design notes out of docs/, one workers doc, folded small docs, no pinned release candidate, one GUI extra | task | Agentic-led | Complete |
| `M16.6.2` | suggested_prompts follow the real formats: CLI authoring, complete deliverables, no restated rules, nested layout | task | Agentic-led | Complete |
| `M16.6.3` | Tests: tests/support primitives, and the four heaviest cross-imported test files switch to them | task | Agentic-led | Complete |
| `M16.6.4` | Tests: every other cross-file import, copied helper and hand-written manifest moves to tests/support | task | Agentic-led | Complete |
| `M16.6.5` | Tests: files move into unit, flows, cli, gui and repo lanes, moves only | task | Agentic-led | Complete |
| `M16.6.6` | Tests: per-leaf and per-round test files fold into the file for the module or flow they test | task | Agentic-led | Complete |
| `M16.6.7` | Integrity follows moved test files: a renamed test file and its tests are not removals | task | Agentic-led | Complete |
| `M16.6.8` | Worker tests wait for a finished worker under the workers lock, so the lease race stops failing gates | task | Agentic-led | Complete |
| `M16.6.9` | Docs name the moved test files at their lane paths | task | Agentic-led | Complete |
| `M16.7` | Test dedupe, public seams, properties and the smoke lane | milestone | — | In Progress |
| `M16.7.1` | Tests: a committed dedupe worklist per subsystem names each removal and the assertion that covers it | task | Agentic-led | Complete |
| `M16.7.2` | Tests: apply the dedupe worklist for review gate | task | Agentic-led | Complete |
| `M16.7.3` | Tests: apply the dedupe worklist for worker | task | Agentic-led | Complete |
| `M16.7.5` | Tests: apply the dedupe worklist for the rest | task | Agentic-led | Complete |
| `M16.7.6` | Tests: public seams replace private-name patches, and no test sleeps on the wall clock | task | Agentic-led | Complete |
| `M16.7.7` | Tests: five named properties replace the single-input tests they cover | task | Agentic-led | Complete |
| `M16.7.8` | Tests: a CLI smoke lane and in-process CLI tests, held to the effectiveness measures the maintainer chooses | task | Agentic-led | Complete |
| `M16.8` | rc5 close, alias window, end-to-end pass and the 0.3.1 tag | milestone | — | Not Started |
| `M16.8.1` | rc5 close: lean metrics measured against the baseline | task | Mixed | Complete |
| `M16.8.4` | Pre-release pass in the agentic sandbox: release runbook section 3 with the three apps, on a branch-head wheel, before the 0.3.1 release candidate | task | Agentic-led | Complete |
| `M16.8.5` | Gate: a 0.3.1 release candidate is published to TestPyPI | gate | Human-led | Not Started |
| `M16.8.6` | Gate: the maintainer has tried the release candidate in their dependent projects | gate | Human-led | Complete |
| `M16.8.8` | Release docs for 0.3.1: README, docs, prompts and the CHANGELOG brought in line with what ships | task | — | Complete |
| `M16.8.9` | Gate: ready to tag 0.3.1 | gate | Human-led | Not Started |
| `M16.8.10` | Gate: 0.3.1 tagged | gate | Human-led | Not Started |
| `M16.8.11` | Two tests pass in the CI environment: Node 20 and a dev-only install | task | Agentic-led | Complete |
| `M16.8.12` | Three tests pass in the CI environment: CI variables set and git 2.48 or later | task | Agentic-led | Complete |
| `M16.8.13` | upgrade records the running version, writes a missing roadmap.md, keeps the migrated checks' comments and reports paths from one base | task | Agentic-led | Complete |
| `M16.8.14` | PM GUI: Status asks for a scope instead of showing an error, and Publish confirms what it committed | task | Agentic-led | Complete |
| `M16.8.15` | Release runbook and promotion tooling match how this line is released | task | Agentic-led | Complete |
| `M16.8.16` | Hints and messages name current commands, and registry-prune stays the command that removes a stale registry row | task | Agentic-led | Complete |
| `M16.8.17` | brainstorm start does not silently reopen a session, and docs say what the scaffold ignores | task | Agentic-led | Complete |
| `M16.8.18` | An operator decision carries across the registry stamp mark-implementation-reviewed writes | task | Agentic-led | Complete |
| `M16.8.19` | pyproject.toml declares its license as an SPDX string | task | Agentic-led | Complete |
| `M16.8.20` | A nested project root can keep specy-road's block out of the git-root CLAUDE.md, and this checkout is upgraded | task | Mixed | Complete |
| `M16.8.21` | A repeatable clean-environment run of the harness rows on the host | task | Mixed | Complete |
| `M16.8.22` | Shipped templates and public files carry no private process material | task | Agentic-led | Complete |
| `M16.8.23` | finish-this-task in merge mode refuses a leaf claimed on another branch, and the docs name the workaround | task | Agentic-led | Complete |
| `M16.8.24` | The reviewer answer parser keeps a block that has text after it, and a --run review gets one repair turn | task | Agentic-led | Complete |
| `M16.8.25` | apply --help states the entry format, and the plan view lists a gate nothing depends on yet | task | Agentic-led | Complete |
| `M16.8.26` | rc6 cleanup: upgrade.py split below the 750-line alert, a ref-named profile read is re-read after the ref moves, and stale alias and brainstorm wording fixed | task | Agentic-led | Complete |
| `M16.8.27` | rc6 trust cleanup: the --run repair turn launches through checked() and the answer parser keeps its block in linear time | task | Agentic-led | Complete |
| `M16.8.28` | Grok Build rename (docs and templates): adopter-facing prose names Grok Build (formerly Cursor); every cursor identifier, .cursor/ path and agent command is unchanged | task | Agentic-led | Complete |
| `M16.8.29` | Grok Build rename (messages): the warnings and notes specy-road prints name Grok Build; the commands, flags and harness values they show are unchanged | task | Agentic-led | Complete |
| `M16.8.30` | Cursor model resolution: a cursor roster entry launches its own id before the profile's api_id, and a model mismatch says what was requested, what ran and where the request came from | task | Agentic-led | Complete |
| `M16.8.31` | abort-task-pickup releases a --worktree claim from the leaf's own worktree, never switching the shared main checkout, and can park the branch instead of deleting it | task | Agentic-led | Complete |
| `M16.8.32` | review accept-policy --all-open names claims with unavailable branch refs and accepts readable policy changes after confirmation | task | Agentic-led | Complete |
| `M16.8.33` | A sibling-only leaf keeps its approvals past mark-implementation-reviewed | task | Agentic-led | Complete |
| `M16.8.34` | Check the requested outcome and its satisfiability before delegation | task | Agentic-led | Complete |
| `M16.8.36` | Surface an impossible A# at pickup or on its first counting review block | task | Agentic-led | Complete |
| `M16.8.38` | Give a linked-worktree Codex executor the narrow handoff grant | task | Agentic-led | Complete |
| `M16.8.39` | Warn when a Codex worker runs without project-local hooks | task | Agentic-led | Complete |
| `M16.8.40` | Classify Cursor shell denials from direct refusal diagnostics | task | Agentic-led | Complete |
| `M16.8.41` | Committed authority and schema | task | Agentic-led | Complete |
| `M16.8.42` | Prove roadmap reconciliation | task | Agentic-led | Complete |
| `M16.8.43` | Propagate child roles and identify direct callers | task | Agentic-led | Complete |
| `M16.8.44` | Resolve trusted review tier | task | Agentic-led | Complete |
| `M16.8.45` | Operator leaf decisions and solo closure | task | Agentic-led | Complete |
| `M16.8.46` | Committed deferral and criterion answers | task | Agentic-led | Complete |
| `M16.8.47` | Confirm a policy batch | task | Agentic-led | Complete |
| `M16.8.48` | Quoted execution and audit | task | Agentic-led | Complete |
| `M16.8.49` | Publish feature after strict landing | task | Agentic-led | Complete |
| `M16.8.50` | One handoff and batch settlement | task | Agentic-led | Complete |
| `M16.8.51` | Compare the reviewed and integration contract | task | Agentic-led | Complete |
| `M16.8.52` | PM approval handoff | task | Agentic-led | Complete |
| `M16.8.53` | Re-roster incidental human fixtures | task | Agentic-led | Complete |
| `M16.8.54` | Identify hand-filed agent evidence and reserve review for agents | task | Agentic-led | Complete |
| `M16.8.55` | Upgrade preserves committed implementation summaries | task | Agentic-led | Complete |
| `M16.8.56` | Review and validation recognize same-repository worktrees, and the agent load order renders correctly | task | Agentic-led | Complete |
| `M16.8.57` | Keep claims and settlements valid across scheduling edits | task | Agentic-led | Complete |
| `M16.8.58` | Reserve review for agents and approval for people throughout the toolkit | task | Agentic-led | Complete |
| `M16.8.59` | File agent verdicts as pass or block and preserve historical evidence | task | Agentic-led | Complete |
| `M16.8.61` | Apply the maintainer's chosen command and argument names | task | Agentic-led | Complete |
| `M16.8.62` | Gate: naming experiment complete and command mapping recorded | gate | Human-led | Complete |
| `M16.8.63` | Finish lands a reviewed fix on the same leaf after a failed landing | task | Agentic-led | Complete |
| `M16.8.64` | Prefer unflagged executors and reviewers and require committed roster opt-in for a model with recorded guidance bypass | task | Agentic-led | Complete |
| `M16.8.65` | At the reviewed commit, only siblings covered by the leaf’s touch zones can stale its review, from either checkout | task | Agentic-led | Complete |
| `M16.8.66` | Keep the worker lease when the observer cannot establish process death | task | Agentic-led | Complete |
| `M16.8.67` | Show the coordinator's presence ID and carry it across shells and hooks | task | Agentic-led | Complete |
| `M16.8.68` | Show the executor's first-turn input and include an explicit coordinator note | task | Agentic-led | Complete |
| `M16.8.69` | Count executed reviewer commands separately from inspections and refused attempts | task | Agentic-led | Complete |
| `M16.8.70` | Give each delegated worker its own presence ID and retire the correct session | task | Agentic-led | Complete |
| `M16.8.71` | Approve selected implementations from any project checkout | task | Agentic-led | Complete |
| `M16.8.72` | Judge held workers against their own integration refs | task | Agentic-led | Complete |
| `M16.8.73` | Preserve leaf-local review files before pruning a worktree | task | Agentic-led | Complete |
| `M16.8.74` | Refuse alternate-line pickup when its review rules differ from the trusted policy | task | Agentic-led | Complete |
| `M16.8.75` | Let finish wait for the landing push and recover the checked commit | task | Agentic-led | Not Started |
| `M16.8.76` | Require a person-confirmed receipt to defer review blocks | task | Agentic-led | Complete |
| `M16.8.77` | Pass the release container's git version and clean identity | task | Agentic-led | Complete |
| `M16.8.78` | Hold a review contract when the committed policy cannot be read | task | Agentic-led | Complete |
| `M16.8.79` | Keep a person's tracked edits when a landing fails | task | Agentic-led | Complete |
| `M16.8.80` | Narrow or state the Codex linked-worktree write access | task | Agentic-led | Complete |
| `M16.8.81` | Document the review-policy and integration-branch rules adopters hit on rc67, and name each cause in review status | task | Agentic-led | Complete |
| `M16.8.82` | A Codex worker in a linked worktree can commit on the Codex versions specy-road supports, or the docs name the minimum version | task | — | Complete |
| `M16.8.83` | The docs say approve-implementation's interactive-terminal check is a tripwire against accidental agent use, not a security boundary | task | — | Complete |
| `M16.8.84` | Worker, upgrade and plan output says only what happened, and the docs cover the rc67 gaps adopters found | task | — | Complete |
| `M16.8.85` | Review, finish and pickup messages speak to the right reader, and the docs show how to allow the closure command once | task | — | Complete |
| `M16.8.86` | State who may run the delegated closure, and say plainly when a leaf is not landed yet | task | — | Complete |
| `M16.8.87` | Bump the PM GUI's vite past the dev-server advisory so the release CI passes | task | — | Complete |
| `M16.8.88` | Refuse abort while a starting worker is in the leaf, and delete three dead deferral functions | task | — | Complete |
| `M16.8.89` | Make the golden, version-skew and upgrade-preview tests pass at a final release version | task | — | Not Started |
| `M17` | 0.3.1: PM GUI shows orchestration and worktree state, built in parallel with M16 | phase | Human-led | Complete |
| `M17.1` | Gate: maintainer signs off the orchestration panels' information design and the read-only scope for 0.3.1 | gate | Human-led | Complete |
| `M17.2` | PM GUI: orchestration snapshot types, a mock snapshot and a pure view model, tested against the mock | task | Agentic-led | Complete |
| `M17.3` | PM GUI: a read-only Orchestration drawer lists workers per leaf with state, harness and model, account, last activity and flags | task | Agentic-led | Complete |
| `M17.4` | PM GUI: per-leaf orchestration detail shows worktrees with dirty and ahead/behind, the READY commit, review verdicts with fresh-for-head, and the gate state | task | Agentic-led | Complete |
| `M17.5` | PM GUI: the outline shows one orchestration badge per leaf for claims, holds, running or failed workers and review state, linking into the drawer | task | Agentic-led | Complete |
| `M17.6` | Orchestration snapshot schema 2: optional fields for the PM GUI (worker account, last activity and flags; worktree ahead/behind; READY, gate summary and holds per leaf) | task | Agentic-led | Complete |
| `M17.7` | PM GUI server: GET /api/orchestration serves the snapshot read-only, with contract tests tying the server fixture and the GUI mock together | task | Agentic-led | Complete |
| `M17.8` | PM GUI orchestration view: docs/pm-gui.md and pm-workflow.md sections, the API table row, the CHANGELOG entry and a live check against the real route | task | Agentic-led | Complete |
| `M17.9` | GUI acceptance on the agentic sandbox: a scripted browser run of the orchestration view against a built wheel and a seeded fixture repo, with a checklist and recorded results | task | Human-led | Complete |
| `M17.10` | Gate: maintainer approves using the agentic sandbox for M17.9's GUI acceptance run | gate | Human-led | Complete |
| `M17.11` | PM GUI: view and edit a node's acceptance criteria in the node edit dialog, through the existing PATCH and edit-node semantics | task | Agentic-led | Complete |
| `M17.12` | PM GUI: a group-siblings outline action that calls the existing POST /api/outline/group | task | Agentic-led | Complete |
| `M17.13` | PM GUI: a row click selects at once, so a toolbar action right after it acts on that row | task | Agentic-led | Complete |
| `M17.14` | PM GUI: a status modal shows the grind status from grind-session --status --json through one read-only route, with last updated, a refresh interval and a refresh icon | task | Agentic-led | Complete |
| `M17.15` | PM GUI: the PM answers a ledger question or approves a leaf over a block from the status modal, recorded as a pm-gui operator decision behind a per-session code, and the coordinator processes it | task | Agentic-led | Complete |
| `M17.16` | Orchestration view joins the snapshot by node id, and the docs name the worker states it sends | task | Agentic-led | Complete |
| `M17.17` | Orchestration drawer follows the outline's order | task | Agentic-led | Complete |
| `M18` | Orchestration and review-loop features (after 0.3.1) | phase | — | Not Started |
| `M18.1` | Reviewers check that code is well-formed and that fixes do not degrade it | task | — | Not Started |
| `M18.2` | Harness-facts records for the Copilot CLI and Antigravity agy | task | Agentic-led | Not Started |
| `M18.3` | The shared-checkout guard sees file-tool edits and refuses ending a live peer's session | task | Agentic-led | Not Started |
| `M18.4` | Unattended Codex and Cursor executors warn when reviews are unsigned | task | Agentic-led | Not Started |
| `M18.5` | worker sync prints a paused_until line for a worker paused by a usage limit | task | Agentic-led | Not Started |
| `M18.6` | Per-model review evidence: block rate and overturned approvals feed orchestrate plan | task | Agentic-led | Not Started |
| `M18.7` | review-packet includes sibling repository diffs | task | Agentic-led | Not Started |
| `M18.8` | worker reconcile and the post-run check see sibling repositories | task | Agentic-led | Not Started |
| `M18.9` | The implementation-zone check runs before a review is spent, and knows about sibling repositories | task | Agentic-led | Not Started |
| `M18.10` | review rca launches the root-cause analyst like review delegate, and says what to do when no analyst is available | task | Agentic-led | Not Started |
| `M18.11` | Host effects policy: workers and reviewers do not take over the screen or change shared services, the guard denies such commands, and a message can interrupt a turn | task | Agentic-led | Not Started |
| `M18.13` | Plans flag acceptance writes outside touch zones, and the brief caps importer listings | task | Agentic-led | Not Started |
| `M18.14` | A change to the shared stash is attributed to the worker whose branch made it, not to whichever worker's turn ended while the entry existed | task | Agentic-led | Not Started |
| `M18.15` | --rework carries blocks at the branch tip as required changes, lists older blocks as possibly resolved, and takes a coordinator note placed above the reviews | task | Agentic-led | Not Started |
| `M18.16` | A review that stops before filing leaves a trace: every reviewer channel opens a RUN record, and review list shows started but not filed | task | Agentic-led | Not Started |
| `M18.17` | Under delta review, one approval per round still checks the whole leaf against the merge base on a fixed checklist | task | Agentic-led | Not Started |
| `M18.18` | Plan review after planning, and a staleness check before pickup | task | Agentic-led | Not Started |
| `M18.19` | orchestrate plan and review delegate apply reviewer preferences from the decisions ledger and say when they do | task | Agentic-led | Not Started |
| `M18.20` | Unattended grind loop: several workers at once, zone-overlap scheduling, per-model caps, review hand-off and landing when the gate is met | task | — | Not Started |
| `M18.21` | Automatic fix rounds in the unattended loop, capped by the fix-round budget, then parked for a human | task | — | Not Started |
| `M18.22` | doctor reports a stalled orchestration: a silent loop, failed or stalled workers, idle leaves, a stuck review queue, undelegated ready leaves and a dirty checkout | task | — | Not Started |
| `M18.23` | Executor account pools: weighted accounts per roster entry, session-account affinity, and failover on a usage limit | task | — | Not Started |
| `M18.24` | review run: the required reviewers in order for one leaf, a concurrency cap across leaves, and one retry on a refused record | task | — | Not Started |
| `M18.25` | A channels.cli reviewer writes its final answer to a file specy-road names, and its transcript is kept beside the run record | task | — | Not Started |
| `M18.26` | Amending a claimed leaf's touch zones or one acceptance line records the reason, commits on the leaf branch and re-arms its review | task | — | Not Started |
| `M18.27` | Append-only zone paths such as CHANGELOG.md do not serialize leaves, and finish merges their added lines | task | — | Not Started |
| `M18.28` | handoff status reports the risk triggers in a leaf's whole candidate diff, report only | task | — | Not Started |
| `M18.29` | review defer has a coordinator form at the spent fix-round budget, under a person-recorded standing rule bound to deferral, for one bounded follow-up per non-trust leaf | task | — | Not Started |
| `M18.30` | review followups lists follow-up leaves created by deferrals that are not Complete, and exits 1 while any is open | task | — | Not Started |
| `M18.31` | An opt-in policy holds the review gate on a leaf's fix-risk triggers until an operator decision names them, and fails closed when the policy is incomplete | task | — | Not Started |
| `M19` | Adopter-project features: upgrade, agent-file layering, planning hygiene, project tooling (after 0.3.1) | phase | — | Not Started |
| `M19.1` | Configurable code-analysis tools | task | — | Not Started |
| `M19.2` | Research reminders leave validate | task | — | Not Started |
| `M19.3` | The pickup prompt names its base commit | task | Agentic-led | Not Started |
| `M19.4` | The managed block stops naming pickup's --local opt-out | task | Agentic-led | Not Started |
| `M19.6` | The orchestrator cleans up landed leaves and stale worktrees automatically, saving hand-off files first | task | Agentic-led | Not Started |
| `M19.7` | Notices for how the agent files fit together: missing CLAUDE.md import, two load orders, floor read twice | task | Agentic-led | Not Started |
| `M19.8` | upgrade says what changed for this repo: behaviour changes, a pin below the new minimum, the new files and duplicated paragraphs | task | Agentic-led | Not Started |
| `M19.10` | file-limits can write a baseline of today's exceptions, a failing run points at it, and upgrade reports the file-limits count | task | Agentic-led | Not Started |
| `M19.11` | Chores at parity with leaves: worktree, branch and env_setup on start, widen zones, the review-record path, and work/chores ignored | task | Agentic-led | Not Started |
| `M19.12` | List shipped nodes with no result after N days | milestone | Agentic-led | Not Started |
| `M19.13` | Store a pointer and a human verdict for outcomes, never the metric itself | milestone | Agentic-led | Not Started |
| `M19.14` | Human decisions get recorded and shown: agent rule, digest, review status and decisions add --help | task | Agentic-led | Not Started |
| `M19.15` | Decision ids take a project prefix (default DEC-) and warn when a new id already appears in governance files | task | Agentic-led | Not Started |
| `M19.16` | validate notices sheet acceptance that drifted from the node, and gate dependencies the gate never names | task | Agentic-led | Not Started |
| `M19.17` | validate notices governance files that require a field validate strips, and names the replacement | task | Agentic-led | Not Started |
| `M19.18` | A ratified scope boundary in the decisions ledger, with validate and digest notices for phases beyond it | task | Agentic-led | Not Started |
| `M19.19` | Roadmap guide and template recommend one fixes milestone per release and themed milestones | task | — | Not Started |
| `M20` | Agent safety and governance posture (after 0.3.1) | phase | — | Not Started |
| `M20.1` | Posture advisor: plan the M20 leaves from the research | task | Human-led | Not Started |
| `M20.2` | Probe each reviewer harness for instruction-file leakage into fresh sessions | task | Agentic-led | Not Started |
| `M21` | rc4 stabilization: fixes filed after the themed-milestone rule | phase | — | In Progress |
| `M21.1` | move-node takes a chosen free id or fills the lowest gap; PM GUI moves renumber only the moved subtree | task | Agentic-led | Complete |
| `M21.2` | CLI indent, outdent and group-nodes re-level siblings in one transaction validated once | task | Agentic-led | Complete |
| `M21.3` | Opt-in rewrite of prose id references after a move, and a standalone rename-refs | task | Agentic-led | Complete |
| `M21.4` | remove-node deletes an empty never-started node and names every blocker otherwise | task | Agentic-led | Complete |
| `M21.5` | apply CHANGES.yaml expresses moves, grouping and removals, rehearsed by --dry-run and validated once | task | Agentic-led | Complete |
| `M21.6` | validate and add-dependency catch cycles made through inherited group dependencies | task | Agentic-led | Complete |
| `M21.8` | The queued-message worker test waits for the idle state, not just the second completion event | task | — | Complete |
| `M21.9` | A freshly initialized project passes its own checks | task | — | Complete |
| `M21.10` | doctor works in a repo with no remote | task | — | Complete |
| `M21.11` | Help text names installed commands | task | — | Complete |
| `M21.12` | A review record is refused for joined observations only when one of them names a defect | task | — | Complete |
| `M21.13` | move-node changes only the moved subtree's ids; whole-outline renumber becomes explicit | task | Agentic-led | Complete |
| `M21.14` | finish resolves roadmap chunk conflicts the branch only inherited | task | Agentic-led | Complete |
| `M21.15` | Cursor workers launch sandboxed without --force unless the roster opts in | task | Agentic-led | Complete |
| `M21.16` | upgrade --dry-run never touches the real repo under GIT_DIR, and a real upgrade regenerates drifted generated files | task | — | Complete |
| `M21.17` | Writers refuse a symlinked target that leads out of the directory they own: init's generated files, review refusal and packet | task | — | Complete |
| `M21.18` | A review deferral counts only when its marker is bound to the decision review defer recorded for it and its RCA | task | — | Complete |
| `M21.19` | apply --dry-run rehearses on a scratch copy whose links are rebased, so no rehearsal can move or change a live file | task | — | Complete |
| `M21.20` | PM GUI Publish regenerates roadmap.md and roadmap-context.md before committing, and refuses before committing when no remote is set | task | — | Complete |
| `M21.21` | review delegate validates the reviewer command as prompt --channel cli does, and the model check splits on newlines only | task | — | Complete |
| `M21.22` | Small rc4 code fixes: adapter docstring, dead outline writers, pickup hint ignored, land: local wording, unused upgrade helper | task | — | Complete |
| `M21.23` | rc4 doc corrections on WIP: refresh-profiles default, no private roster ids, exact managed-block markers, reviewer mode, file-cap CHANGELOG entry | task | — | Complete |
| `M21.24` | review delegate runs a Claude Code reviewer: the inline --json-schema carries no $schema, and a failed run names the harness's error | task | — | Complete |
| `M21.25` | review delegate reads a reviewer's answer when narration precedes its final JSON object | task | — | Complete |
| `M21.26` | The review gate never counts a record from a model that wrote a READY on the leaf, and review delegate refuses that model | task | — | Complete |
| `M21.27` | review record and the human approval take the leaf's review lock, so another filing never voids a running reviewer | task | — | Complete |
| `M21.28` | finish-this-task refuses an invalid configuration before any bookkeeping write and never leaves a half-mutated tree | task | — | Complete |
| `M21.29` | worker terminate also ends processes the harness started in their own session | task | — | Complete |
| `M21.30` | A leaf's review policy is pinned at claim: the gate and finish refuse a roster, policy or review-switch change made on the integration branch after it until a human accepts it | task | — | Complete |
| `M21.31` | review record files only under the caller's own model: a filing from another harness or worker is refused, and a hand-filed record needs an attestation and counts only when signed or the policy allows it | task | — | Complete |
| `M21.32` | session end ends only your own session: another agent's live record needs --force from a terminal, and the guard's refusal names the rule | task | — | Complete |
| `M21.33` | The brainstorm skill makes `specy-road brainstorm start` the first tool call, alone in its turn, in every harness's shipped copy | task | — | Complete |
| `M21.34` | Context regression CR2 asks for a README section the todo app supports, and passes a README-only commit on the agent's own worktree branch | task | — | Complete |
| `M21.35` | review delegate gives a refused reviewer answer one repair turn with the refusal text, and the reviewer prompt ends with the notes rules | task | — | Complete |
| `M21.36` | brainstorm verify matches a quote across citation markers, typographic quotes and apostrophes, dashes, non-breaking spaces and soft hyphens | task | — | Complete |
| `M21.37` | One safe-write rule: setup and upgrade writers refuse any symlink on the path, and upgrade never writes outside the checkout | task | — | Complete |
| `M21.38` | Review writers and the review lock refuse any symlink on the path from the project root | task | — | Complete |
| `M21.39` | Publish, finish's land and reviews copy, and the pickup hint refuse any symlink on the path | task | — | Complete |
| `M21.40` | upgrade's scratch git drops every GIT_ variable, runs no hook, and times out | task | — | Complete |
| `M21.41` | The notes rules name every clause break the checker uses; rework docstring and verify tests fixed | task | — | Complete |
| `M21.42` | review delegate also gives one repair turn when the final answer does not parse, not only when review record refuses it | task | — | Complete |
| `M21.43` | digest refuses cleanly when the roadmap manifest is missing, like export --check | task | — | Complete |
| `M21.44` | A model observed to bypass specy-road's guidance is excluded from executor and reviewer roles when signed reviews are on, unless the roster entry opts in at its own risk | task | Agentic-led | Complete |
| `M22` | rc5 fixes: defects found while preparing rc5 | phase | — | Not Started |
| `M22.1` | group-nodes accepts a new parent id held by one of the nodes it groups | task | — | Complete |
| `M22.2` | A move rewrites touch zones that name a renamed planning sheet, and validate warns on a zone naming a missing sheet | task | — | Complete |
| `M22.3` | Moves rewrite decision-ledger node ids, and validate warns on an open entry naming no node | task | — | Complete |
| `M22.4` | New planning sheets no longer write the node's display id into their body | task | — | Complete |
| `M22.6` | A queued worker message that cannot be delivered flags the worker and goes out with its next turn | task | — | Complete |
| `M22.7` | ready warns when a branch changes product files but adds nothing under the CHANGELOG's [Unreleased] heading | task | — | Complete |
| `M22.8` | init project ends with the next steps: set the integration branch, commit the scaffold, validate | task | — | Complete |
| `M22.9` | Local roster entries need allow_local_cli for preflight, cli_resume and harness_bin; a Codex reviewer runs memory-off in its own CODEX_HOME | task | — | Complete |
| `M22.10` | reconcile-branch keeps a local-only claim, and a checkout failure after a successful landing does not undo the bookkeeping | task | — | Complete |
| `M22.11` | Reports say what happened: a failed review tally is visible, rename-refs keeps tilde and longer fences, upgrade's ignore notices describe the checkout | task | — | Complete |
| `M22.12` | The review gate fails closed with a working set-head command when refs/remotes/<remote>/HEAD is missing | task | — | Complete |
| `M22.13` | Worker lows: a shell channels.cli is priced from its -m, and presence sessions stop counting once their worktree, branch or worker is gone | task | — | Complete |
| `M22.14` | Roadmap and finish lows: set-dependencies takes display ids, no leftover briefs in the main checkout, finish says the checkout is on the landed branch | task | — | Complete |
| `M22.15` | The agentic sandbox runbook states rc4's real results: checks after init, the second claim, tamper outcomes, where staleness shows | task | — | Complete |
| `M22.16` | Reviewer run lows: a whole refusal summary, no parse reason after a capacity failure, and the reviewer's process group ended when its run ends | task | — | Complete |
| `M22.17` | brainstorm verify records blocked, not not-found, when a site answers its requests with 404 for pages that exist | task | — | Complete |
| `M22.18` | The reviewer prompt asks for every required change in one pass, not just the first | task | — | Complete |
| `M22.19` | Review inputs: READY identity normalized, unreadable acceptance and FIFO worker records refused cleanly, canonical marker names | task | — | Complete |
| `M22.20` | worker terminate handles zombies, early forks and a failed ps; finish rollback keeps bytes, modes and other staging | task | — | Complete |
| `M22.21` | Previews and rollbacks match the real thing: verify brackets, upgrade dry-run digest, apply link rollback | task | — | Complete |
| `M22.22` | Sandbox polish: planning-sheet save keeps untouched Markdown, and Escape closes only the front-most modal | task | — | Complete |
| `M22.23` | Re-run the guidance-bypass cases through the Cursor harness with Grok, Sol and Opus | task | Human-led | Complete |
| `M22.24` | The guidance-bypass exclusion catches model-backed human entries, profile access.cli and quoted profile paths | task | — | Complete |
| `M22.25` | Upgrade's git calls in the project and planning mirrors share one bounded, cleaned environment | task | — | Complete |
| `M22.26` | The post-run zone check matches zones written from the git root | task | — | Complete |
| `M22.27` | The old-log review usage test asserts on the run, not on a substring | task | — | Complete |
| `M22.28` | upgrade does not warn about itself, and export's drift line says how to fix it | task | — | Complete |
| `M22.29` | safe_write and archive moves traverse by directory descriptor | task | — | Complete |
| `M22.31` | finish-this-task refuses a branch that changes a steering file no touch zone names | task | — | Complete |
| `M22.33` | A resumed review runs on the model it was asked for | task | — | Complete |
| `M22.34` | One accept-policy prompt covers every open claim | task | — | Complete |
| `M22.35` | upgrade mirrors only what the refreshes need, never ignored files | task | — | Complete |
| `M22.36` | Each RC publishes its wheel URL and install line, and the package links to the guide | task | — | Complete |
| `M22.37` | Test the Cursor CLI harness on the documented default | task | — | Complete |
| `M22.38` | doctor --fix never removes a claim that may belong to another clone | task | — | Complete |
| `M22.39` | Stalled workers are detected on every run and can be recovered in one command | task | — | Complete |
| `M22.40` | Cursor display names match the model they name | task | — | Complete |
| `M22.41` | ready refuses a leaf with no commits, and handoff status stops offering it for review | task | — | Complete |
| `M22.43` | digest gives the same result with a cold or warm history cache | task | — | Complete |
| `M22.44` | Unattended workers run in a read-only sandbox on Linux | task | — | Complete |
| `M22.45` | A worker turn that moves the integration ref is flagged | task | — | Complete |
| `M22.46` | Sandboxed workers can read their leaf's review records | task | — | Complete |
| `M22.47` | Cursor workers start and keep their config under the sandbox | task | — | Complete |
| `M22.48` | A shared reviewer name closes the gate only when it could be the leaf's writer | task | — | Complete |
| `M22.49` | A sandboxed Claude worker resumes after the executor account changes | task | Agentic-led | Complete |
| `M22.50` | finish keeps the leaf's Complete status when the integration side changed the same roadmap chunk | task | Agentic-led | Complete |
| `M22.51` | An operator decides a leaf's review outcome by word, or the coordinator accepts with limits under a standing operator rule; the coordinator records both | task | Agentic-led | Complete |
| `M22.52` | After a block, the blocking reviewer checks only its named findings; the other family's approval carries | task | Agentic-led | Complete |
| `M22.53` | Approvals carry across roadmap, planning and registry changes and code-neutral integration merges, never across the leaf's acceptance or zones | task | Agentic-led | Complete |
| `M22.54` | Public-hygiene gate: personal data, machine setup and process content refused in tracked files and commit messages | task | Agentic-led | Complete |
| `M22.55` | Process content outside sr/ leaves the tracked tree: design notes, census and effort-study scripts and Cursor rules become untracked and ignored | task | Agentic-led | Complete |
| `M22.56` | Neutral identities in tests: no real name or username | task | Agentic-led | Complete |
| `M22.57` | Promotion is one squashed commit on main without WIP history, and the built sdist and wheel pass the hygiene gate before publish | task | Agentic-led | Complete |
| `M22.61` | A headless turn that calls a question tool is a post-run finding, and the executor prompt says no person is reachable | task | Agentic-led | Complete |
| `M22.62` | review record refuses empty notes and a notes digest another model already filed at the same commit | task | Agentic-led | Complete |
| `M22.63` | A completed worker releases its slot lease, and a turn started by a queued message gets the caller's PYTHONPATH | task | Agentic-led | Complete |
| `M22.64` | The bundled Codex command reads its prompt on stdin, and a reviewer lists a test its sandbox cannot run | task | Agentic-led | Complete |
| `M22.65` | The managed .gitignore block ignores all of work/, so chore records and other run files never show as untracked work | task | Agentic-led | Complete |
| `M22.66` | A roster entry matches a model profile by its harness_model when its id matches none | task | Agentic-led | Complete |
| `M22.67` | A person at a terminal approves a leaf over a reviewer block in one mark-implementation-reviewed run, and handoff status prints the command that works | task | Agentic-led | Complete |
| `M22.68` | grind-session --status reports a goal's leaves by state, a completion range from history, and what waits on a person, read-only | task | Agentic-led | Complete |
| `M22.69` | A human: acceptance criterion is met by a person's closed decisions-ledger entry, never by a planning-sheet line | task | Agentic-led | Complete |
| `M22.70` | review-packet reads the implementation summary from the leaf's own worktree | task | Agentic-led | Complete |
| `M22.71` | Review channels report the model the harness actually ran, so every review record names it | task | Agentic-led | Complete |
| `M22.72` | Gate: current harness facts delivered as a dated research report | gate | Human-led | Complete |
| `M22.73` | Harness facts, captures and the Fable 5.2, GPT-6.2 Sol and Astra profiles refreshed from the installed CLIs | task | Agentic-led | Complete |
| `M22.74` | The tool-call guard refuses destructive git commands hidden behind an opener, a subshell, a wrapper or an assignment | task | Agentic-led | Complete |
| `M22.75` | Front matter round-trips: a trailing non-ASCII space in a value survives rendering, and an indented --- inside a value does not end the block | task | Agentic-led | Complete |
| `M22.76` | The tool-call guard reads env's clustered and attached -S like the separate flag | task | Agentic-led | Complete |
| `M22.77` | The tool-call guard parses env's options the way GNU getopt does, checked by an enumerated wrapper test | task | Agentic-led | Complete |
| `M22.78` | The tool-call guard recognises a wrapper by its basename, so a path-qualified env, sudo or command is read like the bare word | task | Agentic-led | Complete |
| `M22.79` | The tool-call guard reads each wrapper's own options, so a flag such as sudo -n does not hide the command | task | Agentic-led | Complete |
| `M22.80` | Codex runs with multi_agent on: the harness facts and shipped profiles stop telling adopters to disable it | task | Agentic-led | Complete |
| `M22.81` | Text round-trips exactly where specy-road writes and reads back or rewrites a user's file: front matter, registry and managed blocks | task | Agentic-led | Complete |
| `M22.82` | Audit: every path that writes and reads back text, or rewrites a user's file, listed with its line-ending and line-break handling | task | Agentic-led | Complete |
| `M22.83` | Codex runs with goals on: the harness facts and shipped profiles stop telling adopters to disable it | task | Agentic-led | Complete |
| `M22.84` | Bundled harness facts and profiles take in the dated harness-facts report | task | Agentic-led | Complete |
| `M22.85` | The round-trip and rewrite paths the audit lists keep line endings and line-break characters exactly | task | Agentic-led | Complete |
| `M22.86` | The tool-call guard keeps the unlisted-option refusal when a subshell's closing paren touches the next word | task | Agentic-led | Complete |
| `M22.87` | The tool-call guard classifies the command in a case arm | task | Agentic-led | Complete |
| `M22.88` | Codex reviewers get a strict output schema the API accepts, and a schema refusal is not retried | task | Agentic-led | Complete |
| `M22.89` | safe_write keeps a copied file's mode and times on macOS, so upgrade and init no longer crash there | task | Agentic-led | Complete |
| `M22.90` | upgrade says when files under work/ are tracked, now that the managed ignore covers all of work/ | task | Agentic-led | Complete |
| `M22.91` | Loading the roadmap reads each committed model profile once per process, so roadmap commands are fast with held milestones | task | Agentic-led | Complete |
| `M22.92` | Public export: build the public tree from a dev release commit, refuse on any leak, and print the public commit and PR commands | task | Agentic-led | Complete |
| `M22.93` | Two-repo release flow: the runbook, branch policy and publish workflow describe a private dev repo and a public release repo | task | Agentic-led | Complete |
| `M22.94` | Gate: repositories cut over: current repository renamed and private, new public repository created under the original name, every clone repointed, publishers confirmed | gate | Human-led | Not Started |
| `M22.95` | Gate: first release published from the public repository | gate | Human-led | Not Started |
| `M23` | Post-0.3.1 field feedback | phase | — | Not Started |
| `M23.2` | Gate: the release that shipped the M16 aliases is out and the maintainer closes the alias window | gate | Human-led | Not Started |
| `M23.3` | After the alias window: delete the deprecated command aliases, config-form fallbacks and re-export shims | task | Agentic-led | Not Started |
| `M23.4` | checks: entries scoped to touch zones block a merge when they fail (held M15.23's purpose) | task | Agentic-led | Not Started |
| `M23.5` | One check_assignment decides eligibility for every launch and for the gate | task | Agentic-led | Not Started |
| `M23.6` | Roster entries split into core fields and a typed run: block, read in both forms | task | Agentic-led | Not Started |
| `M23.7` | upgrade migrates rosters to core fields plus run: | task | Agentic-led | Not Started |
| `M23.8` | The guard classifier becomes three rule tables with every verdict unchanged | task | Agentic-led | Not Started |
| `M23.10` | Run the multi-operator brainstorm for 0.3.2 (two or more operators on several machines, plus a PM in the PM GUI) | task | Agentic-led | Not Started |
| `M23.11` | The post-run zone check counts only the leaf's own commits, not integration commits a merge brings in | task | — | Not Started |
| `M23.13` | A delta review packet carries the required test-removal check, so a delta approve is not refused | task | Agentic-led | Not Started |
| `M23.14` | Remove the stale vulture whitelist entry left by the private-to-public renames | task | Agentic-led | Not Started |
| `M23.16` | 0.3.2 earmark: a coordination API service for several developers' orchestrators and their PMs, alongside git | task | Human-led | Not Started |
| `M23.17` | 0.3.2 earmark: review packets and the operator queue as private reading pages, with Claude artifacts as one place to publish them | task | Human-led | Not Started |
| `M23.18` | A failed landing keeps a person's edits in every rollback step, with exact recovery commands | task | Agentic-led | Not Started |
| `M23.19` | An unanswered owner-decision request survives a new head until the owner answers or the reviewer withdraws it | task | — | Not Started |
| `M23.20` | After a landing, an opt-in cleanup fast-forwards sibling repositories and removes the leaf's worktrees | task | — | Not Started |
| `M23.21` | A refused review answer gets a precise repair prompt, and its parsed verdict is kept as evidence | task | — | Not Started |
| `M23.22` | When a reviewer says a fix is outside the touch zones, review status names how to widen them | task | — | Not Started |
| `M23.23` | session list says how many session records it hides and why, so a coordinator does not go looking for one that finish or expiry hid | task | — | Not Started |

Chunk files (authoritative definitions): see [`roadmap/manifest.json`](roadmap/manifest.json) `includes` (e.g. [`roadmap/phases/`](roadmap/phases/)).
