# Roadmap

What specy-road is working toward after 0.3.1. This page lists themes, not
promises: the order and scope can change, and each release's notes in
[`docs/whats-new.md`](docs/whats-new.md) and [`CHANGELOG.md`](CHANGELOG.md)
say what actually shipped.

## Several developers on one roadmap

- Coordinate the orchestrators of several developers, and the PMs who plan
  with them, on one roadmap, with a coordination service that works alongside
  git rather than replacing it.
- Brainstorming sessions with more than one operator on more than one machine,
  with a PM taking part from the PM GUI.
- Review packets and the queue of decisions waiting for a person, published as
  readable pages.

## A stronger review loop

- Reviewers check that code is well-formed and that a fix does not make it
  worse.
- A plan review after planning, and a staleness check before a leaf is picked
  up.
- Reviewer preferences recorded as decisions are applied when work is planned
  and delegated, and the tools say when they were.
- A reviewer answer that is refused gets a precise repair prompt, and clearer
  next steps when a fix falls outside a leaf's touch zones.

## Safer unattended work

- The shared-checkout guard also sees edits made through a harness's file
  tools.
- Clearer warnings when unattended executors run without signed reviews.
- Checks that a harness's instruction files do not leak into a fresh reviewer
  session.
- A failed landing keeps a person's edits through every rollback step and
  prints exact recovery commands; an optional cleanup after landing tidies
  sibling repositories and worktrees.
- Support for more coding harnesses.

## Adopter projects

- Code-analysis tools a project chooses for itself, run as declared checks.
- Decisions get a project prefix, and a ratified scope boundary can be
  recorded, with notices for work planned beyond it.
- `validate` points out drift between planning sheets and the roadmap, and
  governance files that ask for fields it does not keep.
- Smaller, quieter project defaults: fewer reminders in `validate`, and
  pickup prompts that name their base commit.
