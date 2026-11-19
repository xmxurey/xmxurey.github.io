import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import support


class DirtySourceCopy(unittest.TestCase):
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
            self.assertEqual(sorted(p.name for p in dst.iterdir()), ["a.toml", "content"])
            self.assertEqual((dst / "a.toml").read_bytes(), b"k=1\r\n\xff")
            self.assertEqual((dst / "content/f.txt").read_bytes(), b"x\x00content")


class BuildRefusesRepoRoot(unittest.TestCase):
    def test_root_as_source_raises(self):
        with tempfile.TemporaryDirectory() as t:
            for site in (support.ROOT, support.ROOT / "tests" / ".."):
                with self.assertRaises(AssertionError):
                    support.build(site, Path(t, "out"))


class PagefindProbeFailure(unittest.TestCase):
    def test_message_names_interpreter_and_last_stderr_line(self):
        with tempfile.TemporaryDirectory() as t:
            py = Path(t, "py", "bin", "python")
            py.parent.mkdir(parents=True)
            py.write_text("#!/bin/sh\necho 'first line' >&2\n"
                          "echo 'No module named pagefind' >&2\nexit 1\n")
            os.chmod(py, 0o755)
            with mock.patch.dict(os.environ, {"TOOLS_DIR": t}):
                with self.assertRaises(AssertionError) as cm:
                    support.pagefind_cmd()
        msg = str(cm.exception)
        self.assertIn(str(py), msg)
        self.assertIn("No module named pagefind", msg)
        self.assertNotIn("first line", msg)
        self.assertIn("make tools", msg)


class MakeSubprocessesIgnoreOuterMake(unittest.TestCase):
    """`make test TOOLS_DIR=/x` passes TOOLS_DIR to nested makes through MAKEFLAGS, where a
    command-line variable beats the environment.  Tests that run make must not inherit it."""

    TESTS = ("tests.test_t01_manifest.MakeTargets.test_test_default",
             "tests.test_t01_manifest.MakeTargets.test_tools_dir_override_env",
             "tests.test_t01_manifest.MakeTargets.test_export_tools_dir_to_subscripts",
             "tests.test_tools.WritesOnlyToolsDir.test_make_tools_in_real_repo_touches_only_tools_dir")

    def test_outer_make_tools_dir_does_not_leak(self):
        with tempfile.TemporaryDirectory() as t:
            outer = Path(t, "nonexistent")
            env = dict(os.environ, TOOLS_DIR=str(outer), MAKEFLAGS=" -- TOOLS_DIR=%s" % outer)
            r = subprocess.run([sys.executable, "-m", "unittest", "-v", *self.TESTS],
                               cwd=support.ROOT, env=env, capture_output=True, text=True,
                               timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr[-3000:])
            self.assertEqual(r.stderr.count(" ... ok"), len(self.TESTS), r.stderr[-3000:])
            # The outer TOOLS_DIR is outside the tests' own temp dirs: nothing may write it.
            self.assertFalse(outer.exists())

    def test_make_env_drops_outer_make_state(self):
        outer = {"MAKEFLAGS": " -- TOOLS_DIR=/x", "MFLAGS": "-s", "MAKELEVEL": "1",
                 "TOOLS_DIR": "/x", "KEEP": "1"}
        with mock.patch.dict(os.environ, outer):
            env = support.make_env(EXTRA="2")
        for k in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "TOOLS_DIR"):
            self.assertNotIn(k, env)
        self.assertEqual((env["KEEP"], env["EXTRA"]), ("1", "2"))
        self.assertEqual(support.make_env(TOOLS_DIR="/y")["TOOLS_DIR"], "/y")


if __name__ == "__main__":
    unittest.main()
