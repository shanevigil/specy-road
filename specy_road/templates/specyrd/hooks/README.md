# Orchestration guard hooks (specy-road M8.5)

Checked-in snippets `specyrd init --install-orchestration-hooks` merges into your harness config. Each harness file gets **one** hook. The command is `specy-road orchestration guard --format …`; the role comes from `$SPECY_ROAD_ORCHESTRATION_ROLE` in the worker environment (`executor` or `reviewer`). `worker delegate` exports `executor`; `review delegate` exports `reviewer`. Do not merge executor and reviewer snippets into the same settings/hooks.json.

| Harness | File |
|---|---|
| Claude Code | `.claude/settings.json` |
| Codex | `.codex/hooks.json` |
| Grok Build (formerly Cursor) | `.cursor/hooks.json` |

**Denials** (selected by `$SPECY_ROAD_ORCHESTRATION_ROLE`)

- **Reviewer:** `git commit`, `git push`, `gh pr`
- **Executor:** `git push`, `gh pr`, harness worktree and cloud commands

Print a single-role snippet (pins `SPECY_ROAD_ORCHESTRATION_ROLE` in the command) without installing:

```bash
specy-road orchestration guard --format claude-code --print-config --config-role executor
```

**Codex trust:** project hooks load only when `.codex/` is trusted. In a fresh linked worktree, trust the layer or run hooks once with `--dangerously-bypass-hook-trust` (specy-road hook files only).

**Claude blocking:** exit **2** blocks; exit 1 does not. Hooks set `"onFailure": "block"` so timeout or crash fails closed.

### Two coordinators in one checkout

The installer above sets up the role-based `orchestration guard`. To protect
peer sessions during stash, reset and branch switches, also install the hook
printed by `specy-road session guard --format codex --print-config` (use
`claude-code` for Claude Code or `cursor` for Cursor/Grok Build).

Assign a distinct `SPECY_ROAD_AGENT_ID` **before launching each coordinator**.
For example, run one command in each launch terminal, from the same checkout:

```bash
SPECY_ROAD_AGENT_ID=coord-east codex
SPECY_ROAD_AGENT_ID=coord-west codex
```

Choose IDs unique among live coordinators (1–64 ASCII letters, digits, dots,
underscores or hyphens). Independent sandboxes can both see POSIX SID 1.
An `export` in a disposable tool shell lasts only for that shell and its
children. Ensure the harness passes the launch variable to tool shells and hooks.

In each coordinator, run `specy-road session list` in a fresh tool call.
Check that the caller is its assigned ID and the source is `SPECY_ROAD_AGENT_ID`.
To check the actual hook environment, temporarily prefix its `session guard`
command with `specy-road session list --json >/dev/null 2>>/path/to/private-log &&`
(supply a writable private log path). Trigger a shell tool call from each
coordinator and check its ID and source in the log. Remove the prefix after
verification. This preserves the hook's stdin payload and stdout response.

Run `specy-road session start --path src` in each coordinator, then
`specy-road session list` from another tool call. Both records should appear.
Each coordinator can renew its record with `specy-road session touch --path src`,
see its peer with `specy-road session check --path src`, and close its own
record with `specy-road session end`.

**Pre-push:** optional `specyrd init --install-pre-push-hook` installs `.git/hooks/pre-push` from `pre-push` in this directory.
