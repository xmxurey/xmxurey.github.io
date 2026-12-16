"""T10: 整站构建与页面断言（RSS、搜索页、Pagefind 索引、外部资源、换域名、旧网址别名）。"""
import gzip
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from tests import support

VALID = support.ROOT / "tests" / "fixtures" / "daily" / "valid" / "content"
BAD_RESOURCES = ('<script src="http', '<img src="http', "<iframe", "<video",
                 "<audio", "<embed", "<object", "disqus", "busuanzi")


def _daily_article(d, title):
    return ('{\n  "title": "%s",\n  "date": "%s",\n  "contract": 1,\n'
            '  "description": "示例数据，内容均为虚构",\n  "tags": ["示例"]\n}\n\n'
            '## 虚构要闻\n\n### [虚构条目 %s](https://example.com/fictional/%s)\n\n'
            '示例摘要，仅用于演示。\n') % (title, d, d, d)


def _overlay_valid(site):
    shutil.copytree(VALID, site / "content", dirs_exist_ok=True)


def _pagefind(out):
    # pagefind.yml 从工作目录读取，所以在仓库根运行；--site 指向产物
    proc = subprocess.run(support.pagefind_cmd() + ["--site", str(out)],
                          capture_output=True, text=True, cwd=support.ROOT)
    return proc


def _built(testcls, extra=None, args=()):
    """Build a site copy; also record on testcls what that copy should publish."""
    tmp = tempfile.TemporaryDirectory()
    testcls.addClassCleanup(tmp.cleanup)
    root = Path(tmp.name)
    site = support.copy_site(root / "site")
    if extra:
        extra(site)
    articles = support.published_articles(site)
    testcls.n_posts, testcls.n_daily = len(articles["posts"]), len(articles["daily"])
    out = root / "out"
    proc = support.build(site, out, *args)
    return proc, out


def _overlay_valid_and_more(site):
    _overlay_valid(site)
    support.add_more_content(site)


def _read(out, rel):
    return (out / rel).read_text(encoding="utf-8")


class WithFixtures(unittest.TestCase):
    """真实站点 + valid 夹具，构建后再跑 Pagefind。期望的篇数从副本的 content/ 推导。"""
    extra = staticmethod(_overlay_valid)

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.out = _built(cls, cls.extra)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf = _pagefind(cls.out)

    def test_build_clean(self):
        self.assertNotIn("WARN", self.proc.stdout + self.proc.stderr)
        self.assertNotIn("deprecated", (self.proc.stdout + self.proc.stderr).lower())

    # 验收 1
    def test_home_rss_has_no_daily(self):
        xml = _read(self.out, "index.xml")
        self.assertNotIn("/daily/", xml)
        self.assertEqual(len(re.findall(r"<item>", xml)), min(self.n_posts, support.rss_limit()))

    def test_daily_rss_mixes_subsections(self):
        xml = _read(self.out, "daily/index.xml")
        for d in ("2026-11-18", "2026-11-17"):
            self.assertIn("/daily/digest/%s/" % d, xml)
        for d in ("2026-11-06", "2026-11-05"):
            self.assertIn("/daily/points/%s/" % d, xml)
        self.assertNotIn("/posts/", xml)

    def test_digest_rss_has_its_articles(self):
        xml = _read(self.out, "daily/digest/index.xml")
        self.assertIn("/daily/digest/2026-11-18/", xml)
        self.assertIn("/daily/digest/2026-11-17/", xml)
        self.assertNotIn("/daily/points/", xml)

    # 验收 2
    def test_search_page_uses_local_pagefind_ui(self):
        html = _read(self.out, "search/index.html")
        self.assertIn('"/pagefind/pagefind-ui.js"', html)
        self.assertIn('"/pagefind/pagefind-ui.css"', html)
        self.assertNotRegex(html, r'(?:src|href)="https?://[^"]*pagefind')

    def test_pagefind_ok_and_language(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-2000:])
        entry = json.loads(_read(self.out, "pagefind/pagefind-entry.json"))
        self.assertEqual(list(entry["languages"]), ["zh-cn"])

    def test_pagefind_indexes_only_articles(self):
        entry = json.loads(_read(self.out, "pagefind/pagefind-entry.json"))
        self.assertEqual(entry["languages"]["zh-cn"]["page_count"], self.n_posts + self.n_daily)

    def test_index_excludes_site_chrome(self):
        # 菜单词、页脚文字、阅读时间和作者（文章元信息）不应进入任何页面的索引内容
        frags = sorted((self.out / "pagefind" / "fragment").glob("*.pf_fragment"))
        self.assertEqual(len(frags), self.n_posts + self.n_daily)
        chrome = ("每日精选", "归档", "搜索", "分钟", "Mersin", "PaperMod", "Powered by")
        for f in frags:
            raw = gzip.decompress(f.read_bytes())
            data = json.loads(raw[raw.index(b"{"):])
            content = data["content"].replace("\u200b", "")
            self.assertTrue(data["meta"].get("title"), f.name)
            for w in chrome:
                self.assertNotIn(w, content, "%s %s" % (data["url"], w))

    # 验收 3
    def test_no_external_resources(self):
        for p in self.out.rglob("*"):
            if p.is_file() and p.suffix in (".html", ".xml", ".txt", ".js", ".css"):
                if "pagefind" in p.parts:
                    continue
                t = p.read_text(encoding="utf-8", errors="replace").lower()
                for b in BAD_RESOURCES:
                    self.assertNotIn(b, t, "%s %s" % (p, b))
        for p in self.out.rglob("*.html"):
            t = p.read_text(encoding="utf-8")
            self.assertNotRegex(t, r'<link[^>]+href="https?://[^"]*\.(?:css|woff2?|ttf)', str(p))
            self.assertNotRegex(t, r'<link[^>]+rel="?stylesheet"?[^>]+href="https?://', str(p))

    # 验收 4
    def test_no_old_domain(self):
        for p in self.out.rglob("*"):
            if p.is_file():
                self.assertNotIn(b"mobai.space", p.read_bytes(), str(p))

    # 验收 5
    def test_alias_redirects(self):
        for alias, target in (("archives/7e676532.html", "/posts/notes/the_moon_and_sixpense/"),
                              ("archives/8410.html", "/posts/notes/working-first-5-years-md/")):
            html = _read(self.out, alias)
            self.assertIn("http-equiv=refresh", html.replace('"', ""), alias)
            self.assertIn(target, html, alias)

    def test_more_marker_cuts_list_summary(self):
        html = support.section_list_html(self.out, "posts/notes")
        i = html.index("月亮与六便士")
        j = html.index("</article>", i)
        entry = html[i:j]
        self.assertNotIn("&lt;!--more--&gt;", entry)
        self.assertNotIn("<!--more-->", entry)
        self.assertIn("聪明而又爱慕虚荣", entry)
        self.assertNotIn("施特略夫：", entry)
        self.assertNotIn("荷兰画家", entry)


class WithFixturesAndMoreContent(WithFixtures):
    """回归（终审 C-1）：多一篇博客、多一篇合法 daily，整组断言照样成立。"""
    extra = staticmethod(_overlay_valid_and_more)


class WithoutFixtures(unittest.TestCase):
    """真实站点本身：索引只含文章页（今天的真实内容里有几篇就是几篇）。"""
    extra = None

    @classmethod
    def setUpClass(cls):
        cls.proc, cls.out = _built(cls, cls.extra)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf = _pagefind(cls.out)

    def test_index_count_is_articles_only(self):
        entry = json.loads(_read(self.out, "pagefind/pagefind-entry.json"))
        self.assertEqual(entry["languages"]["zh-cn"]["page_count"], self.n_posts + self.n_daily)

    def test_home_rss_no_daily(self):
        self.assertNotIn("/daily/", _read(self.out, "index.xml"))


class WithoutFixturesAndMoreContent(WithoutFixtures):
    extra = staticmethod(support.add_more_content)


class DailyFeedLimit(unittest.TestCase):
    """T09 验收 5：混排后 daily/index.xml 不超过 30 条。"""

    @classmethod
    def setUpClass(cls):
        def add(site):
            start = date(2026, 10, 1)
            for kind in ("digest", "points"):
                d = site / "content" / "daily" / kind
                d.mkdir(parents=True, exist_ok=True)
                for i in range(35):
                    day = start + timedelta(days=i)
                    (d / ("%s.md" % day)).write_text(
                        _daily_article(day, "虚构 %s %s" % (kind, day)), encoding="utf-8")
        cls.proc, cls.out = _built(cls, add)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]

    def test_daily_feed_exactly_30_mixed_and_newest_first(self):
        xml = _read(self.out, "daily/index.xml")
        self.assertEqual(len(re.findall(r"<item>", xml)), 30)
        self.assertIn("/daily/digest/", xml)
        self.assertIn("/daily/points/", xml)
        dates = re.findall(r"/daily/(?:digest|points)/(\d{4}-\d\d-\d\d)/</link>", xml)
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_subsection_feed_at_most_30(self):
        xml = _read(self.out, "daily/digest/index.xml")
        self.assertEqual(len(re.findall(r"<item>", xml)), 30)


class PagefindSkipsListPages(unittest.TestCase):
    """终审 F-11：pagefind.yml 的 glob 只收文章页，分页列表页（.../page/N/）不进索引。"""

    @classmethod
    def setUpClass(cls):
        def add(site):
            start = date(2026, 6, 1)
            for kind in ("digest", "points"):
                d = site / "content" / "daily" / kind
                for i in range(25):  # 超过每页 10 篇，各 stream 都会分页
                    day = start + timedelta(days=i)
                    (d / ("%s.md" % day)).write_text(
                        _daily_article(day, "虚构 %s %s" % (kind, day)), encoding="utf-8")
            # 路径形如分页页、却带文章根元素的页面：只有 glob 能把它挡在索引外。
            trap = site / "static" / "daily" / "page" / "9" / "index.html"
            trap.parent.mkdir(parents=True)
            trap.write_text('<!doctype html><html lang="zh-cn"><body><article class="post-single">'
                            "<h1>虚构分页</h1><p>虚构的分页页正文</p></article></body></html>\n",
                            encoding="utf-8")
            cls.site = site
        cls.proc, cls.out = _built(cls, add)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf = subprocess.run(support.pagefind_cmd() + ["--site", str(cls.out)],
                                capture_output=True, text=True, cwd=cls.site)

    def test_list_pages_exist(self):
        # 前提：确实有分页页，否则下面的断言分辨不出来。
        for rel in ("daily/page/1/index.html", "daily/digest/page/2/index.html",
                    "daily/points/page/3/index.html", "daily/page/9/index.html"):
            self.assertTrue((self.out / rel).is_file(), rel)

    def test_index_has_exactly_the_articles(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-2000:])
        entry = json.loads(_read(self.out, "pagefind/pagefind-entry.json"))
        self.assertEqual(entry["languages"]["zh-cn"]["page_count"], self.n_posts + self.n_daily)
        urls = []
        for f in (self.out / "pagefind" / "fragment").glob("*.pf_fragment"):
            raw = gzip.decompress(f.read_bytes())
            urls.append(json.loads(raw[raw.index(b"{"):])["url"])
        self.assertEqual(len(urls), self.n_posts + self.n_daily)
        self.assertEqual([u for u in urls if "/page/" in u], [])

    def test_glob_streams_match_rules(self):
        # glob 里逐个列出 daily 的 stream；规则文件加了 stream 而这里没加，新 stream 就搜不到。
        import tomllib
        glob = re.search(r'^glob:\s*"([^"]+)"', (support.ROOT / "pagefind.yml").read_text(
            encoding="utf-8"), re.M).group(1)
        streams = tomllib.loads((support.ROOT / "data" / "publish_rules.toml").read_text(
            encoding="utf-8"))["daily"]["streams"]
        self.assertEqual(sorted(re.findall(r"daily/([a-z0-9_-]+)/\*", glob)), sorted(streams))


class OtherBaseURL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.out = _built(cls, args=("--baseURL", "https://example.com/"))
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]

    def test_domain_replaced(self):
        configured = urlsplit(support.base_url()).hostname
        for rel in ("robots.txt", "sitemap.xml", "index.xml"):
            t = _read(self.out, rel)
            self.assertIn("example.com", t, rel)
            self.assertNotIn(configured, t, rel)


if __name__ == "__main__":
    unittest.main()
