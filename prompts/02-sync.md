# 02 • Username to training board

Follow AGENTS.md and SPEC.md sections 1–3. Replace the fixed runtime example with a username field, Sync and local player selection. Keep the example as a test. Implement incremental public archive import. Add inclusive dates and opening filters. Draw a random decision from the selected player's actual moves with configurable prior context and skip count. No engine yet.

Use mocked archive data covering White, Black, mixed-case handles, long Rapid, blitz, Daily, malformed PGN, an empty range and a partial month. Sync twice with one newly added game. Verify no duplicates, preservation of answers and recoverable network failure. Check the board never displays the move to predict.
