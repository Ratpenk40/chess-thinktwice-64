# Chess ThinkTwice 64 — Glossary

## Games and positions

**Training player**

The player whose decisions are being practised. Their color determines board orientation and evaluation perspective.

**Game collection**

The games, sessions, flags and preferences for a selected player, including separate local PGN and demo collections.

**Position**

A board state identified by piece placement, side to move, castling rights and legal en passant availability. Move counters are ignored. Different games and move orders can reach the same position.

**Game decision**

A specific occurrence of a position immediately before the training player's move in an imported game. Identified by the game and ply.

**Ply**

One move by one side. A full move comprises a White ply and a Black ply.

**Original move**

The move actually played at a game decision.

**Game phase**

The estimated opening, middlegame or endgame stage of a position. Distinct from the opening name or ECO classification of the game.

## Selection and practice

**Eligible game decision**

A game decision satisfying the active filters, exclusions and applicable screening requirements.

**Screening**

Preliminary engine analysis of game decisions for selection. It records the starting evaluation, original move loss and screening category.

**Screening category**

A classification based on the original move loss or the difference between the two best engine scores. It describes the original game decision independently of the training answer.

| Category | Screening rule |
|---|---|
| Blunder | Original move loss ≥ 200 cp |
| Missed opportunity | Original move loss ≥ 100 and < 200 cp |
| Difficult defence | Best–second gap ≥ 80 cp and best score < −50 cp |
| Critical decision | Best–second gap ≥ 80 cp and best score ≥ −50 cp |
| Several options | Best–second gap ≤ 20 cp |
| Other | No preceding rule applies |

Rules apply in order and require numeric scores for the relevant comparison.

**Random selection**

Sampling uniformly from eligible game decisions, subject to the session's uniqueness constraints.

**Stratified selection**

Sampling from screened game decisions according to category weights. Unfilled allocations are redistributed among remaining positive-weight categories.

**Session**

A saved selection of game decisions with common training settings. Each game and each position may appear at most once.

**Quick practice**

A starting preset with one untimed position and immediate feedback. The player can continue after review. Both Quick practice and Exam offer customization.

**Attempt**

The record of one selected game decision within a session, including its answer, thinking time and status. An attempt can be a draft, submitted, skipped or cancelled.

**Encounter**

A session in which the training player was presented with a position. Revisiting it within the same session counts once. Selection alone does not constitute an encounter.

**Position flag**

A player-specific annotation shared across occurrences of the same position. Favourite, Mastered, Review later and Exclude are independent flags. Exclude takes precedence during selection.

## Answers and feedback

**Candidate**

A proposed first move, optionally accompanied by a reason and one or more continuation lines. Candidate rank records the player's preference. Engine rank records Stockfish's ordering.

**Final decision**

The submitted first choice. Ranked answers use candidate one. Older answers retain their recorded final selection. Existing decision and continuation metrics evaluate this choice.

**Continuation**

An entered sequence of moves beginning with the opponent's reply to a candidate. Each continuation starts independently after that candidate.

**Reply**

A move by the opponent within a continuation. The first reply is the opponent's immediate response to the candidate.

**Branch**

A different continuation from a shared move sequence. Written lines and branches are two views of the same draft.

**Strict calculation**

Notation entry with the starting board fixed and no visual replay before correction. Interactive calculation allows recording moves on the board.

**Draft**

An editable, autosaved answer awaiting submission.

**Exam**

A feedback mode allowing attempts to be revisited and edited until the entire session is submitted together. Blank answers become skips.

**Review**

The inspection of saved answers, original play and any available engine analysis.

**Engine comparison**

Detailed Stockfish analysis comparing the submitted candidates, entered continuations, best play and original game. Also called correction in existing code.

## Evaluation and performance

**Evaluation**

An engine estimate expressed from the training player's perspective. Positive values favor the training player. One pawn equals 100 centipawns (cp). Forced mates are represented separately.

**Decision depth**

The engine search depth used to evaluate moves at the starting position during comparison.

**Continuation depth**

The engine search depth used to evaluate subsequent positions during comparison.

**Decision loss**

The centipawn loss of the final decision relative to the engine's best move, evaluated from the same starting position and settings.

`max(0, best score − final candidate score)`

**Original move loss**

The centipawn loss of the move played in the original game relative to the engine's best move. Screening and review may produce different values because their analysis settings differ.

**Change from game**

The signed difference between the final candidate score and the original move score. Positive values indicate improvement.

`final candidate score − original move score`

**Candidate generation loss** measures how much the best considered move trails the engine's best move. **Ranking loss** measures how much the final decision trails the best considered move. See [candidate metrics](doc/METRICS.md#candidate-generation-and-ranking).

**Evaluation delta** is the signed difference between two lines at the same ply. The reference is best play. Each line has its own resulting position.

**Mover loss**

The centipawn loss of a continuation move relative to the best available move, measured from the mover's perspective at the same parent position.

**Top-k hit**

An attempt whose final decision appears among the first *k* distinct ranked engine moves. The required ranking size is limited by the number of legal moves. Insufficient rankings make the metric unavailable.

**Strong reply**

An opponent move whose mover loss is at most 30 cp. This tolerance is provisional.

**Strong first reply anticipated**

An attempt in which at least one entered first opponent reply meets the strong reply threshold.

**Thinking time**

The time spent solving an attempt, measured by the live clock or entered manually for a paper exam. Review and time away from the board are excluded from live timing.

**Budget delta**

Thinking time minus the applicable time budget. Positive values indicate overtime. Shared budgets accumulate across attempts. Untimed sessions have no budget delta.

## Metric conventions

- Use completed engine comparisons for performance metrics.
- Count the final decision once per submitted attempt.
- Count identical continuation prefixes once per attempt.
- Compute each metric over its own available observations.
- Preserve missing values as unavailable. A missing value is distinct from zero.
- Exclude forced mates from numeric score differences while retaining applicable rankings.
