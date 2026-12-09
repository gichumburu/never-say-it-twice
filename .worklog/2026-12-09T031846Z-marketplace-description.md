**Their words:**

> Add and merge

**What I did:**

- On `chore/worklog-install-review`, I added a description to `.claude-plugin/marketplace.json`: "Never say it twice: a Claude Code plugin that gives Claude a project memory." Nothing else in it changed.
- `claude plugin validate .` now passes with no warnings, and `./check` is all good.
- I installed again from the edited marketplace with an empty Claude Code config, and it installed and enabled.
- I opened a PR into `main` with this change, the install-review log entry and this entry. As they asked, I merge it next with a merge commit. Whether that worked is in my reply to them.

**Files changed:**

- `.claude-plugin/marketplace.json`
- this log entry

**Where it stands:**

Being merged into `main`. Still open: making the repo public, the demo video and submitting, before 08:00 UTC.
