# Principles

Principle numbers are stable references (code comments and plans cite them), so the two groups below keep their original numbers.

## Product invariants

What specy-road guarantees to every project that installs it.

4. **The coordination CLI never calls a model or search API** — claims, briefs, workers, the review gate and brainstorm sessions leave that to the harness. The named exceptions are the opt-in `review-node` command (advisory LLM review, your own API key), `brainstorm verify` (fetches one URL and asks first), and the GUI's configured search and LLM providers.
5. **Harness-native, no daemon** — one-shot CLI adapters, hooks and skills per harness; no daemon and no MCP server. The PM GUI is a local server the user starts, and detached workers are processes a command launches: neither is a coordination daemon nor an MCP server.
6. **Separated roles, recorded review** — only agents review. An agent cannot review its own implementation. Agent findings and verdicts establish which acceptance criteria the examined commit meets. Only a person decides whether to approve or decline the change. An operator decision settles only the blocks and shortfall it names for one leaf and commit.
7. **The agent advises, the human decides** — people decide whether to accept a leaf. The gate evaluates agent evidence and published decisions before stamping the registry. Brainstorm decisions, review policy, triage and version numbers are human-owned.
8. **Launch the harness, add the roadmap layer** — specy-road launches the team's agent CLIs as workers and adds roadmap-specific prompts, records, guards and supervision on top of each harness's own tools, skills and review commands; the roster names which harness and model fill each role, and model profiles are data the team chooses from.

## Aim

What specy-road works toward without promising it.

10. **Near-zero overhead** — a team that adopts specy-road should ship almost as fast as it would by running its own coding agents with no coordination layer. Planners, independent reviewers and human decisions add time by design, so that speed is an aspiration, not a guarantee. Every step the toolkit adds has to earn its time. Speed never comes from removing or weakening a guard: the toolkit gets faster by making its checks cheaper, earlier and better targeted, so that they keep catching what they catch today. Work that repeats without new information counts as a defect to remove: re-reviewing an unchanged diff, waiting in series where runs could overlap, or a refusal a script cannot tell apart from a failure. Feedback from adopting projects and research on process cost set the priorities.

## Engineering rules for this repository

1. **Consumer-first CLI** — `pip install specy-road` and `init project` must work without cloning this repo.
2. **Dogfood in fixtures** — Sample roadmap graphs for CI live under `tests/fixtures/`, not as the only story at repo root.
3. **Small, checkable changes** — Prefer extending `specy_road/bundled_scripts/` and tests over one-off scripts.

And for every change in this repository:

9. **Docs win, smallest change** — tracked repo docs beat chat, and a task takes the smallest change that satisfies it: one test per observable behaviour, and no guard without a reachable trigger.
