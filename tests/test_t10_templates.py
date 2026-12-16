"""T10: RSS 覆盖、搜索页、Pagefind 索引范围、外部资源、换域名、别名与摘要（独立黑盒测试）。"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from tests import support

FIXTURE = support.ROOT / "tests" / "fixtures" / "daily" / "valid" / "content"
N_EXTRA = 31  # 4 个夹具 + 31 个生成 = 至少 35 篇 daily（真实内容里的另算）


def _article(d, title):
    return ('{\n  "title": "%s",\n  "date": "%s",\n  "contract": 1,\n'
            '  "description": "示例数据，内容均为虚构",\n  "tags": ["示例"]\n}\n\n'
            '## 虚构要闻\n\n### [虚构条目 %s](https://example.com/fictional/%s)\n\n'
            '示例摘要，仅用于演示。\n') % (title, d, d, d)


def _add_daily(site):
    shutil.copytree(FIXTURE, site / "content", dirs_exist_ok=True)
    base = date(2026, 1, 1)
    d = site / "content" / "daily" / "digest"
    for i in range(N_EXTRA):
        day = base + timedelta(days=i)
        (d / ("%s.md" % day)).write_text(_article(day, "虚构日报 %s" % day), encoding="utf-8")


def _add_daily_and_more(site):
    _add_daily(site)
    support.add_more_content(site)


def _make(extra=None, args=()):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    site = support.copy_site(root / "site")
    if extra:
        extra(site)
    out = root / "out"
    proc = support.build(site, out, *args)
    return tmp, site, out, proc


def _expected(cls):
    """篇数从副本的 content/ 独立推导，不写死今天的数据量。"""
    articles = support.published_articles(cls.site)
    cls.n_posts, cls.n_daily = len(articles["posts"]), len(articles["daily"])


def _items(path):
    tree = ET.parse(str(path))
    res = []
    for it in tree.getroot().iter("item"):
        res.append((it.findtext("link") or "").strip())
    return res


def _pagefind(site, out):
    """在副本上跑 pagefind（配置从当前工作目录读取），返回 (proc, 已索引目录)。"""
    idx = out.parent / "indexed"
    shutil.copytree(out, idx)
    proc = subprocess.run(support.pagefind_cmd() + ["--site", str(idx)],
                          cwd=str(site), capture_output=True, text=True)
    return proc, idx


class WithDaily(unittest.TestCase):
    extra = staticmethod(_add_daily)

    @classmethod
    def setUpClass(cls):
        tmp, cls.site, cls.out, cls.proc = _make(cls.extra)
        cls.addClassCleanup(tmp.cleanup)
        _expected(cls)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf, cls.idx = _pagefind(cls.site, cls.out)

    # 验收 1
    def test_home_feed_has_no_daily_links(self):
        text = (self.out / "index.xml").read_text(encoding="utf-8")
        self.assertNotIn("/daily/", text)
        links = _items(self.out / "index.xml")
        self.assertEqual(len(links), min(self.n_posts, support.rss_limit()))
        self.assertTrue(all("/posts/" in l for l in links))

    def test_digest_feed_has_daily_links(self):
        links = _items(self.out / "daily" / "digest" / "index.xml")
        self.assertTrue(links)
        self.assertLessEqual(len(links), 30)
        for day in ("2026-11-18", "2026-11-17"):
            self.assertTrue(any("/daily/digest/%s/" % day in l for l in links), day)

    def test_daily_feed_mixes_subsections(self):
        links = _items(self.out / "daily" / "index.xml")
        self.assertTrue(links, "daily/index.xml 不能为空")
        self.assertTrue(all("/daily/" in l for l in links))
        self.assertTrue(any("/daily/digest/" in l for l in links))
        self.assertTrue(any("/daily/points/" in l for l in links))
        self.assertTrue(any("/daily/points/2026-11-06/" in l for l in links))

    def test_daily_feed_limit_30(self):
        links = _items(self.out / "daily" / "index.xml")
        self.assertLessEqual(len(links), 30)
        self.assertEqual(len(links), 30)  # 至少 35 篇，应被截到上限
        self.assertEqual(len(set(links)), len(links))

    # 验收 2
    def test_search_page_local_assets(self):
        html = (self.out / "search" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r"""(?:src|href)=["']?/pagefind/pagefind-ui\.js""")
        self.assertRegex(html, r"""(?:src|href)=["']?/pagefind/pagefind-ui\.css""")
        self.assertNotRegex(html, r"https?://[^\s\"'>]*pagefind")

    def test_pagefind_runs_and_indexes_only_articles(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-1500:])
        entry = self.idx / "pagefind" / "pagefind-entry.json"
        self.assertTrue(entry.is_file())
        data = json.loads(entry.read_text(encoding="utf-8"))
        self.assertEqual(list(data["languages"]), ["zh-cn"])
        self.assertEqual(data["languages"]["zh-cn"]["page_count"], self.n_posts + self.n_daily)

    # 验收 3
    def test_no_external_resources(self):
        self.check_external(self.out)

    # 验收 5
    def test_alias_redirects(self):
        for alias, target in (("7e676532", "/posts/notes/the_moon_and_sixpense/"),
                              ("8410", "/posts/notes/working-first-5-years-md/")):
            html = (self.out / "archives" / ("%s.html" % alias)).read_text(encoding="utf-8")
            flat = html.replace('"', "").replace("'", "")
            self.assertIn("http-equiv=refresh", flat)
            self.assertRegex(flat, r"url=[^>\s]*" + re.escape(target))

    def test_list_summary_stops_at_more(self):
        html = support.section_list_html(self.out, "posts/notes")
        self.assertIn("the_moon_and_sixpense", html)
        entries = re.split(r"<article", html)[1:]
        mine = [e.split("</article>")[0] for e in entries if "the_moon_and_sixpense" in e]
        self.assertEqual(len(mine), 1)
        self.assertNotIn("<!--more-->", mine[0])
        self.assertNotIn("&lt;!--more--&gt;", mine[0])
        # 「施特略夫」在 more 之前的段落里也出现过；more 之后那句独有「荷兰画家」
        self.assertNotIn("荷兰画家", mine[0])
        self.assertIn("斯特里克兰德太太", mine[0])

    def test_no_mobai(self):
        self.check_no_text(self.out, b"mobai.space")

    # helpers
    def check_external(self, out):
        pats = [r"<script[^>]*\bsrc=[\"']?(?:https?:)?//", r"<img[^>]*\bsrc=[\"']?(?:https?:)?//",
                r"<iframe", r"<video", r"<audio", r"<embed", r"<object", r"disqus", r"busuanzi"]
        link = re.compile(r"<link\b[^>]*>", re.I)
        for p in out.rglob("*"):
            if not p.is_file() or p.suffix not in (".html", ".xml", ".txt", ".js", ".css", ".json"):
                continue
            t = p.read_text(encoding="utf-8", errors="replace")
            for pat in pats:
                self.assertIsNone(re.search(pat, t, re.I), "%s: %s" % (p.relative_to(out), pat))
            for tag in link.findall(t):
                if re.search(r"rel=[\"']?(stylesheet|preload|font)", tag, re.I) or "font" in tag.lower():
                    self.assertIsNone(re.search(r"href=[\"']?(?:https?:)?//", tag, re.I),
                                      "%s: 外部链接资源" % p.relative_to(out))

    def check_no_text(self, out, needle):
        for p in out.rglob("*"):
            if p.is_file():
                self.assertNotIn(needle, p.read_bytes(), str(p.relative_to(out)))


class WithDailyAndMoreContent(WithDaily):
    """回归（终审 C-1）：多一篇博客、多一篇合法 daily，整组断言照样成立。"""
    extra = staticmethod(_add_daily_and_more)


class BaseOnly(unittest.TestCase):
    extra = None

    @classmethod
    def setUpClass(cls):
        tmp, cls.site, cls.out, cls.proc = _make(cls.extra)
        cls.addClassCleanup(tmp.cleanup)
        _expected(cls)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf, cls.idx = _pagefind(cls.site, cls.out)

    def test_index_count_equals_articles(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-1500:])
        data = json.loads((self.idx / "pagefind" / "pagefind-entry.json").read_text(encoding="utf-8"))
        self.assertEqual(list(data["languages"]), ["zh-cn"])
        self.assertEqual(data["languages"]["zh-cn"]["page_count"], self.n_posts + self.n_daily)

    def test_home_feed_posts_only(self):
        links = _items(self.out / "index.xml")
        self.assertEqual(len(links), min(self.n_posts, support.rss_limit()))
        self.assertNotIn("/daily/", (self.out / "index.xml").read_text(encoding="utf-8"))

    def test_external(self):
        WithDaily.check_external(self, self.out)

    def test_no_mobai(self):
        WithDaily.check_no_text(self, self.out, b"mobai.space")


class BaseOnlyAndMoreContent(BaseOnly):
    extra = staticmethod(support.add_more_content)


class OtherBaseURL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp, cls.site, cls.out, cls.proc = _make(_add_daily, ("--baseURL", "https://example.com/"))
        cls.addClassCleanup(tmp.cleanup)

    def test_build_ok(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr[-2000:])

    def test_domain_replaced(self):
        configured = urlsplit(support.base_url()).hostname
        for rel in ("robots.txt", "sitemap.xml", "index.xml"):
            t = (self.out / rel).read_text(encoding="utf-8")
            self.assertIn("example.com", t, rel)
            self.assertNotIn(configured, t, rel)

    def test_no_old_domain_anywhere(self):
        configured = urlsplit(support.base_url()).hostname.encode()
        for p in self.out.rglob("*"):
            if p.is_file():
                b = p.read_bytes()
                self.assertNotIn(configured, b, str(p.relative_to(self.out)))
                self.assertNotIn(b"mobai.space", b, str(p.relative_to(self.out)))


if __name__ == "__main__":
    unittest.main()
