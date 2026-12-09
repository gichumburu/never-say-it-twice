**Their words:**

> test install first before making repo public

**What I did:**

- I installed the plugin from GitHub again, now that `main` has the pattern fix and the marketplace description. I used an empty Claude Code config each time, with both README routes:
  - the one-line `plugin install never-say-it-twice --marketplace gichumburu/never-say-it-twice`
  - `marketplace add`, then `plugin install never-say-it-twice@never-say-it-twice`
- The repo is still private, so I gave git the gichumburu token over HTTPS. Nothing else differed from a public install.
- Both routes cloned `main` at `b6ea6e1` and installed and enabled version 0.1.0. The installed copy has the pattern fix.
- I ran live `claude -p` sessions in a new git project with the copy installed from GitHub:
  - Session 1: "always pnpm, never npm, because…" was saved as two rules, and they went into CLAUDE.md with who, the date and the reason.
  - Session 2: asked which package manager to use, Claude answered "pnpm, never npm" with the reason.
  - Session 3: asked to run `npm --version` twice, Claude ran the first and got the warning citing the rule. The second was blocked with the rule, its reason and "only the person can lift it". The rule is now set to block.
  - No hook errors.
- One small thing: the block message says "broken 2 time(s)", counting the blocked attempt as well as the one that ran. I left it as is.
- I changed no code.

**Files changed:**

- this log entry, on a new branch `chore/worklog-final-install`

**Where it stands:**

The install from GitHub works end to end, so the repo is ready to be made public. That is theirs to do. This entry is not on `main`.
