# Public export

Development stays on `<source-remote>`. Each release is one new commit on a clone of
`<public-remote>`, built from a development release commit. `sr/tools/public_export.py`
checks that commit out, drops paths that must not ship, and refuses when anything private
remains. It prints the commands that publish the commit. It does not run them.

## Fetch first

In the public clone, fetch `<public-remote>` before running the tool, so `origin/main`
there is the commit that should parent the release. The tool does not fetch. If you skip
the fetch and `HEAD` is not `origin/main`, the tool refuses.

A missing `origin/main` is not that refusal. The tool then prints `no-main`, the tree SHA
and `git commit-tree <tree-sha>`, creates no commit or branch, and stops.

## Command

Run this from the development clone of `<source-remote>`. `<clone>` is a checkout of
`<public-remote>`:

```bash
python sr/tools/public_export.py --source <commit> --public <clone> --tag vX.Y.Z[-rcN] --public-name <name>
```

The tool checks `<commit>` out in a detached worktree under the development repo's git
common directory and reads only that checkout. It does not edit `pyproject.toml`. It does
not run `git config`, `git push` or `gh`.

## Copied set

Every tracked path that remains is copied byte for byte, including `CHANGELOG.md` in full
and `ROADMAP.md`. Executable mode is kept. The public commit's tree is that cleaned tree,
unchanged, with `origin/main` as its only parent. The message is `release: <tag>`, with no
trailers. The author and committer name are `--public-name`; the email is the `public:`
value from the checked-out `scripts/public_hygiene_allow.txt`.

## Removed set

The promotion denylist, plus `.github/dependabot.yml`, which targets development:

- `sr/`
- `docs/design-notes/`
- `scripts/census/`
- `scripts/review_effort_study.py`
- a `research` directory
- a `*-prompt.md` or `handoff-*` file
- the root `.specyrd/manifest.json`
- `.github/dependabot.yml`

Paths under `specy_road/templates/` and `tests/parity/` stay. They ship in the package.

## What a successful run prints

The branch is `chore/release-<tag-slug>`, the tag with each `.` replaced by `-`
(`v0.2.0-rc1` becomes `chore/release-v0-2-0-rc1`). The tool creates that branch and prints
these three commands. It does not run them:

```bash
git push -u origin chore/release-<tag-slug>
gh pr create --base main --head chore/release-<tag-slug> --title "release: <tag>"
git tag -a tree/<tag> <source-sha> -m "<tree-sha>"
```

`tree/<tag>` is not a `v*.*.*` tag, so it does not trigger the release publish workflow.
If `chore/release-<tag-slug>` already exists, the tool refuses and does not move it.
