"""T13: 在 Node 里加载 Pagefind 浏览器包，证明中文查询能命中预期页面。"""
import functools
import http.server
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from tests import support

FIXTURE = support.ROOT / "tests" / "fixtures" / "daily" / "valid" / "content"
SMOKE = support.ROOT / "tests" / "search_smoke.mjs"
MIN_NODE = 18


def find_node(path=None):
    """返回 node 路径；找不到或版本低于 18 时抛 AssertionError（测试失败，不跳过）。"""
    node = shutil.which("node", path=path)
    if not node:
        raise AssertionError("PATH 里找不到 node（搜索冒烟测试需要 Node %d+）" % MIN_NODE)
    proc = subprocess.run([node, "--version"], capture_output=True, text=True)
    m = re.match(r"v(\d+)\.", proc.stdout.strip())
    if proc.returncode != 0 or not m:
        raise AssertionError("无法读取 node 版本")
    if int(m.group(1)) < MIN_NODE:
        raise AssertionError("node 版本 %s 低于 %d" % (proc.stdout.strip(), MIN_NODE))
    return node


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def run_queries(node, root, queries, tmp):
    """在 root 上起本地 http 服务，用 node 跑查询，返回结果字典。"""
    handler = functools.partial(_Quiet, directory=str(root))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        qf, of = Path(tmp) / "q.json", Path(tmp) / "o.json"
        qf.write_text(json.dumps(queries, ensure_ascii=False), encoding="utf-8")
        url = "http://127.0.0.1:%d/" % srv.server_address[1]
        proc = subprocess.run([node, str(SMOKE), url, str(qf), str(of)],
                              capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise AssertionError("search_smoke 失败: %s" % proc.stderr[-1500:])
        return json.loads(of.read_text(encoding="utf-8"))
    finally:
        srv.shutdown()
        srv.server_close()


def build_indexed(root):
    """真实内容 + valid 夹具 -> 构建 -> Pagefind；返回已索引的产物目录。"""
    site = support.copy_site(root / "site")
    shutil.copytree(FIXTURE, site / "content", dirs_exist_ok=True)
    out = root / "out"
    proc = support.build(site, out)
    assert proc.returncode == 0, proc.stderr[-2000:]
    pf = subprocess.run(support.pagefind_cmd() + ["--site", str(out)],
                        cwd=str(site), capture_output=True, text=True)
    assert pf.returncode == 0, pf.stderr[-2000:]
    return out


class SearchSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        node = find_node()
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out = build_indexed(root)
        cls.res = run_queries(node, out, [
            "出口管制", "月亮与六便士", "zzqxjkvw", "龘龘龘"], root)

    def test_export_control_hits_digest(self):
        self.assertIn("/daily/digest/2026-11-18/", self.res["出口管制"]["urls"])

    def test_moon_hits_migrated_post(self):
        urls = self.res["月亮与六便士"]["urls"]
        self.assertTrue(any("the_moon_and_sixpense" in u for u in urls), urls)

    def test_unknown_term_has_no_results(self):
        for q in ("zzqxjkvw", "龘龘龘"):
            self.assertEqual(self.res[q]["n"], 0, q)


class NodePrerequisite(unittest.TestCase):
    def test_missing_node_fails(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(AssertionError):
                find_node(empty)

    def test_old_node_fails(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "node"
            fake.write_text("#!/bin/sh\necho v16.20.0\n")
            fake.chmod(0o755)
            with self.assertRaises(AssertionError):
                find_node(d)

    def test_current_node_accepted(self):
        self.assertTrue(find_node())


class WorktreeClean(unittest.TestCase):
    def test_status_unchanged(self):
        def status():
            return subprocess.run(["git", "status", "--porcelain"], cwd=str(support.ROOT),
                                  capture_output=True, text=True).stdout
        before = status()
        with tempfile.TemporaryDirectory() as tmp:
            out = build_indexed(Path(tmp))
            run_queries(find_node(), out, ["出口管制"], tmp)
        self.assertEqual(before, status())


if __name__ == "__main__":
    unittest.main()
