---
name: improve-codebase-architecture
description: Review Chess ThinkTwice 64 (CTT64) for simpler interfaces and more testable modules. Use on explicit architecture or refactoring reviews. Trace the implemented workflow, show visual before and after options, and discuss the user's selection. Leave ordinary defect checks to the milestone review.
---

# Improve CTT64 architecture

Find a change that is harder than it should be. Show how one module could take responsibility for it so callers need to know less. Preserve the shortest clear path from player action to result.

## 1. Explore the working code

Read applicable `AGENTS.md`, project naming in `README.md`, and relevant existing glossary entries and decision records. Use `ROADMAP.md` and the relevant numbered prompt to identify scope. Read the specifications for that workflow. Follow the current repository when it has evolved beyond the original handout.

- Start with the user's pain point, path or milestone. Otherwise use recent Git history, pending changes and actual entry points to find frequently changed or consequential workflows. Account for untracked source. If history is unavailable, follow callers and tests directly.
- Distinguish implemented behavior, documented intent and future work. Leave deferred features alone. If only design documents exist, say so. Offer a short assessment of current design decisions grounded in those documents, then stop. Never invent source locations, scaffolding or implementation defects.
- Apply [architecture principles](references/architecture-principles.md). Consult only relevant parts of [CTT64 review examples](references/ctt64.md). Trace one normal and one interrupted or exceptional path. Where do callers have to know the same rule, coordinate hidden state or rebuild the same setup to test it?
- For a broad review, use a fresh read-only explorer when available and permitted. Ask it to follow a player action and report concrete obstacles. Verify each finding yourself. Otherwise do this directly. No companion skill is required.

Keep the review read-only apart from the external report. Respect repository rules and uncommitted work. Never use the player's live database, contact Chess.com, launch a real engine or install dependencies during review. If useful and permitted, run isolated, deterministic checks using temporary data.

## 2. Show the opportunities

Apply the deletion test before suggesting a new layer. Prefer the smallest change that makes one rule local and testable. Treat a one-line bug as a bug unless it demonstrates a recurring structural problem. Separate incidental defects from architecture candidates.

Use the [offline HTML report](references/html-report.md) for a normal or comprehensive review. Use concise chat for a narrow question unless a report is requested or a diagram materially helps. Cite checked locations, include the current and proposed flow, explain what callers gain, identify the trade-off, and name a test that should survive. Rank priority separately from effort and risk. Lead with one recommendation. Defer exact interfaces and patches.

If no improvement earns its cost, say so and stop. Otherwise ask which IDs to explore and wait. Choosing an idea opens a discussion. It does not authorize edits.

## 3. Discuss the selected design

Use `grilling` if available, or group only the unresolved decisions into short rounds. Check the code before asking. Offer a recommendation for each decision. Work through ownership, inputs, hidden dependencies, failure behavior, compatibility with old sessions and tests. For a consequential choice, compare two credible designs on the same example as described in the architecture principles. Preserve local vocabulary. Keep glossary and decision-record edits opt-in.

Finish with a small plan for one reviewable change, its files, risks, migration needs and checks. Wait for approval before implementing. When the user requests review only, stop at the review or explicitly requested discussion.

## 4. Only after approval

Establish a baseline, apply the selected change incrementally and verify the same observable behavior. Preserve existing player data and settings. Use disposable fixtures. Inspect the complete diff, report the relevant run and test commands, results and any unverified Windows steps. Stop at the approved milestone. Never stage or commit unless explicitly requested.

---

Adapted for Chess ThinkTwice 64 from Matt Pocock’s [Improve Codebase Architecture](https://github.com/mattpocock/skills/tree/main/skills/engineering/improve-codebase-architecture) and [Codebase Design](https://github.com/mattpocock/skills/tree/main/skills/engineering/codebase-design). See the [MIT license](LICENSE).
