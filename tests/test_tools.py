"""scripts/fetch_tools.sh offline behaviour.

Hugo comes from a file:// fake source (a tarball holding a stand-in `hugo`
script); `uname` and `python3` are stand-ins placed first on PATH, so no test
touches the network and the platform is deterministic on any host.
"""
import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from tests import support

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = "scripts/fetch_tools.sh"
PIP_FLAGS = ["--require-hashes", "--only-binary", ":all:", "--no-deps"]

FAKE_UNAME = """#!/bin/sh
case "$1" in
  -m) echo "${FAKE_UNAME_M:-x86_64}" ;;
  *) echo "${FAKE_UNAME_S:-Linux}" ;;
esac
"""

# Stands in for the system python3: version probe and `-m venv` only.
FAKE_PYTHON3 = """#!/bin/sh
printf 'python3 %s\\n' "$*" >> "$FAKE_LOG"
if [ "$1" = "-c" ]; then exit "${FAKE_PY_VERSION_RC:-0}"; fi
if [ "$1" = "-m" ] && [ "$2" = "venv" ]; then
  mkdir -p "$3/bin" && cp "$FAKE_VENV_PYTHON" "$3/bin/python" && chmod 755 "$3/bin/python"
  exit $?
fi
exit 99
"""

# Becomes $TOOLS_DIR/py/bin/python inside the fake venv.
FAKE_VENV_PYTHON = """#!/bin/sh
printf 'py %s\\n' "$*" >> "$FAKE_LOG"
if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then exit "${FAKE_PIP_RC:-0}"; fi
if [ "$1" = "-m" ] && [ "$2" = "pagefind" ] && [ "$3" = "--version" ]; then
  echo "${FAKE_PAGEFIND_OUT:-pagefind 1.6.0}"
  exit 0
fi
exit 98
"""


def fake_hugo(version):
    return "#!/bin/sh\necho 'hugo v%s-fake+extended linux/amd64 BuildDate=unknown'\n" % version


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_versions(path):
    d = {}
    with open(path, encoding="utf-8") as f:
        for ln in f.read().splitlines():
            k, v = ln.split("=", 1)
            d[k] = v
    return d


def write_exec(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o755)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class FetchToolsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fetch-tools-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Minimal repo copy: the script finds tools/ relative to itself.
        self.repo = os.path.join(self.tmp, "repo")
        for rel in (SCRIPT, "scripts/tools_lib.sh", "tools/versions.env", "tools/requirements.txt",
                    "Makefile"):
            os.makedirs(os.path.dirname(os.path.join(self.repo, rel)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, rel), os.path.join(self.repo, rel))
        self.tools = os.path.join(self.tmp, "tools dir")  # space on purpose
        self.src = os.path.join(self.tmp, "src")
        self.bin = os.path.join(self.tmp, "bin")
        self.log = os.path.join(self.tmp, "calls.log")
        self.venv_python = os.path.join(self.tmp, "fake-venv-python")
        write_exec(os.path.join(self.bin, "uname"), FAKE_UNAME)
        write_exec(os.path.join(self.bin, "python3"), FAKE_PYTHON3)
        write_exec(self.venv_python, FAKE_VENV_PYTHON)
        self.v = read_versions(os.path.join(ROOT, "tools/versions.env"))["HUGO_VERSION"]
        self.hugo_dir = os.path.join(self.tools, "hugo", self.v)
        self.req_sha = sha256_file(os.path.join(self.repo, "tools/requirements.txt"))

    # -- helpers ---------------------------------------------------------
    def make_tarball(self, arch="amd64", version=None, member="hugo"):
        """Write the fake release tarball where the script will look; return its sha256."""
        name = "hugo_extended_%s_linux-%s.tar.gz" % (self.v, arch)
        path = os.path.join(self.src, "v" + self.v, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = fake_hugo(version or self.v).encode()
        with tarfile.open(path, "w:gz") as tf:
            for mname, payload in ((member, data), ("LICENSE", b"fake\n")):
                info = tarfile.TarInfo(mname)
                info.size = len(payload)
                info.mode = 0o755
                tf.addfile(info, io.BytesIO(payload))
        return sha256_file(path)

    def set_versions(self, **overrides):
        path = os.path.join(self.repo, "tools/versions.env")
        d = read_versions(path)
        d.update(overrides)
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join("%s=%s\n" % kv for kv in d.items()))

    def env(self, **extra):
        e = support.make_env(HUGO_DOWNLOAD_BASE=None)
        e.update(
            PATH=self.bin + os.pathsep + os.environ["PATH"],
            TOOLS_DIR=self.tools,
            HUGO_DOWNLOAD_BASE="file://" + self.src,
            FAKE_LOG=self.log,
            FAKE_VENV_PYTHON=self.venv_python,
        )
        e.update(extra)
        return {k: v for k, v in e.items() if v is not None}

    def run_script(self, cwd=None, **extra):
        return subprocess.run(["sh", SCRIPT], cwd=cwd or self.repo, env=self.env(**extra),
                              capture_output=True, text=True, timeout=120)

    def calls(self):
        return read(self.log).splitlines() if os.path.exists(self.log) else []

    def install(self):
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha, HUGO_SHA256_LINUX_ARM64=sha)
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        return sha

    def assert_no_tmp(self, tools=None):
        tools = tools or self.tools
        if os.path.isdir(tools):
            self.assertEqual([n for n in os.listdir(tools) if n.startswith("tmp.")], [])

    def hugo_version_out(self):
        return subprocess.run([os.path.join(self.hugo_dir, "hugo"), "version"],
                              capture_output=True, text=True).stdout


class FreshInstall(FetchToolsCase):
    def test_places_verified_hugo_and_marker(self):
        sha = self.install()
        self.assertIn("v" + self.v, self.hugo_version_out())
        self.assertEqual(read(os.path.join(self.hugo_dir, ".verified-sha256")), sha + "\n")
        self.assert_no_tmp()

    def test_builds_venv_in_place_and_installs_with_hash_flags(self):
        self.install()
        py_dir = os.path.join(self.tools, "py")
        calls = self.calls()
        self.assertIn("python3 -m venv " + py_dir, calls)
        pip = [c for c in calls if c.startswith("py -m pip install")]
        self.assertEqual(len(pip), 1, calls)
        args = pip[0].split(" ")
        for flag in PIP_FLAGS:
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--only-binary") + 1], ":all:")
        self.assertEqual(args[args.index("-r") + 1], os.path.join(self.repo, "tools/requirements.txt"))
        # marker comes only after pip and the version check
        self.assertLess(calls.index(pip[0]), calls.index("py -m pagefind --version"))
        self.assertEqual(read(os.path.join(py_dir, ".verified-requirements-sha256")), self.req_sha + "\n")

    def test_arm64_uses_arm64_tarball_and_sha(self):
        sha = self.make_tarball(arch="arm64")
        self.set_versions(HUGO_SHA256_LINUX_AMD64="0" * 64, HUGO_SHA256_LINUX_ARM64=sha)
        r = self.run_script(FAKE_UNAME_M="aarch64")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(read(os.path.join(self.hugo_dir, ".verified-sha256")), sha + "\n")

    def test_default_tools_dir_is_dot_tools_in_cwd(self):
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        r = self.run_script(TOOLS_DIR=None)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.repo, ".tools", "hugo", self.v, "hugo")))
        self.assertFalse(os.path.exists(self.tools))


# Records its arguments, then runs the real curl (file:// sources still work).
FAKE_CURL = """#!/bin/sh
printf 'curl %%s\\n' "$*" >> "$FAKE_LOG"
exec %s "$@"
"""


class DownloadTimeouts(FetchToolsCase):
    """A stalled connection must not hang `make tools`: --retry does not end a stall."""

    def test_curl_has_connect_and_total_timeouts(self):
        real_curl = shutil.which("curl")
        self.assertIsNotNone(real_curl, "找不到 curl")
        write_exec(os.path.join(self.bin, "curl"), FAKE_CURL % real_curl)
        self.install()
        curl = [c.split(" ") for c in self.calls() if c.startswith("curl ")]
        self.assertEqual(len(curl), 1, self.calls())
        args = curl[0]
        for flag in ("--connect-timeout", "--max-time"):
            self.assertIn(flag, args)
            self.assertGreater(int(args[args.index(flag) + 1]), 0, flag)
        # The total limit must leave room for a normal ~20 MB download on a slow link.
        self.assertGreaterEqual(int(args[args.index("--max-time") + 1]), 300)


# A sha256sum that is present but fails.
FAILING_SHA256SUM = "#!/bin/sh\nexit 1\n"


class Sha256Unavailable(FetchToolsCase):
    """A failing sha256sum must stop `make tools`: an empty hash must never be compared
    with (or written as) a marker."""

    def make_tools(self, **extra):
        return subprocess.run(["make", "-s", "tools"], cwd=self.repo, env=self.env(**extra),
                              capture_output=True, text=True, timeout=120)

    def test_fresh_install_fails_closed(self):
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        write_exec(os.path.join(self.bin, "sha256sum"), FAILING_SHA256SUM)
        r = self.make_tools()
        self.assertNotEqual(r.returncode, 0, r.stderr)
        self.assertIn("无法计算", r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assertFalse(os.path.exists(os.path.join(self.tools, "py")))
        self.assert_no_tmp()

    def test_empty_marker_is_not_taken_as_match(self):
        # The marker a broken sha256sum would have written earlier: just a newline.
        self.install()
        marker = os.path.join(self.tools, "py", ".verified-requirements-sha256")
        with open(marker, "w") as f:
            f.write("\n")
        write_exec(os.path.join(self.bin, "sha256sum"), FAILING_SHA256SUM)
        r = self.make_tools(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("无法计算", r.stderr)
        self.assertNotIn("跳过重建", r.stdout)


class VersionMatchIsExact(FetchToolsCase):
    """`v0.170.1` must not accept a tool reporting `v0.170.10` (substring match did)."""

    def test_hugo_reporting_longer_version_is_not_installed(self):
        sha = self.make_tarball(version=self.v + "0")
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        r = self.run_script()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assert_no_tmp()

    def test_pagefind_reporting_other_version_is_not_marked(self):
        pv = read_versions(os.path.join(ROOT, "tools/versions.env"))["PAGEFIND_VERSION"]
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        marker = os.path.join(self.tools, "py", ".verified-requirements-sha256")
        for out in ("pagefind %s0" % pv, "pagefind 1%s" % pv, "pagefind %s.1" % pv):
            with self.subTest(out=out):
                r = self.run_script(FAKE_PAGEFIND_OUT=out)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertFalse(os.path.exists(marker))

    def test_exact_versions_still_accepted(self):
        pv = read_versions(os.path.join(ROOT, "tools/versions.env"))["PAGEFIND_VERSION"]
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        for out in ("pagefind %s" % pv, "pagefind %s (extended)" % pv):
            with self.subTest(out=out):
                r = self.run_script(FAKE_PAGEFIND_OUT=out)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class SkipWhenVerified(FetchToolsCase):
    def test_matching_markers_skip_download_and_venv(self):
        self.install()
        hugo_ino = os.stat(os.path.join(self.hugo_dir, "hugo")).st_ino
        os.remove(self.log)
        r = self.run_script(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.stat(os.path.join(self.hugo_dir, "hugo")).st_ino, hugo_ino)
        self.assertFalse([c for c in self.calls() if "venv" in c or "pip" in c], self.calls())


class HugoVerification(FetchToolsCase):
    def test_sha_mismatch_exits_1_and_leaves_nothing(self):
        self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64="0" * 64)
        r = self.run_script()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assert_no_tmp()
        self.assertFalse(os.path.exists(os.path.join(self.tools, "py")), "must stop before python step")

    def test_download_failure_exits_1(self):
        r = self.run_script(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assert_no_tmp()

    def test_tarball_without_hugo_exits_1(self):
        sha = self.make_tarball(member="not-hugo")
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        r = self.run_script()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assert_no_tmp()

    def test_binary_reporting_other_version_is_not_installed(self):
        sha = self.make_tarball(version="0.1.0")
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        r = self.run_script()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(self.hugo_dir))
        self.assert_no_tmp()

    def test_tampered_marker_refetches_and_fails_without_source(self):
        self.install()
        with open(os.path.join(self.hugo_dir, ".verified-sha256"), "w") as f:
            f.write("tampered\n")
        r = self.run_script(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assert_no_tmp()

    def test_tampered_marker_refetch_replaces_whole_dir(self):
        sha = self.install()
        with open(os.path.join(self.hugo_dir, ".verified-sha256"), "w") as f:
            f.write("tampered\n")
        with open(os.path.join(self.hugo_dir, "stale-file"), "w") as f:
            f.write("x")
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(read(os.path.join(self.hugo_dir, ".verified-sha256")), sha + "\n")
        self.assertFalse(os.path.exists(os.path.join(self.hugo_dir, "stale-file")))
        self.assert_no_tmp()

    def test_binary_version_mismatch_with_good_marker_refetches(self):
        self.install()
        write_exec(os.path.join(self.hugo_dir, "hugo"), fake_hugo("0.1.0"))
        r = self.run_script(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        r = self.run_script()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("v" + self.v, self.hugo_version_out())


class PythonEnv(FetchToolsCase):
    def test_tampered_marker_rebuilds_py(self):
        self.install()
        py_dir = os.path.join(self.tools, "py")
        with open(os.path.join(py_dir, ".verified-requirements-sha256"), "w") as f:
            f.write("tampered\n")
        with open(os.path.join(py_dir, "sentinel"), "w") as f:
            f.write("x")
        os.remove(self.log)
        # Hugo is still verified, so a dead download source must not matter.
        r = self.run_script(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(py_dir, "sentinel")))
        self.assertIn("python3 -m venv " + py_dir, self.calls())
        self.assertEqual(read(os.path.join(py_dir, ".verified-requirements-sha256")), self.req_sha + "\n")

    def test_wrong_pagefind_version_rebuilds_then_fails_without_marker(self):
        self.install()
        os.remove(self.log)
        r = self.run_script(FAKE_PAGEFIND_OUT="pagefind 1.5.9")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertTrue([c for c in self.calls() if c.startswith("py -m pip install")], self.calls())
        self.assertFalse(os.path.exists(os.path.join(self.tools, "py", ".verified-requirements-sha256")))

    def test_pip_failure_exits_1_without_marker(self):
        sha = self.make_tarball()
        self.set_versions(HUGO_SHA256_LINUX_AMD64=sha)
        r = self.run_script(FAKE_PIP_RC="3")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tools, "py", ".verified-requirements-sha256")))


class UnsupportedEnvironment(FetchToolsCase):
    def assert_unsupported(self, r):
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("不支持", r.stderr)
        self.assertFalse(os.path.exists(self.tools))

    def test_darwin_exits_2(self):
        self.assert_unsupported(self.run_script(FAKE_UNAME_S="Darwin", FAKE_UNAME_M="arm64"))

    def test_other_linux_machine_exits_2(self):
        self.assert_unsupported(self.run_script(FAKE_UNAME_M="riscv64"))

    def test_python_older_than_3_11_exits_2(self):
        r = self.run_script(FAKE_PY_VERSION_RC="1")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("3.11", r.stderr)
        self.assertFalse(os.path.exists(self.tools))


class WritesOnlyToolsDir(FetchToolsCase):
    def git_status(self):
        r = subprocess.run(["git", "status", "--porcelain", "--ignored", "--untracked-files=all"],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_make_tools_in_real_repo_touches_only_tools_dir(self):
        before = self.git_status()
        # Failing run: nothing downloadable.
        r = subprocess.run(["make", "-s", "tools"], cwd=ROOT, capture_output=True, text=True,
                           env=self.env(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src"))
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.git_status(), before)
        # Successful run: Hugo pre-verified for the real pinned sha, venv built by fake python3.
        real_sha = read_versions(os.path.join(ROOT, "tools/versions.env"))["HUGO_SHA256_LINUX_AMD64"]
        write_exec(os.path.join(self.hugo_dir, "hugo"), fake_hugo(self.v))
        with open(os.path.join(self.hugo_dir, ".verified-sha256"), "w") as f:
            f.write(real_sha + "\n")
        r = subprocess.run(["make", "-s", "tools"], cwd=ROOT, capture_output=True, text=True,
                           env=self.env(HUGO_DOWNLOAD_BASE="file:///nonexistent-fetch-tools-src"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.tools, "py", ".verified-requirements-sha256")))
        self.assertEqual(self.git_status(), before)


if __name__ == "__main__":
    unittest.main()
