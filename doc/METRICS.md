# Metrics and test cases

Use the final selected candidate once per submitted position. Keep exploratory alternatives available for review. Omit skips, missing analysis and incompatible scores from the affected metric only. Show denominators and pending counts. Never treat missing values as zero.

## Decision quality

Convert engine scores explicitly to the training player's color, including when training Black. Use 100 centipawns (cp) per pawn. For each root let B be the best score, C the candidate score and G the actual game move score. Evaluate moves at the same parent and settings. With separate searches small score inversions are possible.

- Decision loss = max(0, B − C). Average centipawn loss is its arithmetic mean.
- Change from the game = C − G, signed. Positive means improvement. Average over matched pairs only.
- Top-1, top-3 and top-5 = fraction of ranked attempts where the selected move occurs in the first k distinct root moves. Match move identities, regardless of SAN formatting. Use min(k, number of legal moves). Require that many returned lines for that metric. Flag positions with fewer choices than k. Do not inject a forced candidate into the ranking.
- A forced mate is a separate outcome. Show who mates and the reported distance. Preserve rankings, omit numeric differences involving mate, and score a terminal draw as zero.

Example with Black training and White-centric scores of −60 best, −35 candidate, +40 game. Convert to +60, +35, −40. Loss is 25 cp and improvement is +75 cp. If the candidate ranks fourth among five, only top-5 hits. A candidate scoring +10 against a game score of +35 gives −25 cp change.

## Calculation and opponent replies

Provisional V1 measure — report move losses and counts before introducing a combined accuracy score. For every entered continuation move, convert both parent scores to the color making that move. Loss = max(0, best available score − entered move score). Separate the player's subsequent moves from the opponent's replies. A high opponent loss means the line assumed a weak reply.

For the final candidate report the fraction of subsequent player moves within 30 cp of best and the fraction of opponent moves within 30 cp of best. Label the tolerance as provisional. Count identical shared prefixes once per attempt using the full move path. No continuation means unavailable. Also show whether any proposed first opponent reply was within tolerance. This distinguishes finding a strong reply from also exploring weaker ones.

Example with White training, after White's candidate the best Black reply gives White −20 and a proposed reply gives White +90. Black sacrificed 110 cp. A second reply giving White −10 loses 10 cp. Strong replies found = 1/2 and at least one strong first reply was anticipated. No penalty to White's first-move metric.

## Time

Show elapsed thinking time per position, signed time relative to the applicable budget, and session totals. In shared mode compute the delta cumulatively. Pair time and decision loss in session history. Avoid claiming that time caused improvement. Example with 120 minutes shared and 123 minutes 4 seconds used gives +03:04. Untimed attempts have no budget delta.
