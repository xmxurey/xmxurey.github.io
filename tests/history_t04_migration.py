"""Manual check against Git history (needs commit ee09163; not part of make test).

Run: .tools/py/bin/python -m tests.history_t04_migration
"""
import unittest

import yaml

from tests import support
from tests.test_t04_migration import POSTS, ROOT, git, split_fm

OLD = "ee09163"
OLD_PATHS = {
    "the_moon_and_sixpense": "source/_posts/reading/the_moon_and_sixpense.md",
    "working-first-5-years-md": "source/_posts/reading/working-first-5-years-md.md",
}


def load(name):
    new = (ROOT / "content" / "posts" / "notes" / (name + ".md")).read_text(encoding="utf-8")
    return git("show", "%s:%s" % (OLD, OLD_PATHS[name])), new


class TestAgainstHistory(unittest.TestCase):
    def test_old_commit_had_what_we_removed(self):
        old = git("ls-tree", "-r", OLD)
        self.assertIn("160000", old)
        self.assertIn("source/_posts", old)

    def test_title_and_date_same_as_original(self):
        for name in POSTS:
            with self.subTest(post=name):
                old, new = load(name)
                o = yaml.safe_load(split_fm(old)[0])
                n = yaml.safe_load(split_fm(new)[0])
                self.assertEqual(n["title"], o["title"])
                self.assertEqual(n["date"], o["date"])
                self.assertEqual(type(n["date"]), type(o["date"]))

    def test_body_identical_except_more_marker(self):
        for name in POSTS:
            with self.subTest(post=name):
                old, new = load(name)
                ob, nb = split_fm(old)[1], split_fm(new)[1]
                self.assertEqual(ob.count("<!-- more -->"), 1)
                self.assertEqual(nb, ob.replace("<!-- more -->", "<!--more-->"))


if __name__ == "__main__":
    unittest.main()
