# 04 • Stockfish screening and selection

Follow AGENTS.md. Implement ENGINE.md through Sampling and the remaining session filters in SPEC.md. Support local executable selection, configurable analysis settings, cancellable background screening, caching and both sampling modes. Keep offline imports and prior records usable if the engine fails. Document Windows setup and how to select a local executable.

Use synthetic scores and fixed seeds to test both colors, category boundaries, missing ranks, mate scores, zero weights, shortages, uniform selection logic, cancellation and cache invalidation. Verify a repeat sync does not redo completed searches. Smoke-test a real engine if available and report the result separately.
