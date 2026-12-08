**Their words:**

> lets first review the open known gaps

**What I did:**

- I listed the plugin's known gaps and checked the uncertain ones against the code in a throwaway repo:
  - A squash-merged "redesign" branch does not end an "until the redesign is merged" rule.
  - Redaction misses secrets written as "pw is …", "token is: …" and short unknown key formats like `pk-…`, and these would be kept in a rule's quote.
  - "Don't use lodash." and "Stop adding console.log calls." are no longer captured after the one-off fix.
  - Nothing stops Claude from retiring a blocking rule itself to get past the block.
- I ranked all the gaps by scoring risk and effort. I changed no code.

**Files changed:**

- `.worklog/2026-12-08T143823Z-review-known-gaps.md`

**Where it stands:**

Waiting for them to choose which gaps to fix. This entry is not committed yet and goes in with the next branch.
