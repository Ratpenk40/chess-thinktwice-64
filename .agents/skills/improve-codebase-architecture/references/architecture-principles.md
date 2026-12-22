# Architecture principles

## Start with a change someone actually makes

Follow one real task from an entry point through the code and back to an observable result. Use a recent fix, a repeated edit, a tricky test, or a user pain point. What facts does someone have to remember? Where could a single omission leave two paths disagreeing? Where would a maintainer look six months from now?

Optimize in this order when goals compete.

1. Correct play, reliable scoring and preservation of saved answers and history.
2. Readability for a human following the workflow.
3. Ease of change, including removal of duplication that must stay synchronized.
4. Testability through observable behavior.
5. Ease of navigation for an agent.
6. Efficiency. Move it up when evidence shows a material bottleneck.

## Look for depth

A **module** can be a function, class, package or a workflow. Count everything a caller must learn as its **interface**, including prerequisites, ordering, hidden state, error cases, units and resource costs. A **deep module** handles substantial work behind an interface that is easy to use correctly.

- **Leverage.** Trace two callers. What do both have to reconstruct that the module could handle once?
- **Locality.** Imagine changing one rule. Which files must change together? Can the rule and its verification live closer together?
- **Deletion test.** Mentally inline a wrapper or remove a layer. If callers barely change and a concept disappears, consider removing it. If they must reimplement checks, retain its value. Check compatibility, stable names, validation and intentional isolation before recommending deletion.
- **Test surface.** Locate where a caller observes the result. If tests must recreate the internals, identify what is missing at that interface. A seam is a place behavior can be exchanged. An adapter is one implementation there. Look for real variation before adding a seam, such as two actual data sources. A hypothetical future backend is weak justification.

## Follow evidence, avoid quotas

- Inspect both scattered responsibility and excessive layering. Explore thin forwarding functions, classes used as unrelated containers, chains of configuration objects, giant utility files and unnecessary intermediate representations. File length, function length, naming and directory depth alone establish nothing.
- Prefer clear functions, straightforward data structures and the project's existing idioms. In Python, consider a small dataclass when several values travel together. Require a concrete payoff for inheritance, factories, frameworks or new dependencies.
- Identify which changes must propagate across callers. Consolidate the smallest shared rule that belongs together. Similar code serving independent purposes may need to diverge. A shared helper with many flags can make each workflow harder to understand.
- Open actual callers, imports, entry points, test files, execution scripts and consumers. Check names used dynamically or outside the package before declaring something dead. Keep cleanup, comment editing and general style reviews separate.
- Keep orchestration readable. Extract cohesive work that reduces the knowledge required by callers. Group files around responsibilities people change together. Preserve public imports, command-line behavior, filenames and downstream contracts unless a migration is explicitly approved.

## Design a consequential change twice

After selection, take a real caller, a likely next change and an observable test. Compare the current design against two substantially different solutions if justified. For example, compare storing one normalized score at the point of engine analysis with converting scores on demand through a single shared operation. Include the cost of reading old sessions. Where allowed, use independent agents with the same facts and constraints, or sketch both directly.

Show how each option handles the same caller, what must remain explicit, where the rule lives, what tests can observe, and what breaks during migration. Compare cost, risk and reversibility. Recommend the smallest design that solves the demonstrated problem. Retain the current design if neither earns its cost.

## Verify approved changes

Before editing, run relevant feasible checks on the original code in an isolated location and record pre-existing failures. Check the same inputs after each independent change. Inspect the actual diff and verify affected callers, failure behavior, interfaces and outputs. Use small legal positions, controlled clocks, recorded responses and temporary databases as appropriate. If checks are unavailable, bound the change and explain exactly what remains unknown. A successful import only establishes that the import worked.
