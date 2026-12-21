# Chess ThinkTwice 64 (CTT64)

*Same position. Second chance. Better decisions.*

Windows desktop training from a player's own Chess.com games. This package contains the specification and Codex prompts. Implementation starts with one playable position.

Choose any positive number of positions and a custom shared or per-position clock, or train untimed. The default session is six positions in two hours.

## Project naming

| Element | Name |
|---|---|
| Application | Chess ThinkTwice 64 |
| Logo and repository | CTT64 |
| Python package | `ctt64` |
| Windows executable | `CTT64.exe` |
| SQLite database | `ctt64.db` |

## Start here

Extract this folder into a new repository. Open Codex at the folder containing AGENTS.md and send this request.

> Read AGENTS.md and ROADMAP.md. Execute prompts/01-train.md only. Keep the first working version small enough to review in one sitting. Run the checks and show me how to try it on Windows.

Use the next numbered prompt after reviewing each change. In a fresh session use prompts/review.md for an independent review. No implementation step requires multiple agents.

## Where decisions live

- AGENTS.md sets coding and review rules.
- SPEC.md describes the player experience and data handling.
- ENGINE.md defines analysis, sampling and caching.
- METRICS.md defines calculations and examples.
- ROADMAP.md orders the work. TODO.md keeps future work out of V1.

The first real-data milestone is step 02. Use a public Chess.com username, for example the handle following /member/ in a profile URL. No password, manual PGN download or local database setup should be required.
