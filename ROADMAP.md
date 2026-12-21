# Implementation order

Run one numbered prompt at a time. Each step leaves a runnable application. Review the diff before starting the next step.

| Step | Prompt | Demonstration |
|---|---|---|
| 1 | prompts/01-train.md | Solve a fixed position and save two replies with comments |
| 2 | prompts/02-sync.md | Enter a username and train from imported games |
| 3 | prompts/03-session.md | Resume a timed session and exclude a position |
| 4 | prompts/04-screen.md | Generate random and stratified sessions with local Stockfish |
| 5 | prompts/05-review.md | Compare entered lines, engine lines and actual play |
| 6 | prompts/06-history.md | Reopen a session and verify its numbers |
| Any | prompts/review.md | Independent read-only review of the selected change |

The first three steps work without Stockfish. At step 2 use basic random draws. At step 3 delayed feedback can reveal the original game until engine review is added. Avoid temporary UI for future features.
