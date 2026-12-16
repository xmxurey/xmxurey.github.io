"""T09: 站点配置与内容骨架的构建断言（独立测试）。"""
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from tests import support

POSTS = ("the_moon_and_sixpense", "working-first-5-years-md")


def _daily_article(d, title):
    return ('{\n  "title": "%s",\n  "date": "%s",\n  "contract": 1,\n'
            '  "description": "示例数据，内容均为虚构",\n  "tags": ["示例"]\n}\n\n'
            '## 虚构要闻\n\n### [虚构条目 %s](https://example.com/fictional/%s)\n\n'
            '示例摘要，仅用于演示。\n') % (title, d, d, d)


class _Base(unittest.TestCase):
    @classmethod
    def build_in(cls, extra=None):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        site = support.copy_site(root / "site")
        if extra:
            extra(site)
        out = root / "out"
        proc = support.build(site, out)
        return proc, out


class BaseBuild(_Base):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.out = cls.build_in()

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    # 验收 1
    def test_exit_zero(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr[-2000:])

    def test_no_warn_or_deprecated(self):
        for stream in (self.proc.stdout, self.proc.stderr):
            self.assertNotIn("WARN", stream)
            self.assertNotIn("deprecated", stream.lower())

    # 验收 2
    def test_expected_files(self):
        need = ["index.html", "posts/index.html", "posts/ai/index.html", "posts/points/index.html",
                "posts/notes/index.html", "daily/index.html",
                "daily/digest/index.html", "daily/points/index.html",
                "tags/index.html", "archives/index.html", "search/index.html",
                "404.html", "index.xml", "daily/index.xml", "sitemap.xml",
                "robots.txt"]
        for rel in need:
            self.assertTrue((self.out / rel).is_file(), rel)

    def test_migrated_posts_have_pages(self):
        for slug in POSTS:
            self.assertTrue((self.out / "posts" / "notes" / slug / "index.html").is_file(), slug)

    def test_no_categories(self):
        self.assertFalse((self.out / "categories").exists())

    # 验收 3
    def test_html_lang_zh(self):
        pages = list(self.out.rglob("*.html"))
        self.assertTrue(pages)
        for p in pages:
            m = re.search(r"<html[^>]*\blang=[\"']?([\w-]+)", p.read_text(encoding="utf-8"))
            if m is None:
                # 重定向别名页等可能没有 lang；只放过明确的 refresh 页
                self.assertIn("http-equiv=refresh", p.read_text(encoding="utf-8").replace('"', ""), str(p))
                continue
            self.assertTrue(m.group(1).lower().startswith("zh"), "%s: %s" % (p, m.group(1)))

    def test_tags_title(self):
        html = self.read("tags/index.html")
        m = re.search(r"<title>(.*?)</title>", html, re.S)
        self.assertIsNotNone(m)
        self.assertIn("标签", m.group(1))
        self.assertRegex(html, r"<h1[^>]*>\s*标签\s*</h1>")

    def test_home_info_and_section_links(self):
        html = self.read("index.html")
        self.assertIn("home-info", html)
        base = re.escape(support.base_url().rstrip("/"))
        for sec in ("ai", "points", "notes"):
            self.assertRegex(html, r'href="(?:%s)?/posts/%s/?"' % (base, sec))

    def test_ui_strings_chinese(self):
        htmls = [self.read("posts/notes/%s/index.html" % s) for s in POSTS]
        joined = "\n".join(htmls)
        self.assertRegex(joined, r"\d+ 分钟")
        self.assertTrue("上一页" in joined or "下一页" in joined)
        self.assertNotIn("Prev Page", joined)
        self.assertNotIn("Next Page", joined)
        self.assertNotRegex(joined, r"\d+ min\b")

    def test_menu_entries_present(self):
        html = self.read("index.html")
        for name in ("AI", "里程点数", "随想", "归档", "标签", "搜索"):
            self.assertIn(name, html)

    # 验收 4
    def test_robots(self):
        lines = self.read("robots.txt").splitlines()
        self.assertNotIn("Disallow: /", [l.strip() for l in lines])
        self.assertIn("Sitemap: %ssitemap.xml" % support.base_url(),
                      [l.strip() for l in lines])

    def test_no_domain_leak_or_cname(self):
        self.assertFalse(list(self.out.rglob("CNAME")))
        needle = b"mobai.space"
        for p in self.out.rglob("*"):
            if p.is_file():
                self.assertNotIn(needle, p.read_bytes(), str(p))

    def test_baseurl_in_sitemap(self):
        self.assertIn(support.base_url(), self.read("sitemap.xml"))

    def test_no_external_resources(self):
        bad = ('<script src="http', '<img src="http', "<iframe", "<video",
               "<audio", "<embed", "<object")
        for p in self.out.rglob("*.html"):
            t = p.read_text(encoding="utf-8").lower()
            for b in bad:
                self.assertNotIn(b, t, "%s %s" % (p, b))
            self.assertNotIn("disqus", t)
            self.assertNotIn("busuanzi", t)


class ConfigHygiene(unittest.TestCase):
    def test_hugo_toml_values(self):
        import tomllib
        cfg = tomllib.loads((support.ROOT / "hugo.toml").read_text(encoding="utf-8"))
        # The exact domain is the acceptance snapshot (tests/snapshot_acceptance.py): changing
        # it is a one-line edit of hugo.toml and must not require touching tests.
        self.assertRegex(cfg["baseURL"], r"^https://[a-z0-9.-]+/$")
        self.assertEqual(cfg["title"], "墨问黑白")
        self.assertEqual(cfg["defaultContentLanguage"], "zh-cn")
        self.assertEqual(cfg["locale"], "zh-CN")
        self.assertIs(cfg["hasCJKLanguage"], True)
        self.assertEqual(cfg["timeZone"], "Asia/Shanghai")
        self.assertEqual(cfg["taxonomies"], {"tag": "tags"})
        self.assertEqual(cfg["params"]["mainSections"], ["posts"])
        self.assertEqual(cfg["params"]["author"], "Mersin")
        self.assertEqual(cfg["services"]["rss"]["limit"], 30)
        self.assertNotIn("languageCode", cfg)
        unsafe = cfg.get("markup", {}).get("goldmark", {}).get("renderer", {}).get("unsafe", False)
        self.assertIs(unsafe, False)
        self.assertEqual([m["name"] for m in cfg["menus"]["main"]],
                         ["AI", "里程点数", "随想", "归档", "标签", "搜索"])
        # Replacing the placeholder intro is an expected edit (README 上线前待办), so only
        # its presence is permanent; the placeholder text is in tests/snapshot_acceptance.py.
        self.assertTrue(cfg["params"]["homeInfoParams"]["Content"])

    def test_i18n_is_copy_of_theme_zh(self):
        a = (support.ROOT / "i18n" / "zh-cn.yaml").read_text(encoding="utf-8")
        b = (support.ROOT / "themes" / "PaperMod" / "i18n" / "zh.yaml").read_text(encoding="utf-8")
        self.assertEqual(a, b)

    def test_daily_index_json_no_cascade(self):
        import json
        for rel in ("daily/_index.md", "daily/digest/_index.md", "daily/points/_index.md"):
            txt = (support.ROOT / "content" / rel).read_text(encoding="utf-8")
            self.assertTrue(txt.lstrip().startswith("{"), rel)
            dec = json.JSONDecoder()
            obj, _ = dec.raw_decode(txt.lstrip())
            self.assertIn("title", obj)
            self.assertNotIn("cascade", obj)

    def test_no_cname_or_domain_files_in_static(self):
        static = support.ROOT / "static"
        if static.exists():
            self.assertFalse(list(static.rglob("CNAME")))


class Rss35Daily(_Base):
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
        cls.proc, cls.out = cls.build_in(add)

    def count(self, rel):
        txt = (self.out / rel).read_text(encoding="utf-8")
        return len(re.findall(r"<item>", txt))

    def test_build_ok_and_clean(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr[-2000:])
        self.assertNotIn("WARN", self.proc.stdout + self.proc.stderr)

    def test_daily_feed_at_most_30(self):
        self.assertLessEqual(self.count("daily/index.xml"), 30)

    def test_digest_feed_at_most_30(self):
        self.assertLessEqual(self.count("daily/digest/index.xml"), 30)

    def test_digest_feed_is_capped_not_empty(self):
        # 35 篇 digest > 上限 30：条目应恰为 30，证明上限真的生效
        self.assertEqual(self.count("daily/digest/index.xml"), 30)

    def test_main_feed_at_most_30(self):
        self.assertLessEqual(self.count("index.xml"), 30)

    def test_daily_pages_built(self):
        self.assertTrue((self.out / "daily/digest/2026-10-01/index.html").is_file())
        self.assertTrue((self.out / "daily/points/2026-10-01/index.html").is_file())


if __name__ == "__main__":
    unittest.main()
