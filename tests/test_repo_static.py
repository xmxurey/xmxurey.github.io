"""Static repository checks: Hexo leftovers are gone, migrated posts are faithful."""
import hashlib
import subprocess
import unittest

import yaml

from tests import support

# sha256 of each post body: the original Hexo body with the single
# "<!-- more -->" rewritten to "<!--more-->" and nothing else changed.
EXPECTED_POSTS = {
    "the_moon_and_sixpense": {
        "title": "自在随心，笑傲江湖 —《月亮与六便士》 读后感",
        "date": "2018-12-11 12:30:00",
        "tags": ["读书笔记"],
        "aliases": ["/archives/7e676532.html"],
        "body_sha256": "72a9ad77c5b1f7c0f30520dcd06da19245c4f89f7874506f3cf296f90f00bf37",
    },
    "working-first-5-years-md": {
        "title": "工作前五年，决定你一生的财富",
        "date": "2019-06-28 00:42:10",
        "tags": ["读书笔记", "理财"],
        "aliases": ["/archives/8410.html"],
        "body_sha256": "5dcb9bdefeda76bfa3bd9b56186a6cdf3447ccd98cd7d7f8bc57bda99ca075e6",
    },
}


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=support.ROOT,
                         capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p]


def split_front_matter(text):
    assert text.startswith("---\n"), "缺少 front matter"
    head, sep, body = text[4:].partition("\n---\n")
    assert sep, "front matter 没有结束标记"
    return yaml.safe_load(head), body


class HexoLeftoversTest(unittest.TestCase):
    def test_no_hexo_paths_tracked(self):
        bad = [p for p in tracked_files()
               if p == "_config.yml" or p.startswith("source/")
               or p.startswith("themes/landscape") or p.endswith(".DS_Store")]
        self.assertEqual(bad, [])

    def test_no_gitlinks(self):
        out = subprocess.run(["git", "ls-files", "-s"], cwd=support.ROOT,
                             capture_output=True, check=True).stdout.decode()
        gitlinks = [l for l in out.splitlines() if l.startswith("160000")]
        self.assertEqual(gitlinks, [])

    def test_no_hexo_dirs_on_disk(self):
        for rel in ("source", "themes/landscape", "themes/next", "_config.yml"):
            self.assertFalse((support.ROOT / rel).exists(), rel)


class MigratedPostsTest(unittest.TestCase):
    def test_only_two_posts(self):
        names = sorted(p.name for p in (support.ROOT / "content" / "posts").iterdir())
        self.assertEqual(names, sorted(s + ".md" for s in EXPECTED_POSTS))

    def test_front_matter_and_body(self):
        for slug, exp in EXPECTED_POSTS.items():
            with self.subTest(post=slug):
                text = (support.ROOT / "content" / "posts" / (slug + ".md")).read_text(encoding="utf-8")
                fm, body = split_front_matter(text)
                self.assertEqual(sorted(fm), ["aliases", "date", "tags", "title"])
                self.assertEqual(fm["title"], exp["title"])
                self.assertEqual(str(fm["date"]), exp["date"])
                self.assertEqual(fm["tags"], exp["tags"])
                self.assertEqual(fm["aliases"], exp["aliases"])
                self.assertNotIn("abbrlink", text.split("\n---\n", 1)[0])
                self.assertNotIn("<!-- more -->", text)
                self.assertEqual(body.count("<!--more-->"), 1)
                self.assertEqual(hashlib.sha256(body.encode("utf-8")).hexdigest(),
                                 exp["body_sha256"])


if __name__ == "__main__":
    unittest.main()
