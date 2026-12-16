"""转载解读：front matter 的 sources 渲染成文章顶部的原文框；写错时构建失败，报错有文件路径、没有字段值。"""
import re
import tempfile
import unittest
from pathlib import Path

from tests import support

GOOD = '''---
title: "虚构的酒店促销解读"
date: 2026-12-01 08:00:00
sources:
  - name: "虚构点数博客"
    title: "Fictional Hotel Promo"
    url: "https://example.com/fictional/hotel-promo"
  - name: "虚构航空新闻"
    title: "Fictional Airline Update"
    url: "http://example.org/fictional/airline"
---

虚构正文，只用于原文框测试。
'''

PLAIN = '''---
title: "虚构的无出处文章"
date: 2026-12-01 09:00:00
---

虚构正文，没有 sources。
'''

SECRET = "虚构机密值甲乙丙"
BAD_PATH = "content/posts/points/bad-sources.md"
BAD_CASES = {
    "missing_url": 'sources:\n  - name: "%s"\n    title: "虚构标题"\n' % SECRET,
    "bad_scheme": 'sources:\n  - name: "虚构站"\n    title: "%s"\n    url: "ftp://example.com/x"\n' % SECRET,
    "not_a_list": 'sources: "%s"\n' % SECRET,
    "item_not_mapping": 'sources:\n  - "%s"\n' % SECRET,
    "empty_name": 'sources:\n  - name: ""\n    title: "%s"\n    url: "https://example.com/x"\n' % SECRET,
}


def _bad(sources_yaml):
    return '---\ntitle: "虚构坏出处"\ndate: 2026-12-01 10:00:00\n%s---\n\n虚构正文。\n' % sources_yaml


def _build_with(files):
    """Copy the site, write files into the copy, build. Returns (tempdir, proc, out)."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    site = support.copy_site(root / "site")
    for rel, text in files.items():
        (site / rel).write_text(text, encoding="utf-8")
    return tmp, support.build(site, root / "out"), root / "out"


class SourcesBoxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp, cls.proc, cls.out = _build_with({
            "content/posts/points/with-sources.md": GOOD,
            "content/posts/points/no-sources.md": PLAIN,
        })
        cls.addClassCleanup(tmp.cleanup)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_build_log_clean(self):
        log = self.proc.stdout + self.proc.stderr
        self.assertNotIn("WARN", log)
        self.assertNotIn("deprecated", log)

    def test_box_lists_every_source(self):
        html = self.read("posts/points/with-sources/index.html")
        box = re.search(r'<aside class="post-sources".*?</aside>', html, re.S).group(0)
        self.assertIn("原文", box)
        for name, title, url in (
                ("虚构点数博客", "Fictional Hotel Promo", "https://example.com/fictional/hotel-promo"),
                ("虚构航空新闻", "Fictional Airline Update", "http://example.org/fictional/airline")):
            self.assertIn(name, box)
            self.assertRegex(box, r'<a href="%s"[^>]*>%s</a>' % (re.escape(url), re.escape(title)))

    def test_box_sits_between_header_and_content(self):
        html = self.read("posts/points/with-sources/index.html")
        box = html.index('<aside class="post-sources"')
        self.assertLess(html.index('<header class="post-header">'), box)
        self.assertLess(box, html.index('<div class="post-content'))

    def test_no_box_without_sources(self):
        self.assertNotIn("post-sources", self.read("posts/points/no-sources/index.html"))


class BadSourcesFailBuildTest(unittest.TestCase):
    def test_each_bad_case(self):
        for name, yaml in BAD_CASES.items():
            with self.subTest(case=name):
                tmp, proc, _ = _build_with({BAD_PATH: _bad(yaml)})
                self.addCleanup(tmp.cleanup)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(BAD_PATH, proc.stderr)
                self.assertIn("sources", proc.stderr)
                self.assertNotIn(SECRET, proc.stdout + proc.stderr)
