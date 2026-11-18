import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
