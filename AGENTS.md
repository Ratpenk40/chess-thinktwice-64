# Working on Chess ThinkTwice 64

Follow the naming table in README.md. Use `ctt64` for the Python package and `ctt64.db` for the local database. Reserve `CTT64.exe` for a future Windows build.

Optimize for the person reading the diff. Implement the smallest complete behavior in the requested prompt. Read the relevant specification and existing code first. Preserve unrelated work, including uncommitted edits. Do not commit unless asked.

## Keep the code easy to follow

- Start from the user action and make the path to its result obvious. Keep short, single-use logic at its call site. Prefer a plain loop or conditional when it reads naturally.
- Before adding a function, look for an existing operation that already does the job. Extract when it removes meaningful repetition, isolates a rule worth testing, separates I/O from calculations, or serves a required callback. Keep the fewest functions consistent with clear control flow. Never merge unrelated responsibilities to hit a count.
- Example — keep a one-off widget label inline. Give score conversion one tested implementation shared by the graph and metrics. Avoid chains of forwarding functions.
- Prefer plain functions, local data and direct library calls. Use classes where Qt or genuinely shared state warrants them. Avoid speculative interfaces, managers, wrapper layers, generic repositories, global mutable state and catch-all utility files.
- Add modules only for a clear boundary in working code. Keep related behavior together. Use descriptive names with units or perspective where relevant, straightforward type hints at boundaries and short comments explaining decisions.
- Reuse python-chess for rules, notation, positions, PGN, SVG and UCI. Use sqlite3 and standard Python facilities where practical. Add PySide6 and Matplotlib only when needed. Explain any additional dependency. Keep install and launch commands simple on Windows.
- Keep long network and engine work off the GUI thread. Use the simplest Qt mechanism that keeps updates on the GUI thread. Handle expected failures locally and report actionable errors. Shut down workers and engine processes cleanly.
- Keep runtime data under the user's writable application data directory. Keep databases, binaries, caches, rendered boards and generated reports out of Git. Avoid temporary CSVs and duplicate copies of game archives.

## Deliver one reviewable change

1. State the behavior and files in scope briefly, then implement. Limit refactoring to what this change needs. Leave TODO.md items alone.
2. Add focused, deterministic tests for rules that can silently go wrong. Use small legal examples, temporary databases and recorded or synthetic responses. Never depend on live Chess.com or exact Stockfish scores in routine tests.
3. Run relevant tests and inspect the diff, including new files. Remove unnecessary helpers, unused paths and debug outputs. Keep unrelated formatting unchanged.
4. Report what changed, how to run it, checks and their results, any untested Windows steps, and any non-obvious design choice or dependency. Flag a remaining simplification if one exists. Stop at the requested milestone.

Do not silently change evaluation definitions, sample eligibility or stored answers to simplify implementation. Resolve ordinary details independently. Ask only when a real ambiguity changes user-visible behavior or risks existing data.
