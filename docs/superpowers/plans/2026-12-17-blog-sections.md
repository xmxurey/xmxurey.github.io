# 三个栏目与转载解读 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在已有的 Hugo 站点上加「AI」「里程点数」「随想」三个栏目、栏目标签、转载解读的原文框、`make new` 命令和正式的首页简介。

**Architecture:** 栏目是 `content/posts/` 下的子目录（section），所以首页列表、全站 RSS、隐私闸门都不用改。栏目标签和原文框靠在项目 `layouts/` 里放两份 PaperMod 模板副本（各多一行），由一个「副本没走样」测试守住。`make new` 是一个只用标准库的 Python 脚本。

**Tech Stack:** Hugo（版本固定在 `tools/versions.env`）、PaperMod 主题（vendor 在 `themes/PaperMod/`）、Pagefind、Python 3.11+ `unittest`。

设计稿：`docs/superpowers/specs/2026-12-17-blog-sections-design.md`（已定稿，用户 2026-12-17 裁定全部待确认事项）。

## Global Constraints

- `themes/PaperMod/` 一字不改；覆盖放在项目的 `layouts/`、`assets/`、`content/`、`i18n/` 下。
- `data/publish_rules.toml`、`scripts/check_site.py`、`layouts/_partials/privacy_gate.html`、`layouts/_partials/extend_head.html` 不改。
- 每日精选机制（`content/daily/`、`docs/daily-contract.md`、相关测试）不改，只从菜单拿掉入口。
- 测试不写工作树：要改内容的测试先 `support.copy_site` 再改副本，构建输出到 `tempfile` 目录。
- 测试和夹具只用虚构的值；不写死文章数量和域名。
- 文档里不写版本号字面值。
- 构建日志里不能出现 `WARN` 或 `deprecated`。
- 栏目：目录 `ai`、`points`、`notes`，显示名「AI」「里程点数」「随想」，网址 `/posts/<栏目>/`。
- 菜单顺序：AI、里程点数、随想、归档、标签、搜索。
- 首页简介：「写 AI 工具的实际用法，信用卡、酒店和机票的里程点数玩法，还有一些个人思考。」
- 文章文件名：`^[a-z0-9][a-z0-9_-]*$`，且不能是 `index` 或 `page`。
- 不推送、不改仓库设置。提交只在本地分支 `blog-sections` 上。
- 提交信息末尾加一行 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`。

## 环境准备（每个任务开始前）

本工作树没有 `.tools/`，借用 11 月工作树里已校验过的工具目录。所有命令在仓库根目录 `/home/ubuntu/dev/xmxurey.github.io/.worktrees/2026-12-17-blog-sections` 运行：

```bash
export TOOLS_DIR=/home/ubuntu/dev/xmxurey.github.io/.worktrees/2026-11-19-hugo-migration-integration/.tools
export PY=$TOOLS_DIR/py/bin/python
```

- 单个测试模块：`$PY -m unittest -v tests.<模块名>`
- 全量：`make test TOOLS_DIR=$TOOLS_DIR`（约 2 到 3 分钟）

## 文件一览

| 文件 | 动作 | 职责 |
|---|---|---|
| `content/posts/_index.md` | 新建 | `/posts/` 页的标题「全部文章」 |
| `content/posts/{ai,points,notes}/_index.md` | 新建 | 栏目名和一句简介 |
| `content/posts/notes/*.md` | 移入 | 两篇读书笔记（`git mv`） |
| `hugo.toml` | 改 | 菜单、首页简介 |
| `pagefind.yml` | 改 | 搜索索引范围逐个列出三个栏目 |
| `layouts/_partials/section_label.html` | 新建 | 输出栏目名 `<span class="post-section">` |
| `layouts/_partials/post_meta.html` | 新建（主题副本 + 1 行） | 把栏目名放在日期前 |
| `layouts/_partials/sources_box.html` | 新建 | 校验 `sources` 并渲染原文框 |
| `layouts/single.html` | 新建（主题副本 + 1 行） | 在文章头部之后调用原文框 |
| `assets/css/extended/sources.css` | 新建 | 原文框样式（PaperMod 自动合并 `css/extended/*.css`） |
| `scripts/new_post.py` | 新建 | `make new` 的实现 |
| `Makefile` | 改 | 加 `new` 目标 |
| `README.md`、`CLAUDE.md` | 改 | 写文章说明、转载写法 |
| `tests/test_sections.py` | 新建 | 栏目三处一致、栏目页、首页、RSS、搜索、栏目标签 |
| `tests/test_theme_overrides.py` | 新建 | 主题副本没走样 |
| `tests/test_sources.py` | 新建 | 原文框与 `sources` 校验 |
| `tests/test_new_post.py` | 新建 | `make new` |
| `tests/support.py`、`tests/test_t09_site.py`、`tests/test_build.py`、`tests/test_t10_templates.py`、`tests/test_repo_static.py`、`tests/test_t04_migration.py`、`tests/history_t04_migration.py`、`tests/test_docs.py`、`tests/test_t15_docs.py` | 改 | 跟随文章搬家、菜单和简介的变化 |

---

### Task 1: 栏目骨架、文章搬家、菜单与搜索范围

**Files:**
- Create: `content/posts/_index.md`、`content/posts/ai/_index.md`、`content/posts/points/_index.md`、`content/posts/notes/_index.md`
- Move: `content/posts/the_moon_and_sixpense.md`、`content/posts/working-first-5-years-md.md` → `content/posts/notes/`
- Modify: `hugo.toml`（`[[menus.main]]` 全部）、`pagefind.yml`
- Modify: `tests/support.py`、`tests/test_t09_site.py`、`tests/test_build.py`、`tests/test_t10_templates.py`、`tests/test_repo_static.py`、`tests/test_t04_migration.py`、`tests/history_t04_migration.py`
- Test: `tests/test_sections.py`（新建）

**Interfaces:**
- Produces: `tests/test_sections.py` 里的 `FIXTURES`（栏目 → (文件名, 标题)）、`SECTION_TITLES`、`BuiltSectionsTest`（Task 2 往里加测试）；`support.add_more_content` 把额外文章写到 `content/posts/notes/`。

- [ ] **Step 1: 写会失败的测试 `tests/test_sections.py`**

```python
"""栏目：目录、菜单、搜索索引范围三处一致；栏目页、首页、RSS、搜索按栏目工作。"""
import gzip
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import support

SECTION_TITLES = {"ai": "AI", "points": "里程点数", "notes": "随想"}

# 每个栏目各放一篇虚构文章：栏目 → (文件名, 标题)
FIXTURES = {
    "ai": ("fixture-ai", "虚构的人工智能条目"),
    "points": ("fixture-points", "虚构的积分条目"),
    "notes": ("fixture-notes", "虚构的随想条目"),
}


def section_dirs(site=support.ROOT):
    """content/posts/ 下带 _index.md 的子目录名。"""
    return sorted(p.parent.name for p in (Path(site) / "content" / "posts").glob("*/_index.md"))


def menu_sections(site=support.ROOT):
    """hugo.toml 菜单里指向 /posts/<栏目> 的栏目名。"""
    out = []
    for m in support.site_config(site)["menus"]["main"]:
        hit = re.fullmatch(r"/posts/([a-z0-9_-]+)/?", m.get("pageRef", ""))
        if hit:
            out.append(hit.group(1))
    return sorted(out)


def glob_sections(site=support.ROOT):
    """pagefind.yml 的 glob 里逐个列出的 posts/<栏目>/*。"""
    text = (Path(site) / "pagefind.yml").read_text(encoding="utf-8")
    glob = re.search(r'^glob:\s*"([^"]+)"', text, re.M).group(1)
    return sorted(re.findall(r"(?:^|[{,])posts/([a-z0-9_-]+)/\*", glob))


class SectionsAgreeTest(unittest.TestCase):
    def test_sections_are_the_three(self):
        self.assertEqual(section_dirs(), sorted(SECTION_TITLES))

    def test_menu_matches_dirs(self):
        self.assertEqual(menu_sections(), section_dirs())

    def test_search_glob_matches_dirs(self):
        self.assertEqual(glob_sections(), section_dirs())

    def test_every_post_is_in_a_section(self):
        loose = sorted(p.name for p in (support.ROOT / "content" / "posts").glob("*.md")
                       if p.name != "_index.md")
        self.assertEqual(loose, [])


def _post(title, body, date="2026-12-01 08:00:00"):
    return '---\ntitle: "%s"\ndate: %s\n---\n\n%s\n' % (title, date, body)


class BuiltSectionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.site = support.copy_site(root / "site")
        for sec, (slug, title) in FIXTURES.items():
            (cls.site / "content" / "posts" / sec / (slug + ".md")).write_text(
                _post(title, "虚构正文，只用于栏目测试。"), encoding="utf-8")
        cls.out = root / "out"
        cls.proc = support.build(cls.site, cls.out)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]
        cls.pf = subprocess.run(support.pagefind_cmd() + ["--site", str(cls.out)],
                                capture_output=True, text=True, cwd=cls.site)

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_build_log_clean(self):
        log = self.proc.stdout + self.proc.stderr
        self.assertNotIn("WARN", log)
        self.assertNotIn("deprecated", log)

    def test_section_pages_and_feeds_exist(self):
        for sec in SECTION_TITLES:
            self.assertTrue((self.out / "posts" / sec / "index.html").is_file(), sec)
            self.assertTrue((self.out / "posts" / sec / "index.xml").is_file(), sec)

    def test_section_titles(self):
        for sec, title in SECTION_TITLES.items():
            self.assertRegex(self.read("posts/%s/index.html" % sec),
                             r"<h1>\s*%s" % re.escape(title), sec)

    def test_section_page_lists_only_its_posts(self):
        for sec, (_, title) in FIXTURES.items():
            html = support.section_list_html(self.out, "posts/" + sec)
            self.assertIn(title, html, sec)
            for other, (_, other_title) in FIXTURES.items():
                if other != sec:
                    self.assertNotIn(other_title, html, "%s 栏目页里出现了 %s 的文章" % (sec, other))

    def test_article_urls(self):
        for sec, (slug, _) in FIXTURES.items():
            self.assertTrue((self.out / "posts" / sec / slug / "index.html").is_file(), slug)

    def test_home_lists_all_sections(self):
        html = support.section_list_html(self.out, "")
        for _, title in FIXTURES.values():
            self.assertIn(title, html)

    def test_home_feed_has_all_sections(self):
        xml = self.read("index.xml")
        for sec, (slug, _) in FIXTURES.items():
            self.assertIn("/posts/%s/%s/" % (sec, slug), xml)

    def test_search_indexes_section_articles_only(self):
        self.assertEqual(self.pf.returncode, 0, self.pf.stderr[-2000:])
        urls = []
        for f in (self.out / "pagefind" / "fragment").glob("*.pf_fragment"):
            raw = gzip.decompress(f.read_bytes())
            urls.append(json.loads(raw[raw.index(b"{"):])["url"])
        for sec, (slug, _) in FIXTURES.items():
            self.assertTrue(any(u.endswith("/posts/%s/%s/" % (sec, slug)) for u in urls), slug)
        for u in urls:
            self.assertNotRegex(u, r"/posts/(?:[a-z0-9_-]+/)?$", "列表页进了索引：%s" % u)
            self.assertNotIn("/page/", u)
```

- [ ] **Step 2: 运行，确认失败**

Run: `$PY -m unittest -v tests.test_sections`
Expected: FAIL。`test_sections_are_the_three` 得到 `[]`；`BuiltSectionsTest` 在 setUpClass 写文件时报 `FileNotFoundError`（栏目目录不存在）。

- [ ] **Step 3: 建栏目、搬文章**

```bash
mkdir -p content/posts/ai content/posts/points content/posts/notes
git mv content/posts/the_moon_and_sixpense.md content/posts/notes/
git mv content/posts/working-first-5-years-md.md content/posts/notes/
```

`content/posts/_index.md`：

```markdown
---
title: "全部文章"
---
```

`content/posts/ai/_index.md`：

```markdown
---
title: "AI"
description: "AI 工具、用法和观察。"
---
```

`content/posts/points/_index.md`：

```markdown
---
title: "里程点数"
description: "信用卡、酒店、机票的玩法，以及好文章的转载解读。"
---
```

`content/posts/notes/_index.md`：

```markdown
---
title: "随想"
description: "个人思考与读书笔记。"
---
```

- [ ] **Step 4: 改菜单**

把 `hugo.toml` 末尾的五个 `[[menus.main]]` 块整体换成：

```toml
[[menus.main]]
  name = "AI"
  pageRef = "/posts/ai"
  weight = 10

[[menus.main]]
  name = "里程点数"
  pageRef = "/posts/points"
  weight = 20

[[menus.main]]
  name = "随想"
  pageRef = "/posts/notes"
  weight = 30

[[menus.main]]
  name = "归档"
  pageRef = "/archives"
  weight = 40

[[menus.main]]
  name = "标签"
  pageRef = "/tags"
  weight = 50

[[menus.main]]
  name = "搜索"
  pageRef = "/search"
  weight = 60
```

- [ ] **Step 5: 改搜索范围**

`pagefind.yml` 整个文件换成：

```yaml
# 只索引文章页：博客三个栏目（posts 下的 ai、points、notes）和每日精选单页（daily 的每个 stream）。
# 首页、列表页、标签页、归档页、搜索页一律不进索引。
# 栏目和 stream 都逐个列出：栏目与 content/posts/ 下的目录、hugo.toml 的菜单一致
# （tests/test_sections.py 核对），stream 与 data/publish_rules.toml 的 daily.streams 一致
# （tests/test_build.py 核对）。不写 posts/*/* 或 daily/*/*：那会匹配 .../page/N/ 这类分页列表页。
# Pagefind 默认已跳过 nav、header、footer；这里再把索引根限定为 PaperMod
# 单页模板的 <article class="post-single">，并排除其中的面包屑、阅读时间和
# 作者等元信息、页脚标签与上下篇导航。
force_language: zh-cn
glob: "{posts/ai/*,posts/points/*,posts/notes/*,daily/digest/*,daily/points/*}/index.html"
root_selector: "article.post-single"
exclude_selectors:
  - ".breadcrumbs"
  - ".post-meta"
  - ".post-footer"
```

- [ ] **Step 6: 运行新测试，确认通过**

Run: `$PY -m unittest -v tests.test_sections`
Expected: PASS（全部）。

- [ ] **Step 7: 跟随搬家改现有测试**

`tests/support.py`，`add_more_content` 里那一行改为：

```python
    (site / "content" / "posts" / "notes" / "zz-regression-extra.md").write_text(EXTRA_POST, encoding="utf-8")
```

`tests/test_t09_site.py`：

- `test_expected_files` 的 `need` 列表在 `"posts/index.html",` 后加 `"posts/ai/index.html", "posts/points/index.html", "posts/notes/index.html",`。
- `test_migrated_posts_have_pages` 改为 `self.assertTrue((self.out / "posts" / "notes" / slug / "index.html").is_file(), slug)`。
- `test_home_info_and_posts_link` 整个换成：

```python
    def test_home_info_and_section_links(self):
        html = self.read("index.html")
        self.assertIn("home-info", html)
        base = re.escape(support.base_url().rstrip("/"))
        for sec in ("ai", "points", "notes"):
            self.assertRegex(html, r'href="(?:%s)?/posts/%s/?"' % (base, sec))
```

- `test_ui_strings_chinese` 里的 `"posts/%s/index.html"` 改为 `"posts/notes/%s/index.html"`。
- `test_menu_entries_present` 的元组改为 `("AI", "里程点数", "随想", "归档", "标签", "搜索")`。
- 断言菜单名列表的那处（`cfg["menus"]["main"]`）期望值改为 `["AI", "里程点数", "随想", "归档", "标签", "搜索"]`。

`tests/test_build.py`：

- `test_alias_redirects` 的两个目标改为 `"/posts/notes/the_moon_and_sixpense/"`、`"/posts/notes/working-first-5-years-md/"`。
- `test_more_marker_cuts_list_summary` 里 `support.section_list_html(self.out, "posts")` 改为 `support.section_list_html(self.out, "posts/notes")`。

`tests/test_t10_templates.py`：

- `test_alias_redirects` 的两个目标同上改成 `/posts/notes/...`。
- `test_list_summary_stops_at_more` 里 `section_list_html(self.out, "posts")` 改为 `section_list_html(self.out, "posts/notes")`。

`tests/test_repo_static.py`（`MigratedPostsTest`）：

- `test_migrated_posts_present` 里 `support.ROOT / "content" / "posts"` 改为 `support.ROOT / "content" / "posts" / "notes"`。
- `test_front_matter_and_body` 里读文件的路径同样加 `/ "notes"`。

`tests/test_t04_migration.py`：

- `load()` 里的路径改为 `ROOT / "content" / "posts" / "notes" / (name + ".md")`。
- `TestPostsSet.test_migrated_posts_present` 的路径同样加 `/ "notes"`。
- `TestPostsSet.test_migrated_posts_tracked` 的期望改为 `"content/posts/notes/%s.md" % name`。

`tests/history_t04_migration.py` 第 20 行附近读新文件的路径同样加 `/ "notes"`。

- [ ] **Step 8: 跑全量测试**

Run: `make test TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5`
Expected: `OK`。有失败就逐个看：凡是因为文章换了目录或菜单换了名字而失败的，按 Step 7 的同样方式改断言里的路径或名字；其他失败停下来上报，不改断言去迁就。

再手动跑一次依赖历史的核对：

Run: `$PY -m tests.history_t04_migration`
Expected: `OK`。

- [ ] **Step 9: 提交**

```bash
git add content/posts hugo.toml pagefind.yml tests/
git commit -m "栏目：AI、里程点数、随想三个栏目，读书笔记移入随想，菜单与搜索范围跟随

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: 栏目标签

**Files:**
- Create: `layouts/_partials/section_label.html`
- Create: `layouts/_partials/post_meta.html`（`themes/PaperMod/layouts/_partials/post_meta.html` 的副本，多一行）
- Create: `tests/test_theme_overrides.py`
- Modify: `tests/test_sections.py`（`BuiltSectionsTest` 加三个测试）

**Interfaces:**
- Consumes: Task 1 的 `FIXTURES`、`SECTION_TITLES`、`BuiltSectionsTest`。
- Produces: `tests/test_theme_overrides.py` 的 `OVERRIDES` 字典（副本路径 → 插入行列表），Task 3 往里加 `single.html`。

- [ ] **Step 1: 写会失败的测试**

在 `tests/test_sections.py` 的 `BuiltSectionsTest` 末尾加：

```python
    def test_article_page_shows_section(self):
        for sec, (slug, _) in FIXTURES.items():
            html = self.read("posts/%s/%s/index.html" % (sec, slug))
            meta = re.search(r'<div class="post-meta">(.*?)</div>', html, re.S).group(1)
            self.assertIn('<span class="post-section">%s</span>' % SECTION_TITLES[sec], meta)

    def test_list_entries_show_section(self):
        html = support.section_list_html(self.out, "")
        for sec, (_, title) in FIXTURES.items():
            i = html.index(title)
            entry = html[i:html.index("</article>", i)]
            self.assertIn('<span class="post-section">%s</span>' % SECTION_TITLES[sec], entry)

    def test_section_label_before_date(self):
        html = self.read("posts/ai/fixture-ai/index.html")
        self.assertLess(html.index('class="post-section"'), html.index("<span title="))
```

新建 `tests/test_theme_overrides.py`：

```python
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
```

- [ ] **Step 2: 运行，确认失败**

Run: `$PY -m unittest -v tests.test_sections tests.test_theme_overrides`
Expected: FAIL。三个新的 `BuiltSectionsTest` 测试找不到 `post-section`；`test_copies_equal_theme_minus_insertions` 报 `FileNotFoundError`；`test_every_same_named_file_is_registered` 少了 `_partials/post_meta.html`。

- [ ] **Step 3: 写 `layouts/_partials/section_label.html`**

```html
{{- /*
  栏目名：posts 下某个栏目里的文章，输出 <span class="post-section">栏目名</span>；其他页面什么都不输出。
  由 post_meta.html 放在日期前面，列表条目和文章页都会显示。
*/ -}}
{{- if and .IsPage (eq .Section "posts") -}}
  {{- with .CurrentSection -}}
    {{- if not (.Eq .FirstSection) -}}
      <span class="post-section">{{ .Title }}</span>
    {{- end -}}
  {{- end -}}
{{- end -}}
```

- [ ] **Step 4: 复制 `post_meta.html` 并插入一行**

```bash
cp themes/PaperMod/layouts/_partials/post_meta.html layouts/_partials/post_meta.html
sed -i '1a {{- with partial "section_label.html" . }}{{ $meta = $meta | append (printf "%s" .) }}{{ end }}' layouts/_partials/post_meta.html
head -3 layouts/_partials/post_meta.html
```

Expected: 第 1 行是 `{{- $meta := slice }}`，第 2 行是插入行，第 3 行是空行。

- [ ] **Step 5: 运行，确认通过**

Run: `$PY -m unittest -v tests.test_sections tests.test_theme_overrides`
Expected: PASS。

如果 Hugo 报 `.Eq` 或 `.FirstSection` 不存在：查固定版本的 Hugo 文档（Page 方法），换成等价写法，仍然只在 `section_label.html` 里改；`post_meta.html` 的插入行不变。

- [ ] **Step 6: 跑全量测试**

Run: `make test TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5`
Expected: `OK`。

- [ ] **Step 7: 提交**

```bash
git add layouts/_partials/section_label.html layouts/_partials/post_meta.html tests/test_sections.py tests/test_theme_overrides.py
git commit -m "栏目标签：文章页与列表条目在日期前显示所属栏目

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: 原文框与 `sources` 校验

**Files:**
- Create: `layouts/_partials/sources_box.html`
- Create: `layouts/single.html`（`themes/PaperMod/layouts/single.html` 的副本，多一行）
- Create: `assets/css/extended/sources.css`
- Create: `tests/test_sources.py`
- Modify: `tests/test_theme_overrides.py`（`OVERRIDES` 加 `single.html`）

**Interfaces:**
- Consumes: Task 2 的 `OVERRIDES`。
- Produces: front matter 键 `sources`（列表，每项 `name`、`title`、`url`），渲染为 `<aside class="post-sources">`。Task 4 的文章模板里有它的注释示例。

- [ ] **Step 1: 写会失败的测试 `tests/test_sources.py`**

```python
"""转载解读：front matter 的 sources 渲染成文章顶部的原文框；写错时构建失败，报错有文件路径、没有字段值。"""
import re
import tempfile
import unittest
from pathlib import Path

from tests import support

GOOD = '''---
title: "虚构的酒店促销解读"
date: 2026-12-01 08:00:00
sources:
  - name: "虚构点数博客"
    title: "Fictional Hotel Promo"
    url: "https://example.com/fictional/hotel-promo"
  - name: "虚构航空新闻"
    title: "Fictional Airline Update"
    url: "http://example.org/fictional/airline"
---

虚构正文，只用于原文框测试。
'''

PLAIN = '''---
title: "虚构的无出处文章"
date: 2026-12-01 09:00:00
---

虚构正文，没有 sources。
'''

SECRET = "虚构机密值甲乙丙"
BAD_PATH = "content/posts/points/bad-sources.md"
BAD_CASES = {
    "missing_url": 'sources:\n  - name: "%s"\n    title: "虚构标题"\n' % SECRET,
    "bad_scheme": 'sources:\n  - name: "虚构站"\n    title: "%s"\n    url: "ftp://example.com/x"\n' % SECRET,
    "not_a_list": 'sources: "%s"\n' % SECRET,
    "item_not_mapping": 'sources:\n  - "%s"\n' % SECRET,
    "empty_name": 'sources:\n  - name: ""\n    title: "%s"\n    url: "https://example.com/x"\n' % SECRET,
}


def _bad(sources_yaml):
    return '---\ntitle: "虚构坏出处"\ndate: 2026-12-01 10:00:00\n%s---\n\n虚构正文。\n' % sources_yaml


def _build_with(files):
    """Copy the site, write files into the copy, build. Returns (tempdir, proc, out)."""
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    site = support.copy_site(root / "site")
    for rel, text in files.items():
        (site / rel).write_text(text, encoding="utf-8")
    return tmp, support.build(site, root / "out"), root / "out"


class SourcesBoxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp, cls.proc, cls.out = _build_with({
            "content/posts/points/with-sources.md": GOOD,
            "content/posts/points/no-sources.md": PLAIN,
        })
        cls.addClassCleanup(tmp.cleanup)
        assert cls.proc.returncode == 0, cls.proc.stderr[-2000:]

    def read(self, rel):
        return (self.out / rel).read_text(encoding="utf-8")

    def test_build_log_clean(self):
        log = self.proc.stdout + self.proc.stderr
        self.assertNotIn("WARN", log)
        self.assertNotIn("deprecated", log)

    def test_box_lists_every_source(self):
        html = self.read("posts/points/with-sources/index.html")
        box = re.search(r'<aside class="post-sources".*?</aside>', html, re.S).group(0)
        self.assertIn("原文", box)
        for name, title, url in (
                ("虚构点数博客", "Fictional Hotel Promo", "https://example.com/fictional/hotel-promo"),
                ("虚构航空新闻", "Fictional Airline Update", "http://example.org/fictional/airline")):
            self.assertIn(name, box)
            self.assertRegex(box, r'<a href="%s"[^>]*>%s</a>' % (re.escape(url), re.escape(title)))

    def test_box_sits_between_header_and_content(self):
        html = self.read("posts/points/with-sources/index.html")
        box = html.index('<aside class="post-sources"')
        self.assertLess(html.index('<header class="post-header">'), box)
        self.assertLess(box, html.index('<div class="post-content'))

    def test_no_box_without_sources(self):
        self.assertNotIn("post-sources", self.read("posts/points/no-sources/index.html"))


class BadSourcesFailBuildTest(unittest.TestCase):
    def test_each_bad_case(self):
        for name, yaml in BAD_CASES.items():
            with self.subTest(case=name):
                tmp, proc, _ = _build_with({BAD_PATH: _bad(yaml)})
                self.addCleanup(tmp.cleanup)
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(BAD_PATH, proc.stderr)
                self.assertIn("sources", proc.stderr)
                self.assertNotIn(SECRET, proc.stdout + proc.stderr)
```

在 `tests/test_theme_overrides.py` 的 `OVERRIDES` 里加一项：

```python
    "single.html": [
        '  {{- partial "sources_box.html" . }}',
    ],
```

- [ ] **Step 2: 运行，确认失败**

Run: `$PY -m unittest -v tests.test_sources tests.test_theme_overrides`
Expected: FAIL。`test_box_lists_every_source` 找不到 `post-sources`（`AttributeError: 'NoneType'`）；`BadSourcesFailBuildTest` 各例构建成功（返回码 0）；`test_copies_equal_theme_minus_insertions` 的 `single.html` 子测试报 `FileNotFoundError`。

如果 `SourcesBoxTest` 在 setUpClass 就构建失败、报错来自 `privacy_gate`：停下来上报，不改闸门和规则文件（设计稿 §12）。

- [ ] **Step 3: 写 `layouts/_partials/sources_box.html`**

```html
{{- /*
  转载解读的原文框，放在文章头部之后、正文之前（由 layouts/single.html 调用）。
  front matter 的 sources 是列表，每项必须有非空的 name、title（文字），
  以及以 http:// 或 https:// 开头的 url。写错时 errorf 让构建失败。
  报错只写文件路径、项号和键名，不写字段值。
*/ -}}
{{- $path := .RelPermalink -}}
{{- with .File }}{{ $path = path.Join "content" .Path }}{{ end -}}
{{- with .Params.sources -}}
  {{- if not (reflect.IsSlice .) -}}
    {{- errorf "sources: not a list in %s" $path -}}
  {{- else -}}
<aside class="post-sources" aria-label="原文">
  <span class="post-sources-label">原文</span>
  <ul>
    {{- range $i, $s := . }}
      {{- if not (reflect.IsMap $s) -}}
        {{- errorf "sources: item %d is not a mapping in %s" $i $path -}}
      {{- else -}}
        {{- range slice "name" "title" "url" -}}
          {{- $v := index $s . -}}
          {{- if not (and $v (eq (printf "%T" $v) "string")) -}}
            {{- errorf "sources: item %d key %q missing or not text in %s" $i . $path -}}
          {{- end -}}
        {{- end -}}
        {{- $url := printf "%v" (index $s "url") -}}
        {{- if not (or (hasPrefix $url "https://") (hasPrefix $url "http://")) -}}
          {{- errorf "sources: item %d key \"url\" must start with http:// or https:// in %s" $i $path -}}
        {{- end }}
    <li>{{ index $s "name" }}：<a href="{{ $url }}" rel="noopener">{{ index $s "title" }}</a></li>
      {{- end -}}
    {{- end }}
  </ul>
</aside>
  {{- end -}}
{{- end -}}
```

- [ ] **Step 4: 复制 `single.html` 并插入一行**

```bash
cp themes/PaperMod/layouts/single.html layouts/single.html
sed -i '0,/^  <\/header>$/s//  <\/header>\n  {{- partial "sources_box.html" . }}/' layouts/single.html
grep -n -A1 '^  </header>$' layouts/single.html
```

Expected: `</header>` 那一行下面紧跟 `  {{- partial "sources_box.html" . }}`，全文件只有这一处。

- [ ] **Step 5: 写样式 `assets/css/extended/sources.css`**

```css
/* 转载解读的原文框（layouts/_partials/sources_box.html）。颜色用 PaperMod 的主题变量，深浅色模式都适用。 */
.post-sources {
  margin: 0 0 var(--gap);
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  font-size: 14px;
  color: var(--secondary);
}

.post-sources-label {
  font-weight: 600;
  color: var(--primary);
}

.post-sources ul {
  margin: 4px 0 0;
  padding-inline-start: 18px;
}

.post-sources a {
  color: var(--primary);
  text-decoration: underline;
}
```

- [ ] **Step 6: 运行，确认通过**

Run: `$PY -m unittest -v tests.test_sources tests.test_theme_overrides`
Expected: PASS。

- [ ] **Step 7: 跑全量测试**

Run: `make test TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5`
Expected: `OK`。

- [ ] **Step 8: 提交**

```bash
git add layouts/_partials/sources_box.html layouts/single.html assets/css/extended/sources.css tests/test_sources.py tests/test_theme_overrides.py
git commit -m "转载解读：sources 渲染为文章顶部的原文框，写错时构建失败

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: `make new`

**Files:**
- Create: `scripts/new_post.py`
- Modify: `Makefile`
- Test: `tests/test_new_post.py`

**Interfaces:**
- Consumes: Task 1 的栏目目录（`content/posts/<栏目>/_index.md` 存在即为栏目）；Task 3 的 `sources` 格式。
- Produces: `python3 scripts/new_post.py <栏目> <文件名>`：成功时退出码 0、标准输出打印新文件相对路径；参数错误退出码 2；文件已存在退出码 1。`make new SECTION=<栏目> SLUG=<文件名>`。

- [ ] **Step 1: 写会失败的测试 `tests/test_new_post.py`**

```python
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
```

- [ ] **Step 2: 运行，确认失败**

Run: `$PY -m unittest -v tests.test_new_post`
Expected: FAIL。脚本不存在，返回码 2（`can't open file`），`test_creates_draft_dated_today` 等断言失败；`test_make_target` 报 `No rule to make target 'new'`。

- [ ] **Step 3: 写 `scripts/new_post.py`**

```python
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
```

- [ ] **Step 4: 加 Makefile 目标**

`.PHONY` 行加上 `new`：

```make
.PHONY: tools check build test verify-pins serve preview clean new
```

在 `check:` 目标之前加：

```make
new:
	python3 scripts/new_post.py "$(SECTION)" "$(SLUG)"
```

（行首是制表符。）

- [ ] **Step 5: 运行，确认通过**

Run: `$PY -m unittest -v tests.test_new_post`
Expected: PASS。

- [ ] **Step 6: 跑全量测试**

Run: `make test TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5`
Expected: `OK`。

- [ ] **Step 7: 提交**

```bash
git add scripts/new_post.py Makefile tests/test_new_post.py
git commit -m "make new：在栏目下生成文章草稿

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: 首页简介与文档

**Files:**
- Modify: `hugo.toml`（`homeInfoParams.Content`）
- Modify: `README.md`（开头介绍、项目命令表、新增「写文章」一节、上线前待办）
- Modify: `CLAUDE.md`（新增「写文章」一节、项目命令）
- Modify: `tests/test_docs.py`、`tests/test_t15_docs.py`

**Interfaces:**
- Consumes: Task 1 到 4 的栏目目录、`sources`、`make new`。

- [ ] **Step 1: 改测试（先失败）**

`tests/test_docs.py`：把 `test_todo_placeholder_matches_site_config` 整个换成：

```python
    def test_home_intro_replaced(self):
        import tomllib
        placeholder = "（个人简介待用户填写）"
        content = tomllib.loads(read("hugo.toml"))["params"]["homeInfoParams"]["Content"]
        self.assertTrue(content.strip())
        self.assertNotEqual(content, placeholder)
        self.assertNotIn(placeholder, self.text)
        self.assertNotIn("替换首页简介占位文案", self.text)
```

并在文件末尾加：

```python
class WritingDocsTest(unittest.TestCase):
    def test_readme_writing_section(self):
        sec = read("README.md").split("## 写文章")[1].split("\n## ")[0]
        for kw in ("content/posts/ai/", "content/posts/points/", "content/posts/notes/",
                   "make new SECTION=", "draft", "sources", "pagefind.yml", "homeInfoParams"):
            self.assertIn(kw, sec)

    def test_claude_md_writing_rules(self):
        text = read("CLAUDE.md")
        sec = text.split("## 写文章")[1].split("\n## ")[0]
        for kw in ("content/posts/", "make new", "不整段翻译原文", "不搬运原文的图片", "sources"):
            self.assertIn(kw, sec)
```

`tests/test_t15_docs.py` 的 `test_todo_list_items`：删掉 `self.assertIn("替换首页简介占位文案", s)` 这一行，其余不动。

- [ ] **Step 2: 运行，确认失败**

Run: `$PY -m unittest -v tests.test_docs`
Expected: FAIL。`test_home_intro_replaced`（还是占位文字）、`test_readme_writing_section`（`IndexError`，没有「写文章」一节）、`test_claude_md_writing_rules`（同上）。

- [ ] **Step 3: 改首页简介**

`hugo.toml`：

```toml
  [params.homeInfoParams]
    Title = "墨问黑白"
    Content = "写 AI 工具的实际用法，信用卡、酒店和机票的里程点数玩法，还有一些个人思考。"
```

- [ ] **Step 4: 改 `README.md`**

第 4 行（「站内有两篇读书笔记……」）换成：

```markdown
站内文章分「AI」「里程点数」「随想」三个栏目，写法见下文「写文章」。
另有「每日精选」机制：由另一个仓库的导出脚本生成 `content/daily/` 下的文章，内容格式见 [`docs/daily-contract.md`](docs/daily-contract.md)；目前没有内容，也不在菜单里。
```

「项目命令」表格在 `make check` 那一行之前加一行：

```markdown
| `make new SECTION=<栏目> SLUG=<文件名>` | 新建一篇文章草稿，见「写文章」 |
```

在「## 隐私检查」之前插入新的一节（注意其中的 yaml 代码块）：

~~~~markdown
## 写文章

文章按栏目放在 `content/posts/` 下，目录就是栏目，网址是 `/posts/<栏目>/<文件名>/`：

| 目录 | 栏目 | 写什么 |
|---|---|---|
| `content/posts/ai/` | AI | AI 工具、用法和观察 |
| `content/posts/points/` | 里程点数 | 信用卡、酒店、机票的玩法，以及好文章的转载解读 |
| `content/posts/notes/` | 随想 | 个人思考、读书笔记 |

新建一篇：`make new SECTION=points SLUG=hotel-winter-promo`。生成的文件是草稿（`draft: true`），日期是当天；写完把 `draft` 改成 `false` 再提交。草稿不会出现在网站上，但文件在公开仓库里，推送后任何人都能看到。

文件名只用小写英文字母、数字、连字符和下划线，以字母或数字开头，不能叫 `index` 或 `page`。每篇文章只属于一个栏目，跨栏目的主题用 `tags`。

### 转载解读

基于别人的文章写的，在 front matter 里填 `sources`，文章顶部会显示「原文」框：

```yaml
sources:
  - name: "站名"
    title: "原文标题"
    url: "https://example.com/original-article"
```

每一项的 `name`、`title`、`url` 都必填，`url` 以 `http://` 或 `https://` 开头；写错时构建失败。

写法：

- 写摘要和自己的解读：对中文读者意味着什么、怎么操作、有什么坑；
- 不整段翻译原文；
- 不搬运原文的图片；
- 凡是基于别人的文章写的，都填 `sources`。

### 加栏目和改首页简介

加一个栏目要改三处，测试会核对它们一致：`content/posts/<栏目>/_index.md`（栏目名和一句简介）、`hugo.toml` 的 `[[menus.main]]`、`pagefind.yml` 的 `glob`。

首页简介在 `hugo.toml` 的 `homeInfoParams.Content`。
~~~~

「## 上线前待办」里删掉第一条（`- [ ] 替换首页简介占位文案：……`），其余不动。

- [ ] **Step 5: 改 `CLAUDE.md`**

在「## 项目命令（仓库根目录）」之前插入：

```markdown
## 写文章

- 文章放在 `content/posts/<栏目>/`，栏目是 `ai`、`points`、`notes`，目录决定栏目；新建用 `make new SECTION=<栏目> SLUG=<文件名>`。加栏目要同时改 `content/posts/<栏目>/_index.md`、`hugo.toml` 的菜单和 `pagefind.yml` 的 `glob`。
- 帮用户起草转载解读时：写摘要和自己的解读（对中文读者意味着什么、怎么操作、有什么坑）；不整段翻译原文；不搬运原文的图片；凡是基于别人的文章写的，都填 front matter 的 `sources`。

```

「## 项目命令（仓库根目录）」列表在「- 构建」之前加一行：

```markdown
- 新建文章：`make new SECTION=<栏目> SLUG=<文件名>`
```

「## 铁律」保持 9 条，不改。

- [ ] **Step 6: 运行，确认通过**

Run: `$PY -m unittest -v tests.test_docs tests.test_t15_docs`
Expected: PASS。

- [ ] **Step 7: 跑全量测试并构建**

Run: `make test TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5`
Expected: `OK`。

Run: `make build TOOLS_DIR=$TOOLS_DIR 2>&1 | tail -5 && git status --short`
Expected: 构建成功；`git status` 里只有本任务改的文件（`public/` 在 `.gitignore` 里）。

- [ ] **Step 8: 提交**

```bash
git add hugo.toml README.md CLAUDE.md tests/test_docs.py tests/test_t15_docs.py
git commit -m "首页简介与写文章文档：栏目、make new、转载解读写法

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: 终检（领队做）

- [ ] `make check`、`make build TOOLS_DIR=$TOOLS_DIR`、`make test TOOLS_DIR=$TOOLS_DIR` 全部通过。
- [ ] `$PY -m tests.history_t04_migration` 通过。
- [ ] `$PY -m unittest -v tests.snapshot_acceptance`：预期失败（首页简介已不是占位文字、`content/posts/` 下多了 `_index.md`），README 已写明它在内容变化后会失败，不修。
- [ ] `git diff run/2026-11-19-hugo-migration/integration --stat -- themes/ data/ scripts/check_site.py layouts/_partials/privacy_gate.html layouts/_partials/extend_head.html content/daily docs/daily-contract.md` 输出为空。
- [ ] `make preview TOOLS_DIR=$TOOLS_DIR` 后看一眼：首页、三个栏目页、一篇带 `sources` 的临时文章（看完删掉，不提交）、搜索。

### Task 7: 上线（不在本计划内执行）

按设计稿 §9、§10，每一步对外生效，领队逐项问用户后再做：合并进 `hexo` 并推送；Settings → Pages 来源改为 GitHub Actions；`github-pages` 环境只允许 `hexo`；看首次 Actions 运行；之后再切 `blackwhiteink.com`。
