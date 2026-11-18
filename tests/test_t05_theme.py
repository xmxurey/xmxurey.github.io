"""T05 independent tests: vendored PaperMod theme (offline checks).

The byte-for-byte tarball comparison needs network and lives in
tests/online_t05_tarball.py (not collected by `make test`).
"""
import os
import re
import shutil
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from tests import support

ROOT = support.ROOT
THEME = ROOT / "themes" / "PaperMod"
VENDOR = ROOT / "themes" / "VENDOR.md"
COMMIT = "118119693d8b5ac211b939775678310973bcb232"
SHA = "473ef4f28216c4b25b705c2ddc30775361d4cb0b477b401c36b7055202db3190"


def git(*args):
    return sp.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def tracked():
    r = git("ls-files", "-z", "--", "themes/PaperMod")
    assert r.returncode == 0
    return [p for p in r.stdout.split("\0") if p]


class TestNoGit(unittest.TestCase):
    def test_no_dot_git_anywhere_in_theme(self):
        found = []
        for dp, dns, fns in os.walk(THEME):
            for n in dns + fns:
                if n == ".git":
                    found.append(os.path.join(dp, n))
        self.assertEqual(found, [])

    def test_no_gitlink_entries(self):
        r = git("ls-files", "-s", "--", "themes/PaperMod")
        self.assertEqual(r.returncode, 0)
        lines = [l for l in r.stdout.splitlines() if l]
        self.assertTrue(lines, "theme has no tracked files")
        modes = {l.split()[0] for l in lines}
        self.assertNotIn("160000", modes)
        self.assertNotIn("120000", modes, "symlinks not expected in vendored copy")

    def test_no_gitmodules_entry(self):
        gm = ROOT / ".gitmodules"
        if gm.exists():
            self.assertNotIn("PaperMod", gm.read_text())


class TestTreeIntegrity(unittest.TestCase):
    def test_tracked_files_exist_as_regular_files(self):
        files = tracked()
        self.assertGreater(len(files), 50)
        for f in files:
            self.assertTrue((ROOT / f).is_file(), f)
            self.assertFalse((ROOT / f).is_symlink(), f)

    def test_worktree_matches_index(self):
        r = git("status", "--porcelain", "--ignored", "--", "themes/PaperMod")
        self.assertEqual(r.stdout, "", "untracked/modified/ignored files in theme")

    def test_disk_files_equal_tracked_set(self):
        disk = set()
        for dp, _, fns in os.walk(THEME):
            for n in fns:
                disk.add(os.path.relpath(os.path.join(dp, n), ROOT))
        self.assertEqual(disk, set(tracked()))

    def test_theme_head_matches_upstream_layout(self):
        for rel in ("theme.toml", "LICENSE", "README.md", "go.mod",
                    "layouts/baseof.html", "layouts/list.html", "layouts/single.html",
                    "i18n/zh.yaml", "assets/css/core/theme-vars.css", "layouts/rss.xml", "layouts/search.html", "layouts/_partials/head.html"):
            if not (THEME / rel).exists():
                self.fail("missing upstream file " + rel)
        self.assertTrue((THEME / "layouts" / "_partials").is_dir()
                        or (THEME / "layouts" / "partials").is_dir())

    def test_license_is_mit(self):
        text = (THEME / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        self.assertIn("Permission is hereby granted", text)

    def test_no_forbidden_artifacts_in_theme(self):
        for bad in ("CNAME",):
            self.assertFalse(list(THEME.rglob(bad)))
        # domain must live only in baseURL of the project, never in the vendored copy
        for f in tracked():
            data = (ROOT / f).read_bytes()
            self.assertNotIn(b"mobai.space", data, f)


class TestVendorMd(unittest.TestCase):
    def setUp(self):
        self.text = VENDOR.read_text(encoding="utf-8")

    def test_upstream_url(self):
        self.assertIn("https://github.com/adityatelange/hugo-PaperMod", self.text)

    def test_commit(self):
        self.assertIn(COMMIT, self.text)

    def test_sha256(self):
        self.assertIn(SHA, self.text)

    def test_date(self):
        self.assertIn("2026-11-19", self.text)

    def test_license(self):
        self.assertRegex(self.text, r"(?m)MIT")

    def test_tarball_url_consistent_with_commit(self):
        urls = re.findall(r"https://codeload\.github\.com/\S+", self.text)
        for u in urls:
            self.assertTrue(u.rstrip(").,`").endswith(COMMIT), u)

    def test_every_hex_id_is_the_pinned_one(self):
        for h in re.findall(r"\b[0-9a-f]{40}\b", self.text):
            self.assertEqual(h, COMMIT)
        for h in re.findall(r"\b[0-9a-f]{64}\b", self.text):
            self.assertEqual(h, SHA)


class TestHugoLoadsTheme(unittest.TestCase):
    def test_minimal_site_builds_with_theme(self):
        hugo = support.hugo_bin()
        with tempfile.TemporaryDirectory() as td:
            site = Path(td) / "site"
            (site / "content").mkdir(parents=True)
            (site / "themes").mkdir()
            shutil.copytree(THEME, site / "themes" / "PaperMod")
            (site / "hugo.toml").write_text(
                'baseURL = "https://example.org/"\ntitle = "t"\ntheme = "PaperMod"\n',
                encoding="utf-8")
            (site / "content" / "hello.md").write_text(
                '---\ntitle: "Hello"\n---\n\nbody\n', encoding="utf-8")
            out = Path(td) / "out"
            r = sp.run([str(hugo), "--source", str(site), "--destination", str(out)],
                       capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-1500:])
            self.assertTrue((out / "index.html").is_file())


if __name__ == "__main__":
    unittest.main()
