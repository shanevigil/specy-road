# Prompt: Align AGENTS.md and agent tooling with specy-road

Copy everything below the line into your agentic coding tool. Replace `[REPO_ROOT]` with your git root if you use absolute paths.

**See also:** For governance-only adoption (vision, constitution, constraints, shared), use [`bootstrap-governance.md`](bootstrap-governance.md). This prompt focuses on **agent entrypoints** (`AGENTS.md`, `CLAUDE.md`, Grok Build (formerly Cursor) rules) and consumer/toolkit boundaries.

---

You are helping adopt **specy-road** coding paradigms in an **existing** project. The repo may already have `.cursor/`, `CLAUDE.md`, `.claude/`, or other agent configuration. Your job is to **merge** specy-road expectations into the existing project-root **AGENTS.md** without discarding valuable team rules.

Adoption order, stated the same way in every suggested prompt: `specy-road init project`, then governance (`bootstrap-governance.md`), then the roadmap (`bootstrap-roadmap.md`), then this prompt (a merge — init already wrote the project-root `AGENTS.md`), then brainstorm (`brainstorm-roadmap.md`) any time after the roadmap exists. Re-run this prompt when agent configuration drifts.

## Consumer vs toolkit

- **This application repository** owns `roadmap/`, `planning/`, the project-root **`AGENTS.md`**, **`CLAUDE.md`**, **`.cursor/`**, **`scripts`** (as used by the project), and environment such as **`SPECY_ROAD_REPO_ROOT`**. Note the two roots: the **git root** holds `.gitignore`, `.cursorindexingignore`, `.claude/`, `.cursor/` and `CLAUDE.md`, while the **project root** holds `AGENTS.md`, `.specyrd/AGENTS.md`, `roadmap/`, `planning/`, `shared/`, `work/`, `constitution/` and `constraints/`. They are the same directory in the default **embedded** layout and differ in the **nested** one (the tree under `sr/`), which `.specyrd/manifest.json` records as `project_root` so the CLI and GUI resolve it. Say which layout this repo uses. Run `specy-road` and `specyrd` from the **git root** in both layouts; do not `cd` into `sr/` first, and do not look for `roadmap/` at the git root of a nested repo. `docs/pm-workflow.md` and the toolkit repository's `README.md` are not copied by `init project`; read them at https://github.com/shanevigil/specy-road/tree/main (docs under `docs/`, the README at the repository root).
- A root-level **`specy-road/`** directory, in an application repo, is often a **local, gitignored clone** of the upstream toolkit for reference—not application source. **Do not** merge agent rules that tell anyone to edit that clone to fix CLI, GUI, or validation behavior. Those fixes belong in the **upstream specy-road repository** or by upgrading the installed package (`pip install --upgrade specy-road`). If this repository **is** the specy-road toolkit, that boundary does not apply: the tree you are editing is the product, and there is no nested clone to leave alone.

Framing matters: later phases merge into `CLAUDE.md` / `.cursor` for **this repo**—not to normalize patching a nested toolkit clone.

## Authoritative references

1. **Consumer AGENTS template:** Same content as `specy-road init project` → the project-root `AGENTS.md` (a short managed stub) and `.specyrd/AGENTS.md` (the full rules: load order, `specy-road brief` example, task loop, review, lean changes).
2. **Agent rules and managed blocks** for consumer repos (Phase 3): the package ships `specy_road/templates/specyrd/agents-rules.md` (written to `.specyrd/AGENTS.md`, which specy-road owns and `specy-road upgrade` rewrites whole), `agents-md-block.md` (the short stub in the project-root `AGENTS.md`: a pointer to `.specyrd/AGENTS.md` plus seven core rules, repeated so an agent that reads only `AGENTS.md` still has them; `"agents_block": "minimal"` in the git root's `.specyrd/manifest.json` makes it a one-line pointer), `claude-md-block.md` (the optional `CLAUDE.md` stub whose imports carry the project prefix the template emits: `@.specyrd/AGENTS.md` and `@.specyrd/AGENTS.team.md` when the project root is the git root, `@sr/.specyrd/AGENTS.md` and `@sr/.specyrd/AGENTS.team.md` when that prefix is `sr/`; created only by `specyrd init --ai claude-code`, which also writes the two files it imports; `specy-road upgrade` (or `upgrade --only stubs`) refreshes or inserts it in any existing `CLAUDE.md`, whichever stub packs are installed) and `agents-team.md` (the header of `.specyrd/AGENTS.team.md`, created once and never rewritten). The stubs are **merged** between markers, never a wholesale replacement of this repo’s own `AGENTS.md` or `CLAUDE.md`. All paths are under the project root (`sr/.specyrd/…` in the nested layout).
3. **Branching and registry:** `docs/git-workflow.md` (register on the integration branch, then `feature/rm-<codename>`, touch zones). `docs/git-workflow.md`, `docs/dev-workflow.md`, `docs/orchestration.md`, `docs/contributor-guide.md` and `docs/orchestration-workers.md` are not written by `specy-road init project` (that ships only `docs/supply-chain-security.md` and `docs/model-profiles-research-notes.md`). Read them in the toolkit repository, https://github.com/shanevigil/specy-road/tree/main/docs . `specy-road upgrade` copies a `docs/` file only when `.specyrd/AGENTS.md`'s load order names it and the repo lacks it.
4. **Consumer boundary (copy-paste snippets):** Align with shipped stubs under `specy_road/templates/adoption/` in the package (`specy-road-consumer-claude-snippet.md`, `004-specy-road-consumer.mdc`) when merging the **specy-road (consumer)** section and optional Grok Build rule—edit the consumer repo’s own files; do not treat those paths as the app’s source tree.

## Phase 1 — Discovery

Inventory:

- `.cursor/rules/**`, `.agents/skills/**` (shared skills; `.cursor/commands/**` only in repos initialised before 0.3.0)
- `CLAUDE.md` at the git root (if any)
- `.claude/skills/**` (symlinks into `.agents/skills/`) or other IDE agent skill folders
- Optional: GitHub Copilot or other `*instructions*` files
- Existing project-root `AGENTS.md` (if any). In the nested layout that is `sr/AGENTS.md`, not a file at the git root.

Note conflicts between existing rules and specy-road (prefer **tracked docs** over chat; **roadmap graph** in `roadmap/*.json` + manifest; **registry** separate from graph).

## Phase 2 — Primary deliverable: `AGENTS.md`

Merge the project-root **`AGENTS.md`** that `specy-road init project` wrote. In the embedded layout that file is at the git root. In the nested layout it is under the project root (`sr/AGENTS.md` when that root is `sr/`). This step does not start a second file at the git root. Its specy-road part is a short **managed block** — the section between the `<!-- >>> specy-road managed block — do not edit inside <<< -->` and `<!-- >>> end specy-road managed block <<< -->` markers that `specy-road init project` writes, `specy-road upgrade` rewrites, and `specy-road validate` warns about when it is missing or stale (Phase 3). It points at `.specyrd/AGENTS.md`, which carries the **load order** (`roadmap-context.md`, constitution, constraints, supply-chain policy, the merged roadmap, planning sheets, `shared/`) and the focused-brief command, and, unless `.specyrd/manifest.json` sets `"agents_block": "minimal"`, it keeps the seven rules a Codex session must see even if it never opens that file. Do **not** restate the load order or the rules outside them: two load orders drift apart, and agents follow whichever they read first. If the existing file has its own load-order section, replace it with one line pointing at `.specyrd/AGENTS.md`, and keep only project-specific reading (the team's own docs) outside it.

Use the real repo's node IDs in any example you add.

## Phase 3 — Merge the shipped managed block and rules file, then project-specific rules

- **Merge the managed block verbatim.** The coordination rules every agent needs are the file `.specyrd/AGENTS.md` (source: `specy_road/templates/specyrd/agents-rules.md` in the installed package), which specy-road owns, plus the managed `## specy-road` stub in the project-root `AGENTS.md` that points at it (source: `agents-md-block.md`). `specy-road init project` writes both and `specy-road upgrade` rewrites them. Run one of those commands rather than retyping the rules; if you must paste by hand, paste the stub unchanged with its markers so `upgrade` can update it, and never edit `.specyrd/AGENTS.md`. Do not paraphrase, trim or reorder either: project rules may add to them, never relax them.
- **What `.specyrd/AGENTS.md` already covers** (so you do not duplicate it): the load order, `specy-road digest` and `specy-road brief` (each dependency's `## Intent` is inlined); `specy-road search --scope archived` and `specy-road history` and why not to grep `planning/` or `work/`; `specy-road do-next-available-task` (`status: Blocked` first, outline order, `execution_milestone` advisory, phase/milestone dependencies satisfied by rollup), `specy-road abort-task-pickup`, `finish-this-task` under `on_complete: pr`; the review roles — `specy-road ready` for the executor's READY hand-off, `specy-road review packet`, `specy-road review record`, `review status` for grouped operator handoffs, `finish-this-task --delegated-mark-for-closure --recorded-batch FULL_OID` for published leaf decisions; `specy-road session start` and `session list`, with `SPECY_ROAD_AGENT_ID=<id>` set on every shell call; `specy-road grind-session` (hook env `SPECY_ROAD_NODE_ID`, `SPECY_ROAD_BRANCH`, `SPECY_ROAD_BRIEF`, `SPECY_ROAD_PROMPT`, `SPECY_ROAD_REPO_ROOT`); `specy-road worker delegate`, `sync`, `handoff` and `reclaim`; and exit `3` / `6` with `specy-road why-blocked` and `specy-road list-gates`.
- **Do not restate the rules file.** `.specyrd/AGENTS.md` already holds `**Shared checkouts and other agents.**`, `**Git in a shared tree:**` and `## Lean changes and tests`. Link that file. Do not paste those sections: a second wording drifts, and Phase 2 already forbids restating them.
- **Preserve** project-specific instructions that do not contradict the rules.
- **Add** only what is specific to this project: the team's stack, build and test commands, which `on_complete` mode (`pr` or `merge`) this repo uses, and whether the layout is embedded or nested. Specy-road instructions (roadmap, registry, review, git workflow) go in `.specyrd/AGENTS.team.md`, which `init project` creates and `upgrade` never rewrites; anything else outside the managed block in `AGENTS.md`; personal notes in `.specyrd/AGENTS.local.md` (gitignored).

### specy-road consumer invariants (merge into the project-root `AGENTS.md` and/or optional Grok Build rule)

Copy or adapt the following into the project-root **`AGENTS.md`** (and optionally into `.cursor/rules/`—see Phase 4b):

- **Consumer boundary:** Do not patch **`specy-road/`** in this repo to fix toolkit bugs. Instead produce an **upstream handoff**: repro steps, installed `specy-road` version (`pip show specy-road` or equivalent), relevant logs, suspected upstream area, and proposed upstream change or issue text.
- **Integration fixes** belong in **this** repository only: wrapper scripts, environment variables, and corrections under **`roadmap/`**, **`planning/`**, and **`roadmap/registry.yaml`** per `docs/git-workflow.md`.
- **Task pickup, grinding and review roles** are `.specyrd/AGENTS.md`'s (Phase 3); do not restate them here, and never hand-edit `roadmap/registry.yaml`: claim a named leaf with `specy-road do-next-available-task --under <NODE_ID>`, whose registration commit carries the `Review-policy:` trailer.

Do **not** invent a parallel roadmap format (e.g. YAML merge file) in agent rules—the graph is JSON chunks + manifest.

## Phase 4 — `CLAUDE.md` (if present)

If `CLAUDE.md` exists, **merge** specy-road guidance:

- Let `specy-road upgrade` (or `upgrade --only stubs`) write its managed stub into the existing file, whichever stub packs are installed (`specyrd init --ai claude-code` does the same and is the only command that creates a missing `CLAUDE.md`): the shipped stub's imports, `@.specyrd/AGENTS.md` and `@.specyrd/AGENTS.team.md` when the project root is the git root, and `@sr/.specyrd/AGENTS.md` and `@sr/.specyrd/AGENTS.team.md` when the prefix is `sr/`, which Claude Code loads with the file. Claude Code does not read `AGENTS.md` while a `CLAUDE.md` exists, so add an import of the project-root `AGENTS.md` outside the markers (`@AGENTS.md` when that root is the git root, `@sr/AGENTS.md` when it is `sr/`) if the team's own rules should reach it.
- Roadmap model: merged graph = `manifest.json` + chunks; `git-workflow.yaml` = CLI/PM git defaults; `registry.yaml` = claims overlay, not a graph chunk.
- Commands: `specy-road validate`, `specy-road export --check`, `specy-road digest --check`, `specy-road file-limits`, `specy-road brief <NODE_ID> -o work/brief-...`.
- Finding things: `specy-road search "<query>"` (ranked over planning sheets, contracts, nodes, summaries and archived work) and `specy-road history <NODE_ID>` (how a node got here, from git). Both are read-only.
- Reading current state: `roadmap-context.md`, written by `specy-road digest`. Generated **and committed**, like `roadmap.md`.
- The imported `.specyrd/AGENTS.md` is the canonical load order; do not restate it.

**Required mini-section — the heading `## specy-road (consumer)`:** Add a short section (merge, don’t replace the rest of the file) so agents don’t confuse this app repo with a nested toolkit tree. Skip it when this repository is the specy-road toolkit. Use the package stub as a starting point (`specy_road/templates/adoption/specy-road-consumer-claude-snippet.md`) or this template:

```markdown
## specy-road (consumer)

**Relationship:** This repository is the application. An optional root-level `specy-road/` directory is often a local clone of the upstream toolkit for reference—not the place to patch CLI, GUI, or validator behavior.

**Troubleshooting:** Separate **integration** issues (this repo’s `roadmap/`, `planning/`, env vars, wrappers) from suspected **toolkit** bugs. For toolkit bugs, produce an **upstream handoff** (repro, package version, logs)—do not edit `specy-road/**` here to “fix” the kit.

**Pointers:** CLI load order and invariants → `.specyrd/AGENTS.md` (the `AGENTS.md` stub points there). GUI, repo root, and `SPECY_ROAD_REPO_ROOT` → toolkit `docs/pm-workflow.md` and package `README.md`, or optional project-specific notes (e.g. `docs/commands.md` if your team adds that file).
```

Do **not** delete existing sections (team stack, build commands, etc.) unless the user asked for a full replacement.

## Phase 4b — Optional: Grok Build rule for consumer boundary

If the project uses Grok Build, optionally add one **always-on** rule file, for example **`.cursor/rules/004-specy-road-consumer.mdc`**, so the boundary stays visible outside `AGENTS.md`. Copy or adapt from **`specy_road/templates/adoption/004-specy-road-consumer.mdc`** (install path under `site-packages/specy_road/templates/adoption/`). Content should reinforce: **`specy-road/` read-only** for toolkit fixes; **assessment/handoff** for suspected upstream bugs; optional **`.cursorignore`** on `specy-road/` when a local clone exists (see Phase 5).

## Phase 5 — Optional: `specyrd` slash-command stubs and indexing

### `specyrd` stubs

Mention that the repo can run (from `[REPO_ROOT]`):

```bash
specyrd init --here --ai cursor
# or
specyrd init --here --ai claude-code
```

These install **stub** markdown commands that delegate to **`specy-road`** CLI—they do not redefine validation logic. See **`docs/contributor-guide.md`** (IDE stubs section) or the project `README` for `specyrd` options (`--dry-run`, `--force`, `--role`, generic `--ai-commands-dir`).

Two opt-in `specyrd init` flags add guards rather than stubs: **`--install-orchestration-hooks`** merges the orchestration guard hooks into the harness config (`--ai claude-code`, `codex` or `cursor`), and **`--install-pre-push-hook`** installs `.git/hooks/pre-push`, which refuses pushes from `work/.worktrees/` worker checkouts (see the toolkit's `docs/orchestration-workers.md`). Mention them; do not install either unless the team asks.

If skills already exist under `.agents/skills/` (or pre-0.3.0 stubs under `.cursor/commands/` or `.claude/commands/`), do not duplicate them; point at them and let `specy-road upgrade --prune` migrate old stubs to skills and delete the old ones.

### Optional indexing (`.cursorignore`)

If a **`specy-road/`** clone exists at the repo root, consider adding **`specy-road/`** to **`.cursorignore`**: less automatic indexing of toolkit sources in the IDE context; **explicitly opened files** still work.

## Phase 6 — Verification

- There is no validator for `AGENTS.md`; do a consistency pass against `constitution/`, `constraints/README.md`, and `roadmap/` if present.
- If `roadmap/manifest.json` exists, run:

```bash
specy-road validate
specy-road export --check
specy-road digest --check
```

- When validation or export fails, **first distinguish**:
  - **Bad consumer data** — fix under `roadmap/` (manifest, JSON chunks), `roadmap/registry.yaml`, `planning/`, and related project docs; or
  - **Suspected toolkit behavior** — installed `specy-road` package or a **nested `specy-road/` clone** is the wrong place to “fix” product behavior for the upstream kit. **Stop** and document an **upstream handoff** instead of editing `specy-road/**` or vendored toolkit files.
- Then fix any issues caused by **conflicting instructions** in the files you were asked to edit (consumer repo only).
