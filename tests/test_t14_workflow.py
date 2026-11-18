"""T14: structural and behavioural tests for .github/workflows/pages.yml (offline)."""
import os
import re
import subprocess
import sys
import unittest

from tests import support

WF_DIR = support.ROOT / ".github" / "workflows"
WF = WF_DIR / "pages.yml"
# One pattern for both the real check and its self-test, so the self-test covers what runs.
PIN_RE = re.compile(r"uses:\s+[\w.-]+/[\w.-]+(/[\w./-]+)?@[0-9a-f]{40}\s+# v\d+\.\d+\.\d+\s*$")


def _yaml():
    try:
        import yaml
    except ImportError:
        raise AssertionError("找不到 PyYAML，请先运行 make tools，并用 .tools/py 的 Python 运行")
    return yaml


def load(text=None):
    yaml = _yaml()
    return yaml.safe_load(WF.read_text() if text is None else text)


def triggers(doc):
    return doc["on"] if "on" in doc else doc[True]


def eval_if(expr, event, ref="refs/heads/hexo", default_branch="hexo"):
    """Tiny evaluator for GitHub `if:` expressions made of ==, !=, &&, ||, !, parens,
    github.event_name / github.ref / github.event.repository.default_branch, and
    format('<literal>', <context>). Anything else raises AssertionError."""
    if expr is None:
        return True
    if isinstance(expr, bool):
        return expr
    s = str(expr).strip()
    m = re.fullmatch(r"\$\{\{(.*)\}\}", s, re.S)
    if m:
        s = m.group(1).strip()
    ctx = {"github.event_name": event, "github.ref": ref,
           "github.event.repository.default_branch": default_branch}

    def fmt(call):
        if call.group(2) not in ctx:
            raise AssertionError("evaluator: unsupported context %s" % call.group(2))
        return "'%s'" % call.group(1).replace("{0}", ctx[call.group(2)])
    s = re.sub(r"format\(\s*'([^']*)'\s*,\s*(github\.[a-z_.]+)\s*\)", fmt, s)
    tokens = re.findall(r"'[^']*'|github\.[a-z_.]+|==|!=|&&|\|\||!|\(|\)|\s+|.", s)
    out = []
    for t in tokens:
        if t.isspace():
            continue
        if t.startswith("'"):
            out.append(repr(t[1:-1]))
        elif t.startswith("github."):
            if t not in ctx:
                raise AssertionError("evaluator: unsupported context %s" % t)
            out.append(repr(ctx[t]))
        elif t == "&&":
            out.append(" and ")
        elif t == "||":
            out.append(" or ")
        elif t == "!":
            out.append(" not ")
        elif t in ("==", "!=", "(", ")"):
            out.append(t)
        else:
            raise AssertionError("evaluator: unsupported token %r in %r" % (t, expr))
    return bool(eval("".join(out), {"__builtins__": {}}, {}))


def checkout_persist_credentials(job):
    """`with.persist-credentials` of every actions/checkout step (None when unset)."""
    return [(s.get("with") or {}).get("persist-credentials") for s in job["steps"]
            if str(s.get("uses", "")).startswith("actions/checkout@")]


def runs_on(job_if, event, ref="refs/heads/hexo"):
    return eval_if(job_if, event, ref)


class EvalSelfTest(unittest.TestCase):
    def test_evaluator_two_sided(self):
        self.assertTrue(eval_if("github.event_name != 'pull_request'", "push"))
        self.assertFalse(eval_if("github.event_name != 'pull_request'", "pull_request"))
        self.assertFalse(eval_if("${{ github.event_name == 'push' }}", "workflow_dispatch"))
        self.assertTrue(eval_if("github.event_name == 'push' || github.event_name == 'workflow_dispatch'",
                                "workflow_dispatch"))
        with self.assertRaises(AssertionError):
            eval_if("contains(github.ref, 'x')", "push")
        guard = "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)"
        self.assertTrue(eval_if(guard, "push", "refs/heads/main", default_branch="main"))
        self.assertFalse(eval_if(guard, "push", "refs/heads/hexo", default_branch="main"))


class Triggers(unittest.TestCase):
    def setUp(self):
        self.doc = load()

    def test_file_is_only_workflow(self):
        self.assertEqual([p.name for p in WF_DIR.iterdir()], ["pages.yml"])

    def test_triggers(self):
        on = triggers(self.doc)
        self.assertEqual(set(on), {"push", "pull_request", "workflow_dispatch"})
        self.assertEqual(on["push"]["branches"], ["hexo"])
        self.assertNotIn("tags", on["push"])

    def test_no_pull_request_target(self):
        self.assertNotIn("pull_request_target", WF.read_text())

    def test_top_level_permissions_and_concurrency(self):
        self.assertEqual(self.doc["permissions"], {"contents": "read"})
        self.assertNotIn("concurrency", self.doc)

    def test_only_two_jobs(self):
        self.assertEqual(set(self.doc["jobs"]), {"build", "deploy"})


class Deploy(unittest.TestCase):
    def setUp(self):
        self.deploy = load()["jobs"]["deploy"]

    def test_permissions_exact(self):
        self.assertEqual(self.deploy["permissions"], {"pages": "write", "id-token": "write"})

    def test_needs_environment_concurrency(self):
        needs = self.deploy["needs"]
        self.assertEqual([needs] if isinstance(needs, str) else list(needs), ["build"])
        env = self.deploy["environment"]
        name = env if isinstance(env, str) else env["name"]
        self.assertEqual(name, "github-pages")
        self.assertEqual(self.deploy["concurrency"]["group"], "pages")
        self.assertIs(self.deploy["concurrency"]["cancel-in-progress"], False)

    def test_runs_deploy_pages_only(self):
        uses = [s["uses"] for s in self.deploy["steps"]]
        self.assertEqual(len(uses), 1)
        self.assertTrue(uses[0].startswith("actions/deploy-pages@"))
        self.assertNotIn("run", self.deploy["steps"][0])

    def test_runner(self):
        self.assertEqual(self.deploy["runs-on"], "ubuntu-24.04")

    def test_if_behaviour(self):
        c = self.deploy.get("if")
        self.assertIsNotNone(c, "deploy 必须有 if 条件")
        self.assertFalse(runs_on(c, "pull_request"))
        self.assertFalse(runs_on(c, "pull_request", "refs/pull/1/merge"))
        self.assertTrue(runs_on(c, "push"))
        self.assertTrue(runs_on(c, "workflow_dispatch"))
        # unknown events must not deploy either
        self.assertFalse(runs_on(c, "schedule"))
        # only the default branch deploys: a dispatch on another branch must not publish it
        self.assertFalse(runs_on(c, "workflow_dispatch", "refs/heads/feature"))
        self.assertFalse(runs_on(c, "push", "refs/heads/feature"))
        self.assertFalse(runs_on(c, "workflow_dispatch", "refs/tags/v1.0.0"))


class Build(unittest.TestCase):
    def setUp(self):
        self.build = load()["jobs"]["build"]
        self.steps = self.build["steps"]

    def idx(self, pred):
        hits = [i for i, s in enumerate(self.steps) if pred(s)]
        self.assertEqual(len(hits), 1, hits)
        return hits[0]

    def run_idx(self, cmd):
        return self.idx(lambda s: str(s.get("run", "")).strip() == cmd)

    def upload_idx(self):
        return self.idx(lambda s: str(s.get("uses", "")).startswith("actions/upload-pages-artifact@"))

    def test_runner(self):
        self.assertEqual(self.build["runs-on"], "ubuntu-24.04")

    def test_order(self):
        co = self.idx(lambda s: str(s.get("uses", "")).startswith("actions/checkout@"))
        t, b, te, up = self.run_idx("make tools"), self.run_idx("make build"), \
            self.run_idx("make test"), self.upload_idx()
        self.assertLess(co, t)
        self.assertLess(t, b)
        self.assertLess(b, te)
        self.assertLess(te, up)

    def test_upload_path(self):
        self.assertEqual(self.steps[self.upload_idx()]["with"]["path"], "public")

    def test_upload_if_behaviour(self):
        c = self.steps[self.upload_idx()].get("if")
        self.assertIsNotNone(c)
        self.assertFalse(runs_on(c, "pull_request"))
        self.assertTrue(runs_on(c, "push"))
        self.assertTrue(runs_on(c, "workflow_dispatch"))
        self.assertFalse(runs_on(c, "workflow_dispatch", "refs/heads/feature"))
        self.assertFalse(runs_on(c, "push", "refs/heads/feature"))

    def test_checks_not_skippable(self):
        for cmd in ("make tools", "make build", "make test"):
            s = self.steps[self.run_idx(cmd)]
            self.assertNotIn("if", s, cmd)
            self.assertNotIn("continue-on-error", s, cmd)
            self.assertNotIn("|| true", s["run"])
        self.assertNotIn("continue-on-error", self.build)
        self.assertNotIn("if", self.build)

    def test_build_job_no_write_permissions(self):
        perms = self.build.get("permissions", {})
        if isinstance(perms, dict):
            self.assertNotIn("write", perms.values())
            self.assertNotIn("id-token", perms)
        else:
            self.fail("permissions must be a mapping")

    def test_no_secrets_referenced(self):
        # no secrets leakage into build
        self.assertNotIn("secrets.", WF.read_text())

    def test_checkout_does_not_persist_credentials(self):
        self.assertEqual(checkout_persist_credentials(self.build), [False])
        # The check must bite: the same job without the setting fails it.
        stripped = load(WF.read_text().replace("persist-credentials: false", "fetch-depth: 1"))
        self.assertNotEqual(checkout_persist_credentials(stripped["jobs"]["build"]), [False])


class Pins(unittest.TestCase):
    def uses_lines(self):
        lines = [l for l in WF.read_text().splitlines() if re.search(r"\buses\s*:", l)
                 and not l.lstrip().startswith("#")]
        self.assertGreaterEqual(len(lines), 3)
        return lines

    def test_every_uses_pinned_with_version_comment(self):
        for l in self.uses_lines():
            self.assertRegex(l, PIN_RE)

    def test_pin_regex_rejects_bad(self):
        self.assertIsNotNone(PIN_RE.search("uses: a/b@" + "a" * 40 + " # v1.2.3"))
        self.assertIsNone(PIN_RE.search("uses: a/b@" + "a" * 39 + " # v1.2.3"))
        self.assertIsNone(PIN_RE.search("uses: a/b@" + "a" * 40))
        self.assertIsNone(PIN_RE.search("uses: a/b@v4 # v4.0.0"))

    def test_uses_count_matches_yaml(self):
        doc = load()
        n = sum(1 for j in doc["jobs"].values() for s in j["steps"] if "uses" in s)
        self.assertEqual(n, len(self.uses_lines()))

    def test_no_tool_version_literals(self):
        text = WF.read_text()
        env = support._versions()
        self.assertNotIn("0.170", text)
        self.assertNotIn("1.6.0", text)
        self.assertNotIn(env["HUGO_VERSION"], text)
        self.assertNotIn(env["PAGEFIND_VERSION"], text)
        self.assertNotIn("mobai.space", text)


class Versions(unittest.TestCase):
    def test_pagefind_requirements_match_versions_env(self):
        v = support._versions()["PAGEFIND_VERSION"]
        reqs = (support.ROOT / "tools" / "requirements.txt").read_text()
        got = dict(re.findall(r"^(pagefind(?:\[extended\]|-bin-extended))==(\S+?)(?:\s|\\|$)",
                              reqs, re.M))
        self.assertEqual(set(got), {"pagefind[extended]", "pagefind-bin-extended"})
        for k, ver in got.items():
            self.assertEqual(ver, v, k)

    def test_invocation_suite_passes(self):
        py = support.tools_dir() / "py" / "bin" / "python"
        if not py.is_file():
            raise AssertionError("找不到 %s，请先运行 make tools" % py)
        r = subprocess.run([str(py), "-m", "unittest", "tests.test_invocation"],
                           cwd=str(support.ROOT), capture_output=True, text=True,
                           env={**os.environ, "T14_NESTED": "1"})
        self.assertEqual(r.returncode, 0, r.stderr[-1500:])

    def test_makefile_verify_pins_uses_py_module(self):
        mk = (support.ROOT / "Makefile").read_text()
        self.assertRegex(mk, r"verify-pins:\n\t\$\(PY\) -m tests\.online_action_pins")


if __name__ == "__main__":
    unittest.main()
