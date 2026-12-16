"""新建一篇文章草稿。

用法：python3 scripts/new_post.py <栏目> <文件名>
（或 make new SECTION=<栏目> SLUG=<文件名>）

栏目是 content/posts/ 下带 _index.md 的目录。生成 content/posts/<栏目>/<文件名>.md，
front matter 里是当天日期（按 hugo.toml 的 timeZone）和 draft: true。
退出码：0 成功（标准输出打印新文件路径）；1 文件已存在；2 参数错误。只用标准库。
"""
import datetime
import re
import sys
import tomllib
import zoneinfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
RESERVED = {"index", "page"}  # index.md 会变成栏目的 bundle；page 与分页网址冲突

TEMPLATE = """---
title: ""
date: {date}
description: ""
tags: []
draft: true
# 基于别人的文章写的，取消下面几行的注释并填写原文出处：
# sources:
#   - name: "站名"
#     title: "原文标题"
#     url: "https://example.com/original-article"
---

"""


def sections(root: Path) -> list[str]:
    return sorted(p.parent.name for p in (root / "content" / "posts").glob("*/_index.md"))


def today(root: Path) -> str:
    cfg = tomllib.loads((root / "hugo.toml").read_text(encoding="utf-8"))
    tz = zoneinfo.ZoneInfo(cfg.get("timeZone", "UTC"))
    return datetime.datetime.now(tz).date().isoformat()


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("用法：make new SECTION=<栏目> SLUG=<文件名>", file=sys.stderr)
        return 2
    section, slug = argv
    known = sections(ROOT)
    if section not in known:
        print("栏目不存在：%r（可选：%s）" % (section, "、".join(known)), file=sys.stderr)
        return 2
    if not SLUG_RE.match(slug) or slug in RESERVED:
        print("文件名只能用小写英文字母、数字、连字符和下划线，以字母或数字开头，"
              "且不能是 %s" % "、".join(sorted(RESERVED)), file=sys.stderr)
        return 2
    path = ROOT / "content" / "posts" / section / (slug + ".md")
    rel = path.relative_to(ROOT).as_posix()
    try:
        with open(path, "x", encoding="utf-8") as f:
            f.write(TEMPLATE.format(date=today(ROOT)))
    except FileExistsError:
        print("文件已存在：%s" % rel, file=sys.stderr)
        return 1
    print(rel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
