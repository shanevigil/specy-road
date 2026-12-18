# Terminology

Use these terms in conversation, prompts, commands and the PM UI. A person can file an agent's evidence by hand. The agent remains the author of the verdict.

| Term | Applies to | Meaning | Avoid |
| --- | --- | --- | --- |
| Review | Agent | Examine another agent’s work at a named commit against its acceptance criteria. | `review or approve your own leaf`, `reviews or approves its own leaf`, `review or approve your own work`, `approve its own work` |
| Reviewer | Agent | The agent that examined the packet and produced the verdict. | `reviewer approved`, `reviewer's approval` |
| Findings | Agent | Specific observations supported by evidence from the review. Say what the reviewer found. | `the agent signed off`, `the agent says LGTM` |
| Verdict | Agent | Pass or block. Only eligible passing reviews contribute to the positive count. “Verified” can describe a test or CI result. | `agent approval`, `agent approvals`, `agent approves`, `agent approved`, `my verdict is verified` |
| Approve or decline | Person | Request a recorded decision on a specific change. State what answering will record. | |
| Take a look | Person | Invite informal input. The invitation creates no decision. | |
| Decide, accept, close a decision | Person | Choose an outcome, accept a change or close an open decision, as the workflow allows. | |
| Close a milestone | Person or delegated workflow | A person confirms a displayed group with `approve-implementation`. The decision and authored Complete publish in one integration commit. A coordinator can use `finish-this-task --delegated-close` when the full review independently meets policy. | |
| Stamp | Workflow (registry) | Record in a claimed leaf’s registry entry that its review gate is met by eligible agent reviews under the review policy or by a person’s published decision. The stamp records the gate result. A person’s approval has its own decision receipt. Plain `finish-this-task` lands the work afterwards. Milestone closure records authored Complete on integration. | `approved for a stamp no person made`, `stamped = landed` |
| Operator, maintainer | Person | The operator directs work and decides exceptions. The maintainer owns project policy. | |
| Coordinator, executor, planner | Workflow roles | The coordinator arranges work and records decisions. The executor implements the leaf. The planner prepares the plan. See [orchestration](orchestration.md). | |
| Node, leaf, milestone, gate | Roadmap | A node is a graph entry. A leaf has no children. A milestone groups work. A gate node records a decision to proceed. See the [PM glossary](pm-workflow.md#pm-glossary-graph-type-values) and [roadmap authoring](roadmap-authoring.md). | |
| Claim, land | Git workflow | Claim a leaf to register who is working on it. Land the completed change on its integration branch. See the [git workflow](git-workflow.md). | |

For informal input, ask “Would you take a look at the diff?” For a recorded decision, ask “Do you approve or decline this change at the named commit?” An agent describes its own work with *reviewed*, *found* or its verdict. Avoid *approved*, *LGTM* and *sign off* for that act. The repository wording guard, `wording_hits` in `tests/repo/test_person_role_wording.py`, checks person-role forms under R1 and the Avoid phrases under R7.

A coordinator that neither implemented nor reviewed a leaf may run `finish-this-task --delegated-mark-for-closure` once its review gate is met. Some agent harnesses refuse that command until the person asks for it in the conversation ([allowing the command once](orchestration-review.md#allowing-the-delegated-closure-command-once)).

### Clarify the intended action

“Review”, “approve”, “sign-off”, “check”, “OK”, “LGTM”, “accept”, “verify”, “gate”, “looks good”, “stamp”, “handle it”, “your call” and “I delegate this” can all be ambiguous. Quote the person's words, clarify the intended action and wait for their answer. None of those phrases confirms a displayed offer or delegates a mark. For example, ask “By ‘looks good,’ do you want me to record your approval of this change?”

An explicit `--verdict pass`, `--verdict block`, legacy `--verdict approve` or corresponding `verdict:` field identifies an agent verdict. New records store `pass` or `block`. In an identified reviewer session, with the eligible roster ID in `MODEL` and the review notes for M1.2 in `notes.md`, file a passing verdict with:

```bash
specy-road review record M1.2 --model "$MODEL" --verdict pass --file notes.md
```

The gate counts eligible passing reviews. Its output says `distinct-family reviews` when distinct families are required and `reviews` otherwise. A person may also settle a named shortfall for a specific commit. A `leaf-signoff` records the person’s confirmation of a gate already met by agent reviews. A `leaf-outcome` identifies the findings or shortfall settled. A `milestone-outcome` records the person’s decision and the authored closures published with it.

### Record the person's words

If a person says “I approve the change to M1.2 at this commit”, explain that their exact words enter the shared ledger. With the digest displayed by `specy-road review status M1.2` in `DIGEST` and the session locator in `LOCATOR`, the coordinator can run:

```bash
specy-road approve-implementation M1.2 \
  --quote 'I approve the change to M1.2 at this commit' --session "$LOCATOR" --expect "$DIGEST"
```

Report the decision as recorded only after the command succeeds, subject to its identity, evidence and commit checks. Operator settlement accepts `approve` or `accept-with-limits`. A decline leaves the review shortfall open. For an ordinary open decision, record a decline with `specy-road decisions close <ID> --answer '<exact words>'`. A criterion-bound `human:` answer still requires the terminal or PM UI.

The deprecated command synonyms include **mark-implementation-reviewed**, **review operator-decision**, **review accept-policy** and **review defer**. Their case-specific replacements are listed in [Upgrading](upgrading.md#review-and-decision-command-names).
