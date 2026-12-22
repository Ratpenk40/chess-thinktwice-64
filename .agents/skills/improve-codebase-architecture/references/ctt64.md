# CTT64 review examples

Use these examples to test a suspicion against the current milestone. The repository's current specifications govern. These are prompts for investigation, never a prescribed package structure or a checklist of missing features.

## What earns an abstraction?

Compare an actual caller before and after. A widget that sets a single label usually gains nothing from a presenter class. A graph, table and history view that each reconstruct score perspective may benefit from one tested conversion. Trace the sign and units before recommending consolidation. A shared calculation can be a plain function.

Keep simple control flow near its caller. Favor direct python-chess, sqlite3 and Qt operations where they already express the rule. Use classes when Qt or shared state calls for them. Avoid extra managers, generic repositories and wrappers for imagined providers. Follow an existing app operation from the UI to its observable result before moving code.

## Follow one player action

### Submit a candidate · SPEC.md

Follow the board immediately before the player's actual move into candidate parsing, variations, persistence and feedback. Each line starts from its own copy of the position after that candidate. Look for mutable board state leaking from one line into the next, or rules split between UI callbacks and persistence.

Try the documented position after 1.e4 e5 2.Nf3 Nc6. After 3.Bb5, the replies `a6 Ba4 Nf6` and `Nf6 O-O` must both work independently, in either order. An illegal move should identify the failure without losing input or suggesting a better move. A second submit must leave the first answer and time intact. Check what a delayed-feedback screen can reveal before the session ends.

### Sync and select · SPEC.md and ENGINE.md

Follow one game from a recorded monthly response through import, storage and selection. Interrupt sync or repeat a partial month. Can a second sync replace a game and erase answers or flags? Check how the selected player scopes data. Trace one exclusion through a transposition.

Several identities can be legitimate. The player and game identify an import. Game and ply locate a decision. The eligible position key supports exclusions across games. A full board and its history matter to analysis. A single shared FEN string could lose information. Require evidence before unifying keys. Check whether filtering or sampling is duplicated between counts and actual draws.

### Resume a session · SPEC.md and METRICS.md

Follow a controlled clock through submit, pause for correction, close and resume. Where are elapsed time, budget and mode owned? Inspect cases where widgets recreate totals from defaults. Shared overtime carries across positions. Per-position time resets. Untimed attempts still record elapsed time. Zero must leave input enabled. Reopening must use the saved settings and exclude time spent closed.

### Analyze and retry · ENGINE.md

Trace screening and correction separately. Compare actual cache lookups and writes across settings, depth, engine version, requested lines and forced root moves. Verify that a forced search for an unranked candidate cannot rewrite the original ranking. Preserve history where draw rules require it. Check interruption between completed searches, stale callbacks after changing sessions, cancellation and worker shutdown. Engine failure must leave the player's submission available for retry.

Look for network or UCI work on the GUI thread and widget access from worker threads. Isolate the slow operation with the simplest existing mechanism. Preserve offline training where supported. Use recorded responses and fake engine outputs in routine tests.

### Compare lines and reopen history · METRICS.md and ENGINE.md

Follow one analysis result to the graph, move table and stored summary. A player's graph keeps a fixed perspective. A continuation loss uses the mover's perspective at the same parent. These calculations can share score conversion while retaining different rules. A plotted change between adjacent positions need not equal move loss.

Use the documented Black example if still applicable. White-centric best, candidate and game scores of −60, −35 and +40 cp yield 25 cp decision loss and +75 cp improvement for Black. Check a missing rank, a mate and an unavailable evaluation separately. Preserve metric-specific denominators and the distinction between final and exploratory candidates. Verify that history reopens from saved results without running the engine.

## Protect player data

Use temporary SQLite databases, small legal positions, synthetic scores, fixed seeds and controlled clocks. Never include player handles, real game archives, personal comments, private file paths or database contents in a report. Keep databases, caches, binaries and screenshots out of source control. Treat any proposed schema migration as a separate risk with an explicit preservation check.
