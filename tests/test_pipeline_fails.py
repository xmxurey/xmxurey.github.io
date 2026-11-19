"""T12: `make build` 端到端（V11、V6(j) 的 make 部分）。

每例都在 copy_site 生成的站点副本上运行 `make -C <副本> build TOOLS_DIR=<仓库工具目录>`，
不写工作树。失败的构建在副本里不能留下 public.next/；没有成功构建过的副本里也不能有 public/。
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests import support

INVALID = support.ROOT / "tests" / "fixtures" / "daily" / "invalid"
PRIVATE = "与我相关"
# scripts/build.sh 自己打印的阶段标记（stdout）。用它们锁定顺序，不依赖第三方日志措辞。
STAGE_L3 = "build: L3 产物扫描"
STAGE_PAGEFIND = "build: Pagefind 建索引"

# minify 后的属性可能没有引号（T08 R1），所以引号一律可选。
EXTERNAL_RESOURCE_RES = [
    re.compile(r"<script\b[^>]*\ssrc\s*=\s*[\"']?https?:", re.I),
    re.compile(r"<img\b[^>]*\ssrc\s*=\s*[\"']?https?:", re.I),
    re.compile(r"<link\b[^>]*\shref\s*=\s*[\"']?https?:[^\s>]*\.(?:css|woff2?|ttf|otf)", re.I),
    re.compile(r"<link\b(?=[^>]*\srel\s*=\s*[\"']?stylesheet)[^>]*\shref\s*=\s*[\"']?https?:", re.I),
    re.compile(r"<(?:iframe|video|audio|embed|object)\b", re.I),
    re.compile(r"disqus|busuanzi", re.I),
]


def make_build(site, tools_dir=None, path_prefix=None):
    tools = tools_dir or support.tools_dir()
    env = support.make_env()
    if path_prefix:
        env["PATH"] = str(path_prefix) + os.pathsep + env["PATH"]
    return subprocess.run(["make", "-s", "-C", str(site), "build", "TOOLS_DIR=%s" % tools],
                          capture_output=True, text=True, env=env)


def snapshot(directory):
    """相对路径 -> 字节内容，用来断言目录原样保留。"""
    return {p.relative_to(directory).as_posix(): p.read_bytes()
            for p in sorted(Path(directory).rglob("*")) if p.is_file()}


def expected_rule_id(case_name):
    if case_name.startswith("HEADING_LEVEL"):
        return "HEADING_LEVEL"
    return case_name.replace("__", ":")


class PipelineCase(unittest.TestCase):
    def setUp(self):
        support.hugo_bin()
        support.pagefind_cmd()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.site = support.copy_site(self.tmp / "site")
        self.assertFalse((self.site / "public").exists())

    def assertNoArtifacts(self, site=None):
        site = site or self.site
        self.assertFalse((site / "public").exists(), "副本里不应有 public/")
        self.assertFalse((site / "public.next").exists(), "副本里不应有 public.next/")

    def assertFailed(self, proc):
        self.assertNotEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])

    def assertBuilt(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stdout[-2000:] + proc.stderr[-2000:])

    def write(self, rel, text):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def rss_only_unlisted_post(self):
        # T11 的剩余漏洞：list: never 且没有 HTML 输出，L2 看不到。
        self.write("content/posts/rss-only.md",
                   '---\ntitle: "只有 RSS"\ndate: 2026-01-02\nbuild:\n  list: never\n'
                   'outputs: ["rss"]\n---\n\n这一段虚构的话%s。\n' % PRIVATE)


class Success(PipelineCase):
    # 验收 1
    def test_builds_public_with_pagefind_index(self):
        proc = make_build(self.site)
        self.assertBuilt(proc)
        self.assertTrue((self.site / "public" / "index.html").is_file())
        self.assertTrue((self.site / "public" / "pagefind" / "pagefind-entry.json").is_file())
        self.assertFalse((self.site / "public.next").exists())
        # 正对照：成功构建时两个阶段标记都出现，L3 在 Pagefind 之前。
        self.assertIn(STAGE_L3, proc.stdout)
        self.assertIn(STAGE_PAGEFIND, proc.stdout)
        self.assertLess(proc.stdout.index(STAGE_L3), proc.stdout.index(STAGE_PAGEFIND))

    # V7 对 make build 的 minify 产物（引号可能被去掉）
    def test_minified_output_has_no_external_resources(self):
        self.assertBuilt(make_build(self.site))
        public = self.site / "public"
        checked = 0
        for p in public.rglob("*"):
            if not p.is_file() or p.suffix not in (".html", ".xml"):
                continue
            if p.relative_to(public).parts[0] == "pagefind":
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            for pattern in EXTERNAL_RESOURCE_RES:
                self.assertIsNone(pattern.search(text), "%s %s" % (p, pattern.pattern))
            checked += 1
        self.assertGreater(checked, 10)

    def test_external_resource_patterns_match_unquoted_attributes(self):
        # 防止上面的断言因为写错正则而空转。
        for sample in ("<script src=https://x.test/a.js></script>",
                       '<script defer src="http://x.test/a.js"></script>',
                       "<img alt=x src=https://x.test/a.png>",
                       "<link rel=stylesheet href=https://x.test/a>",
                       "<link href=https://x.test/f.woff2 rel=preload>",
                       "<iframe src=/x>", "busuanzi"):
            self.assertTrue(any(p.search(sample) for p in EXTERNAL_RESOURCE_RES), sample)

    # 裁定 T08 R3 第 2 条：Hugo 0.170.1 不跟随 content/ 下的符号链接（文件与目录都不渲染），
    # 所以 L1 不扫目录链接不构成漏洞。这里锁住「链接进来的内容不出现在产物里」。
    def test_symlinked_content_is_not_published(self):
        outside = self.tmp / "outside"
        (outside / "dir").mkdir(parents=True)
        marker = "SYMLINKMARKER%s"
        (outside / "dir" / "linked.md").write_text(
            '---\ntitle: "目录链接"\n---\n\n%s\n' % (marker % "DIR"), encoding="utf-8")
        self.write("notcontent/file.md", '---\ntitle: "文件链接"\n---\n\n%s\n' % (marker % "FILE"))
        os.symlink(outside / "dir", self.site / "content" / "posts" / "dirlink")
        os.symlink("../../notcontent/file.md", self.site / "content" / "posts" / "filelink.md")
        self.assertBuilt(make_build(self.site))
        for p in (self.site / "public").rglob("*"):
            if p.is_file():
                self.assertNotIn(b"SYMLINKMARKER", p.read_bytes(), str(p))


class L1Fails(PipelineCase):
    # 验收 2：每个 invalid 夹具单独叠加到同一个副本上
    def test_each_invalid_fixture_fails_without_artifacts(self):
        cases = sorted(p for p in INVALID.iterdir() if p.is_dir())
        self.assertGreater(len(cases), 20)
        for case in cases:
            with self.subTest(case=case.name):
                added = [p.relative_to(case) for p in (case / "content").rglob("*") if p.is_file()]
                shutil.copytree(case / "content", self.site / "content", dirs_exist_ok=True)
                try:
                    proc = make_build(self.site)
                    self.assertFailed(proc)
                    self.assertIn(": " + expected_rule_id(case.name), proc.stderr)
                    self.assertNoArtifacts()
                finally:
                    for rel in added:
                        (self.site / rel).unlink()

    # 验收 4 第一句（V6(j) 的 make 部分）
    def test_unlisted_rss_only_post_fails(self):
        self.rss_only_unlisted_post()
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn("TEXT:self-relevant", proc.stderr)
        self.assertNoArtifacts()


class L3Fails(PipelineCase):
    # 验收 3：只有 L3 能看到的注入（不在 content/ 里，也不在页面参数和正文里）
    def check_l3_catches(self):
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn("TEXT:self-relevant", proc.stderr)
        self.assertNoArtifacts()
        self.assertFalse(any(self.site.rglob("pagefind-entry.json")))
        # L3 在 Pagefind 之前：L3 运行过、失败了，Pagefind 阶段根本没有开始。
        self.assertIn(STAGE_L3, proc.stdout)
        self.assertNotIn(STAGE_PAGEFIND, proc.stdout + proc.stderr)

    def test_partial_referenced_by_home(self):
        # PaperMod 的 footer.html 调用 extend_footer.html；项目原本没有这个 partial。
        self.assertFalse((self.site / "layouts" / "_partials" / "extend_footer.html").exists())
        self.write("layouts/_partials/extend_footer.html",
                   "{{- if .IsHome }}<p>虚构的%s</p>{{ end -}}\n" % PRIVATE)
        self.check_l3_catches()

    def test_static_text_file(self):
        self.write("static/x.txt", "虚构的%s\n" % PRIVATE)
        self.check_l3_catches()

    def test_static_text_file_with_other_suffix(self):
        # L3 decides text vs binary by content, not by a suffix list.
        self.write("static/js/x.js", "// 虚构的%s\n" % PRIVATE)
        self.check_l3_catches()

    def test_hugo_output_must_not_contain_pagefind_dir(self):
        # L3 跳过顶层 pagefind/（那是 Pagefind 的索引），而 Pagefind 不清空已有的 pagefind/。
        # 所以 Hugo 产物里出现 pagefind/（比如来自 static/pagefind/）就会绕过 L3，必须拒绝。
        self.write("static/pagefind/x.txt", "虚构的%s\n" % PRIVATE)
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn("pagefind/", proc.stderr)
        self.assertNoArtifacts()


class KeepsLastGoodPublic(PipelineCase):
    def setUp(self):
        super().setUp()
        self.assertBuilt(make_build(self.site))
        self.before = snapshot(self.site / "public")
        self.assertIn("pagefind/pagefind-entry.json", self.before)

    def assertPublicUnchanged(self):
        self.assertFalse((self.site / "public.next").exists(), "失败后不应留下 public.next/")
        self.assertEqual(snapshot(self.site / "public"), self.before)

    # 验收 4 第二句
    def test_failed_rebuild_keeps_previous_public(self):
        self.rss_only_unlisted_post()
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn("TEXT:self-relevant", proc.stderr)
        self.assertPublicUnchanged()

    # 裁定 T11 R3：L2 报错前 Hugo 已写出部分产物；失败后 public.next/ 必须不存在。
    # 站点配置的 cascade 不在 content/ 里，L1 看不到，只有 L2 拦得住。
    def test_l2_failure_leaves_no_partial_output(self):
        with open(self.site / "hugo.toml", "a", encoding="utf-8") as f:
            f.write("\n[[cascade]]\n  [cascade.params]\n    relevant_to_me = false\n")
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn('publish-gate: forbidden key "relevant_to_me"', proc.stderr)
        self.assertPublicUnchanged()

    def test_l3_failure_keeps_previous_public(self):
        self.write("static/x.txt", "虚构的%s\n" % PRIVATE)
        proc = make_build(self.site)
        self.assertFailed(proc)
        self.assertIn("TEXT:self-relevant", proc.stderr)
        self.assertPublicUnchanged()


class ToolMarkers(PipelineCase):
    """验收 5：工具标记与 versions.env / requirements.txt 不一致时，提示运行 make tools。"""

    def fake_tools(self):
        # 用符号链接指向真实工具，只改标记文件，不复制、不写仓库的工具目录。
        real = support.tools_dir()
        version = support.hugo_bin().parent.name
        tools = self.tmp / "tools"
        hugo_dir = tools / "hugo" / version
        hugo_dir.mkdir(parents=True)
        os.symlink(support.hugo_bin(), hugo_dir / "hugo")
        shutil.copy(support.hugo_bin().parent / ".verified-sha256", hugo_dir / ".verified-sha256")
        py_dir = tools / "py"
        py_dir.mkdir()
        for entry in (real / "py").iterdir():
            if entry.name != ".verified-requirements-sha256":
                os.symlink(entry, py_dir / entry.name)
        shutil.copy(real / "py" / ".verified-requirements-sha256", py_dir)
        return tools, hugo_dir / ".verified-sha256", py_dir / ".verified-requirements-sha256"

    def test_fake_tools_build_when_markers_match(self):
        tools, _, _ = self.fake_tools()
        self.assertBuilt(make_build(self.site, tools))

    def check_rejected(self, tools):
        proc = make_build(self.site, tools)
        self.assertFailed(proc)
        self.assertIn("make tools", proc.stderr)
        self.assertNotIn("publish-gate", proc.stderr)
        self.assertNoArtifacts()

    def test_wrong_hugo_marker(self):
        tools, hugo_marker, _ = self.fake_tools()
        hugo_marker.write_text("0" * 64 + "\n")
        self.check_rejected(tools)

    def test_missing_hugo_marker(self):
        tools, hugo_marker, _ = self.fake_tools()
        hugo_marker.unlink()
        self.check_rejected(tools)

    def test_wrong_python_tools_marker(self):
        tools, _, py_marker = self.fake_tools()
        py_marker.write_text("0" * 64 + "\n")
        self.check_rejected(tools)

    def test_missing_tools_dir(self):
        self.check_rejected(self.tmp / "no-such-tools")

    def test_stale_public_next_removed_when_markers_wrong(self):
        # A build killed earlier leaves public.next/; a tool-marker failure must still clear it.
        self.write("public.next/stale.txt", "x\n")
        tools, hugo_marker, _ = self.fake_tools()
        hugo_marker.write_text("0" * 64 + "\n")
        self.check_rejected(tools)

    def test_hugo_reporting_longer_version_rejected(self):
        tools, _, _ = self.fake_tools()
        hugo = tools / "hugo" / support.hugo_bin().parent.name / "hugo"
        hugo.unlink()
        hugo.write_text("#!/bin/sh\necho 'hugo v%s0-fake+extended linux/amd64'\n"
                        % support.hugo_bin().parent.name)
        hugo.chmod(0o755)
        self.check_rejected(tools)

    def test_failing_sha256sum_is_reported(self):
        fake_bin = self.tmp / "bin"
        fake_bin.mkdir()
        (fake_bin / "sha256sum").write_text("#!/bin/sh\nexit 1\n")
        (fake_bin / "sha256sum").chmod(0o755)
        proc = make_build(self.site, path_prefix=fake_bin)
        self.assertFailed(proc)
        self.assertIn("无法计算", proc.stderr)
        self.assertNoArtifacts()


if __name__ == "__main__":
    unittest.main()
