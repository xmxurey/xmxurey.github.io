"""T12: make build 流水线（独立黑盒测试）。

在 copy_site 出来的副本里运行 `make -C <副本> build TOOLS_DIR=<绝对路径>`，
只断言退出码、stderr 里的规则 ID、以及副本里 public/ 与 public.next/ 的状态。
"""
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import support

FIXTURES = support.ROOT / "tests" / "fixtures" / "daily"
VALID = FIXTURES / "valid" / "content"
INVALID = sorted(p for p in (FIXTURES / "invalid").iterdir() if p.is_dir())
CANARY = "零号虚构行QZX771"
PRIV = "这一行与我相关，%s。" % CANARY
POST = '---\ntitle: "流水线用例"\ndate: 2026-01-02\n%s---\n\n%s\n'


def _tools():
    support.hugo_bin()          # 找不到则失败
    support.pagefind_cmd()
    return support.tools_dir().resolve()


def make_build(site, tools=None):
    tools = tools or _tools()
    return subprocess.run(["make", "-C", str(site), "build", "TOOLS_DIR=%s" % tools],
                          capture_output=True, text=True, timeout=600, env=support.make_env())


def tree_digest(root):
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def fragment_urls(public):
    urls = []
    for f in (public / "pagefind" / "fragment").glob("*"):
        b = gzip.decompress(f.read_bytes())
        urls.append(json.loads(b[len(b"pagefind_dcd"):])["url"])
    return sorted(urls)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = support.copy_site(self.root / "site")

    def add_valid(self):
        shutil.copytree(VALID, self.site / "content", dirs_exist_ok=True)

    def assert_no_products(self, site=None):
        site = site or self.site
        self.assertFalse((site / "public").exists(), "不该有 public/")
        self.assertFalse((site / "public.next").exists(), "不该有 public.next/")

    def assert_fail_clean(self, r):
        self.assertNotEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        self.assertFalse((self.site / "public.next").exists())

    def post(self, name, fm="", body="普通正文。"):
        p = self.site / "content" / "posts" / name
        p.write_text(POST % (fm, body), encoding="utf-8")
        return p

    def good_build(self):
        r = make_build(self.site)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        self.assertTrue((self.site / "public").is_dir())
        return tree_digest(self.site / "public")


class RealSite(Base):
    more_content = False

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.site = support.copy_site(Path(cls._tmp.name) / "site")
        cls.add_content(cls.site)
        articles = support.published_articles(cls.site)
        cls.n_articles = len(articles["posts"]) + len(articles["daily"])
        cls.r = make_build(cls.site)
        cls.public = cls.site / "public"

    @classmethod
    def add_content(cls, site):
        shutil.copytree(VALID, site / "content", dirs_exist_ok=True)
        if cls.more_content:
            support.add_more_content(site)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        pass

    def test_success_exit_and_layout(self):
        self.assertEqual(self.r.returncode, 0, self.r.stdout[-800:] + self.r.stderr[-800:])
        self.assertTrue((self.public / "index.html").is_file())
        self.assertTrue((self.public / "pagefind" / "pagefind-entry.json").is_file())
        self.assertFalse((self.site / "public.next").exists())

    def test_success_no_warn_and_no_cname_or_domain(self):
        out = self.r.stdout + self.r.stderr
        self.assertNotIn("WARN", out)
        self.assertNotIn("deprecated", out)
        self.assertFalse((self.public / "CNAME").exists())
        for p in self.public.rglob("*"):
            if p.is_file() and "pagefind" not in p.parts:
                self.assertNotIn(b"mobai.space", p.read_bytes(), str(p))

    def test_minified_output_has_no_external_resources(self):
        pats = [r"<script\b[^>]*\bsrc\s*=\s*[\"']?(?:https?:)?//",
                r"<img\b[^>]*\bsrc\s*=\s*[\"']?(?:https?:)?//",
                r"<link\b[^>]*\bhref\s*=\s*[\"']?https?://[^>]*stylesheet",
                r"<link\b[^>]*stylesheet[^>]*\bhref\s*=\s*[\"']?https?://",
                r"<iframe", r"<video", r"<audio", r"<embed", r"<object",
                r"disqus", r"busuanzi"]
        n = 0
        for p in self.public.rglob("*.html"):
            if "pagefind" in p.parts:
                continue
            n += 1
            t = p.read_text(encoding="utf-8")
            for pat in pats:
                self.assertIsNone(re.search(pat, t, re.I), "%s 命中 %s" % (p, pat))
        self.assertGreater(n, 5)

    def test_assertion_style_catches_unquoted_attributes(self):
        # 对照：断言用的正则对带引号与不带引号的外链都要命中（minify 会去掉引号）
        pat = r"<script\b[^>]*\bsrc\s*=\s*[\"']?(?:https?:)?//"
        self.assertTrue(re.search(pat, '<script src=https://x.example/a.js>'))
        self.assertTrue(re.search(pat, '<script src="https://x.example/a.js">'))
        self.assertFalse(re.search(pat, '<script src=/assets/a.js>'))

    def test_minify_actually_applied(self):
        # 机制标志：minify 会让产物首页没有缩进换行；至少存在无引号属性
        t = (self.public / "index.html").read_text(encoding="utf-8")
        self.assertRegex(t, r"=[A-Za-z0-9/_.#-]+[ >]")

    def test_pagefind_indexes_only_article_pages(self):
        urls = fragment_urls(self.public)
        self.assertEqual(len(urls), self.n_articles, urls)
        for u in urls:
            self.assertRegex(u, r"^/(posts/[^/]+/[^/]+|daily/[^/]+/[^/]+)/$")
        entry = json.loads((self.public / "pagefind" / "pagefind-entry.json").read_text())
        self.assertEqual(entry["languages"]["zh-cn"]["page_count"], self.n_articles)

    def test_pagefind_yml_is_read(self):
        # metamorphic：删除 pagefind.yml 后，被索引的页面应变多（首页/列表/标签等进索引）
        site = support.copy_site(Path(self._tmp.name) / "noyml")
        self.add_content(site)
        (site / "pagefind.yml").unlink()
        r = make_build(site)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        self.assertGreater(len(fragment_urls(site / "public")), self.n_articles)


class RealSiteWithMoreContent(RealSite):
    """回归（终审 C-1）：多一篇博客、多一篇合法 daily，整组断言照样成立（含 make build 的 L1）。"""
    more_content = True


class InvalidFixtures(Base):
    def test_every_invalid_fixture_fails_without_products(self):
        self.assertGreater(len(INVALID), 30)
        tools = _tools()
        for fx in INVALID:
            with self.subTest(fixture=fx.name):
                site = support.copy_site(self.root / ("s_" + fx.name))
                shutil.copytree(fx / "content", site / "content", dirs_exist_ok=True)
                r = make_build(site, tools)
                self.assertNotEqual(r.returncode, 0, r.stdout[-400:])
                self.assert_no_products(site)
                shutil.rmtree(site)

    def test_text_fixture_reports_rule_id(self):
        shutil.copytree(INVALID[0].parent / "TEXT__self-relevant" / "content",
                        self.site / "content", dirs_exist_ok=True)
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("TEXT:self-relevant", r.stderr)
        self.assert_no_products()


class OutputOnlyLeaks(Base):
    def _check_leak(self, r):
        self.assertNotEqual(r.returncode, 0, r.stdout[-600:])
        self.assertIn("TEXT:self-relevant", r.stderr)
        self.assertNotIn(CANARY, r.stdout + r.stderr)
        self.assert_no_products()

    def test_leak_in_layout_partial(self):
        self.add_valid()
        (self.site / "layouts" / "_partials" / "leak.html").write_text(
            "<p>%s</p>\n" % PRIV, encoding="utf-8")
        (self.site / "layouts" / "_partials" / "extend_footer.html").write_text(
            '{{- partial "leak.html" . -}}\n', encoding="utf-8")
        self._check_leak(make_build(self.site))

    def test_leak_in_static_txt(self):
        self.add_valid()
        (self.site / "static").mkdir(exist_ok=True)
        (self.site / "static" / "x.txt").write_text(PRIV + "\n", encoding="utf-8")
        self._check_leak(make_build(self.site))

    def test_control_clean_static_txt_passes(self):
        self.add_valid()
        (self.site / "static").mkdir(exist_ok=True)
        (self.site / "static" / "x.txt").write_text("普通文本\n", encoding="utf-8")
        r = make_build(self.site)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        self.assertTrue((self.site / "public" / "x.txt").is_file())

    def test_leak_in_clean_looking_layout_after_good_build_keeps_public(self):
        before = self.good_build()
        (self.site / "layouts" / "_partials" / "leak.html").write_text(
            "<p>%s</p>\n" % PRIV, encoding="utf-8")
        (self.site / "layouts" / "_partials" / "extend_footer.html").write_text(
            '{{- partial "leak.html" . -}}\n', encoding="utf-8")
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("TEXT:self-relevant", r.stderr)
        self.assertFalse((self.site / "public.next").exists())
        self.assertEqual(tree_digest(self.site / "public"), before)


class RemainingHole(Base):
    FM = 'build:\n  list: never\noutputs: ["rss"]\n'

    def test_list_never_rss_post_with_private_phrase_fails(self):
        self.post("hole.md", self.FM, PRIV)
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0, r.stdout[-600:])
        self.assertIn("TEXT:self-relevant", r.stderr)
        self.assertNotIn(CANARY, r.stdout + r.stderr)
        self.assert_no_products()

    def test_same_front_matter_clean_body_passes(self):
        self.post("hole.md", self.FM, "普通正文。")
        r = make_build(self.site)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])


class FailureKeepsPrevious(Base):
    def _second_fails(self, mutate):
        before = self.good_build()
        mutate()
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0, r.stdout[-600:])
        self.assertFalse((self.site / "public.next").exists())
        self.assertEqual(tree_digest(self.site / "public"), before)
        return r

    def test_l1_failure_keeps_previous_public(self):
        def m():
            shutil.copytree(INVALID[0].parent / "TEXT__self-relevant" / "content",
                            self.site / "content", dirs_exist_ok=True)
        r = self._second_fails(m)
        self.assertIn("TEXT:self-relevant", r.stderr)

    def test_hole_post_failure_keeps_previous_public(self):
        r = self._second_fails(lambda: self.post("hole.md", RemainingHole.FM, PRIV))
        self.assertIn("TEXT:self-relevant", r.stderr)

    def test_l2_gate_failure_keeps_previous_public(self):
        # L1 看不到、L2 才拦的用例：daily/_index.md 里未登记的 cascade 键
        def m():
            self.add_valid()
            (self.site / "content" / "daily" / "_index.md").write_text(
                '{\n  "title": "每日精选",\n  "cascade": {"showtoc": true}\n}\n',
                encoding="utf-8")
        before = self.good_build()
        m()
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("publish-gate:", r.stderr, "前提：本例应由 L2 闸门拦下")
        self.assertFalse((self.site / "public.next").exists())
        self.assertEqual(tree_digest(self.site / "public"), before)

    def test_pagefind_failure_keeps_previous_public(self):
        def m():
            (self.site / "pagefind.yml").write_text("glob: [unclosed\n  - : :\n\t bad",
                                                    encoding="utf-8")
        before = self.good_build()
        m()
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0, r.stdout[-600:])
        self.assertFalse((self.site / "public.next").exists())
        self.assertEqual(tree_digest(self.site / "public"), before)

    def test_stale_public_next_is_not_left_or_published(self):
        (self.site / "public.next").mkdir()
        (self.site / "public.next" / "stale.txt").write_text("stale")
        r = make_build(self.site)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])
        self.assertFalse((self.site / "public.next").exists())
        self.assertFalse((self.site / "public" / "stale.txt").exists())

    def test_successful_rebuild_replaces_public_without_stale_files(self):
        self.good_build()
        (self.site / "public" / "stale.txt").write_text("stale")
        self.good_build()
        self.assertFalse((self.site / "public" / "stale.txt").exists())

    def test_pagefind_dir_in_hugo_output_fails(self):
        # R1：Hugo 产物含 pagefind/ 目录即失败
        (self.site / "static" / "pagefind").mkdir(parents=True)
        (self.site / "static" / "pagefind" / "a.txt").write_text("普通\n")
        r = make_build(self.site)
        self.assertNotEqual(r.returncode, 0)
        self.assert_no_products()


class ToolMarker(Base):
    def _tools_copy(self):
        dst = self.root / "tools_copy"
        shutil.copytree(_tools(), dst, symlinks=True)
        return dst

    def _marker(self, tools):
        ver = re.search(r"^HUGO_VERSION=(\S+)", (support.ROOT / "tools" / "versions.env")
                        .read_text(), re.M).group(1)
        return tools / "hugo" / ver / ".verified-sha256"

    def test_control_copied_tools_dir_builds(self):
        tools = self._tools_copy()
        r = make_build(self.site, tools)
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-600:])

    def test_wrong_marker_fails_and_points_to_make_tools(self):
        tools = self._tools_copy()
        m = self._marker(tools)
        self.assertTrue(m.is_file())
        m.write_text("0" * 64 + "\n")
        r = make_build(self.site, tools)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("make tools", r.stdout + r.stderr)
        self.assert_no_products()

    def test_missing_marker_fails(self):
        tools = self._tools_copy()
        self._marker(tools).unlink()
        r = make_build(self.site, tools)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("make tools", r.stdout + r.stderr)
        self.assert_no_products()


if __name__ == "__main__":
    unittest.main()
