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

1. Enter your Chess.com username and click **Sync** to import rapid and classical games. Or click **Paste PGN…**, paste one game, choose your side, and click **Import game**.
2. Choose **New session** in the sidebar and open **Stockfish and selection…**. Choose **Random** and uncheck **Restrict evaluation in pawns** to start without screening. For engine feedback, select your Stockfish `.exe` here too. Click **OK**.
3. Set **Positions** to **1** and **Clock** to **Untimed**. The first 10 full moves are skipped by default. Set **Skip full moves** to **0** to include them.
4. Click **Train** and enter your move in algebraic notation (for example, `Nf3`). Notes and variations are optional.
5. Click **Finish exam** and confirm to reveal the original move. If you set up Stockfish, click **Compare with Stockfish** to see its recommendations.

Return to **Home** to resume a draft or **History** to review a session. Switch players in the sidebar. Each player keeps their own **Dark mode** setting. Games and answers are saved locally for offline practice.
