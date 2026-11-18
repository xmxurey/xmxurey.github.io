"""T13: 搜索冒烟（独立黑盒测试）：按任务书接口从外部调用 tests/search_smoke.mjs。"""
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
SCRIPT = support.ROOT / "tests" / "search_smoke.mjs"
TIMEOUT = 120
ABSENT = "鲸鱼火箭咖啡"


def _node():
    node = shutil.which("node")
    if not node:
        raise AssertionError("PATH 里找不到 node（仅测试用的前提，Node 18+）")
    out = subprocess.run([node, "--version"], capture_output=True, text=True,
                         timeout=30).stdout.strip()
    m = re.match(r"v(\d+)\.", out)
    if not m or int(m.group(1)) < 18:
        raise AssertionError("node 版本过低: %r，需要 18+" % out)
    return node


def _porcelain():
    return subprocess.run(["git", "status", "--porcelain"], cwd=str(support.ROOT),
                          capture_output=True, text=True, timeout=60).stdout


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class _Served:
    def __init__(self, directory):
        handler = functools.partial(_Quiet, directory=str(directory))
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return "http://127.0.0.1:%d/" % self.httpd.server_address[1]

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(10)


class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = _porcelain()
        cls.node = _node()
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        site = support.copy_site(root / "site")
        shutil.copytree(FIXTURE, site / "content", dirs_exist_ok=True)
        out = root / "out"
        proc = support.build(site, out)
        if proc.returncode != 0:
            raise AssertionError("hugo 构建失败: %s" % proc.stderr[-500:])
        pf = subprocess.run(support.pagefind_cmd() + ["--site", str(out)],
                            cwd=str(site), capture_output=True, text=True,
                            timeout=TIMEOUT)
        if pf.returncode != 0:
            raise AssertionError("pagefind 失败: %s" % pf.stderr[-500:])
        cls.out = out
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_smoke(self, queries, name="q"):
        qf = self.root / (name + ".json")
        of = self.root / (name + ".out.json")
        qf.write_text(json.dumps(queries, ensure_ascii=False), encoding="utf-8")
        with _Served(self.out) as url:
            proc = subprocess.run([self.node, str(SCRIPT), url, str(qf), str(of)],
                                  capture_output=True, text=True, timeout=TIMEOUT)
        self.assertEqual(proc.returncode, 0, "search_smoke 退出码非 0")
        return json.loads(of.read_text(encoding="utf-8"))

    def test_node_present_and_new_enough(self):
        self.assertTrue(_node())

    def test_export_control_hits_digest(self):
        res = self.run_smoke(["出口管制"])
        r = res["出口管制"]
        self.assertGreaterEqual(r["n"], 1)
        self.assertIn("/daily/digest/2026-11-18/", r["urls"])

    def test_moon_hits_migrated_post(self):
        res = self.run_smoke(["月亮与六便士"])
        urls = res["月亮与六便士"]["urls"]
        self.assertTrue(any("the_moon_and_sixpense" in u for u in urls), urls)

    def test_absent_term_zero(self):
        r = self.run_smoke([ABSENT])[ABSENT]
        self.assertEqual(r["n"], 0)
        self.assertEqual(list(r["urls"]), [])

    def test_multiple_queries_in_one_run(self):
        qs = ["出口管制", "月亮与六便士", ABSENT]
        res = self.run_smoke(qs, "multi")
        self.assertEqual(set(res), set(qs))
        for q in qs:
            self.assertEqual(set(res[q]) >= {"n", "urls", "top"}, True)
            self.assertEqual(res[q]["n"], len(res[q]["urls"]))

    def test_matches_do_not_cross_pages(self):
        # 出口管制只在 daily 夹具里；不应命中迁移文章
        urls = self.run_smoke(["出口管制"], "cross")["出口管制"]["urls"]
        self.assertFalse(any("the_moon_and_sixpense" in u for u in urls), urls)

    def test_nonzero_exit_on_bad_site(self):
        qf = self.root / "bad.json"
        qf.write_text(json.dumps(["x"]), encoding="utf-8")
        with _Served(self.root / "nonexistent-dir") as url:
            proc = subprocess.run([self.node, str(SCRIPT), url, str(qf),
                                   str(self.root / "bad.out.json")],
                                  capture_output=True, text=True, timeout=TIMEOUT)
        self.assertNotEqual(proc.returncode, 0)

    def test_git_status_unchanged(self):
        self.run_smoke(["出口管制"], "gs")
        self.assertEqual(self.before, _porcelain())


if __name__ == "__main__":
    unittest.main()
