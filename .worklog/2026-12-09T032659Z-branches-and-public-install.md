**Their words:**

> remove stale branches, repo is public, run install again

**What I did:**

- I checked that the repo is public (GitHub says `public`) and that no PRs are open.
- Branches:
  - All 15 branches on GitHub besides `main` were fully merged into `main`; I checked each one.
  - I deleted them on GitHub and locally. Only `main` is left.
  - I left the `upstream` remote, the challenge starter repo, alone.
  - My first delete command failed on GitHub because zsh passed the branch list as one argument. The second try worked.
- Install from the public repo, as a stranger would: an empty Claude Code config, no gh token, and none of my git config (no credential helper, no prompts). All three README routes worked:
  - the one-line `plugin install never-say-it-twice --marketplace gichumburu/never-say-it-twice`
  - `marketplace add`, then `plugin install never-say-it-twice@never-say-it-twice`
  - `git clone`, then install from the clone
  - The two GitHub routes cloned `main` at `090808a` over HTTPS.
- I ran live `claude -p` sessions in a new git project with the copy installed from GitHub:
  - Session 1: the pnpm/npm decision was saved as two rules and went into CLAUDE.md. Claude said the npm rule doesn't affect `pnpm`.
  - Session 2: asked which package manager to use, Claude answered "pnpm, never npm" with the reason.
  - Session 3: the first `npm --version` ran and was warned, and the second was blocked. The rule is now set to block.
  - No hook errors.
- I changed no code. This entry is on a new branch `chore/worklog-public-install`, because `main` takes no direct commits.

**Files changed:**

- this log entry

**Where it stands:**

The repo is public and installs for anyone. The branches are cleaned up. This entry is not on `main` yet. Still open: the demo video and submitting, before 08:00 UTC.
