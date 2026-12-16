"""项目 layouts/ 里复制自 PaperMod 的模板：把登记的替换行换回原文、去掉登记的插入行后，
必须与主题原文件逐字相同。主题升级改了原文件时这里会失败，提醒把上游改动合进副本。"""
import unittest

from tests import support

THEME = support.ROOT / "themes" / "PaperMod" / "layouts"
OURS = support.ROOT / "layouts"

# 副本（相对 layouts/）→ 我们插入的行（insert），以及「主题原行 → 我们的行」的替换（replace），都逐字
OVERRIDES = {
    "_partials/post_meta.html": {
        "insert": [
            '{{- with partial "section_label.html" . }}{{ $meta = $meta | append (printf "%s" .) }}{{ end }}',
        ],
    },
    "single.html": {
        "insert": [
            '  {{- partial "sources_box.html" . }}',
        ],
    },
    "archives.html": {
        "replace": {
            '  {{- range .Pages.GroupByDate "January" }}': '  {{- range .Pages.GroupByDate "1月" }}',
        },
    },
}

# 与主题同名、但整体改写的文件：不跟踪主题原文件
REWRITES = {"rss.xml", "search.html", "_partials/extend_head.html"}


class OverridesTrackThemeTest(unittest.TestCase):
    def test_copies_equal_theme_after_registered_changes(self):
        for rel, change in OVERRIDES.items():
            with self.subTest(file=rel):
                ours = (OURS / rel).read_text(encoding="utf-8").splitlines()
                theirs = (THEME / rel).read_text(encoding="utf-8").splitlines()
                inserted = change.get("insert", [])
                replace = change.get("replace", {})
                for line in inserted:
                    self.assertEqual(ours.count(line), 1, "插入行应恰好出现一次：%s" % line)
                for old, new in replace.items():
                    self.assertEqual(theirs.count(old), 1, "主题原行应恰好出现一次：%s" % old)
                    self.assertEqual(ours.count(new), 1, "替换行应恰好出现一次：%s" % new)
                expected = [replace.get(l, l) for l in theirs]
                self.assertEqual([l for l in ours if l not in inserted], expected)

    def test_every_same_named_file_is_registered(self):
        same = sorted(p.relative_to(OURS).as_posix() for p in OURS.rglob("*")
                      if p.is_file() and (THEME / p.relative_to(OURS)).is_file())
        self.assertEqual(same, sorted(set(OVERRIDES) | REWRITES))
