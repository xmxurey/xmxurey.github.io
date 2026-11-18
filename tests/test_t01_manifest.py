"""T01 independent tests: versions.env, requirements.txt (via pip), .gitignore, Makefile (via make -n)."""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

AMD64 = "841a5462853aefc9942e4de1e8a5d75584b6a5181941e6ad3f1d745190e03cd8"
ARM64 = "6f57f13bc47c000c0d36c7f5a446d6c06f7956d8e102cc2a13735e0c0225b2d2"


def run(args, **kw):
    env = kw.pop("env", None)
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, env=env, **kw)


def make_n(*args, env=None):
    e = dict(os.environ)
    e.pop("TOOLS_DIR", None)
    if env:
        e.update(env)
    return run(["make", "-n", *args], env=e)


class VersionsEnv(unittest.TestCase):
    def lines(self):
        with open(os.path.join(ROOT, "tools/versions.env"), encoding="utf-8") as f:
            return f.read().splitlines()

    def test_exact_four_lines_values(self):
        lines = self.lines()
        self.assertEqual(len(lines), 4)
        d = {}
        for ln in lines:
            self.assertRegex(ln, r"^[A-Z0-9_]+=[^\s\"']+$")
            k, v = ln.split("=", 1)
            d[k] = v
        self.assertEqual(d, {
            "HUGO_VERSION": "0.170.1",
            "HUGO_SHA256_LINUX_AMD64": AMD64,
            "HUGO_SHA256_LINUX_ARM64": ARM64,
            "PAGEFIND_VERSION": "1.6.0",
        })

    def test_shell_source(self):
        r = run(["sh", "-c", ". tools/versions.env; echo $HUGO_VERSION $PAGEFIND_VERSION $HUGO_SHA256_LINUX_ARM64"])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.split(), ["0.170.1", "1.6.0", ARM64])

    def test_make_include_reads_same_values(self):
        # Make-side: Makefile must include versions.env; probe with a wrapper makefile.
        with tempfile.TemporaryDirectory() as td:
            wrapper = os.path.join(td, "probe.mk")
            with open(wrapper, "w") as f:
                f.write("include %s/Makefile\n"
                        "print-%%:\n\t@echo $($*)\n" % ROOT)
            r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "print-HUGO_VERSION"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "0.170.1")
            r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "print-HUGO_SHA256_LINUX_AMD64"],
                               capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), AMD64)
            r = subprocess.run(["make", "--no-print-directory", "-f", wrapper, "-C", ROOT, "print-PAGEFIND_VERSION"],
                               capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), "1.6.0")


class Requirements(unittest.TestCase):
    """Only exercised through pip (file not read). Needs network."""

    def pip(self, platform, pyver):
        with tempfile.TemporaryDirectory() as td:
            r = run(["python3", "-m", "pip", "download", "--no-deps", "--only-binary", ":all:",
                     "--require-hashes", "-r", "tools/requirements.txt", "-d", td,
                     "--platform", platform, "--python-version", pyver])
            names = sorted(os.listdir(td))
            return r, names

    def test_acceptance_command(self):
        r, names = self.pip("manylinux2014_x86_64", "3.12")
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        joined = " ".join(names).lower()
        self.assertIn("pyyaml-6.0.3", joined)
        self.assertIn("pagefind-1.6.0", joined)
        self.assertIn("pagefind_bin_extended-1.6.0", joined)

    def test_matrix(self):
        for plat in ("manylinux2014_x86_64", "manylinux2014_aarch64"):
            for py in ("3.11", "3.12", "3.13"):
                with self.subTest(platform=plat, python=py):
                    r, _ = self.pip(plat, py)
                    self.assertEqual(r.returncode, 0, r.stderr[-800:])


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
        self.assertIn("/y/py/bin/python", r.stdout)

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
