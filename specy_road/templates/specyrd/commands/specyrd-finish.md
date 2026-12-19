---
description: "Use when a claimed roadmap leaf is implemented, from its feature/rm-* branch, and reviewed only when require_implementation_review_before_finish is on: marks the node Complete, drops the registry row, validates, exports, digests, commits and lands the work per on_complete."
---

```bash
cd "$(git rev-parse --show-toplevel)"
specy-road finish-this-task
```

Run from the **feature branch** (`feature/rm-<codename>`) once implementation is complete.

If **`require_implementation_review_before_finish`** is **true** in `roadmap/git-workflow.yaml`, the coordinator or a person marks an earned leaf with **`specy-road finish-this-task --delegated-mark-for-closure`** (or `/specyrd-mark-reviewed`) **first** — after `work/implementation-summary-<NODE_ID>.md` exists. Agents file their verdicts, or the person can use the command shown by `review status`. If a published decision has a pending stamp, resolve the reported cause and run its checkout-qualified retry. Run finish in the registered leaf checkout after the stamp succeeds.

Workers and reviewers never run this command or either delegated switch. The leaf’s executor never marks it.

Optional: `specy-road finish-this-task --push` (and `--remote <name>`) to run `git push -u`
after the bookkeeping commit; optional **`--on-complete pr|merge|auto`** chooses how work is landed (PR/MR vs local merge to integration); a value other than `pr` that differs from the configured mode is refused unless **`--override-on-complete`** is passed, and only a person chooses that — "finish and clean up" is not that request, so do not add `--on-complete`, `--delete-branch` or the override on your own, and under `pr` do not merge or delete the branch yourself afterwards. By default, session files **`work/brief-<NODE_ID>.md`**, **`work/prompt-<NODE_ID>.md`**, and **`work/implementation-summary-<NODE_ID>.md`** are removed after validate/export/digest; use **`--no-cleanup-work`** or set **`cleanup_work_artifacts_on_finish: false`** in `roadmap/git-workflow.yaml` to keep them. **PR** (GitHub) and **MR** (GitLab) mean the same integration request; see `docs/git-workflow.md`.

This will:

1. Read the current branch name to find the codename and registry entry (registry
   `branch` must match `HEAD`).
2. Set `status` to `Complete` on the node in the roadmap **JSON** chunk file.
3. Remove the registry entry.
4. Run `specy-road validate`, `specy-road export` and `specy-road digest`.
5. Remove the per-node **`work/`** session files listed above (unless skipped), staging deletions if tracked.
6. Commit the bookkeeping changes.
7. Land work per **`on_complete`**: **`pr`** — print `git push` + `gh pr create` (or push first if `--push`); **`merge`** / **`auto`** — merge the feature branch into the integration branch and land it per **`land`** (**`push`**, the default, pushes; **`local`** fetches and pushes nothing), or exit **merge pending** with PR/MR hints (**`auto`** falls back on failure).
8. With **`--delete-branch`**, once the merge lands: delete the feature branch locally and on the remote, saying so (checks out the integration branch first, or detaches at it when another worktree holds it). A re-run after a failed landing still deletes, so pass the flag again — the error names that command. A milestone rollup finish deletes the leaf the same way once it has merged into the rollup branch, including on a re-run that lands that rollup. That re-run lands only the finish commit (commits added after it are refused), and `--no-milestone-rollup` skips it; `pr` does not refuse the flag there. The remote delete is refused if that branch's tip moved after the merged check. Refused under **`pr`** otherwise — there the branch is the only copy of the work until the PR merges.

Merge when CI is green (or after a successful local integration merge). This merge does not require PM approval.

Under **`pr`**, when the PR shows conflicts on `roadmap/registry.yaml`, `roadmap.md` or `roadmap-context.md` after another leaf's PR merged, run **`specy-road reconcile-branch`** in the leaf's worktree: it merges the integration branch, resolves those three by rule, commits and pushes; any other conflict is refused with the branch unchanged. Forge merges do not run custom git merge drivers, which is why this is a command and not a `.gitattributes` driver. See `docs/git-workflow-parallel-prs.md`.

For merged branches left from earlier (PRs merged on the forge, finishes without the flag), and everything else the loop leaves behind — squash- or rebase-merged, unclaimed and Complete-leaf `feature/rm-*` branches, local and on the remote (claimed branches and open milestone rollups are skipped), worktrees whose branch is gone or merged, registry rows with no branch or a Complete leaf, and specy-road stashes — `specy-road doctor` lists them. `doctor --prune` removes exactly what it lists after asking once per kind, except what it lists as left (a registry row with no branch whose leaf is not Complete, which it leaves for `registry-prune --remove`; a worktree with uncommitted changes); `--kind branches` (or `worktrees`, `registry`, `stashes`) narrows it. Before removing a worktree, `doctor --prune` and `worktree prune <ID> --yes` save its local review files for known roadmap nodes under the coordinating checkout's `work/reviews/<ID>/recovered/<worktree-name>/<relpath>`. Their previews list those files and the ignored files removal will delete. A failed save leaves the worktree in place. `branches prune` and `doctor --fix` are deprecated aliases. See `docs/git-workflow.md` ("Finding leftovers: `doctor`").

See `docs/dev-workflow.md` for the full task loop.

Thin stub; the `specy-road` CLI is canonical. Generated by specyrd {{SPECYRD_VERSION}}.
