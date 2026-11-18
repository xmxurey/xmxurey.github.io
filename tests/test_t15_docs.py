"""T15 independent tests: README, CLAUDE.md, docs/daily-contract.md versus the repo."""
import json
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests import support

ROOT = support.ROOT
README = (ROOT / "README.md").read_text(encoding="utf-8")
CLAUDE = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
CONTRACT = (ROOT / "docs" / "daily-contract.md").read_text(encoding="utf-8")
RULES = tomllib.loads((ROOT / "data" / "publish_rules.toml").read_text(encoding="utf-8"))

# design appendix A.5 item 2 (non-TEXT part)
A5_IDS = {"ENCODING", "FM_FORMAT", "FM_DUPLICATE_KEY", "FM_FORBIDDEN_KEY:<key>",
          "FM_UNKNOWN_KEY:<key>", "FM_MISSING:<key>", "FM_TYPE:<key>",
          "CONTRACT_VERSION", "PATH_PATTERN", "DATE_MISMATCH", "BODY_EMPTY",
          "ITEM_NO_LINK", "HEADING_LEVEL", "BODY_CODE_FENCE", "ITEM_TOO_LONG"}


def makefile_targets():
    return set(re.findall(r"^([A-Za-z0-9_.-]+):", (ROOT / "Makefile").read_text(),
                          re.M)) - {".PHONY"}


def section(text, heading):
    m = re.search(r"^#{1,6}[ \t]+(?:[0-9.]+[ \t]+)?" + re.escape(heading) + r".*$", text, re.M)
    if not m:
        raise AssertionError("缺少章节: " + heading)
    rest = text[m.end():]
    n = re.search(r"^## ", rest, re.M)
    return rest[:n.start()] if n else rest


def contract_section_ids(heading_kw):
    """Backticked first-column IDs of the tables under a '## ' heading containing kw."""
    m = re.search(r"^## .*" + re.escape(heading_kw) + r".*$", CONTRACT, re.M)
    rest = CONTRACT[m.end():]
    n = re.search(r"^## ", rest, re.M)
    body = rest[:n.start()] if n else rest
    return set(re.findall(r"^\|\s*`([^`]+)`\s*\|", body, re.M))


def extract_example():
    fm = re.search(r"```json\n(.*?)```", CONTRACT, re.S).group(1)
    body = re.search(r"```markdown\n(.*?)```", CONTRACT, re.S).group(1)
    return fm.rstrip("\n") + "\n\n" + body


def run_check(root, *files):
    return subprocess.run(
        ["python3", str(ROOT / "scripts" / "check_site.py"), "source",
         "--root", str(root), *[str(Path(root) / f) for f in files]],
        capture_output=True, text=True)


class Site(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.site = support.copy_site(Path(self._td.name) / "site")

    def put(self, rel, text):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return rel


GOOD_FM = ('{"title": "t", "date": "2026-11-18", "contract": 1}\n\n')
GOOD_BODY = "### [标题](https://example.com/a)\n\n摘要。\n"


class ReadmeTests(unittest.TestCase):
    def test_commands_mentioned(self):
        for c in ["make tools", "make build", "make test", "make verify-pins",
                  "make serve", "make preview", "docs/daily-contract.md"]:
            self.assertIn(c, README)

    def test_every_make_command_in_docs_is_a_target(self):
        targets = makefile_targets()
        for name, text in (("README", README), ("CLAUDE", CLAUDE)):
            used = set(re.findall(r"`make ([a-z][a-z-]*)", text))
            self.assertTrue(used, name)
            self.assertLessEqual(used, targets, name)

    def test_all_makefile_targets_documented(self):
        for t in makefile_targets():
            self.assertIn("make " + t, README, t)

    def test_required_sections(self):
        for h in ["上线步骤", "上线前待办", "泄露处置", "换域名", "升级 Hugo"]:
            section(README, h)

    def test_launch_order(self):
        s = section(README, "上线步骤")
        a = s.find("CNAME 临时修复")
        b = s.find("把 Pages 来源改为 GitHub Actions")
        self.assertGreaterEqual(a, 0)
        self.assertGreaterEqual(b, 0)
        self.assertLess(a, b)
        self.assertIn("清掉自定义域名", s)

    def test_todo_list_items(self):
        s = section(README, "上线前待办")
        self.assertIn("替换首页简介占位文案", s)
        self.assertIn("GitHub Actions", s)
        self.assertIn("自定义域名", s)
        self.assertIn("github-pages", s)
        self.assertIn("hexo", s)
        self.assertRegex(s, "首次推送.*Actions")

    def test_placeholder_is_real(self):
        hugo = (ROOT / "hugo.toml").read_text(encoding="utf-8")
        self.assertIn("homeInfoParams", README)
        self.assertIn("homeInfoParams", hugo)

    def test_workflow_branch_matches_readme(self):
        wf = (ROOT / ".github/workflows/pages.yml").read_text()
        m = re.search(r"push:\s*\n\s*branches:\s*\[([^\]]*)\]", wf)
        self.assertTrue(m)
        for b in re.findall(r'"([^"]+)"', m.group(1)):
            self.assertIn(b, README)

    def test_prerequisites(self):
        s = section(README, "前提条件")
        for kw in ["x86_64", "arm64", "3.11", "curl", "Node 18"]:
            self.assertIn(kw, s)
        self.assertIn("Linux", s)

    def test_hugo_version_note(self):
        self.assertIn("hugo version", README)
        self.assertIn("+extended", README)

    def test_no_pinned_version_literals(self):
        env = (ROOT / "tools" / "versions.env").read_text()
        for line in env.splitlines():
            if "=" in line and not line.startswith("#"):
                v = line.split("=", 1)[1].strip()
                if v:
                    # README may mention the version only inside the explanatory
                    # hugo version note; checksums must never appear.
                    if len(v) > 20:
                        self.assertNotIn(v, README)
                        self.assertNotIn(v, CLAUDE)

    def test_offline_modules_listed_and_exist(self):
        s = README
        mods = sorted(p.stem for p in (ROOT / "tests").glob("*.py")
                      if p.stem.startswith(("online_", "history_")))
        self.assertTrue(mods)
        for m in mods:
            self.assertIn("tests/%s.py" % m, s, m)
        for ref in set(re.findall(r"tests/((?:online|history)_\w+)\.py", s)):
            self.assertTrue((ROOT / "tests" / (ref + ".py")).is_file(), ref)
        self.assertIn("make test", s)
        # make test must not collect them: discovery pattern is test*.py
        for m in mods:
            self.assertFalse(m.startswith("test"))

    def test_how_to_run_manual_modules(self):
        for m in re.findall(r"python3? -m (tests\.\w+)", README):
            self.assertTrue((ROOT / (m.replace(".", "/") + ".py")).is_file(), m)

    def test_search_smoke_usage(self):
        self.assertTrue((ROOT / "tests" / "search_smoke.mjs").is_file())
        self.assertIn("search_smoke.mjs", README)
        self.assertIn("node tests/search_smoke.mjs", README)
        self.assertIn("JSON", README)

    def test_hugo_data_api(self):
        self.assertIn("hugo.Data.publish_rules", README)
        self.assertIn("hugo.Data.publish_rules", CLAUDE)

    def test_rule_ids_mentioned_in_readme_are_real(self):
        self.assertIn("check_site.py", README)
        self.assertRegex(README, r"check_site\.py output\b.*--dir")


class ClaudeMdTests(unittest.TestCase):
    NINE = [
        ["check_site.py", "privacy_gate", "publish_rules.toml", "用户"],
        ["打印", "私人"],
        ["themes/"],
        ["tools/versions.env", "tools/requirements.txt", "git ls-remote", "make verify-pins"],
        ["-m", "控制台脚本", "from tests import support"],
        ["cascade", "site_cascade_keys"],
        ["static/", "页面 bundle"],
        ["夹具", "虚构"],
        ["推送", "仓库设置", "改写历史", "同意"],
    ]

    def test_nine_rules(self):
        for i, kws in enumerate(self.NINE, 1):
            hits = [ln for ln in CLAUDE.splitlines() if ln.startswith("%d." % i)]
            self.assertEqual(len(hits), 1, "铁律 %d" % i)
            for kw in kws:
                self.assertIn(kw, hits[0], "铁律 %d 缺 %s" % (i, kw))

    def test_no_tenth_rule(self):
        self.assertFalse([l for l in CLAUDE.splitlines() if l.startswith("10.")])

    def test_commands_exist(self):
        targets = makefile_targets()
        for t in ["tools", "build", "test", "check", "verify-pins", "serve", "preview"]:
            self.assertIn(t, targets)
            self.assertIn("make " + t, CLAUDE)
        self.assertIn("unittest", CLAUDE)

    def test_referenced_paths_exist(self):
        for p in re.findall(r"`((?:docs|scripts|data|tools)/[\w./-]+)`", CLAUDE):
            self.assertTrue((ROOT / p).exists(), p)


class ContractTests(Site):
    def test_rule_id_set_matches(self):
        listed = contract_section_ids("规则 ID") | contract_section_ids("不得出现")
        expected = set(A5_IDS) | {"TEXT:<规则 id>"}
        text_expected = {"TEXT:" + t["id"] for t in RULES["text"]}
        norm = {i for i in listed if not i.startswith("TEXT:")}
        # non-TEXT ids: normalise placeholders, allow documented FM_UNKNOWN_KEY:? variant
        norm_ids = {re.sub(r"<[^>]+>", "<key>", i) for i in norm}
        self.assertEqual(norm_ids, {re.sub(r"<[^>]+>", "<key>", i) for i in A5_IDS})
        concrete = {i for i in listed if i.startswith("TEXT:") and "<" not in i}
        self.assertEqual(concrete, text_expected)
        self.assertIn("FM_UNKNOWN_KEY:?", CONTRACT)

    def test_text_patterns_and_scope_match_rules(self):
        for t in RULES["text"]:
            rows = [l for l in CONTRACT.splitlines()
                    if l.startswith("| `TEXT:%s`" % t["id"])]
            self.assertEqual(len(rows), 1, t["id"])
            self.assertIn(t["scope"], rows[0])
            self.assertIn("`%s`" % t["pattern"], rows[0])

    def test_forbidden_keys_documented(self):
        for k in RULES["forbidden_keys"]:
            self.assertIn("`%s`" % k, CONTRACT)

    def test_numbers_match_rules(self):
        self.assertIn(str(RULES["daily"]["item_max_chars"]), CONTRACT)
        for s in RULES["daily"]["streams"]:
            self.assertIn(s, CONTRACT)
        for v in RULES["daily"]["accepted_contracts"]:
            self.assertIn(str(v), CONTRACT)

    def test_example_passes_checker(self):
        rel = self.put("content/daily/digest/2026-11-18.md", extract_example())
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_example_passes_whole_tree(self):
        self.put("content/daily/digest/2026-11-18.md", extract_example())
        r = run_check(self.site)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_example_frontmatter_is_valid_json_with_contract(self):
        fm = re.search(r"```json\n(.*?)```", CONTRACT, re.S).group(1)
        d = json.loads(fm)
        self.assertEqual(d["date"], "2026-11-18")
        self.assertIn(d["contract"], RULES["daily"]["accepted_contracts"])

    def test_example_has_no_private_phrases(self):
        ex = extract_example()
        for t in RULES["text"]:
            self.assertNotIn(t["pattern"], ex, t["id"])
        for k in RULES["forbidden_keys"]:
            self.assertNotIn(k, ex)
        self.assertNotRegex(ex, r"[\w.]+@[\w.]+\.\w+")

    def test_example_is_fictional_marked(self):
        self.assertIn("虚构", extract_example())

    def test_example_breaks_when_mutated(self):
        # the checker is really in the loop: a polluted example must fail
        rel = self.put("content/daily/digest/2026-11-18.md",
                       extract_example() + "\n今日必读\n")
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 1)
        self.assertIn("TEXT:must-read", r.stdout)

    # --- claims the contract makes about checker behaviour ---

    def test_claim_forbidden_key_not_also_unknown(self):
        rel = self.put("content/daily/digest/2026-11-18.md",
                       '{"title": "t", "date": "2026-11-18", "contract": 1, '
                       '"why_relevant": "x"}\n\n' + GOOD_BODY)
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FM_FORBIDDEN_KEY:why_relevant", r.stdout)
        self.assertNotIn("FM_UNKNOWN_KEY", r.stdout)
        self.assertNotIn('"x"', r.stdout)

    def test_claim_unknown_key_safe_and_unsafe_names(self):
        rel = self.put("content/daily/digest/2026-11-18.md",
                       '{"title": "t", "date": "2026-11-18", "contract": 1, '
                       '"extra": 1, "额外": 2}\n\n' + GOOD_BODY)
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FM_UNKNOWN_KEY:extra", r.stdout)
        self.assertIn("FM_UNKNOWN_KEY:?", r.stdout)
        self.assertNotIn("额外", r.stdout)

    def test_claim_body_empty_means_no_item(self):
        for body in ("", "## 只有分组\n\n文字\n"):
            rel = self.put("content/daily/digest/2026-11-18.md", GOOD_FM + body)
            r = run_check(self.site, rel)
            self.assertEqual(r.returncode, 1, body)
            self.assertIn("BODY_EMPTY", r.stdout)

    def test_claim_with_item_no_body_empty(self):
        rel = self.put("content/daily/digest/2026-11-18.md", GOOD_FM + GOOD_BODY)
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_claim_fm_format_skips_body_checks(self):
        # body is full of violations, but front matter is not a JSON object
        rel = self.put("content/daily/digest/2026-11-18.md",
                       "title: x\n\n# 一级标题\n### 无链接\n```\n")
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 1)
        self.assertIn("FM_FORMAT", r.stdout)
        for bad in ("HEADING_LEVEL", "ITEM_NO_LINK", "BODY_CODE_FENCE", "BODY_EMPTY"):
            self.assertNotIn(bad, r.stdout)

    def test_claim_valid_fm_does_check_body(self):
        rel = self.put("content/daily/digest/2026-11-18.md",
                       GOOD_FM + "# 一级标题\n### 无链接\n")
        r = run_check(self.site, rel)
        self.assertIn("HEADING_LEVEL", r.stdout)
        self.assertIn("ITEM_NO_LINK", r.stdout)

    def test_claim_checker_never_prints_matched_text(self):
        rel = self.put("content/daily/digest/2026-11-18.md",
                       GOOD_FM + GOOD_BODY + "\n与我相关的虚构句子\n")
        r = run_check(self.site, rel)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("虚构句子", r.stdout + r.stderr)
        self.assertRegex(r.stdout.strip().splitlines()[-1], r"^共 \d+ 条违规$")

    def test_exporter_duty_documented_before_commit(self):
        s = section(CONTRACT, "导出脚本的义务")
        self.assertIn("git commit", s)
        self.assertIn("python3 scripts/check_site.py source", s)
        self.assertLess(s.find("scripts/check_site.py source"), s.find("不提交"))
        for code in "012":
            self.assertIn("`%s`" % code, s)
        self.assertIn("内部错误", s)

    def test_contract_evolution_mentions_accepted_contracts(self):
        s = section(CONTRACT, "契约演进")
        self.assertIn("accepted_contracts", s)
        self.assertIn('[daily.contracts."2"]', s)

    def test_contract_documents_checker_cli_exists(self):
        for kw in ("scripts/check_site.py",):
            self.assertIn(kw, CONTRACT)
            self.assertTrue((ROOT / kw).is_file())


if __name__ == "__main__":
    unittest.main()
