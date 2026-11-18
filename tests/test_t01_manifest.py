"""T01 independent tests: versions.env, requirements.txt (via pip), .gitignore, Makefile (via make -n)."""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(args, **kw):
    env = kw.pop("env", None)
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env, **kw)


def make_n(*args, env=None):
    e = dict(os.environ)
    e.pop("TOOLS_DIR", None)
    if env:
        e.update(env)
    return run(["make", "-n", *args], env=e)


def read_env():
    with open(os.path.join(ROOT, "tools/versions.env"), encoding="utf-8") as f:
        return f.read().splitlines()


def make_value(var):
    with tempfile.TemporaryDirectory() as td:
        wrapper = os.path.join(td, "probe.mk")
        with open(wrapper, "w") as f:
            f.write("include %s/Makefile\nprint-%%:\n\t@echo $($*)\n" % ROOT)
        r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "print-" + var],
                           capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class VersionsEnv(unittest.TestCase):
    """Structure only; the values live solely in tools/versions.env (single source)."""

    KEYS = ["HUGO_VERSION", "HUGO_SHA256_LINUX_AMD64", "HUGO_SHA256_LINUX_ARM64", "PAGEFIND_VERSION"]

    def parsed(self):
        d = {}
        for ln in read_env():
            self.assertRegex(ln, r"^[A-Z0-9_]+=[^\s\"']+$")
            k, v = ln.split("=", 1)
            d[k] = v
        return d

    def test_exact_four_keys_and_shapes(self):
        lines = read_env()
        self.assertEqual(len(lines), 4)
        d = self.parsed()
        self.assertEqual(sorted(d), sorted(self.KEYS))
        for k in ("HUGO_SHA256_LINUX_AMD64", "HUGO_SHA256_LINUX_ARM64"):
            self.assertRegex(d[k], r"^[0-9a-f]{64}$")
        for k in ("HUGO_VERSION", "PAGEFIND_VERSION"):
            self.assertRegex(d[k], r"^\d+\.\d+\.\d+$")

    def test_shell_and_make_read_same_values(self):
        d = self.parsed()
        for k in self.KEYS:
            r = run(["sh", "-c", ". tools/versions.env; echo $" + k])
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout.strip(), d[k])
            self.assertEqual(make_value(k), d[k])


class Requirements(unittest.TestCase):
    """Offline structure checks. Real downloads: tests/online_requirements.py."""

    def lines(self):
        with open(os.path.join(ROOT, "tools/requirements.txt"), encoding="utf-8") as f:
            text = f.read().replace("\\\n", " ")
        return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]

    def test_three_pins_each_with_hash(self):
        by_name = {}
        for ln in self.lines():
            name = ln.split("==")[0].strip()
            by_name[name] = ln
        self.assertEqual(sorted(by_name), sorted(["pagefind[extended]", "pagefind-bin-extended", "PyYAML"]))
        for name, ln in by_name.items():
            with self.subTest(name=name):
                self.assertRegex(ln, r"==\d+\.\d+\.\d+\s")
                self.assertRegex(ln, r"--hash=sha256:[0-9a-f]{64}")

    def test_pagefind_versions_match_versions_env(self):
        want = dict(l.split("=", 1) for l in read_env())["PAGEFIND_VERSION"]
        got = {l.split("==")[0].strip(): re.match(r"\S+==(\S+)", l).group(1) for l in self.lines()}
        self.assertEqual(got["pagefind[extended]"], want)
        self.assertEqual(got["pagefind-bin-extended"], want)


class Gitignore(unittest.TestCase):
    def test_ignored_paths(self):
        for p in ["public/x", "public.next/x", "resources/_gen/x", ".hugo_build.lock",
                  ".tools/x", "tests/__pycache__/x"]:
            with self.subTest(path=p):
                self.assertEqual(run(["git", "check-ignore", "-q", p]).returncode, 0)

    def test_ds_store_no_index(self):
        # per rulings R1: themes/.DS_Store is still tracked, so use --no-index
        self.assertEqual(run(["git", "check-ignore", "--no-index", "-q", "themes/.DS_Store"]).returncode, 0)

    def test_negative_controls(self):
        for p in ["tests/__init__.py", "tools/versions.env", "Makefile", "scripts/build.sh",
                  "content/posts/a.md"]:
            with self.subTest(path=p):
                self.assertEqual(run(["git", "check-ignore", "--no-index", "-q", p]).returncode, 1)


class MakeTargets(unittest.TestCase):
    def test_test_default(self):
        r = make_n("test")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(".tools/py/bin/python -m unittest discover -s tests -t . -v", r.stdout)

    def test_tools_dir_override_cli(self):
        r = make_n("test", "TOOLS_DIR=/x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/x/py/bin/python", r.stdout)
        self.assertNotIn(".tools/py/bin/python", r.stdout)

    def test_tools_dir_override_env(self):
        r = make_n("test", env={"TOOLS_DIR": "/y"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("/y/py/bin/python", r.stdout)
        self.assertNotIn(".tools/py/bin/python", r.stdout)

    def test_verify_pins(self):
        r = make_n("verify-pins")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-m tests.online_action_pins", r.stdout)

    def test_check(self):
        r = make_n("check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("python3 scripts/check_site.py source", r.stdout)

    def test_build(self):
        r = make_n("build")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("scripts/build.sh", r.stdout)

    def test_tools(self):
        r = make_n("tools")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("scripts/fetch_tools.sh", r.stdout)

    def test_other_targets_dry_run_ok(self):
        for t in ("serve", "preview", "clean"):
            with self.subTest(target=t):
                r = make_n(t)
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_export_tools_dir_to_subscripts(self):
        # TOOLS_DIR must be exported: a recipe-level env probe via wrapper makefile.
        with tempfile.TemporaryDirectory() as td:
            wrapper = os.path.join(td, "probe.mk")
            with open(wrapper, "w") as f:
                f.write("include %s/Makefile\n"
                        "probe:\n\t@echo \"[$$TOOLS_DIR]\"\n" % ROOT)
            e = {k: v for k, v in os.environ.items() if k != "TOOLS_DIR"}
            r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "probe"], capture_output=True, text=True, env=e)
            self.assertEqual(r.stdout.strip(), "[.tools]", r.stderr)
            r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "probe", "TOOLS_DIR=/z"],
                               capture_output=True, text=True, env=e)
            self.assertEqual(r.stdout.strip(), "[/z]", r.stderr)

    def test_unknown_target_fails(self):
        self.assertNotEqual(make_n("no-such-target-xyz").returncode, 0)


class Package(unittest.TestCase):
    def test_init_empty(self):
        p = os.path.join(ROOT, "tests/__init__.py")
        self.assertTrue(os.path.isfile(p))
        self.assertEqual(os.path.getsize(p), 0)


if __name__ == "__main__":
    unittest.main()
