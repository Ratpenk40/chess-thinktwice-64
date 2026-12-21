# Independent review • read only

Read AGENTS.md, the relevant numbered prompt and only the specifications it references. Review the requested baseline through the working tree, including untracked source and tests. If no baseline was given, inspect pending work or the latest commit if clean. State the scope. Do not edit, stage or commit.

Trace one normal and one failure path. Run relevant non-destructive tests using temporary data. Check whether the promised behavior works. Prioritize data loss, answer leakage, wrong player or score perspective, sampling bias, timer mistakes, GUI blocking and invalid metrics as applicable. Separate actual defects from assumptions.

Review simplicity explicitly. Identify any forwarding function, duplicated rule, unnecessary dependency or premature abstraction that can be removed. Name the exact simplification and why it improves readability. Preserve useful boundaries and avoid arbitrary function quotas.

Report findings in severity order with file and line, reproduction, impact and smallest fix. End with checks run, remaining uncertainties and a short verdict. If there are no findings, say so. Avoid generic recommendations.
