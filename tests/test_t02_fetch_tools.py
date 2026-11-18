"""T02 independent tests (offline): fetch_tools.sh via file:// fake sources, fake uname, fabricated markers."""
import os
import tempfile
import unittest

from tests import t02_helpers as h


class ShaMismatch(unittest.TestCase):
    def test_mismatch_exit1_and_no_residue(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src")
            h.make_fake_source(src)
            site = os.path.join(td, "site")
            h.make_site_copy(site, h.versions_with("0" * 64, "1" * 64))
            tools = os.path.join(td, "tools_out")
            r = h.run_script(site, tools, "file://" + src)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertFalse(os.path.exists(os.path.join(tools, "hugo", h.HUGO_V)))
            if os.path.isdir(tools):
                leftovers = [n for n in os.listdir(tools) if n.startswith("tmp.")]
                self.assertEqual(leftovers, [])
                for dp, dn, fn in os.walk(os.path.join(tools, "hugo")):
                    self.assertNotIn("hugo", fn, "unverified binary left at " + dp)

    def test_sha_of_other_arch_does_not_verify(self):
        # tarball sha only matches the *other* arch's pin -> must fail
        arch, _ = h.arch_names()
        other = "arm64" if arch == "amd64" else "amd64"
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src")
            shas = h.make_fake_source(src, body=b"#!/bin/sh\necho x\n")
            mine = "f" * 64
            pins = {arch: mine, other: shas[arch]}
            site = os.path.join(td, "site")
            h.make_site_copy(site, h.versions_with(pins["amd64"], pins["arm64"]))
            tools = os.path.join(td, "t")
            r = h.run_script(site, tools, "file://" + src)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertFalse(os.path.exists(os.path.join(tools, "hugo", h.HUGO_V, "hugo")))

    def test_missing_source_exit1_no_residue(self):
        with tempfile.TemporaryDirectory() as td:
            tools = os.path.join(td, "t")
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertFalse(os.path.exists(os.path.join(tools, "hugo", h.HUGO_V)))
            if os.path.isdir(tools):
                self.assertEqual([n for n in os.listdir(tools) if n.startswith("tmp.")], [])


class Platform(unittest.TestCase):
    def _case(self, sysname, machine):
        with tempfile.TemporaryDirectory() as td:
            fu = h.fake_uname_dir(os.path.join(td, "bin"), sysname, machine)
            tools = os.path.join(td, "t")
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "none"), path_prefix=fu)
            self.assertEqual(r.returncode, 2, (sysname, machine, r.stdout, r.stderr))
            self.assertTrue(r.stderr.strip(), "stderr must explain unsupported platform")
            self.assertFalse(os.path.exists(os.path.join(tools, "hugo", h.HUGO_V)))

    def test_darwin_arm64(self):
        self._case("Darwin", "arm64")

    def test_darwin_x86_64(self):
        self._case("Darwin", "x86_64")

    def test_linux_riscv(self):
        self._case("Linux", "riscv64")

    def test_linux_armv7(self):
        self._case("Linux", "armv7l")

    def test_supported_platform_is_not_rejected(self):
        # good side of the guard: Linux x86_64 / aarch64 pass the platform check (fail later, with 1)
        for m in ("x86_64", "aarch64"):
            with tempfile.TemporaryDirectory() as td:
                fu = h.fake_uname_dir(os.path.join(td, "bin"), "Linux", m)
                r = h.run_script(h.ROOT, os.path.join(td, "t"), "file://" + os.path.join(td, "none"), path_prefix=fu)
                self.assertNotEqual(r.returncode, 2, (m, r.stderr))
                self.assertEqual(r.returncode, 1, (m, r.stderr))


class Markers(unittest.TestCase):
    """Fabricated installed TOOLS_DIR: fake py/bin/python + fake hugo + markers (no venv, no network)."""

    def _build(self, td, hugo_marker=None, py_marker=None):
        _, up = h.arch_names()
        pin = None
        for line in h.versions_lines():
            if line.startswith("HUGO_SHA256_LINUX_%s=" % up):
                pin = line.split("=", 1)[1]
        tools = os.path.join(td, "tools_out")
        hd = os.path.join(tools, "hugo", h.HUGO_V)
        os.makedirs(hd)
        with open(os.path.join(hd, "hugo"), "w") as f:
            f.write("#!/bin/sh\necho hugo v%s\n" % h.HUGO_V)
        os.chmod(os.path.join(hd, "hugo"), 0o755)
        with open(os.path.join(hd, ".verified-sha256"), "w") as f:
            f.write((hugo_marker or pin) + "\n")
        # Stand-in for an installed venv: answers only `-m pagefind --version`, so a correct
        # skip never touches pip / PyPI; anything else fails loudly.
        pf_v = [l.split("=", 1)[1] for l in h.versions_lines() if l.startswith("PAGEFIND_VERSION=")][0]
        py_bin = os.path.join(tools, "py", "bin", "python")
        os.makedirs(os.path.dirname(py_bin))
        with open(py_bin, "w") as f:
            f.write('#!/bin/sh\n'
                    'if [ "$1 $2 $3" = "-m pagefind --version" ]; then echo "pagefind %s"; exit 0; fi\n'
                    'echo "fake venv python: unexpected call: $*" >&2; exit 97\n' % pf_v)
        os.chmod(py_bin, 0o755)
        with open(os.path.join(tools, "py", "sentinel"), "w") as f:
            f.write("kept only if the python step is skipped\n")
        with open(os.path.join(tools, "py", ".verified-requirements-sha256"), "w") as f:
            f.write((py_marker or h.sha256_file(os.path.join(h.ROOT, "tools/requirements.txt"))) + "\n")
        return tools, hd

    def test_matching_markers_skip_everything_offline(self):
        with tempfile.TemporaryDirectory() as td:
            tools, hd = self._build(td)
            py_marker = os.path.join(tools, "py", ".verified-requirements-sha256")
            marker_ino = os.stat(py_marker).st_ino
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(hd, "hugo")) as f:
                self.assertIn("echo hugo", f.read())  # untouched
            # python step really skipped: py/ not rebuilt, marker untouched
            self.assertTrue(os.path.exists(os.path.join(tools, "py", "sentinel")), r.stdout + r.stderr)
            self.assertEqual(os.stat(py_marker).st_ino, marker_ino)

    def test_stale_hugo_marker_triggers_refetch_and_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tools, hd = self._build(td, hugo_marker="0" * 64)
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertNotEqual(r.returncode, 0, "stale marker must not be skipped")
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertEqual([n for n in os.listdir(tools) if n.startswith("tmp.")], [])

    def test_empty_hugo_marker_not_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            tools, hd = self._build(td)
            open(os.path.join(hd, ".verified-sha256"), "w").close()
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 1, r.stderr)

    def test_missing_hugo_marker_not_trusted(self):
        with tempfile.TemporaryDirectory() as td:
            tools, hd = self._build(td)
            os.remove(os.path.join(hd, ".verified-sha256"))
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 1, r.stderr)


class OnlyWritesToolsDir(unittest.TestCase):
    def test_git_status_unchanged_after_failed_run(self):
        before = h.git_status()
        with tempfile.TemporaryDirectory() as td:
            h.run_script(h.ROOT, os.path.join(td, "t"), "file://" + os.path.join(td, "none"))
            h.run_script(h.ROOT, os.path.join(td, "t2"), "file://" + os.path.join(td, "none"),
                         path_prefix=h.fake_uname_dir(os.path.join(td, "b"), "Darwin", "arm64"))
        self.assertEqual(h.git_status(), before)


if __name__ == "__main__":
    unittest.main()
