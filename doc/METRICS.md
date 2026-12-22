# Metrics and test cases

Count each submitted position once. Use the final decision for existing performance metrics. Use the full candidate set for the four new measures below. Omit skips, missing analysis and incompatible scores from the affected metric only. Show denominators and pending counts. Never treat missing values as zero.

## Decision quality

Convert engine scores explicitly to the training player's color, including when training Black. Use 100 centipawns (cp) per pawn. For each root let B be the best score, C the candidate score and G the actual game move score. Evaluate moves at the same parent and settings. With separate searches small score inversions are possible.

- Decision loss = max(0, B − C). Average centipawn loss is its arithmetic mean.
- Change from the game = C − G, signed. Positive means improvement. Average over matched pairs only.
- Top-1, top-3 and top-5 = fraction of ranked attempts where the selected move occurs in the first k distinct root moves. Match move identities, regardless of SAN formatting. Use min(k, number of legal moves). Require that many returned lines for that metric. Flag positions with fewer choices than k. Do not inject a forced candidate into the ranking.
- A forced mate is a separate outcome. Show who mates and the reported distance. Preserve rankings, omit numeric differences involving mate, and score a terminal draw as zero.

Example with Black training and White-centric scores of −60 best, −35 candidate, +40 game. Convert to +60, +35, −40. Loss is 25 cp and improvement is +75 cp. If the candidate ranks fourth among five, only top-5 hits. A candidate scoring +10 against a game score of +35 gives −25 cp change.

## Candidate generation and ranking

For new answers, the player's first candidate is the final decision. Use the recorded final flag for earlier answers. Keep the player's order separate from the engine ranking. Compare distinct legal moves at the same parent, settings and player perspective. Let M be the highest numeric score among the player's candidates.

| Measure | Per submitted position |
|---|---|
| Best move considered | Did the engine's first ranked move occur anywhere in the answer? Requires a returned first move. |
| Best candidate selected | Did the player choose a candidate scoring M? Count ties as hits. |
| Candidate generation loss | `max(0, B − M)` cp |
| Ranking loss | `max(0, M − C)` cp |

The last three require comparable numeric scores for every candidate. Generation loss also requires a numeric B. A forced mate can still match by move identity. Keep one-candidate answers identifiable when showing selection rates, since choosing the best of one is automatic. Show the multi-candidate sample separately. Never promote a forced search into the ranked engine list.

Example with White to train and B = +53 cp. The player ranks h4 (+22), a3 (+31), g4 (+53). Stockfish ranks g4 first. The player considered the best move, chose a weaker one, lost 0 cp in generation and 31 cp in ranking. With B ≥ M ≥ C these losses sum to decision loss. Search inversions can break this equality. Preserve measured values and existing loss definitions.

## Calculation and opponent replies

Provisional V1 measure — report move losses and counts before introducing a combined accuracy score. For every entered continuation move, convert both parent scores to the color making that move. Loss = max(0, best available score − entered move score). Separate the player's subsequent moves from the opponent's replies. A high opponent loss means the line assumed a weak reply.

For the final candidate report the fraction of subsequent player moves within 30 cp of best and the fraction of opponent moves within 30 cp of best. Label the tolerance as provisional. Count identical shared prefixes once per attempt using the full move path. No continuation means unavailable. Also show whether any proposed first opponent reply was within tolerance. This distinguishes finding a strong reply from also exploring weaker ones.

Example with White training, after White's candidate the best Black reply gives White −20 and a proposed reply gives White +90. Black sacrificed 110 cp. A second reply giving White −10 loses 10 cp. Strong replies found = 1/2 and at least one strong first reply was anticipated. No penalty to White's first-move metric.

Preserve reply order for review. The existing strong-first-reply measure continues to credit any qualifying first reply. Scoring the order of replies is deferred.

## Review plots

Use the training player's perspective even for Black and even on the opponent's turn. Each series starts at the common starting evaluation. Best play follows the engine's first line at the root. Candidate plus best play fixes the candidate and follows the engine's first line from the resulting position. The entered variation follows exactly the submitted moves. Original game follows the imported moves. Re-evaluate each resulting position at continuation depth. End each series at its last available point.

| Plot | Value at ply i |
|---|---|
| Evaluation | Position score in pawns |
| Delta | Line score minus best-play score at the same ply, in cp. Negative favors best play. |
| Heatmap | Current score minus the preceding score on that line, in cp. No change value at the start. |

Leave gaps for missing or nonnumeric evaluations. Show terminal outcomes separately. Require both samples for each subtraction. A selected point identifies a line **and** a ply, including where lines overlap. Later searches can differ from root estimates. Never substitute a plot difference for decision or mover loss.

For example, root scores +53 and +22 cp give a decision loss of 31 cp. Re-evaluations of +52 and +12 after the first reply give a delta of −40 cp. An alternative reply evaluated at +39 gives −13 cp at the same ply.

## Historical statistics

Group by training session date and player. Include undated history separately. Display counts, pending analysis and unavailable timing alongside the applicable denominators. Compare decision loss, change from game, top-k hits, candidate generation and ranking, continuation quality and strong replies over time. Allow breakdowns by opening, phase, time spent and prior encounters. Use earlier presented sessions for repeat comparisons. Distinguish changes in sampling, engine settings and calculation mode from changes in performance.

## Time

Show elapsed thinking time per position, signed time relative to the applicable budget, and session totals. In shared mode compute the delta cumulatively. Pair time and decision loss in session history. Avoid claiming that time caused improvement. Example with 120 minutes shared and 123 minutes 4 seconds used gives +03:04. Untimed attempts have no budget delta.
