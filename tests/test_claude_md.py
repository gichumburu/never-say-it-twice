"""Lines a person wrote in CLAUDE.md: imported, enforced, replaced in place, removed when they end."""
import contextlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from test_jobs import Base, git  # noqa: E402
from nsit import cli, store  # noqa: E402

CLAUDE_MD = """# Demo

Some intro text about the app.

## Conventions

- Always use npm for installs.
- The app lives in `src/`.
- Never use yarn because it breaks the workspace links.
- Always use npm for installs.

```bash
- Never do this inside a code block
```

<work-log>
- Always write a log entry.
</work-log>
"""


class ClaudeMd(Base):
    def setUp(self):
        super().setUp()
        self.write_md(CLAUDE_MD)
        git(self.root, "add", "CLAUDE.md")
        git(self.root, "commit", "-qm", "add CLAUDE.md")

    def write_md(self, body):
        with open(os.path.join(self.root, "CLAUDE.md"), "w") as f:
            f.write(body)

    def nsit(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(list(args))
        return buf.getvalue()

    def by_text(self, needle):
        return [r for r in self.rules() if needle in r["text"]]

    def test_imports_rule_lines_only(self):
        out = self.start()
        texts = sorted(r["text"] for r in self.rules())
        self.assertEqual(texts, ["Always use npm for installs", "Never use yarn"])
        [npm] = self.by_text("npm")
        self.assertEqual(npm["source"]["origin"], "claude.md")
        self.assertEqual(npm["source"]["line"], 7)
        self.assertEqual(npm["who"], "Tester (in CLAUDE.md)")
        self.assertEqual(npm["why_source"], "claude_md")
        [yarn] = self.by_text("yarn")
        self.assertEqual(yarn["why"], "it breaks the workspace links")
        self.assertIn("Imported 2 rule(s)", out["additionalContext"])

    def test_duplicate_line_removed_and_nothing_repeated(self):
        self.start()
        md = self.claude_md()
        self.assertEqual(md.count("Always use npm for installs."), 1)
        self.assertNotIn("nsit:begin", md)  # imported rules are never copied into the block
        self.assertIn("The app lives in `src/`.", md)
        self.assertIn("Never do this inside a code block", md)

    def test_contradiction_rewrites_the_line_in_place(self):
        self.start()
        self.say("From now on use pnpm instead of npm because CI now ships pnpm.")
        md = self.claude_md()
        self.assertNotIn("Always use npm", md)
        lines = md.splitlines()
        self.assertEqual(lines[6], "- From now on use pnpm instead of npm. Why: CI now ships pnpm.")
        self.assertNotIn("nsit:begin", md)
        self.assertEqual([r["text"] for r in store.load_archive(self.root)], ["Always use npm for installs"])
        before = sorted(r["id"] for r in self.rules())
        self.session = "s2"
        self.start()
        self.assertEqual(sorted(r["id"] for r in self.rules()), before)
        self.assertEqual(self.claude_md(), md)

    def test_written_rule_is_enforced(self):
        self.start()
        self.assertIn("breaks project rule", self.bash("yarn add left-pad")["additionalContext"])
        denied = self.bash("yarn install")
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("workspace links", denied["permissionDecisionReason"])

    def test_restating_a_written_rule_keeps_it(self):
        self.start()
        self.bash("yarn install")
        self.assertEqual(self.bash("yarn install")["permissionDecision"], "deny")
        out = self.say("We should never use yarn, because it breaks the workspace links.")
        self.assertIn("already known", out["additionalContext"])
        [yarn] = self.by_text("yarn")
        self.assertEqual(yarn["source"]["origin"], "claude.md")
        self.assertEqual(yarn["enforcement"], "block")
        self.assertEqual(store.load_archive(self.root), [])
        self.assertIn("- Never use yarn because it breaks the workspace links.", self.claude_md())

    def test_line_removed_when_rule_ends(self):
        self.write_md(CLAUDE_MD + "\n- Don't touch src/checkout until the redesign branch is merged.\n")
        git(self.root, "commit", "-qam", "freeze checkout")
        self.start()
        self.assertTrue(self.by_text("checkout"))
        git(self.root, "checkout", "-qb", "feature/redesign")
        git(self.root, "commit", "-q", "--allow-empty", "-m", "redesign")
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "-q", "--no-ff", "feature/redesign", "-m", "Merge branch 'feature/redesign'")
        out = self.start()
        self.assertNotIn("src/checkout", self.claude_md())
        self.assertFalse(self.by_text("checkout"))
        self.assertIn("CLAUDE.md line was removed", out["additionalContext"])

    def test_person_deletes_a_line(self):
        self.start()
        self.write_md(CLAUDE_MD.replace("- Never use yarn because it breaks the workspace links.\n", ""))
        self.start()
        self.assertFalse(self.by_text("yarn"))
        gone = [r for r in store.load_archive(self.root) if "yarn" in r["text"]]
        self.assertEqual(gone[0]["status"], "removed")

    def test_drop_a_false_positive_keeps_the_line(self):
        self.start()
        [npm] = self.by_text("npm")
        self.nsit("drop", npm["id"])
        self.session = "s2"
        self.start()
        self.assertFalse(self.by_text("npm"))
        self.assertIn("Always use npm for installs.", self.claude_md())

    def test_stale_line_fixed_by_supersede(self):
        self.write_md(CLAUDE_MD + "\n- Always deploy with `scripts/deploy.sh`.\n")
        self.start()
        [deploy] = self.by_text("deploy")
        os.rename(os.path.join(self.root, "scripts/deploy.sh"), os.path.join(self.root, "scripts/release.sh"))
        out = self.start()
        self.assertIn("stale", out["additionalContext"])
        self.nsit("supersede", deploy["id"], "Always deploy with `scripts/release.sh`",
                  "--why", "deploy.sh was renamed to release.sh")
        md = self.claude_md()
        self.assertIn("- Always deploy with `scripts/release.sh`. Why: deploy.sh was renamed to release.sh.", md)
        self.assertNotIn("deploy.sh`", md)
        self.assertEqual(md.count("nsit:begin"), 0)

    def test_repeated_runs_are_identical(self):
        self.start()
        first = (self.claude_md(), sorted(r["id"] for r in self.rules()))
        for s in ("s2", "s3"):
            self.session = s
            self.start()
        self.assertEqual((self.claude_md(), sorted(r["id"] for r in self.rules())), first)


if __name__ == "__main__":
    unittest.main()
