# CTT64 test examples

Pick the case that can reveal the current mistake. These examples use the original CTT64 specifications. Prefer the current project contracts when they evolve. Follow existing function names, input types and test layout. Do not implement a feature just because it appears here.

## Scores and rankings

Use fixed, labeled engine results. Adapt the input to the perspective the public interface actually accepts. Never convert a score twice.

- **Black to train.** With White-centric best, selected and played scores of −60, −35 and +40 cp, the expected decision loss is 25 cp. In a separate case, improvement over the game is +75 cp. A small inversion from different searches must not create negative loss.
- **Opponent replies.** With White training, a best Black reply giving White −20 cp and an entered reply giving White +90 cp imply 110 cp loss for Black. The graph keeps White's perspective. Compare moves at the same parent. Adjacent plot samples cannot substitute for these comparisons.
- **Ranking.** A fourth-ranked move among five hits top-5 only. If five moves are legal but only three ranks returned, top-5 is unavailable. A separate forced search must preserve the original rankings.
- **Aggregation.** Keep missing scores distinct from zero. Check denominators as well as averages. A mate is a distinct outcome. Count the final candidate once. A shared continuation prefix counts once within an attempt.

## Legal variations and feedback

Use python-chess on a small legal position. After `1.e4 e5 2.Nf3 Nc6` and candidate `3.Bb5`, the continuations `a6 Ba4 Nf6` and `Nf6 O-O` both start after the same candidate. Reversing their order should leave both legal. An invalid line should keep the player's text and reveal no suggested reply. Delayed feedback must stay hidden until the session ends.

## Sessions and persistence

- Supply controllable elapsed times. A shared two-hour session with 123 minutes and four seconds used displays +03:04 and still accepts input. Review and closed time do not count. A per-position budget resets at the next position. Untimed attempts have no budget delta.
- Use a temporary database with the actual schema. Submit twice, then reopen through the public reader. Expect one frozen decision, preserved variations and comments, and one advance. A correction retry must leave the submitted answer intact.
- Reopen history after changing defaults. Check that stored settings and results remain visible without launching an engine.

## Import, sampling and analysis

Use synthetic monthly responses, legal short PGNs and fixed seeds. Repeating sync should preserve prior attempts. Repeat with a second player to check isolation. Verify eligible selections, one game per position and exclusion across transpositions. A position key for exclusions and full history for analysis serve different purposes.

Use recorded or synthetic UCI results for cancellation, retries, cache identity and missing lines. Changing an analysis setting must not silently reuse an incompatible result. Test observable outcomes such as resumed progress or stored rankings. A real engine smoke test, if requested and available, is separate from deterministic tests.

## Desktop behavior

Prefer a focused test of the underlying decision and a thin integration check for the visible interaction. Use available Qt testing tools for actions and signals. If the Windows UI cannot run locally, give a short manual check with the exact action and expected result. State that it remains unverified.
