"""T11: 模板闸门 privacy_gate（L2）的独立黑盒测试（V6）。

每例都在站点副本里直接用固定版本 hugo 构建，断言退出码、stderr 里的键名/规则 ID/文件路径，
并断言 stderr 与产物里都不出现被注入的私人原文或字段值。
"""
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import support

FIXTURE = support.ROOT / "tests" / "fixtures" / "daily" / "valid" / "content"

# 虚构的私人原文与字段值：任何输出里都不许出现。
LINE_CANARY = "零号虚构行QZX771"
VAL_CANARY = "虚构字段值KJW552"
PRIV_LINE = "这一行与我相关，%s。" % LINE_CANARY

POST_FM = '---\ntitle: "闸门用例"\ndate: 2026-01-02\n%s---\n\n%s\n'


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = support.copy_site(self.root / "site")
        self.dest = self.root / "out"

    # ---- helpers ----
    def post(self, name="gate-case.md", fm="", body="普通正文。"):
        p = self.site / "content" / "posts" / name
        p.write_text(POST_FM % (fm, body), encoding="utf-8")
        return p

    def add_fixtures(self):
        shutil.copytree(FIXTURE, self.site / "content", dirs_exist_ok=True)

    def daily(self, extra_json="", body="### [虚构条目](https://example.com/x)\n\n摘要。\n",
              desc="示例数据，内容均为虚构", name="2026-11-10.md", contract=1):
        d = self.site / "content" / "daily" / "digest"
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_text('{\n  "title": "虚构日报",\n  "date": "2026-11-10",\n  "contract": %s,\n'
                     '  "description": "%s"%s\n}\n\n## 虚构要闻\n\n%s'
                     % (contract, desc, extra_json, body), encoding="utf-8")
        return p

    def run_hugo(self):
        if self.dest.exists():
            shutil.rmtree(self.dest)
        return support.build(self.site, self.dest)

    def has_line(self, r, *needles):
        for line in r.stderr.splitlines():
            if all(n in line for n in needles):
                return True
        return False

    def assert_fails(self, r, *needles, file=None):
        self.assertNotEqual(r.returncode, 0, r.stderr[-800:])
        self.assertTrue(self.has_line(r, "publish-gate:", *needles),
                        "stderr 缺 %r:\n%s" % (needles, r.stderr[-1200:]))
        if file:
            self.assertTrue(self.has_line(r, "publish-gate:", *needles, file),
                            "无同一行含路径 %s:\n%s" % (file, r.stderr[-1200:]))

    def assert_no_leak(self, r, *canaries, scan_dest=False):
        canaries = canaries or (LINE_CANARY, VAL_CANARY, "与我相关")
        for c in canaries:
            self.assertNotIn(c, r.stderr, "stderr 泄露 %r" % c)
            self.assertNotIn(c, r.stdout, "stdout 泄露 %r" % c)
        if scan_dest and self.dest.exists():
            for f in self.dest.rglob("*"):
                if f.is_file():
                    data = f.read_bytes()
                    for c in canaries:
                        self.assertNotIn(c.encode(), data, "产物 %s 泄露 %r" % (f, c))

    def assert_ok_clean(self, r):
        self.assertEqual(r.returncode, 0, r.stderr[-1200:])
        low = r.stderr.lower()
        self.assertNotIn("warn", low)
        self.assertNotIn("deprecated", low)


class FailedBuildArtifacts(Case):
    def test_failed_build_dest_has_no_private_text(self):
        # 规格歧义：「产物中不出现私人原文」是否也适用于失败构建遗留的半成品目录。
        # 这里取严格读法；Hugo 在闸门报错前可能已写出部分页面。
        self.post(fm="build:\n  list: local\n  render: never\n", body=PRIV_LINE)
        r = self.run_hugo()
        self.assertNotEqual(r.returncode, 0)
        self.assert_no_leak(r, scan_dest=True)


class PerPageGate(Case):
    def test_forbidden_key_with_build_list_never(self):
        self.post(fm="build:\n  list: never\nrelevant_to_me: false\n")
        r = self.run_hugo()
        self.assert_fails(r, 'forbidden key "relevant_to_me"', file="gate-case.md")

    def test_forbidden_key_string_value_not_leaked(self):
        self.post(fm='relevant_to_me: "%s"\n' % VAL_CANARY)
        r = self.run_hugo()
        self.assert_fails(r, 'forbidden key "relevant_to_me"', file="gate-case.md")
        self.assert_no_leak(r)

    def test_why_relevant_forbidden(self):
        self.post(fm='why_relevant: "%s"\n' % VAL_CANARY)
        r = self.run_hugo()
        self.assert_fails(r, 'forbidden key "why_relevant"', file="gate-case.md")
        self.assert_no_leak(r)

    def test_case_variant_forbidden_keys_in_non_daily_page(self):
        # T08 R2：非 daily 页面里禁用键的大小写变体，L2 必须拦下。
        for key in ("Relevant_To_Me", "RELEVANT_TO_ME", "Why_Relevant"):
            with self.subTest(key=key):
                self.post(fm='%s: "%s"\n' % (key, VAL_CANARY))
                r = self.run_hugo()
                self.assertNotEqual(r.returncode, 0, r.stderr[-800:])
                self.assertIn("publish-gate:", r.stderr)
                self.assertIn("gate-case.md", r.stderr)
                self.assertIn("forbidden key", r.stderr)
                self.assert_no_leak(r)

    def test_clean_post_passes_control(self):
        self.post(fm="")
        self.assert_ok_clean(self.run_hugo())

    def test_bad_page_among_clean_pages_still_fails(self):
        self.post(name="a-clean.md")
        self.post(name="z-bad.md", fm='relevant_to_me: "%s"\n' % VAL_CANARY)
        r = self.run_hugo()
        self.assert_fails(r, 'forbidden key "relevant_to_me"', file="z-bad.md")
        self.assertFalse(self.has_line(r, "publish-gate:", "a-clean.md"))


class HomeTraversal(Case):
    def test_outputs_rss_with_private_phrase(self):
        self.post(fm='outputs: ["rss"]\n', body=PRIV_LINE)
        r = self.run_hugo()
        self.assert_fails(r, "rule self-relevant", file="gate-case.md")
        self.assert_no_leak(r)

    def test_list_local_render_never_with_private_phrase(self):
        self.post(fm="build:\n  list: local\n  render: never\n", body=PRIV_LINE)
        r = self.run_hugo()
        self.assert_fails(r, "rule self-relevant", file="gate-case.md")
        self.assert_no_leak(r)

    def test_render_never_with_forbidden_key(self):
        self.post(fm='build:\n  render: never\nrelevant_to_me: "%s"\n' % VAL_CANARY)
        r = self.run_hugo()
        self.assert_fails(r, 'forbidden key "relevant_to_me"', file="gate-case.md")
        self.assert_no_leak(r)

    def test_controls_clean_variants_pass(self):
        for fm in ('outputs: ["rss"]\n', "build:\n  list: local\n  render: never\n"):
            with self.subTest(fm=fm):
                self.post(fm=fm)
                self.assert_ok_clean(self.run_hugo())


class DailyWhitelist(Case):
    def test_unknown_build_key_and_private_phrase_together(self):
        p = self.daily(extra_json=',\n  "build": {"list": "local", "render": "never"}',
                       body="### [虚构条目](https://example.com/x)\n\n%s\n" % PRIV_LINE)
        r = self.run_hugo()
        self.assert_fails(r, 'unknown key "build"', file=p.name)
        self.assert_fails(r, "rule self-relevant", file=p.name)
        self.assert_no_leak(r)

    def test_unknown_layout_key(self):
        p = self.daily(extra_json=',\n  "layout": "x"')
        r = self.run_hugo()
        self.assert_fails(r, 'unknown key "layout"', file=p.name)

    def test_shortcode_in_description(self):
        p = self.daily(desc="{{< %s >}}" % VAL_CANARY)
        r = self.run_hugo()
        self.assert_fails(r, "rule shortcode", file=p.name)
        self.assert_no_leak(r)

    def test_contract_version_error_format(self):
        p = self.daily(contract=2)
        r = self.run_hugo()
        self.assert_fails(r, "rule CONTRACT_VERSION in", file=p.name)

    def test_valid_daily_passes_control(self):
        self.daily()
        self.assert_ok_clean(self.run_hugo())

    def _cascade(self):
        idx = self.site / "content" / "daily" / "_index.md"
        idx.write_text('{\n  "title": "每日精选",\n  "cascade": {"showtoc": true}\n}\n',
                       encoding="utf-8")

    def test_unregistered_cascade_key_fails_then_registered_passes(self):
        self.add_fixtures()
        self._cascade()
        r = self.run_hugo()
        self.assert_fails(r, 'unknown key "showtoc"')
        self.assertIn("site_cascade_keys", r.stderr)

        rules = self.site / "data" / "publish_rules.toml"
        text = rules.read_text(encoding="utf-8")
        self.assertIn("site_cascade_keys = []", text)
        rules.write_text(text.replace("site_cascade_keys = []",
                                      'site_cascade_keys = ["showtoc"]'), encoding="utf-8")
        self.assert_ok_clean(self.run_hugo())


class ScopeAndErrors(Case):
    def _index(self, body):
        idx = self.site / "content" / "daily" / "_index.md"
        idx.write_text('{\n  "title": "每日精选"\n}\n\n%s\n' % body, encoding="utf-8")

    def test_daily_index_bracket_passes(self):
        self._index("〔虚构括号〕")
        self.assert_ok_clean(self.run_hugo())

    def test_daily_index_self_relevant_fails(self):
        self._index(PRIV_LINE)
        r = self.run_hugo()
        self.assert_fails(r, "rule self-relevant", file="daily/_index.md")
        self.assert_no_leak(r)

    def test_non_daily_page_bracket_passes(self):
        self.post(body="〔虚构括号〕")
        self.assert_ok_clean(self.run_hugo())

    def test_missing_rules_file_fails(self):
        (self.site / "data" / "publish_rules.toml").unlink()
        r = self.run_hugo()
        self.assertNotEqual(r.returncode, 0, r.stderr[-800:])
        self.assertIn("publish-gate: rules missing", r.stderr)

    def test_real_site_passes_zero_warnings(self):
        self.assert_ok_clean(self.run_hugo())

    def test_real_site_with_all_valid_fixtures_passes_zero_warnings(self):
        self.add_fixtures()
        self.assert_ok_clean(self.run_hugo())


class KnownHoleAndLeaks(Case):
    def test_known_hole_list_never_plus_rss_passes(self):
        # 已知漏洞：build.list=never 且 outputs 只有 rss 的页面，首页遍历与逐页闸门都碰不到
        # （不进 .RegularPagesRecursive、也不渲染 HTML），直接运行 hugo 会通过。
        # 这由 T12 的 L1/L3 流水线兜底；若此处变红，说明覆盖边界变了，需更新 design 2.1。
        self.post(fm='build:\n  list: never\noutputs: ["rss"]\n', body=PRIV_LINE)
        r = self.run_hugo()
        self.assertEqual(r.returncode, 0, r.stderr[-800:])

    def test_failure_outputs_do_not_echo_private_text(self):
        # 多种违规叠加，stderr 只许有键名/规则 ID/路径。
        self.post(name="p1.md", fm='relevant_to_me: "%s"\noutputs: ["rss"]\n' % VAL_CANARY,
                  body=PRIV_LINE)
        self.daily(desc="{{< %s >}}" % VAL_CANARY, extra_json=',\n  "layout": "%s"' % VAL_CANARY,
                   body="### [虚构条目](https://example.com/x)\n\n%s\n" % PRIV_LINE)
        r = self.run_hugo()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("publish-gate:", r.stderr)
        self.assert_no_leak(r)
        for line in r.stderr.splitlines():
            self.assertNotIn(PRIV_LINE, line)


if __name__ == "__main__":
    unittest.main()
