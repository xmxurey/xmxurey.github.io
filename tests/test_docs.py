"""Docs match the implementation: README sections, CLAUDE.md iron rules, daily contract."""
import re
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests import support

ROOT = support.ROOT

# design appendix A.5 rule ids (TEXT:<id> expanded from data/publish_rules.toml below)
BASE_RULE_IDS = {
    "ENCODING", "FM_FORMAT", "FM_DUPLICATE_KEY", "FM_FORBIDDEN_KEY:<key>",
    "FM_UNKNOWN_KEY:<key>", "FM_MISSING:<key>", "FM_TYPE:<key>", "CONTRACT_VERSION",
    "PATH_PATTERN", "DATE_MISMATCH", "BODY_EMPTY", "ITEM_NO_LINK", "HEADING_LEVEL",
    "BODY_CODE_FENCE", "ITEM_TOO_LONG",
}


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def rules():
    with (ROOT / "data" / "publish_rules.toml").open("rb") as f:
        return tomllib.load(f)


def table_rows(text):
    """First-column code span and the remaining cells of every markdown table row."""
    rows = []
    for line in text.splitlines():
        m = re.match(r"^\|\s*`([^`]+)`\s*\|(.*)\|\s*$", line)
        if m:
            rows.append((m.group(1), [c.strip() for c in m.group(2).split("|")]))
    return rows


class ReadmeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read("README.md")

    def test_mentions_commands_and_contract(self):
        for token in ("make tools", "make build", "make test", "make verify-pins",
                      "make serve", "make preview", "docs/daily-contract.md"):
            self.assertIn(token, self.text)

    def test_sections(self):
        for title in ("上线步骤", "上线前待办", "泄露处置", "换域名", "升级 Hugo"):
            self.assertRegex(self.text, r"(?m)^#+ " + re.escape(title) + r"\s*$")

    def test_cname_fix_before_pages_source_switch(self):
        steps = self.text.split("## 上线步骤")[1].split("\n## ")[0]
        a = steps.index("推送 CNAME 临时修复")
        b = steps.index("把 Pages 来源改为 GitHub Actions、清掉自定义域名")
        self.assertLess(a, b)

    def test_home_intro_replaced(self):
        import tomllib
        placeholder = "（个人简介待用户填写）"
        content = tomllib.loads(read("hugo.toml"))["params"]["homeInfoParams"]["Content"]
        self.assertTrue(content.strip())
        self.assertNotEqual(content, placeholder)
        self.assertNotIn(placeholder, self.text)
        self.assertNotIn("替换首页简介占位文案", self.text)

    def test_offline_modules_documented_and_exist(self):
        for name in ("online_requirements", "online_t02_tools", "online_t05_tarball",
                     "history_t04_migration", "online_action_pins", "snapshot_acceptance"):
            self.assertIn("tests/%s.py" % name, self.text)
            self.assertTrue((ROOT / "tests" / (name + ".py")).is_file(), name)

    def test_prerequisites_and_gotchas(self):
        for token in ("Python 3.11", "curl", "Node 18", "x86_64", "arm64",
                      "+extended", "hugo.Data.publish_rules"):
            self.assertIn(token, self.text)

    def test_no_pinned_version_literals(self):
        env = {}
        for line in read("tools/versions.env").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                env[k] = v
        for rel in ("README.md", "CLAUDE.md", "docs/daily-contract.md"):
            text = read(rel)
            for key in ("HUGO_VERSION", "PAGEFIND_VERSION"):
                self.assertNotIn(env[key], text, (rel, key))
            self.assertNotIn("0.158", text, rel)

    def test_domain_change_needs_no_test_edits(self):
        # Permanent tests read the domain from hugo.toml (final review C-1): changing the
        # domain must not involve editing tests.
        sec = self.text.split("## 换域名")[1].split("\n## ")[0]
        self.assertIn("baseURL", sec)
        self.assertNotIn("tests/", sec)

    def test_documented_make_targets_exist(self):
        makefile = read("Makefile")
        for target in re.findall(r"`make ([a-z-]+)`", self.text):
            self.assertRegex(makefile, r"(?m)^%s:" % re.escape(target))


class ClaudeMdTest(unittest.TestCase):
    def test_iron_rules_keywords(self):
        text = read("CLAUDE.md")
        for kw in ("check_site.py", "privacy_gate", "publish_rules.toml", "themes/",
                   "tools/versions.env", "tools/requirements.txt", "git ls-remote",
                   "make verify-pins", "$PY -m", "from tests import support",
                   "site_cascade_keys", "static/", "虚构", "用户事先同意"):
            self.assertIn(kw, text)
        rules_section = text.split("## 铁律")[1].split("\n## ")[0]
        self.assertEqual(len(re.findall(r"(?m)^\d+\. ", rules_section)), 9)

    def test_project_commands(self):
        text = read("CLAUDE.md")
        for cmd in ("make tools", "make build", "make test", "make check",
                    "make verify-pins", "unittest -v tests."):
            self.assertIn(cmd, text)


class DailyContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read("docs/daily-contract.md")

    def test_rule_id_set(self):
        rows = table_rows(self.text.split("## 4. 规则 ID 一览")[1].split("\n## ")[0])
        documented = {rid for rid, _ in rows}
        # the TEXT:<规则 id> row is a placeholder for the per-rule rows in section 5
        documented.discard("TEXT:<规则 id>")
        documented |= {rid for rid, _ in
                       table_rows(self.text.split("## 5. ")[1].split("\n## ")[0])}
        expected = BASE_RULE_IDS | {"TEXT:" + r["id"] for r in rules()["text"]}
        self.assertEqual(documented, expected)

    def test_text_rule_patterns_and_scopes(self):
        section = self.text.split("## 5. ")[1].split("\n## ")[0]
        by_id = {rid: cells for rid, cells in table_rows(section)}
        for r in rules()["text"]:
            cells = by_id["TEXT:" + r["id"]]
            self.assertEqual(cells[0], r["scope"])
            self.assertEqual(cells[1], "`%s`" % r["pattern"])

    def test_unknown_key_variant_and_ordering_documented(self):
        self.assertIn("FM_UNKNOWN_KEY:?", self.text)
        self.assertIn("git commit", self.text)
        self.assertIn("python3 scripts/check_site.py source", self.text)

    def test_examples_pass_checker(self):
        fm = re.search(r"```json\n(.*?)```", self.text, re.S).group(1)
        body = re.search(r"```markdown\n(.*?)```", self.text, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            site = support.copy_site(Path(tmp) / "site")
            target = site / "content" / "daily" / "digest" / "2026-11-18.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(fm + "\n" + body, encoding="utf-8")
            proc = subprocess.run(
                ["python3", "scripts/check_site.py", "source", "--root", str(site)],
                cwd=site, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_docs_use_only_fictional_example_hosts(self):
        for rel in ("README.md", "CLAUDE.md", "docs/daily-contract.md"):
            for host in re.findall(r"https?://([A-Za-z0-9.:-]+)", read(rel)):
                self.assertTrue(
                    host in ("example.com", "gohugo.io", "localhost:1313", "github.com"),
                    (rel, host))


if __name__ == "__main__":
    unittest.main()


class WritingDocsTest(unittest.TestCase):
    def test_readme_writing_section(self):
        sec = read("README.md").split("## 写文章")[1].split("\n## ")[0]
        for kw in ("content/posts/ai/", "content/posts/points/", "content/posts/notes/",
                   "make new SECTION=", "draft", "sources", "pagefind.yml", "homeInfoParams"):
            self.assertIn(kw, sec)

    def test_claude_md_writing_rules(self):
        text = read("CLAUDE.md")
        sec = text.split("## 写文章")[1].split("\n## ")[0]
        for kw in ("content/posts/", "make new", "不整段翻译原文", "不搬运原文的图片", "sources"):
            self.assertIn(kw, sec)
