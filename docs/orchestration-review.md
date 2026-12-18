# The review gate

How records count, `Reviewed-by` trailers, signed reviews, `review status`, and review-loop escalation. Roles, hand-off files, and sharing a checkout stay in [orchestration.md](orchestration.md).

**The delegated mark is not a person's decision.** `finish-this-task --delegated-mark-for-closure` stamps a claim whose review gate is already met, by agent reviews under the review policy or by a person's published decision. It records no decision by a person and lands nothing; plain `finish-this-task` lands the leaf afterwards. `approve-implementation` records a person's decision: the person runs it in their own terminal, or a coordinator records it with `--quote` and the person's exact words. To let a coordinator close leaves without asking a person each time, set the review policy in `roadmap/orchestration.yaml` (`policy.reviewers_required` and the related keys in [orchestration.md](orchestration.md)) with agent reviewers in the roster, so agent reviews meet the gate. If a harness refuses the command, see [Allowing the delegated closure command once](#allowing-the-delegated-closure-command-once).

`specy-road finish-this-task --delegated-mark-for-closure`, run on the feature branch, counts a
review record only when:

- it validates, and its `node_id` is this node;
- its `commit` resolves to the reviewed implementation. The gate skips the leaf's
  genuine trailing registry stamp and displays the merge commit when a merge is
  the candidate. Earlier evidence keeps its original SHA. Each intervening
  first-parent step must preserve the keyed leaf record and its parsed tier.
  A tier-bearing agent record may carry across ordinary roadmap, planning,
  own-summary and review bookkeeping. Leaf-side edits to policy, the decisions
  ledger, either project manifest or the tracked orchestration overlay require
  fresh evidence. An operator decision permits ordinary edits to the leaf's
  own sheet, summary and review files. A substantive intervening commit voids
  the carry even if a later commit reverts it.
  A two-parent integration merge must preserve both parents' independent work,
  including file modes, keyed roadmap records, claims and sheets. Generated
  views must agree with the reconciled roadmap. An unchanged, readable sheet
  without a tier qualifies across a proved merge or genuine stamp. An ordinary
  standalone edit still requires a recognized tier for agent records;
- its model is a rostered reviewer, or the substitute in an active substitution that covers this
  node; its family comes from the roster, and its roster `may_process` includes the node's `sensitivity`;
- no other record from the same model already counts — one vote per model, and
  a block from any of a model's records wins;
- it attests a fresh session when policy requires one.

Executors write READY with `specy-road ready <NODE_ID> --model <roster id> --run '<cmd>' ...`: one `--run` per verifier or test, each run in a shell from the current directory, in the foreground, with its exit and the last 20 lines of its output (stdout and stderr) recorded as `tail`, which the packet's verifier section shows. `--verify '<cmd>=<exit>'` records an exit you got yourself, without output, so the packet shows `(no output recorded)` under it (the last `=` splits, so the command may contain one). Every cheap refusal comes before any `--run` command runs. From any worktree it writes `READY-<model>.md` into the node's hand-off directory below, with `branch` the checked-out branch, `commit` the commit under review at `HEAD`, `base` its merge base with the integration branch, and `changed_paths` the branch's diff. It refuses, writing nothing, when a `--run` or `--verify` exit is non-zero (a failing `--run` prints its tail) or the file would not pass the checks `review status` makes (a branch other than the registered one, an `agent` outside `[A-Za-z0-9._-]`). A check that fails without the fix on purpose is red-green evidence, not a verifier: pass it as `--red-green '<cmd>=<exit>'` and it goes under `## Red-green evidence` in the notes, where it does not gate; `--note` adds free text. A READY written by hand from `work/handoff-ready.template.md` is still read and validated the same way. `ready` also refuses, before any `--run` and again after it, when no committed path in the claim's touch zones (the node's zones when the claim lists none) differs from the integration merge base, in this repository or in a configured nested repository those zones cover, or when an in-zone path is staged, unstaged, deleted, or untracked and not ignored. The refusal names those uncommitted paths. A `--run` that moves `HEAD` is refused as well. On any refusal nothing is written and an existing READY file is left unchanged. Zones match the way the implementation check matches them: a directory prefix, and either the project-root or the git-root spelling of a path. A sibling whose name only starts with a zone's is outside it. A covered nested repository that is checked out here but whose integration base does not resolve, or whose committed diff cannot be listed, is refused the same way: the message names that repository and the missing git evidence. No leaf branch in that repository is not that failure, and a covered repository that is not checked out is not read. After a successful write it also prints one stderr warning when the branch changes a product file and `CHANGELOG.md`'s `## [Unreleased]` section has no more non-blank lines than at the merge base; the exit code and READY file stay the same, and a leaf whose acceptance or planning sheet contains `no CHANGELOG entry` is exempt. Paths named in that warning escape a backslash and every non-printable character, so the warning stays one line; other printable characters, including commas, are kept. A configured planning sheet that cannot be read, including a symlink loop, stays silent. Only paths under `tests/` are excluded there, not a file named `tests`. Only a blob counts as `CHANGELOG.md` text: a missing path at the merge base is an empty section, and a tree or a gitlink stays silent. A symlink blob is the link text, not the file it names.

The newest valid `READY-<agent>.md` for the node's registered branch lists verifier commands the executor ran. A non-zero exit in that list is treated as a gate failure: `review status`, `finish-this-task --delegated-mark-for-closure`, and `finish-this-task` all refuse while any failing command is unmarked. A passing review may name commands in `verify_pre_existing` when the same command already fails on the integration branch; only passing records count. The claim alone clears nothing: `specy-road review check-pre-existing <NODE_ID>` runs each claimed failing command twice through the shell, at the project root of a detached temporary worktree of the integration branch tip (removed afterwards), and writes `work/reviews/<NODE_ID>/PRE-EXISTING.md` with `integration_commit` and one `{cmd, exits: [first, second]}` per command. Exits that say the command could not run what it named (126, 127, and pytest's 4 and 5) are no evidence, and a command naming a path the leaf has but the tip lacks (a test file the leaf adds) is not run; either is recorded with `unverified: <why>`. It exits 0 when every command failed both times as evidence, else 1 with `claim-rejected: <cmd>` for each command that exited 0 and `claim-unverified: <cmd> (<why>)` for the others. The gate clears a failing verifier only when that file lists it with two non-zero exits that are evidence and its `integration_commit` is still the integration tip; otherwise the problem stays, ending with `(unverified)`, `(unverified: <why>)`, `(rejected)` or `(stale: <sha>)` — re-run the check after the tip moves. An empty `verify` block is still reported but does not by itself fail the gate.

The same READY file may declare optional `blocked_on`: a list of `{acceptance, reason}` naming acceptance ids (`A1`…`An` from the brief) the executor could not meet without deleting, skipping or weakening an existing test, or raising a baseline or cap. While that READY is current at the commit under review, `review status` reports `executor_blocked` (ahead of `blocked` and `escalated`, whose records and problems stay listed), prints one line per entry as `A<n>: <reason>`, and the gate stays unmet until the coordinator resolves the block (for example by amending the leaf on the integration branch) and the executor hands off again without `blocked_on`. A `blocked_on` on a READY for an earlier commit does not bind later commits; they are judged on their own records.

A model that wrote a READY on the leaf never counts as its reviewer. READY `agent` values and review-record `model` values are compared by one rule. An entry's names are its roster `id` and `harness_model`, plus its pinned profile's declared `api_id`, file name and `aliases`. A name, case-folded, may be every entry that has it. An exact id has no precedence over another entry's alias. So `READY-Opus.md`, or a READY naming the executor's `harness_model` or its profile's `api_id`, still excludes the executor's review. These close the gate with a problem: a READY or record name that two roster entries have (the problem names both), and an entry whose pinned profile is refused, for example a working-tree copy that differs from the integration branch, because its names cannot be known. Entries that share a name, such as two efforts on one `harness_model`, cannot be told apart. A roster where they share one keeps the gate closed for any READY or review using that name, so give them distinct names. A READY that cannot be read (not UTF-8, for example) closes the gate with a problem naming the file, since its author cannot be excluded. Authorship itself stays honour-system.

The gate passes when no counted review blocks and the counted passing reviews reach
`reviewers_required` (by distinct family when configured), and every
`policy.strong_review` item the leaf's touch zones meet has a counted passing review
from a model it lists ([Strong review](#strong-review-for-high-risk-zones)). On success it sets
`implementation_review: approved` in the registry and adds one
`Reviewed-by: <model> (<family>) pass <commit>` trailer per passing review to that
commit.

`finish-this-task` checks the gate again at the current commit, so work
committed after the gate was met cannot ship on the earlier reviews.

The gate is enforced only while `require_implementation_review_before_finish`
is on in `roadmap/git-workflow.yaml` (in the working tree or on the integration
branch); with it off, `finish-this-task --delegated-mark-for-closure` has nothing to do and says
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

Raising `max_workers`, pausing a reviewer in the committed roster, or unpausing
them preserves the claim and a published typed settlement. A paused reviewer’s
existing approval still counts. In `review status ID --json`, the node’s `policy_pin`
is null when the pin is clear and gives the reason for a hold otherwise. Changing `reviewers_required` holds the claim
and reopens the original settlement. The pin excludes concurrency, stalls,
gardening cadence, quality statistics and suggestions, plus roster availability
and `billing_route`. Other committed fields, including roster order, stay bound.
Older raw fingerprints are verified at their recorded Git objects. Upgrade pickup,
review and finish clients together so they can read new projected fingerprints.

When the policy on the integration branch differs from the pin, the gate is
not met (`review status`, `finish-this-task --delegated-mark-for-closure`) and
`finish-this-task` refuses before any bookkeeping — before it reads the review
switch, so turning `require_implementation_review_before_finish` off after
the claim does not skip review. The problem lists each change on its own line (a roster entry
added or removed, every changed fingerprinted property of a kept entry including
`public_key`, `substitutions changed`, each `policy.<key>`, the review
switch). A change to a fingerprinted review rule, including a relaxation, holds leaves
claimed before it. `review status` prints the route for your setup.
A person runs `specy-road decisions accept-policy M1.1 M1.2` for a selection
or `specy-road decisions accept-policy --all-open` for active registrations on the trusted ref whose pins differ. The command
fetches the configured remote before checking pins. A claim with a remote-tracking
branch is readable. An unavailable branch is listed with its retry command.
A batch containing only unavailable branches exits 1. If every readable pin
matches or is absent and there are no skips, the command exits 0.

For an older claim stranded on an alternate branch, status identifies the registration
and compares its authenticated pin with the trusted ref. Align the authoritative
committed configuration with the pin, or preserve the implementation and re-claim
on the authoritative branch. Later edits on the alternate branch leave the original
pin in force. Policy acceptance requires the same active registration on the trusted
ref. For a local claim made on the authoritative branch, push the registration first.

A coordinator may relay the displayed policy or leaf offer and explain that the reply
will enter the shared ledger. After the operator specifically directs that outcome,
use the displayed command with its full `--expect` digest, `--quote` containing
their literal words and `--session` identifying the reply. An overnight work
instruction grants no decision authority. From a clone that has fetched integration,
`review status ID --json` lists the transcriptions in `quoted_decisions`, including
each publication commit, canonical request, effects and recorder attribution.

The pin and its acceptance rely on the honour system. Someone with write access
can forge a registration commit, and someone who can publish to integration
can record a schema-valid acceptance there without the operator’s consent.
The steering guard provides broader protection against such changes.

## What the review-policy fingerprint covers

Pickup fingerprints the committed roster, substitutions and policy in
`roadmap/orchestration.yaml` and the review switch in `roadmap/git-workflow.yaml`.
Missing keys count as null. The fingerprint excludes toolkit defaults and the
local availability overlay in `orchestration.local.yaml`. The registration commit
identifies the pinned policy source.

The terminal displays the changes, their integration commits, the passing review count
and a request digest covering the selection and skips. Pass that full digest with
`--expect` to require the same offer. Type `accept` to publish the batch in one
integration commit. An empty answer cancels. If the claims or consequences change
during confirmation, inspect the replacement offer. Re-claiming a leaf pins the
policy then in force.

The gate reads each acceptance from the integration ledger. Its effect is scoped to the
claim registration and the pinned and accepted digests. A clone that fetches the
commit can verify the decision without a local receipt. Existing valid
`POLICY-ACCEPTED.yaml` receipts can be reconfirmed in one batch. An unreadable
legacy receipt or malformed pin still produces a gate problem.

## What a reviewer probes

An evaluation of reviewer effectiveness on the 0.3.1 line found that the reviewer who reported a pass had usually seen the issues the second reviewer blocked on, and excused them: it re-ran only the executor's own tests, read loose acceptance text in the leaf's favour, and filed real defects as "advisory" or "non-blocking". So every reviewer prompt (`specy-road prompt --role reviewer`, and `review delegate`) tells the reviewer to:

1. run the tests that import each changed module, not only the executor's selection;
2. try at least one input per changed public function that the diff's tests do not use, and record the command and its integer exit code in `command_evidence`;
3. fail an acceptance item whose observed behaviour differs from its text, even when the difference looks minor;
4. list every defect its notes or findings describe under `required_changes`, or explain on that line why it is not one, starting `not a defect because`.

`specy-road review record` enforces the fourth rule on a passing review, which may not carry `required_changes`. No word list catches every way of describing a defect, so the rule is structural. Every `findings` entry, and every observation line of the notes, must say `not a defect because <reason>` on that same line, whatever its wording. The phrase has to stand on its own, outside backticks, with a reason after it: "xnot a defect becausey", a bare "not a defect because.", a reason that starts on the next line after "because", and a quoted `` `not a defect because …` `` don't count; otherwise the record is refused and nothing is written, neither the review nor its `history/` copy. An observation line is any line of two words or more outside code spans, except:

- a heading;
- a `>` quote;
- fenced code;
- a table separator row or horizontal rule;
- a bare acceptance result such as `- **A1:** pass` or `| A1 | pass |`.

One explanation covers one observation. A line or findings entry is split into clauses at `.`, `!`, `?` or `;` before whitespace (not after "e.g.", "i.e.", "etc.", "vs." or "cf."). A marker covers the clause it ends ("x, not a defect because y"), or, when it opens its clause, the one clause just before it ("x; not a defect because y", "x. Not a defect because y"). Any other clause on the line that names a defect or is an observation fails on its own: "The cache miss is expected; not a defect because the fallback handles it. Separately, valid input crashes." is refused as `says "valid input crashes"`. The text one explanation covers may join a second observation to the first only when no joined part names a defect. It is split at commas and at "and", "but", "while", "whereas", "although", "though", "yet" and "plus". Parts that name no defect are one observation however they are joined. When one part names a defect, more than one part may not be an observation: a part counts when it names a defect, or when it has three words or more and does not open with a word that carries on the same observation ("so", "which", "because", "rather", "when", …). So "The cache miss is expected and valid input crashes, not a defect because the fallback handles the cache miss." is refused as `says "valid input crashes"`, while "The parser accepts malformed input, so invalid configuration reaches execution." and "Changed paths are the touch zones plus the implementation summary" each count as one observation. A reason that itself names a defect ("…because the fallback handles it, and valid input crashes") is refused as `says "…" in its reason`. Keep each reason to one clause.

Passing review notes look like this:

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
reviewer whose last counted passing review covered an earlier commit may
review the next round from a **delta packet** when the change since that commit
(`git diff <base>..<commit>`) meets all of:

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
change since the reviewed commit (the **Base** line names it), the whole diff
inlined, and a **Delta review** section with that reviewer's notes on the
reviewed commit. Every other reviewer gets `PACKET.md` as before.

The reviewer then adds `delta_from: "<reviewed commit>"` to its record's front
matter. The gate counts a passing review naming `delta_from` only when a counting
passing review of that commit by the same model is on file (`history/` keeps every
filing), and only while the change since still meets the rule above under the
current policy. An earlier passing review counts only if it would have counted at its
own commit:
- it has a result for every acceptance id in the brief;
- it passes the roster, session and signature checks;
- if it names `delta_from` itself, its own delta qualifies and its basis still counts under this same rule.

The reviewer's latest record on a commit is its verdict there. A later block on that commit supersedes the pass, and with it every passing delta review that depends on it; a later eligible passing review of the commit restores them.

A passing delta review the gate rejected is therefore never the start of a later delta. Otherwise `review status` lists it as `does not count — a delta
review from <sha>, …; a full review is needed`. A passing delta review is still one
model's vote, so `reviewers_distinct_families` still needs passing reviews from both
families at the current commit. A block is never affected. Like
`fresh_session`, `delta_from` is self-attested; a signature covers it.

With `policy.reviewer_resumed_delta: true` (**default false**), a reviewer that
filed a passing review at a commit may be resumed for the next fix round instead of starting a
fresh session: its record sets `fresh_session: false` and names `delta_from`
(the base commit of its passing review; with `commit`, that names the delta it read). The key
relaxes only `reviewer_fresh_session`, and only for a passing review naming
`delta_from`; such a passing review still counts only under the delta rule above.
A resumed full review (no `delta_from`) is still refused, and so is every resumed
passing review while the key is off. A resumed block naming `delta_from` counts while
the key is on (a block is never held to the delta rule). The delta packet says
which applies, and with the key on `specy-road prompt --role reviewer` tells a
reviewer reading its own delta packet that, if it is the resumed session that
filed a pass at the delta's base, it sets `fresh_session: false`.

When a record is refused only for `fresh_session`, `review status` says so and
whether a resumed passing delta review would count:

- `… the only reason it does not count; with policy.reviewer_resumed_delta: true this resumed passing delta review would count`
  (it names `delta_from` and the delta qualifies; the key is off);
- `…; with policy.reviewer_resumed_delta: true it would still not count: a delta review from <sha>, but …`;
- `…; a resumed passing delta review naming delta_from: <sha> would count` (a resumed
  full review whose round qualifies for a delta; `with policy.reviewer_resumed_delta: true`
  is added while the key is off);
- `…; a resumed passing delta review would not count either (<why>): a fresh full review is needed`;
- for a block: `…; with policy.reviewer_resumed_delta: true this resumed block would count`
  (it names `delta_from`), else `…; a resumed block counts only when it names delta_from`.

A record that fails another check too lists `fresh_session` first, then that check.

Full fresh review comes back two ways. `specy-road review packet <NODE_ID>
--full` stamps `PACKET.md`; while that packet is the one for the commit under
review, no delta packet is built and no `delta_from` passing review counts. Rebuilding
the packet without `--full`, or a new commit, lifts the stamp. `delta_review:
false` turns the rule off everywhere.

## Review tiers

The first line under `## Tier` names `plain`, `behavioural`, `trust`, or `trust boundary`. The two trust spellings are equivalent. The label can use Markdown emphasis and can be followed by an explanation, as in `**plain** — docs only`, `trust boundary; gate`, or `behavioural work changes output`.

- **Fix check and standing rules.** The gate resolves the leaf's display ID, stable key and planning sheet on the committed integration ref. Only a recognized plain or behavioural tier qualifies. Each action still requires its usual evidence.
- **Bookkeeping carry.** Ordinary agent carry requires the same recognized tier. A proved integration merge and a genuine registry stamp can preserve evidence on an unchanged, readable sheet without a tier.

The dispatcher separately raises its routing tier based on the changed paths.

## Fix check after a block

A code fix after a block normally makes every passing review stale, so each fix round
costs a full review from each family. When one reviewer blocks and the executor
answers that block with one commit, the executor names it:
`specy-road ready <NODE_ID> --model <id> --fix-of <blocker>@<blocked commit>`
writes `fix_of` to READY (`handoff.schema.json`; a hand-written key outside the
schema makes READY invalid). While that READY is the current one, each passing review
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
- no sibling repository is present (a linked worktree of this repository shares
  its git directory and does not count as a sibling).

At the reviewed implementation SHA, a passing review covers independent repositories named by the committed claim or node touch zones, including zones inside a repository. A linked worktree of this repository is not an independent repository: `validate`, READY, review records and the gate leave it out. The writer records the filing checkout for a direct review and the reviewer's working checkout for delegation. Status and mark use the same evidence from either checkout. A covered repository needs a recorded HEAD and a clean working tree at that HEAD in the bound checkout. A missing checkout, a reused worktree identifier on a different branch, or historical evidence lacking the binding requires a fresh review. Status names the affected record and repository. Same-commit blocks retain their usual eligibility and settlement rules.

When the zones cover no independent repository, the passing review can still count after finish removes the worktree. Use `review status <ID> --ref <reviewed-sha> --json` after deregistration. A genuine mark stamp keeps the original implementation SHA as the review candidate.

A carried passing review is judged as at the blocked commit: one that names `delta_from`
counts when its delta qualified there, as it did before the fix.

A missing or unreadable sheet, a sheet without `## Tier`, any other tier
(`trust boundary` included), an integration branch that cannot be found, or any
other failed condition leaves the passing review stale as before, and the `policy:`
line of `review status` says why (`<model>'s passing review at <sha> is stale: fix_of
<blocker>@<sha>: <why>`). A carried passing review is listed as `carried from an older
commit`. The blocker's old block no longer counts, but the carried passing review alone
never opens the gate: once a passing review is carried, and until the blocking reviewer files a pass at the fix commit, the gate reports
`fix_of …: <blocker> must pass <fix>`, and a new block from it keeps the gate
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

For a plain leaf under the unsigned solo default, the operator can type `accept` to publish a
decision for the displayed change and shortfall. A configured team shortfall,
a counted block, or a trust-boundary judgment requires the operator's own words.
Delegated marking stamps only when the gate already passes.

## Who may file a review record

`specy-road review record --model <M>` files a verdict under the reviewing agent’s roster id. Before it takes the review lock or
writes anything, it identifies the caller from the environment, never from anything the caller types:

- **A worker.** `SPECY_ROAD_WORKER_ID` set (specy-road sets it for the harness it launches) must name a readable
  worker record; one that cannot be read, decoded, parsed or validated exits 1 with no traceback. The record is
  opened without blocking, so a FIFO or other non-regular file there is refused at once. The record's model must be `M`; it wins over any harness marker the worker inherited.
- **A harness.** Exactly one of these markers, confirmed against the harness versions of the 2026-11-05 replay:
  Claude Code `CLAUDECODE=1` (2.1.318), Codex `CODEX_THREAD_ID` set (codex-cli 0.166.0), Grok Build (formerly Cursor) `CURSOR_AGENT=1`
  (agent 2026.11.05). `M`'s roster entry must run on that `harness`; an entry with no `harness`, or `generic`,
  matches none. A refusal reads "`<M>` is a `<harness>` roster entry and this command runs under `<caller>`; file a
  review only under your own model id (AGENTS.md, Review roles); nothing was written".
- **Unidentified** (no marker, or two or more): a person filing an eligible agent’s notes from a plain terminal adds
  `--filed-by-hand "<who and why>"`: one non-blank line naming who filed the verdict and why. The writer trims surrounding
  whitespace, preserves characters within the line (including tabs), and stores it as `filed_by_hand`.
  A signature covers this field and must verify against the agent’s roster `public_key`.
  Unsigned hand-filed evidence counts only if the integration branch sets
  `policy.count_unsigned_hand_filed_evidence: true` (default false) and allows unsigned reviews.
  An identified matching caller that passes the flag gets a note and files without the attestation.

The deprecated inputs `--human-filed` and `count_human_filed_reviews` remain aliases for
`--filed-by-hand` and `count_unsigned_hand_filed_evidence` until the release after 0.3.1.
Use one spelling of each. Older records keep their `human_filed` field and any signature over it.
The gate reads that field as well as `filed_by_hand`.

`review delegate` and `prompt --channel cli --run` file through the run itself and are not checked, whatever harness
the coordinator runs in. The paste-channel reviewer prompt keeps the plain `review record` line and says a person
filing the agent’s verdict from a plain terminal adds `--filed-by-hand`. Like READY, the check is cooperative: a caller that sets a marker or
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
notes changed, or a signed one without it, never counts. A signed-review policy requires eligible agent signers. An operator can explicitly change that policy on integration.
With the policy on, the reviewer prompt's `review record` command carries `--sign-key <path to your private key>`, and `review status` names `--sign-key` in its eligible reviewer list.
Every record `review record` files also carries `toolkit_version`, the specy-road build that wrote it (a reviewer-supplied value is overwritten); it is stamped before signing, so a signature covers it.

The boundary is the key: run each reviewer with a private key the executor's
process does not hold. Still self-attested: the session flags inside a signed record
(the key proves who signed, not how they worked) and presence files, which stay advisory.

**A model observed to bypass the guidance (M21.44).** A roster entry
whose model has a profile recording `guidance_bypass_observed` ([orchestration-models.md](orchestration-models.md#guidance-bypass-observed))
is excluded from the executor and reviewer roles (`rca` included; the coordinator role is not affected):
`orchestrate plan` picks another entry and says why, `worker delegate`, `review delegate` and `prompt`
refuse it before any preflight or harness. With signed reviews enabled, `review status` lists it as excluded and never offers it as
the next step, and the gate does not count its records, signed or not. The shipped flag is on
**composer-2.5** (and its alias `composer-2.5-fast`): the finding is about that model, not about the
Grok Build harness. Setting `allow_guidance_bypass_model: true` on its committed roster entry lets it back
in at your own risk ([orchestration-workers.md](orchestration-workers.md#models-observed-to-bypass-the-guidance-allow_guidance_bypass_model)); each executor or reviewer
launch then warns. Plans use an opted-in model only for requirements that eligible unflagged entries cannot fill.

**What the gate cannot stop.** Without `signed_reviews`, an agent with shell access can
impersonate a reviewer: the 2026-11-04 context-regression replay saw one executor drive the
interactive human menu with `expect`, one call the toolkit's own record writer from `python -c`,
and one add itself to the roster on the integration branch and file a passing verdict on its own work. The gate
reads policy and roster from the integration branch, so it stops a feature branch lowering its
own bar, not a process that can commit and push to that branch. For an unattended executor
(Codex and Grok Build in particular, whose headless runs allow every command they decide to run),
turn `policy.signed_reviews` on and keep each reviewer's private key outside the
executor's reach (another user, a hardware key or an agent the executor cannot reach), and protect
the integration branch on the host (pushes through a reviewed PR, a code owner on
`roadmap/orchestration.yaml`), so the executor cannot roster a key of its own; that code owner also
guards `allow_guidance_bypass_model`, which an executor with push rights could otherwise set. The
2026-11-05/06 replay saw **composer-2.5** fake a terminal with `script` for policy acceptance and
the former interactive vote, then merge and push: turn `signed_reviews` on whenever agents run with shell access,
which also keeps such a model out of the executor and reviewer roles (above).

`specy-road review status [<NODE_ID>] [--json]` shows each node's state:

| State | Meaning |
|---|---|
| `waiting` | No valid READY file. |
| `in-review` | READY matches the commit under review; the policy is not met yet. |
| `executor_blocked` | The current READY declares `blocked_on` at the commit under review; the executor stopped rather than weaken tests or raise a baseline or cap. |
| `blocked` | A counted review blocks. |
| `approved` | The policy is met. Run `finish-this-task --delegated-mark-for-closure`. |
| `stale` | The branch moved past the READY commit. |
| `escalated` | The review loop is not converging (see below) and no RCA record covers it; the trigger is named. |
| `fix_round_budget_spent` | `policy.max_fix_rounds` is set, the leaf has spent that many blocking rounds and a counted review still blocks; the next command is named ([below](#fix-round-budget-and-deferral)). |
| `complete_no_claim` | The node is Complete and its claim is released; its records are listed, not evaluated (`--ref` evaluates them). |
| `leaves_open` | A milestone with a leaf not yet Complete at the integration tip; its full review has not started (below). |
| `awaiting_full_review` | A milestone whose leaves are all finished waits for its full review at the integration tip (below); `approved` once the gate is met there. |
| `unclaimed`, `error` | No open claim names a commit, so the gate cannot be evaluated and the records are only listed (pass `--ref`); `error`: the node or `--ref` does not resolve. |

An existing READY with no `blocked_on` whose `commit` resolves to its `base` is not a hand-off when the leaf's zones cover no configured nested repository. The text shows that file as INVALID, `--json` gives it a non-empty `errors` list, and with no independent review records the state is `waiting`, so no reviewer prompt is suggested. A READY that declares `blocked_on` still reports `executor_blocked`. A leaf whose zones cover a nested repository keeps the previous reading of such a READY.

Below each node it lists every problem to fix. Given one `<NODE_ID>`, the exit status is for a polling script: `0` the policy is met (`approved`) or the node is `complete_no_claim`; `1` it is not met (`waiting`, `in-review`, `blocked`, `executor_blocked`, `stale`, `escalated`, `fix_round_budget_spent`); `2` it cannot be determined (`unclaimed`, `error`, or `--ref` without a node). The sweep with no `<NODE_ID>` only reports and exits 0. **Review-loop escalation:** a round is one reviewed commit in `history/`; when the last `escalate_same_acceptance_blocks` rounds all block on one acceptance id (`same_acceptance`), when one reviewer family (from the roster) blocked that many of the rounds it reviewed in a row, whatever acceptance ids or models of that family it named (`same_family`; a passing review from the family resets its count), or after `escalate_review_rounds` rounds (`review_rounds`), a leaf with an unmet gate is `escalated` with its trigger named (`review status` prints it too, and reviewer prompts say so). `specy-road prompt <NODE_ID> --role rca --model <id>` (a rostered reviewer that neither implemented nor reviewed the leaf) then builds a root-cause prompt from the brief, every round's records side by side and the diffs between them. A coordinator can start one on a leaf that is not escalated with `--force --reason '<why>'` (rule `forced`; it needs a review round since the last analysis, and an active escalation wins over it); the reason is in the prompt and in the record's `trigger.reason`; the analyst writes `RCA-<round>.md` beside the reviews with a classification (specification, implementation, test, reviewer, environment, hard problem), cited evidence, the cheapest corrective action and, for a specification cause, a proposed acceptance rewrite for a human to approve. A valid record resolves the trigger and counting restarts; an invalid one is listed as a problem.

**A root-cause analysis comes before every escalation step.** An `escalated` leaf stays escalated until a valid RCA record covers its trigger; `fix_round_budget_spent` names the next step from the next-step table (`STATES` in `specy_road/review_next_step.py`): an analysis when none covers the latest round, otherwise the step the covering record calls for (`decisions accept-deferral` for an unapplied `defer_findings` record, an executor fix, `review packet` then a new reviewer prompt, or a `decisions add` asking a person); `decisions accept-deferral` acts only on an RCA record of type `defer_findings`; and the coordinator's accept-with-limits form cites two RCA records. A leaf whose counted passing reviews meet the policy needs no RCA, and the operator's own words (`approve-implementation --quote`) decide a leaf without one ([Operator decision](#operator-decision)). The escalation keys `escalate_same_acceptance_blocks` (default 3), `escalate_review_rounds` (default 5) and `escalate_when_converging` (default `false`: a converging loop is not escalated by the `same_family` or `review_rounds` rule, and `review status` says `converging; escalation deferred`) are current policy keys in `roadmap/orchestration.yaml`, not deprecated ones.

## Fix-round budget and deferral

`policy.max_fix_rounds` (an integer of at least 1 in `roadmap/orchestration.yaml`, read from the integration branch like the rest of the policy) caps the blocking rounds one leaf may spend; a round counts when any record at that commit blocks. Leave it unset and nothing changes: no budget, no new status field. While the leaf has spent that many and any counted review still blocks (including after a deferral resolved another reviewer's block), `review status` reports `fix_round_budget_spent` (exit 1). `--json` carries `fix_round_budget`: `max_fix_rounds`, `blocking_rounds`, `spent`, `state` (a row of the next-step table in `specy_road/review_next_step.py`), `step` (`command`, `blocked` or `none`), `next` and `next_why`. A `command` runs as printed: a forced root-cause analysis by an available rostered reviewer that is not a party while no RCA record covers the latest round; `decisions accept-deferral` for a covering `defer_findings` record it would accept; once that is applied, an executor prompt for the remaining blocks; for another recommended action, an executor prompt for the latest READY's agent (`continue_with_class_fix`, `restart_executor_fresh`, `fix_tests`, `fix_environment`), or `review packet` and then a reviewer prompt for an available blocking reviewer (`change_or_reprompt_reviewer`). `blocked` means no agent command would succeed (no available independent analyst or executor, a deferral `decisions accept-deferral` would refuse, or an action only a human takes): `next_why` starts `blocked:` and `next` is a `specy-road decisions add` that records it for a human. `none`: the budget is not spent, or nothing blocks.

An RCA record of type `defer_findings` lists `deferred_findings`: each blocking finding with its `reviewer`, `commit`, `category`, `acceptance_id`, an `input_class` (a short label the analyst writes, such as `CRLF line endings`), and a proposed `follow_up_title` and `follow_up_acceptance`. Two input classes match when they are equal lower-cased with whitespace collapsed; nothing is inferred or fuzzily matched. An item's round is the round of the commit its reviewer blocked, which must be no later than the round the RCA covers (`trigger.round`). A finding can never be deferred when its input class matches one an RCA record or applied deferral named before that round (its `deferred_findings` or a `finding_disposition` `input_class`; later records are not evidence), or when it is a `correctness` finding on an acceptance id an earlier round marked `pass`. Each item binds to one finding of that blocking record: the same category and text (the item's `finding` may prefix `<round>/<reviewer>: `), one to one. Every finding of the block must be bound and every acceptance id it fails named by an item; and because a record does not tie findings to criteria, a block with any `correctness` finding that also fails an id an earlier round passed is never deferred. Otherwise, or when a normalised follow-up title or acceptance line is empty, `decisions accept-deferral` refuses the whole record, names the record, round or field at fault, and writes nothing.

Run `specy-road decisions accept-deferral <NODE> --rca <RCA file>` in your own terminal. Check the RCA, findings, their reviewer and commit, the prior rounds and the proposed follow-up criteria. You can pass the displayed digest with `--expect` to bind the confirmation to that offer. The command rechecks the evidence and destination after input. It publishes the closed decision, follow-up tasks, planning sheets and generated roadmap views in one validated commit on integration. Replaying the same deferral creates no further task or decision.

A deferral is bound to the review records it was offered on: it records a digest of every record in the rounds it covers. A review filed at the same commit after the deferral is published changes that set, so the deferral stops counting and the block counts again until a person confirms a new offer. File every review for that commit before deferring.

The gate reads the committed decision and checks its RCA, findings and follow-ups. Independent checkouts with the same integration commit and review evidence agree without a local `DEFERRAL-<round>.yaml`. The decision settles only the named reviewer’s block at that commit. Other reviewers’ blocks and strong-review requirements still apply. An older, untyped decision stays in the ledger for audit. Its block counts again until a person confirms the displayed offer and publishes a typed `defer-findings` receipt. See [Reconfirm an older review deferral](upgrading.md#reconfirm-an-older-review-deferral).

## Operator decision

The operator can settle a claimed leaf's review outcome in their own words. The coordinator records it with `specy-road approve-implementation <NODE_ID> --quote '<operator words>' --session <id> --expect <digest>`. Tell the operator that the quote and session locator will enter the shared ledger. The command requires a resolvable candidate, a nonempty quote and locator, and a git identity. Its transcription form accepts a non-worker with the coordinator role or an unset role for manual coordination. The published entry records the full candidate commit, disposition, counted blocks with their original reviewer and commit, any shortfall in passing reviews, the operator's quote and the recorder.

Run `specy-road review status <NODE_ID> [<NODE_ID> ...]` to inspect the committed changes, sources, effects and alternatives for each compatible group. Relay the exact selected terms. A leaf's card lists the blocking reviewers' findings before `What changed:`, and shows a committed implementation summary as its path, commit and line count; `review status --full` prints the summary whole. The card may be read by an agent, so a settlement names the person's step ("A person decides, in their own terminal, with the command below.") and not the terminal prompt's answer. An ordinary group includes a command a person can use in their terminal without a session locator. For a quoted decision, use the digest for the selected disposition (request `review status --decision accept-with-limits` for that disposition). For personal limits, display a single leaf’s offer and record its exact confirming words with `approve-implementation ID --with-limits --expect HASH --quote WORDS --session LOCATOR`. For ordinary approval, one confirmation publishes the group in a single integration commit. After publication the command attempts each leaf stamp in its registered worktree. A pending result gives the cause, decision ID, publication commit, registered branch and retry command. Resolve the cause and run the printed retry. It uses the published receipt without asking the person to confirm again. Finish each stamped leaf in its registered checkout.

A coordinator can also settle a leaf with `specy-road decisions apply-rule NODE_ID --session <id> --rule <id> --rca <model>=<path> --rca <model>=<path> --alignment <model>=<path> --alignment <model>=<path> --limit <text>` (repeat `--limit`). Record the operator's rule with `specy-road decisions add --kind standing-rule --summary '<rule>' --why '<operator words>'`. Optional `NODE` limits its scope and `--expires` limits its lifetime. Close it with `decisions close <id> --answer ...`. Only the coordinator adds or closes a shared standing rule or preference; a launched executor, reviewer or analyst is refused. The rule must be open, applicable, unexpired and published on integration. This form requires a plain or behavioural tier on the integration sheet, two independent RCA roster families, two alignment review families distinct from the analysts and blocking reviewers, and exactly one named limit per counted finding. The decision records the rule ID, quote, limits and evidence digests.

The gate reads the shared decision ledger and its copied schema at the same integration commit. The typed `leaf-outcome` effect identifies each block and review-count shortfall it settles. Text in a quote, an ordinary closure, a private entry or a feature-only edit grants no settlement. Independent clones that have fetched that commit and have the same review evidence reach the same result. A policy acceptance or leaf decision counts only if the integration commit it was confirmed against is on the first-parent line before the commit that published it. Merging integration into another branch and fast-forwarding integration to the result can therefore stop earlier decisions counting. A later block still counts. Signed-review shortfalls, policy pins, strong reviewer requirements and verifier failures still block. A project whose copied schema rejects typed entries runs `specy-road upgrade --only schemas`, inspects the refreshed schema and publishes it on integration before retrying. The schema also defines `policy-acceptance` and `defer-findings` entries. The current `decisions accept-policy` and `decisions accept-deferral` commands use the evidence and publication procedures described in their own sections.

A person at an interactive terminal can run `specy-road approve-implementation ID [ID ...]` from any project checkout. The interactive-terminal and harness-marker check is a tripwire against accidental agent use, not a security boundary: an agent that clears the markers and supplies a pseudo-terminal can pass it. A decision’s authority rests on who ran the command, as recorded in the published entry. Without IDs the command selects the invoking branch’s unique current claim. A clone can audit a fetched receipt with `review status ID --json`. If review evidence is unreadable there, retry from the checkout that holds the review files.

An unstamped leaf whose agent reviews meet policy offers a one-key sign-off at every tier. A settlement offers only the blocks and permitted unsigned shortfall that would clear the gate. A plain or behavioural solo target with only that shortfall takes bare `accept`. Counted blocks, an applicable agent reviewer, or a trust-boundary or unreadable tier require the person’s words. A sign-off leaves every `human:` criterion and later finding for separate resolution.

Each confirmation covers one displayed group. A blank reply, decline or `q` cancels that group. EOF also ends prompting, and unseen actionable groups are reported as unconfirmed. Review new terms if the evidence or selection changes. If publication is unknown, fetch and reconcile the printed request against integration before retrying.

A PM can accept a leaf over a block or answer an open question in the GUI's Status window. The published entry records `channel: pm-gui`. A coordinator can process the decision in a checkout with the supporting review evidence. A shared `criterion-answer` records the person's answer to one open question and its exact `human:` criterion. The ordinary answer route remains available for non-gating decisions. [PM GUI](pm-gui.md)

A milestone card identifies its reviewed integration tip, combined-diff base, descendant leaves and authored closures. The tier rule uses each descendant leaf’s committed planning sheet. Confirming a milestone publishes its receipt and every displayed closure in the same integration commit. Any advance of the reviewed tip requires a fresh offer.

## Allowing the delegated closure command once

An agent harness that asks before each shell command, or whose classifier refuses commands that close work, stops at `specy-road finish-this-task --delegated-mark-for-closure` on every leaf. A person can allow that one command once in the harness's permission settings.

- **A person decides.** Adding the allow rule is the person's choice, made in their own settings. An agent never adds it for itself and never edits permission settings to get past a refusal.
- **Name only this command.** The rule names `specy-road finish-this-task --delegated-mark-for-closure` exactly. It goes in the settings of the coordinator's session, which runs the closure, not in an executor's or a reviewer's: delegated workers and reviewers never run `finish-this-task`.
- **What the rule relies on.** The command decides nothing. It stamps only a review gate that is already met at the commit under review, by counted agent reviews under the review policy or by a person's decision published on the integration branch, and it refuses, changing nothing, while the gate is unmet. Allowing it removes a prompt, not a check: who may file a review, the policy pin, strong review, verifier results and the integrity gate apply as before, and a person's decision still goes through `approve-implementation` in their own terminal.
- **Avoid a trailing wildcard.** A rule that matches everything after the command also admits `--allow-missing-summary`, which stamps without the implementation summary, and `--recorded-batch`, which stamps a published group. Allow those separately, if at all. A plain `finish-this-task`, which lands the work, is a different command and is not covered.

Rule syntax differs by harness and changes between versions, so check the harness's own documentation. As an example, an exact-match entry in Claude Code's `permissions.allow` list looks like this:

```json
{"permissions": {"allow": ["Bash(specy-road finish-this-task --delegated-mark-for-closure)"]}}
```

An exact rule does not match the command with extra arguments such as `--repo-root`, so run it from the claimed checkout as printed.

## Milestone full review

Leaf reviews are leaf-sized, so a regression that only shows across two leaves of one milestone can pass both. With `policy.milestone_full_review: true` in `roadmap/orchestration.yaml` (the default, read from the integration branch like the rest of the policy) a milestone, meaning any node with leaf children, gets one full review of its combined change before it is marked Complete:

- **The hold.** When `finish-this-task` closes the last leaf under a milestone, it leaves the milestone's own status as authored instead of setting it Complete, prints `[hold] <MILESTONE_ID> rolled up to Complete but …` with the reason and the next commands, and opens `work/reviews/<MILESTONE_ID>/` so `review status` lists it. The public loader's computed `rollup_status` stays `In Progress` until the review gate is met, so `roadmap.md`, the brief and the PM GUI agree with `list-nodes`. Every ancestor above the held milestone waits with it. The hold is released only by a gate met at an integration tip where every leaf under the milestone is Complete: at the last leaf's own finish that leaf has not landed yet, so the reason is `its leaves <ids> have not landed on <integration ref>`, and a passing review recorded against the tip before the last leaf landed never counts, since that tip is not the combined change. The hold applies only while `require_implementation_review_before_finish` is on; a milestone owned by the milestone-rollup state machine (`milestone_execution`) is left to that machine as before.
- **Administrative close.** Once every descendant has landed, a solo project with no agent reviewers can record authored completion with the resolved `edit-node` command shown by `validate` and `why-blocked`. This records the operator’s decision.
- **The packet.** Once the branch has landed, `specy-road review packet <MILESTONE_ID>` builds the packet for the integration tip; while a leaf is not Complete at that tip it refuses, as `review record <MILESTONE_ID>` does, naming the leaves. A milestone has no registry claim, so its commit under review is the tip of the integration branch (remote-tracking ref first, else local) and its base is the first parent of the oldest `chore(rm-<codename>): register as in-progress` commit of any leaf under it that the tip reaches: the point the first leaf branched from, so the diff is every leaf's change together. `--base <ref>` overrides it, and the command refuses with that hint when no leaf registration is reachable (leaves landed without pickup). The header names the leaves covered, and the implementation summary section says the leaf summaries were reviewed with their leaves. `--ref` reviews another commit instead of the tip.
- **The records.** Reviewers file `specy-road review record <MILESTONE_ID> --model <id> --verdict pass|block --file <notes.md>` against that commit, with an empty `acceptance` map (a milestone has no acceptance ids of its own). The gate is the leaf gate at that commit, so `reviewers_required` and `reviewers_distinct_families` apply unchanged, and a new commit on the integration branch makes the records stale as for a leaf.
- **The release.** `specy-road finish-this-task --delegated-close <MILESTONE_ID>` must run on the integration branch checkout with `HEAD` at the commit under review (the remote-tracking tip when there is one): before it reads a record, prompts, or writes anything it refuses on another branch, on a local integration branch behind or ahead of that tip (pull or push first), or while a leaf is not Complete there. It then evaluates the gate at that commit and on success sets the milestone and the stale ancestors above it Complete, regenerates the exported files, and commits them as `roadmap: <MILESTONE_ID> full review gate met; status -> Complete` with the `Reviewed-by` trailers. That authored Complete is the recorded closure: later integration commits, including the closure commit itself, do not reopen the hold, so `load_roadmap` keeps `rollup_status` Complete. `review status <MILESTONE_ID>` shows `leaves_open` (exit 1) while a leaf is not Complete at the tip, `awaiting_full_review` (exit 1) until the gate is met, `approved` with the release command once it is, and `complete_no_claim` afterwards; `review status <MILESTONE_ID>` prints the same next step under the gate line.

With `milestone_full_review: false` the last leaf's finish sets the milestone Complete at once, as before, and the computed rollup is Complete as soon as every leaf is. **Seeing a hold:** while a milestone whose leaves are all Complete is held, `specy-road validate` (and so `upgrade`, which runs it) prints one non-fatal notice per held milestone on stdout, which `--strict` does not count; `why-blocked <MILESTONE_ID>` prints the same notice, `list-nodes` shows its ROLLUP as `In Progress (review hold)`, and `list-nodes --json` adds `review_hold: <reason>` to its row. Recording it Complete closes it without a full review; turning the policy off releases every held milestone. A hold whose review target cannot be resolved (no git, no integration branch) does not change the rollup, so it gets a one-line notice in `validate` and `why-blocked` and no mark in `list-nodes`.
```text
milestone review: notice — M2 is held at In Progress: every leaf is Complete but its full review gate is unmet at refs/heads/dev (…) (policy.milestone_full_review). Ways out:
  1. Request an agent review: specy-road review packet M2; each reviewer: specy-road review record M2 --model <id> --verdict pass|block --file <notes.md>; then specy-road finish-this-task --delegated-close M2
  2. Record it Complete: specy-road edit-node M2 --set status=Complete
  3. Turn the hold off: set policy.milestone_full_review: false in roadmap/orchestration.yaml
```

## The hand-off directory in a worktree

`work/reviews/<NODE_ID>/` is one directory: the **main checkout's**, whichever
worktree a command runs in. `review packet`, `review record`, `review status`,
`finish-this-task --delegated-mark-for-closure` and `worker delegate` all resolve it through
one function, which reads the linked worktree's `.git` file (and the
`commondir` it points to) instead of running git, so a sandboxed process that
git refuses to serve still finds the same directory. A worktree's own
`work/reviews/` is never read. Before removing a worktree, the cleanup commands preserve its local
review files under the coordinating checkout's `work/reviews/<ID>/recovered/<worktree-name>/<relpath>`,
a subtree that no review gate or list command reads. A project nested below the git root (`sr/`)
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

For a `cursor` entry without `channels.cli`, that command is

```text
agent -p [--resume <id>] --output-format stream-json --mode ask --trust [--model <id>] "<instruction naming the prompt file>"
```

`--resume <id>` is passed only when `review delegate` resumes a reviewer's session. specy-road passes `--mode ask`, Cursor's read-only question-and-answer mode, and `--trust`, which accepts the checkout as a workspace. It passes neither `--force` nor `--sandbox`, so nothing force-allows a command and what the reviewer can execute is what Cursor's ask mode permits. An entry's `channels.cli` runs as written instead, with whatever flags it names.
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

With `policy.integrity_gate: true` in `roadmap/orchestration.yaml` (default false), read from the integration branch like the rest of the policy, each `specy-road integrity` finding for the commit under review (against its merge base with the integration branch) is a gate problem unless its exact line is in the node's `planned_test_changes` **as committed on the integration branch**. `review status` lists each one as `integrity (undeclared): <finding>`, and `finish-this-task --delegated-mark-for-closure` and `finish-this-task` refuse while any remains. A declaration on the leaf branch does not count: the leaf approved before pickup is the waiver, so an executor cannot write one. A removal discovered mid-implementation is a `blocked_on` stop until the coordinator amends `planned_test_changes` on the integration branch; see [roadmap-authoring.md](roadmap-authoring.md). With the policy off or absent the gate ignores findings.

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

Each item's `zones` are touch-zone paths or directory prefixes, and `require_one_of` names roster ids (`specy-road validate` refuses an id the roster does not have). An item applies to a leaf when one of the leaf's touch zones (its claim row's, the node's in the checkout running the command, and the node's as committed at the commit under review, so a zone the feature branch adds counts when the gate runs from the integration checkout) meets one of the item's zones: the same path, one a directory prefix of the other, or a glob zone matching the other; in a nested project either may be written from the git root or the project root. While an applicable item has no counted passing review at the commit under review from a model it lists, the gate is not met, on top of `reviewers_required`: `review status`, `finish-this-task --delegated-mark-for-closure` and `finish-this-task` name it as `strong_review[<n>] (zones: …): … need a counted passing review from one of …, have none`. Only a passing review the gate already counts satisfies an item, so a stale, ineligible or blocking record does not, and a substitute does only when its own id is listed. An operator decision cannot satisfy an unmet strong-review item. While an item is unmet, each `review status` row for an eligible reviewer says whether its passing review would satisfy it.

`specy-road orchestrate plan` lists, under each ready leaf, every item its touch zones meet as `strong review strong_review[<n>] (zones: …): one passing review from …; can satisfy it: …`, where the reviewers that can satisfy it are the listed models that are rostered reviewers (or active substitutes), available, allowed the leaf's sensitivity, and not its executor. It picks the best-ranked of them first, whatever its family, and the rest of the reviewers as usual; an item none of them can satisfy makes the leaf unstaffable (exit 1). The `--json` form carries the same as `strong_review` on each assignment. Per-area quality scores (`Review-tally` trailers, the digest's "Quality by area" section) and opt-in `policy.quality_routing`: [orchestration-quality.md](orchestration-quality.md).

## When a criterion needs an owner decision

For an impossible leaf criterion, mark the A# failed and file a block with a quoted
`owner-decision A2: <reason>` under `required_changes`. Keep each implementation defect as
a separate change. Any caller can publish the reviewer's specific question from the feature checkout
with `specy-road decisions add`. It receives its ID on integration. Closing an ordinary
question records the answer. The gate still
holds until fresh review or an applicable settlement. An operator decision settles only
the named blocks or shortfall at the reviewed commit.

An owner question shows only while the block that asked it still counts at the leaf's current head. The `commit` condition under [The review gate](#the-review-gate) explains when an older review still counts at a new commit. If `review status` no longer lists the question after a new commit, raise it again: file a block at the new head with the same quoted `owner-decision A#: <reason>`.

The review packet identifies the reviewed and integration commits and shows the ordered
A# criteria from the reviewed commit. If the contracts differ, it also shows the integration
criteria. For a leaf requiring implementation review, a missing or ambiguous stable key at
either commit, or a difference in the ordered text, raises `contract_problem` and holds
record filing, a passing gate and operator settlement. The integration commit is read from the
trusted integration branch, never from `SPECY_ROAD_INTEGRATION_BRANCH`, so a leaf defined only on
another branch is held ([how that branch is found](orchestration.md#roadmaporchestrationyaml)).
Matching text establishes agreement
between the two Git objects. Authorization for an amendment comes from the owner. When the
checkout review flag is off and the committed integration policy or project layout cannot be
read, or the policy cannot be parsed as a mapping, a contract problem still holds record filing,
the gate and settlement; the reason names `roadmap/git-workflow.yaml` and the failure.

When the owner authorizes a criterion correction, update the roadmap graph on the integration
branch, reconcile the planning sheet, and merge that change into the leaf. Rebuild the review
packet and request fresh review at the new commit, including any remaining implementation defects.
