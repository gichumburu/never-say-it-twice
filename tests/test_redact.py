"""Secrets must never reach the store. Fake secrets are assembled at runtime so
this file itself doesn't trip ./check's secret scan."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "solution", "lib"))
from nsit.redact import MASK, redact, redact_obj, is_sensitive_path  # noqa: E402

A30 = "Ab3" * 12

FAKES = [
    "sk-" + "ant-" + "api03-" + A30,
    "gh" + "p_" + A30,
    "github_" + "pat_" + A30,
    "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "xo" + "xb-" + "1234567890-abcdefghij",
    "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0" + "." + "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV",
    "sk_" + "live_" + "4eC39HqLyjWDarjtT1zdp7dc",
]


class RedactTest(unittest.TestCase):
    def test_known_tokens(self):
        for s in FAKES:
            out = redact("here it is: %s ok" % s)
            self.assertNotIn(s, out, s)
            self.assertIn(MASK, out)

    def test_assignments_and_flags(self):
        cases = [
            "export API_KEY=" + "hunter2hunter2",
            "DATABASE_PASSWORD='p@ss w0rd'",
            '{"client_secret": "' + "abc123def456" + '"}',
            "mysql --password=" + "letmein99",
            "curl -H 'Authorization: Bearer " + A30 + "' https://x",
            "curl -H \"Authorization: token " + "abcd1234efgh" + "\" https://x",
            "the password is " + "correcthorse",
            "postgres://admin:" + "s3cretpw" + "@db.local:5432/app",
        ]
        for c in cases:
            out = redact(c)
            for secret in ("hunter2hunter2", "p@ss w0rd", "abc123def456", "letmein99", A30, "abcd1234efgh",
                           "correcthorse", "s3cretpw"):
                self.assertNotIn(secret, out, c)

    def test_secret_near_a_secret_word(self):
        # Missed before: found while reviewing gaps.
        cases = {
            "Never put the stripe key " + "pk-9f8e7d6c5b4a" + " in code.": "pk-9f8e7d6c5b4a",
            "the db pw is " + "Tr0ub4dor&3": "Tr0ub4dor&3",
            "my token is: " + "abc123def456ghi": "abc123def456ghi",
            "the staging api key for CI is " + "q7Lm2Xv9Rt": "q7Lm2Xv9Rt",
            "use PIN " + "48213977" + " for the test card": "48213977",
        }
        for text, secret in cases.items():
            self.assertNotIn(secret, redact(text), text)

    def test_near_word_leaves_ordinary_words(self):
        for s in ["the key is in the vault", "token refresh happens every 15 minutes",
                  "session id comes from the cookie header", "rotate the key before v2.10.3 ships",
                  "store the api key in config/secrets.yml"]:
            self.assertEqual(redact(s), s)

    def test_webhook_links(self):
        tail = "Ab3dEf6hIj9kLm2nOp5q"
        for url in ["https://hooks." + "slack.com/services/T000AAAA/B000BBBB/" + tail,
                    "https://discord." + "com/api/webhooks/1234567890/" + tail,
                    "https://acme.webhook." + "office.com/webhookb2/" + tail,
                    "https://ci.example.com/webhook/" + tail,
                    "https://api.example.com/v1/notify?key=" + tail]:
            out = redact("Always send alerts to %s because ops watches it." % url)
            self.assertNotIn(tail, out, url)
            self.assertIn("because ops watches it.", out)

    def test_codes_said_in_words(self):
        cases = {
            "From now on the door code is " + "4821-9937" + ", never write it in tickets.": "4821-9937",
            "The alarm code for the office is " + "77 31 02": "77 31 02",
            "gate code: " + "5590#": "5590",
            "the admin pin is " + "4521": "4521",
            "recovery code is " + "ab12-cd34": "ab12-cd34",
            "the code for the server room door is " + "6620-1188": "6620-1188",
            "use " + "7741" + " as the gate code": "7741",
            "our wifi code is " + "BlueHeron2024": "BlueHeron2024",
            "the password for the admin panel is " + "swordfish": "swordfish",
        }
        for text, secret in cases.items():
            self.assertNotIn(secret, redact(text), text)

    def test_codes_and_links_that_are_not_secrets(self):
        for s in ["the error code is 404 and the exit code is 1", "status code 200 means it worked",
                  "pin node to 20.11.0", "keep the version pin at 3.11", "see https://example.com/docs/webhooks/overview",
                  "the hook lives at https://github.com/a/b/blob/main/solution/hooks/run.py",
                  "the zip code is 00100", "add a door code field to the form",
                  "the password for staging is stored in the vault", "the code for the office page is in src/office",
                  "run the access code path under test 1000 times"]:
            self.assertEqual(redact(s), s)

    def test_private_key(self):
        key = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + A30 + "\n-----END " + "RSA PRIVATE KEY-----"
        self.assertEqual(redact(key), MASK)

    def test_high_entropy_blob(self):
        blob = "Zx9" + "qL2mN7vB4kR8tW1yE6uI3oP5aS0dF" + "gH"
        self.assertNotIn(blob, redact("token " + blob))

    def test_leaves_normal_text(self):
        for s in ["Use pnpm instead of npm because npm breaks the lockfile",
                  "commit 3f9a2c1b7e4d5f6a8b9c0d1e2f3a4b5c6d7e8f90 is fine",
                  "edit src/api/handlers/user_controller.ts",
                  "run pnpm test:unit before pushing",
                  "API_KEY=$API_KEY is read from the environment",
                  "set DATABASE_URL in .env, never commit it"]:
            self.assertEqual(redact(s), s)

    def test_nested(self):
        obj = {"a": ["x", {"b": "token=" + "abcdefgh12345"}]}
        self.assertNotIn("abcdefgh12345", str(redact_obj(obj)))

    def test_sensitive_paths(self):
        for p in [".env", "app/.env.local", "certs/server.pem", "id_rsa", "config/credentials.json", ".npmrc"]:
            self.assertTrue(is_sensitive_path(p), p)
        for p in [".env.example", "src/env.ts", "README.md"]:
            self.assertFalse(is_sensitive_path(p), p)


if __name__ == "__main__":
    unittest.main()
