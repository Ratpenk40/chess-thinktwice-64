---
name: tdd
description: Use for CTT64 feature implementation, behavior changes, bug fixes and test-driven development. Write one failing behavior test before each change. Protect behavior during refactoring with existing or characterization tests. Skip for read-only reviews, pure styling and documentation-only tasks.
---

# Test-driven development for CTT64

Make the next observable behavior precise. Prove the test detects its absence. Keep the test as a safeguard for later changes.

## Start with the request

Read applicable `AGENTS.md`, the relevant milestone prompt, and the portions of `SPEC.md`, `ENGINE.md` or `METRICS.md` that define this behavior. Use the current project vocabulary, existing interfaces and test conventions. Consult [CTT64 examples](references/ctt64.md) for relevant cases only. Local requirements take precedence over these examples.

Name the behavior, where a caller can observe it, and what the test will miss in one short sentence. Choose the smallest meaningful public interface available. Resolve routine details directly. Ask only when conflicting requirements materially affect the user, scoring, sample eligibility or stored data. Run the relevant existing checks first when feasible and distinguish pre-existing failures.

## New behavior or a bug fix

Repeat the following cycle for one observable case at a time.

1. **Red.** Write a small test through the real interface. For a bug, reproduce the reported failure. Use a worked example, known outcome or independent invariant. Run that specific test against the unchanged implementation and inspect the failure. A broken fixture, missing dependency or unrelated exception proves nothing. A missing public operation can be the expected failure for a new feature. If the test passes already, investigate the reproduction or establish that the requirement is met. Never break working code to manufacture a failure.
2. **Green.** Keep the test fixed. Make the smallest general implementation that satisfies the rule. Avoid hard-coded fixture answers and speculative future features. Rerun the failing test and nearby tests. Diagnose regressions immediately.
3. **Repeat only as needed.** Choose the next case using what the last result revealed. Avoid batches of speculative tests. Keep each completed behavior working. Stop at the requested milestone.

## Behavior-preserving refactors

Keep existing tests unchanged by default. Establish a passing baseline. Where coverage is missing, capture intended current behavior in a focused passing characterization test before moving code. Do not freeze a known defect into a test as intended behavior. For a separate bug fix, use the red and green cycle.

With the suite green, simplify one thing at a time and rerun the same checks. Keep structural work separate from behavior changes. Never weaken assertions, alter expected values, skip tests or regenerate snapshots to hide a failure. If a requested behavior change supersedes an old expectation, identify the conflict and justify the new expectation from the requirement before updating the test. For a pure refactor, flag any proposed change to the behavior being asserted and resolve it with the user before proceeding. Preserve existing public contracts unless explicitly authorized to change them.

## Keep the tests useful

- Assert outcomes visible to a caller or player. Avoid private methods, helper call order, implementation snapshots and assertions that repeat the production formula.
- Prefer small real objects and temporary SQLite databases. Substitute only external inputs such as time, network and engine output. No personal database, live Chess.com requests, downloads, real waits or exact live engine scores in routine tests.
- Reuse the project's runner and dependencies. Avoid new frameworks, wrappers, classes or layers solely for tests. Prefer a clear local example to an elaborate fixture.
- If execution is blocked, try an available compatible runner. Report any unexecuted checks and why. Never claim a red or green result that was not observed.

## Finish

Run the relevant suite, expanding coverage when a shared rule changed. Inspect the final diff including new tests. Preserve unrelated work. Report the observed failure and fix or the refactor baseline, checks run and results, any existing test edits and their rationale, and remaining gaps such as Windows GUI checks. Do not stage or commit unless asked.

Adapted from Matt Pocock’s [TDD skill](https://github.com/mattpocock/skills/tree/main/skills/engineering/tdd) for Chess ThinkTwice 64. See the [MIT license](LICENSE).
