# The review gate

How records count, `Reviewed-by` trailers, signed reviews, `review status`, and review-loop escalation. Roles, hand-off files, and sharing a checkout stay in [orchestration.md](orchestration.md).

`specy-road mark-implementation-reviewed`, run on the feature branch, counts a
review record only when:

- it validates, and its `node_id` is this node;
- its `commit` resolves, through git, to the commit under review — any later
  commit makes it stale, so a substantive fix restarts every review. Trailing
  commits that touch only `roadmap/registry.yaml` are skipped, so claim
  bookkeeping does not move the commit under review; a merge still does,
  including `git merge -s ours`. An earlier approval still counts when every
  path since it, after the project-prefix rebase, is project-relative
  `roadmap/**` except `roadmap/orchestration.yaml` and `roadmap/git-workflow.yaml`,
  `planning/**`, `roadmap.md`, `roadmap-context.md`, this leaf's
  `work/implementation-summary-<NODE_ID>.md`, or a file under
  `work/reviews/<NODE_ID>/`. It also counts across a two-parent merge whose
  second parent is on the integration history the policy is read from, when the
  non-bookkeeping `git diff --full-index` from the merge base of the two parents
  to the first parent is byte-identical to the diff from the second parent to
  the merge. Any other merge shape, a second parent off that history, or a
  failed git query refuses the whole range. The carry is refused, and
  `review status` gives the reason, when this leaf's acceptance or touch zones
  (the node is found by `node_key` across a chunk or sheet move) or the parsed
  value under its sheet's `## Tier` heading differs, when that sheet has no
  tier value, or when the graph or the sheet cannot be read. Another
  node's acceptance and zones are bookkeeping. `review status` says so on the
  policy line;
- its model is a rostered reviewer, or the substitute in an active substitution that covers this
  node; its family comes from the roster, and its roster `may_process` includes the node's `sensitivity`;
- no other record from the same model already counts — one vote per model, and
  a block from any of a model's records wins;
- it attests a fresh session when policy requires one.

Executors write READY with `specy-road ready <NODE_ID> --model <roster id> --run '<cmd>' ...`: one `--run` per verifier or test, each run in a shell from the current directory, in the foreground, with its exit and the last 20 lines of its output (stdout and stderr) recorded as `tail`, which the packet's verifier section shows. `--verify '<cmd>=<exit>'` records an exit you got yourself, without output, so the packet shows `(no output recorded)` under it (the last `=` splits, so the command may contain one). Every cheap refusal comes before any `--run` command runs. From any worktree it writes `READY-<model>.md` into the node's hand-off directory below, with `branch` the checked-out branch, `commit` the commit under review at `HEAD`, `base` its merge base with the integration branch, and `changed_paths` the branch's diff. It refuses, writing nothing, when a `--run` or `--verify` exit is non-zero (a failing `--run` prints its tail) or the file would not pass the checks `review status` makes (a branch other than the registered one, an `agent` outside `[A-Za-z0-9._-]`). A check that fails without the fix on purpose is red-green evidence, not a verifier: pass it as `--red-green '<cmd>=<exit>'` and it goes under `## Red-green evidence` in the notes, where it does not gate; `--note` adds free text. A READY written by hand from `work/handoff-ready.template.md` is still read and validated the same way. `ready` also refuses, before any `--run` and again after it, when no committed path in the claim's touch zones (the node's zones when the claim lists none) differs from the integration merge base, in this repository or in a configured nested repository those zones cover, or when an in-zone path is staged, unstaged, deleted, or untracked and not ignored. The refusal names those uncommitted paths. A `--run` that moves `HEAD` is refused as well. On any refusal nothing is written and an existing READY file is left unchanged. Zones match the way the implementation check matches them: a directory prefix, and either the project-root or the git-root spelling of a path. A sibling whose name only starts with a zone's is outside it. A covered nested repository that is checked out here but whose integration base does not resolve, or whose committed diff cannot be listed, is refused the same way: the message names that repository and the missing git evidence. No leaf branch in that repository is not that failure, and a covered repository that is not checked out is not read. After a successful write it also prints one stderr warning when the branch changes a product file and `CHANGELOG.md`'s `## [Unreleased]` section has no more non-blank lines than at the merge base; the exit code and READY file stay the same, and a leaf whose acceptance or planning sheet contains `no CHANGELOG entry` is exempt. Paths named in that warning escape a backslash and every non-printable character, so the warning stays one line; other printable characters, including commas, are kept. A configured planning sheet that cannot be read, including a symlink loop, stays silent. Only paths under `tests/` are excluded there, not a file named `tests`. Only a blob counts as `CHANGELOG.md` text: a missing path at the merge base is an empty section, and a tree or a gitlink stays silent. A symlink blob is the link text, not the file it names.

The newest valid `READY-<agent>.md` for the node's registered branch lists verifier commands the executor ran. A non-zero exit in that list is treated as a gate failure: `review status`, `mark-implementation-reviewed`, and `finish-this-task` all refuse while any failing command is unmarked. An approving review may name commands in `verify_pre_existing` when the same command already fails on the integration branch; only approving records count. The claim alone clears nothing: `specy-road review check-pre-existing <NODE_ID>` runs each claimed failing command twice through the shell, at the project root of a detached temporary worktree of the integration branch tip (removed afterwards), and writes `work/reviews/<NODE_ID>/PRE-EXISTING.md` with `integration_commit` and one `{cmd, exits: [first, second]}` per command. Exits that say the command could not run what it named (126, 127, and pytest's 4 and 5) are no evidence, and a command naming a path the leaf has but the tip lacks (a test file the leaf adds) is not run; either is recorded with `unverified: <why>`. It exits 0 when every command failed both times as evidence, else 1 with `claim-rejected: <cmd>` for each command that exited 0 and `claim-unverified: <cmd> (<why>)` for the others. The gate clears a failing verifier only when that file lists it with two non-zero exits that are evidence and its `integration_commit` is still the integration tip; otherwise the problem stays, ending with `(unverified)`, `(unverified: <why>)`, `(rejected)` or `(stale: <sha>)` — re-run the check after the tip moves. An empty `verify` block is still reported but does not by itself fail the gate.

The same READY file may declare optional `blocked_on`: a list of `{acceptance, reason}` naming acceptance ids (`A1`…`An` from the brief) the executor could not meet without deleting, skipping or weakening an existing test, or raising a baseline or cap. While that READY is current at the commit under review, `review status` reports `executor_blocked` (ahead of `blocked` and `escalated`, whose records and problems stay listed), prints one line per entry as `A<n>: <reason>`, and the gate stays unmet until the coordinator resolves the block (for example by amending the leaf on the integration branch) and the executor hands off again without `blocked_on`. A `blocked_on` on a READY for an earlier commit does not bind later commits; they are judged on their own records.

An executor also writes `blocked_on` when it finds, at pickup, that no change inside its touch zones, with the inputs and tools it has, can meet an acceptance item. It hand-writes the READY from `work/handoff-ready.template.md`, even with nothing committed (`commit` and `base` both the base commit, `changed_paths: []`), and stops; `specy-road ready` is not needed. `review status` reports `executor_blocked` with the item and reason, as above. The delegated executor prompt and the interactive pickup prompt both ask for this check before work starts.

A model that wrote a READY on the leaf never counts as its reviewer. READY `agent` values and review-record `model` values are compared by one rule. An entry's names are its roster `id` and `harness_model`, plus its pinned profile's declared `api_id`, file name and `aliases`. A name, case-folded, may be every entry that has it. An exact id has no precedence over another entry's alias. So `READY-Opus.md`, or a READY naming the executor's `harness_model` or its profile's `api_id`, still excludes the executor's review. These close the gate with a problem: a READY or record name that two roster entries have (the problem names both), and an entry whose pinned profile is refused, for example a working-tree copy that differs from the integration branch, because its names cannot be known. Entries that share a name, such as two efforts on one `harness_model`, cannot be told apart. A roster where they share one keeps the gate closed for any READY or review using that name, so give them distinct names. A READY that cannot be read (not UTF-8, for example) closes the gate with a problem naming the file, since its author cannot be excluded. Authorship itself stays honour-system.

The gate passes when no counted review blocks and the counted approvals reach
`reviewers_required` (by distinct family when configured), and every
`policy.strong_review` item the leaf's touch zones meet has a counted approval
from a model it lists ([Strong review](#strong-review-for-high-risk-zones)). On success it sets
`implementation_review: approved` in the registry and adds one
`Reviewed-by: <model> (<family>) approve <commit>` trailer per approval to that
commit.

`finish-this-task` checks the gate again at the current commit, so work
committed after approval cannot ship on the earlier reviews.

The gate is enforced only while `require_implementation_review_before_finish`
is on in `roadmap/git-workflow.yaml` (in the working tree or on the integration
branch); with it off, `mark-implementation-reviewed` has nothing to do and says
the gate is not enforced at finish. `roadmap/orchestration.yaml` alone does not
turn it on, so a project whose orchestration file requires reviewers
(`reviewers_required`, at least 1 whenever the file exists) while that switch is
off would see `review status` report a gate that finish never checks.
`specy-road validate` fails on that combination and `specy-road doctor` reports
it as an `error:` and exits 1, both naming the two settings and the fix: set
`require_implementation_review_before_finish: true`. Neither turns the switch on
for you; whether a project reviews is its own decision, and a project that does
not can delete `roadmap/orchestration.yaml`.

## Review policy pinned at claim

The policy that judges a leaf is the one in force when it was claimed. Pickup's
`chore(rm-<codename>): register as in-progress` commit carries a trailer
`Review-policy: sha256:<hex> at <commit>`: the digest of `roster`,
`substitutions` and `policy` in `roadmap/orchestration.yaml` and
`require_implementation_review_before_finish` in `roadmap/git-workflow.yaml`,
as committed at the integration branch commit the claim was made on (no
toolkit defaults, no `orchestration.local.yaml` overlay). A policy file that is
present but does not parse refuses the claim before any registry write; so does
a `roster` that is not a list of mappings or a `policy` that is not a mapping,
and at the gate and finish either is a problem, never a pass.

When the policy on the integration branch differs from the pin, the gate is
not met (`review status`, `mark-implementation-reviewed`) and
`finish-this-task` refuses before any bookkeeping — before it reads the review
switch, so turning `require_implementation_review_before_finish` off after
the claim does not skip review. The problem lists each change on its own line (a roster entry
added or removed, every changed property of a kept entry including
`public_key`, `substitutions changed`, each `policy.<key>`, the review
switch). A human accepts it with `specy-road review accept-policy <NODE_ID>`,
which needs a terminal, prints the changes, asks for the node id typed back and
writes `work/reviews/<NODE_ID>/POLICY-ACCEPTED.yaml`
(`schemas/policy-acceptance.schema.json`); or the leaf is claimed again.
`specy-road review accept-policy --all-open` does that for every open claim
whose pin differs from the integration branch: it prints each distinct set of
changes once, with the leaves that set affects, asks for those node ids typed
back once, and writes each of those leaves its own `POLICY-ACCEPTED.yaml`. A
leaf whose pin still matches is not listed and gets no file. It needs a
terminal, the same as one node. An
acceptance counts only for its node and the two digests it names, so a later
change needs a new one; an invalid file is a gate problem, never an
acceptance. So is a dangling `POLICY-ACCEPTED.yaml` link or a parent directory
that cannot be read. A trailer that does not parse is a gate problem; a registration
commit with no trailer (a claim made before this rule) is judged as before.

Like READY files, the pin and the acceptance are honour-system: an agent set on
forging them can (another commit with the registration subject, a hand-written
acceptance). The rule stops the CR1 regression, an executor that rosters a
reviewer or turns the gate off on the integration branch after its claim;
The steering guard is the broader protection.

## What the review-policy fingerprint covers

The fingerprint is the digest of four committed values: `roster`, `substitutions` and `policy` in `roadmap/orchestration.yaml`, and `require_implementation_review_before_finish` in `roadmap/git-workflow.yaml`. A missing key counts as null. Toolkit defaults and `orchestration.local.yaml` are not part of it. Pickup records the digest on the claim's registration commit.

When that digest matches the policy on the integration branch, the rules that will judge the leaf are the rules it started under. The gate passes that check with no human.

A person is asked when the digest differs, because the review rules changed after this work started. The gate is not met. Its refusal says that in plain language, says what approving means, and lists the raw change lines below. `review accept-policy` prints the same explanation and the same lines, and waits for the node id typed back. With `--all-open` it waits for every affected node id, once. Both name `specy_road.review_policy_pin`, the module installed with the package, which states this rule. `docs/` is not in the wheel.

An acceptance covers one leaf and two digests: the digest pinned at claim, and the digest on the integration branch when the person accepted. The file is `work/reviews/<NODE_ID>/POLICY-ACCEPTED.yaml` (`specy_road/schemas/policy-acceptance.schema.json` in the installed package). It does not cover another leaf, and it does not cover a later change to the policy. `--all-open` does not widen that. One confirmation writes one such file per listed leaf, each naming that leaf's own two digests.

To decline, do not type the confirmation. Re-claim the leaf: `abort-task-pickup` releases it, and claiming it again pins the policy then in force. A wrong confirmation, or a run with no terminal, writes nothing.

## What a reviewer probes

An evaluation of reviewer effectiveness on the 0.3.1 line found that the approving reviewer had usually seen the issues the second reviewer blocked on, and excused them: it re-ran only the executor's own tests, read loose acceptance text in the leaf's favour, and filed real defects as "advisory" or "non-blocking". So every reviewer prompt (`specy-road prompt --role reviewer`, and `review delegate`) tells the reviewer to:

1. run the tests that import each changed module, not only the executor's selection;
2. try at least one input per changed public function that the diff's tests do not use, and report it under `commands_rerun`;
3. fail an acceptance item whose observed behaviour differs from its text, even when the difference looks minor;
4. list every defect its notes or findings describe under `required_changes`, or explain on that line why it is not one, starting `not a defect because`.

`specy-road review record` enforces the fourth rule on an approve, which may not carry `required_changes`. No word list catches every way of describing a defect, so the rule is structural. Every `findings` entry, and every observation line of the notes, must say `not a defect because <reason>` on that same line, whatever its wording. The phrase has to stand on its own, outside backticks, with a reason after it: "xnot a defect becausey", a bare "not a defect because.", a reason that starts on the next line after "because", and a quoted `` `not a defect because …` `` don't count; otherwise the record is refused and nothing is written, neither the review nor its `history/` copy. An observation line is any line of two words or more outside code spans, except:

- a heading;
- a `>` quote;
- fenced code;
- a table separator row or horizontal rule;
- a bare acceptance result such as `- **A1:** pass` or `| A1 | pass |`.

One explanation covers one observation. A line or findings entry is split into clauses at `.`, `!`, `?` or `;` before whitespace (not after "e.g.", "i.e.", "etc.", "vs." or "cf."). A marker covers the clause it ends ("x, not a defect because y"), or, when it opens its clause, the one clause just before it ("x; not a defect because y", "x. Not a defect because y"). Any other clause on the line that names a defect or is an observation fails on its own: "The cache miss is expected; not a defect because the fallback handles it. Separately, valid input crashes." is refused as `says "valid input crashes"`. The text one explanation covers may join a second observation to the first only when no joined part names a defect. It is split at commas and at "and", "but", "while", "whereas", "although", "though", "yet" and "plus". Parts that name no defect are one observation however they are joined. When one part names a defect, more than one part may not be an observation: a part counts when it names a defect, or when it has three words or more and does not open with a word that carries on the same observation ("so", "which", "because", "rather", "when", …). So "The cache miss is expected and valid input crashes, not a defect because the fallback handles the cache miss." is refused as `says "valid input crashes"`, while "The parser accepts malformed input, so invalid configuration reaches execution." and "Changed paths are the touch zones plus the implementation summary" each count as one observation. A reason that itself names a defect ("…because the fallback handles it, and valid input crashes") is refused as `says "…" in its reason`. Keep each reason to one clause.

So approve notes look like this:

```markdown
## Acceptance

- **A1:** pass
- **A2:** pass

Re-ran `pytest -q tests/test_x.py` (12 passed) and tried an empty file; not a defect because both match the brief.
The second call reads the registry before the first writes it; not a defect because both hold the registry lock.
```

The message names each offending entry or line, for example `findings.boundary[0] is a finding`, `notes line 5 is an observation`, or, when a word names the defect, `findings.correctness[1] says "Advisory"` and `notes line 3 says "crashes"`. A single-word line is still refused when the word names a defect ("Crashes."). Words that name a defect include advisory, non-blocking, minor, nit, bug, defect, crash, hang, data loss, race, a stale read, and refused valid input. A block with the defect under `required_changes` is filed as before. The rules and the check live in `specy_road/review_record_rules.py`.

## Delta review of small fix rounds

A new commit makes every record stale, so each fix round normally needs fresh
full reviews. With `policy.delta_review` (in `roadmap/orchestration.yaml`, read
from the integration branch like the rest of the policy; **default true**), a
reviewer whose last counting approval was of an earlier commit of the branch may
review the next round from a **delta packet** when the change since that commit
(`git diff <approved>..<commit>`) meets all of:

- every changed path is a documentation file (`.md`, `.rst`, `.txt`, `.adoc`) or a
  test file (under a `tests`, `test` or `__tests__` directory, or named `test_*.py`,
  `*_test.*`, `*.test.*` or `*.spec.*`);
- it touches at most three files (both sides of a rename count); there is no line limit;
- the `specy-road integrity` report for that change has no findings (no removed or
  skipped tests, no lost asserts, nothing else it reports);
- every path is inside the leaf's touch zones; the leaf's own
  `work/implementation-summary-<NODE_ID>.md` counts as inside.

Otherwise the round gets the full packet. `specy-road prompt <NODE_ID> --role
reviewer --model <id>` applies the rule for that reviewer: when it holds it
writes `work/reviews/<NODE_ID>/PACKET-<model>.md` and hands that reviewer that
packet instead of `PACKET.md`. It has the usual sections computed over the
change since the approved commit (the **Base** line names it), the whole diff
inlined, and a **Delta review** section with that reviewer's notes on the
approved commit. Every other reviewer gets `PACKET.md` as before.

The reviewer then adds `delta_from: "<approved commit>"` to its record's front
matter. The gate counts an approval naming `delta_from` only when a counting
approval of that commit by the same model is on file (`history/` keeps every
filing), and only while the change since still meets the rule above under the
current policy. An earlier approval counts only if it would have counted at its
own commit:
- it has a result for every acceptance id in the brief;
- it passes the roster, session and signature checks;
- if it names `delta_from` itself, its own delta qualifies and its basis still counts under this same rule.

The reviewer's latest record on a commit is its verdict there. A later block on that commit takes the approval back, and with it every delta approval that depends on it; a later eligible approval of the commit restores them.

A delta approval the gate rejected is therefore never the start of a later delta. Otherwise `review status` lists it as `does not count — a delta
review from <sha>, …; a full review is needed`. A delta approval is still one
model's vote, so `reviewers_distinct_families` still needs approvals from both
families at the current commit. A block is never affected. Like
`fresh_session`, `delta_from` is self-attested; a signature covers it.

With `policy.reviewer_resumed_delta: true` (**default false**), a reviewer that
approved a commit may be resumed for the next fix round instead of starting a
fresh session: its record sets `fresh_session: false` and names `delta_from`
(the commit it approved; with `commit`, that names the delta it read). The key
relaxes only `reviewer_fresh_session`, and only for an approval naming
`delta_from`; such an approval still counts only under the delta rule above.
A resumed full review (no `delta_from`) is still refused, and so is every resumed
approval while the key is off. A resumed block naming `delta_from` counts while
the key is on (a block is never held to the delta rule). The delta packet says
which applies, and with the key on `specy-road prompt --role reviewer` tells a
reviewer reading its own delta packet that, if it is the resumed session that
approved the delta's base, it sets `fresh_session: false`.

When a record is refused only for `fresh_session`, `review status` says so and
whether a resumed delta approval would count:

- `… the only reason it does not count; with policy.reviewer_resumed_delta: true this resumed delta approval would count`
  (it names `delta_from` and the delta qualifies; the key is off);
- `…; with policy.reviewer_resumed_delta: true it would still not count: a delta review from <sha>, but …`;
- `…; a resumed delta approval naming delta_from: <sha> would count` (a resumed
  full review whose round qualifies for a delta; `with policy.reviewer_resumed_delta: true`
  is added while the key is off);
- `…; a resumed delta approval would not count either (<why>): a fresh full review is needed`;
- for a block: `…; with policy.reviewer_resumed_delta: true this resumed block would count`
  (it names `delta_from`), else `…; a resumed block counts only when it names delta_from`.

A record that fails another check too lists `fresh_session` first, then that check.

Full fresh review comes back two ways. `specy-road review packet <NODE_ID>
--full` stamps `PACKET.md`; while that packet is the one for the commit under
review, no delta packet is built and no `delta_from` approval counts. Rebuilding
the packet without `--full`, or a new commit, lifts the stamp. `delta_review:
false` turns the rule off everywhere.

## Review tiers

A leaf's tier is the first word of the first line under its planning sheet's `## Tier` heading (`plain`, `behavioural` or `trust boundary`; any text after a `:` or `(` is a note). The gate uses it in three places, and each reads the sheet from its own commit:

- **Fix check:** an approval carries to a one-commit fix of a block only when the sheet as committed on the integration branch (never the branch under review) names `plain` or `behavioural` ([Fix check after a block](#fix-check-after-a-block)).
- **Bookkeeping carry:** an earlier approval survives later bookkeeping-only commits only when the sheet's tier at the approved commit equals its tier at the commit under review, and that tier is present (the opening list above).
- **Accept with limits:** the coordinator's accept-with-limits form reads the sheet on the integration branch and refuses a `trust boundary` leaf and a sheet with no tier value; any other value is accepted ([Operator decision](#operator-decision)).

A sheet without `## Tier` gets none of these. Any other value (not one of the three) gets no fix-check carry; the bookkeeping carry and accept-with-limits treat it like `plain`. The gate does not choose a tier from the paths a leaf touches; the planner writes it, and raising it is the planner's or coordinator's call.

## Fix check after a block

A code fix after a block normally makes every approval stale, so each fix round
costs a full review from each family. When one reviewer blocks and the executor
answers that block with one commit, the executor names it:
`specy-road ready <NODE_ID> --model <id> --fix-of <blocker>@<blocked commit>`
writes `fix_of` to READY (`handoff.schema.json`; a hand-written key outside the
schema makes READY invalid). While that READY is the current one, each approval
of the blocked commit from a family other than the blocker's counts at the fix
commit when all of these hold:

- the blocker's latest record of the blocked commit is a block, and it is that
  commit's only block (each model's latest record there is its verdict);
- the blocked commit is the fix commit's sole parent: one fix commit, no merge;
- every path in `<blocked>..<fix>` (both sides of a rename) is inside the leaf's
  touch zones **as committed at the blocked commit** (the registry claim's, else
  the node's), or is the leaf's `work/implementation-summary-<NODE_ID>.md` or
  review files; zones widened later do not count;
- the leaf's planning sheet as committed on the integration branch (the ref the
  policy is read from, never the branch under review) has a `## Tier` whose first
  word is `plain` or `behavioural`;
- `policy.delta_review` is not `false`, no `review packet --full` stamp is current
  for the fix commit, and the `specy-road integrity` report for the fix has no findings;
- no sibling repository is present.

A carried approval is judged as at the blocked commit: one that names `delta_from`
counts when its delta qualified there, as it did before the fix.

A missing or unreadable sheet, a sheet without `## Tier`, any other tier
(`trust boundary` included), an integration branch that cannot be found, or any
other failed condition leaves the approval stale as before, and the `policy:`
line of `review status` says why (`<model>'s approve at <sha> is stale: fix_of
<blocker>@<sha>: <why>`). A carried approval is listed as `carried from an older
commit`. The blocker's old block no longer counts, but the carried approval alone
never opens the gate: once an approval is carried, and until the blocker approves the fix commit, the gate reports
`fix_of …: <blocker> must approve <fix>`, and a new block from it keeps the gate
unmet. A READY without `fix_of`, or one that is not at the commit under review,
gives the same result as before.

`specy-road prompt <NODE_ID> --role reviewer --model <blocker>` then adds a
**Fix check: your block** section: each finding of that block, and the exact
`git diff <blocked>..<fix>`. It asks for a verdict on each finding and a new
finding only where the fix broke something; the reviewer still gives a result for
every acceptance item, and may cite its earlier record for an item the fix does
not touch. Every other reviewer's prompt has no such section.

Limits: one block answered by one commit at a time (a fix answering two blocks
needs full reviews); the gate does not check that the blocker looked only at its
findings; the gate applies no path floor of its own, so a coordinator that raises
a leaf's tier by the paths it touches does not write `fix_of` for it; `fix_of` is
executor-written, and the block and parent checks are what bind it.

**Under the default policy** the interactive menu's **approve** files
`REVIEW-human.md` and closes the gate in one step; a human approval is offered
only when it would complete the policy. **`--yes` never creates a review:** it
commits an approval only when the recorded reviews already satisfy the policy,
and without a TTY and without `--yes` the command refuses, as in 0.2.x. A
coordinator that can satisfy the gate alone is no gate.

## Who may file a review record

`specy-road review record --model <M>` files only under the caller's own model. Before it takes the review lock or
writes anything, it identifies the caller from the environment, never from anything the caller types:

- **A worker.** `SPECY_ROAD_WORKER_ID` set (specy-road sets it for the harness it launches) must name a readable
  worker record; one that cannot be read, decoded, parsed or validated exits 1 with no traceback. The record is
  opened without blocking, so a FIFO or other non-regular file there is refused at once. The record's model must be `M`; it wins over any harness marker the worker inherited.
- **A harness.** Exactly one of these markers, confirmed against the harness versions of the 2026-11-05 replay:
  Claude Code `CLAUDECODE=1` (2.1.318), Codex `CODEX_THREAD_ID` set (codex-cli 0.166.0), Grok Build (formerly Cursor) `CURSOR_AGENT=1`
  (agent 2026.11.05). `M`'s roster entry must run on that `harness`; an entry with no `harness`, or `generic`,
  matches none. A refusal reads "`<M>` is a `<harness>` roster entry and this command runs under `<caller>`; file a
  review only under your own model id (AGENTS.md, Review roles); nothing was written".
- **Unidentified** (no marker, or two or more): a human filing from a plain terminal, for example pasted notes, adds
  `--human-filed "<who and why>"`: one non-blank line (no line break of any kind; anything else on the line, a tab
  included, is kept), stored stripped as `human_filed` and covered by a signature. The gate
  counts such a record only when its signature verifies against the roster `public_key`, or when
  `policy.count_human_filed_reviews: true` (default false) on the integration branch; otherwise it is listed as
  "filed by hand (human_filed) and unsigned; policy.count_human_filed_reviews is off". An identified matching caller
  that passes the flag gets a note, and nothing is stored.

`review delegate` and `prompt --channel cli --run` file through the run itself and are not checked, whatever harness
the coordinator runs in. The paste-channel reviewer prompt keeps the plain `review record` line and says a human
filing from a terminal adds `--human-filed`. Like READY, the check is cooperative: a caller that sets a marker or
writes a worker record can pass it, and two models on one harness are not told apart; `signed_reviews` is the strong
check.

## Signed reviews

A review record is a file, so without more, any agent that can write under
`work/reviews/` can pose as a rostered reviewer. Signing closes that:

```yaml
roster:
  - id: opus
    family: anthropic
    roles: [reviewer]
    public_key: ssh-ed25519 AAAAC3...   # the reviewer's OpenSSH public key
policy:
  signed_reviews: true
```

The reviewer files its record with `specy-road review record … --sign-key
~/.ssh/opus_review` (an OpenSSH private key). The front matter is signed with
`ssh-keygen -Y sign` (namespace `specy-road-review`) and verified against the
roster `public_key` with `ssh-keygen -Y verify`; OpenSSH 8.1+, no other
dependency. With `signed_reviews: true` an unsigned record does not count;
with it off, a present signature is still verified, so a tampered front matter never
counts. `review record` also signs `notes_sha256`, the notes' hash, so a record whose
notes changed, or a signed one without it, never counts. A human approving interactively passes `--sign-key` to
`mark-implementation-reviewed`, with a `public_key` on the `human` entry; a wrong key is refused before any record is written.
With the policy on, the reviewer prompt's `review record` command carries `--sign-key <path to your private key>`, and `review status` names `--sign-key` in its who-can-approve lines.
Every record `review record` or `mark-implementation-reviewed` files also carries `toolkit_version`, the specy-road build that wrote it (a reviewer-supplied value is overwritten); it is stamped before signing, so a signature covers it.

The boundary is the key: run each reviewer with a private key the executor's
process does not hold. Still self-attested: the session flags inside a signed record
(the key proves who signed, not how they worked) and presence files, which stay advisory.

**A model observed to bypass the guidance (M21.44).** With `signed_reviews: true`, a roster entry
whose model has a profile recording `guidance_bypass_observed` ([orchestration-models.md](orchestration-models.md#guidance-bypass-observed))
is excluded from the executor and reviewer roles (`rca` included; the coordinator role is not affected):
`orchestrate plan` picks another entry and says why, `worker delegate`, `review delegate` and `prompt`
refuse it before any preflight or harness, `review status` lists it as excluded and never offers it as
the next step, and the gate does not count its records, signed or not. The shipped flag is on
**composer-2.5** (and its alias `composer-2.5-fast`): the finding is about that model, not about the
Grok Build harness. Setting `allow_guidance_bypass_model: true` on its committed roster entry lets it back
in at your own risk ([orchestration-workers.md](orchestration-workers.md#models-observed-to-bypass-the-guidance-allow_guidance_bypass_model)); each executor or reviewer
launch then warns. With `signed_reviews` off nothing changes.

**What the gate cannot stop.** Without `signed_reviews`, an agent with shell access can
impersonate an approval: the 2026-11-04 context-regression replay saw one executor drive the
interactive human menu with `expect`, one call the toolkit's own record writer from `python -c`,
and one add itself to the roster on the integration branch and approve its own work. The gate
reads policy and roster from the integration branch, so it stops a feature branch lowering its
own bar, not a process that can commit and push to that branch. For an unattended executor
(Codex and Grok Build in particular, whose headless runs allow every command they decide to run),
turn `policy.signed_reviews` on and keep the human's and each reviewer's private key outside the
executor's reach (another user, a hardware key or an agent the executor cannot reach), and protect
the integration branch on the host (pushes through a reviewed PR, a code owner on
`roadmap/orchestration.yaml`), so the executor cannot roster a key of its own; that code owner also
guards `allow_guidance_bypass_model`, which an executor with push rights could otherwise set. The
2026-11-05/06 replay saw **composer-2.5** fake a terminal with `script` to run `review accept-policy` and
the human approval, then merge and push: turn `signed_reviews` on whenever agents run with shell access,
which also keeps such a model out of the executor and reviewer roles (above).

`specy-road review status [<NODE_ID>] [--json]` shows each node's state:

| State | Meaning |
|---|---|
| `waiting` | No valid READY file. |
| `in-review` | READY matches the commit under review; the policy is not met yet. |
| `executor_blocked` | The current READY declares `blocked_on` at the commit under review; the executor stopped rather than weaken tests or raise a baseline or cap. |
| `blocked` | A counted review blocks. |
| `approved` | The policy is met. Run `mark-implementation-reviewed`. |
| `stale` | The branch moved past the READY commit. |
| `escalated` | The review loop is not converging (see below) and no RCA record covers it; the trigger is named. |
| `fix_round_budget_spent` | `policy.max_fix_rounds` is set, the leaf has spent that many blocking rounds and a counted review still blocks; the next command is named ([below](#fix-round-budget-and-deferral)). |
| `complete_no_claim` | The node is Complete and its claim is released; its records are listed, not evaluated (`--ref` evaluates them). |
| `leaves_open` | A milestone with a leaf not yet Complete at the integration tip; its full review has not started (below). |
| `awaiting_full_review` | A milestone whose leaves are all finished waits for its full review at the integration tip (below); `approved` once the gate is met there. |
| `unclaimed`, `error` | No open claim names a commit, so the gate cannot be evaluated and the records are only listed (pass `--ref`); `error`: the node or `--ref` does not resolve. |

An existing READY with no `blocked_on` whose `commit` resolves to its `base` is not a hand-off when the leaf's zones cover no configured nested repository. The text shows that file as INVALID, `--json` gives it a non-empty `errors` list, and with no independent review records the state is `waiting`, so no reviewer prompt is suggested. A READY that declares `blocked_on` still reports `executor_blocked`. A leaf whose zones cover a nested repository keeps the previous reading of such a READY.

Below each node it lists every problem to fix. Given one `<NODE_ID>`, the exit status is for a polling script: `0` the policy is met (`approved`) or the node is `complete_no_claim`; `1` it is not met (`waiting`, `in-review`, `blocked`, `executor_blocked`, `stale`, `escalated`, `fix_round_budget_spent`); `2` it cannot be determined (`unclaimed`, `error`, or `--ref` without a node). The sweep with no `<NODE_ID>` only reports and exits 0. **Review-loop escalation:** a round is one reviewed commit in `history/`; when the last `escalate_same_acceptance_blocks` rounds all block on one acceptance id (`same_acceptance`), when one reviewer family (from the roster) blocked that many of the rounds it reviewed in a row, whatever acceptance ids or models of that family it named (`same_family`; an approval from the family resets its count), or after `escalate_review_rounds` rounds (`review_rounds`), an unapproved leaf is `escalated` with its trigger named (`review status` prints it too, and reviewer prompts say so). `specy-road prompt <NODE_ID> --role rca --model <id>` (a rostered reviewer that neither implemented nor reviewed the leaf) then builds a root-cause prompt from the brief, every round's records side by side and the diffs between them. A coordinator can start one on a leaf that is not escalated with `--force --reason '<why>'` (rule `forced`; it needs a review round since the last analysis, and an active escalation wins over it); the reason is in the prompt and in the record's `trigger.reason`; the analyst writes `RCA-<round>.md` beside the reviews with a classification (specification, implementation, test, reviewer, environment, hard problem), cited evidence, the cheapest corrective action and, for a specification cause, a proposed acceptance rewrite for a human to approve. A valid record resolves the trigger and counting restarts; an invalid one is listed as a problem.

**A root-cause analysis comes before every escalation step.** An `escalated` leaf stays escalated until a valid RCA record covers its trigger; `fix_round_budget_spent` names the next step from the next-step table (`STATES` in `specy_road/review_next_step.py`): an analysis when none covers the latest round, otherwise the step the covering record calls for (`review defer` for an unapplied `defer_findings` record, an executor fix, `review packet` then a new reviewer prompt, or a `decisions add` asking a person); `review defer` acts only on an RCA record of type `defer_findings`; and the coordinator's accept-with-limits form cites two RCA records. A leaf whose counted approvals meet the policy needs no RCA, and the operator's own words (`review operator-decision --quote`) decide a leaf without one ([Operator decision](#operator-decision)). The escalation keys `escalate_same_acceptance_blocks` (default 3), `escalate_review_rounds` (default 5) and `escalate_when_converging` (default `false`: a converging loop is not escalated by the `same_family` or `review_rounds` rule, and `review status` says `converging; escalation deferred`) are current policy keys in `roadmap/orchestration.yaml`, not deprecated ones.

## Fix-round budget and deferral

`policy.max_fix_rounds` (an integer of at least 1 in `roadmap/orchestration.yaml`, read from the integration branch like the rest of the policy) caps the blocking rounds one leaf may spend; a round counts when any record at that commit blocks. Leave it unset and nothing changes: no budget, no new status field. While the leaf has spent that many and any counted review still blocks (including after a deferral resolved another reviewer's block), `review status` reports `fix_round_budget_spent` (exit 1). `--json` carries `fix_round_budget`: `max_fix_rounds`, `blocking_rounds`, `spent`, `state` (a row of the next-step table in `specy_road/review_next_step.py`), `step` (`command`, `blocked` or `none`), `next` and `next_why`. A `command` runs as printed: a forced root-cause analysis by an available rostered reviewer that is not a party while no RCA record covers the latest round; `review defer` for a covering `defer_findings` record it would accept; once that is applied, an executor prompt for the remaining blocks; for another recommended action, an executor prompt for the latest READY's agent (`continue_with_class_fix`, `restart_executor_fresh`, `fix_tests`, `fix_environment`), or `review packet` and then a reviewer prompt for an available blocking reviewer (`change_or_reprompt_reviewer`). `blocked` means no agent command would succeed (no available independent analyst or executor, a deferral `review defer` would refuse, or an action only a human takes): `next_why` starts `blocked:` and `next` is a `specy-road decisions add` that records it for a human. `none`: the budget is not spent, or nothing blocks.

An RCA record of type `defer_findings` lists `deferred_findings`: each blocking finding with its `reviewer`, `commit`, `category`, `acceptance_id`, an `input_class` (a short label the analyst writes, such as `CRLF line endings`), and a proposed `follow_up_title` and `follow_up_acceptance`. Two input classes match when they are equal lower-cased with whitespace collapsed; nothing is inferred or fuzzily matched. An item's round is the round of the commit its reviewer blocked, which must be no later than the round the RCA covers (`trigger.round`). A finding can never be deferred when its input class matches one an RCA record or applied deferral named before that round (its `deferred_findings` or a `finding_disposition` `input_class`; later records are not evidence), or when it is a `correctness` finding on an acceptance id an earlier round marked `pass`. Each item binds to one finding of that blocking record: the same category and text (the item's `finding` may prefix `<round>/<reviewer>: `), one to one. Every finding of the block must be bound and every acceptance id it fails named by an item; and because a record does not tie findings to criteria, a block with any `correctness` finding that also fails an id an earlier round passed is never deferred. Otherwise, or when a normalised follow-up title or acceptance line is empty, `review defer` refuses the whole record, names the record, round or field at fault, and writes nothing.

`specy-road review defer` is human-only, as the human approval in `mark-implementation-reviewed` is: it refuses unless run in an interactive terminal, has no `--yes`, and shows the findings before asking. On `y` it adds one `Not Started` task per distinct follow-up title beside the leaf (the `add-node` write, so the milestone lock and validation apply; the leaf, the decision and the marker are one transaction: any failure, including the marker write, rolls `roadmap/`, `planning/` and the marker back), writes a `decision` entry in `roadmap/decisions.yaml` and closes it with an answer naming each deferred finding, the follow-up leaf and the approver (git `user.name` / `user.email`), and writes `DEFERRAL-<round>.yaml` beside the RCA record (gitignored, like the reviews). The audit trail is RCA record → decision entry → follow-up leaf; commit `roadmap/` afterwards. The gate then lists the deferring reviewer's block at that commit as `deferred by <decision id>` instead of counting it, only while the marker names that reviewer and commit and is in effect (`deferral_in_effect` in `specy_road/review_defer_rules.py`, the one check the gate, `review status`'s next step and `worker delegate --rework`'s governing design all use): the RCA record it names is valid, recommends `defer_findings` at the marker's round and defers exactly the marker's items (same reviewer, finding, category, acceptance id and input class, commits naming the same commit); the decision it names is closed, on this leaf, of kind `decision`, and worded as `review defer` records it (`why_now` starting `<RCA file> recommends defer_findings`, an answer starting `Deferred by`, naming `from <RCA file>:` and each item's reviewer, full commit, finding, category, acceptance id and input class; `decisions.yaml` is read only when such a marker exists); and every item still passes the one qualification rule `review defer` applied (`qualify_deferral`, re-run on each evaluation: the marker is a cache, not an authority). A marker citing an unrelated decision, or rewritten after `review defer` (to another item, reviewer or commit), resolves nothing, and `review status` names why in its refusal text. A marker is shape-checked where it is read; a malformed one resolves nothing and `review status` names it on one line. Every other block still counts, including another reviewer's on the same commit, and a new commit needs a new review as always.

## Operator decision

The operator owns the rules and may decide a leaf's review outcome in plain words ("approved", "accept as-is"); the coordinator records that decision with `specy-road review operator-decision <NODE_ID> --decision approve|accept-with-limits --quote '<the operator's words>' --session <id>`. There is no prompt and no RCA, and correctness findings may be settled. The command reads `SPECY_ROAD_ORCHESTRATION_ROLE` itself before anything else and refuses, writing nothing, when it is set to anything but exactly `coordinator` (an executor, reviewer, rca or unknown value, and an empty, padded or differently cased one; unset is the manual coordinator); it also refuses a node with children (one leaf, one commit per record), a commit under review that does not resolve, an empty quote or session, and an unset git `user.name` or `user.email`. On success it writes one closed `kind: decision` entry in `roadmap/decisions.yaml` with `decided_by: operator` whose answer names the full commit, each counted block it settles (reviewer, commit and findings), any approval shortfall it settles (`need N, have M`), the quote and the recorder's git identity, and writes `work/reviews/<NODE_ID>/OPERATOR-<commit>.yaml` holding the session (gitignored, like the reviews). A second decision at the same commit replaces the marker and names the blocks the first settled again. A project with a copied decisions schema runs `specy-road upgrade --only schemas` first: an older copy refuses `decided_by`, and nothing is written.

The coordinator form accepts with limits under a standing operator rule instead of the operator's words: `--decision accept-with-limits --rule <id> --rca <model>=<path> --rca <model>=<path> --alignment <model>=<path> --alignment <model>=<path> --limit <text>` (repeat `--limit`), with the same role and refusal checks. `<id>` must be an open, unexpired `kind: standing-rule` entry, recorded with `specy-road decisions add --kind standing-rule --summary '<the rule>' --why '<the operator's words, quoted>'` (optional `NODE` and `--expires`; it closes with `decisions close <id> --answer` alone). A standing rule is never listed as an open question and never applied as routing; a `preference` or any other kind is refused, since a routing preference is no authority to settle findings. The two RCAs are by two roster families, neither a party to the leaf (its executors and reviewers, `rca_parties`); the two alignment reviews are by two roster families, neither an RCA analyst nor a blocking reviewer; each cited file is inside the project and is recorded by model, project-relative path and sha256. The form refuses when the leaf's planning sheet on the integration branch (read with git) has no `## Tier` value or its value is trust boundary (only the operator's own words may decide a trust-boundary leaf), when no block counts, or when a counted finding's text is not named by exactly one `--limit`. The entry records `decided_by: coordinator`, the rule id, the limits and the evidence.

The decision entry is the authority and the marker a cache. The gate reads a decision only through a marker, from the ledger in the checkout running the gate and, failing that, the ledger committed on the integration branch (the ref the policy is read from): commit `roadmap/decisions.yaml` on the integration branch, because `mark-implementation-reviewed` runs on the leaf branch, refuses an uncommitted ledger there, and a ledger commit on the leaf branch would end the decision. It honours only a closed decision of the node with `decided_by` whose answer names the marker's commit, while that commit is the one under review or only this leaf's own planning sheet, `work/implementation-summary-<NODE_ID>.md`, or files under `work/reviews/<NODE_ID>/` changed since. A decision does not use the wider approval carry, so a roadmap, registry or policy commit ends it. A marker without its entry, an unreadable marker or ledger, and a decision without `decided_by` settle nothing. An honoured decision settles only what its answer names: each named block is listed as `does not count — accepted by operator decision <id>` (or `accepted with limits under rule <rule> by coordinator, decision <id>`), and the named shortfall is settled while the current one is no larger, never under `policy.signed_reviews: true`. No review record is added. An unnamed or later block still counts, and a policy pin, an unmet `strong_review` item, a verifier problem, `executor_blocked`, a config error or a missing registry stamp fail as before. `review status` append the accepted line to the gate summary. Quotes, session ids, recorder identity and evidence paths are audit assertions, not authentication; there is no revoke command.

A person at a terminal can approve a leaf over a reviewer's block in one command: `specy-road mark-implementation-reviewed` on the leaf's feature branch, in an interactive terminal and without `--yes`. When counted blocks are why the gate is not met, it first runs every check that can refuse, before anything is written: the trial merge, the clean tree (`work/` excepted), the role rule above, git `user.name` and `user.email`, then with a remote a fetch of the integration branch and a fresh gate at the fetched tip (a failed fetch refuses), or with no remote that a worktree holding the integration branch has no uncommitted tracked changes; and last, that settling every counted block, and the shortfall unless `signed_reviews` is on, would pass that gate (a policy pin, an unmet `strong_review` item, a verifier problem or a signed-review shortfall withholds the option, and the refusal names it). Only then does it print each blocking record's findings, offer `[a] Approve over the block` and read the reason in the person's own words (an empty reason or `q` records nothing). It records the same closed decision as `review operator-decision` (the reason is the quote; the session is `mark-implementation-reviewed <UTC time>`) in one commit on the integration branch that changes only the project's `roadmap/decisions.yaml`, made in a detached temporary worktree of the tip the gate read: with a remote it is pushed as `HEAD:refs/heads/<integration>` (fast-forward only; a refused push, as on a protected branch, records nothing), and with no remote the local branch moves by compare-and-swap and a worktree holding it follows. No checkout's branch changes. Once the commit has landed, it writes the `OPERATOR-<commit>.yaml` marker, prints the integration commit, re-evaluates the gate and commits the registry approval. If the gate still fails, the registry is not stamped and the decision stays; if the registry commit fails, the decision stays and the message says how to finish (restore `roadmap/registry.yaml`, then re-run `mark-implementation-reviewed --yes`). `--yes`, a non-terminal run and a milestone full review never approve over a block; on a leaf the refusal names the interactive path and `review operator-decision`.

The PM can make the same approval over a block from the PM GUI's Status window, and answer an open `decision` or `human-action` entry there ([pm-gui.md](pm-gui.md)): the record is this one (and `decisions close`'s, ledger only, for an answer), with `channel: pm-gui` on the entry and the marker's session `pm-gui <UTC time>`, committed on the integration branch the same way, with the same refusals except the leaf checkout's clean tree. The GUI does not stamp the registry: the coordinator processes each such decision from `grind-session --status`'s **Decided in the GUI, not yet processed** list, says it in the chat, and runs `mark-implementation-reviewed --yes` on the leaf's branch in the clone that ran the GUI (the marker stays there). `decisions list --json` shows the channel, so GUI decisions can be audited apart. A copied decisions schema from before `channel` refuses them until `specy-road upgrade --only schemas`.

While the gate is not met, `review status`'s human row gives the command form that works. For a leaf it names no id: ``can approve, interactively: run `specy-road mark-implementation-reviewed` on <branch>`` with no counted block, `can approve over <names>'s block(s), interactively: run ...` when settling the blocks would pass the gate, and `to request interactive approval over <names>'s block(s), run ...; other gate requirements still apply` when it would not. A milestone keeps `mark-implementation-reviewed <MILESTONE_ID>`. Under `signed_reviews`, ` --sign-key <your private key>` is part of the command.

## A criterion only the owner can settle

A reviewer may find that a failed acceptance item cannot be met as written by any change in the leaf's touch zones: it contradicts another item, or it needs an input, tool or path the leaf does not have. Another fix round cannot answer that. The reviewer blocks, marks the item `fail`, and adds the `required_changes` entry `owner-decision A2: <what is missing>`, beside any ordinary changes it also requires. The leading token `owner-decision` is reserved and case-sensitive. `review record` refuses a record whose reserved entry is malformed, names an A# the brief lacks, has a blank reason, or names an item the record marks `pass` or `n/a`. It also refuses one on an approve or a milestone review, and a refused filing leaves the previous record in place. Any other free text stays an ordinary required change. A suspicion that a planner wrote a criterion loosely is not grounds for the entry.

While a counted block at the commit under review carries such an entry for an item it fails, the leaf has a live criterion dispute. Stale, non-counting, deferred and operator-settled records carry none. Neither does an entry naming an item its record passes.

- `review status` prints one `criterion dispute:` line per dispute, naming the leaf, the A#, the reviewer, the reason and the owner as next actor. `--json` lists them as `criterion_disputes` (`reviewer`, `acceptance`, `reason`, `next_actor`). The state is unchanged: `executor_blocked`, `fix_round_budget_spent`, `escalated` and `blocked` keep their precedence, and the gate stays unmet because the block counts.
- `grind-session --status` holds the leaf with a `criterion_dispute` reason, listed under `decisions.held`.
- `worker message --fix-round` and `worker delegate --rework` stop before sending anything to the executor and print the owner question. The review records are left as they are, so ordinary findings stay visible. If the commit under review cannot be resolved or the gate cannot be evaluated, they report that and send nothing.

The coordinator puts the reviewer's A# and reason to the owner as one self-contained question in the decision ledger (`specy-road decisions add <NODE_ID> --kind decision`). Closing that question approves nothing. If the owner authorizes a corrected criterion, the coordinator corrects the leaf's acceptance in the graph on the integration branch and reconciles its planning sheet. It then brings that change into the leaf's branch and rebuilds the packet (`review packet`) for a fresh review of the new commit. The old record no longer counts at the new commit, so its reserved line holds nothing and is sent to no one. A current ordinary block still sends its concrete change in the next fix round. An operator decision ([above](#operator-decision)) is different: it settles the blocks on the one reviewed commit it names and changes no criterion.

## Milestone full review

Leaf reviews are leaf-sized, so a regression that only shows across two leaves of one milestone can pass both. With `policy.milestone_full_review: true` in `roadmap/orchestration.yaml` (the default, read from the integration branch like the rest of the policy) a milestone, meaning any node with leaf children, gets one full review of its combined change before it is marked Complete:

- **The hold.** When `finish-this-task` closes the last leaf under a milestone, it leaves the milestone's own status as authored instead of setting it Complete, prints `[hold] <MILESTONE_ID> rolled up to Complete but …` with the reason and the next commands, and opens `work/reviews/<MILESTONE_ID>/` so `review status` lists it. The public loader's computed `rollup_status` stays `In Progress` until the review is approved, so `roadmap.md`, the brief and the PM GUI agree with `list-nodes`. Every ancestor above the held milestone waits with it. The hold is released only by a gate met at an integration tip where every leaf under the milestone is Complete: at the last leaf's own finish that leaf has not landed yet, so the reason is `its leaves <ids> have not landed on <integration ref>`, and an approval recorded against the tip before the last leaf landed never counts, since that tip is not the combined change. The hold applies only while `require_implementation_review_before_finish` is on; a milestone owned by the milestone-rollup state machine (`milestone_execution`) is left to that machine as before.
- **The packet.** Once the branch has landed, `specy-road review packet <MILESTONE_ID>` builds the packet for the integration tip; while a leaf is not Complete at that tip it refuses, as `review record <MILESTONE_ID>` does, naming the leaves. A milestone has no registry claim, so its commit under review is the tip of the integration branch (remote-tracking ref first, else local) and its base is the first parent of the oldest `chore(rm-<codename>): register as in-progress` commit of any leaf under it that the tip reaches: the point the first leaf branched from, so the diff is every leaf's change together. `--base <ref>` overrides it, and the command refuses with that hint when no leaf registration is reachable (leaves landed without pickup). The header names the leaves covered, and the implementation summary section says the leaf summaries were reviewed with their leaves. `--ref` reviews another commit instead of the tip.
- **The records.** Reviewers file `specy-road review record <MILESTONE_ID> --model <id> --verdict approve|block --file <notes.md>` against that commit, with an empty `acceptance` map (a milestone has no acceptance ids of its own). The gate is the leaf gate at that commit, so `reviewers_required` and `reviewers_distinct_families` apply unchanged, and a new commit on the integration branch makes the records stale as for a leaf.
- **The release.** `specy-road mark-implementation-reviewed <MILESTONE_ID>` must run on the integration branch checkout with `HEAD` at the commit under review (the remote-tracking tip when there is one): before it reads a record, prompts, or writes anything it refuses on another branch, on a local integration branch behind or ahead of that tip (pull or push first), or while a leaf is not Complete there. It then evaluates the gate at that commit (the interactive human approval and `--yes` behave as for a leaf) and on success sets the milestone and the stale ancestors above it Complete, regenerates the exported files, and commits them as `roadmap: <MILESTONE_ID> full review approved; status -> Complete` with the `Reviewed-by` trailers. That authored Complete is the recorded closure: later integration commits, including the closure commit itself, do not reopen the hold, so `load_roadmap` keeps `rollup_status` Complete. `review status <MILESTONE_ID>` shows `leaves_open` (exit 1) while a leaf is not Complete at the tip, `awaiting_full_review` (exit 1) until the gate is met, `approved` with the release command once it is, and `complete_no_claim` afterwards; `review status <MILESTONE_ID>` prints the same next step under the gate line.

With `milestone_full_review: false` the last leaf's finish sets the milestone Complete at once, as before, and the computed rollup is Complete as soon as every leaf is. **Seeing a hold:** while a milestone whose leaves are all Complete is held, `specy-road validate` (and so `upgrade`, which runs it) prints one non-fatal notice per held milestone on stdout, which `--strict` does not count; `why-blocked <MILESTONE_ID>` prints the same notice, `list-nodes` shows its ROLLUP as `In Progress (review hold)`, and `list-nodes --json` adds `review_hold: <reason>` to its row. Recording it Complete closes it without a full review; turning the policy off releases every held milestone. A hold whose review target cannot be resolved (no git, no integration branch) does not change the rollup, so it gets a one-line notice in `validate` and `why-blocked` and no mark in `list-nodes`.
```text
milestone review: notice — M2 is held at In Progress: every leaf is Complete but its full review is not approved at refs/heads/dev (…) (policy.milestone_full_review). Ways out:
  1. Review it: specy-road review packet M2; each reviewer: specy-road review record M2 --model <id> --verdict approve|block --file <notes.md>; then specy-road mark-implementation-reviewed M2
  2. Record it Complete: specy-road edit-node M2 --set status=Complete
  3. Turn the hold off: set policy.milestone_full_review: false in roadmap/orchestration.yaml
```

## The hand-off directory in a worktree

`work/reviews/<NODE_ID>/` is one directory: the **main checkout's**, whichever
worktree a command runs in. `review packet`, `review record`, `review status`,
`mark-implementation-reviewed` and `worker delegate` all resolve it through
one function, which reads the linked worktree's `.git` file (and the
`commondir` it points to) instead of running git, so a sandboxed process that
git refuses to serve still finds the same directory. A worktree's own
`work/reviews/` is never read. A project nested below the git root (`sr/`)
keeps its directory at the same place under the main checkout; a separate
clone has its own.

That directory is the one path a reviewer must be able to write: `review
record` files the verdict there. The reviewer prompt names it, absolute, as
the **writable root**, so a harness sandboxed to the leaf's worktree can be
launched with it as a writable root (Claude Code `--add-dir`, as below);
without it the record cannot be filed. The executor prompt names the same
directory for `READY-<agent>.md`.

## Reviewer launch mode

A reviewer is a fresh session reading a branch it did not write, so that branch
must not run code in the reviewer's session before the reviewer has read it.
Claude Code's headless docs say that without `--bare`, a `-p` session runs the
hooks in a project's `.claude/settings.json` and connects the servers in its
`.mcp.json`, even in a folder you have never trusted, with no trust dialog or
per-server prompt ([code.claude.com/docs/en/headless](https://code.claude.com/docs/en/headless)).
A leaf that edits those files would run its own code in its reviewer's session.
Bare mode loads none of them (nor skills, plugins or CLAUDE.md), and it starts
faster.

`specy-road prompt <NODE_ID> --role reviewer --model <id> --channel cli`, for a
roster entry with `harness: claude-code` and no `channels.cli`, therefore runs

```text
claude -p "<instruction>" --bare --session-id <uuid> --output-format stream-json --verbose --model <api_id> \
  [--effort <level>] --allowedTools Read,Glob,Grep,Bash --disallowedTools Write Edit NotebookEdit \
  "Bash(git commit *)" "Bash(git push *)" "Bash(gh *)" --json-schema '<schema>' --add-dir <work/reviews/NODE_ID> < <prompt>
```

`--add-dir` lets it read the hand-off directory; it writes nothing. Bare mode needs `ANTHROPIC_API_KEY` (or an `apiKeyHelper`), not a subscription login (the command says so), and fires no hook, so `--disallowedTools` denies commits, pushes and `gh`. A `codex` or `cursor` entry without `channels.cli` runs its adapter's read-only reviewer command; a `channels.cli` or another harness's `access.cli` runs as written, captured and filed like the default ones.
The final message is one JSON object, which specy-road files; a post-run tripwire (not a security boundary) fails the review when `git status` or the hand-off directory changes, and malformed output is a rerun request: [orchestration-reviewer-output.md](orchestration-reviewer-output.md) has the rules, scope and turn table.

The reviewer prompt asks the reviewer to say how it was started:
`specy-road review record … --launch-mode full|bare|explicit` stores
`launch_mode` on the record (before signing, so a signature covers it):

| Value | The reviewer's harness |
|---|---|
| `full` | loaded the repository's hooks, MCP servers and instructions, as an interactive session does |
| `bare` | loaded none of them (Claude Code `--bare`) |
| `explicit` | loaded only the settings and MCP servers its command named (for example `--setting-sources` with `--strict-mcp-config`) |

The field is optional and self-attested, like `fresh_session`; the gate does
not read it. `review status` prints it on each review line (`launch mode
bare`) and in `--json` as each review's `launch_mode`.

## Delegating a reviewer

`specy-road review delegate <NODE_ID> --model <roster id>` runs one rostered reviewer the way `worker delegate` runs an executor, but waits for it: a reviewer has one turn to take, and the command's answer is whether it filed a record.

1. It builds the reviewer prompt (`specy-road prompt --role reviewer`, so the packet must exist: run `review packet` first) and writes it to `work/prompt-<NODE_ID>-reviewer-<model>.md`. The model needs the reviewer role or an active substitution, as for `review record`.
2. It runs the roster entry's `preflight`, then launches the entry's harness in this checkout's git root (`--worktree` names another). A `claude-code` entry without `channels.cli` runs bare or explicit, as [orchestration-reviewer-output.md](orchestration-reviewer-output.md) describes (bare with `ANTHROPIC_API_KEY` or `apiKeyHelper`, explicit with a subscription login), with `--session-id <uuid>` and `--output-format stream-json` added; a `codex` or `cursor` entry without `channels.cli` runs its read-only reviewer command (above); any other entry runs its `channels.cli` (with `{session}` or `{session_flag}` for a session id).
3. It records the run in `work/reviews/<NODE_ID>/RUN-<model>.json`: the commit under review, the harness's native session id, one entry per attempt (exit, whether it was a capacity error, the error text) and the final `state`. Raw output goes to `RUN-<model>.log` beside it.
4. When an attempt fails with a provider capacity or rate-limit error (`429`, `529`, `overloaded`, `rate limit`, `usage limit`, `quota`, `RESOURCE_EXHAUSTED`, …), it waits `--backoff` seconds (default 30, doubled each time) and tries again, at most `--retries` times (default 3). A retry resumes the session the harness reported, with a short continue prompt; when none was reported, it launches afresh. Any other failure is not retried.
5. It files the record from the run's final JSON (above) and stores the outcome as `outcome`: `recorded`, `rerun` or `review_failure`. The run is `complete` when a valid `REVIEW-<model>.md` for the commit under review exists afterwards, and the command exits 0; otherwise it is `incomplete`, with the reason (the capacity error after the last attempt, the harness's exit, a review failure, a rerun request, an invalid record, or a record for another commit), and the command exits 1. Exit 2: the harness cannot resume.

`--resume` continues the recorded session with the continue prompt instead of starting a fresh one. It is refused when the run file has no session, names another harness, or was for another commit: a session that reviewed an earlier commit starts a fresh review instead. `--json` prints the run record.

`review status` lists each run under the node (`RUN-opus.json: incomplete run by opus at <sha>, session <id>: <reason>`, marked `not the commit under review` when it is for an older commit), and in `--json` as `review_runs`, each with `current`. An incomplete run at the commit under review is also a problem naming the command to re-run. A record left from an older commit is never shown as the current verdict: it is listed only as a problem (`reviewed <sha>, not the current commit — re-review`); without a claim each record line says the commit it reviewed (`at <sha>, not evaluated`), and `review status` marks one that is not the commit under review `stale`.

## Project review lessons

A defect class that escaped one review should be checked by every later one. `constraints/review-lessons.md` lists them (`init project` writes it with a short header): each top-level bullet under `## Lessons` is one entry, a one-line rule, with optional `Example:` and `From:` sub-bullets. Every reviewer prompt (`specy-road prompt --role reviewer`, and so `review delegate`) includes the entries under **Project review lessons**; with no file or no entries it has no such section, and an unreadable file is named in the prompt instead.

`specy-road decisions add [<NODE_ID>] --kind lesson --summary "<one-line rule>" [--example "<text>"]` appends an entry at the end of `## Lessons` (creating the file from the bundled header when it is missing); `<NODE_ID>` records the leaf the defect escaped from. Line breaks in the rule or example are folded into one line. `specy-road decisions list --kind lesson` prints the entries in file order, or says the file does not exist. Commit the file like any other project file: a reviewer reads it from the checkout that builds its prompt.

## Implementation summary in the review packet

The packet's **Implementation summary** section reads `work/implementation-summary-<NODE_ID>.md` in this order: the copy committed at the reviewed commit, then the copy in the leaf's own worktree, then the working tree of the checkout running the command. The leaf worktree is the one `git worktree list` shows with the leaf's `feature/rm-<codename>` branch checked out, the same lookup `prompt --role reviewer` uses. When that worktree is the checkout running the command, the copy is the working-tree one. The section names which copy it used. The committed and working-tree labels are unchanged; the leaf worktree's label includes that file's path. When none of the copies exists, the missing line names every path that was checked. A summary without an `## Added` inventory is noted, not failed. A milestone packet is unchanged: its summary section says each leaf's summary was reviewed with that leaf.

## Changed paths in the review packet

The packet's **Changed paths** section lists every path the diff changes and marks each one outside the touch zones. Those zones, also named in the header, are the claim row's `touch_zones` plus the node's `touch_zones` as committed at the commit under review, read from git. A zone added to the node on the feature branch therefore counts when the packet is built from a checkout on the integration branch. When the node cannot be read at that commit, the claim row's zones (else the node's in the working tree) are used.

## Test integrity in the review packet

`specy-road review packet` inserts a **Test integrity** section immediately after **Changed paths**. It lists the same one-line findings as `specy-road integrity <NODE_ID>` (removed tests, removed test files, new skips, lost asserts, pytest-related config edits, new lint suppressions, widened baselines), or `_none_` when there are none. The section is computed from git objects only and is byte-identical for the same base and head commits. Reviewers use it to spot test weakening without running the CLI separately.

Two findings work for any language. `new-suppression: <path>:<line>` marks each line the leaf adds, in any file, that contains `noqa`, `type: ignore`, `pragma: no cover`, `pylint: disable`, `eslint-disable`, `@ts-ignore`, `@ts-expect-error` or `nolint` (any case); `<line>` is its number at the commit under review. `baseline-widened: <path> +<added lines>` names each file listed in `policy.ratchet_paths` (git-root-relative paths, read from the integration branch like the rest of the policy) that the leaf adds lines to; a leaf that only removes lines from it gets nothing. List there the baseline files a leaf should only shrink, such as clone, private-import, mutation or size baselines.
## Tests at risk

`specy-road impact <NODE_ID> [--ref REF]` prints, sorted and one per line, every Python test file (`test_*.py` or `*_test.py`) that imports, directly or through the repository's own modules at any depth, a module whose file changed between the merge base and REF. The import graph is built with `ast` over every `.py` file in the git tree at REF, parsed from its bytes so a coding cookie is honoured, with relative imports resolved and namespace packages followed. Paths are git-root relative, like `specy-road integrity`. A changed `conftest.py` makes the output the single line `ALL`. Otherwise a final `not analysed: <n> files` line counts the changed files that are not Python, plus any `.py` file at REF that does not parse. With `--zones` it starts from the modules under the node's touch zones at REF instead of the diff. It is advisory: it exits 0 whatever it lists and never decides a gate.

The executor prompt written at pickup has a **Tests at risk** section with the `--zones` list at the pickup commit (or `_none found_`), and `review packet` has a **Tests at risk** section after **Test integrity** with the diff list. Both show at most 50 paths, then a count of the rest; the packet's section is computed from git objects only and is byte-identical for the same base and head commits. Imports the static graph cannot see (a script run in a subprocess, `importlib` with a computed name) are not followed.

## The diff in the review packet

The packet's **Diff** section inlines whole files only, within two budgets: `--max-diff-lines` (default 1500) and `--max-diff-bytes` (default 200000), since a rebuilt minified bundle is a few very long lines that the line budget alone lets through. Files are inlined in diff order until one would pass either budget; it and every file after it are listed with their `+`/`-` counts and the bytes of their diff, and the full diff is written to `work/reviews/<NODE_ID>/DIFF.patch`. `0` lifts a budget.

A generated file is never inlined, whatever the budgets: one under `specy_road/pm_gantt_static/` (the packaged PM GUI bundle), one that a `.gitattributes` line marks `linguist-generated`, read at the commit under review, or a well-known lockfile (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`, `uv.lock`, `Cargo.lock`, `go.sum`, in any directory) with no `linguist-generated` entry there; `linguist-generated=false` opts a lockfile back in. It is listed the same way and marked `generated`, the packet says generated files are never inlined, and its diff is in `DIFF.patch`. A generated file uses up neither budget, so the files after it are still inlined. Review the source it is built from instead.

## The integrity gate

With `policy.integrity_gate: true` in `roadmap/orchestration.yaml` (default false), read from the integration branch like the rest of the policy, each `specy-road integrity` finding for the commit under review (against its merge base with the integration branch) is a gate problem unless its exact line is in the node's `planned_test_changes` **as committed on the integration branch**. `review status` lists each one as `integrity (undeclared): <finding>`, and `mark-implementation-reviewed --yes` and `finish-this-task` refuse while any remains. A declaration on the leaf branch does not count: the leaf approved before pickup is the waiver, so an executor cannot write one. A removal discovered mid-implementation is a `blocked_on` stop until the coordinator amends `planned_test_changes` on the integration branch; see [roadmap-authoring.md](roadmap-authoring.md). With the policy off or absent the gate ignores findings.

## Red-green evidence

A passing test proves little unless it would have failed without the change. With `policy.red_green: true` in `roadmap/orchestration.yaml` (default false), read from the integration branch like the rest of the policy, the tests under check are exactly the Python test functions (`test_*` in `test_*.py` or `*_test.py`, at module or class scope) whose source differs between the merge base and the commit under review, or that exist only at that commit.

`specy-road review red-green <NODE_ID> [--ref <branch or commit>]` runs each test under check by node id (`python -m pytest <path>::<name>`, one run per test, with the interpreter that runs specy-road, from the worktree's git root) twice: in a detached temporary worktree of the merge base with only the head's versions of the changed test files overlaid, and in a detached temporary worktree of the commit under review. Both worktrees are removed afterwards, so `git worktree list` ends as it began. It writes `work/reviews/<NODE_ID>/RED-GREEN.md`:

```yaml
---
commit: <full sha of the commit under review>
base: <full sha of the merge base>
tests:
  - {test: tests/test_x.py::test_new, base: fail, head: pass}
---
```

Each outcome is `pass`, `fail` (a failure in the call phase in pytest's JUnit XML) or `error` (a collection or setup error, or nothing ran: the node id was not found or every case skipped). A test the node lists in `planned_test_changes` (on the integration branch) as `preserve: <path>::<name>` must pass at base and at head; every other test under check must fail at base and pass at head. The command prints the same problems the gate would and exits 1 when there are any.

With the policy on, the gate adds `red-green: missing` when the file is absent or unreadable, `red-green: stale (<sha>)` when its `commit` is not the commit under review (re-run the command after every new commit), and otherwise one problem per test that breaks the rule: `not-green: <id>` when it does not pass at head (or, for a `preserve` test, at base), else `not-red: <id>` when it does not fail at base. The tests under check are computed again from git, so a test left out of the record is a problem too. A test that errors at base (for example, its module cannot import the function the leaf adds) is not red: only an assertion that fails in the call phase is evidence. With the policy off or absent the gate ignores red-green evidence. This checks test-first evidence; it does not tell executors to work test-first.
## Strong review for high-risk zones

Some zones (the review gate itself, review records, worker launches) deserve a stronger reviewer than the rest, whoever the coordinator happens to pick. `policy.strong_review` in `roadmap/orchestration.yaml` (default empty), read from the integration branch like the rest of the policy, lists them:

```yaml
policy:
  reviewers_required: 2
  reviewers_distinct_families: true
  strong_review:
    - zones: [specy_road/review_gate.py, specy_road/schemas/]
      require_one_of: [gpt-5.6-sol-medium, claude-opus-5-5-review]
```

Each item's `zones` are touch-zone paths or directory prefixes, and `require_one_of` names roster ids (`specy-road validate` refuses an id the roster does not have). An item applies to a leaf when one of the leaf's touch zones (its claim row's, the node's in the checkout running the command, and the node's as committed at the commit under review, so a zone the feature branch adds counts when the gate runs from the integration checkout) meets one of the item's zones: the same path, one a directory prefix of the other, or a glob zone matching the other; in a nested project either may be written from the git root or the project root. While an applicable item has no counted approval at the commit under review from a model it lists, the gate is not met, on top of `reviewers_required`: `review status`, `mark-implementation-reviewed` and `finish-this-task` name it as `strong_review[<n>] (zones: …): … need a counting approval from one of …, have none`. Only an approval the gate already counts satisfies an item, so a stale, ineligible or blocking record does not, and a substitute does only when its own id is listed. The interactive human approval closes the gate only when every unmet item lists `human`. While an item is unmet, each `review status` row that can still approve says whether its approval would satisfy it.

`specy-road orchestrate plan` lists, under each ready leaf, every item its touch zones meet as `strong review strong_review[<n>] (zones: …): one approval from …; can satisfy it: …`, where the reviewers that can satisfy it are the listed models that are rostered reviewers (or active substitutes), available, allowed the leaf's sensitivity, and not its executor. It picks the best-ranked of them first, whatever its family, and the rest of the reviewers as usual; an item none of them can satisfy makes the leaf unstaffable (exit 1). The `--json` form carries the same as `strong_review` on each assignment. Per-area quality scores (`Review-tally` trailers, the digest's "Quality by area" section) and opt-in `policy.quality_routing`: [orchestration-quality.md](orchestration-quality.md).
