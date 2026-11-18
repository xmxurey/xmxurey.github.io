"""Online check (needs network): themes/PaperMod equals the pinned upstream tarball.

Run: python3 -m tests.online_t05_tarball   (not collected by `make test`)
Downloaded data is untrusted: extracted into a temp dir, never executed.
"""
import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMMIT = "118119693d8b5ac211b939775678310973bcb232"
SHA = "473ef4f28216c4b25b705c2ddc30775361d4cb0b477b401c36b7055202db3190"
URL = "https://codeload.github.com/adityatelange/hugo-PaperMod/tar.gz/" + COMMIT


def main():
    with tempfile.TemporaryDirectory() as td:
        data = urllib.request.urlopen(URL, timeout=60).read()
        got = hashlib.sha256(data).hexdigest()
        print("sha256", "ok" if got == SHA else "MISMATCH")
        if got != SHA:
            return 1
        ex = os.path.join(td, "x")
        os.mkdir(ex)
        tp = os.path.join(td, "a.tar.gz")
        open(tp, "wb").write(data)
        with tarfile.open(tp) as t:
            t.extractall(ex, filter="data")
        tops = os.listdir(ex)
        assert len(tops) == 1, tops
        top = os.path.join(ex, tops[0])
        up = {}
        for dp, _, fns in os.walk(top):
            for n in fns:
                p = os.path.join(dp, n)
                up[os.path.relpath(p, top)] = open(p, "rb").read()
        tr = subprocess.run(["git", "ls-files", "-z", "--", "themes/PaperMod"], cwd=ROOT,
                            capture_output=True, text=True).stdout.split("\0")
        mine = {os.path.relpath(f, "themes/PaperMod"): open(os.path.join(ROOT, f), "rb").read()
                for f in tr if f}
        bad = 0
        for k in sorted(set(up) | set(mine)):
            if up.get(k) != mine.get(k):
                print("DIFF", k)
                bad += 1
        print("files upstream=%d local=%d differing=%d" % (len(up), len(mine), bad))
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
