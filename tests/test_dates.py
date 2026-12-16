"""日期显示成中文：文章元信息是「2018年12月11日」，归档页的月份标题是「12月」，页面上不出现英文月份名。"""
import re
import tempfile
import unittest
from pathlib import Path

from tests import support

MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")
ENGLISH_DATE = re.compile(r"\b(?:%s)\b" % "|".join(MONTHS))
FIXTURE = ('---\ntitle: "虚构的日期测试文章"\ndate: 2026-03-05 08:00:00\n---\n\n'
           "虚构正文，只用于日期测试。\n")


class ChineseDatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        site = support.copy_site(root / "site")
        (site / "content" / "posts" / "notes" / "fixture-dates.md").write_text(FIXTURE, encoding="utf-8")
        cls.out = root / "out"
        cls.proc = support.build(site, cls.out)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_article_date_is_chinese(self):
        html = self.read("posts/notes/fixture-dates/index.html")
        self.assertRegex(html, r"<span title=['\"]?2026-03-05T[^>]*>2026年3月5日</span>")

    def test_list_entry_date_is_chinese(self):
        html = support.section_list_html(self.out, "posts/notes")
        self.assertIn(">2026年3月5日</span>", html)

    def test_archive_month_header_is_chinese(self):
        html = self.read("archives/index.html")
        self.assertRegex(html, r'<h3 class="archive-month-header" id="2026-3月">\s*'
                               r'<a class="archive-header-link" href="#[^"]+">3月</a>')

    def test_no_english_month_names_in_pages(self):
        for p in self.out.rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(ENGLISH_DATE.search(text), str(p.relative_to(self.out)))
