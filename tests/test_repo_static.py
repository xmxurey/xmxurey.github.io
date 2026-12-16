"""Static repository checks: Hexo leftovers are gone, migrated posts are faithful,
the Pages workflow keeps its safety structure, tool versions agree, and the
documented single-module test invocation works."""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from tests import support

# sha256 of each post body: the original Hexo body with the single
# "<!-- more -->" rewritten to "<!--more-->" and nothing else changed.
EXPECTED_POSTS = {
    "the_moon_and_sixpense": {
        "title": "自在随心，笑傲江湖 —《月亮与六便士》 读后感",
        "date": "2018-12-11 12:30:00",
        "tags": ["读书笔记"],
        "aliases": ["/archives/7e676532.html"],
        "body_sha256": "72a9ad77c5b1f7c0f30520dcd06da19245c4f89f7874506f3cf296f90f00bf37",
    },
    "working-first-5-years-md": {
        "title": "工作前五年，决定你一生的财富",
        "date": "2019-06-28 00:42:10",
        "tags": ["读书笔记", "理财"],
        "aliases": ["/archives/8410.html"],
        "body_sha256": "5dcb9bdefeda76bfa3bd9b56186a6cdf3447ccd98cd7d7f8bc57bda99ca075e6",
    },
}


def tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=support.ROOT,
                         capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p]


def split_front_matter(text):
    assert text.startswith("---\n"), "缺少 front matter"
    head, sep, body = text[4:].partition("\n---\n")
    assert sep, "front matter 没有结束标记"
    return yaml.safe_load(head), body


class HexoLeftoversTest(unittest.TestCase):
    def test_no_hexo_paths_tracked(self):
        bad = [p for p in tracked_files()
               if p == "_config.yml" or p.startswith("source/")
               or p.startswith("themes/landscape") or p.endswith(".DS_Store")]
        self.assertEqual(bad, [])

    def test_no_gitlinks(self):
        out = subprocess.run(["git", "ls-files", "-s"], cwd=support.ROOT,
                             capture_output=True, check=True).stdout.decode()
        gitlinks = [l for l in out.splitlines() if l.startswith("160000")]
        self.assertEqual(gitlinks, [])

    def test_no_hexo_dirs_on_disk(self):
        for rel in ("source", "themes/landscape", "themes/next", "_config.yml"):
            self.assertFalse((support.ROOT / rel).exists(), rel)


class MigratedPostsTest(unittest.TestCase):
    def test_migrated_posts_present(self):
        # Exactly-two is the acceptance snapshot (tests/snapshot_acceptance.py); new posts are fine.
        names = {p.name for p in (support.ROOT / "content" / "posts" / "notes").iterdir()}
        self.assertLessEqual({s + ".md" for s in EXPECTED_POSTS}, names)

    def test_front_matter_and_body(self):
        for slug, exp in EXPECTED_POSTS.items():
            with self.subTest(post=slug):
                text = (support.ROOT / "content" / "posts" / "notes" / (slug + ".md")).read_text(encoding="utf-8")
                fm, body = split_front_matter(text)
                self.assertEqual(sorted(fm), ["aliases", "date", "tags", "title"])
                self.assertEqual(fm["title"], exp["title"])
                self.assertEqual(str(fm["date"]), exp["date"])
                self.assertEqual(fm["tags"], exp["tags"])
                self.assertEqual(fm["aliases"], exp["aliases"])
                self.assertNotIn("abbrlink", text.split("\n---\n", 1)[0])
                self.assertNotIn("<!-- more -->", text)
                self.assertEqual(body.count("<!--more-->"), 1)
                self.assertEqual(hashlib.sha256(body.encode("utf-8")).hexdigest(),
                                 exp["body_sha256"])


WORKFLOW = support.ROOT / ".github" / "workflows" / "pages.yml"
DEPLOY_EVENTS = {"push", "workflow_dispatch"}
PINNED_USES = re.compile(
    r"^\s*(?:-\s+)?uses:\s*[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+#\s+v\d+\.\d+\.\d+\s*$")
EVENT_ALLOWLIST = re.compile(
    r"^github\.event_name == '(\w+)'(?: \|\| github\.event_name == '(\w+)')*$")
# Deploy only from the repository's default branch: a dispatch on any other branch must
# not publish it.  Comparing against default_branch keeps "rename = edit push.branches".
DEFAULT_BRANCH_GUARD = \
    "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)"
DEPLOY_GATE = re.compile(r"^\((?P<events>.+)\) && " + re.escape(DEFAULT_BRANCH_GUARD) + "$")


def load_workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def triggers(wf):
    # PyYAML (YAML 1.1) parses the bare key `on` as boolean True.
    return wf["on"] if "on" in wf else wf[True]


def allowed_events(expr):
    """Events an `if:` of the form `(github.event_name == 'a' || ...) && <default-branch
    guard>` lets through.  Any other form, including one without the guard, fails."""
    expr = " ".join(str(expr).replace("${{", "").replace("}}", "").split())
    gate = DEPLOY_GATE.match(expr)
    if not gate:
        raise AssertionError("if 条件不是「(github.event_name 白名单) && 默认分支」形式: %r" % expr)
    events = gate.group("events")
    if not EVENT_ALLOWLIST.match(events):
        raise AssertionError("if 条件里的事件部分不是 github.event_name 白名单: %r" % events)
    return set(re.findall(r"'(\w+)'", events))


def deploy_gates(wf):
    """The `if:` of the deploy job and of the upload step, in that order."""
    upload = [s for s in wf["jobs"]["build"]["steps"]
              if str(s.get("uses", "")).startswith("actions/upload-pages-artifact@")]
    return [wf["jobs"]["deploy"].get("if"), upload[0].get("if") if upload else None]


def step_index(steps, pred, what):
    for i, step in enumerate(steps):
        if pred(step):
            return i
    raise AssertionError("build job 里找不到步骤: %s" % what)


def run_is(cmd):
    return lambda step: str(step.get("run", "")).strip() == cmd


def uses_of(prefix):
    return lambda step: str(step.get("uses", "")).startswith(prefix + "@")


def all_uses(wf):
    found = []
    for job in wf["jobs"].values():
        if "uses" in job:
            found.append(job["uses"])
        for step in job.get("steps", []):
            if "uses" in step:
                found.append(step["uses"])
    return found


class WorkflowStructureTest(unittest.TestCase):
    def setUp(self):
        self.wf = load_workflow()
        self.jobs = self.wf["jobs"]

    def test_triggers(self):
        on = triggers(self.wf)
        self.assertEqual(sorted(on), ["pull_request", "push", "workflow_dispatch"])
        self.assertEqual(on["push"]["branches"], ["hexo"])

    def test_top_level_permissions_read_only_and_no_concurrency(self):
        self.assertEqual(self.wf["permissions"], {"contents": "read"})
        self.assertNotIn("concurrency", self.wf)

    def test_build_job_does_not_widen_permissions(self):
        self.assertNotIn("permissions", self.jobs["build"])

    def test_deploy_job(self):
        deploy = self.jobs["deploy"]
        self.assertEqual(deploy["permissions"], {"pages": "write", "id-token": "write"})
        self.assertIn(deploy["needs"], ("build", ["build"]))
        env = deploy["environment"]
        self.assertEqual(env["name"] if isinstance(env, dict) else env, "github-pages")
        self.assertEqual(deploy["concurrency"], {"group": "pages", "cancel-in-progress": False})
        self.assertEqual(allowed_events(deploy["if"]), DEPLOY_EVENTS)
        self.assertEqual([s.get("uses", "").split("@")[0] for s in deploy["steps"]],
                         ["actions/deploy-pages"])

    def test_build_job_order_checks_before_upload(self):
        build = self.jobs["build"]
        self.assertEqual(build["runs-on"], "ubuntu-24.04")
        steps = build["steps"]
        self.assertEqual(step_index(steps, uses_of("actions/checkout"), "checkout"), 0)
        tools = step_index(steps, run_is("make tools"), "make tools")
        build_ = step_index(steps, run_is("make build"), "make build")
        test = step_index(steps, run_is("make test"), "make test")
        upload = step_index(steps, uses_of("actions/upload-pages-artifact"), "upload")
        self.assertLess(tools, build_)
        self.assertLess(build_, test)
        self.assertLess(test, upload)
        self.assertEqual(steps[upload]["with"], {"path": "public"})
        self.assertEqual(allowed_events(steps[upload]["if"]), DEPLOY_EVENTS)

    def test_every_job_has_a_timeout(self):
        # A stalled download or hung step must not hold a runner for GitHub's 360-minute default.
        for name, job in self.jobs.items():
            with self.subTest(job=name):
                minutes = job.get("timeout-minutes")
                self.assertIsInstance(minutes, int)
                self.assertGreater(minutes, 0)
                self.assertLessEqual(minutes, 60)

    def test_deploy_and_upload_only_on_default_branch(self):
        for expr in deploy_gates(self.wf):
            self.assertEqual(allowed_events(expr), DEPLOY_EVENTS)
            self.assertIn(DEFAULT_BRANCH_GUARD, expr)

    def test_gate_without_branch_guard_is_rejected(self):
        # The check must bite: the same workflow with the guard removed fails it.
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertEqual(text.count(" && " + DEFAULT_BRANCH_GUARD), 2)
        stripped = yaml.safe_load(text.replace(" && " + DEFAULT_BRANCH_GUARD, ""))
        for expr in deploy_gates(stripped):
            with self.assertRaises(AssertionError):
                allowed_events(expr)

    def test_no_step_may_fail_silently(self):
        for name, job in self.jobs.items():
            self.assertNotIn("continue-on-error", job, name)
            for step in job.get("steps", []):
                self.assertNotIn("continue-on-error", step, (name, step))

    def test_every_uses_pinned_to_sha_with_version_comment(self):
        lines = [l for l in WORKFLOW.read_text(encoding="utf-8").splitlines()
                 if re.match(r"^\s*(?:-\s+)?uses:", l)]
        self.assertEqual(len(lines), len(all_uses(self.wf)),
                         "有 uses: 没有单独成行，无法核对版本注释")
        self.assertGreater(len(lines), 0)
        for line in lines:
            self.assertRegex(line, PINNED_USES)

    def test_no_tool_version_literals(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        for literal in ("0.170", "1.6.0"):
            self.assertNotIn(literal, text)
        for key, value in versions_env().items():
            if key.endswith("_VERSION"):
                self.assertNotIn(value, text, key)
        for pkg, ver in requirement_pins().items():
            self.assertNotIn(ver, text, pkg)


def versions_env():
    pairs = {}
    for line in (support.ROOT / "tools" / "versions.env").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            pairs[key] = value
    return pairs


def requirement_pins():
    pins = {}
    for line in (support.ROOT / "tools" / "requirements.txt").read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+(?:\[[^\]]+\])?)==(\S+)", line)
        if m:
            pins[m.group(1)] = m.group(2)
    return pins


class VersionConsistencyTest(unittest.TestCase):
    def test_pagefind_requirements_match_versions_env(self):
        expected = versions_env()["PAGEFIND_VERSION"]
        pins = requirement_pins()
        self.assertEqual(pins.get("pagefind[extended]"), expected)
        self.assertEqual(pins.get("pagefind-bin-extended"), expected)


class InvocationTest(unittest.TestCase):
    def test_single_module_invocation_from_repo_root(self):
        py = support.tools_dir() / "py" / "bin" / "python"
        self.assertTrue(py.is_file(), "找不到 %s，请先运行 make tools" % py)
        r = subprocess.run([str(py), "-m", "unittest", "tests.test_invocation"],
                           cwd=support.ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])


class ActionPinCheckerOfflineTest(unittest.TestCase):
    """The pin checker's comparison logic, with `git ls-remote` replaced by the
    answers GitHub gives for the pinned tags (taken from the workflow itself)."""

    def setUp(self):
        from tests import online_action_pins
        self.pins = online_action_pins
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.copy = self.tmp / "pages.yml"
        shutil.copyfile(WORKFLOW, self.copy)
        self.remote = {}
        for line in WORKFLOW.read_text(encoding="utf-8").splitlines():
            m = re.search(r"uses:\s*([\w.-]+/[\w.-]+)[\w./-]*@([0-9a-f]{40})\s+#\s+(\S+)", line)
            if m:
                self.remote[(m.group(1), m.group(3))] = (
                    "%s\trefs/tags/%s\n" % (m.group(2), m.group(3)))

    def fake_ls_remote(self, repo, tag):
        return self.remote.get((repo, tag), "")

    def problems(self):
        return self.pins.check_file(self.copy, ls_remote=self.fake_ls_remote)

    def edit_first_pin(self, fn):
        lines = self.copy.read_text(encoding="utf-8").splitlines(keepends=True)
        for i, line in enumerate(lines):
            if "uses:" in line:
                lines[i] = fn(line)
                break
        self.copy.write_text("".join(lines), encoding="utf-8")

    def test_unchanged_copy_passes(self):
        self.assertEqual(self.problems(), [])

    def test_one_hex_digit_changed_fails(self):
        def flip(line):
            m = re.search(r"@([0-9a-f]{40})", line)
            sha = m.group(1)
            bad = ("0" if sha[-1] != "0" else "1")
            return line.replace(sha, sha[:-1] + bad)
        self.edit_first_pin(flip)
        self.assertEqual(len(self.problems()), 1)

    def test_missing_version_comment_fails(self):
        self.edit_first_pin(lambda line: line.split("#")[0].rstrip() + "\n")
        self.assertEqual(len(self.problems()), 1)

    def test_peeled_tag_line_wins(self):
        out = ("1111111111111111111111111111111111111111\trefs/tags/v1.2.3\n"
               "2222222222222222222222222222222222222222\trefs/tags/v1.2.3^{}\n")
        self.assertEqual(self.pins.expected_sha(out, "v1.2.3"),
                         "2222222222222222222222222222222222222222")
        self.assertEqual(self.pins.expected_sha(out.splitlines()[0], "v1.2.3"),
                         "1111111111111111111111111111111111111111")
        self.assertIsNone(self.pins.expected_sha("", "v1.2.3"))

    def test_ls_remote_failure_reports_git_stderr(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        fake_git = bin_dir / "git"
        fake_git.write_text("#!/bin/sh\necho 'remote: noise' >&2\n"
                            "echo \"fatal: repository 'https://github.com/x/y/' not found\" >&2\n"
                            "exit 128\n")
        fake_git.chmod(0o755)
        path = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
        with mock.patch.dict(os.environ, {"PATH": path}):
            with self.assertRaises(RuntimeError) as cm:
                self.pins.ls_remote("x/y", "v1.0.0")
        msg = str(cm.exception)
        self.assertIn("128", msg)
        self.assertIn("fatal: repository 'https://github.com/x/y/' not found", msg)
        self.assertNotIn("remote: noise", msg)

    def test_default_targets_only_repo_root_workflows(self):
        self.assertEqual(self.pins.default_workflows(), [WORKFLOW])


if __name__ == "__main__":
    unittest.main()
