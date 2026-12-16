"""项目 layouts/ 里复制自 PaperMod 的模板：去掉登记的插入行后，必须与主题原文件逐字相同。
主题升级改了原文件时这里会失败，提醒把上游改动合进副本。"""
import unittest

from tests import support

THEME = support.ROOT / "themes" / "PaperMod" / "layouts"
OURS = support.ROOT / "layouts"

# 副本（相对 layouts/）→ 我们插入的行，逐字
OVERRIDES = {
    "_partials/post_meta.html": [
        '{{- with partial "section_label.html" . }}{{ $meta = $meta | append (printf "%s" .) }}{{ end }}',
    ],
    "single.html": [
        '  {{- partial "sources_box.html" . }}',
    ],
}

# 与主题同名、但整体改写的文件：不跟踪主题原文件
REWRITES = {"rss.xml", "search.html", "_partials/extend_head.html"}


class OverridesTrackThemeTest(unittest.TestCase):
    def test_copies_equal_theme_minus_insertions(self):
        for rel, inserted in OVERRIDES.items():
            with self.subTest(file=rel):
                ours = (OURS / rel).read_text(encoding="utf-8").splitlines()
                theirs = (THEME / rel).read_text(encoding="utf-8").splitlines()
                for line in inserted:
                    self.assertEqual(ours.count(line), 1, "插入行应恰好出现一次：%s" % line)
                self.assertEqual([l for l in ours if l not in inserted], theirs)

    def test_every_same_named_file_is_registered(self):
        same = sorted(p.relative_to(OURS).as_posix() for p in OURS.rglob("*")
                      if p.is_file() and (THEME / p.relative_to(OURS)).is_file())
        self.assertEqual(same, sorted(set(OVERRIDES) | REWRITES))
