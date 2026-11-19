"""T11: 模板闸门 privacy_gate（L2）。

每一例都在 copy_site 出来的副本里直接运行固定版本的 hugo（不经过 make、不跑 L1/L3），
断言 stderr 里有预期的键名或规则 ID 和那个文件的路径，不只断言退出码。
每个用例的文档串写明它对应 design 六 V6 的哪一条、能抓住哪种变异。
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from tests import support

FIXTURES = support.ROOT / "tests" / "fixtures" / "daily"

# 夹具里的私人内容全部虚构。断言它们不出现在 Hugo 的任何输出里。
SECRET_LINE = "这一行是虚构的私密段落，与我相关，绝不该出现在日志里"
SECRET_VALUE = "虚构私密字段值甲乙丙"
LEAK_MARKERS = (SECRET_LINE, "绝不该出现在日志里", SECRET_VALUE)


def _post(front, body="普通正文。"):
    return "---\n%s\n---\n\n%s\n" % (front.strip("\n"), body)


def _daily(extra="", body=None, description="示例数据，内容均为虚构"):
    if body is None:
        body = ("### [虚构条目](https://example.com/fictional/gate)\n\n"
                "虚构摘要，仅用于演示。\n")
    return ('{\n  "title": "虚构日报 · 2026-11-18",\n  "date": "2026-11-18",\n'
            '  "contract": 1,\n  "description": "%s"%s\n}\n\n%s'
            % (description, extra, body))


class GateCase(unittest.TestCase):
    """每个用例一份独立副本。"""

    def run_hugo(self, files=None, mutate=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        site = support.copy_site(root / "site")
        for rel, text in (files or {}).items():
            p = site / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        if mutate:
            mutate(site)
        out = root / "out"
        proc = support.build(site, out)
        self.out = out
        return proc

    def assertFails(self, proc, *needles):
        self.assertNotEqual(proc.returncode, 0, "hugo 应该失败，但通过了")
        for n in needles:
            self.assertIn(n, proc.stderr)
        log = proc.stdout + proc.stderr
        for m in LEAK_MARKERS:
            self.assertNotIn(m, log, "日志里泄露了私人内容")

    def assertPasses(self, proc):
        log = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
        self.assertNotIn("WARN", log)
        self.assertNotIn("deprecated", log)
        self.assertNotIn("ERROR", log)


class PerPageGate(GateCase):
    def test_list_never_forbidden_key_false(self):
        """V6(a) 逐页闸门：list:never 不在首页遍历集合里，只能靠它自己 <head> 里的闸门。
        值为 false 也算违规。变异：去掉 extend_head 的调用或改成 partialCached → 变绿。"""
        proc = self.run_hugo({"content/posts/gate-a.md": _post(
            'title: "a"\nbuild:\n  list: never\nrelevant_to_me: false')})
        self.assertFails(proc, 'publish-gate: forbidden key "relevant_to_me" in',
                         "posts/gate-a.md")

    def test_forbidden_key_case_variant_non_daily(self):
        """L1 查不到非 daily 页面里禁用键的大小写变体（T08 R2），靠 L2：
        Hugo 把参数键转成小写，isset 命中；值不进日志。"""
        proc = self.run_hugo({"content/posts/gate-case.md": _post(
            'title: "c"\nbuild:\n  list: never\nWhy_Relevant: "%s"' % SECRET_VALUE)})
        self.assertFails(proc, 'publish-gate: forbidden key "why_relevant" in',
                         "posts/gate-case.md")

    def test_errors_are_per_page_not_cached(self):
        """两个不同页面各自违规，两处都要报出（闸门不能只跑一次或被缓存）。"""
        proc = self.run_hugo({
            "content/posts/gate-p1.md": _post('title: "p1"\nbuild:\n  list: never\nrelevant_to_me: 1'),
            "content/posts/gate-p2.md": _post('title: "p2"\nbuild:\n  list: never\nwhy_relevant: 1'),
        })
        self.assertFails(proc, 'forbidden key "relevant_to_me" in content/posts/gate-p1.md',
                         'forbidden key "why_relevant" in content/posts/gate-p2.md')

    def test_text_rule_in_front_matter_value(self):
        """第 3 条：front matter 的值（jsonify .Params）也查文本规则。"""
        proc = self.run_hugo({"content/posts/gate-fm.md": _post(
            'title: "%s"' % SECRET_LINE)})
        self.assertFails(proc, "publish-gate: rule self-relevant in", "posts/gate-fm.md")


class HomeTraversal(GateCase):
    def test_outputs_rss_only_text_rule(self):
        """V6(b) 首页遍历加第 3 条：outputs:[rss] 没有 HTML，只能靠首页遍历。
        变异：去掉首页遍历 → 变绿。"""
        proc = self.run_hugo({"content/posts/gate-b.md": _post(
            'title: "b"\noutputs: ["rss"]', SECRET_LINE)})
        self.assertFails(proc, "publish-gate: rule self-relevant in", "posts/gate-b.md")

    def test_list_local_render_never_text_rule(self):
        """V6(c) list:local 不在 site.RegularPages 里，但在首页的 .RegularPagesRecursive 里。
        变异：把遍历对象换成 site.RegularPages → 变绿。"""
        proc = self.run_hugo({"content/posts/gate-c.md": _post(
            'title: "c"\nbuild:\n  list: local\n  render: never', SECRET_LINE)})
        self.assertFails(proc, "publish-gate: rule self-relevant in", "posts/gate-c.md")

    def test_render_never_forbidden_key(self):
        """V6(d) 首页遍历加第 2 条：render:never 没有 HTML。"""
        proc = self.run_hugo({"content/posts/gate-d.md": _post(
            'title: "d"\nbuild:\n  render: never\nrelevant_to_me: "%s"' % SECRET_VALUE)})
        self.assertFails(proc, 'publish-gate: forbidden key "relevant_to_me" in',
                         "posts/gate-d.md")


class DailyWhitelist(GateCase):
    D = "content/daily/digest/2026-11-18.md"

    def test_build_key_and_text_rule_together(self):
        """V6(e) daily 文章带 build（list local, render never）且正文违规：两条都报。"""
        proc = self.run_hugo({self.D: _daily(
            ',\n  "build": {"list": "local", "render": "never"}',
            body="### [虚构条目](https://example.com/fictional/e)\n\n%s\n" % SECRET_LINE)})
        self.assertFails(
            proc,
            'publish-gate: unknown key "build" in content/daily/digest/2026-11-18.md'
            "（若该键来自站点 cascade，请登记到 site_cascade_keys）",
            "publish-gate: rule self-relevant in content/daily/digest/2026-11-18.md")

    def test_layout_key(self):
        """V6(f) 只多一个 layout。"""
        proc = self.run_hugo({self.D: _daily(',\n  "layout": "x"')})
        self.assertFails(proc, 'publish-gate: unknown key "layout" in', "daily/digest/2026-11-18.md")

    def test_shortcode_in_description(self):
        """V6(f) description 含 {{< ：证明序列化时用了 noHTMLEscape。"""
        proc = self.run_hugo({self.D: _daily(description="虚构描述 {{< 结尾")})
        self.assertFails(proc, "publish-gate: rule shortcode in", "daily/digest/2026-11-18.md")

    def test_daily_body_text_rule(self):
        """V6(f) daily 正文含「与我相关」。"""
        proc = self.run_hugo({self.D: _daily(
            body="### [虚构条目](https://example.com/fictional/f)\n\n%s\n" % SECRET_LINE)})
        self.assertFails(proc, "publish-gate: rule self-relevant in", "daily/digest/2026-11-18.md")

    def test_daily_scope_rule_only_on_daily(self):
        """daily 范围的规则（〔）在 daily 文章里命中。"""
        proc = self.run_hugo({self.D: _daily(
            body="### [虚构条目](https://example.com/fictional/g)\n\n虚构〔括号\n")})
        self.assertFails(proc, "publish-gate: rule bracket-open in", "daily/digest/2026-11-18.md")

    def test_unknown_non_ascii_key_name_is_masked(self):
        """键名本身可能带出私人措辞：非安全 ASCII 的键名显示为 ?，原键名不进日志。"""
        proc = self.run_hugo({self.D: _daily(',\n  "%s": 1' % SECRET_VALUE)})
        self.assertFails(proc, 'publish-gate: unknown key "?" in', "daily/digest/2026-11-18.md")

    def test_unaccepted_contract(self):
        """第 4 条：contract 版本不在 accepted_contracts 里也报错。"""
        text = _daily().replace('"contract": 1', '"contract": 2')
        proc = self.run_hugo({self.D: text})
        self.assertFails(proc, "publish-gate: rule CONTRACT_VERSION in", "daily/digest/2026-11-18.md")

    def test_cascade_unregistered_then_registered(self):
        """V6(h) _index.md cascade 的键不登记时失败；登记到副本的 site_cascade_keys 后通过。"""
        index = '{\n  "title": "每日精选",\n  "cascade": {"showtoc": true}\n}\n'
        valid = FIXTURES / "valid" / "content"

        def add_valid(site):
            shutil.copytree(valid, site / "content", dirs_exist_ok=True)

        proc = self.run_hugo({"content/daily/_index.md": index}, add_valid)
        self.assertFails(proc, 'publish-gate: unknown key "showtoc" in', "content/daily/digest/2026-11-18.md")

        def register(site):
            add_valid(site)
            rules = site / "data" / "publish_rules.toml"
            text = rules.read_text(encoding="utf-8")
            new = text.replace("site_cascade_keys = []", 'site_cascade_keys = ["showtoc"]')
            self.assertNotEqual(new, text)
            rules.write_text(new, encoding="utf-8")

        self.assertPasses(self.run_hugo({"content/daily/_index.md": index}, register))


class ScopeAndFailure(GateCase):
    def test_daily_index_only_all_scope(self):
        """V6(g) content/daily/_index.md 只套 all 范围：含 〔 通过，含「与我相关」失败。"""
        ok = '{\n  "title": "每日精选"\n}\n\n虚构〔说明〕文字。\n'
        self.assertPasses(self.run_hugo({"content/daily/_index.md": ok}))
        bad = '{\n  "title": "每日精选"\n}\n\n%s\n' % SECRET_LINE
        proc = self.run_hugo({"content/daily/_index.md": bad})
        self.assertFails(proc, "publish-gate: rule self-relevant in content/daily/_index.md")

    def test_only_site_owned_daily_indexes_are_exempt(self):
        """F-9：content/daily/ 下只有站点自有的三个 _index.md 只套 all；其他 _index.md
        （分支 bundle、未知 stream）按 daily 处理并报 PATH_PATTERN。
        变异：把 $isDaily 改回 and (eq .Section "daily") .IsPage → 第二段变绿。"""
        ok = '{\n  "title": "每日精选"\n}\n\n虚构〔说明〕文字。\n'
        self.assertPasses(self.run_hugo({"content/daily/_index.md": ok,
                                         "content/daily/digest/_index.md": ok,
                                         "content/daily/points/_index.md": ok}))
        for rel in ("content/daily/digest/2026-11-18/_index.md", "content/daily/other/_index.md"):
            with self.subTest(rel=rel):
                proc = self.run_hugo({rel: ok})
                self.assertFails(proc, "publish-gate: rule PATH_PATTERN in %s" % rel,
                                 "publish-gate: rule bracket-open in %s" % rel)

    def test_rules_missing(self):
        """V6(i) 删掉规则文件：出错按失败处理。"""
        proc = self.run_hugo(mutate=lambda s: (s / "data" / "publish_rules.toml").unlink())
        self.assertFails(proc, "publish-gate: rules missing")

    def test_rules_incomplete(self):
        """规则文件在但缺必需的表（forbidden_keys / text / daily）：同样按失败处理。"""
        proc = self.run_hugo(mutate=lambda s: (s / "data" / "publish_rules.toml").write_text(
            "rules_version = 1\n", encoding="utf-8"))
        self.assertFails(proc, "publish-gate: rules missing")

    def test_real_site_passes_clean(self):
        """真实站点构建通过且 0 警告。"""
        self.assertPasses(self.run_hugo())

    def test_all_valid_fixtures_pass_clean(self):
        """叠加全部 valid 夹具的副本构建通过且 0 警告。"""
        valid = FIXTURES / "valid" / "content"
        self.assertPasses(self.run_hugo(mutate=lambda s: shutil.copytree(
            valid, s / "content", dirs_exist_ok=True)))


class KnownGap(GateCase):
    def test_list_never_rss_only_passes_hugo(self):
        """V6(j) 已知漏洞（design 2.1 剩余漏洞）：list:never 加 outputs:[rss]，没有 HTML、
        也不在首页遍历的集合里，直接运行 hugo 会通过。这是已知漏洞，由 L1 / L3
        （make build，T12）兜底；这里只锁定 L2 的覆盖边界。"""
        proc = self.run_hugo({"content/posts/gate-j.md": _post(
            'title: "j"\nbuild:\n  list: never\noutputs: ["rss"]', "虚构正文，与我相关。")})
        self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
        self.assertNotIn("publish-gate", proc.stderr)


if __name__ == "__main__":
    unittest.main()
