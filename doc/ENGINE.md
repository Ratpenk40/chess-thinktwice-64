# Analysis and sampling

## Two passes

Use a locally selected Stockfish executable through python-chess UCI. Sync can finish without it. Offer screening after import, show progress and let the user cancel and resume. Prioritize games matching active filters. Avoid screening every position in years of history before the first session.

Adjustable defaults are screening depth 10, decision depth 14, continuation depth 11, one thread, 128 MiB hash and five correction lines. Use decision depth for all searches at the starting position and continuation depth at subsequent positions, including forced moves at each depth. Bound settings by engine capabilities. Screening needs only two ranked moves and the played move's score when missing. If correction requests fewer than five lines, respect it and mark unavailable rankings in METRICS.md.

Replay the main line. Take only positions immediately before a move actually played by the selected player. Save game and ply references. Preserve move history for repetition and the halfmove clock for draw rules. Cache completed searches by game, ply, engine version, options, depth, line count and any forced root move. Reuse work across sessions. Keep screening and correction results distinct. Checkpoint between searches.

## Eligibility

Apply SPEC.md filters before sampling. Proposed transparent phase heuristic, in priority order:

1. Endgame if total remaining non-pawn material across both sides is at most 20 points (Q=9, R=5, B=N=3, kings ignored).
2. Opening through full move 15.
3. Middlegame otherwise.

Treat these boundaries as approximations. Use the first four FEN fields with legal en passant for same-position exclusions and session deduplication. Use the complete position and history for scoring. Retain trivial moves, forced recaptures and single legal moves unless excluded. Never reveal screening scores or labels while solving.

## Sampling

Random mode draws uniformly from the remaining eligible positions, then removes the selected game and all duplicates of the chosen position. Use a seed for reproducible tests. A partially screened pool must be clearly identified.

Stratified mode uses the following mutually exclusive screening labels, first match wins. Each is a numerical proxy. All scores are in centipawns from the player's perspective. Gap is best minus second-best. Loss is defined in METRICS.md.

| Label | Proposed rule |
|---|---|
| Blunder | Original loss at least 200 |
| Missed opportunity | Original loss at least 100 and below 200 |
| Difficult defence | Best below −50 and gap at least 80 |
| Critical decision | Gap at least 80 |
| Several options | Gap at most 20 |
| Other | Remaining positions including insufficient numeric comparisons |

Start with equal weights. Allow nonnegative weights and reject an all-zero selection. Allocate slots proportionally by largest remainder, breaking ties randomly. Draw without replacement as above, starting with scarce groups. Redistribute unavailable slots among remaining positive-weight groups. Show any shortfall without revealing upcoming categories. Shuffle presentation order. Do not claim to classify tactical or positional intent.

## Correction

Run a fresh or matching cached deep analysis at the initial position. Use the same settings for comparisons. For a candidate outside the ranked list, search with that root move forced. Keep the original ranking intact. Evaluate the actual game move the same way.

Save the ranked root variations with their scores. In review, let the player step through the first eight plies of up to four lines directly on the board. Use the root search for these alternatives. Keep the independently evaluated comparison paths below unchanged.

For each proposed line show a common starting score and successive evaluations after each half-move. Compare four paths from the same root:

1. The exact entered line, including the opponent replies.
2. The candidate followed by Stockfish's best continuation for both sides.
3. Stockfish's best line from the initial position.
4. The original game continuation.

Use a common display horizon of at least the submitted line length, initially eight plies for comparisons, truncated when the game or principal variation ends. Evaluate each displayed node independently with best play from that node. Never reuse the root score as every point. For per-move loss compare moves searched at the same parent per METRICS.md. Adjacent graph differences may differ slightly from parent-based losses.

Plot ply against pawns with a zero line, distinct labels and a table of SAN, evaluation and mover loss. Keep the player's sign when Black moves. Mark forced mates and terminal outcomes explicitly. Break numeric plots at missing or mate scores. Preserve every FEN. A retry should fill missing analysis without altering submitted answers.

## References for implementers

- [Chess.com public data](https://www.chess.com/news/view/published-data-api)
- [Chess.com classical time controls](https://www.chess.com/terms/classical-chess)
- [python-chess engine API](https://python-chess.readthedocs.io/en/latest/engine.html)
