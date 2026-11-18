import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import support


class EmptyToolsDir(unittest.TestCase):
    def test_missing_tools_fail_with_hint(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get("TOOLS_DIR")
            os.environ["TOOLS_DIR"] = d
            try:
                for fn in (support.hugo_bin, support.pagefind_cmd):
                    with self.assertRaises((AssertionError, RuntimeError)) as cm:
                        fn()
                    self.assertIn("make tools", str(cm.exception))
            finally:
                if old is None:
                    del os.environ["TOOLS_DIR"]
                else:
                    os.environ["TOOLS_DIR"] = old


class InstalledTools(unittest.TestCase):
    def test_hugo_runs_with_pinned_version(self):
        out = subprocess.run([str(support.hugo_bin()), "version"],
                             capture_output=True, text=True).stdout
        self.assertIn(support._versions()["HUGO_VERSION"], out)

    def test_pagefind_runs_with_pinned_version(self):
        out = subprocess.run(support.pagefind_cmd() + ["--version"],
                             capture_output=True, text=True).stdout
        self.assertIn(support._versions()["PAGEFIND_VERSION"], out)


class CopySite(unittest.TestCase):
    def test_excludes_and_preserves(self):
        with tempfile.TemporaryDirectory() as t:
            src = Path(t, "src")
            for d in ("public", "public.next", "resources", ".tools", "__pycache__", "content"):
                (src / d).mkdir(parents=True)
                (src / d / "f.txt").write_bytes(b"x\x00" + d.encode())
            (src / "a.toml").write_bytes(b"k=1\r\n\xff")
            orig = support.ROOT
            support.ROOT = src
            try:
                dst = support.copy_site(Path(t, "dst"))
            finally:
                support.ROOT = orig
            names = sorted(p.name for p in dst.iterdir())
            self.assertEqual(names, ["a.toml", "content"])
            self.assertEqual((dst / "a.toml").read_bytes(), b"k=1\r\n\xff")
            self.assertEqual((dst / "content/f.txt").read_bytes(), b"x\x00content")


class Build(unittest.TestCase):
    def _site(self, t, body):
        site = Path(t, "site")
        (site / "layouts").mkdir(parents=True)
        (site / "hugo.toml").write_text('baseURL = "https://example.org/"\n')
        (site / "layouts" / "home.html").write_text(body)
        return site

    def _status(self):
        return subprocess.run(["git", "status", "--porcelain"], cwd=support.ROOT,
                              capture_output=True, text=True).stdout

    def test_success_and_failure(self):
        before = self._status()
        with tempfile.TemporaryDirectory() as t:
            site = self._site(t, "hello")
            dest = Path(t, "out")
            r = support.build(site, dest)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((dest / "index.html").is_file())
            self.assertIsInstance(r.stdout, str)
            self.assertIsInstance(r.stderr, str)
            bad = self._site(tempfile.mkdtemp(dir=t), "{{ .Nope")
            r = support.build(bad, Path(t, "out2"))
            self.assertNotEqual(r.returncode, 0)
        self.assertEqual(before, self._status())


if __name__ == "__main__":
    unittest.main()
