"""L1: scripts/check_site.py source mode, rule loading, exit codes, no-leak output.

Failure messages never include fixture content: only case names, rule ids, line numbers.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import support

SCRIPT = support.ROOT / "scripts" / "check_site.py"
RULES_FILE = support.ROOT / "data" / "publish_rules.toml"
FIX = support.ROOT / "tests" / "fixtures" / "daily"

LINE_RE = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<line>[1-9][0-9]*): "
                     r"(?P<rule>[A-Z_]+(?::[A-Za-z0-9_?-]+)?)$")
SUMMARY_RE = re.compile(r"^共 (?P<n>[0-9]+) 条违规$")

# Rulings T07: these fixtures necessarily hit a second rule as well.
EXTRA_RULES = {
    "FM_FORBIDDEN_KEY__relevant_to_me": {"TEXT:field-relevant"},
    "FM_FORBIDDEN_KEY__why_relevant": {"TEXT:field-why"},
    "TEXT__involves": {"TEXT:bracket-open"},
}


# ---------------------------------------------------------------- helpers
# (test_output_scan imports these functions; keep them free of TestCase classes)

def load_checker():
    """Import scripts/check_site.py as a module without writing __pycache__."""
    spec = importlib.util.spec_from_file_location("check_site", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


def run_cli(*args, cwd=None):
    """Run the checker in a stdlib-only interpreter (-I -S: no site-packages)."""
    return subprocess.run([sys.executable, "-I", "-S", str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, cwd=cwd)


def parse_report(testcase, stdout):
    """Assert the report format; return the violations as [(path, line, rule)]."""
    lines = stdout.splitlines()
    testcase.assertTrue(lines, "没有输出")
    summary = SUMMARY_RE.match(lines[-1])
    testcase.assertIsNotNone(summary, "最后一行不是「共 N 条违规」")
    out = []
    for ln in lines[:-1]:
        m = LINE_RE.match(ln)
        testcase.assertIsNotNone(m, "违规行不是「相对路径:行号: 规则ID」格式")
        out.append((m.group("path"), int(m.group("line")), m.group("rule")))
    testcase.assertEqual(int(summary.group("n")), len(out))
    testcase.assertEqual(out, sorted(out), "违规行没有排序")
    return out


def expected_rules(case):
    """Rule ids a fixture directory name stands for (`__` -> `:`)."""
    if case.startswith("HEADING_LEVEL"):
        base = "HEADING_LEVEL"
    else:
        base = case.replace("__", ":")
    return {base} | EXTRA_RULES.get(case, set())


def overlay(site, src):
    """Copy the content/ subtree of a fixture case onto a site copy; return rel paths."""
    added = []
    for f in sorted(p for p in (src / "content").rglob("*") if p.is_file()):
        rel = f.relative_to(src)
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, site / rel)
        added.append(rel.as_posix())
    return added


def call_main_with_unreadable(cs, unreadable, argv):
    """Run cs.main(argv) in-process while os.scandir fails on one directory."""
    real = os.scandir

    def scandir(path="."):
        if os.path.realpath(os.fspath(path)) == os.path.realpath(unreadable):
            raise PermissionError(13, "Permission denied")
        return real(path)

    out, err = io.StringIO(), io.StringIO()
    with mock.patch("os.scandir", side_effect=scandir) as spy, \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cs.main(argv)
    assert spy.called, "os.scandir was never called"
    return rc, out.getvalue(), err.getvalue()


def fresh_site(tmp):
    return support.copy_site(Path(tmp) / "site")


def write(root, rel, data):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    p.write_bytes(data)
    return p


def mini_root(tmp, rules_text=None):
    """A minimal site root: data/publish_rules.toml plus an empty content/."""
    root = Path(tmp) / "root"
    write(root, "data/publish_rules.toml",
          rules_text if rules_text is not None else RULES_FILE.read_text(encoding="utf-8"))
    (root / "content").mkdir(parents=True, exist_ok=True)
    return root


FM_LINES = ['{', '  "title": "虚构标题",', '  "date": "2026-11-18",', '  "contract": 1', '}']
ITEM = "### [虚构条目](https://example.com/fictional/a)"


def daily_doc(fm=None, body=None):
    """A contract-v1 daily article (5 front-matter lines unless fm is given)."""
    head = json.dumps(fm, ensure_ascii=False, indent=2) if fm is not None else "\n".join(FM_LINES)
    if body is None:
        body = "\n" + ITEM + "\n\n虚构摘要。\n"
    return head + "\n" + body


DAILY_REL = "content/daily/digest/2026-11-18.md"


# ---------------------------------------------------------------- fixture matrix (V5.1, V5.2)

class FixtureMatrixTest(unittest.TestCase):
    def test_every_invalid_case_reports_its_rule_and_only_its_file(self):
        cases = sorted(p.name for p in (FIX / "invalid").iterdir() if p.is_dir())
        self.assertEqual(len(cases), 37)
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                site = fresh_site(tmp)
                added = overlay(site, FIX / "invalid" / case)
                self.assertEqual(len(added), 1)
                r = run_cli("source", "--root", site, cwd=tmp)
                self.assertEqual(r.returncode, 1, "退出码不是 1")
                self.assertEqual(r.stderr, "")
                report = parse_report(self, r.stdout)
                self.assertEqual({p for p, _, _ in report}, set(added))
                self.assertEqual({rule for _, _, rule in report}, expected_rules(case))

    def test_no_fixture_content_or_private_value_in_output(self):
        for case_dir in sorted(p for p in (FIX / "invalid").iterdir() if p.is_dir()):
            with self.subTest(case=case_dir.name), tempfile.TemporaryDirectory() as tmp:
                site = fresh_site(tmp)
                (rel,) = overlay(site, case_dir)
                r = run_cli("source", "--root", site, cwd=tmp)
                out = r.stdout + r.stderr
                text = (site / rel).read_bytes().decode("utf-8", errors="replace")
                for i, line in enumerate(text.split("\n"), 1):
                    s = line.strip()
                    if len(s) >= 4:
                        self.assertNotIn(s, out, "第 %d 行原文出现在输出里" % i)
                for value in re.findall(r'"(?:relevant_to_me|why_relevant)"\s*:\s*"([^"]+)"', text):
                    self.assertNotIn(value, out, "私人字段的虚构值出现在输出里")
                # the line that hit a text rule, minus the pattern itself
                for _, ln, rule in parse_report(self, r.stdout):
                    if rule.startswith("TEXT:"):
                        self.assertNotIn(text.split("\n")[ln - 1].strip(), out)

    def test_all_valid_cases_together_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = fresh_site(tmp)
            added = overlay(site, FIX / "valid")
            self.assertEqual(len(added), 4)
            r = run_cli("source", "--root", site, cwd=tmp)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "共 0 条违规\n", ""))

    def test_real_repository_content_passes(self):
        r = run_cli("source", "--root", support.ROOT)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "共 0 条违规\n", ""))

    def test_default_root_is_the_scripts_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run_cli("source", cwd=tmp)
        self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))


# ---------------------------------------------------------------- exit code 2 (V5.3)

class RulesErrorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = load_checker()
        cls.base = RULES_FILE.read_text(encoding="utf-8")

    def mutated(self, old, new):
        self.assertIn(old, self.base)
        return self.base.replace(old, new, 1)

    BAD = {
        "quote_in_pattern": ('pattern = "与我相关"', 'pattern = "与我\\"相关"'),
        "backslash_in_pattern": ('pattern = "与我相关"', "pattern = '与我\\相关'"),
        "control_char_in_pattern": ('pattern = "与我相关"', 'pattern = "与我\\u0001相关"'),
        "c1_control_in_pattern": ('pattern = "与我相关"', 'pattern = "与我\\u0085相关"'),
        "empty_pattern": ('pattern = "与我相关"', 'pattern = ""'),
        "bad_scope": ('\nscope = "all"\n', '\nscope = "everything"\n'),
        "cascade_build": ("site_cascade_keys = []", 'site_cascade_keys = ["build"]'),
        "cascade_outputs_upper": ("site_cascade_keys = []", 'site_cascade_keys = ["Outputs"]'),
        "cascade_forbidden": ("site_cascade_keys = []", 'site_cascade_keys = ["why_relevant"]'),
        "contract_without_table": ("accepted_contracts = [1]", "accepted_contracts = [1, 2]"),
        "rules_version_2": ("rules_version = 1", "rules_version = 2"),
        "not_toml": ("rules_version = 1", "rules_version = = 1"),
        "no_daily_table": ("[daily]\n", "[dailyx]\n"),
        "item_max_chars_string": ("item_max_chars = 600", 'item_max_chars = "600"'),
    }

    def test_load_rules_accepts_the_real_file(self):
        rules = self.cs.load_rules(RULES_FILE)
        self.assertEqual(rules["daily"]["item_max_chars"], 600)

    def test_load_rules_rejects(self):
        for name, (old, new) in self.BAD.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                p = write(tmp, "rules.toml", self.mutated(old, new))
                with self.assertRaises(self.cs.RulesError):
                    self.cs.load_rules(p)

    def test_load_rules_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(self.cs.RulesError):
                self.cs.load_rules(Path(tmp) / "nope.toml")

    def test_cli_exits_2_on_bad_rules(self):
        cases = ["quote_in_pattern", "cascade_build", "contract_without_table", "not_toml"]
        for name in cases:
            old, new = self.BAD[name]
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                site = fresh_site(tmp)
                (site / "data" / "publish_rules.toml").write_text(self.mutated(old, new),
                                                                  encoding="utf-8")
                for mode in (["source", "--root", site], ["output", "--root", site, "--dir", tmp]):
                    r = run_cli(*mode, cwd=tmp)
                    self.assertEqual(r.returncode, 2)
                    self.assertEqual(r.stdout, "")
                    self.assertNotIn("相关", r.stderr)

    def test_cli_exits_2_when_rules_file_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = fresh_site(tmp)
            (site / "data" / "publish_rules.toml").unlink()
            r = run_cli("source", "--root", site, cwd=tmp)
            self.assertEqual((r.returncode, r.stdout), (2, ""))
            self.assertTrue(r.stderr.strip())


class MainErrorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = load_checker()

    def call_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.cs.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_unexpected_exception_prints_only_type_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = fresh_site(tmp)
            overlay(site, FIX / "valid")
            boom = mock.Mock(side_effect=KeyError("虚构私密值"))
            with mock.patch.object(self.cs, "check_daily", boom):
                rc, out, err = self.call_main(["source", "--root", str(site)])
        self.assertTrue(boom.called)
        self.assertEqual(rc, 2)
        self.assertNotIn("虚构私密值", out + err)
        self.assertNotIn("Traceback", out + err)
        self.assertEqual(err, "内部错误: KeyError\n")
        self.assertEqual(out, "")

    def test_python_too_old_exits_2(self):
        with mock.patch.object(self.cs, "MIN_PYTHON", (99, 0)):
            rc, out, err = self.call_main(["source"])
        self.assertEqual((rc, out), (2, ""))
        self.assertTrue(err.strip())

    def test_argument_errors_exit_2(self):
        for argv in ([], ["bogus"], ["output"], ["source", "--nope"]):
            with self.subTest(argv=argv):
                rc, out, _ = self.call_main(argv)
                self.assertEqual((rc, out), (2, ""))

    def test_missing_file_argument_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            write(root, "content/ok.md", "x\n")
            bad = str(root / "content" / "nope.md")
            rc, out, err = self.call_main(["source", "--root", str(root),
                                           str(root / "content" / "ok.md"), bad])
        self.assertEqual((rc, out), (2, ""))
        # With several files the caller must learn which argument is wrong.
        self.assertIn(bad, err)
        self.assertNotIn("ok.md", err)

    def test_file_outside_root_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            other = write(tmp, "elsewhere/x.md", "x\n")
            rc, out, err = self.call_main(["source", "--root", str(root), str(other)])
        self.assertEqual((rc, out), (2, ""))
        self.assertIn(str(other), err)

    def test_missing_content_directory_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            (root / "content").rmdir()
            r = run_cli("source", "--root", root, cwd=tmp)
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertTrue(r.stderr.strip())

    def test_unreadable_content_subdirectory_exits_2(self):
        # chmod 000 has no effect for root (CI), so make scandir fail instead.
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            write(root, "content/posts/hidden/x.md", "与我相关\n")
            rc, out, err = call_main_with_unreadable(self.cs, root / "content" / "posts",
                                                     ["source", "--root", str(root)])
        self.assertEqual((rc, out, err), (2, "", "内部错误: PermissionError\n"))


# ---------------------------------------------------------------- source checks (V5.4 and appendix A)

class SourceCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cs = load_checker()
        cls.rules = cls.cs.load_rules(RULES_FILE)

    def check(self, files):
        """Write files into a mini root and return the sorted violations."""
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            for rel, data in files.items():
                write(root, rel, data)
            return self.cs.check_source(root, self.rules, None)

    def rules_of(self, files):
        return {v.rule for v in self.check(files)}

    def test_valid_daily_doc_passes(self):
        self.assertEqual(self.check({DAILY_REL: daily_doc()}), [])

    def test_violation_is_a_named_tuple(self):
        (v,) = self.check({DAILY_REL: daily_doc(body="\n" + ITEM + "\n\n与我相关\n")})
        self.assertEqual(v, self.cs.Violation(DAILY_REL, 9, "TEXT:self-relevant"))
        self.assertEqual((v.path, v.line, v.rule), (DAILY_REL, 9, "TEXT:self-relevant"))

    def test_block_of_600_code_points_passes_and_601_fails(self):
        for n, want in ((600, []), (601, [self.cs.Violation(DAILY_REL, 8, "ITEM_TOO_LONG")])):
            with self.subTest(n=n):
                body = "\n" + ITEM + "\n\n" + "字" * n + "\n\n"
                self.assertEqual(self.check({DAILY_REL: daily_doc(body=body)}), want)

    def test_block_length_counts_newlines_and_markup(self):
        # 300 + "\n" + "**" + 296 + "**" = 601 code points after strip()
        body = "\n" + ITEM + "\n  " + "字" * 300 + "\n**" + "字" * 296 + "**  \n"
        self.assertEqual(self.rules_of({DAILY_REL: daily_doc(body=body)}), {"ITEM_TOO_LONG"})

    def test_preface_block_is_measured(self):
        body = "字" * 601 + "\n" + ITEM + "\n\n虚构摘要。\n"
        self.assertEqual(self.check({DAILY_REL: daily_doc(body=body)}),
                         [self.cs.Violation(DAILY_REL, 6, "ITEM_TOO_LONG")])

    def test_hash_without_space_does_not_split_a_block(self):
        body = "\n" + ITEM + "\n\n" + "字" * 300 + "\n#AI " + "字" * 296 + "\n"
        self.assertEqual(self.rules_of({DAILY_REL: daily_doc(body=body)}), {"ITEM_TOO_LONG"})
        split = "\n" + ITEM + "\n\n" + "字" * 300 + "\n## AI " + "字" * 296 + "\n"
        self.assertEqual(self.rules_of({DAILY_REL: daily_doc(body=split)}), set())

    def test_heading_levels(self):
        for line, want in (("# 一级", {"HEADING_LEVEL"}), ("#### 四级", {"HEADING_LEVEL"}),
                           ("###### 六级", {"HEADING_LEVEL"}), ("   ##### 缩进", {"HEADING_LEVEL"}),
                           ("===", {"HEADING_LEVEL"}), ("  ---  ", {"HEADING_LEVEL"}),
                           ("## 分组", set()), ("#话题", set()), ("####### 七个", set()),
                           ("### 没有链接", {"ITEM_NO_LINK"}),
                           ("### [文字](ftp://example.com/x)", {"ITEM_NO_LINK"}),
                           ("### [文字](https://example.com/x) 尾巴", {"ITEM_NO_LINK"}),
                           ("```", {"BODY_CODE_FENCE"}), ("~~~python", {"BODY_CODE_FENCE"})):
            with self.subTest(line=line):
                body = "\n" + ITEM + "\n\n虚构摘要。\n\n" + line + "\n"
                self.assertEqual(self.rules_of({DAILY_REL: daily_doc(body=body)}), want)

    def test_body_without_item_heading_is_empty(self):
        for body in ("", "\n", "\n## 只有分组\n\n一段文字。\n"):
            with self.subTest(body=len(body)):
                self.assertEqual(self.check({DAILY_REL: daily_doc(body=body)}),
                                 [self.cs.Violation(DAILY_REL, 6, "BODY_EMPTY")])

    def test_encoding(self):
        good = daily_doc().encode("utf-8")
        self.assertEqual(self.rules_of({DAILY_REL: b"\xef\xbb\xbf" + good}), {"ENCODING"})
        self.assertEqual(self.check({DAILY_REL: good + b"\xff\xfe\n"}),
                         [self.cs.Violation(DAILY_REL, 10, "ENCODING")])

    def test_front_matter_format(self):
        for data in ("", "正文而已\n", '+++\ntitle = "x"\n+++\n' + ITEM + "\n",
                     ' {"title": "x"}\n', '["title"]\n', '{"title": "x",\n'):
            with self.subTest(n=len(data)):
                self.assertEqual(self.rules_of({DAILY_REL: data}), {"FM_FORMAT"})

    def test_duplicate_keys_differing_only_in_case(self):
        dup = daily_doc().replace('"title": "虚构标题",', '"title": "虚构标题",\n  "TITLE": "另一个",')
        self.assertEqual(self.rules_of({DAILY_REL: dup}), {"FM_DUPLICATE_KEY"})

    def test_forbidden_key_case_and_false_value(self):
        fm = {"title": "虚构标题", "date": "2026-11-18", "contract": 1, "Relevant_To_Me": False}
        self.assertEqual(self.rules_of({DAILY_REL: daily_doc(fm=fm)}),
                         {"FM_FORBIDDEN_KEY:relevant_to_me"})

    def test_unknown_keys(self):
        for key in ("layout", "type", "outputs", "build", "headless", "cascade", "aliases",
                    "Slug"):
            with self.subTest(key=key):
                fm = {"title": "虚构标题", "date": "2026-11-18", "contract": 1, key: "x"}
                self.assertEqual(self.rules_of({DAILY_REL: daily_doc(fm=fm)}),
                                 {"FM_UNKNOWN_KEY:" + key.lower()})

    def test_unknown_key_name_with_non_ascii_is_not_printed(self):
        fm = {"title": "虚构标题", "date": "2026-11-18", "contract": 1, "虚构私密键": "x"}
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            write(root, DAILY_REL, daily_doc(fm=fm))
            r = run_cli("source", "--root", root, cwd=tmp)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("虚构私密键", r.stdout + r.stderr)
        self.assertEqual({x[2] for x in parse_report(self, r.stdout)}, {"FM_UNKNOWN_KEY:?"})

    def test_optional_keys_accepted_in_any_case(self):
        fm = {"Title": "虚构标题", "date": "2026-11-18", "contract": 1, "description": "虚构",
              "tags": ["示例"], "draft": True}
        self.assertEqual(self.check({DAILY_REL: daily_doc(fm=fm)}), [])

    def test_missing_and_type(self):
        base = {"title": "虚构标题", "date": "2026-11-18", "contract": 1}
        cases = [
            ({"date": "2026-11-18", "contract": 1}, {"FM_MISSING:title"}),
            ({"title": "虚构标题", "contract": 1}, {"FM_MISSING:date"}),
            ({"title": "虚构标题", "date": "2026-11-18"}, {"FM_MISSING:contract"}),
            (dict(base, title=""), {"FM_TYPE:title"}),
            (dict(base, title=3), {"FM_TYPE:title"}),
            (dict(base, date="2026/11/18"), {"FM_TYPE:date"}),
            (dict(base, date="2026-02-30"), {"FM_TYPE:date"}),
            (dict(base, contract="1"), {"FM_TYPE:contract"}),
            (dict(base, contract=True), {"FM_TYPE:contract"}),
            (dict(base, contract=2), {"CONTRACT_VERSION"}),
            (dict(base, tags="示例"), {"FM_TYPE:tags"}),
            (dict(base, tags=["示例", 1]), {"FM_TYPE:tags"}),
            (dict(base, description=["x"]), {"FM_TYPE:description"}),
            (dict(base, draft="false"), {"FM_TYPE:draft"}),
            (dict(base, date="2026-11-17"), {"DATE_MISMATCH"}),
        ]
        for fm, want in cases:
            with self.subTest(want=sorted(want)):
                self.assertEqual(self.rules_of({DAILY_REL: daily_doc(fm=fm)}), want)

    def test_path_pattern(self):
        doc = daily_doc()
        for rel in ("content/daily/other/2026-11-18.md", "content/daily/2026-11-18.md",
                    "content/daily/digest/x/2026-11-18.md", "content/daily/digest/2026-11-18-2.md",
                    "content/daily/digest/2026-11-8.md", "content/daily/digest/2026-11-18.markdown"):
            with self.subTest(rel=rel):
                self.assertEqual(self.check({rel: doc}), [self.cs.Violation(rel, 1, "PATH_PATTERN")])
        fm = {"title": "虚构标题", "date": "2026-02-30", "contract": 1}
        bad_day = "content/daily/points/2026-02-30.md"
        self.assertIn(self.cs.Violation(bad_day, 1, "PATH_PATTERN"),
                      self.check({bad_day: daily_doc(fm=fm)}))
        self.assertEqual(self.check({"content/daily/digest/pic.png": b"\x89PNG\r\n\x1a\n"}),
                         [self.cs.Violation("content/daily/digest/pic.png", 1, "PATH_PATTERN")])

    def test_points_stream_accepted(self):
        self.assertEqual(self.check({"content/daily/points/2026-11-18.md": daily_doc()}), [])

    def test_text_rules_in_front_matter_values(self):
        fm = {"title": "虚构标题〔x", "date": "2026-11-18", "contract": 1}
        self.assertEqual(self.check({DAILY_REL: daily_doc(fm=fm)}),
                         [self.cs.Violation(DAILY_REL, 2, "TEXT:bracket-open")])

    def test_json_escaped_text_in_front_matter_is_caught(self):
        doc = daily_doc().replace('"虚构标题"', '"\\u4e0e\\u6211\\u76f8\\u5173"')
        self.assertEqual(self.rules_of({DAILY_REL: doc}), {"TEXT:self-relevant"})

    def test_daily_index_only_gets_all_scope_rules(self):
        index = "content/daily/_index.md"
        sub = "content/daily/digest/_index.md"
        ok = '---\ntitle: "每日精选"\n---\n〔示例〕 - [ ] {{< x >}}\n'
        self.assertEqual(self.check({index: ok, sub: ok}), [])
        self.assertEqual(self.check({index: "---\ntitle: x\n---\n\n与我相关\n"}),
                         [self.cs.Violation(index, 5, "TEXT:self-relevant")])

    def test_only_the_site_owned_daily_indexes_are_exempt(self):
        # Exactly content/daily/_index.md and content/daily/<stream>/_index.md belong to the
        # site.  Any other _index.md under content/daily/ (a branch bundle, an unknown stream)
        # is published under /daily/ and must not dodge the daily rules: PATH_PATTERN plus
        # the daily-scope text rules, like any misplaced daily file.
        ok = '---\ntitle: "每日精选"\n---\n〔示例〕可略过\n'
        site_owned = ["content/daily/_index.md"] + [
            "content/daily/%s/_index.md" % s for s in self.rules["daily"]["streams"]]
        self.assertEqual(self.check({rel: ok for rel in site_owned}), [])
        for rel in ("content/daily/digest/2026-11-18/_index.md",
                    "content/daily/other/_index.md",
                    "content/daily/digest/sub/_index.md"):
            with self.subTest(rel=rel):
                got = self.rules_of({rel: ok})
                self.assertIn("PATH_PATTERN", got)
                self.assertIn("TEXT:bracket-open", got)
                self.assertIn("TEXT:skip-hint", got)

    def test_other_content_gets_all_scope_rules(self):
        post = "content/posts/x.md"
        self.assertEqual(self.check({post: "〔示例〕可略过 ![](a.png)\n"}), [])
        self.assertEqual(self.check({post: "一\n二 今日必读 与我相关\n"}),
                         [self.cs.Violation(post, 2, "TEXT:must-read"),
                          self.cs.Violation(post, 2, "TEXT:self-relevant")])
        self.assertEqual(self.check({"content/posts/b.bin": b"\x00\xff" + "抓取异常".encode()}),
                         [self.cs.Violation("content/posts/b.bin", 1, "TEXT:fetch-error")])

    def test_files_outside_content_are_not_scanned(self):
        self.assertEqual(self.check({"themes/PaperMod/x.html": "与我相关\n",
                                     "layouts/x.html": "与我相关\n"}), [])

    def test_check_text_scopes(self):
        self.assertEqual(self.cs.check_text("a.md", "〔\n与我相关〔\n", self.rules, {"all"}),
                         [self.cs.Violation("a.md", 2, "TEXT:self-relevant")])
        self.assertEqual(
            sorted(self.cs.check_text("a.md", "〔\n", self.rules, {"all", "daily"})),
            [self.cs.Violation("a.md", 1, "TEXT:bracket-open")])

    def test_parse_daily_returns_front_matter_body_and_first_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = write(tmp, "x.md", daily_doc())
            fm, body, first = self.cs.parse_daily(p)
            self.assertEqual(fm["contract"], 1)
            self.assertEqual(first, 6)
            self.assertEqual(body.split("\n")[1], ITEM)
            write(tmp, "bad.md", "---\n")
            with self.assertRaises(self.cs.ContractError) as ctx:
                self.cs.parse_daily(Path(tmp) / "bad.md")
            self.assertEqual(ctx.exception.rule_id, "FM_FORMAT")

    def test_file_arguments_limit_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = mini_root(tmp)
            good = write(root, "content/daily/points/2026-11-18.md", daily_doc())
            write(root, DAILY_REL, daily_doc(body="\n" + ITEM + "\n今日必读\n"))
            r = run_cli("source", "--root", root, good, cwd=tmp)
            self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))
            r = run_cli("source", "--root", root, DAILY_REL, cwd=root)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(parse_report(self, r.stdout), [(DAILY_REL, 8, "TEXT:must-read")])
            r = run_cli("source", "--root", root, cwd=tmp)
            self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
