# Roadmap context

<!-- specy-road: generated context digest — do not edit by hand. Regenerate with `specy-road digest`. -->

The current state of this project's roadmap, generated from the merged graph, the archive ledger and git history. Read this before crawling `planning/` or `work/` — it is the authoritative summary, and those directories contain a great deal of duplicated text.

## Live roadmap

Status is the computed rollup: a non-leaf is Complete only when every leaf descendant is.

- `M16` lean core: harden and optimize code and docs, all delivered functionality kept `lean-core` — phase — **Not Started**
  - `M16.1` Freeze, rules, parity harness and baselines `freeze-rules-parity-harness-and-baselines` — milestone — **In Progress**
    - `M16.1.1` Parity harness: command inventory, golden --help transcripts, an end-to-end leaf loop and dogfood outputs `parity-harness-command-inventory-golden-help-transcripts-an-end-to-end-leaf-loop-and-dogfood-outputs` — task — **Complete**
    - `M16.1.2` Parity harness: a review-gate decision table covering every review policy `parity-harness-a-review-gate-decision-table-covering-every-review-policy` — task — **Complete**
    - `M16.1.3` Triage: the maintainer decides each held feature leaf not absorbed by an M16 leaf `triage-the-maintainer-decides-each-held-feature-leaf-not-absorbed-by-an-m16-leaf` — task — **Complete**
    - `M16.1.4` Constitution names orchestration as part of the product, bounds scope with a 'not' list, and drops contradictions `constitution-names-orchestration-as-part-of-the-product-bounds-scope-with-a-not-list-and-drops-contradictions` — task — **Complete**
    - `M16.1.5` AGENTS.md is the one agent entry with a task-conditional load order; CLAUDE.md is a pointer `agents-md-is-the-one-agent-entry-with-a-task-conditional-load-order-claude-md-is-a-pointer` — task — **Complete**
    - `M16.1.6` Review-policy evidence: how often each optional review policy changed a gate outcome `review-policy-evidence-how-often-each-optional-review-policy-changed-a-gate-outcome` — task — **Complete**
    - `M16.1.7` Baseline metrics, a coverage floor in CI, and the M16 working rules written down `baseline-metrics-a-coverage-floor-in-ci-and-the-m16-working-rules-written-down` — task — **Complete**
    - `M16.1.8` A 100-character line-width report against a baseline, and the consumer file-limit default decided `ruff-quality-baseline` — task — **Complete**
    - `M16.1.9` Tests: public scenarios for milestone sessions, rollup and reconcile, written before the milestone and nested-repo fold `tests-public-scenarios-for-milestone-sessions-rollup-and-reconcile-written-before-the-milestone-and-nested-repo-fold` — task — **Complete**
    - `M16.1.10` Tests: public scenarios for outline moves, edit-field setters, archive, scaffold and update, written before the CRUD fold `tests-public-scenarios-for-outline-moves-edit-field-setters-archive-scaffold-and-update-written-before-the-crud-fold` — task — **Complete**
    - `M16.1.11` Ruff quality rule families reported per file against a baseline, with per-release totals `ruff-quality-family-baseline` — task — **Complete**
    - `M16.1.12` Shipped agent templates carry no maintainer provenance comments `shipped-templates-carry-no-provenance-comments` — task — **Complete**
  - `M16.2` Mechanical clean-up, layering and the in-process CLI `mechanical-clean-up-layering-and-the-in-process-cli` — milestone — **In Progress**
    - `M16.2.1` Delete dead and unwired code from a decided list, and add vulture as an advisory CI step `delete-dead-and-unwired-code-from-a-decided-list-and-add-vulture-as-an-advisory-ci-step` — task — **Complete**
    - `M16.2.2` Shared clock and atomic-write helpers replace the nine now() copies and the hand-written atomic writers `shared-clock-and-atomic-write-helpers-replace-the-nine-now-copies-and-the-hand-written-atomic-writers` — task — **Complete**
    - `M16.2.3` Git queries and registry I/O go through one helper each `git-queries-and-registry-i-o-go-through-one-helper-each` — task — **Complete**
    - `M16.2.4` One roadmap index answers every graph query: by id, by key, effective dependencies, unmet, ready `one-roadmap-index-answers-every-graph-query-by-id-by-key-effective-dependencies-unmet-ready` — task — **Complete**
    - `M16.2.5` Library modules imported by the package move out of bundled_scripts `library-modules-imported-by-the-package-move-out-of-bundled` — task — **Complete**
    - `M16.2.6` A committed report of the import cycles and package-to-entry-point imports `a-committed-report-of-the-import-cycles-and-package-to-entry` — task — **Complete**
    - `M16.2.7` Break the 45-module import cycle through the graph loader, the brief and validate `break-the-45-module-import-cycle-through-the-graph-loader-the-brief-and-validate` — task — **Complete**
    - `M16.2.8` Break the 25-module import cycle between roadmap CRUD, worker ops and the chore CLI `break-the-25-module-import-cycle-between-roadmap-crud-worker-ops-and-the-chore-cli` — task — **Complete**
    - `M16.2.9` Commands run in the CLI's process: no python -m re-launch, no cwd globals `commands-run-in-the-cli-s-process-no-python-m-re-launch-no-cwd-globals` — task — **Complete**
    - `M16.2.10` Every command exposes build_parser(), imports lazily and shares the common argument helpers `every-command-exposes-build-parser-imports-lazily-and-shares-the-common-argument-helpers` — task — **Complete**
    - `M16.2.11` One SpecyError base for the 15 error classes, printed and turned into an exit code once `one-specyerror-base-for-the-15-error-classes-printed-and-turned-into-an-exit-code-once` — task — **Complete**
    - `M16.2.12` Review packets and prompts show a held milestone's rollup as the public loader does `held-rollup-in-review-packets` — task — **Complete**
    - `M16.2.13` The review stack stops importing the graph loader: roadmap_load and review_gate leave the shared import cycle `loader-out-of-review-cycle` — task — **Complete**
  - `M16.3` Orchestration state model and the cap-driven folds `orchestration-state-model-and-the-cap-driven-folds` — milestone — **In Progress**
    - `M16.3.1` Orchestration subpackage with one public interface and one state model for the gate, the CLI and the PM GUI `orchestration-subpackage-with-one-public-interface-and-one-state-model-for-the-gate-the-cli-and-the-pm-gui` — task — **Complete**
    - `M16.3.2` Fold the cap-driven splits in pickup and finish into their parents `fold-the-cap-driven-splits-in-pickup-and-finish-into-their-parents` — task — **Complete**
    - `M16.3.3` Nested-repo landing folds into nested_repos, breaking its cycle, and the two session-file readers become one `nested-repo-landing-folds-into-nested-repos-breaking-its-cycle-and-the-two-session-file-readers-become-one` — task — **Complete**
    - `M16.3.4` One LLM client module replaces the provider code inside review_node `one-llm-client-module-replaces-the-provider-code-inside-review-node` — task — **Complete**
    - `M16.3.5` The brainstorm CLI becomes two modules and the three managed-block writers share one engine `the-brainstorm-cli-becomes-two-modules-and-the-three-managed-block-writers-share-one-engine` — task — **Complete**
    - `M16.3.6` Fold the remaining single-importer siblings from the code report's misc list `fold-the-remaining-single-importer-siblings-from-the-code-report-s-misc-list` — task — **Complete**
    - `M16.3.7` Fold the PM UI server and roadmap CRUD splits, after the orchestration snapshot is fixed `fold-the-pm-ui-server-and-roadmap-crud-splits-after-the-orchestration-snapshot-is-fixed` — task — **Complete**
  - `M16.4` One command surface and one checks: config (aliases kept for rc5) `one-command-surface-and-one-checks-config-aliases-kept-for-rc5` — milestone — **In Progress**
    - `M16.4.1` doctor --prune is the one cleanup path; branches prune, registry-prune and the grind cleanup become aliases `doctor-prune-is-the-one-cleanup-path-branches-prune-registry-prune-and-the-grind-cleanup-become-aliases` — task — **Complete**
    - `M16.4.2` upgrade absorbs the refresh commands and prints one report of what changed for the repo; update becomes self-update `upgrade-absorbs-the-refresh-commands-and-prints-one-report-of-what-changed-for-the-repo-update-becomes-self-update` — task — **Complete**
    - `M16.4.3` review status, review packet, and decisions --kind lesson replace handoff status, review list, review-packet and lessons `review-status-review-packet-decisions-kind-lesson-and-presence-replace-handoff-status-review-list-review-packet-lessons-and-session` — task — **Complete**
    - `M16.4.4` milestone and planning command groups, and archive --hard-remove replaces archive-node `milestone-and-planning-command-groups-and-archive-hard-remove-replaces-archive-node` — task — **Complete**
    - `M16.4.5` One checks: block replaces baseline_cmd, land_check_cmd and verify_cmd with the same commands at the same points `one-checks-block-replaces-baseline-cmd-land-check-cmd-and-verify-cmd-with-the-same-commands-at-the-same-points` — task — **Complete**
  - `M16.5` Orchestration subpackage, roster split and review-gate folds `orchestration-subpackage-roster-split-and-review-gate-folds` — milestone — **In Progress**
    - `M16.5.1` Worker runtime moves into orchestration/workers with import-path edits only `worker-runtime-moves-into-orchestration-workers-with-import-path-edits-only` — task — **Complete**
    - `M16.5.2` worker_ops parts and the worker siblings fold into their parents, and the module-class swap goes `worker-ops-parts-and-the-worker-siblings-fold-into-their-parents-and-the-module-class-swap-goes` — task — **Complete**
    - `M16.5.3` Roster, model profiles, harness facts, orchestrate and role prompts move into orchestration `roster-model-profiles-harness-facts-orchestrate-and-role-prompts-move-into-orchestration` — task — **Complete**
    - `M16.5.7` Shared-checkout guard and session presence move into orchestration `shared-checkout-guard-and-session-presence-move-into-orchestration` — task — **Complete**
    - `M16.5.9` Grind session and its plan move into orchestration, read the index and the snapshot, and fold their cap siblings `grind-session-and-its-plan-move-into-orchestration-read-the-index-and-the-snapshot-and-fold-their-cap-siblings` — task — **Complete**
    - `M16.5.10` Chore, decision and lesson records share internal adapters and keep their files byte for byte `chore-decision-and-lesson-records-share-internal-adapters-and-keep-their-files-byte-for-byte` — task — **Complete**
    - `M16.5.11` Grind settings move under grind: in git-workflow.yaml, migrated by upgrade `grind-settings-move-under-grind-in-git-workflow-yaml-migrated-by-upgrade` — task — **Complete**
    - `M16.5.12` Fold the review gate fragments; no review policy is deprecated `fold-the-review-gate-fragments-no-review-policy-is-deprecated` — task — **Complete**
    - `M16.5.13` The review packet fragments fold into review_packet `the-review-packet-fragments-fold-into-review-packet` — task — **Complete**
  - `M16.6` Docs and tests reorganised by topic `docs-and-tests-reorganised-by-topic` — milestone — **In Progress**
    - `M16.6.1` Docs by topic: design notes out of docs/, one workers doc, folded small docs, no pinned release candidate, one GUI extra `docs-by-topic-design-notes-out-of-docs-one-workers-doc-folded-small-docs-no-pinned-release-candidate-one-gui-extra` — task — **Complete**
    - `M16.6.2` suggested_prompts follow the real formats: CLI authoring, complete deliverables, no restated rules, nested layout `suggested-prompts-follow-the-real-formats-cli-authoring-complete-deliverables-no-restated-rules-nested-layout` — task — **Complete**
    - `M16.6.3` Tests: tests/support primitives, and the four heaviest cross-imported test files switch to them `tests-tests-support-primitives-and-the-four-heaviest-cross-imported-test-files-switch-to-them` — task — **Complete**
    - `M16.6.4` Tests: every other cross-file import, copied helper and hand-written manifest moves to tests/support `tests-every-other-cross-file-import-copied-helper-and-hand-written-manifest-moves-to-tests-support` — task — **Complete**
    - `M16.6.5` Tests: files move into unit, flows, cli, gui and repo lanes, moves only `tests-files-move-into-unit-flows-cli-gui-and-repo-lanes-moves-only` — task — **Complete**
    - `M16.6.6` Tests: per-leaf and per-round test files fold into the file for the module or flow they test `tests-per-leaf-and-per-round-test-files-fold-into-the-file-for-the-module-or-flow-they-test` — task — **Complete**
    - `M16.6.7` Integrity follows moved test files: a renamed test file and its tests are not removals `integrity-follows-moved-test-files` — task — **Complete**
    - `M16.6.8` Worker tests wait for a finished worker under the workers lock, so the lease race stops failing gates `worker-tests-wait-under-the-workers-lock` — task — **Complete**
    - `M16.6.9` Docs name the moved test files at their lane paths `docs-name-moved-test-files-at-lane-paths` — task — **Complete**
  - `M16.7` Test dedupe, public seams, properties and the smoke lane `test-dedupe-public-seams-properties-and-the-smoke-lane` — milestone — **In Progress**
    - `M16.7.1` Tests: a committed dedupe worklist per subsystem names each removal and the assertion that covers it `tests-a-committed-dedupe-worklist-per-subsystem-names-each-removal-and-the-assertion-that-covers-it` — task — **Complete**
    - `M16.7.2` Tests: apply the dedupe worklist for review gate `tests-apply-the-dedupe-worklist-for-review-gate` — task — **Complete**
    - `M16.7.3` Tests: apply the dedupe worklist for worker `tests-apply-the-dedupe-worklist-for-worker` — task — **Complete**
    - `M16.7.5` Tests: apply the dedupe worklist for the rest `tests-apply-the-dedupe-worklist-for-the-rest` — task — **Complete**
    - `M16.7.6` Tests: public seams replace private-name patches, and no test sleeps on the wall clock `tests-public-seams-replace-private-name-patches-and-no-test-sleeps-on-the-wall-clock` — task — **Complete**
    - `M16.7.7` Tests: five named properties replace the single-input tests they cover `tests-five-named-properties-replace-the-single-input-tests-they-cover` — task — **Complete**
    - `M16.7.8` Tests: a CLI smoke lane and in-process CLI tests, held to the effectiveness measures the maintainer chooses `tests-a-cli-smoke-lane-and-in-process-cli-tests-held-to-the` — task — **Complete**
  - `M16.8` rc5 close, alias window, end-to-end pass and the 0.3.1 tag `rc5-close-alias-window-end-to-end-pass-and-the-0-3-1-tag` — milestone — **Not Started**
    - `M16.8.1` rc5 close: lean metrics measured against the baseline `rc5-close-lean-metrics-measured-against-the-baseline` — task — **Complete**
    - `M16.8.4` Pre-release pass in the agentic sandbox: release runbook section 3 with the three apps, on a branch-head wheel, before the 0.3.1 release candidate `e2e-pass-and-fix-round` — task — **Complete**
    - `M16.8.8` Release docs for 0.3.1: README, docs, prompts and the CHANGELOG brought in line with what ships `release-docs-0-3-1` — task — **Complete**
    - `M16.8.9` Gate: ready to tag 0.3.1 `ready-to-tag-0-3-1` — gate — **Not Started**
    - `M16.8.10` Gate: 0.3.1 tagged `v0-3-1-tagged` — gate — **Not Started**
    - `M16.8.5` Gate: a 0.3.1 release candidate is published to TestPyPI `gate-a-0-3-1-release-candidate-is-published-to-testpypi` — gate — **Not Started**
    - `M16.8.6` Gate: the maintainer has tried the release candidate in their dependent projects `gate-the-maintainer-has-tried-the-release-candidate-in-their` — gate — **Complete**
    - `M16.8.11` Two tests pass in the CI environment: Node 20 and a dev-only install `two-tests-pass-in-the-ci-environment-node-20-and-a-dev-only` — task — **Complete**
    - `M16.8.12` Three tests pass in the CI environment: CI variables set and git 2.48 or later `three-tests-pass-in-the-ci-environment-ci-variables-set-and-git` — task — **Complete**
    - `M16.8.13` upgrade records the running version, writes a missing roadmap.md, keeps the migrated checks' comments and reports paths from one base `upgrade-records-the-running-version-writes-a-missing-roadmap-md` — task — **Complete**
    - `M16.8.14` PM GUI: Status asks for a scope instead of showing an error, and Publish confirms what it committed `pm-gui-status-asks-for-a-scope-instead-of-showing-an-error-and` — task — **Complete**
    - `M16.8.15` Release runbook and promotion tooling match how this line is released `release-runbook-and-promotion-tooling-match-how-this-line-is` — task — **Complete**
    - `M16.8.16` Hints and messages name current commands, and registry-prune stays the command that removes a stale registry row `hints-and-messages-name-current-commands-and-registry-prune` — task — **Complete**
    - `M16.8.17` brainstorm start does not silently reopen a session, and docs say what the scaffold ignores `brainstorm-start-does-not-silently-reopen-a-session-and-docs-say` — task — **Complete**
    - `M16.8.18` An operator decision carries across the registry stamp mark-implementation-reviewed writes `an-operator-decision-carries-across-the-registry-stamp-mark` — task — **Complete**
    - `M16.8.19` pyproject.toml declares its license as an SPDX string `pyproject-toml-declares-its-license-as-an-spdx-string` — task — **Complete**
    - `M16.8.20` A nested project root can keep specy-road's block out of the git-root CLAUDE.md, and this checkout is upgraded `a-nested-project-root-can-keep-specy-road-s-block-out-of-the-git` — task — **Complete**
    - `M16.8.21` A repeatable clean-environment run of the harness rows on the host `a-repeatable-clean-environment-run-of-the-harness-rows-on-the` — task — **Complete**
    - `M16.8.22` Shipped templates and public files carry no private process material `shipped-templates-and-public-files-carry-no-private-process` — task — **Complete**
    - `M16.8.23` finish-this-task in merge mode refuses a leaf claimed on another branch, and the docs name the workaround `finish-this-task-in-merge-mode-refuses-a-leaf-claimed-on-another` — task — **Complete**
    - `M16.8.24` The reviewer answer parser keeps a block that has text after it, and a --run review gets one repair turn `the-reviewer-answer-parser-keeps-a-block-that-has-text-after-it` — task — **Complete**
    - `M16.8.25` apply --help states the entry format, and the plan view lists a gate nothing depends on yet `apply-help-states-the-entry-format-and-the-plan-view-lists-a` — task — **Complete**
    - `M16.8.26` rc6 cleanup: upgrade.py split below the 750-line alert, a ref-named profile read is re-read after the ref moves, and stale alias and brainstorm wording fixed `rc6-cleanup-upgrade-py-split-below-the-750-line-alert-a-ref` — task — **Complete**
    - `M16.8.27` rc6 trust cleanup: the --run repair turn launches through checked() and the answer parser keeps its block in linear time `rc6-trust-cleanup-repair-launch-checked-linear-kept-block` — task — **Complete**
    - `M16.8.28` Grok Build rename (docs and templates): adopter-facing prose names Grok Build (formerly Cursor); every cursor identifier, .cursor/ path and agent command is unchanged `grok-build-rename-docs-and-templates` — task — **Complete**
    - `M16.8.29` Grok Build rename (messages): the warnings and notes specy-road prints name Grok Build; the commands, flags and harness values they show are unchanged `grok-build-rename-printed-messages` — task — **Complete**
    - `M16.8.30` Cursor model resolution: a cursor roster entry launches its own id before the profile's api_id, and a model mismatch says what was requested, what ran and where the request came from `cursor-roster-id-outranks-profile-api-id` — task — **Complete**
    - `M16.8.31` abort-task-pickup releases a --worktree claim from the leaf's own worktree, never switching the shared main checkout, and can park the branch instead of deleting it `abort-worktree-claim-from-its-own-worktree` — task — **Complete**
    - `M16.8.32` review accept-policy --all-open names claims with unavailable branch refs and accepts readable policy changes after confirmation `accept-policy-all-open-skips-claims-in-other-clones` — task — **Complete**
    - `M16.8.33` A sibling-only leaf keeps its approvals past mark-implementation-reviewed `sibling-only-leaf-keeps-approvals-past-mark` — task — **Complete**
    - `M16.8.34` Check the requested outcome and its satisfiability before delegation `criteria-follow-requested-outcomes` — task — **Complete**
    - `M16.8.36` Surface an impossible A# at pickup or on its first counting review block `route-criterion-block-to-owner` — task — **Complete**
    - `M16.8.38` Give a linked-worktree Codex executor the narrow handoff grant `codex-linked-worktree-handoff` — task — **Complete**
    - `M16.8.39` Warn when a Codex worker runs without project-local hooks `codex-worker-project-hooks-warning` — task — **Complete**
    - `M16.8.40` Classify Cursor shell denials from direct refusal diagnostics `cursor-shell-denial-evidence` — task — **Complete**
    - `M16.8.41` Committed authority and schema `committed-leaf-decisions` — task — **Complete**
    - `M16.8.42` Prove roadmap reconciliation `reviewed-roadmap-merge` — task — **Complete**
    - `M16.8.43` Propagate child roles and identify direct callers `prompt-child-orchestration-role` — task — **Complete**
    - `M16.8.44` Resolve trusted review tier `committed-review-tier` — task — **Complete**
    - `M16.8.45` Operator leaf decisions and solo closure `operator-decides-leaf-outcome` — task — **Complete**
    - `M16.8.46` Committed deferral and criterion answers `committed-deferrals-and-criteria` — task — **Complete**
    - `M16.8.47` Confirm a policy batch `confirm-displayed-policy-change` — task — **Complete**
    - `M16.8.48` Quoted execution and audit `record-quoted-acceptance` — task — **Complete**
    - `M16.8.49` Publish feature after strict landing `finish-publish-after-land` — task — **Complete**
    - `M16.8.50` One handoff and batch settlement `one-operator-handoff` — task — **Complete**
    - `M16.8.51` Compare the reviewed and integration contract `acceptance-at-reviewed-commit` — task — **Complete**
    - `M16.8.52` PM approval handoff `pm-approval-handoff` — task — **Complete**
    - `M16.8.53` Re-roster incidental human fixtures `agent-review-fixtures` — task — **Complete**
    - `M16.8.54` Identify hand-filed agent evidence and reserve review for agents `hand-filed-agent-evidence` — task — **Complete**
    - `M16.8.57` Keep claims and settlements valid across scheduling edits `pin-review-rules-only` — task — **Complete**
    - `M16.8.55` Upgrade preserves committed implementation summaries `preserve-committed-summaries` — task — **Complete**
    - `M16.8.56` Review and validation recognize same-repository worktrees, and the agent load order renders correctly `nested-repo-warning-and-load-order` — task — **Complete**
    - `M16.8.58` Reserve review for agents and approval for people throughout the toolkit `terms-list` — task — **Complete**
    - `M16.8.59` File agent verdicts as pass or block and preserve historical evidence `verdict-pass-block` — task — **Complete**
    - `M16.8.62` Gate: naming experiment complete and command mapping recorded `naming-mapping-gate` — gate — **Complete**
    - `M16.8.61` Apply the maintainer's chosen command and argument names `command-names` — task — **Complete**
    - `M16.8.63` Finish lands a reviewed fix on the same leaf after a failed landing `retry-reviewed-finish` — task — **Complete**
    - `M16.8.64` Prefer unflagged executors and reviewers and require committed roster opt-in for a model with recorded guidance bypass `guidance-bypass-routing` — task — **Complete**
    - `M16.8.65` At the reviewed commit, only siblings covered by the leaf’s touch zones can stale its review, from either checkout `sibling-heads-come-from-the-reviewed-checkout` — task — **Complete**
    - `M16.8.66` Keep the worker lease when the observer cannot establish process death `worker-lease-pid-namespace` — task — **Complete**
    - `M16.8.67` Show the coordinator's presence ID and carry it across shells and hooks `coordinator-presence-identity` — task — **Complete**
    - `M16.8.68` Show the executor's first-turn input and include an explicit coordinator note `executor-first-turn-note` — task — **Complete**
    - `M16.8.69` Count executed reviewer commands separately from inspections and refused attempts `review-command-execution-evidence` — task — **Complete**
    - `M16.8.70` Give each delegated worker its own presence ID and retire the correct session `worker-presence-identity` — task — **Complete**
    - `M16.8.71` Approve selected implementations from any project checkout `approve-any-checkout` — task — **Complete**
    - `M16.8.72` Judge held workers against their own integration refs `worker-own-refs` — task — **Complete**
    - `M16.8.73` Preserve leaf-local review files before pruning a worktree `prune-keeps-reviews` — task — **Complete**
    - `M16.8.74` Refuse alternate-line pickup when its review rules differ from the trusted policy `alt-line-policy-pickup` — task — **Complete**
    - `M16.8.75` Let finish wait for the landing push and recover the checked commit `landing-push-recovery` — task — **Not Started**
    - `M16.8.76` Require a person-confirmed receipt to defer review blocks `deferral-needs-person-receipt` — task — **Complete**
    - `M16.8.77` Pass the release container's git version and clean identity `ci-shaped-test-fixes` — task — **Complete**
    - `M16.8.78` Hold a review contract when the committed policy cannot be read `unreadable-policy-holds` — task — **Complete**
    - `M16.8.79` Keep a person's tracked edits when a landing fails `failed-land-keeps-edits` — task — **Complete**
    - `M16.8.80` Narrow or state the Codex linked-worktree write access `codex-linked-write-scope` — task — **Complete**
    - `M16.8.81` Document the review-policy and integration-branch rules adopters hit on rc67, and name each cause in review status `adopter-rc67-rules-documented` — task — **Complete**
    - `M16.8.82` A Codex worker in a linked worktree can commit on the Codex versions specy-road supports, or the docs name the minimum version `codex-linked-commit` — task — **Complete**
    - `M16.8.83` The docs say approve-implementation's interactive-terminal check is a tripwire against accidental agent use, not a security boundary `approve-guard-claim` — task — **Complete**
    - `M16.8.84` Worker, upgrade and plan output says only what happened, and the docs cover the rc67 gaps adopters found `adopter-rc67-notices` — task — **Complete**
    - `M16.8.85` Review, finish and pickup messages speak to the right reader, and the docs show how to allow the closure command once `adopter-rc67-trust-messages` — task — **Complete**
    - `M16.8.86` State who may run the delegated closure, and say plainly when a leaf is not landed yet `delegated-closure-who-and-not-landed` — task — **Complete**
    - `M16.8.87` Bump the PM GUI's vite past the dev-server advisory so the release CI passes `bump-the-pm-gui-s-vite-past-the-dev-server-advisory-so-the` — task — **Complete**
    - `M16.8.88` Refuse abort while a starting worker is in the leaf, and delete three dead deferral functions `refuse-abort-while-a-starting-worker-is-in-the-leaf-and-delete` — task — **Complete**
    - `M16.8.89` Make the golden, version-skew and upgrade-preview tests pass at a final release version `make-the-golden-version-skew-and-upgrade-preview-tests-pass-at-a` — task — **Not Started**
- `M21` rc4 stabilization: fixes filed after the themed-milestone rule `rc4-stabilization` — phase — **In Progress**
  - `M21.1` move-node takes a chosen free id or fills the lowest gap; PM GUI moves renumber only the moved subtree `move-node-chosen-id` — task — **Complete**
  - `M21.2` CLI indent, outdent and group-nodes re-level siblings in one transaction validated once `outline-group-cli` — task — **Complete**
  - `M21.3` Opt-in rewrite of prose id references after a move, and a standalone rename-refs `rewrite-id-refs` — task — **Complete**
  - `M21.4` remove-node deletes an empty never-started node and names every blocker otherwise `remove-node` — task — **Complete**
  - `M21.5` apply CHANGES.yaml expresses moves, grouping and removals, rehearsed by --dry-run and validated once `apply-restructure-ops` — task — **Complete**
  - `M21.6` validate and add-dependency catch cycles made through inherited group dependencies `inherited-dep-cycles` — task — **Complete**
  - `M21.8` The queued-message worker test waits for the idle state, not just the second completion event `queue-message-test-waits-for-idle` — task — **Complete**
  - `M21.9` A freshly initialized project passes its own checks `init-passes-own-checks` — task — **Complete**
  - `M21.10` doctor works in a repo with no remote `doctor-without-a-remote` — task — **Complete**
  - `M21.11` Help text names installed commands `help-names-installed-commands` — task — **Complete**
  - `M21.12` A review record is refused for joined observations only when one of them names a defect `joined-observations-need-a-defect` — task — **Complete**
  - `M21.13` move-node changes only the moved subtree's ids; whole-outline renumber becomes explicit `move-node-keeps-other-ids` — task — **Complete**
  - `M21.14` finish resolves roadmap chunk conflicts the branch only inherited `finish-resolves-inherited-roadmap-conflicts` — task — **Complete**
  - `M21.15` Cursor workers launch sandboxed without --force unless the roster opts in `cursor-workers-no-force-by-default` — task — **Complete**
  - `M21.16` upgrade --dry-run never touches the real repo under GIT_DIR, and a real upgrade regenerates drifted generated files `upgrade-scratch-git-and-regen` — task — **Complete**
  - `M21.17` Writers refuse a symlinked target that leads out of the directory they own: init's generated files, review refusal and packet `writers-refuse-links-out` — task — **Complete**
  - `M21.18` A review deferral counts only when its marker is bound to the decision review defer recorded for it and its RCA `deferral-bound-to-its-decision` — task — **Complete**
  - `M21.19` apply --dry-run rehearses on a scratch copy whose links are rebased, so no rehearsal can move or change a live file `apply-dry-run-rebases-links` — task — **Complete**
  - `M21.20` PM GUI Publish regenerates roadmap.md and roadmap-context.md before committing, and refuses before committing when no remote is set `gui-publish-regenerates-and-needs-a-remote` — task — **Complete**
  - `M21.21` review delegate validates the reviewer command as prompt --channel cli does, and the model check splits on newlines only `review-delegate-validates-reviewer-command` — task — **Complete**
  - `M21.22` Small rc4 code fixes: adapter docstring, dead outline writers, pickup hint ignored, land: local wording, unused upgrade helper `rc4-small-code-fixes` — task — **Complete**
  - `M21.23` rc4 doc corrections on WIP: refresh-profiles default, no private roster ids, exact managed-block markers, reviewer mode, file-cap CHANGELOG entry `rc4-docs-corrections` — task — **Complete**
  - `M21.24` review delegate runs a Claude Code reviewer: the inline --json-schema carries no $schema, and a failed run names the harness's error `claude-reviewer-schema-and-error` — task — **Complete**
  - `M21.25` review delegate reads a reviewer's answer when narration precedes its final JSON object `reviewer-answer-after-prose` — task — **Complete**
  - `M21.26` The review gate never counts a record from a model that wrote a READY on the leaf, and review delegate refuses that model `gate-excludes-ready-authors` — task — **Complete**
  - `M21.27` review record and the human approval take the leaf's review lock, so another filing never voids a running reviewer `filings-take-the-review-lock` — task — **Complete**
  - `M21.28` finish-this-task refuses an invalid configuration before any bookkeeping write and never leaves a half-mutated tree `finish-validates-before-bookkeeping` — task — **Complete**
  - `M21.29` worker terminate also ends processes the harness started in their own session `terminate-ends-escaped-descendants` — task — **Complete**
  - `M21.30` A leaf's review policy is pinned at claim: the gate and finish refuse a roster, policy or review-switch change made on the integration branch after it until a human accepts it `review-policy-pinned-at-claim` — task — **Complete**
  - `M21.31` review record files only under the caller's own model: a filing from another harness or worker is refused, and a hand-filed record needs an attestation and counts only when signed or the policy allows it `review-record-files-only-as-the-caller` — task — **Complete**
  - `M21.32` session end ends only your own session: another agent's live record needs --force from a terminal, and the guard's refusal names the rule `session-end-only-your-own` — task — **Complete**
  - `M21.33` The brainstorm skill makes `specy-road brainstorm start` the first tool call, alone in its turn, in every harness's shipped copy `brainstorm-start-is-the-first-call-alone` — task — **Complete**
  - `M21.34` Context regression CR2 asks for a README section the todo app supports, and passes a README-only commit on the agent's own worktree branch `cr2-case-fits-the-todo-app` — task — **Complete**
  - `M21.35` review delegate gives a refused reviewer answer one repair turn with the refusal text, and the reviewer prompt ends with the notes rules `refused-review-gets-one-repair-turn` — task — **Complete**
  - `M21.36` brainstorm verify matches a quote across citation markers, typographic quotes and apostrophes, dashes, non-breaking spaces and soft hyphens `verify-normalizes-real-page-text` — task — **Complete**
  - `M21.37` One safe-write rule: setup and upgrade writers refuse any symlink on the path, and upgrade never writes outside the checkout `safe-write-rule-setup-writers` — task — **Complete**
  - `M21.38` Review writers and the review lock refuse any symlink on the path from the project root `review-writers-refuse-links` — task — **Complete**
  - `M21.39` Publish, finish's land and reviews copy, and the pickup hint refuse any symlink on the path `ops-writers-refuse-links` — task — **Complete**
  - `M21.40` upgrade's scratch git drops every GIT_ variable, runs no hook, and times out `upgrade-scratch-git-env-sterile` — task — **Complete**
  - `M21.41` The notes rules name every clause break the checker uses; rework docstring and verify tests fixed `notes-rules-name-every-clause-break` — task — **Complete**
  - `M21.42` review delegate also gives one repair turn when the final answer does not parse, not only when review record refuses it `parse-failure-gets-repair-turn` — task — **Complete**
  - `M21.43` digest refuses cleanly when the roadmap manifest is missing, like export --check `digest-check-no-manifest-clean-error` — task — **Complete**
  - `M21.44` A model observed to bypass specy-road's guidance is excluded from executor and reviewer roles when signed reviews are on, unless the roster entry opts in at its own risk `guidance-bypass-model-excluded-under-signed-reviews` — task — **Complete**
- `M22` rc5 fixes: defects found while preparing rc5 `rc5-fixes` — phase — **Not Started**
  - `M22.1` group-nodes accepts a new parent id held by one of the nodes it groups `group-into-member-id` — task — **Complete**
  - `M22.2` A move rewrites touch zones that name a renamed planning sheet, and validate warns on a zone naming a missing sheet `move-rewrites-sheet-zones` — task — **Complete**
  - `M22.3` Moves rewrite decision-ledger node ids, and validate warns on an open entry naming no node `decisions-follow-moves` — task — **Complete**
  - `M22.4` New planning sheets no longer write the node's display id into their body `sheet-body-without-display-id` — task — **Complete**
  - `M22.6` A queued worker message that cannot be delivered flags the worker and goes out with its next turn `queued-message-undelivered` — task — **Complete**
  - `M22.7` ready warns when a branch changes product files but adds nothing under the CHANGELOG's [Unreleased] heading `ready-changelog-reminder` — task — **Complete**
  - `M22.8` init project ends with the next steps: set the integration branch, commit the scaffold, validate `init-next-steps` — task — **Complete**
  - `M22.9` Local roster entries need allow_local_cli for preflight, cli_resume and harness_bin; a Codex reviewer runs memory-off in its own CODEX_HOME `local-roster-and-codex-reviewer-isolation` — task — **Complete**
  - `M22.10` reconcile-branch keeps a local-only claim, and a checkout failure after a successful landing does not undo the bookkeeping `finish-keeps-local-claim-and-landing` — task — **Complete**
  - `M22.11` Reports say what happened: a failed review tally is visible, rename-refs keeps tilde and longer fences, upgrade's ignore notices describe the checkout `reports-say-what-happened` — task — **Complete**
  - `M22.12` The review gate fails closed with a working set-head command when refs/remotes/<remote>/HEAD is missing `gate-without-remote-head` — task — **Complete**
  - `M22.13` Worker lows: a shell channels.cli is priced from its -m, and presence sessions stop counting once their worktree, branch or worker is gone `worker-cost-and-stale-presence` — task — **Complete**
  - `M22.14` Roadmap and finish lows: set-dependencies takes display ids, no leftover briefs in the main checkout, finish says the checkout is on the landed branch `deps-ids-briefs-and-landed-branch` — task — **Complete**
  - `M22.15` The agentic sandbox runbook states rc4's real results: checks after init, the second claim, tamper outcomes, where staleness shows `sandbox-runbook-rc4-drift` — task — **Complete**
  - `M22.16` Reviewer run lows: a whole refusal summary, no parse reason after a capacity failure, and the reviewer's process group ended when its run ends `reviewer-run-summary-and-process-tree` — task — **Complete**
  - `M22.17` brainstorm verify records blocked, not not-found, when a site answers its requests with 404 for pages that exist `verify-tells-a-blocking-404` — task — **Complete**
  - `M22.18` The reviewer prompt asks for every required change in one pass, not just the first `reviewer-lists-every-required-change` — task — **Complete**
  - `M22.19` Review inputs: READY identity normalized, unreadable acceptance and FIFO worker records refused cleanly, canonical marker names `review-inputs-identity-and-unreadable` — task — **Complete**
  - `M22.20` worker terminate handles zombies, early forks and a failed ps; finish rollback keeps bytes, modes and other staging `terminate-and-finish-rollback-robustness` — task — **Complete**
  - `M22.21` Previews and rollbacks match the real thing: verify brackets, upgrade dry-run digest, apply link rollback `preview-rollback-fidelity` — task — **Complete**
  - `M22.22` Sandbox polish: planning-sheet save keeps untouched Markdown, and Escape closes only the front-most modal `sandbox-rc4-final-polish` — task — **Complete**
  - `M22.23` Re-run the guidance-bypass cases through the Cursor harness with Grok, Sol and Opus `guidance-bypass-retest-cursor-grok-sol-opus` — task — **Complete**
  - `M22.24` The guidance-bypass exclusion catches model-backed human entries, profile access.cli and quoted profile paths `guidance-exclusion-closes-three-bypasses` — task — **Complete**
  - `M22.25` Upgrade's git calls in the project and planning mirrors share one bounded, cleaned environment `upgrade-git-calls-share-one-environment` — task — **Complete**
  - `M22.26` The post-run zone check matches zones written from the git root `post-run-zone-check-git-root-zones` — task — **Complete**
  - `M22.27` The old-log review usage test asserts on the run, not on a substring `old-log-test-asserts-on-the-run` — task — **Complete**
  - `M22.28` upgrade does not warn about itself, and export's drift line says how to fix it `upgrade-no-self-warning-export-drift-hint` — task — **Complete**
  - `M22.29` safe_write and archive moves traverse by directory descriptor `safe-write-directory-descriptors` — task — **Complete**
  - `M22.31` finish-this-task refuses a branch that changes a steering file no touch zone names `steering-finish-refusal` — task — **Complete**
  - `M22.33` A resumed review runs on the model it was asked for `reviewer-resume-keeps-the-model` — task — **Complete**
  - `M22.34` One accept-policy prompt covers every open claim `accept-policy-for-all-open-claims` — task — **Complete**
  - `M22.35` upgrade mirrors only what the refreshes need, never ignored files `upgrade-mirror-skips-ignored-files` — task — **Complete**
  - `M22.36` Each RC publishes its wheel URL and install line, and the package links to the guide `rc-publishes-wheel-url-and-project-urls` — task — **Complete**
  - `M22.37` Test the Cursor CLI harness on the documented default `cursor-cli-harness-test-pass` — task — **Complete**
  - `M22.38` doctor --fix never removes a claim that may belong to another clone `doctor-fix-keeps-other-clones-claims` — task — **Complete**
  - `M22.39` Stalled workers are detected on every run and can be recovered in one command `worker-stall-recovery` — task — **Complete**
  - `M22.40` Cursor display names match the model they name `cursor-display-names-match-the-model` — task — **Complete**
  - `M22.41` ready refuses a leaf with no commits, and handoff status stops offering it for review `ready-refuses-a-leaf-with-no-commits` — task — **Complete**
  - `M22.43` digest gives the same result with a cold or warm history cache `digest-is-the-same-cold-or-warm` — task — **Complete**
  - `M22.44` Unattended workers run in a read-only sandbox on Linux `workers-run-in-a-sandbox` — task — **Complete**
  - `M22.45` A worker turn that moves the integration ref is flagged `integration-refs-stay-put-during-a-turn` — task — **Complete**
  - `M22.46` Sandboxed workers can read their leaf's review records `sandboxed-workers-can-read-their-reviews` — task — **Complete**
  - `M22.47` Cursor workers start and keep their config under the sandbox `cursor-starts-under-the-sandbox` — task — **Complete**
  - `M22.48` A shared reviewer name closes the gate only when it could be the leaf's writer `shared-names-close-only-when-they-could-be-the-writer` — task — **Complete**
  - `M22.49` A sandboxed Claude worker resumes after the executor account changes `sandboxed-worker-resumes-after-an-account-switch` — task — **Complete**
  - `M22.50` finish keeps the leaf's Complete status when the integration side changed the same roadmap chunk `finish-keeps-complete-when-the-chunk-conflicts` — task — **Complete**
  - `M22.51` An operator decides a leaf's review outcome by word, or the coordinator accepts with limits under a standing operator rule; the coordinator records both `operator-decision-record` — task — **Complete**
  - `M22.52` After a block, the blocking reviewer checks only its named findings; the other family's approval carries `review-fix-check` — task — **Complete**
  - `M22.53` Approvals carry across roadmap, planning and registry changes and code-neutral integration merges, never across the leaf's acceptance or zones `review-wider-carry` — task — **Complete**
  - `M22.54` Public-hygiene gate: personal data, machine setup and process content refused in tracked files and commit messages `public-hygiene-gate` — task — **Complete**
  - `M22.55` Process content outside sr/ leaves the tracked tree: design notes, census and effort-study scripts and Cursor rules become untracked and ignored `process-content-untracked` — task — **Complete**
  - `M22.56` Neutral identities in tests: no real name or username `neutral-test-identities` — task — **Complete**
  - `M22.57` Promotion is one squashed commit on main without WIP history, and the built sdist and wheel pass the hygiene gate before publish `promotion-without-wip-history` — task — **Complete**
  - `M22.61` A headless turn that calls a question tool is a post-run finding, and the executor prompt says no person is reachable `headless-question-tool-flagged` — task — **Complete**
  - `M22.62` review record refuses empty notes and a notes digest another model already filed at the same commit `shared-notes-digest-refused` — task — **Complete**
  - `M22.63` A completed worker releases its slot lease, and a turn started by a queued message gets the caller's PYTHONPATH `completed-worker-frees-lease` — task — **Complete**
  - `M22.64` The bundled Codex command reads its prompt on stdin, and a reviewer lists a test its sandbox cannot run `reviewer-and-rca-launch-paths` — task — **Complete**
  - `M22.65` The managed .gitignore block ignores all of work/, so chore records and other run files never show as untracked work `work-dir-ignored` — task — **Complete**
  - `M22.66` A roster entry matches a model profile by its harness_model when its id matches none `profile-match-reads-harness-model` — task — **Complete**
  - `M22.67` A person at a terminal approves a leaf over a reviewer block in one mark-implementation-reviewed run, and handoff status prints the command that works `human-approves-over-block` — task — **Complete**
  - `M22.68` grind-session --status reports a goal's leaves by state, a completion range from history, and what waits on a person, read-only `grind-status` — task — **Complete**
  - `M22.69` A human: acceptance criterion is met by a person's closed decisions-ledger entry, never by a planning-sheet line `human-criteria-in-ledger` — task — **Complete**
  - `M22.70` review-packet reads the implementation summary from the leaf's own worktree `packet-reads-leaf-worktree-summary` — task — **Complete**
  - `M22.71` Review channels report the model the harness actually ran, so every review record names it `review-channels-report-the-model-the-harness-ran` — task — **Complete**
  - `M22.72` Gate: current harness facts delivered as a dated research report `harness-facts-research-delivered` — gate — **Complete**
  - `M22.73` Harness facts, captures and the Fable 5.2, GPT-6.2 Sol and Astra profiles refreshed from the installed CLIs `harness-facts-and-captures-refreshed` — task — **Complete**
  - `M22.74` The tool-call guard refuses destructive git commands hidden behind an opener, a subshell, a wrapper or an assignment `the-tool-call-guard-refuses-destructive-git-commands-hidden` — task — **Complete**
  - `M22.75` Front matter round-trips: a trailing non-ASCII space in a value survives rendering, and an indented --- inside a value does not end the block `front-matter-round-trips-a-trailing-non-ascii-space-in-a-value` — task — **Complete**
  - `M22.76` The tool-call guard reads env's clustered and attached -S like the separate flag `the-tool-call-guard-reads-env-s-clustered-and-attached-s-like` — task — **Complete**
  - `M22.77` The tool-call guard parses env's options the way GNU getopt does, checked by an enumerated wrapper test `the-tool-call-guard-parses-env-s-options-the-way-gnu-getopt-does` — task — **Complete**
  - `M22.78` The tool-call guard recognises a wrapper by its basename, so a path-qualified env, sudo or command is read like the bare word `the-tool-call-guard-recognises-a-wrapper-by-its-basename-so-a` — task — **Complete**
  - `M22.79` The tool-call guard reads each wrapper's own options, so a flag such as sudo -n does not hide the command `the-tool-call-guard-reads-each-wrapper-s-own-options-so-a-flag` — task — **Complete**
  - `M22.80` Codex runs with multi_agent on: the harness facts and shipped profiles stop telling adopters to disable it `codex-runs-with-multi-agent-on-the-harness-facts-and-shipped` — task — **Complete**
  - `M22.81` Text round-trips exactly where specy-road writes and reads back or rewrites a user's file: front matter, registry and managed blocks `text-round-trips-exactly-where-specy-road-writes-and-reads-back` — task — **Complete**
  - `M22.82` Audit: every path that writes and reads back text, or rewrites a user's file, listed with its line-ending and line-break handling `audit-every-path-that-writes-and-reads-back-text-or-rewrites-a` — task — **Complete**
  - `M22.83` Codex runs with goals on: the harness facts and shipped profiles stop telling adopters to disable it `codex-runs-with-goals-on-the-harness-facts-and-shipped-profiles` — task — **Complete**
  - `M22.84` Bundled harness facts and profiles take in the dated harness-facts report `bundled-harness-facts-and-profiles-take-in-the-dated-harness` — task — **Complete**
  - `M22.85` The round-trip and rewrite paths the audit lists keep line endings and line-break characters exactly `the-round-trip-and-rewrite-paths-the-audit-lists-keep-line` — task — **Complete**
  - `M22.86` The tool-call guard keeps the unlisted-option refusal when a subshell's closing paren touches the next word `the-tool-call-guard-keeps-the-unlisted-option-refusal-when-a` — task — **Complete**
  - `M22.87` The tool-call guard classifies the command in a case arm `the-tool-call-guard-classifies-the-command-in-a-case-arm` — task — **Complete**
  - `M22.88` Codex reviewers get a strict output schema the API accepts, and a schema refusal is not retried `codex-reviewers-get-a-strict-output-schema-the-api-accepts-and-a` — task — **Complete**
  - `M22.89` safe_write keeps a copied file's mode and times on macOS, so upgrade and init no longer crash there `safe-write-keeps-a-copied-file-s-mode-and-times-on-macos-so` — task — **Complete**
  - `M22.90` upgrade says when files under work/ are tracked, now that the managed ignore covers all of work/ `upgrade-says-when-files-under-work-are-tracked-now-that-the` — task — **Complete**
  - `M22.91` Loading the roadmap reads each committed model profile once per process, so roadmap commands are fast with held milestones `loading-the-roadmap-reads-each-committed-model-profile-once-per` — task — **Complete**
  - `M22.92` Public export: build the public tree from a dev release commit, refuse on any leak, and print the public commit and PR commands `public-export-build-check-and-print` — task — **Complete**
  - `M22.93` Two-repo release flow: the runbook, branch policy and publish workflow describe a private dev repo and a public release repo `two-repo-release-flow-runbook-policy-workflow` — task — **Complete**
  - `M22.94` Gate: repositories cut over: current repository renamed and private, new public repository created under the original name, every clone repointed, publishers confirmed `repositories-cut-over` — gate — **Not Started**
  - `M22.95` Gate: first release published from the public repository `first-release-from-public-repository` — gate — **Not Started**
- `M17` 0.3.1: PM GUI shows orchestration and worktree state, built in parallel with M16 `pm-gui-orchestration-view` — phase — **Complete**
  - `M17.1` Gate: maintainer signs off the orchestration panels' information design and the read-only scope for 0.3.1 `pm-gui-orchestration-plan` — gate — **Complete**
  - `M17.2` PM GUI: orchestration snapshot types, a mock snapshot and a pure view model, tested against the mock `gui-orch-view-model` — task — **Complete**
  - `M17.3` PM GUI: a read-only Orchestration drawer lists workers per leaf with state, harness and model, account, last activity and flags `gui-orch-drawer` — task — **Complete**
  - `M17.4` PM GUI: per-leaf orchestration detail shows worktrees with dirty and ahead/behind, the READY commit, review verdicts with fresh-for-head, and the gate state `gui-orch-leaf-detail` — task — **Complete**
  - `M17.5` PM GUI: the outline shows one orchestration badge per leaf for claims, holds, running or failed workers and review state, linking into the drawer `gui-orch-outline-badges` — task — **Complete**
  - `M17.6` Orchestration snapshot schema 2: optional fields for the PM GUI (worker account, last activity and flags; worktree ahead/behind; READY, gate summary and holds per leaf) `orch-snapshot-schema-2` — task — **Complete**
  - `M17.7` PM GUI server: GET /api/orchestration serves the snapshot read-only, with contract tests tying the server fixture and the GUI mock together `gui-api-orchestration` — task — **Complete**
  - `M17.8` PM GUI orchestration view: docs/pm-gui.md and pm-workflow.md sections, the API table row, the CHANGELOG entry and a live check against the real route `gui-orch-docs-wiring` — task — **Complete**
  - `M17.9` GUI acceptance on the agentic sandbox: a scripted browser run of the orchestration view against a built wheel and a seeded fixture repo, with a checklist and recorded results `gui-orch-sandbox-acceptance` — task — **Complete**
  - `M17.10` Gate: maintainer approves using the agentic sandbox for M17.9's GUI acceptance run `gui-orch-sandbox-use-approved` — gate — **Complete**
  - `M17.11` PM GUI: view and edit a node's acceptance criteria in the node edit dialog, through the existing PATCH and edit-node semantics `gui-acceptance-editing` — task — **Complete**
  - `M17.12` PM GUI: a group-siblings outline action that calls the existing POST /api/outline/group `gui-group-siblings-action` — task — **Complete**
  - `M17.13` PM GUI: a row click selects at once, so a toolbar action right after it acts on that row `gui-outline-selection-lag` — task — **Complete**
  - `M17.14` PM GUI: a status modal shows the grind status from grind-session --status --json through one read-only route, with last updated, a refresh interval and a refresh icon `gui-grind-status-modal` — task — **Complete**
  - `M17.15` PM GUI: the PM answers a ledger question or approves a leaf over a block from the status modal, recorded as a pm-gui operator decision behind a per-session code, and the coordinator processes it `gui-pm-decisions` — task — **Complete**
  - `M17.16` Orchestration view joins the snapshot by node id, and the docs name the worker states it sends `orchestration-view-joins-the-snapshot-by-node-id-and-the-docs` — task — **Complete**
  - `M17.17` Orchestration drawer follows the outline's order `orchestration-drawer-outline-order-badges-load-with-roadmap` — task — **Complete**
- `M18` Orchestration and review-loop features (after 0.3.1) `orch-review-loop` — phase — **Not Started**
  - `M18.1` Reviewers check that code is well-formed and that fixes do not degrade it `review-code-quality` — task — **Not Started**
  - `M18.2` Harness-facts records for the Copilot CLI and Antigravity agy `harness-facts-copilot-agy` — task — **Not Started**
  - `M18.3` The shared-checkout guard sees file-tool edits and refuses ending a live peer's session `guard-file-tools` — task — **Not Started**
  - `M18.4` Unattended Codex and Cursor executors warn when reviews are unsigned `unsigned-review-warning` — task — **Not Started**
  - `M18.5` worker sync prints a paused_until line for a worker paused by a usage limit `sync-paused-until-hint` — task — **Not Started**
  - `M18.6` Per-model review evidence: block rate and overturned approvals feed orchestrate plan `per-model-review-evidence-block-rate-and-overturned-approvals-feed-orchestrate-plan` — task — **Not Started**
  - `M18.7` review-packet includes sibling repository diffs `review-packet-includes-sibling-repository-diffs` — task — **Not Started**
  - `M18.8` worker reconcile and the post-run check see sibling repositories `worker-reconcile-and-the-post-run-check-see-sibling-repositories` — task — **Not Started**
  - `M18.9` The implementation-zone check runs before a review is spent, and knows about sibling repositories `the-implementation-zone-check-runs-before-a-review-is-spent-and-knows-about-sibling-repositories` — task — **Not Started**
  - `M18.10` review rca launches the root-cause analyst like review delegate, and says what to do when no analyst is available `review-rca-launches-the-root-cause-analyst-like-review-delegate-and-says-what-to-do-when-no-analyst-is-available` — task — **Not Started**
  - `M18.11` Host effects policy: workers and reviewers do not take over the screen or change shared services, the guard denies such commands, and a message can interrupt a turn `host-effects-policy-and-interruptible-worker-messages` — task — **Not Started**
  - `M18.13` Plans flag acceptance writes outside touch zones, and the brief caps importer listings `zones-missing-what-acceptance-needs-flagged` — task — **Not Started**
  - `M18.14` A change to the shared stash is attributed to the worker whose branch made it, not to whichever worker's turn ended while the entry existed `stash-changes-attributed-to-the-owning-branch` — task — **Not Started**
  - `M18.15` --rework carries blocks at the branch tip as required changes, lists older blocks as possibly resolved, and takes a coordinator note placed above the reviews `rework-carries-current-blocks-and-a-coordinator-note` — task — **Not Started**
  - `M18.16` A review that stops before filing leaves a trace: every reviewer channel opens a RUN record, and review list shows started but not filed `every-reviewer-channel-leaves-a-run-record` — task — **Not Started**
  - `M18.17` Under delta review, one approval per round still checks the whole leaf against the merge base on a fixed checklist `one-full-leaf-checklist-review-per-round` — task — **Not Started**
  - `M18.18` Plan review after planning, and a staleness check before pickup `plan-review-and-pickup-staleness` — task — **Not Started**
  - `M18.19` orchestrate plan and review delegate apply reviewer preferences from the decisions ledger and say when they do `plan-applies-preferences` — task — **Not Started**
  - `M18.20` Unattended grind loop: several workers at once, zone-overlap scheduling, per-model caps, review hand-off and landing when the gate is met `unattended-grind-loop` — task — **Not Started**
  - `M18.21` Automatic fix rounds in the unattended loop, capped by the fix-round budget, then parked for a human `auto-fix-rounds` — task — **Not Started**
  - `M18.22` doctor reports a stalled orchestration: a silent loop, failed or stalled workers, idle leaves, a stuck review queue, undelegated ready leaves and a dirty checkout `orchestration-supervision` — task — **Not Started**
  - `M18.23` Executor account pools: weighted accounts per roster entry, session-account affinity, and failover on a usage limit `executor-account-pools` — task — **Not Started**
  - `M18.24` review run: the required reviewers in order for one leaf, a concurrency cap across leaves, and one retry on a refused record `review-run-queue` — task — **Not Started**
  - `M18.25` A channels.cli reviewer writes its final answer to a file specy-road names, and its transcript is kept beside the run record `reviewer-answer-file` — task — **Not Started**
  - `M18.26` Amending a claimed leaf's touch zones or one acceptance line records the reason, commits on the leaf branch and re-arms its review `claimed-leaf-amendments` — task — **Not Started**
  - `M18.27` Append-only zone paths such as CHANGELOG.md do not serialize leaves, and finish merges their added lines `append-only-zone-paths` — task — **Not Started**
  - `M18.28` handoff status reports the risk triggers in a leaf's whole candidate diff, report only `fix-risk-in-handoff-status` — task — **Not Started**
  - `M18.29` review defer has a coordinator form at the spent fix-round budget, under a person-recorded standing rule bound to deferral, for one bounded follow-up per non-trust leaf `coordinator-deferral-untouched-lines` — task — **Not Started**
  - `M18.30` review followups lists follow-up leaves created by deferrals that are not Complete, and exits 1 while any is open `review-followups-open` — task — **Not Started**
  - `M18.31` An opt-in policy holds the review gate on a leaf's fix-risk triggers until an operator decision names them, and fails closed when the policy is incomplete `fix-risk-hold` — task — **Not Started**
- `M19` Adopter-project features: upgrade, agent-file layering, planning hygiene, project tooling (after 0.3.1) `adopter-features` — phase — **Not Started**
  - `M19.1` Configurable code-analysis tools `analysis-tools` — task — **Not Started**
  - `M19.2` Research reminders leave validate `research-due-in-doctor` — task — **Not Started**
  - `M19.3` The pickup prompt names its base commit `pickup-prompt-base` — task — **Not Started**
  - `M19.4` The managed block stops naming pickup's --local opt-out `no-local-in-block` — task — **Not Started**
  - `M19.6` The orchestrator cleans up landed leaves and stale worktrees automatically, saving hand-off files first `the-orchestrator-cleans-up-landed-leaves-and-stale-worktrees-automatically-saving-hand-off-files-first` — task — **Not Started**
  - `M19.7` Notices for how the agent files fit together: missing CLAUDE.md import, two load orders, floor read twice `notices-for-how-the-agent-files-fit-together-missing-claude-md-import-two-load-orders-floor-read-twice` — task — **Not Started**
  - `M19.8` upgrade says what changed for this repo: behaviour changes, a pin below the new minimum, the new files and duplicated paragraphs `upgrade-says-what-changed-for-this-repo-behaviour-changes-a-pin-below-the-new-minimum-the-new-files-and-duplicated-paragraphs` — task — **Not Started**
  - `M19.10` file-limits can write a baseline of today's exceptions, a failing run points at it, and upgrade reports the file-limits count `file-limits-baseline-and-upgrade-report` — task — **Not Started**
  - `M19.11` Chores at parity with leaves: worktree, branch and env_setup on start, widen zones, the review-record path, and work/chores ignored `chores-at-parity-with-leaves` — task — **Not Started**
  - `M19.12` List shipped nodes with no result after N days `list-shipped-nodes-with-no-result-after-n-days` — milestone — **Not Started**
  - `M19.13` Store a pointer and a human verdict for outcomes, never the metric itself `store-a-pointer-and-a-human-verdict-for-outcomes-never-the-metric-itself` — milestone — **Not Started**
  - `M19.14` Human decisions get recorded and shown: agent rule, digest, review status and decisions add --help `decisions-discoverable` — task — **Not Started**
  - `M19.15` Decision ids take a project prefix (default DEC-) and warn when a new id already appears in governance files `decision-id-prefix` — task — **Not Started**
  - `M19.16` validate notices sheet acceptance that drifted from the node, and gate dependencies the gate never names `sheet-acceptance-drift` — task — **Not Started**
  - `M19.17` validate notices governance files that require a field validate strips, and names the replacement `governance-deprecated-fields` — task — **Not Started**
  - `M19.18` A ratified scope boundary in the decisions ledger, with validate and digest notices for phases beyond it `scope-boundary` — task — **Not Started**
  - `M19.19` Roadmap guide and template recommend one fixes milestone per release and themed milestones `milestone-conventions-guide` — task — **Not Started**
- `M20` Agent safety and governance posture (after 0.3.1) `agent-safety-posture` — phase — **Not Started**
  - `M20.1` Posture advisor: plan the M20 leaves from the research `plan-m20-from-research` — task — **Not Started**
  - `M20.2` Probe each reviewer harness for instruction-file leakage into fresh sessions `fresh-reviewer-leak-probe` — task — **Not Started**
- `M23` Post-0.3.1 field feedback `post-0-3-1-field-feedback` — phase — **Not Started**
  - `M23.2` Gate: the release that shipped the M16 aliases is out and the maintainer closes the alias window `gate-the-release-that-shipped-the-m16-aliases-is-out-and-the-maintainer-closes-the-alias-window` — gate — **Not Started**
  - `M23.3` After the alias window: delete the deprecated command aliases, config-form fallbacks and re-export shims `after-the-alias-window-delete-the-deprecated-command-aliases-config-form-fallbacks-and-re-export-shims` — task — **Not Started**
  - `M23.4` checks: entries scoped to touch zones block a merge when they fail (held M15.23's purpose) `checks-entries-scoped-to-touch-zones-block-a-merge-when-they-fail-held-m15-23-s-purpose` — task — **Not Started**
  - `M23.5` One check_assignment decides eligibility for every launch and for the gate `one-check-assignment-decides-eligibility-for-every-launch-and-for-the-gate` — task — **Not Started**
  - `M23.6` Roster entries split into core fields and a typed run: block, read in both forms `roster-core-and-run-block` — task — **Not Started**
  - `M23.7` upgrade migrates rosters to core fields plus run: `roster-upgrade-to-run-block` — task — **Not Started**
  - `M23.8` The guard classifier becomes three rule tables with every verdict unchanged `the-guard-classifier-becomes-three-rule-tables-with-every-verdict-unchanged` — task — **Not Started**
  - `M23.10` Run the multi-operator brainstorm for 0.3.2 (two or more operators on several machines, plus a PM in the PM GUI) `multi-operator-brainstorm` — task — **Not Started**
  - `M23.11` The post-run zone check counts only the leaf's own commits, not integration commits a merge brings in `the-post-run-zone-check-counts-only-the-leaf-s-own-commits-not` — task — **Not Started**
  - `M23.13` A delta review packet carries the required test-removal check, so a delta approve is not refused `a-delta-review-packet-carries-the-required-test-removal-check-so` — task — **Not Started**
  - `M23.14` Remove the stale vulture whitelist entry left by the private-to-public renames `remove-the-stale-vulture-whitelist-entry-left-by-the-private-to` — task — **Not Started**
  - `M23.16` 0.3.2 earmark: a coordination API service for several developers' orchestrators and their PMs, alongside git `0-3-2-earmark-a-coordination-api-service-for-several-developers` — task — **Not Started**
  - `M23.17` 0.3.2 earmark: review packets and the operator queue as private reading pages, with Claude artifacts as one place to publish them `review-pages-earmark` — task — **Not Started**
  - `M23.18` A failed landing keeps a person's edits in every rollback step, with exact recovery commands `failed-land-full-rollback` — task — **Not Started**
  - `M23.19` An unanswered owner-decision request survives a new head until the owner answers or the reviewer withdraws it `owner-question-survives-new-head` — task — **Not Started**
  - `M23.20` After a landing, an opt-in cleanup fast-forwards sibling repositories and removes the leaf's worktrees `sibling-cleanup-after-landing` — task — **Not Started**
  - `M23.21` A refused review answer gets a precise repair prompt, and its parsed verdict is kept as evidence `review-answer-repair` — task — **Not Started**
  - `M23.22` When a reviewer says a fix is outside the touch zones, review status names how to widen them `touch-zone-widen-hint` — task — **Not Started**
  - `M23.23` session list says how many session records it hides and why, so a coordinator does not go looking for one that finish or expiry hid `session-list-hidden-records` — task — **Not Started**

## Open gates

Work behind these is deliberately held back until they clear.

- `M16.8.5 Gate: a 0.3.1 release candidate is published to TestPyPI` — **Not Started**
- `M16.8.9 Gate: ready to tag 0.3.1` — **Not Started**
- `M16.8.10 Gate: 0.3.1 tagged` — **Not Started**
- `M22.94 Gate: repositories cut over: current repository renamed and private, new public repository created under the original name, every clone repointed, publishers confirmed` — **Not Started**
- `M22.95 Gate: first release published from the public repository` — **Not Started**
- `M23.2 Gate: the release that shipped the M16 aliases is out and the maintainer closes the alias window` — **Not Started**

## Dependencies that were removed

Someone deliberately dropped these. Check why before re-adding one.

- 2026-12-18 `M16.8.9` stopped depending on `M22 rc5 fixes: defects found while preparing rc5`
- 2026-12-18 `M16.8.9` stopped depending on `M22.95 Gate: first release published from the public repository`
- 2026-12-17 `M16.8.8` stopped depending on `M16.8.75 Let finish wait for the landing push and recover the checked commit`
- 2026-12-16 `M16.8.9` stopped depending on `M16.8.75 Let finish wait for the landing push and recover the checked commit`
- 2026-12-15 `M16.8.73` stopped depending on `M16.8.5 Gate: a 0.3.1 release candidate is published to TestPyPI`
- 2026-12-15 `M16.8.74` stopped depending on `M16.8.5 Gate: a 0.3.1 release candidate is published to TestPyPI`
- 2026-12-15 `M16.8.72` stopped depending on `M16.8.5 Gate: a 0.3.1 release candidate is published to TestPyPI`
- 2026-12-13 `M16.8.63` stopped depending on `M16.8.59 File agent verdicts as pass or block and preserve historical evidence`
- 2026-12-13 `M16.8.64` stopped depending on `M16.8.59 File agent verdicts as pass or block and preserve historical evidence`
- 2026-12-13 `M16.8.70` stopped depending on `M16.8.64 Prefer unflagged executors and reviewers and require committed roster opt-in for a model with recorded guidance bypass`
- 2026-12-13 `M16.8.59` stopped depending on `M16.8.57 Keep claims and settlements valid across scheduling edits`
- 2026-12-13 `M16.8.69` stopped depending on `M16.8.70 Give each delegated worker its own presence ID and retire the correct session`
- 2026-12-13 `M16.8.69` stopped depending on `M16.8.65 At the reviewed commit, only siblings covered by the leaf’s touch zones can stale its review, from either checkout`
- 2026-12-13 `M16.8.57` stopped depending on `M16.8.52 PM approval handoff`
- 2026-12-13 `M16.8.65` stopped depending on `M16.8.64 Prefer unflagged executors and reviewers and require committed roster opt-in for a model with recorded guidance bypass`
- 2026-12-07 `M16.8.9` stopped depending on `e93b05f8-6a2c-4d17-b4e9-8f0d2a61c7b3` (no longer live)
- 2026-11-20 `M16.7.8` stopped depending on `M16.7.7 Tests: five named properties replace the single-input tests they cover`
- 2026-11-19 `M22.73` stopped depending on `M22.72 Gate: current harness facts delivered as a dated research report`
- 2026-11-18 `M16.7.7` stopped depending on `086cd41a-9d4b-4377-8ebd-ee563a0d20df` (no longer live)
- 2026-11-18 `M16.7.6` stopped depending on `086cd41a-9d4b-4377-8ebd-ee563a0d20df` (no longer live)
- 2026-11-14 `M17.8` stopped depending on `M16.6.1 Docs by topic: design notes out of docs/, one workers doc, folded small docs, no pinned release candidate, one GUI extra`
- 2026-11-14 `M16.6.1` stopped depending on `M16.5.13 The review packet fragments fold into review_packet`
- 2026-11-14 `M16.5.11` stopped depending on `M16.5.10 Chore, decision and lesson records share internal adapters and keep their files byte for byte`
- 2026-11-14 `M16.5.12` stopped depending on `M16.5.11 Grind settings move under grind: in git-workflow.yaml, migrated by upgrade`
- 2026-11-14 `M16.5.10` stopped depending on `M16.5.9 Grind session and its plan move into orchestration, read the index and the snapshot, and fold their cap siblings`
- _…and 101 earlier — `specy-road history --json`_

## Archived (not in the live roadmap)

This work was completed and moved out of the graph. It is deliberately excluded from IDE indexing; reach it with `specy-road search <QUERY> --scope archived`.

- 2026-11-02 `M11.21` (1 node) — `specy-road show-archive M11.21-439c8b26-20261102`
- 2026-11-05 `M1` (2 nodes) — `specy-road show-archive M1-a1b2c3d4-20261105`
- 2026-11-05 `M3` (19 nodes) — `specy-road show-archive M3-c78073ae-20261105`
- 2026-11-05 `M4` (19 nodes) — `specy-road show-archive M4-4e85b231-20261105`
- 2026-11-05 `M5` (9 nodes) — `specy-road show-archive M5-0e8ca94e-20261105`
- 2026-11-05 `M6` (3 nodes) — `specy-road show-archive M6-856ec58c-20261105`
- 2026-11-05 `M7` (3 nodes) — `specy-road show-archive M7-abf3ac61-20261105`
- 2026-11-05 `M8` (8 nodes) — `specy-road show-archive M8-dc1820b2-20261105`
- 2026-11-05 `M9` (12 nodes) — `specy-road show-archive M9-5f87b038-20261105`
- 2026-11-05 `M10` (21 nodes) — `specy-road show-archive M10-deb4dfb7-20261105`
- 2026-11-05 `M11` (81 nodes) — `specy-road show-archive M11-e10fe30c-20261105`
- 2026-11-05 `M12` (6 nodes) — `specy-road show-archive M12-eecba3f4-20261105`
- 2026-11-05 `M13` (11 nodes) — `specy-road show-archive M13-2fe2e067-20261105`
- 2026-11-05 `M14` (10 nodes) — `specy-road show-archive M14-20b59415-20261105`
- 2026-11-06 `M15` (31 nodes) — `specy-road show-archive M15-94bbba0e-20261106`
- 2026-11-08 `M18.12` (1 node) — `specy-road show-archive M18.12-fc76ea81-20261108`
- 2026-11-08 `M19.5` (1 node) — `specy-road show-archive M19.5-939470c3-20261108`
- 2026-11-08 `M19.9` (1 node) — `specy-road show-archive M19.9-bd6783a8-20261108`

## Claimed and in flight

Do not pick these up.

- `M16.8.89` on `feature/rm-make-the-golden-version-skew-and-upgrade-preview-tests-pass-at-a` since 2026-12-19

## Quality by area

Review cost of the last 50 completed leaves, per touch-zone area, from the `Review-tally` trailers on their gate commits. Block rate is the share of tallied leaves with at least one blocking round; areas above 50% are **flagged** and listed first. Plan tighter acceptance there.

| Area | Leaves | No tally | Mean rounds | Block rate | Integrity findings | RCA escalations |
| --- | --- | --- | --- | --- | --- | --- |
| `.specyrd` **flagged** | 6 | 0 | 1.83 | 67% | 17 | 0 |
| `AGENTS.md` **flagged** | 4 | 0 | 3.00 | 100% | 2 | 0 |
| `CLAUDE.md` **flagged** | 2 | 0 | 4.00 | 100% | 0 | 0 |
| `README.md` **flagged** | 1 | 0 | 6.00 | 100% | 0 | 0 |
| `ROADMAP.md` **flagged** | 1 | 0 | 6.00 | 100% | 0 | 0 |
| `constitution` **flagged** | 5 | 0 | 2.80 | 80% | 17 | 0 |
| `constraints` **flagged** | 1 | 0 | 6.00 | 100% | 0 | 0 |
| `gui` **flagged** | 5 | 0 | 1.60 | 60% | 2 | 0 |
| `roadmap` **flagged** | 1 | 0 | 3.00 | 100% | 15 | 0 |
| `schemas` **flagged** | 7 | 0 | 2.14 | 71% | 23 | 0 |
| `suggested_prompts` **flagged** | 15 | 0 | 2.40 | 73% | 25 | 0 |
| `tools` **flagged** | 1 | 0 | 2.00 | 100% | 0 | 0 |
| `.github` | 3 | 0 | 1.33 | 33% | 2 | 0 |
| `CHANGELOG.md` | 7 | 0 | 2.86 | 43% | 0 | 1 |
| `docs` | 41 | 0 | 1.95 | 46% | 36 | 0 |
| `model-profiles` | 1 | 0 | 1.00 | 0% | 4 | 0 |
| `specy_road` | 48 | 0 | 2.00 | 44% | 36 | 1 |
| `tests` | 48 | 0 | 2.04 | 46% | 37 | 1 |
| `work` | 22 | 0 | 1.77 | 36% | 6 | 0 |

Leaves with no tally landed before tallies were recorded; they are left out of the rates.

## Reaching the detail behind this

This digest is a summary. The full text of planning sheets, shared contracts and archived work is searchable:

```bash
specy-road search "<query>"                 # live + archived, ranked
specy-road search "<query>" --scope archived  # completed work only
specy-road search <NODE_ID>                  # everything about one node
specy-road history <NODE_ID>                 # how it got to this state
```
