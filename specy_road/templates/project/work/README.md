# Work (ephemeral)

Session notes and generated briefs can live here. The roadmap graph and `shared/` contracts are the source of truth.

Briefs, prompts, reviews and worker state stay local. The managed block keeps the
README, `.gitkeep` and top-level `*.template.md` files visible to Git. Fresh projects
explicitly select `implementation_summary: local`. Omitted or explicit `commit`
also keeps active summaries and the whole `work/done/` archive visible. After
changing the preference, run `specy-road upgrade --only stubs` in this checkout.

```bash
specy-road brief M1.1 -o work/brief-M1.1.md
```

When `roadmap/git-workflow.yaml` sets `require_implementation_review_before_finish: true`, the implementer (or agent) writes **`work/implementation-summary-<NODE_ID>.md`** before review. It is local by default (`implementation_summary: local`): the review packet reads it from the leaf's worktree, and a reviewer in another clone does not see the summary. Copy `implementation-summary.template.md` as a starting point. Review hand-offs live under **`work/reviews/<NODE_ID>/`** (gitignored): the executor's `READY-<agent>.md` (`specy-road ready <NODE_ID> --model <id> --run '<cmd>'`, which records each verifier's exit and output tail; or copy `handoff-ready.template.md`, which can also carry `blocked_on`), the `PACKET.md` reviewers read (`specy-road review packet`), and one `REVIEW-<model>.md` per reviewer (`specy-road review record`, from `review-record.template.md`). The coordinator checks `specy-road review status <NODE_ID>`. For an earned gate, the coordinator or a person runs `specy-road finish-this-task --delegated-mark-for-closure` in the claimed checkout. The leaf’s executor does not. For an outstanding decision, a person can run `specy-road approve-implementation` there. Ordinary `specy-road finish-this-task` lands the marked leaf. See https://github.com/shanevigil/specy-road/blob/main/docs/orchestration.md.

By default, **`finish-this-task`** removes **`work/brief-<NODE_ID>.md`**, **`work/prompt-<NODE_ID>.md`**, and **`work/implementation-summary-<NODE_ID>.md`** after validate/export/digest. A tracked summary moves to `work/done/` in the bookkeeping commit when Git allows its destination. Durable design stays in **`planning/`** and cited **`shared/`** contracts. Use **`--no-cleanup-work`** or **`cleanup_work_artifacts_on_finish: false`** in `roadmap/git-workflow.yaml` to keep those three.

Two files do not follow that switch. **`work/.on-complete-<NODE_ID>.yaml`** is internal handoff state rather than a document, so it always goes. **`work/pr-body-<NODE_ID>.md`** always stays: it is the snapshot the printed `gh pr create --body-file` command reads, and nothing tells `finish-this-task` when the PR was opened. Both are gitignored, and `specy-road file-limits` skips every file in this list.

**Brainstorm sessions** live here too: `work/brainstorm-<slug>.yaml` holds the ideas, frame, clusters, evidence and decisions; the prompts beside it, one per pass (`…-r1-prompt.md`, `…-r2-prompt.md`, `…-r1-sN-prompt.md`, `…-recommend-prompt.md`, `…-evidence-prompt.md`), are regenerated. Both are gitignored; re-include `work/brainstorm-*.yaml` after the block to keep sessions in git.

**Agent coordination state** (all gitignored, always in the main worktree): `work/.sessions/<agent>.yaml` presence records (`specy-road session`), `work/.workers/` worker records, event logs and the ops outbox (`specy-road worker`), and `work/.worktrees/` for leaves a worker runs in a linked worktree.

**Worker logs in git** are opt-in: with `track_worker_logs: "events"` in `roadmap/git-workflow.yaml`, each worker's event log is also copied, at the end of each turn, to **`work/worker-logs/<NODE_ID>/<worker id>.events.jsonl`** in the worker's checkout (`"full"` adds the raw `<worker id>.log`), and `finish-this-task` commits that directory with the leaf. Under the default `"off"`, logs live only in `work/.workers/`. If you opt in, re-include it with a `!work/worker-logs/` line after the managed block.

