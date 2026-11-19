import os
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


if __name__ == "__main__":
    unittest.main()
