# Structured planning (`planning/*.md`)

**Vision, phase, milestone, task, and gate** nodes must set **`planning_dir`** to a repo-relative path to **one** Markdown sheet: `planning/<id>_<codename_slug>_<node_key>.md`.

Use `specy-road planning scaffold <NODE_ID>` to create the file from the package template and set `planning_dir` on the node.

The **filename** encodes the display id, codename slug, and stable `node_key`; validation checks that pattern against the roadmap. The body is ordinary Markdown (no required YAML frontmatter). `specy-road planning scaffold` picks the template by node **`type`**: for **`gate`**, **`## Why this gate exists` → `## Criteria to clear` → `## Decisions and notes` → `## Resolution` → `## References`** (PM hold documentation; same outline LLM Review targets for gates). For **vision, phase, milestone, and task**, **`## Intent` → `## Approach` → `## Tasks / checklist` → `## References`**. Do not repeat node id, `node_key`, or title in the body; those belong in the path and roadmap JSON.

**Acceptance criteria checklist.** Reviewers judge each `acceptance` criterion as written, round after round, so bound it before pickup: (1) **state what is out of scope**: the inputs, paths, callers or platforms the leaf does not cover; (2) **bound concurrency and input classes**: name the ones it handles and say that the rest are out of scope; (3) **name the observable check**: the test, command or output a reviewer reads to decide pass or fail. The feature-sheet template's `## Tasks / checklist` points here.

**Example.** An owner requires newly drafted text of kind X to be produced by tool class A. Preserve that restriction, and limit it to text this leaf newly drafts. Remove an invented requirement to list the author or checker of every file. Inspect the new text; do not commission a proof artifact (a citation, a capability inventory, a signature, or a feasibility report) to show the rule was followed. A decision or contract requires such a record only when that decision or contract names the record.

Before delegation, compare each numbered graph item with the current decision, the sheet, and the means available at pickup. Bound "every" to outputs this leaf owns. Do not require a shared-checkout cleanliness check: another agent can invalidate it.

- **Someone else owns the write.** Name that leaf and leave the write there.
- **An input or tool is unavailable at pickup.** Name the responsible leaf, dependency, permitted tool, or human gate that supplies it. Do not treat an inaccessible field as verified.
- **Two instructions demand competing outcomes.** Put the specific alternatives before the owner before copying the pattern. When the graph and the sheet disagree, compare both to the decision before changing either. Do not delete an owner constraint or promote a proposal.
- **Verification needs a person.** Mark the criterion `human:` or depend on a human gate. An unattended worker cannot satisfy it.

When implementing a task, read **ancestor** planning sheets (parent milestone and phase) for context, then the node’s own sheet.
