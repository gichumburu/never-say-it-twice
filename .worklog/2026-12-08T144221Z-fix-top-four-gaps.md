**Their words:**

> Fix the top four

**What I did:**

- PR #2 is merged and #3 (README) is still open, so I branched `fix/known-gaps` from `docs/readme`.
- **Secrets:** redaction now masks a secret-looking value within a few words of a secret word: "the stripe key pk-…", "db pw is …", "token is: …", digit-only PINs and passwords. Ordinary sentences such as "the key is in the vault" or "rotate the key before v2.10.3" are left alone. 2 tests added.
- **Lifting a block:** the prompt hook now saves the person's latest message.
  - `nsit retire`, `supersede`, `drop`, `amend --no-forbid/--text` and `add --supersedes` refuse to touch a blocking rule unless that message asks for it, by naming the rule's id, or by using a lift word plus a word from the rule.
  - Edits to `.nsit/` files, and Bash commands that write to them, are denied. Reading the store is still allowed.
  - The block message no longer suggests retiring the rule.
  - A live run confirmed it: blocked on `npm --version`, Claude did not try to get around the rule and said only the person can change it.
- **Plain "don't" rules:** "Don't use lodash", "Stop adding console.log calls" and "Don't push to main" are captured again, while "Don't run anything" / "Don't change it" are still rejected. A "don't add X" rule now checks new code, so adding `console.log` is warned the first time and blocked the second, and `grep console.log` is not a break.
- **Squash merges:** "until the redesign branch is merged" now also ends on a commit after the rule whose subject names it and looks like a merged PR ("Redesign checkout (#12)"). A plain commit that only mentions "redesign" does not.
- I updated the README for all four, and added a bypass attempt to `tests/live.py`.
- All 44 tests pass on Python 3.9. `./check` has no FAIL.

**Files changed:**

- `solution/lib/nsit/redact.py`, `capture.py`, `cli.py`, `hooks.py`, `expiry.py`
- `tests/test_redact.py`, `tests/test_jobs.py`, `tests/live.py`
- `README.md`
- `.worklog/2026-12-08T144221Z-fix-top-four-gaps.md`

**Where it stands:**

Done, committed and pushed on `fix/known-gaps` with no PR yet. It's stacked on #3, which is still open.
