# Chess ThinkTwice 64

This is the target behavior. See [interaction design](UX.md), [metric definitions](METRICS.md), the [glossary](../GLOSSARY.md) and the [implementation roadmap](ROADMAP.md) for delivery order.

Use Chess ThinkTwice 64 as the window title and CTT64 as the short name.

A Windows desktop app using Python, PySide6, python-chess, local Stockfish, SQLite and Matplotlib. No server. The player calculates, records a decision and then compares it with the game and engine.

## 1. Choose a player

Offer a Chess.com username, one pasted PGN or a built-in sample. The sample works offline and stays out of personal statistics. For Sync, only the public username is required. Trim whitespace, compare usernames case-insensitively and safely encode the username as one URL path segment. Never request a password or require account login.

- Read https://api.chess.com/pub/player/{username}/games/archives and fetch the listed public monthly JSON archives sequentially. Default to all available history. Date filters can narrow the import. Avoid downloading months outside the requested window.
- Cache successfully imported complete months. Refresh the latest mutable month and any previously partial months, including one final refresh after month rollover. Retry failed months on the next sync. Deduplicate by player and stable game identifier (UUID or canonical game URL). Repeated sync must preserve attempts, flags and analysis.
- Import completed standard live games for the requested player in Rapid, including classical-length games recorded as Rapid. Accept an explicit classical class if present. Preserve raw time control. Exclude Daily, blitz, bullet, variants and unrelated games. Identify the player's color from the game participants. Report unreadable games separately.
- Display progress and totals for new, existing, skipped and failed records. Handle invalid usernames, no eligible games, throttling and offline use distinctly. Respect retry guidance. Cancel between requests and keep completed work. Allow local training after sync without a network connection.
- Save the selected player locally. Switch games, drafts, history, statistics, flags and preferences together. Start in light mode and remember appearance, answer view and calculation preference per collection. Save one full-screen preference across launches for Home, training and Stockfish review. Stockfish configuration is separate from import.
- Store board appearance and named themes per collection. Start new players with Ocean and Minimal pieces at 95%. Preserve existing players’ automatic light/dark board and Classic pieces at 100% on upgrade. Apply changes to all on-screen boards, including variations and review. Keep printed worksheets grayscale and legal move markers off by default.
- List every game for the active player. Allow excluding and restoring multiple games, including games already evaluated. Skip excluded games in future sessions and background screening. Preserve drafts, history, cached analysis and the exclusion across sync. The same position in another game remains eligible unless separately excluded.
- Allow pasting a standard PGN into a separate offline collection. Choose a training color at import, keep the original PGN and index that side's main-line decisions. Keep existing games and attempts intact on repeated imports.

## 2. Create a session

Quick practice starts with one untimed position, immediate feedback and an option to continue. Exam starts with six positions, 120 minutes shared and one submission. Both offer Customize. Keep delayed feedback available. Accept any positive position count, one per game and no duplicate positions within a session. Choose shared time, per-position time or untimed independently. Changing count preserves duration and vice versa. Both timed modes accept positive durations in hours, minutes and seconds. Show the effective settings before starting and save them with the actual count. Resume uses that snapshot.

- Inclusive game end dates in local time, with no minimum age.
- Opening by ECO code or available opening name. Use available metadata, including PGN headers and opening URL slugs. Keep unknown openings selectable.
- Any combination of opening, middlegame and endgame. Skip the first 10 full moves by default. Allow zero and explain how to include early openings.
- Before the first session in a downloaded Chess.com collection, Quick practice requires a screened decision within −3 to +3 pawns, inclusive. Give equal weight to Blunder, Missed opportunity, Difficult defence and Critical decision. Use the current engine profile and all active filters. Keep Quick practice disabled until there is a match. Local PGNs and collections with existing sessions retain unrestricted Quick practice.
- Exam retains equal-weight stratified selection across all categories and inclusive bounds of −3 to +3 pawns from the player's perspective. Apply filters together. Allow adjustable bounds and unrestricted evaluation. Stratification or active bounds require matching screening results. An explicit switch to unrestricted random selection clears both constraints.
- Show how many eligible games remain. If too few, offer a shorter session or changed filters. Never silently relax exclusions.

### Background screening

Offer guided local Stockfish setup including automatic installation and selection of an existing executable. Keep an offline path without the engine. While the app is open, automatically screen all indexed decisions in the active player's included games. Start with decisions matching the current filters and publish results in batches. Show progress and allow pause and resume. Suspend screening during training and prioritize correction of submitted answers. Resume unfinished work on launch or return to Home. Stop workers and engine processes on exit. Isolate results by game, position and engine settings. Preserve completed work across interruptions. Use the [screening rules](../GLOSSARY.md#selection-and-practice).

## 3. Think and submit

Show an SVG board oriented with the player at the bottom, side to move, position count and clock. Show the game date, both usernames and their ratings at the time of the game on the board and printed worksheet. Offer 0–3 preceding full moves, default 2, ending immediately before the decision. Hide the continuation, engine, category and game result until correction.

Interactive calculation starts ready to record a move by drag or two clicks. Allow stopping, undoing and typing standard algebraic notation (SAN). Done restores the starting position. Strict calculation keeps the board static throughout the attempt and permits notation only, including in the branch view. Keep the calculation mode with the session.

Written lines and branches edit the same answer. Rank up to five candidates in descending order of preference. Rank one is the final decision. A move alone is enough. Preserve candidate reasons, ordered opponent replies and comments per continuation. Allow up to three continuation paths per candidate and ten plies per path including the candidate. A new move at an earlier point creates an alternative while retaining the original line. See [editing rules](UX.md#training).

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

Display the engine limits recorded with each comparison. Offer [review presets](UX.md#correction-and-statistics) and custom settings. Apply a nonzero time limit per search alongside the depth limit. Include the time limit in the comparison cache key and preserve compatibility with existing unlimited searches. Keep screening independent of review presets. Save the first completed comparison for history and statistics. Allow trying other settings without replacing that result or the submitted answer.

Open Overview first. Offer Branches and linked Compare views, showing the player's comments alongside the original game and available analysis. Keep submitted answers read-only. Retain tables and graphs under Analysis details. Select a line and ply to view its static board and copy its complete FEN. Support Evaluation and Delta as primary plots with Heatmap in detailed analysis. See [plot definitions](METRICS.md#review-plots).

History lists sessions, dates, player, mode, elapsed time, completion and a compact summary. Reopen attempts, including original text, variations, timing and corrections. Allow Favourite, Review later, Mastered and Exclude position. Exclude position blocks future selection even after sync, across games reaching the same position. Offer Exclude game separately after submission and in Stockfish review. Preserve history and allow explicit undo. Offer a manual Review later pool. Automatic scheduling is deferred.

Show a compact progress summary on Home and a dedicated Statistics page for historical trends. Use the same player perspective, eligibility rules and denominators as session review.

Use one local SQLite database named `ctt64.db`. Keep the original PGN once per player/game, decision references, settings snapshots, saved attempts, flags and reusable analysis. Use transactions for related writes. Preserve old history when defaults change. Keep legacy final flags authoritative and preserve answer order, including drafts beyond new limits. Never infer historical player rankings from unranked rows.
