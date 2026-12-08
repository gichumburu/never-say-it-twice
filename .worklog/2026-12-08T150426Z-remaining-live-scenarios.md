**Their words:**

> merged, run remaining live scenarios

**What I did:**

- They said PR #6 is merged. I updated `main` and made a branch `test/remaining-live` off it.
- Before running anything live, I tried the new prompts against capture and found two gaps:
  - "When writing database migrations, always add a down migration…" was treated as a question (it starts with "When") and not saved at all.
  - A lead-in like "For anything about payments," never set a task keyword.
  - I fixed both. A lead-in now gives the rule a task word ("migration", "payment", "billing", "deploy"), and matching folders such as `migrations/` are found too.
- I added three groups to `tests/live.py`:
  - **claudemd:** a CLAUDE.md rule enforced, a duplicate line, and the rule restated.
  - **stale:** a deploy script renamed after a rule names it.
  - **keyword:** a migration rule, then an unrelated task and a migration task.
- First live run, three problems:
  - Restating "We should never use yarn…" replaced the CLAUDE.md rule. That reset it from blocking to reminding and rewrote the line.
  - "Always deploy with `scripts/deploy.sh`" was scoped to that one file, so Claude had to widen it.
  - When Claude fixed the stale rule, the original reason was lost.
- Fixes:
  - A restatement (same thing forbidden, or the same words) is now "already known" and keeps the old rule.
  - "We should never…" is cleaned to "Never…".
  - A script named as the thing to use ("deploy with X") is no longer the scope.
  - `nsit supersede` keeps the old reason when no new one is given, and the stale note says so.
- Second live run: everything held.
  - The yarn rule was warned once, then blocked, and still blocked after the restatement. The CLAUDE.md line was unchanged and the duplicate line removed.
  - The deploy rule was project-wide from the start, went stale after the rename, and was fixed with its reason kept.
  - The migration rule was not used for the footer file, and the migration file got a down migration.
  - No hook errors.
- One thing to know: Claude fixed the stale rule during an unrelated session, because the session-start note tells it to fix stale rules straight away.
- Tests: I added 8 new ones. All 55 pass on Python 3.9 and 3.13. `./check` is all good. I updated the README to match.

**Files changed:**

- `solution/lib/nsit/capture.py`
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/cli.py`
- `tests/live.py`
- `tests/test_jobs.py`
- `tests/test_claude_md.py`
- `README.md`
- `.worklog/2026-12-08T150426Z-remaining-live-scenarios.md`

**Where it stands:**

Done, committed and pushed to `test/remaining-live`. The PR is not opened yet; waiting for them to say so. Still open: extensions, making the repo public, the demo video and submitting.
