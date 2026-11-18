"""T04 independent tests: Hexo removal and migration of two reading notes."""
import subprocess
import unittest

import yaml

from tests import support

ROOT = support.ROOT
OLD = "ee09163"
POSTS = {
    "the_moon_and_sixpense": dict(
        old="source/_posts/reading/the_moon_and_sixpense.md",
        tags=["读书笔记"], aliases=["/archives/7e676532.html"]),
    "working-first-5-years-md": dict(
        old="source/_posts/reading/working-first-5-years-md.md",
        tags=["读书笔记", "理财"], aliases=["/archives/8410.html"]),
}


def git(*args):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def split_fm(text):
    lines = text.split("\n")
    assert lines[0] == "---"
    end = lines.index("---", 1)
    return "\n".join(lines[1:end]), "\n".join(lines[end + 1:]), lines[1:end]


def load(name):
    new = (ROOT / "content" / "posts" / (name + ".md")).read_text(encoding="utf-8")
    old = git("show", "%s:%s" % (OLD, POSTS[name]["old"]))
    return old, new


class TestRemoval(unittest.TestCase):
    def test_no_hexo_paths_tracked(self):
        files = git("ls-files").splitlines()
        self.assertNotIn("_config.yml", files)
        for f in files:
            self.assertFalse(f.startswith("source/"), f)
            self.assertNotIn("themes/landscape", f)
            self.assertNotIn(".DS_Store", f)

    def test_no_gitlinks(self):
        for line in git("ls-files", "-s").splitlines():
            self.assertNotEqual(line.split()[0], "160000", line)

    def test_themes_next_gone(self):
        for f in git("ls-files").splitlines():
            self.assertFalse(f == "themes/next" or f.startswith("themes/next/"), f)

    def test_checker_detects_bad_data(self):
        # sanity: the old commit does contain the things we assert are gone
        old = git("ls-tree", "-r", OLD)
        self.assertIn("160000", old)
        self.assertIn("source/_posts", old)


class TestPostsSet(unittest.TestCase):
    def test_exactly_two_files(self):
        names = sorted(p.name for p in (ROOT / "content" / "posts").rglob("*")
                       if p.is_file())
        self.assertEqual(names, ["the_moon_and_sixpense.md",
                                 "working-first-5-years-md.md"])

    def test_tracked_posts_exactly_two(self):
        tracked = [f for f in git("ls-files").splitlines()
                   if f.startswith("content/posts/")]
        self.assertEqual(sorted(tracked), [
            "content/posts/the_moon_and_sixpense.md",
            "content/posts/working-first-5-years-md.md"])

    def test_other_posts_not_migrated(self):
        for n in ("hello-world", "build_own_blog", "shadowsocks"):
            self.assertFalse((ROOT / "content" / "posts" / (n + ".md")).exists())


class TestPost(unittest.TestCase):
    def each(self):
        for name in POSTS:
            with self.subTest(post=name):
                yield name, POSTS[name], *load(name)

    def test_front_matter_keys_only(self):
        for name, spec, old, new in self.each():
            fm, _, _ = split_fm(new)
            data = yaml.safe_load(fm)
            self.assertEqual(sorted(data), ["aliases", "date", "tags", "title"])
            self.assertNotIn("abbrlink", fm)

    def test_title_and_date_same_as_original(self):
        for name, spec, old, new in self.each():
            o = yaml.safe_load(split_fm(old)[0])
            n = yaml.safe_load(split_fm(new)[0])
            self.assertEqual(n["title"], o["title"])
            self.assertEqual(n["date"], o["date"])
            self.assertEqual(type(n["date"]), type(o["date"]))

    def test_tags_list(self):
        for name, spec, old, new in self.each():
            n = yaml.safe_load(split_fm(new)[0])
            self.assertIsInstance(n["tags"], list)
            self.assertEqual(n["tags"], spec["tags"])

    def test_aliases_exact(self):
        for name, spec, old, new in self.each():
            n = yaml.safe_load(split_fm(new)[0])
            self.assertIsInstance(n["aliases"], list)
            self.assertEqual(n["aliases"], spec["aliases"])

    def test_body_identical_except_more_marker(self):
        for name, spec, old, new in self.each():
            ob = split_fm(old)[1]
            nb = split_fm(new)[1]
            self.assertEqual(ob.count("<!-- more -->"), 1)
            self.assertEqual(nb, ob.replace("<!-- more -->", "<!--more-->"))

    def test_more_marker_form(self):
        for name, spec, old, new in self.each():
            self.assertNotIn("<!-- more -->", new)
            self.assertEqual(new.count("<!--more-->"), 1)
            self.assertEqual(new.count("<!--"), 1)

    def test_no_stray_abbrlink_anywhere(self):
        for name, spec, old, new in self.each():
            self.assertNotIn("abbrlink", new)


if __name__ == "__main__":
    unittest.main()
