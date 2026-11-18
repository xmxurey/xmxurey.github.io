"""Black-box tests for tests/support.py (T03)."""
import filecmp
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import support

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED = {"public", "public.next", "resources", ".tools", ".git", "__pycache__"}


def _env(path):
    return mock.patch.dict(os.environ, {"TOOLS_DIR": str(path)})


def _versions():
    out = {}
    for line in (ROOT / "tools" / "versions.env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


def _text(x):
    return x.decode() if isinstance(x, bytes) else x


def _git_status():
    return subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                          capture_output=True, text=True).stdout


def _write(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s)


def _min_site(root, layout="<p>base={{ .Site.BaseURL }}</p>\n"):
    _write(root / "hugo.toml", 'baseURL = "https://example.org/"\ntitle = "t"\n')
    _write(root / "layouts" / "index.html", layout)
    return root


class MissingToolsTest(unittest.TestCase):
    def test_hugo_bin_empty_tools_dir_fails_with_hint(self):
        with tempfile.TemporaryDirectory() as d, _env(d):
            with self.assertRaises((AssertionError, RuntimeError)) as cm:
                support.hugo_bin()
            self.assertIn("make tools", str(cm.exception))

    def test_pagefind_cmd_empty_tools_dir_fails_with_hint(self):
        with tempfile.TemporaryDirectory() as d, _env(d):
            with self.assertRaises((AssertionError, RuntimeError)) as cm:
                support.pagefind_cmd()
            self.assertIn("make tools", str(cm.exception))

    def test_failure_is_not_a_skip(self):
        with tempfile.TemporaryDirectory() as d, _env(d):
            try:
                support.hugo_bin()
            except unittest.SkipTest:
                self.fail("must fail, not skip")
            except (AssertionError, RuntimeError):
                pass
            else:
                self.fail("expected failure")

    def test_nonexistent_tools_dir_fails(self):
        with tempfile.TemporaryDirectory() as d, _env(Path(d) / "nope"):
            with self.assertRaises((AssertionError, RuntimeError)):
                support.hugo_bin()


_REAL_TOOLS = support.tools_dir()  # resolved once, before any test overrides TOOLS_DIR


class ToolsPresentTest(unittest.TestCase):
    def test_hugo_bin_path_and_version(self):
        v = _versions()["HUGO_VERSION"]
        with _env(_REAL_TOOLS):
            p = Path(support.hugo_bin())
        self.assertEqual(p.parts[-3:], ("hugo", v, "hugo"))
        self.assertEqual(p.resolve(), (_REAL_TOOLS / "hugo" / v / "hugo").resolve())
        r = subprocess.run([str(p), "version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn(v, r.stdout)

    def test_hugo_bin_honours_tools_dir_env(self):
        v = _versions()["HUGO_VERSION"]
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "hugo" / v / "hugo"
            fake.parent.mkdir(parents=True)
            fake.write_text("#!/bin/sh\necho fake\n")
            fake.chmod(0o755)
            with _env(d):
                self.assertEqual(Path(support.hugo_bin()).resolve(), fake.resolve())

    def test_pagefind_cmd_shape_and_version(self):
        v = _versions()["PAGEFIND_VERSION"]
        with _env(_REAL_TOOLS):
            cmd = support.pagefind_cmd()
        self.assertIsInstance(cmd, list)
        self.assertEqual(cmd[1:], ["-m", "pagefind"])
        self.assertTrue(cmd[0].endswith("py/bin/python"))
        r = subprocess.run(cmd + ["--version"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn(v, r.stdout + r.stderr)


class CopySiteTest(unittest.TestCase):
    def test_copy_excludes_and_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "copy"
            ret = support.copy_site(dst)
            self.assertEqual(Path(ret), dst)
            names = set()
            for dp, dn, fn in os.walk(dst):
                names.update(dn)
                names.update(fn)
            self.assertFalse(names & {"public", "public.next", "resources",
                                      ".tools", "__pycache__"}, names & EXCLUDED)
            self.assertFalse((dst / ".git").exists())
            checked = 0
            for dp, dn, fn in os.walk(ROOT):
                dn[:] = [x for x in dn if x not in EXCLUDED]
                for f in fn:
                    if f in EXCLUDED:
                        continue
                    src = Path(dp) / f
                    rel = src.relative_to(ROOT)
                    if src.is_symlink() or not src.is_file():
                        continue
                    tgt = dst / rel
                    self.assertTrue(tgt.is_file(), f"missing {rel}")
                    self.assertTrue(filecmp.cmp(src, tgt, shallow=False), f"differs {rel}")
                    checked += 1
            self.assertGreater(checked, 5)
            for need in ("Makefile", "tools/versions.env", "tests/__init__.py"):
                self.assertTrue((dst / need).is_file(), need)

    def test_copy_does_not_modify_source(self):
        before = _git_status()
        with tempfile.TemporaryDirectory() as d:
            support.copy_site(Path(d) / "c")
        self.assertEqual(before, _git_status())

    def test_copy_is_independent(self):
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "c"
            support.copy_site(dst)
            orig = (ROOT / "Makefile").read_bytes()
            (dst / "Makefile").write_text("changed\n")
            self.assertEqual((ROOT / "Makefile").read_bytes(), orig)

    def test_two_copies_equal(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            support.copy_site(a)
            support.copy_site(b)
            fa = sorted(p.relative_to(a) for p in a.rglob("*"))
            fb = sorted(p.relative_to(b) for p in b.rglob("*"))
            self.assertEqual(fa, fb)


class BuildTest(unittest.TestCase):
    def test_success_writes_dest_and_captures_output(self):
        before = _git_status()
        with tempfile.TemporaryDirectory() as d:
            site = _min_site(Path(d) / "site")
            dest = Path(d) / "out"
            r = support.build(site, dest)
            self.assertEqual(r.returncode, 0, _text(r.stderr))
            self.assertTrue(hasattr(r, "stdout") and hasattr(r, "stderr"))
            self.assertIsNotNone(r.stdout)
            self.assertIsNotNone(r.stderr)
            html = (dest / "index.html").read_text()
            self.assertIn("base=https://example.org/", html)
            self.assertFalse((site / "public").exists())
            self.assertFalse((site / "public.next").exists())
        self.assertEqual(before, _git_status())

    def test_stdout_is_captured_not_inherited(self):
        with tempfile.TemporaryDirectory() as d:
            site = _min_site(Path(d) / "site")
            r = support.build(site, Path(d) / "out")
            out = _text(r.stdout) + _text(r.stderr)
            self.assertTrue(out.strip(), "hugo prints a summary; expected captured text")

    def test_extra_args_forwarded(self):
        with tempfile.TemporaryDirectory() as d:
            site = _min_site(Path(d) / "site")
            dest = Path(d) / "out"
            r = support.build(site, dest, "--baseURL", "https://override.test/")
            self.assertEqual(r.returncode, 0, _text(r.stderr))
            self.assertIn("base=https://override.test/", (dest / "index.html").read_text())

    def test_failure_returns_nonzero_without_raising(self):
        with tempfile.TemporaryDirectory() as d:
            site = _min_site(Path(d) / "site", layout="{{ .Nope.Missing.X }} {{ end }}\n")
            try:
                r = support.build(site, Path(d) / "out")
            except Exception as e:  # noqa
                self.fail(f"build raised {type(e).__name__}")
            self.assertNotEqual(r.returncode, 0)
            self.assertTrue(_text(r.stdout) + _text(r.stderr))

    def test_build_does_not_touch_other_site_dirs(self):
        with tempfile.TemporaryDirectory() as d:
            site = _min_site(Path(d) / "site")
            r = support.build(site, Path(d) / "out")
            self.assertEqual(r.returncode, 0)
            self.assertFalse((site / "public").exists())

    def test_copy_site_then_build_pipeline_runs_hugo(self):
        # Copy of the repo is buildable-or-fails cleanly; never raises, never writes the repo.
        before = _git_status()
        with tempfile.TemporaryDirectory() as d:
            c = support.copy_site(Path(d) / "c")
            r = support.build(c, Path(d) / "o")
            self.assertIsInstance(r.returncode, int)
        self.assertEqual(before, _git_status())


if __name__ == "__main__":
    unittest.main()
