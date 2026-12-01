# Roadmap brainstorming

## Agent quickstart

**Use this doc when:** running `specy-road brainstorm` as the agent, or deciding which pass a session is in.
**Not for:** the browser panel and its search providers — [`pm-gui.md`](pm-gui.md#brainstorm-panel).

**Must know without reading on:**
- Run `specy-road brainstorm start` before reading anything else — the digest and the roadmap anchor round 1 — then open the prompt it writes. Every command prints the next step.
- Keep the passes apart: diverge (`start`, `next-round`) generates with no ranking, and no research or roadmap inventory in round 1; converge (`recommend`) judges and adds no ideas.
- Record ideas as you go with `specy-road brainstorm add-idea --title … --origin harness/model/lens/round`; only `--title` is required.
- `specy-road brainstorm add-evidence` requires a verbatim `--quote` from the page (or, with `--path FILE[:LINE]`, from a file in this repository); a URL alone is not evidence. A search that found nothing is recorded with `--query … --no-result`. `brainstorm verify` is the CLI's only network call and asks before fetching; repo sources it checks locally.
- The human decides: `accept`, `reject --reason`, `park --reason [--revisit-when]`, `decide --decision`, `frame --confirm` and `promote` are theirs; `revise --recommendation` advises and leaves triage alone.
- Until `promote`, the agent writes only the session file, and only through `frame`, `add-idea`, `add-evidence` and `revise`: no code, `planning/`, `roadmap/`, `registry.yaml`, `shared/` or other `work/` edits — see "What the agent may write".
- The session file `work/brainstorm-<slug>.yaml` and the prompt files beside it are ignored by the scaffold's managed `.gitignore`. `start` warns of that on the integration branch.

**Read further for:**
- the session file and the flow diagram → "Where the work lives"
- frame questions, allocation, rounds and panel shards → "1. Diverge"
- clusters, overlaps, critics and verdicts → "2. Converge"
- sources, quotes and `verify` states → "3. Evidence"
- list, accept, reject, park → "4. Triage"
- what promotion writes → "5. Promote"
- `--slug` with several sessions → "Several sessions at once"

**Related:** [`pm-gui.md`](pm-gui.md#brainstorm-panel), [`pm-workflow.md`](pm-workflow.md), [`roadmap-authoring.md`](roadmap-authoring.md), [`orchestration.md`](orchestration.md).

For **product managers** and **developers** who want to widen the option space before committing to a roadmap, with an agent doing the generating and the research.

The command is `specy-road brainstorm`. It runs in four passes, and keeping them apart is the whole design: an agent asked to generate *and* filter in one pass filters first, and hands back five safe ideas instead of forty.

| Pass | Command | What the agent is asked for |
|------|---------|------------------------------|
| Diverge | `brainstorm start`, `brainstorm next-round` | Volume. A frame, an allocation grid, then rounds that add only what lies outside the pool so far. Ranking is forbidden. |
| Converge | `brainstorm recommend` | Judgement. Clustering, overlap with existing nodes, three independent critics, a verdict per idea that cites something. New ideas are forbidden. |
| Evidence | `brainstorm evidence` | Sources for the shortlist `recommend` produced: a verbatim quote, URL, date and tool per claim, with at least one disconfirming search. |
| Triage, promote | `accept` / `reject` / `park`, `promote` | Nothing. These are the human's. |

The design rests on what the research found about today's models: model-generated idea pools are **homogeneous** — one long pass mostly buys duplicates after the first few dozen — and the cheap mechanics that measurably widen them are regeneration against the visible pool, planned allocation across directions, personas and constraints, and concept cards in prose before any form. Named methods (SCAMPER, TRIZ) add little on their own, so the lenses stay as coverage scaffolding. Agent citations are right 40–80% of the time, so a URL is not evidence until a quote on the page backs it.

### What the agent may write

Until the PM runs `promote`, a brainstorm changes **only the session file**, and only through `brainstorm frame`, `add-idea`, `add-evidence` and `revise`. The agent must not edit code, tests or configuration (not even to try an idea), nor `planning/`, `roadmap/`, `roadmap/registry.yaml`, `shared/` or `constitution/`, nor anything else under `work/`. Proposals are not nodes, sheets or claims until promotion. Every diverge prompt carries this allow-list, and [`suggested_prompts/brainstorm-roadmap.md`](../suggested_prompts/brainstorm-roadmap.md) repeats it.

### CLI and PM GUI do the thinking differently

The CLI never calls a model or a search API. It assembles repo context, writes
a prompt, and hands it to **the agent already driving your IDE** — which does
the generating with its own tools: web search, sub-agents, and any
brainstorming or ideation slash commands and skills the IDE offers. The one
network call the CLI can make is `brainstorm verify`, and it asks first.

The **PM GUI** panel runs the same prompt text against its own **configured
LLM** and **configured search provider** (see
[pm-gui.md](pm-gui.md#brainstorm-panel)), because a browser panel has no
IDE agent to lean on. Same session file, same triage, same promotion.

---

## Where the work lives

One file per session: **`work/brainstorm-<slug>.yaml`** (format version 2;
version-1 files still read). It holds the topic, the anchor node, the agreed
frame, the allocation grid, the current round, the lens profile, and every
idea with its provenance, sources, cluster, critics and triage decision.

The scaffold's managed `.gitignore` ignores it. The ideas that were rejected —
and why — are as much a record of the reasoning as the ones that became
roadmap nodes, and a session six months later should be able to see that
something was already considered. Fields that are empty are left out of the
file so it stays readable.

The prompt files next to it are one per pass — `work/brainstorm-<slug>-r1-prompt.md`,
`…-r2-prompt.md` and so on per diverge round, `…-r1-sN-prompt.md` per panel
shard, `…-recommend-prompt.md`, `…-evidence-prompt.md`, `…-authoring-prompt.md`
(after promote) — so a later pass never overwrites an earlier one and every prompt an agent ran stays available for
audit. They are regenerated from the session plus the current graph, so they
are gitignored.

Run `start` **before** reading `roadmap-context.md`, the roadmap or
`planning/`: the agent rules in `.specyrd/AGENTS.md` say so too, because whatever the
agent reads before round 1 anchors it. On the integration branch `start`
warns that the session file is ignored by the scaffold's managed `.gitignore`.
Each command ends with the next one in the order round →
`recommend` → `evidence`/`verify` → triage → `promote`.

```mermaid
flowchart LR
    start["brainstorm start"] --> p1["round-1 prompt (+ shards)"]
    p1 --> agent["Agent: frame, allocate, generate"]
    agent --> add["brainstorm add-idea --origin"]
    add --> session[("work/brainstorm-SLUG.yaml")]
    session --> nr["brainstorm next-round"] --> agent
    session --> rec["brainstorm recommend"] --> crit["Agent: cluster, overlap, critics, verdicts"]
    crit --> ev["brainstorm evidence"] --> src["Agent: quote-anchored sources"]
    src --> ver["brainstorm verify (asks first)"]
    ver --> triage["PM: accept / reject --reason / park"]
    triage --> promote["brainstorm promote"] --> graph["roadmap/ nodes + planning sheets"]
```

## 1. Diverge

```bash
specy-road brainstorm start --topic "How do we expand payments?" --under M3 --count 30
```

`--under` is the node accepted ideas will hang off; omit it to land at the
roadmap root. `--count` is the floor per round. `--rounds` (default 2) is
how many diverge rounds you plan — recorded on the session, and `next-round`
says when you pass it; `--profile technical` swaps the lens set
for developer roadmaps (failure modes, operability, migration paths, debt,
dependency risk, platform leverage, security), and `--profile personal` for
a tool with one author (friction log, future self, delete before adding, one
evening, analogous tools), with personas and directions to match; `--panel N`
also writes N independent shard prompts (below).

This writes the **round-1 prompt** and prints its path. Hand that file to your
coding agent. It instructs the agent to:

- **Frame the question first, without a questionnaire.** The prompt lists
  the canonical frame keys: `outcome`, `served`, `not-the-question` and
  `assumed-vs-known` (required), and `metric`, `tried`, `fixed-or-choice`,
  `do-nothing`, `deadline` and `budget`. The agent proposes an answer to
  each from what the PM already said, marks the ones their words cover
  `assumed`, shows the whole proposed frame in one message, and asks only
  about a required key it could not propose. It then **neutralises the
  frame**: every assertion the PM made becomes a question, because
  questions draw far less agreement-seeking from a model than statements do.
  The frame is recorded, unconfirmed answers prefixed `assumed:`:

  ```bash
  specy-road brainstorm frame --answer "outcome=fewer failed payments" --answer "served=assumed: SMBs"
  ```

  The frame can change with history: `frame --amend served --answer "SMBs and marketplaces"` (or a
  different `--answer KEY=TEXT` for a recorded key) keeps the previous answer in the session's
  `frame_history` with when it was replaced. `frame --provisional` marks the frame as working
  assumptions and `frame --confirm` as confirmed by the PM; every later prompt that shows the frame
  (later rounds, shards, the authoring prompt) carries a `Frame state:` line.

- **Plan the search before generating.** An allocation grid of lenses ×
  directions (user segments, technical layers, business model, risk, a
  competing team's PM), each cell with a quota and a **diversity operator**:
  ordinary personas, random constraints, analogical transfer, low-typicality
  sampling, unoccupied regions. Recorded with `brainstorm frame --allocation`.
  Once the frame records `served`, later prompts (shards, a re-run `start`)
  draw the personas and the user-segments direction from it; until then the
  profile's examples stand in as placeholders.
- **Generate without filtering.** Concept cards in prose first, a cell at a
  time; then make each idea bolder and more different; then record. Weak and
  obvious ideas are explicitly wanted; no ranking, clustering, sequencing,
  estimating, or merging.
- **Not research and not read the roadmap in round 1.** Both anchor the
  model — early search results to competitors, the node inventory to the
  existing solution space. Research opens in round 2; overlap is checked at
  converge, where it is needed.
- **Stay inside the constitution.** The prompt points at `vision.md` and
  `constitution/` as before.

The agent records each idea as it goes:

```bash
specy-road brainstorm add-idea --title "Stored payment vault" \
  --rationale "Cuts PCI scope" --kind feature --effort M \
  --origin claude-code/claude-opus-5-5/SCAMPER/1 \
  --hypothesis "If we do this, PCI audit cost drops because card data leaves our scope" \
  --assumption "SMBs still pay by card"
```

`--kind` is one of `feature`, `capability`, `risk`, `research`, `experiment`, `refactor`, `platform`, `policy`. `--origin` is `harness/model/lens/round[/shard]`, so acceptance can later be read per lens and per model. Only `--title` is required.

Many ideas at once: `add-idea --from-file ideas.yaml` takes a YAML list (or a mapping with an `ideas:` list) whose keys are the flag names without dashes (`title`, `kind`, `origin`, `from-gap`, …; repeatable flags such as `evidence` and `assumption` take a list), or JSONL, one object per line, with `--from-file -` reading stdin. Every record is checked before the session is written once: one bad record (an unknown key, a bad `kind`) writes nothing and names the record. `revise --from-file verdicts.yaml` does the same for verdicts (a list or a `verdicts:` mapping; `id` names the idea).

### Rounds

```bash
specy-road brainstorm next-round --count 15
```

Writes the **round-k prompt** (`…-r<k>-prompt.md`): the titles of everything captured so far, and an instruction to add only ideas that are not in, and not near, that pool — with the mechanics that measurably widen a pool (estimate how likely a typical PM would be to propose each candidate and keep only the unlikely ones; name the untouched regions and fill them). Web research is now allowed as a source of ideas, URLs recorded with `--evidence`; add a `--quote` from the page and it becomes a source `verify` checks (`--quote` N backs `--evidence` N; a URL without one stays a plain link). Two rounds of twenty beat one of forty.

### Panel (independent shards)

```bash
specy-road brainstorm start --topic "…" --count 30 --panel 3
```

Also writes `work/brainstorm-<slug>-r1-s1-prompt.md` … `-r1-s3-prompt.md`: one
cell each, and the rule that the worker must **not** read the other shards,
the session file, or the roadmap before it finishes — workers that see each
other converge. A shard's cell comes from the recorded allocation: the
coordinator labels one line per shard, `s1: Inversion x user segments, Random
constraints, 6`, and shard N gets the `sN:` line. A shard the allocation does
not label gets a distinct operator and direction by its number. A shard plans
inside its own cell and does not record an allocation: the session keeps one
grid, the coordinator's, and `frame --allocation` replaces it. Every `frame`
call rewrites the shard prompts, so they carry the frame and cells as last
recorded. Run them as
sub-agents of your session or on other harnesses from the roster (the best
measured gains come from different *model families*); each records with
`--origin …/1/sN` into the same session file, and converge clusters the
merge. specy-road does not launch them itself. Hand each worker its prompt inline, or name the
`work/brainstorm-*` file and say to open it first: an agent that follows AGENTS.md's read-first
rule otherwise reads `roadmap-context.md` before it sees the prompt (Cursor did, 4 of 4).

## 2. Converge

```bash
specy-road brainstorm recommend
```

Switches the session to `roadmap` mode and writes the convergent prompt
(`…-recommend-prompt.md`) over the ideas already captured, with the roadmap
inlined for the overlap check: the phases plus the (up to 40) nodes the search
index ranks closest to the idea titles, so it stays readable on a large roadmap;
without the index (no SQLite FTS5, or no writable cache) every node, up to 150. The agent is asked to cluster near-duplicates (singletons are
clusters of one; outliers are never hidden), flag overlaps with existing
nodes by id **and relation** (same problem/same solution, same
problem/different solution, prerequisite, superseded, adjacent), assess
each idea against the constitution, play three **independent critics**
(value, feasibility, evidence and constitution) without reconciling them,
and record a verdict whose rationale cites a clause, a source, or an overlap:

```bash
specy-road brainstorm revise B1 --cluster C2 --overlap M3.1:adjacent \
  --critic "feasibility: needs the billing migration first" \
  --recommendation strong --why "Principle 3; source on B1"
```

Verdicts are `strong`, `consider`, or `park`. Passing only `--recommendation`
leaves the idea's triage status alone — the agent advises, you decide.

Clusters, duplicates and gaps have their own commands:

```bash
specy-road brainstorm cluster C2 --name "Stored cards" --best B4 --critic "value: SMBs only"
specy-road brainstorm merge B7 --into B4            # status merged; B4 records merged_from: [B7]
specy-road brainstorm add-idea --title "…" --from-gap
```

`cluster` records the cluster as an object (`--best` must already carry that cluster id; `''` clears a name or best), which `list --by cluster` shows in each header, its critics with `--show-verdicts`. `merge` folds a duplicate into one or more ideas instead of rejecting it: the duplicate is `merged` with `merged_into`, each target lists it in `merged_from`, it cannot be re-triaged, and `promote` and `recommend --check` skip it. `--from-gap` records an idea the converge pass found missing (`raised_in: converge`, `[gap]` in `list`); `recommend` lists each one still without a verdict.

When the agent hands back, check that the pass covered every idea:

```bash
specy-road brainstorm recommend --check
```

It writes nothing; it lists each idea still without a cluster or a
recommendation and exits 1, or exits 0 and prints the next step.

## 3. Evidence

```bash
specy-road brainstorm evidence            # the ideas recommended strong
specy-road brainstorm evidence B4 B9      # or named ideas, e.g. a consider worth checking
```

More than 15 ideas in one pass warns: the sources get thinner and the disconfirming searches are the first thing dropped, so name the ids and run it in batches. Writes `work/brainstorm-<slug>-evidence-prompt.md`: for each idea, one to three sources and at least one search that could disconfirm it, using the strongest research capability the session exposes (and never claiming a named research product that is not a tool). Each source needs a **verbatim quote**, the claim it bears on, a stance, the retrieval tool and date:

```bash
specy-road brainstorm add-evidence B4 --url "https://…" \
  --quote "exact text from the page" --supports "SMBs ask for pay-by-link" \
  --stance for --tool "claude WebFetch" --source-type customer-report
```

In a brownfield repo the code is evidence too. `--path FILE[:LINE]` (source type `repo`; the path is relative to the git root, so in a nested layout such as a project under `sr/` it can cite code outside the project) records the commit `HEAD` is on, so the citation stays checkable after the code moves on; a file that commit does not hold (new or untracked) is refused until it is committed, and a directory is refused outright:

```bash
specy-road brainstorm add-evidence B4 --source-type repo --path src/pay.py:42 \
  --quote "links expire after 24 hours" --supports "links are short-lived"
```

A disconfirming search that found nothing is a result worth keeping: record the query, with no URL and no quote. `verify` has nothing to check on it and leaves it alone:

```bash
specy-road brainstorm add-evidence B4 --query "pay-by-link chargeback complaints" \
  --no-result --stance against --tool "claude WebSearch"
```

Each source is one of `--url`, `--path` or `--query … --no-result`. In the session file a repo source's `url` reads `repo:<path>@<short commit>` and a search with no hit `no-result:<query>`, so the listings and the promoted sheet's `## References` name them.

Then check them:

```bash
specy-road brainstorm verify
```

`verify` lists the URLs and **asks before fetching** (`--yes` for scripts; without a terminal and without `--yes` it fetches nothing). It fetches public `https` pages only, with a timeout and a size cap (a larger page is `blocked`, not read in part), and records `matched` (quote found on the page, compared ignoring case, whitespace, tags, and quote, dash, space, soft-hyphen and zero-width variants; a citation marker such as `[43]` on the page is ignored where the quote leaves it out, and a bracket the quote keeps must be on the page as written, so `[44]` does not match `[43]`), `not-found` (page read, quote absent — or no quote was given; `add-evidence` requires one), or `blocked` (paywall, robots, transport error, or a host that answers verify with 404 at its root — never "fabricated"). Sources it did not fetch stay `unverified`. Session files written before the rename say `retrieved`; they read as `matched` and are saved that way. This is the only network call the CLI makes. Repo sources are not fetched and need no answer: `verify` reads the cited file at the recorded commit with `git show` and records `matched` when the quote (whitespace collapsed only: the fetched-page comparison above does not apply) appears on a span covering the cited line — anywhere in the file when no line was given — `not-found` when it does not or that commit holds no file at the path (a directory is not one), and `blocked` when the commit itself is no longer in the repository or the file there cannot be read as UTF-8 text. Declining the fetch still checks them. Other brainstorm commands (CLI or GUI) are not blocked while it asks or fetches; it records its results into the session as it then stands, so ideas added meanwhile are kept.

## 4. Triage

```bash
specy-road brainstorm list --by cluster       # cluster-first; verdicts and critics hidden
specy-road brainstorm list --summary          # per-status and per-recommendation counts
specy-road brainstorm list --show-verdicts    # or --json, --status accepted
specy-road brainstorm accept B1 B4 B9
specy-road brainstorm accept B3 --reason "fits the anchor"
specy-road brainstorm reject B2 --reason "duplicates M3.1"
specy-road brainstorm park B7 --reason "after billing" --revisit-when "billing ships"
specy-road brainstorm decide B5 --decision "We never store card numbers"   # settled, not a node
specy-road brainstorm realize B1 --node M3.6   # node you added outside promote
```

`accept`, `reject`, and `park` resolve every idea before changing anything or
printing `[ok]` — a missing or already-promoted id in a batch prints nothing
and leaves the session untouched. The agent's
judgement — verdicts, their reasoning and the critics'
objections — is hidden by default so it does not steer you; clusters and
source counts show first, and `--show-verdicts` adds the rest. `reject` and
`park` require `--reason`; `accept` may take an optional `--reason`. Both
decision reasons and `--revisit-when` on `park` are recorded on the idea.
`revise --why` sets `verdict_why`; `--append-why` adds to it. `revise --codename`
sets the branch slug `promote` will use instead of deriving one from the title.
Editing an idea's
content marks it `revised`. Once an idea has been promoted it can no longer be
re-triaged: it is a roadmap node, and the node is what you edit. `realize`
links an idea to a node you created by hand (`promoted_node_key`) after
checking that node exists in the merged graph.
`decide` records what a brainstorm settled (a policy, a rule, a choice between
options) as status `decided` with the decision text, instead of parking or
rejecting it; `promote` writes it into the anchor's sheet rather than a node.

## 5. Promote

```bash
specy-road brainstorm promote --dry-run
specy-road brainstorm promote
```

Every accepted, not-yet-promoted idea becomes a node through the same path as `specy-road add-node`: display id under the anchor, stable `node_key`, planning sheet scaffolded, chunk and manifest written in one transaction. A batch defers `validate` until every node in that promote call is on disk, so pin/schema warnings and other validate notices print once, not per node.

Promoted nodes get a `goal` from the idea's `--hypothesis` when present, `sibling_order` in accept order (every `accept`, including without `--reason`, records a sequence; later promote calls append after existing siblings), and a `codename` from the first four title words unless `revise --codename` set one. After a successful promote, stderr lists any new node ids still missing `acceptance` or `touch_zones`.

Before it writes (and on `--dry-run`), `promote` warns for each idea it is
about to promote on a `strong` verdict that no `matched` source backs — its
sources are unverified, not found or blocked, or it has none — and names
`verify` or `evidence` as the fix. It warns; the call is yours.

The new sheet's `## Intent` is seeded from the idea's rationale; its `## Approach` holds the critics' objections and the verdict reasoning (`revise --critic`, `--why`) as constraints, above a placeholder line; its `## References` gains the overlaps with existing nodes (id and relation), the sources (with quote and verification state), the hypothesis and assumptions, and the cluster's rejected or parked siblings as "alternatives considered" with their reasons. When the session has a recorded frame, the anchor's sheet gains a `## Brainstorm frame` section with it (a later promote replaces it). The seed is a starting point, not a spec: write `## Approach` (constraints, steps, how to verify) before pickup, not at it — pickup skips the leaf while the placeholder is there, and `specy-road planning approach <ID>` prints the prompt that writes it.

Each `decided` idea becomes a bullet under the anchor sheet's `## Decided policies` (title, decision text, session slug and idea id), not a node; a later promote rewrites that session's bullets and leaves other sessions' alone, `--dry-run` only names the sheet, and with no anchor sheet (the roadmap root) stderr names the ideas left unwritten.

A successful promote also writes `work/brainstorm-<slug>-authoring-prompt.md` (gitignored) and prints its path: hand it to your agent to draft each promoted node's Intent, Approach steps, tasks, acceptance, touch zones and references from the session and the repo, for you to approve. It covers that promote call's nodes that an idea seeded (not a plan node without ideas); `--dry-run` writes none.

Placement and selection (combine with `--dry-run` to preview):

- `revise B4 --target-parent M3` lands B4 under M3; ideas without a target parent use `--under`, else the session anchor (`--target-parent ''` clears it).
- `--by-cluster` writes one node per cluster lead (strongest verdict, then earliest accept); the cluster's other accepted ideas are linked to that node and listed on its sheet as alternatives.
- `--min-recommendation strong|consider|park` skips weaker verdicts (no verdict is weakest); skipped ideas stay accepted and stderr names them.
- `--plan plan.yaml` creates a tree instead: a `nodes:` list whose entries take `title` and optionally `ref`, `parent` (a node id or an earlier entry's `ref`; default the anchor), `type`, `acceptance`, `dependencies` (node ids or entries' `ref`s, stored as `node_key`s) and `ideas` (accepted idea ids: the first seeds the sheet, all are linked). Unlisted ideas stay pending; it runs with none pending and does not combine with the two filters above.

Options: `--under NODE_ID` overrides the anchor; `--type` is `milestone` by
default (`vision`, `phase`, `task` also work; `gate` is refused — a gate is a
human hold, not work); `--dry-run` writes nothing. Promoted nodes copy their
parent's `execution_milestone` (`Human-led`, `Agentic-led`, or `Mixed`); use
`--set execution_milestone=…` only when a leaf should differ (typically
`Human-led` under an agentic anchor). An unusable parent is rejected before anything is written. Afterwards:

```bash
specy-road export && specy-road digest
```

## Several sessions at once

`--slug` is optional when exactly one session is open, and required when more
than one is. `specy-road brainstorm sessions` lists them; a session file it
cannot read is reported with the fix and the rest are still listed (exit 1).
`start` without `--slug`, when the slug derived from the topic already names a
session, exits non-zero, changes nothing, and names
`specy-road brainstorm start --slug <slug>`. With `--slug`, re-running `start`
keeps that session's ideas, frame and round and regenerates the prompt against
the current graph.

When a session is finished, `specy-road brainstorm close [--slug SLUG]` moves
its file and its prompts to `work/brainstorm-closed/`, so it stops counting as
open and `--slug` is no longer needed for the rest. The closed file remains
the record; close refuses if that destination already exists.

## Checking it works for you

The design is evidence-based but the evidence is from other tasks and older
models; the design note lists the experiments worth running on your own
repo (regeneration rounds against one long pass, evidence verification rates,
roadmap-anchoring, a cross-family panel, cluster-first triage time). The
session file carries what they need: `origin` per idea, `cluster_id`, and
`verification` per source.

## Where to read next

- [pm-workflow.md](pm-workflow.md) — the rest of the PM day-to-day
- [roadmap-authoring.md](roadmap-authoring.md) — what promotion is writing into
- [pm-gui.md](pm-gui.md#brainstorm-panel) — the same flow in the browser
- [orchestration.md](orchestration.md) — the roster a panel can draw on
