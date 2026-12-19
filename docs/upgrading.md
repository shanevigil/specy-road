# Upgrading specy-road

## Upgrade review participants before filing a pass

Upgrade every participating checkout that files reviews, evaluates the gate, marks
implementation reviewed or finishes a leaf **before the first new `pass` write**.
Include workers that write chore reviews directly to disk. Pause filing while
upgrading the participants and their toolkit installations. Resume once each
participant can read and count both positive spellings.

From the first new record, the writer selects `pass` before signing a positive
verdict. The live record, its history copy and new agent `Reviewed-by` trailers
use that spelling. Explicit `approve` input still files a `pass` and prints one
deprecation notice on stderr. The input alias remains available for at least
two releases or 12 months.
Historical `approve` evidence stays readable permanently. Leave its signed bytes,
history and existing trailers intact.

The public `reviews[].verdict` field immediately displays `pass` for either
positive spelling, including historical records. Update JSON consumers that
compare this field. The `approvals` count, `approved` gate state and human
`--decision approve` retain their existing meanings.

An older schema rejects a new `pass` record. Even if a reviewed commit supplies
a schema that accepts it, an older evaluator can miss the passing review.
Reverting an evaluator after new evidence exists can therefore reopen a gate
and prevent marking or finishing. Restore the upgraded evaluator before using
that checkout for a gate decision.

## Hand-filed agent evidence and the renamed policy key

A person's decision contributes zero agent votes: it settles a shortfall or a
block as a recorded decision and never fills a reviewer slot. When a person
files an eligible agent's notes with `review record --filed-by-hand` (was
`--human-filed`), that evidence counts only when it is signed or when the
integration branch sets `policy.count_unsigned_hand_filed_evidence: true`. New
records store `filed_by_hand`; records that carry the older `human_filed` field
are still read.

The policy key `count_human_filed_reviews` is now
`count_unsigned_hand_filed_evidence`; the old key is read until the release after
0.3.1 and `validate` prints a notice while it is present. Rename it only after
every checkout runs 0.3.1: a committed rename is a review-policy change, so each
claimed leaf then needs `specy-road decisions accept-policy`. A file that sets both
spellings is refused.

## Upgrade before filing classified command evidence

Upgrade participants that file, display or evaluate reviews before writing
`command_evidence` to a shared checkout. Older clients can reject the field or
apply the old rerun rule. Upgraded clients display historical `commands_rerun`
strings as legacy reviewer-reported evidence with execution unclassified.
Keep the original record and its signature intact. With the default
`policy.reviewer_reruns_required: false`, otherwise eligible records still count.
With strict reruns enabled, a passing review counts only if its record has a
classified execution, meaning an executed command with an integer exit code;
legacy `commands_rerun` strings never count as one, so a historical passing
review without a classified execution needs a fresh review at the same commit
with an executed command and its integer exit code.

## Reconfirm an older review deferral

An untyped rc6 deferral remains in the decision ledger for audit. Its active
block counts again. If the project still uses the rc6 schema, run
`specy-road upgrade` (a full upgrade refreshes the decisions schema with the
other schemas) or `specy-road upgrade --only schemas`, inspect the refreshed
schema and publish it on integration.

From a checkout holding the leaf's RCA and review records, run
`specy-road decisions accept-deferral <NODE> --rca <RCA file>` in your
terminal. Review the displayed findings and follow-ups before confirming.
A unique sibling with the matching parent, title and acceptance keeps its
ID and key. If an edit removed the exact match, the offer proposes a new
follow-up. Resolve multiple exact matches before retrying.

## Recover implementation summaries after rc6

With omitted or explicit `implementation_summary: commit`, rc6 could hide both
the active summary and its archive. Run `specy-road upgrade --dry-run` to preview
the repair, then `specy-road upgrade` and commit the repaired rules. The notice
names the two changed ignore patterns and counts the existing active and archived
summaries for the roadmap's current leaf ids that they make visible; add
`--verbose` to list the paths. Run
`specy-road validate` for any remaining user rule. Use the Git-root-relative
path, including the project prefix (for example `sr/`). A preview probes exact
paths even when the ignored files are absent from its temporary copy.

- If `git ls-files -- <exact-path>` lists the summary, it needs no re-add.
- For an existing untracked copy you want to retain, run `git add -- <exact-path>`
  after repairing the rules, then commit it before review.
- For an already-finished leaf, look for a never-committed copy in the main checkout's
  `work/reviews/<ID>/implementation-summary-<ID>.md` under the project root.
  For a formerly tracked copy, read it with `git show <feature-commit>:<exact-path>`.
  Restore the selected bytes to the intended active or archived path, then add and commit it.

### Why the summary notice repeats

`specy-road upgrade` runs `validate`, and `validate` prints the
`implementation_summary is commit` notice on every run while that setting
(also the value when it is omitted) meets a `.gitignore` rule that ignores
summaries. Under `commit`, the managed block holds exceptions for
`work/implementation-summary-*.md` and `work/done/` beside its default `work/*`
ignore, so once `upgrade` has written the block the default rule no longer hides
summaries. A notice that still repeats names another rule: a `work/*`-style line
of your own after the managed block, a nested `.gitignore`, or
`.git/info/exclude`. It repeats until the setting and the rules agree: set
`implementation_summary: local` to keep summaries uncommitted, or change the rule
the notice names.

## Re-review in-flight leaves that cover a sibling repository

A sibling repository is an independent git repository under the project root.
When a leaf's touch zones cover one, a passing review counts only if its record
names the checkout the reviewer read and the sibling's HEAD there. Passing
records filed by an older version lack that binding. After upgrading, each
leaf still in flight whose zones cover a sibling repository needs a fresh
review, run from a checkout that contains the sibling.
`specy-road review status <ID>` names the record, the sibling path and the
cause. A leaf whose zones cover no sibling repository keeps its reviews
([review rules](orchestration-review.md)).

## Agent quickstart

**Use this doc when:** you upgrade a consumer repo and need to know where your own `AGENTS.md` text goes now that specy-road's rules live in `.specyrd/AGENTS.md`, want to try a version before installing it, or cannot tell which install you have.
**Not for:** the upgrade commands themselves ([`install-and-usage.md`](install-and-usage.md#keeping-a-consumer-repo-current-after-an-upgrade)) or which launcher is first on `PATH` ([`install-and-usage.md`](install-and-usage.md#which-install-is-running)).

**Must know without reading on:**
- Repository-specific specy-road policy goes in `.specyrd/AGENTS.team.md`, project rules stay in your root `AGENTS.md`, and copies of specy-road's generic mechanics can be deleted. Keep anything you are unsure about. Never edit inside the managed-block markers.
- Preview a version in a scratch virtualenv and run that venv's `specy-road upgrade --dry-run --repo-root <repo>`; delete the venv afterwards.
- `pip show specy-road` names the installed version even for 0.1.x, which has no `--version`; `pipx list` and `uv tool list` do the same for those tools.

---

## Migrating to the split rules files

Since the split, specy-road writes its full rule set to `.specyrd/AGENTS.md` (rewritten whole by every `upgrade`), keeps a short managed stub in your `AGENTS.md`, and creates `.specyrd/AGENTS.team.md` once for your team's own specy-road instructions ([agent rules](install-and-usage.md#agent-rules-agentsmd-and-specyrd)). `upgrade` touches only the text inside the markers. Text you wrote outside them stays where it is until you move it. Sort it like this:

| Kind of text in your `AGENTS.md` | Where it goes | Example |
| -------------------------------- | ------------- | ------- |
| Repository-specific specy-road policy: how *this* repo uses the toolkit | Move to `.specyrd/AGENTS.team.md` | "Our integration branch is `dev`; leaves under M4 need passing reviews from two agent families before finish." |
| Project rules: build, test, style, domain, architecture | Stay in the root `AGENTS.md` | "Run `make test` before committing; money amounts are integer cents." |
| Generic specy-road mechanics, which `.specyrd/AGENTS.md` now holds: the load order, pickup, finish, review steps | Delete | "Run `specy-road do-next-available-task` to claim a leaf, then `finish-this-task` when done." |

- **Keep it when unsure.** A duplicated line costs a few lines of context; a deleted project rule is lost. Compare against `.specyrd/AGENTS.md` and delete only what it already says.
- **Never edit inside the markers.** Text between the `>>> specy-road managed block <<<` markers is replaced on every `upgrade`; anything you add there is lost (`git diff` shows it after the upgrade).
- `.specyrd/AGENTS.team.md` adds to specy-road's rules and never relaxes them; a team rule that conflicts with `.specyrd/AGENTS.md` makes an agent stop and ask.
- `.specyrd/AGENTS.local.md` (gitignored) is for your own notes, not the team's.

---

## Preview a version you have not installed

To see what a version would change in your repo without replacing the specy-road you use, install it into a scratch virtualenv and run that venv's `upgrade --dry-run`. Install it the same way as an RC ([install a release candidate](install-and-usage.md#install-a-release-candidate-testpypi)): the exact wheel with `--no-deps`, its sha256 checked, then its dependencies from PyPI only. Drop `--index-url` for a final release, which is on PyPI.

```bash
python3 -m venv /tmp/sr-preview   # X.Y.ZrcN: the version from the RC announcement
/tmp/sr-preview/bin/pip download --no-deps --only-binary :all: -d /tmp/sr-preview/rc/ \
    --index-url https://test.pypi.org/simple/ "specy-road==X.Y.ZrcN"
sha256sum /tmp/sr-preview/rc/specy_road-X.Y.ZrcN-py3-none-any.whl   # must equal the announced sha256
/tmp/sr-preview/bin/pip install --no-deps /tmp/sr-preview/rc/specy_road-X.Y.ZrcN-py3-none-any.whl
/tmp/sr-preview/bin/pip install /tmp/sr-preview/rc/specy_road-X.Y.ZrcN-py3-none-any.whl  # its dependencies, from PyPI only

/tmp/sr-preview/bin/specy-road upgrade --dry-run --repo-root /path/to/your/repo

rm -rf /tmp/sr-preview
```

Call the venv's `specy-road` by its full path: a bare `specy-road` runs whichever launcher is first on `PATH`, which is your usual install, not the preview. `--dry-run` writes nothing to the repo. It prints one line before copying the checkout into a temporary directory, and it builds that copy once. The copy, like the one a real upgrade uses to decide what to write, holds tracked files, untracked files git does not ignore, and files the refreshes read. Gitignored paths such as `.env` files, virtualenvs, `node_modules` and nested repositories are not copied, and a symlink to one of them does not copy it either. A directory that cannot be searched is left out, so the upgrade does not stop on it. A global excludes file applies to that choice on a dry run the same way it does on a real run. The refreshes print one report in four fixed sections, `== files added or changed`, `== schema refreshes`, `== profile refreshes` and `== notices`, then the copy is validated. An ignored `roadmap-context.md` that is already current is still read, so the preview does not report a rewrite the real run skips.

---

## Your file-limits values stay

`upgrade` never rewrites `constraints/file-limits.yaml`. New projects get a 1,000-line file cap with a warning at 750 lines; when your file's `max_lines_per_file` or `hard_alerts.max_lines_per_file` differs, `upgrade` prints one notice under `== notices` naming that default and leaves the file as it is. Edit it yourself to adopt the default ([file limits](file-limits.md#template-default)).

---

## Which install is this

Several installs can coexist (a repo virtualenv, `pip install --user`, pipx, uv tool). 0.1.x has no `--version`, so ask the installer instead:

```bash
pip show specy-road        # Version: and Location: of the install in the active Python environment
pipx list                  # each pipx package with its version
uv tool list               # each uv tool with its version
```

`pip show` reports only the environment of the `pip` you run; run it with each environment's own `pip` (for example `.venv/bin/pip show specy-road`). To find which launcher actually runs, and where a symlinked one points, see [which install is running](install-and-usage.md#which-install-is-running).

**uv tool from a local wheel.** `uv tool install <path to a .whl>` records that file's path in uv's receipt for the tool, so `uv tool upgrade specy-road` reads the wheel from that path again and fails once the file is gone. Keep the wheel where it was, or reinstall from the index (`uv tool install --force specy-road`).

## Review and decision command names

Inspect the exact selection with `specy-road review status ID [ID ...]`. Run `specy-road upgrade` (a full upgrade refreshes the decisions schema) or `specy-road upgrade --only schemas`, and publish the updated decisions schema on integration before recording a `leaf-signoff` or `milestone-outcome`. A person can then use explicit leaf or milestone IDs from any project checkout. Approval attempts each leaf stamp in its registered checkout. Milestone approval publishes the receipt and displayed authored closures together. A coordinator can record a chat approval with `specy-road approve-implementation ID [ID ...] --expect HASH --quote WORDS --session LOCATOR`. Display the changes, consequences and scope first, including that the exact words enter the shared ledger.

| Deprecated spelling | Current command |
| --- | --- |
| `mark-implementation-reviewed` | `approve-implementation` for a person's decision. The old passing-leaf menu also offers an earned stamp or cancellation. |
| `mark-implementation-reviewed --yes` | `finish-this-task --delegated-mark-for-closure` in the claimed checkout. A published group adds `--recorded-batch FULL_OID`. |
| `mark-implementation-reviewed MILESTONE_ID [--yes]` | `finish-this-task --delegated-close MILESTONE_ID` immediately closes an earned milestone. The old spelling without the switch keeps its menu. |
| `review operator-decision ID [ID ...] --decision approve` | `approve-implementation ID [ID ...]` for ordinary terminal or quoted approval. |
| `review accept-policy`, `review defer` | `decisions accept-policy`, `decisions accept-deferral` |
| `review operator-decision ID --decision accept-with-limits --rule RULE` | `decisions apply-rule ID --rule RULE` with the same session, limits and evidence. |

For a personal decision with limits, display `review status ID --decision accept-with-limits` and record one quoted leaf with `approve-implementation ID --with-limits --expect HASH --quote WORDS --session LOCATOR`. Direct singleton, direct group and quoted group limited decisions continue on the old spelling throughout its lifetime. If it is removed, those forms end. Separate singleton publications do not reproduce one atomic group publication. Ordinary groups and eligible standing rules have the canonical forms above.

Set `SPECY_ROAD_SILENCE_DEPRECATIONS=1` to silence the notices. These aliases remain callable through at least the later of two subsequent minor releases and 12 months. Until a removal date is committed and published, retain silent aliases after the notice period. Stored receipts, signatures, dispositions and session locators remain readable.

Workers and reviewers never run either delegated switch. Delegation assigns work and grants no authority to approve, mark or close. A coordinator or person can mark an earned leaf. The leaf's executor does not. Plain `finish-this-task` subsequently lands the marked leaf.
