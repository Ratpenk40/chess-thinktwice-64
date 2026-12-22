# Chess ThinkTwice 64 • V1

Use Chess ThinkTwice 64 as the window title and CTT64 as the short name.

A Windows desktop app using Python, PySide6, python-chess, local Stockfish, SQLite and Matplotlib. No server. The player calculates, records a decision and then compares it with the game and engine.

## 1. Choose a player

Enter a Chess.com username and click Sync. This is the only required input. Trim whitespace, compare usernames case-insensitively and safely encode the username as one URL path segment. Use the public profile handle, never a password, display name lookup or account login.

- Read https://api.chess.com/pub/player/{username}/games/archives and fetch the listed public monthly JSON archives sequentially. Default to all available history. Date filters can narrow the import. Avoid downloading months outside the requested window.
- Cache successfully imported complete months. Refresh the latest mutable month and any previously partial months, including one final refresh after month rollover. Retry failed months on the next sync. Deduplicate by player and stable game identifier (UUID or canonical game URL). Repeated sync must preserve attempts, flags and analysis.
- Import completed standard live games for the requested player in Rapid, including classical-length games recorded as Rapid. Accept an explicit classical class if present. Preserve raw time control. Exclude Daily, blitz, bullet, variants and unrelated games. Identify the player's color from the game participants. Report unreadable games separately.
- Display progress and totals for new, existing, skipped and failed records. Handle invalid usernames, no eligible games, throttling and offline use distinctly. Respect retry guidance. Cancel between requests and keep completed work. Allow local training after sync without a network connection.
- Save the selected player locally. Scope games, history and exclusions to that player. Switching usernames must never mix data. Stockfish configuration is separate from import.
- Allow pasting a standard PGN into a separate offline collection. Choose a training color at import, keep the original PGN and index that side's main-line decisions. Keep existing games and attempts intact on repeated imports.

## 2. Create a session

Before each session let the user set the number of positions (any positive integer, one per game) and independently choose shared time, per-position time or untimed practice. Default to six positions and 120 minutes shared. Both timed modes accept custom positive durations in hours, minutes and seconds. Changing the count preserves the chosen duration and vice versa. Show the effective settings before starting. Save the actual count, mode and duration with the session for resume and history. Offer random or stratified selection as defined in ENGINE.md. Apply filters together.

- Inclusive game end dates in local time, with no minimum age.
- Opening by ECO code or available opening name. Use available metadata, including PGN headers and opening URL slugs. Keep unknown openings selectable.
- Any combination of opening, middlegame and endgame. Skip the first 10 full moves by default. Allow zero and explain how to include early openings.
- Default to stratified selection with equal weights and an inclusive range of −3 to +3 pawns from the player's perspective. Allow adjustable bounds and unrestricted evaluation.
- Show how many eligible games remain. If too few, offer a shorter session or changed filters. Never silently relax exclusions.

## 3. Think and submit

Show an SVG board oriented with the player at the bottom, side to move, position count and clock. Show the game date, both usernames and their ratings at the time of the game on the board and printed worksheet. Offer 0–3 preceding full moves, default 2, ending immediately before the decision. Hide the continuation, engine, category and game result until correction. Keep the board static unless the player chooses Record for a reply row. Allow dragging or clicking two squares to record legal moves in SAN without suggesting solutions. Done returns to the decision position.

Enter a candidate in standard algebraic notation (SAN), a reason and one or more independent continuations beginning with the opponent's reply. Each line has its own comment. Support a separate candidate with its own lines using the same flat form. Mark one candidate as the final decision. A move alone is acceptable. No nested editor.

Example after 1.e4 e5 2.Nf3 Nc6, White proposes 3.Bb5 to pressure the knight. One row contains a6 Ba4 Nf6 and another contains Nf6 O-O. Parse both from the position after Bb5. Legality checks identify the first invalid move without revealing alternatives or engine hints. Preserve text on errors. Reject null moves and moves after game over.

Save drafts locally. Submit freezes the answer and elapsed time, then advances automatically or opens immediate correction. Make double submission harmless. Allow skipping and record it separately.

## 4. Time and feedback

- Untimed tracks elapsed thinking time.
- Per position defaults to 20 minutes and resets on each new position.
- Shared defaults to 120 minutes total. Carry unused time and overtime across positions.
- All budgets are configurable. At zero continue counting upward as +MM:SS. Never auto-submit or block editing at timeout. Use a monotonic clock. Exclude loading, correction and time while closed. Persist accumulated time for resume.
- Choose correction after each submission or after the session. In delayed mode lock all feedback until the session finishes. Save the answer even when Stockfish is unavailable and allow analysis retry.
- Default to Exam mode. Allow revisiting and editing every position until one confirmed submission. Offer a printable worksheet with the starting positions and blank answer space. Resume the last visited position, retain thinking time across visits, and count blank positions as skips on confirmation. Keep feedback hidden until the exam ends.
- Allow multiple unfinished sessions per player, one foreground board at a time. Show the session number on printouts and let the player resume a specific draft. Count distinct other sessions in which the player encountered the same position.
- In paper mode use manually entered minutes and seconds per position for the entire exam. Keep live timing separate. Save missing paper times as unknown and identify them in review.

## 5. Review

Show the player's comments alongside the original game and engine analysis. Offer a table and graph with a common player perspective. See ENGINE.md. Select a ply to view its static board and copy its complete FEN for external analysis. Do not build an interactive analysis board.

History lists sessions, dates, player, mode, elapsed time, completion and a compact summary. Reopen attempts, including original text, variations, timing and corrections. Allow Favourite, Review later, Mastered and Exclude. Exclusion blocks future selection even after sync, across games reaching the same position. Preserve history and allow explicit undo. Offer a manual Review later pool. Automatic scheduling is deferred.

Use one local SQLite database named `ctt64.db`. Keep the original PGN once per player/game, decision references, settings snapshots, saved attempts, flags and reusable analysis. Use transactions for related writes. Avoid a table for every UI field. Preserve old history when defaults change.
