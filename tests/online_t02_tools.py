"""One-off online verification of T02 (needs network; NOT collected by `make test`).
Run: .tools/py/bin/python -m unittest -v tests.online_t02_tools
"""
import os
import shutil
import subprocess
import tempfile
import unittest

from tests import support
from tests import t02_helpers as h


class Online(unittest.TestCase):
    def test_full_flow(self):
        before = h.git_status()
        with tempfile.TemporaryDirectory() as td:
            tools = os.path.join(td, "tools_out")
            env = support.make_env(HUGO_DOWNLOAD_BASE=None)
            r = subprocess.run(["make", "tools", "TOOLS_DIR=" + tools], cwd=h.ROOT, env=env,
                               capture_output=True, text=True, timeout=900)
            self.assertEqual(r.returncode, 0, r.stderr)
            # acceptance 5
            self.assertEqual(h.git_status(), before)
            self.assertEqual([n for n in os.listdir(tools) if n.startswith("tmp.")], [])
            hugo = os.path.join(tools, "hugo", h.HUGO_V, "hugo")
            py = os.path.join(tools, "py", "bin", "python")
            v = subprocess.run([hugo, "version"], capture_output=True, text=True)
            self.assertIn("v" + h.HUGO_V, v.stdout)
            p = subprocess.run([py, "-m", "pagefind", "--version"], capture_output=True, text=True)
            self.assertIn("1.6.0", p.stdout + p.stderr)
            self.assertEqual(subprocess.run([py, "-c", "import yaml"]).returncode, 0)
            with open(os.path.join(tools, "hugo", h.HUGO_V, ".verified-sha256")) as f:
                marker = f.read()
            self.assertEqual(marker.strip(), self._pin())

            # re-run with unreachable source: skip
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 0, r.stderr)

            # acceptance 3a: tamper hugo marker
            with open(os.path.join(tools, "hugo", h.HUGO_V, ".verified-sha256"), "w") as f:
                f.write("deadbeef\n")
            r = h.run_script(h.ROOT, tools, "file://" + os.path.join(td, "nonexistent"))
            self.assertEqual(r.returncode, 1, r.stderr)

            # restore hugo through real download (online), then acceptance 3b
            r = h.run_script(h.ROOT, tools)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(tools, "hugo", h.HUGO_V, ".verified-sha256")) as f:
                self.assertEqual(f.read().strip(), self._pin())
            sentinel = os.path.join(tools, "py", "sentinel")
            open(sentinel, "w").close()
            with open(os.path.join(tools, "py", ".verified-requirements-sha256"), "w") as f:
                f.write("stale\n")
            r = h.run_script(h.ROOT, tools)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertFalse(os.path.exists(sentinel), "py/ should have been rebuilt")
            with open(os.path.join(tools, "py", ".verified-requirements-sha256")) as f:
                self.assertEqual(f.read().strip(), h.sha256_file(os.path.join(h.ROOT, "tools/requirements.txt")))
            self.assertEqual(subprocess.run([py, "-c", "import yaml"]).returncode, 0)

    def _pin(self):
        _, up = h.arch_names()
        for line in h.versions_lines():
            if line.startswith("HUGO_SHA256_LINUX_%s=" % up):
                return line.split("=", 1)[1]

    def test_fake_source_with_matching_sha_installs(self):
        # proves the file:// layout <base>/v<ver>/hugo_extended_<ver>_linux-<arch>.tar.gz and marker format
        arch, up = h.arch_names()
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src")
            shas = h.make_fake_source(src)
            site = os.path.join(td, "site")
            h.make_site_copy(site, h.versions_with(shas["amd64"], shas["arm64"]))
            tools = os.path.join(td, "t")
            r = h.run_script(site, tools, "file://" + src)
            self.assertEqual(r.returncode, 0, r.stderr)
            hd = os.path.join(tools, "hugo", h.HUGO_V)
            self.assertTrue(os.access(os.path.join(hd, "hugo"), os.X_OK))
            with open(os.path.join(hd, ".verified-sha256")) as f:
                self.assertEqual(f.read(), shas[arch] + "\n")
            self.assertEqual([n for n in os.listdir(tools) if n.startswith("tmp.")], [])


if __name__ == "__main__":
    unittest.main()
