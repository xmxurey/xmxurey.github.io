"""L3: scripts/check_site.py output --dir scans built text files for `all` rules."""
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests.test_rules_and_checker import (RULES_FILE, call_main_with_unreadable, load_checker,
                                          parse_report, run_cli, write)

with open(RULES_FILE, "rb") as _f:
    _TEXT = tomllib.load(_f)["text"]
ALL_RULES = [(r["id"], r["pattern"]) for r in _TEXT if r["scope"] == "all"]
DAILY_RULES = [(r["id"], r["pattern"]) for r in _TEXT if r["scope"] == "daily"]
SUFFIXES = (".html", ".xml", ".txt", ".json")
CLEAN_PAGE = "<!doctype html>\n<html><body><p>干净的页面</p></body></html>\n"


class OutputScanTest(unittest.TestCase):
    def scan(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp) / "public"
            public.mkdir()
            for rel, data in files.items():
                write(public, rel, data)
            return run_cli("output", "--dir", public, cwd=tmp)

    def test_clean_directory_passes(self):
        r = self.scan({"index.html": CLEAN_PAGE, "index.xml": "<rss/>\n",
                       "robots.txt": "User-agent: *\n", "index.json": "[]\n"})
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "共 0 条违规\n", ""))

    def test_empty_directory_passes(self):
        r = self.scan({})
        self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))

    def test_each_all_scope_pattern_in_each_text_suffix_fails(self):
        self.assertGreaterEqual(len(ALL_RULES), 6)
        for rid, pattern in ALL_RULES:
            for suffix in SUFFIXES:
                with self.subTest(rule=rid, suffix=suffix):
                    rel = "posts/x/index" + suffix
                    r = self.scan({"index.html": CLEAN_PAGE,
                                   rel: "第一行\n前文" + pattern + "后文\n"})
                    self.assertEqual(r.returncode, 1)
                    self.assertEqual(parse_report(self, r.stdout), [(rel, 2, "TEXT:" + rid)])

    def test_text_files_of_any_suffix_are_scanned(self):
        # static/ is copied into the output as-is: every text file there is published.
        for rel in ("notes.md", "x.js", "logo.svg", "a.css", "a.htm", "site.webmanifest",
                    "data.csv", "LICENSE", "deep/dir/file.yaml"):
            with self.subTest(rel=rel):
                r = self.scan({rel: "第一行\n虚构的与我相关\n"})
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(parse_report(self, r.stdout), [(rel, 2, "TEXT:self-relevant")])

    def test_binary_files_are_skipped(self):
        # Criterion: a NUL byte in the first 8 KB means binary.  A real PNG header has one
        # (the IHDR chunk length), so the same phrase inside a PNG is not reported.
        png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + "与我相关".encode() + b"\n"
        r = self.scan({"img/a.png": png, "a.bin": b"\x00" + "与我相关".encode()})
        self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))

    def test_nul_after_first_8_kb_is_still_text(self):
        data = ("与我相关\n" + "x" * 9000 + "\n").encode() + b"\x00"
        r = self.scan({"late-nul.dat": data})
        self.assertEqual(parse_report(self, r.stdout), [("late-nul.dat", 1, "TEXT:self-relevant")])

    def test_same_content_only_under_pagefind_passes(self):
        files = {"pagefind/" + "index" + s: "与我相关 今日必读\n" for s in SUFFIXES}
        files["pagefind/fragment/x.json"] = '{"content": "与我相关"}\n'
        files["index.html"] = CLEAN_PAGE
        r = self.scan(files)
        self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))

    def test_only_the_top_level_pagefind_directory_is_skipped(self):
        r = self.scan({"posts/pagefind/index.html": "与我相关\n"})
        self.assertEqual(parse_report(self, r.stdout),
                         [("posts/pagefind/index.html", 1, "TEXT:self-relevant")])

    def test_daily_scope_patterns_are_not_output_rules(self):
        body = "".join(p + "\n" for _, p in DAILY_RULES)
        r = self.scan({"daily/digest/2026-11-18/index.html": body})
        self.assertEqual((r.returncode, r.stdout), (0, "共 0 条违规\n"))

    def test_violations_sorted_and_line_text_not_printed(self):
        secret_line = "虚构私密句子，含与我相关和抓取异常"
        r = self.scan({"b.xml": "x\n" + secret_line + "\n",
                       "a/index.html": "<p>今日必读</p>\n",
                       "c.json": b'{"k": "\xff"}\n' + "why_relevant".encode()})
        self.assertEqual(r.returncode, 1)
        self.assertEqual(parse_report(self, r.stdout), [
            ("a/index.html", 1, "TEXT:must-read"),
            ("b.xml", 2, "TEXT:fetch-error"),
            ("b.xml", 2, "TEXT:self-relevant"),
            ("c.json", 2, "TEXT:field-why"),
        ])
        self.assertNotIn(secret_line, r.stdout + r.stderr)
        self.assertNotIn("虚构私密句子", r.stdout + r.stderr)

    def test_missing_directory_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run_cli("output", "--dir", Path(tmp) / "nope", cwd=tmp)
        self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_unreadable_subdirectory_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "public/index.html", CLEAN_PAGE)
            write(tmp, "public/posts/x/index.html", "与我相关\n")
            rc, out, err = call_main_with_unreadable(
                load_checker(), Path(tmp) / "public" / "posts",
                ["output", "--dir", str(Path(tmp) / "public")])
        self.assertEqual((rc, out, err), (2, "", "内部错误: PermissionError\n"))

    def test_check_output_function(self):
        cs = load_checker()
        rules = cs.load_rules(RULES_FILE)
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, "index.html", "与我相关\n")
            write(tmp, "pagefind/index.html", "与我相关\n")
            self.assertEqual(cs.check_output(Path(tmp), rules),
                             [cs.Violation("index.html", 1, "TEXT:self-relevant")])


if __name__ == "__main__":
    unittest.main()
