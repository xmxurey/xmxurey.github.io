"""Online check (needs PyPI): requirements.txt hashes are downloadable on every supported platform.

Run: python3 -m tests.online_requirements   (not collected by `make test`)
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    failed = 0
    for plat in ("manylinux2014_x86_64", "manylinux2014_aarch64"):
        for py in ("3.11", "3.12", "3.13"):
            with tempfile.TemporaryDirectory() as td:
                r = subprocess.run(
                    [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary", ":all:",
                     "--require-hashes", "-r", "tools/requirements.txt", "-d", td,
                     "--platform", plat, "--python-version", py],
                    cwd=ROOT, capture_output=True, text=True)
            print("%s py%s: %s" % (plat, py, "ok" if r.returncode == 0 else "FAIL"))
            if r.returncode:
                print(r.stderr[-800:])
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
