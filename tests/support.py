"""Shared test support: locate pinned tools, copy the site, build into temp dirs."""
import datetime
import json
import os
import shutil
import subprocess
import tomllib
import zoneinfo
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_IGNORED = ("public", "public.next", "resources", ".tools", ".git", "__pycache__")


# What an outer `make test` hands its children.  MAKEFLAGS carries command-line variables
# such as TOOLS_DIR=/x, which beat both the environment and a nested make's defaults.
_OUTER_MAKE = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "TOOLS_DIR")


def make_env(**overrides) -> dict:
    """Environment for a test's `make` (or make-driven) subprocess: os.environ without the
    outer make's state, plus `overrides` (a value of None removes the key).  The one exit
    point for this: every helper that starts make uses it."""
    env = {k: v for k, v in os.environ.items() if k not in _OUTER_MAKE}
    for k, v in overrides.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return env


def _versions():
    out = {}
    for line in (ROOT / "tools" / "versions.env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def tools_dir() -> Path:
    p = Path(os.environ.get("TOOLS_DIR") or ".tools")
    return p if p.is_absolute() else ROOT / p


def hugo_bin() -> Path:
    path = tools_dir() / "hugo" / _versions()["HUGO_VERSION"] / "hugo"
    if not (path.is_file() and os.access(path, os.X_OK)):
        raise AssertionError("找不到 Hugo: %s，请先运行 make tools" % path)
    return path


def pagefind_cmd() -> list:
    py = tools_dir() / "py" / "bin" / "python"
    if not (py.is_file() and os.access(py, os.X_OK)):
        raise AssertionError("找不到 Python 工具环境: %s，请先运行 make tools" % py)
    probe = subprocess.run([str(py), "-m", "pagefind", "--version"],
                           capture_output=True, text=True)
    if probe.returncode != 0:
        last = (probe.stderr.strip().splitlines() or ["（stderr 为空）"])[-1]
        raise AssertionError("pagefind 无法运行（%s -m pagefind --version 退出码 %d：%s），"
                             "请先运行 make tools" % (py, probe.returncode, last))
    return [str(py), "-m", "pagefind"]


def copy_site(dst: Path) -> Path:
    dst = Path(dst)
    shutil.copytree(ROOT, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*_IGNORED))
    return dst


def build(site: Path, dest: Path, *args: str) -> subprocess.CompletedProcess:
    if Path(site).resolve() == ROOT:
        raise AssertionError("build() 不能以仓库根为源；先 copy_site")
    return subprocess.run(
        [str(hugo_bin()), "--source", str(site), "--destination", str(dest), *args],
        capture_output=True, text=True)


# ---------------------------------------------------------------- expectations from content
# Permanent tests must not pin today's data volume (how many posts, whether any daily
# article exists yet, the domain): the export script and the author keep adding content,
# and CI runs `make test` before every deploy.  Derive expectations from the site instead.

def site_config(site: Path = ROOT) -> dict:
    """The site's hugo.toml."""
    return tomllib.loads((Path(site) / "hugo.toml").read_text(encoding="utf-8"))


def base_url(site: Path = ROOT) -> str:
    return site_config(site)["baseURL"]


def rss_limit(site: Path = ROOT) -> int:
    return site_config(site)["services"]["rss"]["limit"]


def _front_matter(text: str) -> dict:
    """YAML (---), TOML (+++) or JSON ({) front matter; {} when there is none."""
    if text.startswith("{"):
        return json.JSONDecoder().raw_decode(text)[0]
    for fence, load in (("---", None), ("+++", tomllib.loads)):
        if text.startswith(fence + "\n"):
            head = text[len(fence) + 1:].split("\n" + fence + "\n", 1)[0]
            if load is None:
                import yaml  # test dependency; only needed for YAML front matter
                return yaml.safe_load(head) or {}
            return load(head)
    return {}


def _published(fm: dict, tz) -> bool:
    """Hugo's defaults: drafts and future-dated pages are not built."""
    if fm.get("draft") is True:
        return False
    when = fm.get("date")
    if isinstance(when, str):
        try:
            when = datetime.datetime.fromisoformat(when)
        except ValueError:
            return True
    if isinstance(when, datetime.date) and not isinstance(when, datetime.datetime):
        when = datetime.datetime.combine(when, datetime.time())
    if isinstance(when, datetime.datetime):
        if when.tzinfo is None:
            when = when.replace(tzinfo=tz)
        return when <= datetime.datetime.now(tz)
    return True


def published_articles(site: Path) -> dict:
    """Content paths of the article pages Hugo will publish, by kind.

    'posts': pages under content/posts/ (a leaf bundle counts once, by its index.md);
    'daily': content/daily/<stream>/*.md.  Section files (_index.md), drafts and
    future-dated pages are left out.
    """
    content = Path(site) / "content"
    tz = zoneinfo.ZoneInfo(site_config(site).get("timeZone", "UTC"))
    posts = []
    for p in sorted((content / "posts").rglob("*.md")):
        if p.name == "_index.md" or (p.name != "index.md" and (p.parent / "index.md").is_file()):
            continue
        posts.append(p)
    daily = [p for p in sorted((content / "daily").glob("*/*.md")) if p.name != "_index.md"]
    keep = lambda ps: [p.relative_to(site).as_posix() for p in ps
                       if _published(_front_matter(p.read_text(encoding="utf-8")), tz)]
    return {"posts": keep(posts), "daily": keep(daily)}


# One extra blog post and one extra valid daily article, written into a site copy, so that
# the suites below can re-run on more content than the repository has today.
EXTRA_POST = ("---\ntitle: \"回归用例：第三篇博客\"\ndate: 2020-01-02 08:00:00\n"
              "tags:\n  - 回归\n---\n\n虚构的回归测试正文，只为让博客多一篇。\n")
EXTRA_DAILY = ('{\n  "title": "虚构日报 · 2026-09-30",\n  "date": "2026-09-30",\n'
               '  "contract": 1,\n  "description": "示例数据，内容均为虚构"\n}\n\n'
               '## 虚构要闻\n\n### [虚构回归条目](https://example.com/fictional/regression)\n\n'
               '虚构摘要，仅用于回归测试。\n')


def section_list_html(out: Path, section: str) -> str:
    """All pages of a section's paginated list, concatenated: an older post drops off the
    first page once newer ones are added, so never look at page 1 alone."""
    out = Path(out)
    pages = [out / section / "index.html"]
    pages += sorted((out / section / "page").glob("*/index.html"),
                    key=lambda p: int(p.parent.name))[1:]  # page/1/ redirects to page 1
    return "\n".join(p.read_text(encoding="utf-8") for p in pages)


def add_more_content(site: Path) -> None:
    """Add EXTRA_POST and EXTRA_DAILY to a site copy (never the repository itself)."""
    site = Path(site)
    if site.resolve() == ROOT:
        raise AssertionError("add_more_content() 只能写副本")
    (site / "content" / "posts" / "notes" / "zz-regression-extra.md").write_text(EXTRA_POST, encoding="utf-8")
    d = site / "content" / "daily" / "digest"
    d.mkdir(parents=True, exist_ok=True)
    (d / "2026-09-30.md").write_text(EXTRA_DAILY, encoding="utf-8")
