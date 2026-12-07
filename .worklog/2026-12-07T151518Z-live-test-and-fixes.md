**Their words:**

> Open the PR, I'll merge it when ready. Claude CLI is now logged in

**What I did:**

- I opened PR #2 (`feat/claude-md-import` into `main`) and bound it to this session. The repo has no CI.
- I wrote `tests/live.py`, which plays real `claude -p` sessions with only the plugin loaded (same flags as `try-plugin`) against a throwaway project. It prints the tool calls and what the plugin kept after each session. I ran 13 scenarios.
- Live results:
  - The pnpm rule was recalled in later sessions.
  - `npm` got a warning the first time and was blocked the second.
  - `make test` failing then `make test-unit` working became a lesson that the next session used.
  - The zod rule was applied in `src/api` and not in `src/web`.
  - The checkout edit was refused before the redesign branch merged and allowed after.
- The live run exposed a bad bug: a one-off "Don't run anything, just answer with the command" was saved as a permanent rule and stopped later sessions from running commands. I fixed capture to skip one-off instructions ("just", "anything", "yet", "this time"…) unless something makes them lasting, and to keep a bare "don't X" only with a reason or a lasting word.
- Two smaller fixes: folder scopes are stored as `src/api/**`, and lead-ins like "We're switching:" are dropped from the rule text.
- I added a guard so a failure never becomes a lesson that contradicts a rule. Example: pnpm is missing, Claude falls back to the banned npm, and that must not become a lesson to use npm.
- I added 5 unit tests (38 pass) and reran the affected live scenarios, which now behave correctly. I changed the last live scenario to a real contradiction ("bun instead of pnpm"), and it replaced the old rule.
- Gap found, not fixed: replacing a compound rule ("Always use pnpm, never npm") also drops its other half.

**Files changed:**

- `solution/lib/nsit/capture.py`
- `solution/lib/nsit/hooks.py`
- `tests/test_jobs.py`
- `tests/live.py` (new)
- `.worklog/2026-12-07T151518Z-live-test-and-fixes.md`

**Where it stands:**

Pushed to PR #2, which is waiting for them to merge. Next: splitting compound rules, the README, and repeated-run checks.
