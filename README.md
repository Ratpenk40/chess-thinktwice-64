# Chess ThinkTwice 64

Practice timed or untimed sessions from a player's public Chess.com games.
You need only a username to import games. Stockfish is optional for random
practice and required for screening and engine comparisons.

## Windows setup

From the repository folder in PowerShell, use a 64-bit Python installation
with pip. These commands use the virtual environment directly.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6 python-chess matplotlib
```

## Launch

```powershell
.\.venv\Scripts\python.exe -m ctt64
```

## Stockfish setup

The app automatically uses Stockfish 19 when installed at
`%LOCALAPPDATA%\ctt64\engines\sf_19\stockfish-windows-x86-64-universal.exe`.
To override it, open **Stockfish and selection**, click **Choose executable**
and select a different Stockfish `.exe`. Click **OK** to remember your choice.
**Use default** restores the installed version.

If Stockfish is missing, download the [official Windows build](https://stockfishchess.org/download/)
for your processor, extract the ZIP and select the executable as above.
The app runs the engine locally.
Matplotlib draws the comparison graph.

The defaults are screening depth 10, decision depth 14, continuation depth
11, one thread, 128 MiB of hash and five ranked correction lines. When
upgrading from a single correction depth, the old default of 18 becomes
14. Other decision depths are kept. Changing either review depth starts
a separate comparison cache and keeps your screening results.

**Analyse in the background while solving** is on by default. Stockfish
starts on the current position, best play and the original game. Once free,
it also analyses legal lines from your autosaved draft. The scores stay hidden
until review. Turn this off under **Stockfish and selection** to save CPU
and battery while training.

Submitting or closing the board stops background work. **Compare with
Stockfish** reuses completed searches and runs any that are still missing
for the submitted answer. There is no need to screen your games again.

## Sync and train

1. Enter a public Chess.com username and click **Sync**. Leave the dates
   blank for all available history, or use inclusive local game end dates
   in `YYYY-MM-DD` format. Dates apply to both sync and training.
2. Choose an opening or type part of a name or ECO code. Clear the field
   for all openings. The default skips 10 full moves. Set it to 0 to
   include early openings and short games.
3. Choose any combination of opening, middlegame and endgame. The phase
   filter estimates endgames from material and treats moves through 15
   as the opening unless the endgame rule applies.
4. Open **Stockfish and selection** and screen a batch. The default is
   **Stratified** with equal category weights and an inclusive range of
   **−3 to +3 pawns**. To practise without screening, select **Random**
   and uncheck **Restrict evaluation**. Click **OK**.
5. Set the number of positions, clock and feedback schedule. Click **Train**.
   The app draws from eligible moves, using each game and each
   position at most once per session, even if the same position occurs
   in multiple games or screening categories. If the draw falls short, you can accept the
   shorter session or go back and adjust the filters.
6. Check the game date, players and ratings above the board. The board and
   printed exam show the training player first. Ratings come from the
   game's saved PGN. A dash means the rating was unavailable. Use the dropdown
   below it to see up to three preceding full moves. The board stops
   immediately before the player's move.
7. Type your move in standard algebraic notation or click **Record** beside
   a reply row and play the moves on the board. Optionally add a reason,
   alternative candidates and independent reply lines with comments.
   Mark your final decision and click **Submit**, or use **Skip**. In
   Exam mode, submit all positions together.

### Paste a game

Click **Paste PGN**, paste one standard game from the normal starting
position, choose **White** or **Black** and click **Import game**.
The app selects **local pgn** in the player list. This collection has its
own games, sessions and flags. Import works offline. Switch back to a
Chess.com username to return to that player's history.

Training follows the main line for the side selected at import. Repeating
the same players, date and moves keeps the original game and side.
Clear the date filters to include games without a full date. Set **Skip
full moves** to 0 for short games. The same screening settings apply to
both sources. For a single game, choose one position.

### Exam mode

**Exam (edit until submission)** is the default under **Feedback**.
Use **Previous**, **Next** or the position list to move between
the six positions. This also works with a custom count. You can leave a
line unfinished and come back to edit it. **Resume session** returns to
the last position you viewed. The shared clock covers all visits, while
a per-position clock resumes where you left it on each board.

Click **Finish exam** to validate every answer. Fix any errors at the
indicated position. The confirmation shows how many answers will be
submitted and how many blank positions will be skipped. Confirming locks
all answers and clocks together and unlocks review.

### Solve on paper

1. Click **Print exam** below the board. Use the preview's printer button
   to print or choose **Microsoft Print to PDF**. Each page shows two
   positions and the session number. Close the board to pause.
2. Record your moves, notes and time spent on each position in minutes
   and seconds. Use the time for that position alone.
3. Later, choose the matching number under **Session** and click
   **Resume session**. Set **Exam timing** to **Enter times from paper**.
4. Enter each position's moves and time. You can close, reopen and edit
   the exam until you confirm **Finish exam**.

Paper timing applies to the whole exam and can be enabled before printing
or after resuming. Only the times you enter count towards the total.
Zero means unknown and appears as a dash. Switching back to **Live clock**
restores the separately saved live times. Neither mode counts time while
the app is closed automatically.

### Record moves on the board

Drag a piece or click its starting and destination squares. If the candidate
is empty, the first move fills it. Subsequent moves go into the selected reply
row. **Undo last move** takes back moves from the current recording. **Done**
keeps the notation and restores the original board. The clock keeps running.

Use **Add reply** and **Record** to explore another response to the same
first move. Use **Add candidate** for a different first move. Recording an
existing line continues from its last move.

### Screening and selection

After sync, set the ordinary filters first. In **Stockfish and selection**,
click **Save engine settings and screen next batch**. Each batch picks
unscreened positions matching those filters. Cancel at any time and repeat
to continue. Completed searches stay in SQLite.

Unrestricted **Random** uses all eligible moves. Enabling evaluation bounds
or **Stratified** uses just the screened portion shown on the setup screen.
Bounds are inclusive, in pawns from the training player's perspective.
Mate scores have no numeric value. Stratified weights change the mix of
positions. A zero weight removes that group. If a group runs out, remaining
slots go to other positive-weight groups. See [sampling rules](doc/ENGINE.md).

Use **Blunders only** to practise positions where your original move lost
at least 2 pawns compared with the best move at screening depth. **Missed
opportunity** covers losses from 1 to under 2 pawns. The evaluation range
filters the starting position independently. **Equal weights** restores
the full mix. The saved screening category appears in review.

## Clocks and resume

The default is six positions sharing two hours. **Shared** carries unused
time and overtime forward. **Per position** starts each decision with the
chosen duration (20 minutes by default). **Untimed** shows elapsed time.
You can keep typing and submit in overtime, shown as `+MM:SS`.

Close the board to pause. Under **Session**, select **New session** to
start another exam while keeping existing drafts. Each player can have
multiple unfinished sessions, with one board active at a time.
Choose a session by number and date and click **Resume session** to
continue the first unfinished decision (the last viewed position in an exam)
with the saved draft and clock.
Time spent reviewing or away from the board does not count.

The board and worksheet show how many other sessions for the same player
have already presented this position. Reopening a board or going back to
edit an answer does not add another encounter. A position selected for an
exam but never opened in the app does not count.

To start over, close the board and click **Cancel session** beside **Resume
session**. Confirm to end the session permanently. Saved answers and unfinished
drafts remain read-only in history. Screening results stay available for **Train**.

## Review and flags

With immediate feedback, review the original game after each submission or
skip, then click **Next position**. With delayed feedback, the next board
opens automatically and review unlocks after the final position. Choose a
completed session and click **Review session** to revisit answers.

Select a move under **Original game** to see the board after it. **Copy FEN**
copies the displayed position. Flags always apply to the training decision.
Mark **Favourite**, **Mastered**, or **Review later** independently. Select
**Review later positions only** in setup to practise those positions with
the other filters still applied.

**Exclude** blocks the same position across this player's games, including
the review pool. Reopen the decision and uncheck **Exclude** to undo it.

### Compare lines and read the summary

Click **Compare with Stockfish** in review to analyse that position.
The graph aims to open within about 15 seconds, sooner when results are
ready. Pending scores fill in automatically while you explore the lines.
Closing the graph lets analysis continue while the app stays open.
Reopen the comparison to follow progress or retry an interrupted search.
Session metrics use only complete comparisons.

Progress shows the line number and the current half-move within that line.
**Original game** follows play from the decision for up to eight half-moves
or the length of your longest entered variation, whichever is longer. It
stops sooner if the game ends.

**Engine lines** shows Stockfish's best move and up to three alternatives
from the starting position. Each row shows its starting evaluation in
pawns and up to eight half-moves. **Your move** and **Played in game**
identify first moves that match your final answer and the original game.
Click a move to see it on the board. Use the left and right arrows to step
through that line or **Start** to return to the decision. A reduced
**Correction lines** setting or fewer legal moves can limit the list.

Choose an entered line to compare it with best play after your candidate,
best play from the start and the original game. Exploring another engine
line keeps these graph paths unchanged. Click a graph point or a row in
**Move details** to update the board and copy its FEN.
The chart uses the training player's perspective. Mate scores
break the numeric line. Mover losses use two scores at the same parent
position, so they can differ from adjacent chart values.

Select a completed session and click **Summary** for thinking time, decision
loss, change from the original game, rankings and reply counts. Positive
change means improvement. Only the final candidate counts. Skips and pending
analyses contribute time but no decision scores. A dash means unavailable.
Reduced line counts can leave top-3 or top-5 unavailable. The 30 cp reply
tolerance is provisional. See [metric definitions](doc/METRICS.md).

To fill a pending result, open **Review session**, choose the position and
click **Compare with Stockfish**. Reopening an analysed position or summary
uses its saved results even after changing the engine settings.

## Local data

Sync imports completed standard live Rapid and classical games, including
long Rapid games. It saves completed downloads month by month. Use **Sync**
again to pick up new games or retry after a connection error. Select a
previously synced player from the dropdown to train offline.

Games and answers stay in `%LOCALAPPDATA%\ctt64\ctt64.db`. The database
also holds timing, comments, session settings, engine profiles, ranked
search results and comparison paths with positions, scores and losses.
Partial reports are marked incomplete. Completed comparisons retain their
metrics and the underlying data for future reports.

New sessions retain the requested and actual counts, the filters and,
when screening was used, each selected position's score and category.
Each submitted, skipped or cancelled answer records its finish time in UTC.
Older entries without this information remain unchanged. Autosave keeps
the latest draft for each position. It does not keep a log of every edit.

The first launch after upgrading indexes existing games and keeps each prior imported-game
exercise as an untimed, single-position session. The original
fixed example is now a test. Its old answer stays in the database and
doesn't appear under any Chess.com player.

## Run tests

The tests use Qt offscreen, synthetic archives and temporary databases.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```
