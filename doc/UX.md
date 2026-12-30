# Chess ThinkTwice 64 interaction design

The player should be able to start thinking about chess before learning how to configure Stockfish. Keep the board prominent and the next action visible. Preserve existing saved answers and keep engine feedback hidden until submission.

## Navigation and appearance

Keep the active player visible in the sidebar. Offer Home, New session, History, Statistics and Settings outside training. Clearing the Player field opens the saved collections. Offer **+ New player** in that list and below the field. Save the Chess.com username locally when the player clicks **Add player**. Return to Home and let the player choose Sync. Update drafts, history, progress and preferences together. Keep local PGN and demo collections distinct from online accounts.

Start in light mode and remember each player’s light/dark switch. Dark mode uses charcoal surfaces. Keep the transparent CTT64 logo on the sidebar. Use muted cyan and violet accents for selection and focus. Pair color with labels, visible focus, selection marks and keyboard access. Hide the sidebar during calculation. There is no separate focus mode.

Open **Settings → Appearance** or the palette button during training and Stockfish review. Preview changes live without interrupting the clock, recording or the displayed line. **OK** saves the changes and **Cancel** restores the previous board. Allow players to save several named themes and confirm before replacing or deleting one.

Pair any of Classic, Walnut, Ocean, Tournament, Slate, Forest, Midnight and CTT64 with Classic, Minimal, Carved or Pixel pieces at 75–100% size. **Automatic** switches between Ocean in light mode and Tournament in dark mode. Reset to Ocean and Minimal at 95%, with inside coordinates, last move and selection highlights on. Under **Advanced appearance**, offer custom square and highlight colors, outside or hidden coordinates, a border and optional legal move markers. Show markers only when selecting a piece during interactive recording, including exams. Strict calculation keeps the board read-only.

Remember **Full screen** across launches and apply it to Home, training and Stockfish review. Keep a visible way to leave each screen. Ensure the selected item in a dropdown is readable in both themes.

Open **Games** from the sidebar to search the whole active collection by date, opponent, side, result, opening or time control. Filter by Included or Excluded and use Ctrl or Shift to select several games to exclude or restore. After submission and during Stockfish review, **Exclude game** skips that game in future sessions. **Exclude position** skips that position wherever it recurs.

## First visit and Home

1. Lead with “Would you play the same move again?” Offer username and Sync, Paste PGN and Try a sample position. Preview the sample board in the current theme.
2. After the first Chess.com download, show “Finding interesting positions…” with Stockfish progress. Enable Quick practice as soon as a matching decision is available at a batch boundary or pause. Keep the reason for the choice hidden. Offer Stockfish setup when needed. If nothing matches, suggest adjusting filters or choosing Unrestricted random. If every game is excluded, point to Restore games in Games.
3. On return, emphasize resuming the last draft. Show the session, progress and clock, plus access to other drafts. Provide New session, recent reviews and a small progress summary.
4. Expose Stockfish setup and advanced limits in Settings. Show progress as screening continues automatically through all included games. Let players pause and resume. A manual pause lasts for that player until resumed or the app restarts. A missing engine must leave unrestricted practice available.

## Session setup

Show Quick practice and Exam with their effective position count, clock and feedback. Each has a visible Customize action. Keep dates, opening, phases, skipped moves, Review later, selection and evaluation bounds together. Explain any screening requirement next to its control. Display the eligible count and keep the player's exclusions intact.

## Training

In an exam, show the clock, total time spent and time on the current position together. Show cumulative time below each position number or alongside it in the dropdown. Revisiting a position adds to its time. A dash means unvisited or missing. In paper mode, show the total of entered times and keep the live clock paused.

Keep the board and answer editor side by side when space permits. Show the side to move, position index, clock, preceding moves and matchup. Mark answered and blank positions in the exam navigator. Use numbered buttons for up to six exam positions and a dropdown for longer exams. Offer Save and exit, print and paper timing where applicable. Confirm submission with the answered and skipped counts.

- **Input.** Allow SAN entry and automatic board recording. The first board move creates the candidate and later moves extend its line. Show the active line, Undo and Done. Turning recording off restores the starting board without removing text.
- **View.** Show as branches switches the same answer between written lines and a tree. Preserve ranks, comments, reasons, incomplete text and the active line. Keep invalid text editable in the written view. Draw only legal prefixes. Switching views never submits, changes rank or resets time.
- **Exploration.** Selecting a node in interactive mode replays to that position. A different move there forks the line. For example, after recording g4 b5 g5, select g4 and play Rc8 to keep both replies. Reusing a shared prefix must never silently replace another comment or continuation.
- **Ranking.** Give candidates and opponent replies an explicit order using drag or arrow controls. Mark candidate one as the decision. Moving a candidate moves its entire subtree and notes. Browsing the tree leaves ranks unchanged.
- **Limits.** Up to five candidates, three complete continuation paths per candidate and ten plies including the candidate. **Expand all** starts on. Turn it off to collapse inactive candidates. Only the selection gets a board preview. Explain a limit before accepting another move and preserve the draft. Existing longer answers remain accessible.
- **Strict calculation.** Keep both answer views available as notation. Suppress movable pieces, board previews, replay and comparison until feedback unlocks.

## Branch layout

Training and Stockfish review start with about 40% of the width for the board and 60% for the tree. Drag the divider beside the board or the one below the tree. Each player’s divider positions are saved separately for training and review.

Zoom with **−**, **+** or Ctrl+mouse wheel. Click the percentage to reset to 100%. **Fit width** keeps all branches side by side and allows vertical scrolling. **Fit all** shows the entire expanded tree. Each candidate has a color and a heavier line marks the selected path.

## History

Select a finished or cancelled session and choose **Delete session**. Show the player and session in a **Yes / No** confirmation with **No** selected. Deleting removes the session’s answers, times and reports, then refreshes History and Statistics. Keep games, flags, cached searches and drafts. If Stockfish is still reviewing that session, ask the player to retry when it finishes.

## Correction and statistics

The bar to the left of each Stockfish review board follows the displayed position. The player’s color is at the bottom. Positive scores favor the player and negative scores favor the opponent. The bar is split evenly at zero and changes more slowly for large advantages. **M3** means the indicated side mates in three. A dash means no evaluation is available for that position.

Show the engine version, preset, perspective, decision and continuation depth limits, line count, threads and time limit on every review tab. **Engine settings** opens the recorded limits for editing. **Analyse again** tries changes in this review and returns to the same tab. A cancelled or failed search leaves the previous view intact. Set defaults for future reviews under **Settings → Stockfish**.

| Review preset | Decision depth | Continuation depth | Lines | Max time per search |
| --- | ---: | ---: | ---: | --- |
| Fast | 10 | 8 | 3 | 1 second |
| Standard (default) | 14 | 11 | 5 | No time limit |
| Deep | 18 | 14 | 5 | No time limit |

Presets keep the configured threads and hash size. Edit any limit directly for a custom search. The time limit applies separately to each search within a review.

Open **Overview** with the original move, final decision, engine choice, rank comparison and notes. Show pending or failed analysis with a retry action. **Branches** overlays the player's moves, best play and original game with individual visibility controls and distinct labels. Offer independent checkboxes for Stockfish lines 2, 3 and 4 as they become available. Leave these alternatives off by default. **Compare** allows two independently selected lines with linked stepping, stopping at available moves. Keep correction read-only.

Under **Analysis details**, let the board grow with the window. Keep move navigation and FEN copy under the board, with plots, engine lines and move details alongside it. Offer Evaluation and Delta first, Heatmap for detail. Toggle the entered variation, candidate plus best play, best play and original game independently. Changing variation updates the corresponding candidate line. Clicking a point selects its line and ply. A move tick steps the board along the selected line. Keep the same ply where available and show when a line ends. The [metric definitions](METRICS.md) govern all scores.

Statistics should answer where the player improves, which openings and phases remain hard, whether good moves were considered but ranked poorly, how accurately replies were anticipated and how results vary with thinking time and repeat encounters.

Group closed sessions by training date. Selecting a point in the session date chart highlights its row. For other breakdowns, selecting a row filters the daily trend to that group. Keep undated sessions in the totals and table. A training day with no measurement breaks the line. Show pending analysis separately and give each rate its own denominator.

Group thinking times at 1, 5 and 15 minutes. Each boundary starts the next group. Keep unknown times separate from zero.

## Keyboard shortcuts

| Window | Keys | Action |
|---|---|---|
| Main | `Ctrl+1` through `Ctrl+4` | Open Home, New session, History or Statistics |
| Main | `Ctrl+5` | Browse games and manage exclusions |
| Main, training and Stockfish review | `F11` | Switch between full screen and windowed mode |
| Main | `Ctrl+L`, `Ctrl+F`, `Ctrl+,` | Choose a player, search History or open Settings |
| New session | `Ctrl+Enter` | Start training |
| Training | `Ctrl+N`, `Ctrl+B`, `Enter` in the tree | Add a candidate, switch views or visit a branch |
| Interactive training | `Ctrl+R`, `Alt+Backspace`, `Esc` | Toggle recording, undo a recorded move or stop recording |
| Saved sessions | `Ctrl+S` while training | Save and exit |
| Exam | `Alt+Left`, `Alt+Right` | Move to the previous or next position |
| Stockfish review | `Ctrl+1` through `Ctrl+4` | Open Overview, Branches, Compare or Analysis details |
| Compare and Analysis details | `Left`, `Right` | Step back or forward one move |
| Failed analysis | `Ctrl+R` | Retry analysis |

## Local design references

The preview files are optional, untracked examples. The behavior above remains usable without them.

| Area | Files under `previews/` |
|---|---|
| Appearance | `01-modern.png`, `02-minimal.png` |
| Training and comparison | `06-branches.png`, `08-compare.png` |
| Correction | `correction/01-overview.png`, `correction/02-branches.png`, `correction/03-compare.png` |
| Plot interactions | `correction/plots/balance.html` (Waterfall remains exploratory) |
