"""T08 独立测试：scripts/check_site.py 的 CLI 黑盒验收（source / output 两种模式）。

只通过 CLI（以及 main 的异常兜底）测试；期望值来自任务书、设计稿 3.2 / 4.1 / 附录 A。
"""
import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import support

ROOT = support.ROOT
SCRIPT = ROOT / "scripts" / "check_site.py"
FIX = ROOT / "tests" / "fixtures" / "daily"
VALID = FIX / "valid" / "content"
INVALID = FIX / "invalid"
TARGET = "content/daily/digest/2026-11-18.md"

LINE_RE = re.compile(r"^(.+):(\d+): (\S+)$")
COUNT_RE = re.compile(r"^共 (\d+) 条违规$")

# 三处允许叠加的用例（T07 R2）：按预期规则 ID 集合判定
EXTRA_EXPECTED = {
    "FM_FORBIDDEN_KEY__relevant_to_me": {"FM_FORBIDDEN_KEY:relevant_to_me", "TEXT:field-relevant"},
    "FM_FORBIDDEN_KEY__why_relevant": {"FM_FORBIDDEN_KEY:why_relevant", "TEXT:field-why"},
    "TEXT__involves": {"TEXT:involves", "TEXT:bracket-open"},
}


def expected_ids(case: str) -> set:
    if case in EXTRA_EXPECTED:
        return set(EXTRA_EXPECTED[case])
    if case.startswith("HEADING_LEVEL_"):
        return {"HEADING_LEVEL"}
    return {case.replace("__", ":")}


def run_cli(*args, cwd=ROOT):
    p = subprocess.run(["python3", str(SCRIPT), *map(str, args)],
                       capture_output=True, text=True, cwd=str(cwd))
    return p


def parse(stdout: str):
    """返回 (违规列表[(path, line, rule)], 末行数字)。格式不对就断言失败。"""
    lines = stdout.splitlines()
    assert lines, "stdout 为空"
    m = COUNT_RE.match(lines[-1])
    assert m, "末行不是『共 N 条违规』: %r" % lines[-1]
    viol = []
    for ln in lines[:-1]:
        mm = LINE_RE.match(ln)
        assert mm, "行格式不符: %r" % ln
        viol.append((mm.group(1), int(mm.group(2)), mm.group(3)))
    assert int(m.group(1)) == len(viol), "计数与行数不符"
    return viol


def overlay(site: Path, src_content: Path):
    shutil.copytree(src_content, site / "content", dirs_exist_ok=True)


def write(site: Path, rel: str, data):
    p = site / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        p.write_bytes(data)
    else:
        p.write_text(data, encoding="utf-8")
    return p


def fm(**over):
    d = {"title": "虚构标题", "date": "2026-11-18", "contract": 1}
    d.update(over)
    for k in [k for k, v in d.items() if v is ...]:
        del d[k]
    return json.dumps(d, ensure_ascii=False, indent=2)


def doc(body, front=None):
    return (front if front is not None else fm()) + "\n\n" + body


ITEM = "### [虚构条目](https://example.com/a)\n"


class SiteTestCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.site = support.copy_site(Path(self._td.name) / "site")

    def source(self, *args):
        return run_cli("source", "--root", self.site, *args)

    def violations(self, *args):
        p = self.source(*args)
        return p, (parse(p.stdout) if p.returncode in (0, 1) else [])

    def rules_of(self, *args):
        p, v = self.violations(*args)
        return p, {r for _, _, r in v}

    def put_daily(self, body, front=None, rel=TARGET):
        return write(self.site, rel, doc(body, front))


# ---------------------------------------------------------------- 验收 1、2
class FixtureOverlayTests(SiteTestCase):
    def test_every_invalid_case(self):
        cases = sorted(d.name for d in INVALID.iterdir() if d.is_dir())
        self.assertGreaterEqual(len(cases), 30)
        for case in cases:
            with self.subTest(case=case):
                site = support.copy_site(Path(self._td.name) / ("s_" + case))
                overlay(site, INVALID / case / "content")
                p = run_cli("source", "--root", site)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                viol = parse(p.stdout)
                src = next((INVALID / case / "content").rglob("*.md"))
                rel = src.relative_to(INVALID / case).as_posix()
                self.assertEqual({v[0] for v in viol}, {rel})
                self.assertEqual({v[2] for v in viol}, expected_ids(case))

    def test_all_valid_overlay_passes(self):
        overlay(self.site, VALID)
        p = self.source()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(parse(p.stdout), [])
        self.assertEqual(p.stdout.splitlines()[-1], "共 0 条违规")

    def test_real_repo_content_passes(self):
        p = run_cli("source", "--root", ROOT)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p2 = run_cli("source")  # make check 的写法
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)

    def test_each_valid_file_individually(self):
        overlay(self.site, VALID)
        for f in sorted((self.site / "content" / "daily").rglob("*.md")):
            with self.subTest(f=f.name):
                p = self.source(f)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class NoLeakTests(SiteTestCase):
    def test_no_fixture_text_in_output(self):
        cases = sorted(d.name for d in INVALID.iterdir() if d.is_dir())
        for case in cases:
            with self.subTest(case=case):
                site = support.copy_site(Path(self._td.name) / ("l_" + case))
                overlay(site, INVALID / case / "content")
                p = run_cli("source", "--root", site)
                out = p.stdout + p.stderr
                for f in (INVALID / case / "content").rglob("*.md"):
                    for ln in f.read_bytes().decode("utf-8", "replace").splitlines():
                        s = ln.strip()
                        if len(s) >= 6:
                            self.assertNotIn(s, out)
                self.assertNotIn("虚构占位值", out)
                # 每一行都是规定格式
                parse(p.stdout)
                self.assertEqual(p.stderr.strip(), "", p.stderr)

    def test_private_field_values_not_printed(self):
        secret = "虚构秘密甲乙丙"
        self.put_daily(ITEM + "\n摘要。\n",
                       fm(why_relevant=secret, relevant_to_me=secret, description=secret + "与我相关"))
        p = self.source()
        self.assertEqual(p.returncode, 1)
        self.assertNotIn(secret, p.stdout + p.stderr)
        parse(p.stdout)

    def test_matched_line_original_not_printed(self):
        line = "这一行包含与我相关并带有虚构尾巴XYZ"
        self.put_daily(ITEM + line + "\n")
        p = self.source()
        self.assertEqual(p.returncode, 1)
        out = p.stdout + p.stderr
        self.assertNotIn(line, out)
        self.assertNotIn("虚构尾巴XYZ", out)
        self.assertNotIn("与我相关", out)

    def test_output_sorted_and_count(self):
        write(self.site, "content/posts/b.md", "与我相关\n今日必读\n")
        write(self.site, "content/posts/a.md", "抓取异常\n")
        p = self.source()
        self.assertEqual(p.returncode, 1)
        viol = parse(p.stdout)
        keys = [(v[0], v[1]) for v in viol]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(viol), 3)


# ---------------------------------------------------------------- 验收 3
class RulesErrorTests(SiteTestCase):
    @property
    def rules_path(self):
        return self.site / "data" / "publish_rules.toml"

    def edit_rules(self, fn):
        t = self.rules_path.read_text(encoding="utf-8")
        new = fn(t)
        self.assertNotEqual(t, new)
        self.rules_path.write_text(new, encoding="utf-8")

    def assert_exit2(self, p):
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_missing_rules_file(self):
        self.rules_path.unlink()
        self.assert_exit2(self.source())

    def test_unparseable_rules_file(self):
        self.rules_path.write_text("this is = = not toml [[[", encoding="utf-8")
        self.assert_exit2(self.source())

    def test_pattern_with_quote(self):
        self.edit_rules(lambda t: t.replace('pattern = "与我相关"', 'pattern = "与\\"我相关"'))
        self.assert_exit2(self.source())

    def test_pattern_with_backslash(self):
        self.edit_rules(lambda t: t.replace('pattern = "与我相关"', 'pattern = "与\\\\我相关"'))
        self.assert_exit2(self.source())

    def test_pattern_with_control_char(self):
        self.edit_rules(lambda t: t.replace('pattern = "与我相关"', 'pattern = "与\\u0007我相关"'))
        self.assert_exit2(self.source())

    def test_cascade_keys_with_build(self):
        self.edit_rules(lambda t: t.replace("site_cascade_keys = []", 'site_cascade_keys = ["build"]'))
        self.assert_exit2(self.source())

    def test_cascade_keys_other_publish_control_keys(self):
        for k in ["_build", "outputs", "layout", "type", "url", "slug", "aliases", "headless", "cascade"]:
            with self.subTest(key=k):
                self.rules_path.write_text(
                    (ROOT / "data" / "publish_rules.toml").read_text(encoding="utf-8")
                    .replace("site_cascade_keys = []", 'site_cascade_keys = ["%s"]' % k),
                    encoding="utf-8")
                self.assert_exit2(self.source())

    def test_cascade_overlaps_forbidden(self):
        self.edit_rules(lambda t: t.replace("site_cascade_keys = []", 'site_cascade_keys = ["why_relevant"]'))
        self.assert_exit2(self.source())

    def test_accepted_contract_without_table(self):
        self.edit_rules(lambda t: t.replace("accepted_contracts = [1]", "accepted_contracts = [1, 2]"))
        self.assert_exit2(self.source())

    def test_wrong_rules_version(self):
        self.edit_rules(lambda t: t.replace("rules_version = 1", "rules_version = 2"))
        self.assert_exit2(self.source())

    def test_good_side_harmless_cascade_key_is_quiet(self):
        self.edit_rules(lambda t: t.replace("site_cascade_keys = []", 'site_cascade_keys = ["fictional_key"]'))
        overlay(self.site, VALID)
        p = self.source()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_good_side_v2_contract_with_table_and_whitelist_by_declared_version(self):
        def fn(t):
            t = t.replace("accepted_contracts = [1]", "accepted_contracts = [1, 2]")
            return t + '\n[daily.contracts."2"]\nrequired_keys = ["title", "date", "contract"]\n' \
                       'optional_keys = ["description", "tags", "draft", "extra"]\n'
        self.edit_rules(fn)
        # v2 文件使用 extra：通过
        self.put_daily(ITEM + "摘要。\n", fm(contract=2, extra="x"))
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)
        # v1 文件使用 extra：按 v1 白名单拒绝
        self.put_daily(ITEM + "摘要。\n", fm(extra="x"))
        p, ids = self.rules_of()
        self.assertEqual(p.returncode, 1)
        self.assertEqual(ids, {"FM_UNKNOWN_KEY:extra"})

    def test_rules_edit_takes_effect(self):
        # 证明测试改的就是检查器读的规则文件
        self.edit_rules(lambda t: t + '\n[[text]]\nid = "t08probe"\npattern = "虚构探针串"\nscope = "all"\n')
        write(self.site, "content/posts/p.md", "这里有虚构探针串\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"TEXT:t08probe"})

    def test_argument_errors(self):
        for args in ([], ["bogus"], ["output"], ["source", "--nope"], ["output", "--dir"]):
            with self.subTest(args=args):
                p = run_cli(*args)
                self.assertEqual(p.returncode, 2, p.stdout + p.stderr)

    def test_output_dir_missing(self):
        p = run_cli("output", "--dir", Path(self._td.name) / "nope")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)


def load_module():
    spec = importlib.util.spec_from_file_location("t08_check_site_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MainFallbackTests(SiteTestCase):
    def call_main(self, argv):
        mod = load_module()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self._invoke(mod, argv)
        return code, out.getvalue(), err.getvalue()

    def _invoke(self, mod, argv):
        return mod.main(argv)

    def test_check_daily_keyerror_is_internal_error(self):
        overlay(self.site, VALID)
        mod = load_module()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(mod, "check_daily", side_effect=KeyError("虚构私密值")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = mod.main(["source", "--root", str(self.site)])
        self.assertEqual(code, 2)
        combined = out.getvalue() + err.getvalue()
        self.assertNotIn("虚构私密值", combined)
        self.assertNotIn("Traceback", combined)
        self.assertEqual(combined.strip(), "内部错误: KeyError")

    def test_other_exception_types_named(self):
        overlay(self.site, VALID)
        for exc in (ValueError("虚构私密值"), RuntimeError("虚构私密值"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "虚构私密值")):
            with self.subTest(exc=type(exc).__name__):
                mod = load_module()
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(mod, "check_text", side_effect=exc):
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = mod.main(["source", "--root", str(self.site)])
                self.assertEqual(code, 2)
                combined = out.getvalue() + err.getvalue()
                self.assertNotIn("虚构私密值", combined)
                self.assertEqual(combined.strip(), "内部错误: " + type(exc).__name__)

    def test_check_output_exception_is_internal_error(self):
        mod = load_module()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(mod, "check_output", side_effect=OSError("虚构私密值")):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = mod.main(["output", "--dir", self._td.name])
        self.assertEqual(code, 2)
        self.assertNotIn("虚构私密值", out.getvalue() + err.getvalue())
        self.assertIn("内部错误: OSError", out.getvalue() + err.getvalue())

    def test_main_returns_codes_without_exiting(self):
        overlay(self.site, VALID)
        mod = load_module()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(["source", "--root", str(self.site)]), 0)
        write(self.site, "content/posts/x.md", "与我相关\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(["source", "--root", str(self.site)]), 1)

    def test_good_side_no_exception_no_internal_error_text(self):
        overlay(self.site, VALID)
        p = self.source()
        self.assertNotIn("内部错误", p.stdout + p.stderr)


# ---------------------------------------------------------------- 验收 4
class BlockLengthTests(SiteTestCase):
    def body_with(self, text):
        return ITEM + text + "\n"

    def test_600_passes_601_fails_cjk(self):
        self.put_daily(self.body_with("字" * 600))
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)
        self.put_daily(self.body_with("字" * 601))
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (1, {"ITEM_TOO_LONG"}), p.stdout)

    def test_codepoints_not_bytes_or_utf16(self):
        self.put_daily(self.body_with("\U00020bb7" * 600))  # 码点 600，UTF-16 单元 1200
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)
        self.put_daily(self.body_with("\U00020bb7" * 601))
        p, ids = self.rules_of()
        self.assertEqual(ids, {"ITEM_TOO_LONG"})

    def test_strip_and_inner_newlines_counted(self):
        # 前后空白被去掉；内部换行计入：299 + "\n\n" + 299 = 600
        self.put_daily(ITEM + "\n\n   " + "a" * 299 + "\n\n" + "a" * 299 + "   \n\n\n")
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)
        self.put_daily(ITEM + "\n\n   " + "a" * 299 + "\n\n" + "a" * 300 + "   \n\n\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"ITEM_TOO_LONG"})

    def test_hash_ai_line_does_not_split_block(self):
        # 若 #AI 被当成标题，两块各 400 都通过；不切块时合计 > 600
        self.put_daily(ITEM + "a" * 400 + "\n#AI 虚构话题\n" + "b" * 400 + "\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"ITEM_TOO_LONG"})
        self.assertNotIn("HEADING_LEVEL", ids)

    def test_real_heading_does_split_block(self):
        self.put_daily(ITEM + "a" * 400 + "\n\n" + "## 分组\n" + "b" * 400 + "\n")
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)

    def test_preamble_block_counts(self):
        self.put_daily("p" * 601 + "\n\n" + ITEM + "短。\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"ITEM_TOO_LONG"})

    def test_report_line_is_in_the_long_block(self):
        body = "## 分组\n\n" + ITEM + "x" * 601 + "\n"
        path = self.put_daily(body)
        p, v = self.violations()
        total = path.read_text(encoding="utf-8").splitlines()
        h = next(i for i, l in enumerate(total, 1) if l.startswith("###"))
        lines = [ln for _, ln, r in v if r == "ITEM_TOO_LONG"]
        self.assertEqual(len(lines), 1)
        # 块的第一行：标题行之后（最多隔一行）
        self.assertIn(lines[0], (h, h + 1, h + 2))


class IndexAndFilesTests(SiteTestCase):
    def test_daily_index_with_bracket_passes(self):
        write(self.site, "content/daily/_index.md", "---\ntitle: 每日精选\n---\n\n虚构〔说明〕\n")
        p = self.source()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_daily_index_with_self_relevant_fails(self):
        write(self.site, "content/daily/_index.md", "---\ntitle: 每日精选\n---\n\n这里与我相关\n")
        p, v = self.violations()
        self.assertEqual(p.returncode, 1)
        self.assertEqual({(a, r) for a, _, r in v}, {("content/daily/_index.md", "TEXT:self-relevant")})

    def test_nested_index_also_all_scope_only(self):
        write(self.site, "content/daily/digest/_index.md", "---\ntitle: x\n---\n\n〔虚构〕\n")
        self.assertEqual(self.source().returncode, 0)
        write(self.site, "content/daily/digest/_index.md", "---\ntitle: x\n---\n\n今日必读\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"TEXT:must-read"})

    def test_index_not_subject_to_contract(self):
        # _index.md 没有 JSON front matter，不应报 FM_FORMAT 等契约错误
        write(self.site, "content/daily/_index.md", "没有任何 front matter\n")
        p, ids = self.rules_of()
        self.assertEqual((p.returncode, ids), (0, set()), p.stdout)

    def test_file_args_restrict_checking(self):
        bad1 = write(self.site, TARGET, doc(ITEM + "与我相关\n"))
        bad2 = write(self.site, "content/daily/points/2026-11-06.md", doc(ITEM + "今日必读\n", fm(date="2026-11-06")))
        write(self.site, "content/posts/other.md", "抓取异常\n")
        p, v = self.violations(bad1)
        self.assertEqual(p.returncode, 1)
        self.assertEqual({(a, r) for a, _, r in v}, {(TARGET, "TEXT:self-relevant")})
        p, v = self.violations(bad2)
        self.assertEqual({a for a, _, _ in v}, {"content/daily/points/2026-11-06.md"})
        p, v = self.violations(bad1, bad2)
        self.assertEqual({a for a, _, _ in v}, {TARGET, "content/daily/points/2026-11-06.md"})
        # 不给 FILE 则三个都查
        p, v = self.violations()
        self.assertEqual(len({a for a, _, _ in v}), 3)

    def test_file_arg_good_file_passes_despite_other_bad_files(self):
        good = write(self.site, "content/daily/points/2026-11-06.md", doc(ITEM + "摘要。\n", fm(date="2026-11-06")))
        write(self.site, TARGET, doc(ITEM + "与我相关\n"))
        p = self.source(good)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_themes_not_scanned(self):
        write(self.site, "themes/PaperMod/layouts/x.md", "与我相关 今日必读 relevant_to_me\n")
        write(self.site, "themes/Other/a.html", "抓取异常\n")
        p = self.source()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.splitlines()[-1], "共 0 条违规")


class NonDailyContentTests(SiteTestCase):
    def test_all_scope_rules_apply_to_posts_with_line_numbers(self):
        write(self.site, "content/posts/p.md", "第一行\n第二行\n含 与我相关 的第三行\n\n今日必读\n")
        p, v = self.violations()
        self.assertEqual(p.returncode, 1)
        self.assertEqual(sorted((a, l, r) for a, l, r in v),
                         [("content/posts/p.md", 3, "TEXT:self-relevant"),
                          ("content/posts/p.md", 5, "TEXT:must-read")])

    def test_daily_scope_rules_do_not_apply_to_posts(self):
        write(self.site, "content/posts/p.md", "〔虚构〕 - [ ] {{< x >}} ![a](b) 可略过 我持有\n")
        p = self.source()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_each_all_scope_pattern_reported_in_posts(self):
        pats = {"self-relevant": "与我相关", "involves": "〔涉及", "must-read": "今日必读",
                "fetch-error": "抓取异常", "field-relevant": "relevant_to_me", "field-why": "why_relevant"}
        for rid, pat in pats.items():
            with self.subTest(rid=rid):
                write(self.site, "content/posts/q.md", "前缀%s后缀\n" % pat)
                p, ids = self.rules_of()
                self.assertIn("TEXT:" + rid, ids)

    def test_non_md_files_under_content_scanned(self):
        write(self.site, "content/posts/data.txt", "今日必读\n")
        p, ids = self.rules_of()
        self.assertEqual(ids, {"TEXT:must-read"})

    def test_two_hits_on_same_line_same_rule_not_leaked(self):
        write(self.site, "content/posts/p.md", "与我相关 与我相关\n")
        p, v = self.violations()
        self.assertTrue(all(r == "TEXT:self-relevant" for _, _, r in v))
        self.assertNotIn("与我相关", p.stdout)


# ---------------------------------------------------------------- 契约细节（设计 4.1 / 附录 A）
class ContractTests(SiteTestCase):
    def ids_for(self, text, rel=TARGET):
        write(self.site, rel, text)
        p, ids = self.rules_of()
        return p.returncode, ids

    def test_minimal_valid_passes(self):
        self.assertEqual(self.ids_for(doc(ITEM + "摘要。\n")), (0, set()))

    def test_optional_keys_accepted(self):
        f = fm(description="虚构描述", tags=["甲", "乙"], draft=True)
        self.assertEqual(self.ids_for(doc(ITEM + "摘要。\n", f)), (0, set()))

    def test_empty_file_and_no_front_matter(self):
        self.assertEqual(self.ids_for(""), (1, {"FM_FORMAT"}))
        self.assertEqual(self.ids_for("### [a](https://e.com)\n摘要\n"), (1, {"FM_FORMAT"}))

    def test_toml_front_matter(self):
        self.assertEqual(self.ids_for("+++\ntitle = 'x'\n+++\n\n" + ITEM + "摘要\n"), (1, {"FM_FORMAT"}))

    def test_json_non_object(self):
        self.assertEqual(self.ids_for("[1, 2]\n\n" + ITEM + "摘要\n"), (1, {"FM_FORMAT"}))

    def test_bom_is_encoding(self):
        data = b"\xef\xbb\xbf" + doc(ITEM + "摘要。\n").encode("utf-8")
        self.assertEqual(self.ids_for(data), (1, {"ENCODING"}))

    def test_invalid_utf8_in_body(self):
        data = doc(ITEM + "摘要。\n").encode("utf-8") + b"\xff\xfe\n"
        write(self.site, TARGET, data)
        p, ids = self.rules_of()
        self.assertIn("ENCODING", ids)
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_duplicate_key_case_insensitive(self):
        text = '{\n"title": "a",\n"Title": "b",\n"date": "2026-11-18",\n"contract": 1\n}\n\n' + ITEM + "摘要\n"
        self.assertEqual(self.ids_for(text), (1, {"FM_DUPLICATE_KEY"}))

    def test_forbidden_key_variants(self):
        for key in ("relevant_to_me", "Relevant_To_Me", "WHY_RELEVANT"):
            with self.subTest(key=key):
                text = doc(ITEM + "摘要\n", fm(**{key: False}))
                write(self.site, TARGET, text)
                p, ids = self.rules_of()
                self.assertEqual(p.returncode, 1)
                fk = {r for r in ids if r.startswith("FM_FORBIDDEN_KEY:")}
                self.assertEqual(len(fk), 1, ids)
                self.assertEqual(next(iter(fk)).split(":", 1)[1].lower(), key.lower())
                self.assertFalse(any(r.startswith("FM_UNKNOWN_KEY") for r in ids), ids)

    def test_forbidden_key_escaped_in_json_is_still_caught(self):
        text = '{\n"title": "a",\n"date": "2026-11-18",\n"contract": 1,\n"why\\u005frelevant": "v"\n}\n\n' + ITEM + "摘要\n"
        write(self.site, TARGET, text)
        p, ids = self.rules_of()
        self.assertIn("FM_FORBIDDEN_KEY:why_relevant", ids)

    def test_unknown_keys_each(self):
        for key in ("layout", "type", "outputs", "build", "headless", "cascade", "aliases", "url", "slug"):
            with self.subTest(key=key):
                write(self.site, TARGET, doc(ITEM + "摘要\n", fm(**{key: "x"})))
                p, ids = self.rules_of()
                self.assertEqual((p.returncode, ids), (1, {"FM_UNKNOWN_KEY:" + key}))

    def test_hugo_auto_keys_are_not_whitelisted_in_source_files(self):
        # 不钉：只要求不崩溃且退出码 0/1（规格未规定 L1 是否放行 hugo_auto_keys）
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(lastmod="2026-11-18")))
        p = self.source()
        self.assertIn(p.returncode, (0, 1))

    def test_unknown_key_non_ascii_name_not_printed(self):
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(**{"虚构密钥名": "v"})))
        p, ids = self.rules_of()
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("虚构密钥名", p.stdout + p.stderr)
        self.assertEqual(len(ids), 1)
        self.assertTrue(next(iter(ids)).startswith("FM_UNKNOWN_KEY"))

    def test_missing_each_required_key(self):
        for key in ("title", "date", "contract"):
            with self.subTest(key=key):
                write(self.site, TARGET, doc(ITEM + "摘要\n", fm(**{key: ...})))
                p, ids = self.rules_of()
                self.assertIn("FM_MISSING:" + key, ids)

    def test_wrong_types(self):
        for key, val in (("tags", "单个字符串"), ("tags", [1, 2]), ("description", 5), ("draft", "yes")):
            with self.subTest(key=key, val=val):
                write(self.site, TARGET, doc(ITEM + "摘要\n", fm(**{key: val})))
                p, ids = self.rules_of()
                self.assertEqual((p.returncode, ids), (1, {"FM_TYPE:" + key}))

    def test_contract_versions(self):
        for v in (2, 0):
            with self.subTest(v=v):
                write(self.site, TARGET, doc(ITEM + "摘要\n", fm(contract=v)))
                p, ids = self.rules_of()
                self.assertEqual(ids, {"CONTRACT_VERSION"})

    def test_path_pattern_variants(self):
        bad = [
            "content/daily/digest/2026-02-30.md",
            "content/daily/digest/2026-13-01.md",
            "content/daily/digest/20261118.md",
            "content/daily/other/2026-11-18.md",
            "content/daily/digest/sub/2026-11-18.md",
            "content/daily/2026-11-18.md",
            "content/daily/digest/2026-11-18.txt",
            "content/daily/digest/2026-11-18-2.md",
        ]
        for rel in bad:
            with self.subTest(rel=rel):
                p = self.site / rel
                if p.exists():
                    p.unlink()
                write(self.site, rel, doc(ITEM + "摘要\n"))
                p_, ids = self.rules_of()
                self.assertEqual(p_.returncode, 1)
                self.assertIn("PATH_PATTERN", ids)
                shutil.rmtree(self.site / "content" / "daily")

    def test_path_good_streams_and_leap_day(self):
        for rel, date in (("content/daily/points/2026-11-06.md", "2026-11-06"),
                          ("content/daily/digest/2028-02-29.md", "2028-02-29")):
            with self.subTest(rel=rel):
                write(self.site, rel, doc(ITEM + "摘要\n", fm(date=date)))
                p, ids = self.rules_of()
                self.assertEqual((p.returncode, ids), (0, set()), p.stdout)

    def test_date_mismatch(self):
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(date="2026-11-17")))
        p, ids = self.rules_of()
        self.assertEqual(ids, {"DATE_MISMATCH"})

    def test_body_empty_variants(self):
        for body in ("", "\n\n   \n", "只有一段前言文字，没有任何条目。\n", "## 只有分组\n"):
            with self.subTest(body=body):
                write(self.site, TARGET, fm() + "\n\n" + body)
                p, ids = self.rules_of()
                self.assertEqual((p.returncode, ids), (1, {"BODY_EMPTY"}), p.stdout)

    def test_item_link_forms(self):
        good = ["### [标题](https://example.com/a)", "### [标题](http://example.com/a)"]
        bad = ["### 没有链接", "### [标题](ftp://example.com/a)", "### [标题]()", "### [标题](https://e.com/a) 尾巴",
               "### 前缀 [标题](https://e.com/a)"]
        for h in good:
            with self.subTest(h=h):
                self.assertEqual(self.ids_for(doc(h + "\n摘要\n")), (0, set()))
        for h in bad:
            with self.subTest(h=h):
                self.assertEqual(self.ids_for(doc(h + "\n摘要\n")), (1, {"ITEM_NO_LINK"}))

    def test_heading_levels(self):
        for line in ("# 一级", "#### 四级", "##### 五", "###### 六", "#", "=====", "-----", "  ---  ", " ==="):
            with self.subTest(line=line):
                self.assertEqual(self.ids_for(doc(ITEM + "摘要\n" + line + "\n")), (1, {"HEADING_LEVEL"}))

    def test_non_headings_pass(self):
        body = ITEM + "摘要\n#AI 话题\n#标签\n"
        self.assertEqual(self.ids_for(doc(body)), (0, set()))

    def test_group_heading_needs_no_link(self):
        self.assertEqual(self.ids_for(doc("## 分组\n\n" + ITEM + "摘要\n")), (0, set()))

    def test_code_fences(self):
        for line in ("```", "```python", "~~~", "~~~text"):
            with self.subTest(line=line):
                self.assertEqual(self.ids_for(doc(ITEM + line + "\n代码\n")), (1, {"BODY_CODE_FENCE"}))

    def test_text_rule_lines_and_ids_in_daily(self):
        pats = {"bracket-open": "〔", "bracket-close": "〕", "todo-dash": "- [ ]", "done-dash": "- [x]",
                "done-dash-upper": "- [X]", "todo-star": "* [ ]", "shortcode": "{{<", "shortcode-md": "{{%",
                "image": "![", "skip-hint": "可略过", "reader-focus": "读者关注", "i-hold": "我持有", "my-card": "我的卡"}
        for rid, pat in pats.items():
            with self.subTest(rid=rid):
                text = doc(ITEM + "摘要\n甲 %s 乙\n" % pat)
                write(self.site, TARGET, text)
                p, v = self.violations()
                lineno = text.splitlines().index("甲 %s 乙" % pat) + 1
                self.assertIn((TARGET, lineno, "TEXT:" + rid), v)

    def test_text_rule_in_front_matter_value(self):
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(description="虚构：今日必读")))
        p, ids = self.rules_of()
        self.assertIn("TEXT:must-read", ids)
        self.assertNotIn("今日必读", p.stdout + p.stderr)

    def test_text_rule_in_json_escaped_value(self):
        # R2 ①：解码后的值再匹配；与规格「front matter 的值里命中禁用文本」一致
        text = '{\n"title": "a",\n"date": "2026-11-18",\n"contract": 1,\n"description": "\\u4e0e我相关"\n}\n\n' + ITEM + "摘要\n"
        write(self.site, TARGET, text)
        p, ids = self.rules_of()
        self.assertIn("TEXT:self-relevant", ids)

    def test_fm_format_stops_body_checks(self):
        # T07 R4：front matter 无法解析时不再做正文检查
        text = "---\ntitle: x\n---\n\n" + ITEM + "摘要\n---\n"
        self.assertEqual(self.ids_for(text), (1, {"FM_FORMAT"}))

    def test_forbidden_key_not_double_reported_as_unknown(self):
        # T07 R3
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(why_relevant="虚构")))
        p, ids = self.rules_of()
        self.assertFalse([r for r in ids if r.startswith("FM_UNKNOWN_KEY")])

    def test_invalid_contract_has_no_spurious_key_errors(self):
        # R2 ③：contract 无效时只报 CONTRACT_VERSION，不应对必填/可选键误报
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(contract=9, description="d", tags=["t"])))
        p, ids = self.rules_of()
        self.assertEqual(ids, {"CONTRACT_VERSION"})

    def test_non_ascii_safe_key_prints_name_for_safe_ascii(self):
        write(self.site, TARGET, doc(ITEM + "摘要\n", fm(weird_key="v")))
        p, ids = self.rules_of()
        self.assertEqual(ids, {"FM_UNKNOWN_KEY:weird_key"})


# ---------------------------------------------------------------- 验收 5
class OutputScanTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.pub = Path(self._td.name) / "public"
        self.pub.mkdir()

    def out(self, *extra):
        return run_cli("output", "--dir", self.pub, *extra)

    def test_clean_dir_exit_0(self):
        write(self.pub, "index.html", "<html><body>干净的页面</body></html>\n")
        write(self.pub, "index.xml", "<rss/>\n")
        p = self.out()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(parse(p.stdout), [])
        self.assertEqual(p.stdout.splitlines()[-1], "共 0 条违规")

    def test_empty_dir_exit_0(self):
        p = self.out()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_each_scanned_extension(self):
        for ext in (".html", ".xml", ".txt", ".json"):
            with self.subTest(ext=ext):
                d = self.pub / ("d" + ext.strip("."))
                write(d, "sub/page" + ext, "第一行\n含有今日必读的第二行\n")
                p = self.out()
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                viol = parse(p.stdout)
                self.assertIn(("d%s/sub/page%s" % (ext.strip("."), ext), 2, "TEXT:must-read"), viol)
                shutil.rmtree(d)

    def test_each_all_scope_pattern(self):
        pats = {"self-relevant": "与我相关", "involves": "〔涉及", "must-read": "今日必读",
                "fetch-error": "抓取异常", "field-relevant": "relevant_to_me", "field-why": "why_relevant"}
        for rid, pat in pats.items():
            with self.subTest(rid=rid):
                write(self.pub, "a.html", "x%sy\n" % pat)
                p = self.out()
                self.assertEqual(p.returncode, 1)
                self.assertIn("TEXT:" + rid, {r for _, _, r in parse(p.stdout)})

    def test_daily_scope_pattern_not_applied_to_output(self):
        write(self.pub, "a.html", "〔虚构〕 - [ ] {{< x >}} ![a](b) 可略过 我的卡\n")
        p = self.out()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_pagefind_dir_skipped(self):
        write(self.pub, "pagefind/fragment/zh.json", '{"content": "与我相关 今日必读"}\n')
        write(self.pub, "pagefind/x.html", "与我相关\n")
        write(self.pub, "index.html", "干净\n")
        p = self.out()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_pagefind_skip_is_only_for_pagefind(self):
        write(self.pub, "pagefind/x.json", "与我相关\n")
        write(self.pub, "notpagefind/x.json", "与我相关\n")
        p = self.out()
        self.assertEqual(p.returncode, 1)
        paths = {a for a, _, _ in parse(p.stdout)}
        self.assertEqual(paths, {"notpagefind/x.json"})

    def test_text_vs_binary_decided_by_content_not_extension(self):
        # 终审 F-2：非二进制即扫（前 8 KB 含 NUL 才算二进制），与扩展名无关。
        write(self.pub, "a.css", "与我相关\n")
        write(self.pub, "a.js", "今日必读\n")
        write(self.pub, "a.bin", b"\x00\x01" + "与我相关".encode("utf-8"))
        p = self.out()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual({a for a, _, _ in parse(p.stdout)}, {"a.css", "a.js"})

    def test_no_original_text_leaked(self):
        line = "这是一行包含抓取异常并带虚构尾巴QQQ的文字"
        write(self.pub, "a.html", line + "\n")
        p = self.out()
        self.assertEqual(p.returncode, 1)
        combined = p.stdout + p.stderr
        self.assertNotIn(line, combined)
        self.assertNotIn("虚构尾巴QQQ", combined)
        self.assertNotIn("抓取异常", combined)
        parse(p.stdout)

    def test_multiple_files_sorted_and_counted(self):
        write(self.pub, "z.html", "与我相关\n")
        write(self.pub, "a.xml", "今日必读\n与我相关\n")
        p = self.out()
        viol = parse(p.stdout)
        self.assertEqual(len(viol), 3)
        keys = [(a, l) for a, l, _ in viol]
        self.assertEqual(keys, sorted(keys))

    def test_optional_root_accepted_r2_4(self):
        # R2 ④：附加选项，不与规格冲突；结果须与不带 --root 一致
        write(self.pub, "a.html", "与我相关\n")
        a = self.out()
        b = self.out("--root", ROOT)
        self.assertEqual((b.returncode, b.stdout), (a.returncode, a.stdout))

    def test_output_mode_unaffected_by_source_content(self):
        # output 只扫产物，不读 content/
        write(self.pub, "a.html", "干净\n")
        self.assertEqual(self.out().returncode, 0)


if __name__ == "__main__":
    unittest.main()
