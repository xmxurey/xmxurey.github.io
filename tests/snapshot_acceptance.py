"""One-off acceptance snapshot of this migration (not part of `make test`).

These assertions pin the data as it was when the migration was accepted: exactly the two
migrated posts, exactly the 19 specified rules, the design's baseURL, the placeholder
home intro.  They are expected to
fail once the site moves on (a third post, a new domain, a written intro), which is why
they are not permanent tests: CI runs `make test` before every deploy.

Run: .tools/py/bin/python -m unittest -v tests.snapshot_acceptance
"""
import subprocess
import tomllib
import unittest

from tests import support

ROOT = support.ROOT
MIGRATED = ["the_moon_and_sixpense.md", "working-first-5-years-md.md"]


class MigrationSnapshot(unittest.TestCase):
    def test_exactly_the_two_migrated_posts(self):
        names = sorted(p.name for p in (ROOT / "content" / "posts").rglob("*") if p.is_file())
        self.assertEqual(names, MIGRATED)

    def test_tracked_posts_exactly_two(self):
        r = subprocess.run(["git", "ls-files", "content/posts/"], cwd=ROOT,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(r.stdout.split()), ["content/posts/" + n for n in MIGRATED])

    def test_other_posts_not_migrated(self):
        for n in ("hello-world", "build_own_blog", "shadowsocks"):
            self.assertFalse((ROOT / "content" / "posts" / (n + ".md")).exists())

    def test_no_daily_articles_yet(self):
        self.assertEqual(support.published_articles(ROOT)["daily"], [])


class RulesSnapshot(unittest.TestCase):
    def test_exactly_the_specified_rules(self):
        from tests.test_t06_rules import EXPECTED, RULES
        data = tomllib.loads(RULES.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"rules_version", "forbidden_keys", "text", "daily"})
        self.assertEqual(data["forbidden_keys"], ["relevant_to_me", "why_relevant"])
        self.assertEqual(len(data["text"]), 19)
        self.assertEqual({(t["id"], t["pattern"], t["scope"]) for t in data["text"]}, EXPECTED)


class ConfigSnapshot(unittest.TestCase):
    def test_base_url_is_the_design_value(self):
        self.assertEqual(support.base_url(), "https://xmxurey.github.io/")

    def test_home_intro_is_still_the_placeholder(self):
        cfg = support.site_config()
        self.assertEqual(cfg["params"]["homeInfoParams"]["Content"], "（个人简介待用户填写）")


if __name__ == "__main__":
    unittest.main()
