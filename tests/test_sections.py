"""栏目：目录、菜单、搜索索引范围三处一致；栏目页、首页、RSS、搜索按栏目工作。"""
import gzip
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import support

SECTION_TITLES = {"ai": "AI", "points": "里程点数", "notes": "随想"}

# 每个栏目各放一篇虚构文章：栏目 → (文件名, 标题)
FIXTURES = {
    "ai": ("fixture-ai", "虚构的人工智能条目"),
    "points": ("fixture-points", "虚构的积分条目"),
    "notes": ("fixture-notes", "虚构的随想条目"),
}


def section_dirs(site=support.ROOT):
    """content/posts/ 下带 _index.md 的子目录名。"""
    return sorted(p.parent.name for p in (Path(site) / "content" / "posts").glob("*/_index.md"))


def menu_sections(site=support.ROOT):
    """hugo.toml 菜单里指向 /posts/<栏目> 的栏目名。"""
    out = []
    for m in support.site_config(site)["menus"]["main"]:
        hit = re.fullmatch(r"/posts/([a-z0-9_-]+)/?", m.get("pageRef", ""))
        if hit:
            out.append(hit.group(1))
    return sorted(out)


def glob_sections(site=support.ROOT):
    """pagefind.yml 的 glob 里逐个列出的 posts/<栏目>/*。"""
    text = (Path(site) / "pagefind.yml").read_text(encoding="utf-8")
    glob = re.search(r'^glob:\s*"([^"]+)"', text, re.M).group(1)
    return sorted(re.findall(r"(?:^|[{,])posts/([a-z0-9_-]+)/\*", glob))


class SectionsAgreeTest(unittest.TestCase):
    def test_sections_are_the_three(self):
        self.assertEqual(section_dirs(), sorted(SECTION_TITLES))

    def test_menu_matches_dirs(self):
        self.assertEqual(menu_sections(), section_dirs())

    def test_search_glob_matches_dirs(self):
        self.assertEqual(glob_sections(), section_dirs())

    def test_every_post_is_in_a_section(self):
        loose = sorted(p.name for p in (support.ROOT / "content" / "posts").glob("*.md")
                       if p.name != "_index.md")
        self.assertEqual(loose, [])


def _post(title, body, date="2026-12-01 08:00:00"):
    return '---\ntitle: "%s"\ndate: %s\n---\n\n%s\n' % (title, date, body)


class BuiltSectionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.site = support.copy_site(root / "site")
        for sec, (slug, title) in FIXTURES.items():
            (cls.site / "content" / "posts" / sec / (slug + ".md")).write_text(
                _post(title, "虚构正文，只用于栏目测试。"), encoding="utf-8")
        cls.out = root / "out"
        cls.proc = support.build(cls.site, cls.out)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf = subprocess.run(support.pagefind_cmd() + ["--site", str(cls.out)],
                                capture_output=True, text=True, cwd=cls.site)

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_build_log_clean(self):
        log = self.proc.stdout + self.proc.stderr
        self.assertNotIn("WARN", log)
        self.assertNotIn("deprecated", log)

    def test_section_pages_and_feeds_exist(self):
        for sec in SECTION_TITLES:
            self.assertTrue((self.out / "posts" / sec / "index.html").is_file(), sec)
            self.assertTrue((self.out / "posts" / sec / "index.xml").is_file(), sec)

    def test_section_titles(self):
        for sec, title in SECTION_TITLES.items():
            self.assertRegex(self.read("posts/%s/index.html" % sec),
                             r"<h1>\s*%s" % re.escape(title), sec)

    def test_section_page_lists_only_its_posts(self):
        for sec, (_, title) in FIXTURES.items():
            html = support.section_list_html(self.out, "posts/" + sec)
            self.assertIn(title, html, sec)
            for other, (_, other_title) in FIXTURES.items():
                if other != sec:
                    self.assertNotIn(other_title, html, "%s 栏目页里出现了 %s 的文章" % (sec, other))

    def test_article_urls(self):
        for sec, (slug, _) in FIXTURES.items():
            self.assertTrue((self.out / "posts" / sec / slug / "index.html").is_file(), slug)

    def test_home_lists_all_sections(self):
        html = support.section_list_html(self.out, "")
        for _, title in FIXTURES.values():
            self.assertIn(title, html)

    def test_home_feed_has_all_sections(self):
        xml = self.read("index.xml")
        for sec, (slug, _) in FIXTURES.items():
            self.assertIn("/posts/%s/%s/" % (sec, slug), xml)

    def test_search_indexes_section_articles_only(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-2000:])
        urls = []
        for f in (self.out / "pagefind" / "fragment").glob("*.pf_fragment"):
            raw = gzip.decompress(f.read_bytes())
            urls.append(json.loads(raw[raw.index(b"{"):])["url"])
        for sec, (slug, _) in FIXTURES.items():
            self.assertTrue(any(u.endswith("/posts/%s/%s/" % (sec, slug)) for u in urls), slug)
        for u in urls:
            self.assertNotRegex(u, r"/posts/(?:[a-z0-9_-]+/)?$", "列表页进了索引：%s" % u)
            self.assertNotIn("/page/", u)

    def test_article_page_shows_section(self):
        for sec, (slug, _) in FIXTURES.items():
            html = self.read("posts/%s/%s/index.html" % (sec, slug))
            meta = re.search(r'<div class="post-meta">(.*?)</div>', html, re.S).group(1)
            self.assertIn('<span class="post-section">%s</span>' % SECTION_TITLES[sec], meta)

    def test_list_entries_show_section(self):
        html = support.section_list_html(self.out, "")
        for sec, (_, title) in FIXTURES.items():
            i = html.index(title)
            entry = html[i:html.index("</article>", i)]
            self.assertIn('<span class="post-section">%s</span>' % SECTION_TITLES[sec], entry)

    def test_section_label_before_date(self):
        html = self.read("posts/ai/fixture-ai/index.html")
        self.assertLess(html.index('class="post-section"'), html.index("<span title="))
