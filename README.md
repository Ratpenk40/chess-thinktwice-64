<img src="assets/CTT64-Neon-Circuit.png" alt="CTT64" width="300">

# Chess ThinkTwice 64

**Would you play the same move again?** Revisit a position from one of your games with the next move hidden. Choose a move, jot down your reasoning, and predict your opponent’s reply. Then compare your choice with what you played in the game.

## Run on Windows

With Python 3 installed, open PowerShell in the project folder and run these commands. Only the last line is needed next time.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install PySide6 python-chess matplotlib
.\.venv\Scripts\python.exe -m ctt64
```

## Try one position

Click **Try a sample position** to play offline. The sample disappears when you leave.

1. Click **+ New player** in the sidebar, enter your Chess.com username and click **Add player**. Choose **Sync** to import finished standard games at all speeds. Or click **Paste PGN…**, paste one game, choose your side and collection, and click **Import game**.
2. After your first download, follow **Set up Stockfish** if prompted. Choose **Quick practice** as soon as a position is ready. Stockfish continues checking the active player’s games in the background. To skip setup, choose **New session → Unrestricted random**. For short games, choose **Include early moves**.
3. Play on the board or type a move like `Nf3`. Use **Show as branches** to explore replies. Rank your strongest candidate first, then click **Submit** to reveal the original move. Choose **Practice again** to continue.

**Exam** starts with six positions, 90 minutes shared and one submission. Changing the position count sets the shared clock to 15 minutes per position. You can then edit the total. The **Per position** clock also defaults to 15 minutes. Choose **Customize** under either preset to change the clock, feedback or filters. **Strict calculation** keeps the board fixed. **Unrestricted random** lets you train without screening.

For engine feedback, open **Settings** to install Stockfish on Windows x64 or choose your executable. After submitting, open **Compare with Stockfish**. Under **Analysis details**, click a plot point to see that position on the board.

Resume drafts on **Home** or search **History** with `Ctrl+F`. Open **Statistics** with `Ctrl+4`, choose a measure and break it down by **Phase**. Select **Endgame** to see your daily trend.

Open **Games** (`Ctrl+5`) to search, exclude or restore games. You can also tick **Exclude game** during review. Your drafts and history stay intact.

Switch players in the **Player** dropdown. Choose board colors and pieces in **Settings → Appearance** or use the palette button during training and Stockfish review. Each player has their own saved themes and **Dark mode** preference. **Full screen** (`F11`) applies across the app. Games and answers stay on your computer. [Keyboard shortcuts](doc/UX.md#keyboard-shortcuts)

## Choose games for training

**Home**, **New session** and **Games** share a time filter for each player or collection. Rapid and Classical start selected. Tick Bullet, Blitz or Daily to include them, or choose **All**. **Statistics** remembers its own selection and can break down a mixed session by time control.

On your first PGN import, accept **Local PGN** or type a collection name. **Import PGN file…** can match a player by name to select the training side for each game. Check the import summary for skipped games. For a single game, you can fill in the players, date and other details when pasting or use **Games → Edit game information** later. CTT64 uses the PGN time class, estimates it from the clock when possible and falls back to Classical. You can override it.

Use **+ New collection** to create another destination. In **Games**, you can rename a collection, move selected games or delete an empty collection without training history. Finish or cancel an active session before moving its games. Past sessions and answers stay in their original collection and keep their links to the games.

## Keep Chess.com games up to date

After upgrading, clear **From** and **Through** and run **Home → Sync** once per player to fetch older games at newly supported speeds and refresh the time classes of existing games. Sync includes all speeds regardless of the training filter.

Automatic sync is off by default. Select a player, open **Settings → Chess.com**, enable automatic sync and choose **OK**. CTT64 checks for games at startup and when you select that player. **Save and sync now** runs a check immediately, even with automatic sync off.

The check includes the day of the last successful update. If there is no saved update time, it starts on the day of the newest saved game or imports all available history for an empty collection. Existing games are skipped. The **From** and **Through** filters stay unchanged. Use **Home → Sync** to import a specific date range.
