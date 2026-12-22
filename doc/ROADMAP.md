# Redesign roadmap

Follow [SPEC.md](SPEC.md), [UX.md](UX.md) and [METRICS.md](METRICS.md). Deliver each milestone in reviewable steps. For each new behavior demonstrate a failing test, implement the smallest passing change and rerun nearby tests before continuing. Check visual changes separately on Windows. Use synthetic inputs and temporary databases in automated tests.

| Milestone | Player-visible result | Acceptance check |
|---|---|---|
| 1. Design | Shared vocabulary and interaction rules | Trace each decision to the specifications and preserve legacy scoring and answers. |
| 2. Visual foundation | Sidebar with player switching, navigation to existing actions and light/dark themes | Switch players and reopen the app. Check themes, drafts and history stay with their owner. Add Statistics navigation when that page exists. |
| 3. Onboarding and Home | Sample, PGN, Sync, resume and bounded background screening | Reach a board offline, interrupt preparation and run a correction without losing progress. |
| 4. Session setup | Quick practice, Exam and visible customization | Check clock independence, filters, exclusions, effective count and resume settings. |
| 5. Training | Recording, strict mode, ranked candidates and branches | Round-trip edits, shared prefixes and comments. Test limits, old drafts and feedback isolation. |
| 6. Correction | Overview, Branches, Compare and linked plots | Verify rankings, mover perspective, shared points, missing values, mates and FEN navigation. |
| 7. Statistics | Home summary and historical breakdowns | Reconcile counts with session review. Use synthetic examples of steady progress, endgame specialization and recovery after a slump. |
| 8. Polish | Keyboard navigation, resizing and clear recovery | Exercise small windows, display scaling, long lists, shutdown and failed imports or engine runs. |

Run the regression suite from the project folder with `.\.venv\Scripts\python.exe -m unittest discover -s unit_tests`. Keep personal databases and demo profiles out of routine test runs.
