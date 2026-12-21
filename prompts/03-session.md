# 03 • Complete a session

Follow AGENTS.md and SPEC.md sections 2–5. Add multi-position random sessions, phase filters from ENGINE.md, both feedback schedules, original game review, flags and manual review pool. Implement all clocks and draft resume. Keep engine-dependent features for later.

Test with controlled elapsed times. Verify +02:34 overtime accepts typing, next resets only the per-position budget, review time is excluded, reopening preserves elapsed time, and double submission advances once. Check player-scoped exclusions against a transposition, undo, review-pool precedence, scarce games and no feedback leaks.

Expose independent position count and time controls in session setup. Verify 1 untimed position, 4 positions sharing 30 minutes and 8 positions with 90 seconds each. Check invalid counts and durations, changing count without resetting time, insufficient games and restoring custom settings on resume.
