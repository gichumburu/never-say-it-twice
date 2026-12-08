**Their words:**

> lets go through the remaining gaps

**What I did:**

- I went through the gaps still open after the four fixes and the three live runs, and read the rule records the live runs left behind.
- New bug found that way, the same in all three runs: "use bun instead of pnpm from now on" stored its block pattern as `pnpm from`, so the bun rule would never block `pnpm`. The "instead of X" capture takes one extra word, here "from".
- Other open items:
  - Replacing half of a two-part rule ("Always use pnpm, never npm") drops the other half; Claude pointed this out in all three runs.
  - The `draft` flag is never cleared when Claude doesn't refine a capture.
  - Claude sometimes rewrites a rule's block pattern or end condition it didn't need to.
  - Some jobs are only unit-tested, not live: staleness, CLAUDE.md enforcement and duplicates, task-keyword scoping.
  - No extensions yet.
- I ranked them. I changed no code.

**Files changed:**

- `.worklog/2026-12-08T144914Z-remaining-gaps.md`

**Where it stands:**

Waiting for them to choose what to fix. Not committed yet (`main` takes no direct commits).
