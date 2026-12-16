"""make new：在栏目下生成带 front matter 的草稿；参数不对或文件已存在时报错且不写文件。"""
import datetime
import subprocess
import tempfile
import unittest
import zoneinfo
from pathlib import Path

from tests import support


def _run(site, *args):
    return subprocess.run(["python3", str(site / "scripts" / "new_post.py"), *args],
                          capture_output=True, text=True, cwd=site)


class NewPostTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.site = support.copy_site(self.root / "site")

    def snapshot(self):
        return {p.relative_to(self.site).as_posix(): p.read_bytes()
                for p in (self.site / "content").rglob("*") if p.is_file()}

    def test_creates_draft_dated_today(self):
        proc = _run(self.site, "points", "fictional-promo")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "content/posts/points/fictional-promo.md")
        text = (self.site / "content" / "posts" / "points" / "fictional-promo.md").read_text(encoding="utf-8")
        fm = support._front_matter(text)
        tz = zoneinfo.ZoneInfo(support.site_config(self.site)["timeZone"])
        self.assertEqual(sorted(fm), ["date", "description", "draft", "tags", "title"])
        self.assertIs(fm["draft"], True)
        self.assertEqual(str(fm["date"]), datetime.datetime.now(tz).date().isoformat())
        self.assertIn("# sources:", text)

    def test_generated_file_passes_checks_and_builds(self):
        self.assertEqual(_run(self.site, "notes", "fictional-thought").returncode, 0)
        chk = subprocess.run(["python3", "scripts/check_site.py", "source"], cwd=self.site,
                             capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)
        path = self.site / "content" / "posts" / "notes" / "fictional-thought.md"
        text = (path.read_text(encoding="utf-8")
                .replace('title: ""', 'title: "虚构随想"', 1)
                .replace("draft: true", "draft: false", 1))
        path.write_text(text + "虚构正文。\n", encoding="utf-8")
        proc = support.build(self.site, self.root / "out")
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertTrue((self.root / "out" / "posts" / "notes" / "fictional-thought" / "index.html").is_file())

    def test_rejects_bad_arguments_without_writing(self):
        before = self.snapshot()
        for args in (("travel", "x"), ("", "x"), ("points", "Bad-Name"), ("points", "_hidden"),
                     ("points", "has space"), ("points", "index"), ("points", "page"),
                     ("points",), ()):
            with self.subTest(args=args):
                proc = _run(self.site, *args)
                self.assertEqual(proc.returncode, 2)
                self.assertTrue(proc.stderr.strip())
        self.assertEqual(self.snapshot(), before)

    def test_refuses_to_overwrite(self):
        self.assertEqual(_run(self.site, "ai", "fictional-tool").returncode, 0)
        path = self.site / "content" / "posts" / "ai" / "fictional-tool.md"
        path.write_text("虚构的已有内容\n", encoding="utf-8")
        proc = _run(self.site, "ai", "fictional-tool")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "虚构的已有内容\n")

    def test_make_target(self):
        proc = subprocess.run(["make", "-s", "new", "SECTION=notes", "SLUG=via-make"],
                              cwd=self.site, capture_output=True, text=True, env=support.make_env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue((self.site / "content" / "posts" / "notes" / "via-make.md").is_file())
